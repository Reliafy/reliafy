"""A fleet forecast's start date: a calendar-year budget from 1 Jan, not from today."""

import math
from datetime import date

import pytest

from backend.tests.test_fleet import A, _fleet_with, _make_model, session  # noqa: F401 - session is a fixture
from backend.tests.test_mcp import env  # noqa: F401 - a fixture

TODAY = date(2026, 12, 6)


def _weibull(model):
    params = {p["name"]: p["value"] for p in model.results["params"]}
    return params["alpha"], params["beta"]


def _sf(t, alpha, beta):
    return math.exp(-((t / alpha) ** beta))


def _with_start(session, fleet, start):
    from backend.services import fleet as fs

    return fs.replace_items(session, fleet.id, {**fleet.settings, "start_date": start}, fleet.items, A)


def test_first_failures_from_1_january_by_hand(session):
    """26 days (0.854 of a month) after today: each item's chance is
    (R(a + 50·0.854) − R(a + 50·(0.854 + 12))) / R(a): failing before the start isn't counted."""
    from backend.services import fleet as fs

    model = _make_model(session, A)
    alpha, beta = _weibull(model)
    items = [{"name": "new", "current_use": 0}, {"name": "old", "current_use": 60}]
    fleet = _with_start(session, _fleet_with(session, A, model, items, method="single", periods=12, rate=5.0),
                        "2027-01-01")
    assert fleet.settings["start_date"] == "2027-01-01"
    f = fs.compute(session, fleet, A, today=TODAY)
    assert f["status"] == "ok" and f["start_date"] == "2027-01-01"
    lead = 26 / 30.4375
    by_hand = [(_sf(a + 5 * lead, alpha, beta) - _sf(a + 5 * (lead + 12), alpha, beta)) / _sf(a, alpha, beta)
               for a in (0.0, 60.0)]
    for row, p in zip(f["per_item"], by_hand):
        assert row["prob_any"] == pytest.approx(p, rel=1e-6)
    assert f["expected"] == pytest.approx(sum(by_hand), rel=1e-6)
    assert sum(f["per_period"]) == pytest.approx(f["expected"], rel=1e-6)
    lo, hi = f["interval"]
    assert 0 <= lo <= f["expected"] <= hi <= 2
    # Today's forecast is a different (earlier) window.
    now = fs.compute(session, fleet.model_copy(update={"settings": {**fleet.settings, "start_date": None}}), A,
                     today=TODAY)
    assert now["start_date"] == TODAY.isoformat()
    assert now["expected"] != pytest.approx(f["expected"], rel=1e-3)


def test_start_today_or_unset_is_unchanged(session):
    from backend.services import fleet as fs

    model = _make_model(session, A)
    items = [{"name": "u1", "current_use": 20}, {"name": "u2", "current_use": 80}]
    for method in ("single", "renewals"):
        fleet = _fleet_with(session, A, model, items, method=method, periods=6, rate=5.0)
        plain = fs.compute(session, fleet, A, today=TODAY)
        same = fs.compute(session, _with_start(session, fleet, TODAY.isoformat()), A, today=TODAY)
        assert same["expected"] == pytest.approx(plain["expected"], rel=1e-12)
        assert same["per_period"] == pytest.approx(plain["per_period"], rel=1e-12)


def test_a_passed_start_date_starts_today_and_says_so(session):
    from backend.services import fleet as fs

    model = _make_model(session, A)
    fleet = _with_start(session, _fleet_with(session, A, model, [{"name": "u", "current_use": 10}]), "2026-01-01")
    f = fs.compute(session, fleet, A, today=TODAY)
    assert f["start_date"] == TODAY.isoformat()
    assert any("has passed" in w for w in f["warnings"])


def test_renewals_from_a_later_start_count_only_the_window(session):
    """Exponential, run to failure: a constant rate, so the window's count is the
    same whenever it starts (memoryless, renewals keep the rate); a Weibull wear-out
    fleet of old items, replaced before the start, fails less from the start."""
    from backend.services import fleet as fs

    model = _make_model(session, A, distribution="exponential", kind="random")
    items = [{"name": f"u{i}", "current_use": 40.0 * i} for i in range(5)]
    fleet = _fleet_with(session, A, model, items, method="renewals", periods=12, rate=10.0)
    now = fs.compute(session, fleet, A, today=TODAY)
    later = fs.compute(session, _with_start(session, fleet, "2027-07-01"), A, today=TODAY)
    assert later["expected"] == pytest.approx(now["expected"], rel=1e-9)  # exact, both

    wear = _make_model(session, A)
    old = [{"name": f"w{i}", "current_use": 140.0} for i in range(10)]
    fleet = _fleet_with(session, A, wear, old, method="renewals", periods=3, rate=5.0)
    now = fs.compute(session, fleet, A, today=TODAY)
    later = fs.compute(session, _with_start(session, fleet, "2027-06-06"), A, today=TODAY)
    assert later["status"] == "ok" and later["start_date"] == "2027-06-06"
    assert len(later["per_period"]) == 3
    assert later["expected"] < now["expected"]
    total = later["strategy"]["total"]["failures"]["expected"]
    assert total == pytest.approx(later["expected"], rel=1e-9)


def test_an_item_past_the_age_is_replaced_when_a_later_forecast_starts(session):
    """It read 0 planned replacements: the item had been replaced today, before the forecast, and its cost was
    in no total. It runs to failure until the start, so it's there to replace with the chance it lasts till then."""
    from backend.services import fleet as fs

    model = _make_model(session, A)
    alpha, beta = _weibull(model)
    items = [{"name": "past", "current_use": 120.0}]
    fleet = _fleet_with(session, A, model, items, method="renewals", periods=6, rate=5.0)
    fleet = fs.replace_items(session, fleet.id, {**fleet.settings, "strategy": "age", "replace_at": 100.0,
                                                 "failure_cost": 0, "planned_cost": 1000}, items, A)
    now = fs.compute(session, fleet, A, today=TODAY)
    assert now["strategy"]["catch_up"] == 1 and now["planned"]["expected"] == pytest.approx(1.0, abs=1e-6)
    later = fs.compute(session, _with_start(session, fleet, "2027-01-01"), A, today=TODAY)
    lasts = _sf(120.0 + 5.0 * 26 / 30.4375, alpha, beta) / _sf(120.0, alpha, beta)
    assert later["strategy"]["catch_up"] == 1
    assert later["planned"]["per_period"][0] == pytest.approx(lasts, rel=1e-6)
    assert later["strategy"]["total"]["cost"]["expected"] == pytest.approx(1000 * lasts, rel=1e-6)


def test_start_date_is_checked(session):
    from backend.services import fleet as fs

    model = _make_model(session, A)
    fleet = _fleet_with(session, A, model, [{"name": "u", "current_use": 10}])
    with pytest.raises(fs.FleetValidationError):
        _with_start(session, fleet, "1 Jan")
    cycles = fs.replace_items(session, fleet.id, {**fleet.settings, "period_label": "shifts",
                                                  "start_date": "2027-01-01"}, fleet.items, A)
    f = fs.compute(session, cycles, A, today=TODAY)
    assert f["status"] == "stale" and "length of time" in f["reason"]
    far = _with_start(session, fleet, "2040-01-01")
    assert fs.compute(session, far, A, today=TODAY)["status"] == "stale"


def test_repairable_minimal_repair_from_a_later_start(session):
    """Crow-AMSAA (minimal repair): from 0.854 months ahead each item is a + 25·0.854 old
    whatever failed before then, so the window's mean is Λ(a + 25·(0.854 + k)) − Λ(a + 25·0.854)."""
    import surpyval
    from surpyval.recurrent import CrowAMSAA

    from backend.services import fleet as fs
    from backend.tests.test_repairable_fleets import ALPHA, BETA, _fleet

    ages = [200.0, 500.0]
    fleet, _model = _fleet(session, [{"name": f"P{k}", "current_use": a} for k, a in enumerate(ages)],
                           {"periods": 4, "period_label": "months", "default_rate": 25, "start_date": "2027-01-01"})
    out = fs.compute(session, fleet, [A], today=TODAY)
    lead = 26 / 30.4375
    ref = surpyval.forecast(CrowAMSAA.from_params([ALPHA, BETA]), age=[a + 25 * lead for a in ages],
                            horizon=[25, 50, 75, 100], alpha_ci=0.1)
    assert out["start_date"] == "2027-01-01"
    assert out["expected"] == pytest.approx(float(ref.expected[-1]), rel=1e-9)
    assert out["per_period"] == pytest.approx(list(ref.period_expected), rel=1e-9)



def test_mcp_create_update_and_forecast_from_a_start(env):  # noqa: F811 - env is a fixture
    """change fleet_create / fleet_update (an agent setting a fleet up from a spreadsheet),
    and analyse fleet_forecast's start_date."""
    from backend.tests import test_mcp as tm

    model = _make_model(env.db, tm.A)
    tok = env.token[tm.A]
    out = tm._ok(tm._call(tok, "change", {
        "action": "fleet_create", "name": "Haul trucks", "model_id": model.id,
        "settings": {"periods": 12, "default_rate": 5, "method": "single"},
        "items": [{"name": "T1", "current_use": 20}, {"name": "T2", "current_use": 60}]}))
    fid = out["fleet"]["id"]
    assert out["saved"] and out["fleet"]["n_items"] == 2 and out["fleet"]["model_kind"] == "life"
    assert out["fleet"]["settings"]["method"] == "single"
    # A bad item saves nothing.
    msg = tm._err(tm._call(tok, "change", {"action": "fleet_create", "name": "Bad", "model_id": model.id,
                                           "items": [{"name": "X", "current_use": -1}]}))
    assert "negative" in msg and "Nothing was saved" in msg
    assert env.db.fleets.count_documents({"name": "Bad"}) == 0

    up = tm._ok(tm._call(tok, "change", {"action": "fleet_update", "fleet_id": fid, "name": "Trucks",
                                         "settings": {"start_date": "2027-01-01"},
                                         "add_items": [{"name": "T3", "current_use": 0}]}))
    assert up["fleet"]["name"] == "Trucks" and up["fleet"]["n_items"] == 3
    assert up["fleet"]["settings"]["start_date"] == "2027-01-01"
    assert up["fleet"]["settings"]["default_rate"] == 5  # merged, not replaced
    up = tm._ok(tm._call(tok, "change", {"action": "fleet_update", "fleet_id": fid,
                                         "items": [{"name": "T9", "current_use": 10}]}))
    assert up["fleet"]["n_items"] == 1

    fc = tm._ok(tm._call(tok, "analyse", {"action": "fleet_forecast", "fleet_id": fid, "start_date": "2027-06-01"}))
    assert fc["forecast"]["start_date"] == "2027-06-01"
    # B can't change A's fleet.
    assert "not found" in tm._err(tm._call(env.token[tm.B], "change", {"action": "fleet_update", "fleet_id": fid,
                                                                       "name": "Mine"})).lower()


def test_mcp_fleet_id_at_the_top_and_fleet_delete(env):  # noqa: F811 - env is a fixture
    """DSC-J03: fleet_create gives fleet_id at the top (as model_save gives model_id), keeping "fleet";
    change fleet_delete removes one, with its alerts; B can't delete A's."""
    from backend.tests import test_mcp as tm

    model = _make_model(env.db, tm.A)
    tok = env.token[tm.A]
    out = tm._ok(tm._call(tok, "change", {"action": "fleet_create", "name": "Pumps", "model_id": model.id,
                                          "items": [{"name": "U1", "current_use": 500}]}))
    fid = out["fleet_id"]
    assert fid == out["fleet"]["id"]
    up = tm._ok(tm._call(tok, "change", {"action": "fleet_update", "fleet_id": fid, "name": "Pumps 2"}))
    assert up["fleet_id"] == fid
    tm._ok(tm._call(tok, "change", {"action": "fleet_create_alert", "fleet_id": fid,
                                    "kind": "above", "threshold": 1}))
    assert "not found" in tm._err(tm._call(env.token[tm.B], "change",
                                           {"action": "fleet_delete", "fleet_id": fid})).lower()
    gone = tm._ok(tm._call(tok, "change", {"action": "fleet_delete", "fleet_id": fid}))
    assert gone == {"deleted": True, "fleet_id": fid, "name": "Pumps 2"}
    assert env.db.fleets.count_documents({"_id": fid}) == 0
    assert env.db.fleet_alerts.count_documents({"fleet_id": fid}) == 0
    assert "not found" in tm._err(tm._call(tok, "change", {"action": "fleet_delete", "fleet_id": fid})).lower()
