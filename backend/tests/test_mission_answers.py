"""A mission's two answers (the Explorer's Missions tab): the chance of completing it and the
failures to expect during it, over the whole phased mission, checked by hand on exponential
blocks; a phased mission with covariates and a schedule gives the same chance it did before; the
setup (start, calendar, starting state) is kept and its length becomes the first phase."""

import math

import mongomock
import numpy as np
import pytest

from backend.services import mission_answers as ma
from backend.services import rbd_missions as rm
from backend.services import rbd_tvc
from backend.services import running_clock
from backend.services.rbd_graph import normalize_graph

OWNER = "org-mission-answers"
RATE = 0.01  # per hour


def _exp(rate=RATE):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": rate}]}


def _diagram(edges, models, **extra):
    nodes = [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}}]
    nodes += [{"id": nid, "type": "component", "data": {"label": nid.upper(), "model": model}} for nid, model in models.items()]
    return {"unit": "hours", "nodes": nodes, "edges": [{"source": s, "target": t} for s, t in edges], **extra}


def _series(**extra):
    return _diagram([("input", "a"), ("a", "b"), ("b", "output")], {"a": _exp(), "b": _exp()}, **extra)


def _parallel(**extra):
    return _diagram([("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")], {"a": _exp(), "b": _exp()}, **extra)


def _mission(graph, phases):
    g = {**graph, "phases": phases, "mission_of": {"position_id": "p1"}, "mission_name": "Sortie"}
    return g, rm.find(g, rm.LEGACY_ID)


@pytest.fixture
def db():
    return mongomock.MongoClient().db


def test_series_by_hand_one_phase(db):
    g, mission = _mission(_series(), [{"name": "Whole mission", "duration": 30}])
    got = ma.answers(db, [OWNER], g, mission, simulate=True, today="2026-11-23")
    # Two blocks in series at 0.01 an hour for 30 hours.
    assert got["chance"]["value"] == pytest.approx(math.exp(-2 * RATE * 30), rel=1e-9)
    f = got["failures"]
    assert f["method"] == "exact"
    assert f["expected"] == pytest.approx(2 * RATE * 30, rel=1e-6)  # a renewal of exponentials: rate × time
    # The range of outcomes: Poisson(0.6)'s 5th and 95th percentiles are 0 and 2.
    assert (f["range"]["lower"], f["range"]["upper"]) == (0.0, 2.0)
    assert f["range"]["side"] == "two-sided" and f["range"]["level"] == 0.9
    # The share of missions with a failure: 1 - exp(-0.6) for Poisson(0.6), within the simulation's noise.
    assert f["range"]["p_any"] == pytest.approx(1 - math.exp(-0.6), abs=0.03)
    assert ma.PLAN_NOTE in got["assumed"]


def test_share_with_a_failure_agrees_with_the_chance_in_series(db):
    """FLT-J08: every part failure ends a series mission, so the share of missions with a failure is
    exactly 1 minus the chance (it read 1.7% beside a 97.79% chance, from 2,000 simulated runs)."""
    g, mission = _mission(_series(), [{"name": "Whole mission", "duration": 1}])
    got = ma.answers(db, [OWNER], g, mission, simulate=True, today="2026-11-23")
    chance = got["chance"]["value"]
    rng = got["failures"]["range"]
    assert (rng["lower"], rng["upper"]) == (0.0, 0.0)
    assert rng["p_any_simulated"] is False
    assert rng["p_any"] == pytest.approx(1 - chance, rel=1e-12)
    assert rng["p_any"] == pytest.approx(1 - math.exp(-2 * RATE * 1), rel=1e-9)


def test_share_with_a_part_failure_stays_simulated_with_redundancy(db):
    """In parallel a part can fail and the mission still complete: the share is of part failures,
    simulated, and marked so it's never shown as the chance's complement."""
    g, mission = _mission(_parallel(), [{"name": "Whole mission", "duration": 1}])
    got = ma.answers(db, [OWNER], g, mission, simulate=True, today="2026-11-23")
    rng = got["failures"]["range"]
    assert rng["p_any_simulated"] is True
    assert 1 - got["chance"]["value"] < 0.001 < rng["p_any"]


def test_share_from_chance_rules():
    f = {"expected": 0.0221, "system": 0.0221, "method": "exact", "range": {"p_any": 0.017, "runs": 2000}}
    ma._share_from_chance(f, 0.9779)
    assert f["range"]["p_any"] == pytest.approx(0.0221) and f["range"]["p_any_simulated"] is False
    f = {"expected": 0.03, "system": None, "method": "exact", "range": {"p_any": 0.017, "runs": 2000}}
    ma._share_from_chance(f, 0.9779)
    assert f["range"]["p_any"] == 0.017 and f["range"]["p_any_simulated"] is True
    f = {"expected": 0.02, "system": 0.02, "method": "simulated", "range": {"p_any": 0.017, "runs": 2000}}
    ma._share_from_chance(f, 0.98)
    assert f["range"]["p_any_simulated"] is True


def test_parallel_two_phases_counts_part_failures_and_says_no_bound(db):
    g, mission = _mission(_parallel(), [{"name": "Out", "duration": 10}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-11-23")
    assert got["chance"]["value"] == pytest.approx(1 - (1 - math.exp(-RATE * 30)) ** 2, rel=1e-9)
    assert got["chance"]["lower_bound"] is None and "several phases" in got["chance"]["bound_note"]
    # Free: the exact figure, the range is Pro.
    assert got["failures"]["expected"] == pytest.approx(2 * RATE * 30, rel=1e-6)
    assert got["failures"]["range"] is None and got["failures"]["pro"]


def test_a_phase_that_switches_a_block_off_still_counts_its_failures(db):
    """A block not needed in a phase still runs, so it still fails there: both blocks run the whole
    30 hours (exponentials: rate x time each). Which of them take the system down depends on the
    phase, so that count isn't given, and the card says so."""
    g, mission = _mission(_parallel(), [{"name": "Out", "duration": 10, "not_needed": ["b"]}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    assert got["chance"]["value"] is not None
    assert got["failures"]["expected"] == pytest.approx(2 * RATE * 30, rel=1e-6)
    assert got["failures"]["system"] is None
    assert ma.PHASE_SYSTEM_NOTE in got["assumed"]


def _renewal(alpha, beta, t, n=4000):
    """A Weibull's renewal function at ``t`` by hand: M(t) = F(t) + integral of M(t - x) f(x) dx."""
    h = t / n
    x = np.arange(n + 1) * h
    F = 1 - np.exp(-(x / alpha) ** beta)
    M = np.zeros(n + 1)
    for i in range(1, n + 1):
        dF = np.diff(F[: i + 1])  # f(x) dx over each step
        M[i] = F[i] + float(np.sum(M[i - 1::-1][:i] * dF))
    return M[n]


def test_a_cold_standby_block_counts_only_the_phases_it_runs(db, monkeypatch):
    """By hand: a Weibull (alpha 100 h, beta 2) on standby (cold) for 10 h of a 30 h mission runs 20 h,
    so with a failed block replaced at once its expected failures are its renewal function at 20 h; the
    other runs all 30 h (the renewal function worked out by hand below, M = F + M * f)."""
    from backend.services import rbd_standby

    monkeypatch.setattr(rbd_standby, "simulation_allowed", lambda: True)  # the chance's standby route (Pro)
    graph = _diagram([("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")],
                     {"a": _weib(100, 2), "b": _weib(100, 2)})
    g, mission = _mission(graph, [{"name": "Out", "duration": 10, "standby": ["b"]}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-11-23")
    f = got["failures"]
    assert f["method"] == "exact"
    assert f["expected"] == pytest.approx(_renewal(100, 2, 30) + _renewal(100, 2, 20), rel=1e-3)
    # A warm spare ages at its dormancy while idle: 20 h + 0.5 x 10 h = 25 h.
    g, mission = _mission(graph, [{"name": "Out", "duration": 10, "standby": ["b"], "dormancy": {"b": 0.5}},
                                  {"name": "Back", "duration": 20}])
    warm = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-11-23")["failures"]["expected"]
    assert warm == pytest.approx(_renewal(100, 2, 30) + _renewal(100, 2, 25), rel=1e-3)
    assert any("share of the mission it runs" in n and "B 66.7%" in n for n in got["assumed"])


def test_a_vote_change_counts_part_failures_and_a_guaranteed_constant_rate_block_spends_nothing(db):
    graph = _diagram([("input", "a"), ("a", "b"), ("b", "output")], {"a": _exp(), "b": _exp()})
    g, mission = _mission(graph, [{"name": "Out", "duration": 10, "guaranteed": ["b"]}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-11-23")
    assert got["failures"]["expected"] == pytest.approx(RATE * 30 + RATE * 20, rel=1e-6)


def test_a_guaranteed_wearing_block_or_a_phase_model_has_no_figure_yet(db):
    graph = _diagram([("input", "a"), ("a", "b"), ("b", "output")], {"a": _exp(), "b": _weib(100, 2)})
    g, mission = _mission(graph, [{"name": "Out", "duration": 10, "guaranteed": ["b"]}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    assert got["chance"]["value"] is not None
    assert got["failures"]["expected"] is None and "B is guaranteed working" in got["failures"]["note"]
    g, mission = _mission(graph, [{"name": "Out", "duration": 10, "models": {"a": _exp(0.02)}}, {"name": "Back", "duration": 20}])
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    assert got["failures"]["expected"] is None and got["failures"]["note"] == ma.PHASE_MODELS_REFUSAL


def test_a_block_with_no_model_stops_both_answers(db):
    graph = _series()
    graph["nodes"][3]["data"].pop("model")
    g, mission = _mission(graph, [{"name": "Whole mission", "duration": 30}])
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    assert [b["label"] for b in got["blocked"]] == ["B"]
    assert "chance" not in got


def test_setup_is_kept_through_a_save_and_checked():
    g = normalize_graph({**_series(), "mission_of": {"position_id": "p1"}, "mission_name": "Year",
                         rm.SETUP_KEY: {"start": "2026-12-01", "calendar": {"hours_per_day": 8, "days_per_week": 5},
                                        "from": "today", "length": {"value": 12, "unit": "months"}}})
    assert g[rm.SETUP_KEY] == {"start": "2026-12-01", "calendar": {"hours_per_day": 8.0, "days_per_week": 5},
                               "from": "today", "length": {"value": 12.0, "unit": "months"}}
    with pytest.raises(rm.MissionError, match="days a week"):
        rm.parse_setup({"calendar": {"hours_per_day": 8, "days_per_week": 9}})
    with pytest.raises(rm.MissionError, match="date"):
        rm.parse_setup({"start": "next week"})


def test_a_calendar_length_becomes_running_hours_through_the_duty():
    own = ma.clock_for(None, None, {"calendar": {"hours_per_day": 8, "days_per_week": 5}})
    # 12 months at 8 h a day, 5 days a week: 365.25 × 40 / 7 hours.
    assert ma.running_length({"value": 12, "unit": "months"}, "hours", own) == pytest.approx(365.25 * 40 / 7)
    assert ma.running_length({"value": 10, "unit": "hours"}, "hours", own) == pytest.approx(10)
    # Linked, with no duty anywhere: it runs all the time.
    assert ma.running_length({"value": 2, "unit": "days"}, "hours", running_clock.CONTINUOUS) == pytest.approx(48)
    span = ma.calendar_span(80.0, "hours", own, "2026-12-01", "2026-11-23")
    assert span["start"] == "2026-12-01" and span["end"] == "2026-12-15"  # 80 h at 40 h a week: 14 days


# The phased mission with covariates and a time-varying one, as before this change: these figures
# come from dev before the Missions tab (the mission's own calculation, unchanged).
TVC_BEFORE = {"reliability": 0.00012142895795629582, "phase_ends": [0.00020874012247751317, 0.00012142895795630437]}


@pytest.fixture()
def pump(monkeypatch):
    from backend.services import covariate_binding as cb
    from backend.services import rbds as rbds_service
    from backend.tests.test_rbd_tvc_repairable import _entry, _fit, _graph
    import surpyval as sp

    entry = _entry(_fit(sp.ExponentialPH))
    monkeypatch.setattr(rbds_service, "resolvers", lambda db, owner: (None, lambda _: entry))
    monkeypatch.setattr(cb, "inputs_of", lambda b, db, owners: [])
    g = _graph(None, repairable=False)
    del g["nodes"][1]["data"]["covariate_schedules"]
    return g


TVC_PHASES = [{"name": "Run", "duration": 300, "values": {"load": {"table": [{"t": 0, "value": 1}, {"t": 120, "value": 2}]}}},
              {"name": "Rest", "duration": 50, "values": {"load": 1}}]


def test_a_phased_mission_with_covariates_and_a_schedule_gives_the_same_chance(db, pump):
    """The answers' chance is the mission's own calculation: a phased mission whose phases set a
    covariate (constant in one, on a schedule in the other) gives the same figures as before."""
    g, mission = _mission(pump, TVC_PHASES)
    own = rm.analyze(db, [OWNER], g, TVC_PHASES, weakest=False)
    assert own["reliability"] == pytest.approx(TVC_BEFORE["reliability"], rel=1e-12)
    assert [p["reliability_at_end"] for p in own["phases"]] == pytest.approx(TVC_BEFORE["phase_ends"], rel=1e-12)
    got = ma.answers(db, [OWNER], g, mission, simulate=True, today="2026-11-23")
    assert got["chance"]["value"] == pytest.approx(own["reliability"], rel=1e-12)
    assert got["phases"] == 2 and got["length"] == 350
    # Its covariate changes over the mission: the failures come from the (seeded) simulation.
    f = got["failures"]
    assert f["method"] == "simulated" and f["expected"] > 0 and f["range"]["lower"] <= f["expected"] <= f["range"]["upper"]


# ---- a mission built in the Missions tab ----------------------------------------------------------

@pytest.fixture()
def m():
    from backend.maintenance.service import PROJECTORS, Maintenance
    from backend.maintenance.store import GraphStore

    return Maintenance(GraphStore(":memory:", PROJECTORS), OWNER, "tester")


@pytest.fixture()
def sdb(monkeypatch):
    """The seeded db as the app's own, so a saved fit can be brought back."""
    from backend import db as db_mod
    from backend.services import samples

    d = mongomock.MongoClient()["mission_answers"]
    samples.seed_samples(d)
    monkeypatch.setattr(db_mod, "_db", d)
    monkeypatch.setattr(db_mod, "_simulated", True)
    return d


def test_a_tab_mission_on_a_covariate_model_with_two_phases(m, sdb):
    """Built as the Missions tab builds it (runs on the position's model, 12 months at its own duty of
    8 h a day, 5 days a week): one phase of the whole length in running hours; then a second phase
    with its own covariate value, and both answers over the two phases."""
    from backend.maintenance import position_models as pm

    owners = [OWNER, "__samples__"]
    seal = m.create_position("Seal")["id"]
    ph = pm.link_saved(m, sdb, owners, set(), seal, "model", "sample-model-seal-weibull-ph")
    setup = {"start": "2026-12-01", "calendar": {"hours_per_day": 8, "days_per_week": 5}, "from": "new"}
    made = pm.build_mission_rbd(m, sdb, owners, set(), seal, OWNER, "Hot season", link_id=ph["id"], setup=setup,
                                length={"value": 12, "unit": "months"})
    graph = sdb.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert graph[rm.SETUP_KEY] == {**setup, "calendar": {"hours_per_day": 8.0, "days_per_week": 5},
                                   "length": {"value": 12.0, "unit": "months"}}
    unit_hours = ma.running_length({"value": 12, "unit": "months"}, graph["unit"], ma.clock_for(None, None, setup))
    assert [p["name"] for p in graph["phases"]] == ["Whole mission"]
    assert graph["phases"][0]["duration"] == pytest.approx(unit_hours, rel=1e-6)
    [row] = [r for r in rm.position_missions(m, sdb, owners, position_ids=[seal]) if r["rbd"]]
    cov = row["missions"][0]["covariates"][0]["name"]
    # Two phases: the first half at one value of the covariate, the second at another.
    half = graph["phases"][0]["duration"] / 2
    phases = [{"name": "Cool", "duration": half, "values": {cov: 20}}, {"name": "Hot", "duration": half, "values": {cov: 60}}]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=phases)
    own = rm.analyze(sdb, owners, g, mission["phases"], weakest=False)
    got = ma.answers(sdb, owners, g, mission, m=m, position_id=seal, today=m.today(), simulate=True)
    assert got["chance"]["value"] == pytest.approx(own["reliability"], rel=1e-12)
    assert got["phases"] == 2 and got["length"] == pytest.approx(2 * half)
    assert got["calendar"]["start"] == "2026-12-01" and got["calendar"]["end"] >= "2027-11-30"
    f = got["failures"]
    assert f["method"] == "simulated" and f["range"]["side"] == "two-sided"


def test_runs_on_an_rbd_below_or_the_tree_in_series(m, sdb):
    from backend.maintenance import position_models as pm
    from backend.maintenance.service import Invalid
    from backend.services import rbds as rbds_service

    owners = [OWNER, "__samples__"]
    site = m.create_position("Site")["id"]
    plant = m.create_position("Pump station", parent_id=site)["id"]
    for name in ("Pump A", "Pump B"):
        p = m.create_position(name, parent_id=plant)["id"]
        pm.link_saved(m, sdb, owners, set(), p, "model", "sample-model-bearings-weibull")
    drawn = rbds_service.save_rbd(sdb, "Station, as drawn", _parallel(), OWNER)
    link = pm.link_rbd(m, sdb, owners, set(), plant, drawn.id)
    # From the site: runs on the station's RBD, a position below it.
    made = pm.build_mission_rbd(m, sdb, owners, set(), site, OWNER, "Duty", link_id=link["id"])
    assert made["built_from"] == "copy" and made["position_id"] == site
    # The tree, in series, even where the position has an RBD of its own: and it says so.
    tree = pm.build_mission_rbd(m, sdb, owners, set(), plant, OWNER, "Tree run", tree=True,
                                length={"value": 10, "unit": "hours"})
    assert tree["built_from"] == "tree" and "series" in (tree["series_warning"] or "")
    assert sdb.rbds.find_one({"_id": tree["rbd"]["id"]})["graph"]["phases"][0]["duration"] == 10
    lone = m.create_position("Lone")["id"]
    with pytest.raises(Invalid, match="no positions inside"):
        pm.build_mission_rbd(m, sdb, owners, set(), lone, OWNER, "x", tree=True)


# ---- a mission's clock: operating time or calendar time (Derryn, 23 Nov 2026) ---------------------

SORTIE = [{"name": "Taxi", "duration": 0.2}, {"name": "Climb", "duration": 0.5},
          {"name": "Cruise", "duration": 8.8}, {"name": "Descent", "duration": 0.5}]


def test_a_ten_flight_hour_sortie_is_on_operating_time_with_no_calendar(db):
    graph = {**_series(), rm.SETUP_KEY: {"clock": "operating", "label": "flight hours", "start": "now",
                                         "calendar": {"linked": True}, "from": "new"}}
    g, mission = _mission(graph, SORTIE)
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    assert got["length"] == pytest.approx(10.0)
    assert got["chance"]["value"] == pytest.approx(math.exp(-2 * RATE * 10), rel=1e-9)
    assert got["clock"]["kind"] == "operating" and got["clock"]["words"] == "10 flight hours"
    assert got["calendar"] is None  # no start date: it needs no calendar
    assert got["summary"] == {"chance": got["chance"]["value"], "clock": "operating", "length": pytest.approx(10.0),
                              "unit": "hours", "label": "flight hours", "calendar_length": None}


def test_a_calendar_mission_states_its_conversion(db):
    setup = {"clock": "calendar", "start": "2026-12-01", "calendar": {"hours_per_day": 8, "days_per_week": 5},
             "from": "new", "length": {"value": 12, "unit": "months"}}
    hours = 365.25 * 40 / 7
    g, mission = _mission({**_series(), rm.SETUP_KEY: setup}, [{"name": "Whole mission", "duration": hours}])
    got = ma.answers(db, [OWNER], g, mission, today="2026-11-23")
    c = got["clock"]
    assert c["kind"] == "calendar" and c["per_day"] == pytest.approx(40 / 7)
    assert c["calendar_length"] == {"value": pytest.approx(12.0), "unit": "months"}
    assert c["words"] == "12 months ≈ 2,087 operating hours at 8 h a day, 5 days a week"
    assert got["calendar"]["start"] == "2026-12-01" and got["summary"]["clock"] == "calendar"


def test_the_clock_saved_before_the_choice_and_its_checks():
    assert rm.clock_of(None) == "operating"
    assert rm.clock_of({"start": "now", "calendar": {"linked": True}}) == "operating"
    assert rm.clock_of({"start": "2026-12-01", "calendar": {"linked": True}}) == "calendar"
    assert rm.clock_of({"start": "now", "calendar": {"linked": True}, "length": {"value": 12, "unit": "months"}}) == "calendar"
    assert rm.parse_setup({"clock": "operating", "label": " flight  hours ", "length": {"value": 10, "unit": "hours"}})["label"] == "flight hours"
    with pytest.raises(rm.MissionError, match="operating-time mission's length"):
        rm.parse_setup({"clock": "operating", "length": {"value": 12, "unit": "months"}})
    with pytest.raises(rm.MissionError, match="clock is"):
        rm.parse_setup({"clock": "sideways"})
    # Cycles against a diagram in hours: refused, saying what's needed.
    with pytest.raises(ma.AnalysisError, match="rate per operating hour"):
        ma.running_length({"value": 100, "unit": "cycles"}, "hours", running_clock.CONTINUOUS)
    assert ma.running_length({"value": 1, "unit": "weeks"}, "hours", running_clock.CONTINUOUS) == pytest.approx(168)


def test_the_cards_say_how_a_changing_load_is_applied(m, sdb):
    """A proportional-hazards block whose covariate changes by phase: the answers say it's applied as
    proportional hazards (the value then only; wear isn't carried into the next phase), in the RBD
    Calculator's words (rbd_tvc.method_words); a plain block says nothing."""
    from backend.maintenance import position_models as pm

    owners = [OWNER, "__samples__"]
    seal = m.create_position("Seal")["id"]
    ph = pm.link_saved(m, sdb, owners, set(), seal, "model", "sample-model-seal-weibull-ph")
    made = pm.build_mission_rbd(m, sdb, owners, set(), seal, OWNER, "Hot then cool", link_id=ph["id"])
    graph = sdb.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    z1, z2 = {"temp_C": 95, "load": 0.85}, {"temp_C": 65, "load": 0.6}
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Hot", "duration": 300, "values": z1},
                                                      {"name": "Cool", "duration": 400, "values": z2}])
    got = ma.answers(sdb, owners, g, mission, m=m, position_id=seal, today=m.today(), simulate=True)
    [info] = got["covariate_schedules"]
    assert info["method"].startswith("The changing ") and "proportional hazards" in info["method"]
    assert "isn't carried into the next" in info["method"]
    assert info["label"] == next(n["data"]["label"] for n in g["nodes"] if n.get("type") == "component")
    # No phase-to-phase change: nothing to say.
    one, plain = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Hot", "duration": 700, "values": z1}])
    assert ma.answers(sdb, owners, one, plain, m=m, position_id=seal, today=m.today())["covariate_schedules"] == []


def _weib(a, b, unit="hours"):
    return {"distribution_id": "weibull", "params": [{"name": "alpha", "value": a}, {"name": "beta", "value": b}],
            "unit": unit}


def test_failures_to_expect_count_a_block_in_starts_from_the_phases_starts(db):
    """The generator set's run (24 h, one start) with the starter on starts.
    Failures to expect were "Not worked out: the starter has a model in starts" while the phase counted
    its start. Now each counted block wears by the phase's starts spread over its hours, and a one-shot
    start's misses are left to the chance of completing, said in words. From new over so short a run the
    part failures are close to the sum of the cumulative hazards."""
    models = {"start": {"kind": "per_demand", "reliability": 0.98, "demands_per": "Starts"},
              "starter": _weib(1500, 2.5, "Starts"), "engine": _weib(6000, 1.6), "alt": _weib(20000, 1.2),
              "pump": _exp(1 / 8000)}
    chain = ["input", "start", "starter", "engine", "alt", "pump", "output"]
    g = _diagram(list(zip(chain, chain[1:])), models)  # as saved from a position: each model keeps its unit
    g, mission = _mission(g, [{"name": "Run", "duration": 24, "usage": {"Starts": 1}}])
    got = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-12-01")
    hazards = (1 / 1500) ** 2.5 + (24 / 6000) ** 1.6 + (24 / 20000) ** 1.2 + 24 / 8000
    assert got["failures"]["expected"] == pytest.approx(hazards, rel=1e-3)
    assert got["chance"]["value"] == pytest.approx(0.98 * math.exp(-hazards), rel=1e-9)
    assert any("spread the starts" in n for n in got["assumed"])
    assert any("one-shot" in n and "START" in n for n in got["assumed"])


def test_a_standby_block_in_a_mission_still_gives_failures_to_expect(db, monkeypatch):
    """SYS-RED-01: a mission (not a repairable diagram) with a standby dryer gave no failures to
    expect ("repairable diagrams need a repair-time distribution"). With a failed unit replaced at
    once no spare is switched in, so by hand on exponentials: the duty unit fails rate x 30 h; a cold
    spare never ages (0); a warm one at dormancy 0.5 ages 15 h (rate x 15)."""
    from backend.services import rbd_standby

    monkeypatch.setattr(rbd_standby, "simulation_allowed", lambda: True)
    for dormancy, spare_hours in ((0.0, 0.0), (0.5, 15.0), (1.0, 30.0)):
        graph = _diagram([("input", "a"), ("a", "d"), ("d", "output")], {"a": _exp()})
        graph["nodes"].append({"id": "d", "type": "standby",
                               "data": {"label": "Dryer", "model": _exp(), "spares": 1, "dormancy": dormancy}})
        g, mission = _mission(graph, [{"name": "Whole mission", "duration": 30}])
        got = ma.answers(db, [OWNER], g, mission, simulate=False, today="2026-12-06")
        f = got["failures"]
        assert f["expected"] == pytest.approx(RATE * 30 + RATE * 30 + RATE * spare_hours, rel=1e-6), f
        assert f["method"] == "exact"
        assert any("standby block" in n and "Dryer" in n for n in got["assumed"])
