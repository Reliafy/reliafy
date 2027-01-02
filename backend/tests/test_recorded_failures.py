"""What counts as one failure, from what the jobs recorded (backend/maintenance/recorded_failures.py): the failure ranking
and Performance count the same ones at every level, and the evidence for life models is left as it is.

* A failure lasts from when it's found until it's repaired or taken off.
* So one job is one failure, and so is what one job found and a later one put right; what fails after a repair is another.
* Two failure modes named are two failures; what names none goes with what does.
* With nothing fitted the position itself failed, once the failure mode is named.

All synthetic data, counted by hand."""

import pytest

from backend.maintenance.failure_ranking import failure_ranking, unreported_failures
from backend.tests.test_maintenance_performance import _figure
from backend.tests.test_maintenance_performance_visits import _same_after_rebuild, m, today  # noqa: F401

YEAR = {"start": "2026-01-01", "end": "2026-10-10"}
FOUND = {"kind": "inspect", "finding": "found_failed"}


@pytest.fixture()
def plant(m, today):  # noqa: F811
    """A line of a pump with a seal inside it, and a fan with nothing fitted."""
    class P:
        line = m.create_position("Line")["id"]
        pump = m.create_position("Pump", parent_id=line)["id"]
        seal = m.create_position("Seal", parent_id=pump)["id"]
        fan = m.create_position("Fan", parent_id=line)["id"]
        all = (line, pump, seal, fan)
    for at in (P.pump, P.seal):
        m.fit(at, new_item={"name": f"Item at {m.position(at)['name']}"}, on="2026-01-01")
    today.set("2026-10-10")
    return P


def repair(mode=None, **kw):
    return {"kind": "repair", "failure_mode_text": mode, **kw}


def replaced(mode, name="New one"):
    return {"kind": "replace", "reason": "failure", "failure_mode_text": mode, "new_item": {"name": name}}


def job(m, at, on, *actions):  # noqa: F811
    return m.close_work_order(m.open_work_order(at, f"Job of {on}", type="corrective")["id"], on=on, actions=list(actions))


def counted(m, plant):  # noqa: F811
    """[(position, day, failure mode)] of every failure, the same by the ranking and by Performance at every level."""
    rows = {}
    for at in plant.all:
        ranked = failure_ranking(m, at, window="range", since=YEAR["start"], until=YEAR["end"])
        listed = m.performance_rows("availability", part="failures", key=at, limit=500, **YEAR)["rows"]
        assert len(listed) == ranked["totals"]["failures"] == _figure(m, "availability", position_id=at, **YEAR)["failures"]
        found = unreported_failures(m, at, YEAR["start"], YEAR["end"], limit=200)["failures"]
        rows[at] = sorted((x["position"]["name"], x["on"], x["failure_mode"]) for x in found)
        assert sorted((r["at"]["name"], r["date"]) for r in listed) == [x[:2] for x in rows[at]]
    for inner, outer in ((plant.seal, plant.pump), (plant.pump, plant.line), (plant.fan, plant.line)):
        assert set(rows[inner]) <= set(rows[outer])
    _same_after_rebuild(m, **YEAR)
    return rows[plant.line]


def test_one_job_that_found_it_failed_and_repaired_it_is_one_failure(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND, repair("Bearing worn"))
    assert counted(m, plant) == [("Pump", "2026-03-02", "Bearing worn")]
    by = failure_ranking(m, plant.line, group_by="failure_mode", window="range", since=YEAR["start"], until=YEAR["end"])
    assert {r["name"]: r["failures"] for r in by["rows"]} == {"Bearing worn": 1}  # and none with no failure mode given


def test_two_failure_modes_on_one_job_are_two(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND, repair("Bearing worn"), repair("Shaft bent"), repair("Bearing worn"))
    assert counted(m, plant) == [("Pump", "2026-03-02", "Bearing worn"), ("Pump", "2026-03-02", "Shaft bent")]
    # The one the inspection named and the one repaired, too.
    job(m, plant.pump, "2026-05-02", {**FOUND, "failure_mode_text": "Shaft bent"}, repair("Bearing worn"))
    assert [x for x in counted(m, plant) if x[1] == "2026-05-02"] == [("Pump", "2026-05-02", "Bearing worn"), ("Pump", "2026-05-02", "Shaft bent")]


def test_what_was_wrong_inside_it_is_the_same_failure_on_the_inner_asset(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND, repair("Leaking", position_id=plant.seal))
    assert counted(m, plant) == [("Seal", "2026-03-02", "Leaking")]
    # Beside each other isn't inside: a round that found two things failed found two failures.
    job(m, plant.line, "2026-05-02", repair("Leaking", position_id=plant.seal), repair("Belt slipping", position_id=plant.fan))
    assert [x for x in counted(m, plant) if x[1] == "2026-05-02"] == [("Fan", "2026-05-02", "Belt slipping"), ("Seal", "2026-05-02", "Leaking")]


def test_found_on_one_job_and_repaired_on_the_next_is_one_dated_when_it_was_found(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND)
    assert counted(m, plant) == [("Pump", "2026-03-02", None)]
    job(m, plant.pump, "2026-06-20", repair("Bearing worn"))  # months later, however long the gap
    assert counted(m, plant) == [("Pump", "2026-03-02", "Bearing worn")]
    job(m, plant.pump, "2026-06-25", repair("Bearing worn"))  # it's been repaired since: another failure
    assert counted(m, plant) == [("Pump", "2026-03-02", "Bearing worn"), ("Pump", "2026-06-25", "Bearing worn")]


def test_the_job_raised_for_a_finding_can_say_what_failed_inside_it(m, plant):  # noqa: F811
    found = job(m, plant.pump, "2026-03-02", FOUND)
    raised = m.raise_follow_up(found["id"], found["follow_ups"][0]["key"])
    m.close_work_order(raised["id"], on="2026-03-09", actions=[repair("Leaking", position_id=plant.seal)])
    assert counted(m, plant) == [("Seal", "2026-03-02", "Leaking")]
    # A job that wasn't raised for it is another failure of the seal's.
    job(m, plant.pump, "2026-05-02", FOUND)
    job(m, plant.seal, "2026-05-09", repair("Leaking"))
    assert counted(m, plant)[1:] == [("Seal", "2026-03-02", "Leaking"), ("Seal", "2026-05-09", "Leaking")]


@pytest.mark.parametrize("mode", [None, "Bearing worn"])
def test_a_repair_in_between_makes_two_failures_of_one_item(m, plant, mode):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND, repair(mode))
    job(m, plant.pump, "2026-07-01", replaced("Shaft bent"))
    assert counted(m, plant) == [("Pump", "2026-03-02", mode), ("Pump", "2026-07-01", "Shaft bent")]


def test_found_failed_left_and_then_taken_off_is_one_whatever_the_gap(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-01-05", FOUND)
    job(m, plant.pump, "2026-04-05", FOUND)  # still failed
    job(m, plant.pump, "2026-09-30", replaced("Shaft bent"))
    assert counted(m, plant) == [("Pump", "2026-01-05", "Shaft bent")]
    # What went in since is another item, and it can fail too.
    job(m, plant.pump, "2026-10-05", FOUND)
    assert counted(m, plant) == [("Pump", "2026-01-05", "Shaft bent"), ("Pump", "2026-10-05", None)]


def test_found_failed_again_after_a_repair_is_another(m, plant):  # noqa: F811
    for on in ("2026-02-01", "2026-04-01"):
        job(m, plant.pump, on, FOUND, repair())
    assert counted(m, plant) == [("Pump", "2026-02-01", None), ("Pump", "2026-04-01", None)]
    figure = _figure(m, "availability", **YEAR)
    assert (figure["unnamed"], figure["left_out"]) == (0, None)  # each repair is of what was found


def test_with_nothing_fitted_a_named_failure_counts_on_the_position(m, plant):  # noqa: F811
    job(m, plant.fan, "2026-02-01", repair("Belt slipping"))
    job(m, plant.fan, "2026-03-01", {**FOUND, "failure_mode_text": "Belt slipping"}, repair("Belt slipping"))  # one job
    job(m, plant.fan, "2026-04-01", {**FOUND, "failure_mode_text": "Noisy"})
    assert counted(m, plant) == [("Fan", "2026-02-01", "Belt slipping"), ("Fan", "2026-03-01", "Belt slipping"), ("Fan", "2026-04-01", "Noisy")]
    job(m, plant.fan, "2026-05-01", replaced("Noisy"))  # what was found in April, put right by a new one
    assert len(counted(m, plant)) == 3
    job(m, plant.fan, "2026-06-01", replaced("Noisy", "Third"))  # that one failed: taken off as any item is
    assert counted(m, plant)[3:] == [("Fan", "2026-06-01", "Noisy")]
    # The evidence for a life model has only lives it knows the start of: the second fan's.
    assert [(r["from"], r["c"], r["failure_mode"]) for r in m.life_data(plant.fan)] == [("2026-05-01", 0, "Noisy"), ("2026-06-01", 1, None)]


def test_with_nothing_fitted_and_no_failure_mode_it_is_said_until_a_repair_names_one(m, plant):  # noqa: F811
    job(m, plant.fan, "2026-02-01", FOUND)
    assert counted(m, plant) == []
    figure = _figure(m, "availability", **YEAR)
    assert figure["unnamed"] == 1 and figure["notes"][-1] == (
        "1 inspection that found something failed named no failure mode, so it isn't counted as a failure here.")
    [row] = m.performance_rows("availability", part="unnamed", **YEAR)["rows"]
    assert (row["at"]["name"], row["text"]) == ("Fan", "Found failed at an inspection, with no failure mode named")
    job(m, plant.pump, "2026-02-02", repair())
    assert _figure(m, "availability", **YEAR)["notes"][-1] == (
        "1 repair and 1 inspection that found something failed named no failure mode, so they aren't counted as failures here.")
    job(m, plant.fan, "2026-02-10", repair("Belt slipping"))
    assert counted(m, plant) == [("Fan", "2026-02-01", "Belt slipping")]
    assert _figure(m, "availability", **YEAR)["unnamed"] == 1


def test_on_a_visits_job_the_failure_mode_says_which_asset(m, plant):  # noqa: F811
    yard = m.create_location("Yard")["id"]
    m.update_position(plant.line, location_id=yard)
    tasks = [m.create_task(at, "Look at it", 1, "months")["id"] for at in (plant.fan, plant.pump)]
    m.create_package("Round", location_id=yard, every=1, unit="months", day=1, tasks=tasks)
    [wo] = [w["id"] for w in m.generate(30)["work_orders"]]
    for task in tasks:
        m.mark_line(wo, task, "done")
    m.close_work_order(wo, on="2026-10-10", actions=[repair("Belt slipping", position_id=plant.fan)])
    assert counted(m, plant) == [("Fan", "2026-10-10", "Belt slipping")]
    with pytest.raises(Exception, match="would split that history"):  # so it goes on saying which
        m.move_failure_mode(m.position(plant.fan)["failure_modes"][0]["id"], m.create_position("Blower")["id"])


def test_a_visits_repair_that_says_neither_which_asset_nor_what_failed_is_listed_where_the_job_is(m, plant):  # noqa: F811
    yard = m.create_location("Yard")["id"]
    m.update_position(plant.line, location_id=yard)
    rig = m.create_position("Rig", parent_id=plant.line)["id"]
    tasks = [m.create_task(at, "Look at it", 1, "months")["id"] for at in (plant.fan, rig)]
    m.create_package("Round", location_id=yard, every=1, unit="months", day=1, tasks=tasks)
    [wo] = [w["id"] for w in m.generate(30)["work_orders"]]
    for task in tasks:
        m.mark_line(wo, task, "done")
    m.close_work_order(wo, on="2026-10-10", actions=[repair(position_id=plant.fan)])
    [row] = m.performance_rows("availability", part="unnamed", **YEAR)["rows"]
    assert (row["work_order"]["id"], row["at"]["name"]) == (wo, "Yard")
    assert _figure(m, "availability", position_id=plant.fan, **YEAR)["unnamed"] == 1  # it may have been this one
    assert _figure(m, "availability", position_id=plant.pump, **YEAR)["unnamed"] == 0


def test_a_report_within_fourteen_days_is_still_the_same_failure(m, plant):  # noqa: F811
    job(m, plant.pump, "2026-03-02", FOUND)
    job(m, plant.pump, "2026-05-02", repair("Bearing worn"))
    m.file_failure_report(plant.pump, "Bearing noisy", occurred_on="2026-03-10")
    ranked = failure_ranking(m, plant.pump, window="range", since=YEAR["start"], until=YEAR["end"])["totals"]
    assert (ranked["failures"], ranked["reports"], ranked["merged"]) == (1, 1, 1)
    # Three weeks after a repair, it's another.
    m.file_failure_report(plant.pump, "Bearing noisy", occurred_on="2026-05-24")
    assert failure_ranking(m, plant.pump, window="range", since=YEAR["start"], until=YEAR["end"])["totals"]["failures"] == 2


def test_the_evidence_for_life_models_counts_lives_as_it_did(m, plant):  # noqa: F811
    """One life an item, to its first failure: what fails again after a repair isn't another life."""
    job(m, plant.pump, "2026-03-02", FOUND, repair("Bearing worn"))
    job(m, plant.pump, "2026-07-01", replaced("Shaft bent"))
    assert len(counted(m, plant)) == 2
    [first, second] = m.life_data(plant.pump)
    assert (first["found_failed"]["on"], first["failure_mode"], first["status"]) == ("2026-03-02", "Shaft bent", "failed")
    assert (second["c"], second["status"]) == (1, "still fitted")
