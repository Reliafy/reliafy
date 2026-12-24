"""Reliafy Maintenance: work packages. Tasks done together on one visit raise one
work order per visit; layers add lines on some visits (the first Saturday of the
month); a covering task leaves another off; lines not done stay owed; a missed
visit keeps one work order open and gains lines. All synthetic data."""

from datetime import date

import pytest

from backend.maintenance import service
from backend.maintenance.schedule import Cadence
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    """The workspace's today, set by the test: today.set("2026-11-09")."""
    class Clock:
        day = date(2026, 11, 9)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-pk", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m, type_):
    return [e for e in m.s.events(m.org, 500) if e["type"] == type_]


# ---- the cadence -----------------------------------------------------------------------

def test_cadence_patterns():
    sat = Cadence(1, "weeks", "2026-11-02", weekday="saturday")
    assert [d.isoformat() for d in sat.dates("2026-11-01", "2026-11-30")] == [
        "2026-11-07", "2026-11-14", "2026-11-21", "2026-11-28"]
    first = Cadence(1, "months", "2026-11-01", weekday="Saturday", nth=1)
    assert [d.isoformat() for d in first.dates("2026-11-01", "2027-02-28")] == [
        "2026-11-07", "2026-12-05", "2027-01-02", "2027-02-06"]
    assert first.includes("2026-12-05") and not first.includes("2026-12-12")
    quarterly = Cadence(3, "months", "2026-12-01", weekday="Saturday", nth=1)
    assert [d.isoformat() for d in quarterly.dates("2026-12-01", "2027-07-31")] == [
        "2026-12-05", "2027-03-06", "2027-06-05"]
    thirtieth = Cadence(1, "months", "2027-01-01", day=30)
    assert [d.isoformat() for d in thirtieth.dates("2027-01-01", "2027-03-31")] == [
        "2027-01-30", "2027-02-28", "2027-03-30"]
    monthly = Cadence(1, "months", "2027-01-31")
    assert monthly.after("2027-01-31").isoformat() == "2027-02-28" and monthly.number("2027-03-31") == 3
    assert Cadence(10, "days", "2026-11-01").after("2026-11-01").isoformat() == "2026-11-11"
    with pytest.raises(ValueError):
        Cadence(1, "months", "2026-11-01", weekday="Saturday")  # which Saturday?
    with pytest.raises(ValueError):
        Cadence(1, "weeks", "2026-11-01", day=3)


# ---- the scenario: a lagoon tree ------------------------------------------------------------

WEEKLY_EACH = 3  # 6 positions × 3 = 18 weekly tasks
MONTHLY = 10


def _plant(m):
    """A lagoon with six positions: 18 weekly tasks, 10 monthly, 3 quarterly extras
    (one of which covers a monthly one)."""
    lagoon = m.create_position("Lagoon")["id"]
    groups = {name: m.create_position(name, parent_id=lagoon)["id"] for name in ("Filtration", "Dosing", "Surrounds")}
    positions = {
        "Sand filter": groups["Filtration"], "Circulation pump": groups["Filtration"],
        "Chlorinator": groups["Dosing"], "Acid doser": groups["Dosing"],
        "Fence": groups["Surrounds"], "Gate": groups["Surrounds"]}
    pids = {name: m.create_position(name, parent_id=parent)["id"] for name, parent in positions.items()}
    weekly = []
    for name, pid in pids.items():
        for k in range(WEEKLY_EACH):
            weekly.append(m.create_task(pid, f"{name} weekly check {k + 1}", 1, "weeks",
                                        checklist=["Look", "Record"] if k == 0 else None)["id"])
    monthly = [m.create_task(pids[list(pids)[k % 6]], f"Monthly test {k + 1}", 1, "months")["id"]
               for k in range(MONTHLY - 1)]
    cell = m.create_task(pids["Chlorinator"], "Clean chlorinator cell", 1, "months")["id"]
    monthly.append(cell)
    quarterly = [m.create_task(pids["Circulation pump"], "Grease pump bearings", 3, "months")["id"],
                 m.create_task(pids["Sand filter"], "Backwash valve service", 3, "months")["id"]]
    overhaul = m.create_task(pids["Chlorinator"], "Chlorinator overhaul", 3, "months")["id"]
    quarterly.append(overhaul)
    return {"lagoon": lagoon, "pids": pids, "weekly": weekly, "monthly": monthly, "quarterly": quarterly,
            "cell": cell, "overhaul": overhaul}


def _packages(m, plant):
    weekly = m.create_package("Lagoon weekly check", position_id=plant["lagoon"], every=1, unit="weeks",
                              weekday="Saturday", anchor="2026-11-02", tolerance=1, tasks=plant["weekly"])
    monthly = m.create_package("Lagoon monthly check", parent_id=weekly["id"], every=1, unit="months",
                               weekday="Saturday", nth=1, anchor="2026-11-01", tasks=plant["monthly"])
    quarterly = m.create_package(
        "Lagoon quarterly check", parent_id=monthly["id"], every=3, unit="months", weekday="Saturday", nth=1,
        anchor="2026-12-01",
        tasks=[*plant["quarterly"][:2], {"task_id": plant["overhaul"], "suppresses": [plant["cell"]]}])
    return weekly, monthly, quarterly


def _tick_all(m, wo_id, but=()):
    wo = m.work_order(wo_id)
    for line in wo["lines"]:
        if line["task_id"] not in but:
            m.check_item(wo_id, line["index"])


def _package_wos(result):
    return [w for w in result["work_orders"] if w.get("package")]


def test_old_workspace_generates_as_before(m):
    """No packages: one work order per due task, the result as it always was."""
    plant = _plant(m)
    result = m.generate(14)
    assert set(result) == {"work_orders", "skipped"}
    assert len(result["work_orders"]) == len(plant["weekly"])  # the weekly ones fall due within 14 days
    assert all(w["task"] for w in result["work_orders"])
    assert {e["type"] for e in m.s.events(m.org, 500)} >= {"work_order.opened"}
    assert not _events(m, "work_order.package_opened")
    _same_after_rebuild(m)


def test_weekly_package_raises_one_work_order_and_layers_join_it(m, today):
    plant = _plant(m)
    weekly, monthly, quarterly = _packages(m, plant)
    assert weekly["cadence"]["text"] == "every Saturday"
    assert monthly["cadence"]["text"] == "the first Saturday of every month"
    assert quarterly["cadence"]["text"] == "the first Saturday of every 3 months"
    _same_after_rebuild(m)

    # Mon 9 Nov: the next visit is Sat 14 Nov: one work order with the 18 weekly lines.
    result = m.generate(14)
    [wo] = _package_wos(result)
    assert len(result["work_orders"]) == 1  # not 18, and no member raised on its own
    assert result["packages"][0]["visit_on"] == "2026-11-14"
    assert len(wo["lines"]) == 18 and wo["visit_on"] == "2026-11-14" and wo["package"]["id"] == weekly["id"]
    assert wo["task"] is None and len(wo["tasks"]) == 18
    # The checklist is one flat list: a line per task, then its steps.
    first = wo["lines"][0]
    assert wo["checklist"][first["index"]]["task_id"] == first["task_id"]
    assert [wo["checklist"][i]["text"] for i in first["steps"]] == ["Look", "Record"]
    assert m.generate(14)["work_orders"] == []  # one open per package
    _same_after_rebuild(m)

    for visit in ("2026-11-14", "2026-11-21", "2026-11-28"):
        today.set(visit)
        wo = m.work_orders("open")[0]
        assert wo["visit_on"] == visit
        _tick_all(m, wo["id"])
        closed = m.close_work_order(wo["id"])
        assert closed["status"] == "closed"
        made = m.generate(14)["work_orders"]
        assert len(made) == 1

    # Sat 5 Dec is the first Saturday, and the first quarterly one: the same work order
    # carries the monthly and quarterly lines, without the cell clean the overhaul covers.
    [wo] = m.work_orders("open")
    detail = m.work_order(wo["id"])
    assert detail["visit_on"] == "2026-12-05"
    on = {line["task_id"] for line in detail["lines"]}
    assert set(plant["weekly"]) <= on
    assert set(plant["monthly"]) - on == {plant["cell"]}
    assert set(plant["quarterly"]) <= on
    assert len(detail["lines"]) == 18 + 9 + 3
    assert {line["package"]["id"] for line in detail["lines"]} == {weekly["id"], monthly["id"], quarterly["id"]}
    _same_after_rebuild(m)

    today.set("2026-12-05")
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    cell = m._task_view(m.s.node(m.org, plant["cell"]))
    assert cell["last_done"] is None  # covered, not done
    assert cell["next_due"] == "2027-01-02" and not cell["overdue"]
    today.set("2026-12-07")
    assert not m._task_view(m.s.node(m.org, plant["cell"]))["overdue"]
    grease = m._task_view(m.s.node(m.org, plant["quarterly"][0]))
    assert grease["last_done"] == "2026-12-05" and grease["next_due"] == "2027-03-06"
    assert grease["package"]["id"] == quarterly["id"] and grease["due_by"] == "package"
    _same_after_rebuild(m)


def test_missed_visit_keeps_one_work_order_and_adds_lines(m, today):
    today.set("2026-12-14")  # Monday after the first Saturday
    plant = _plant(m)
    weekly, monthly, _ = _packages(m, plant)
    [wo] = _package_wos(m.generate(14))
    assert wo["visit_on"] == "2026-12-19"
    today.set("2026-12-19")
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    today.set("2026-12-21")
    [wo] = _package_wos(m.generate(14))
    assert wo["visit_on"] == "2026-12-26" and len(wo["lines"]) == 18

    # On Sunday it's still on time; on Mon 28 Dec it's late (Saturday, with Sunday still fine).
    today.set("2026-12-27")
    assert m.tree()[0]["inside"]["overdue"] == 0
    assert not m.work_orders("open")[0]["late"]
    today.set("2026-12-28")
    assert m.tree()[0]["inside"]["overdue"] == 18
    listed = m.packages()
    top = next(p for p in listed["packages"] if p["id"] == weekly["id"])
    assert top["open_work_order"]["late"] and top["open_work_order"]["days_late"] == 1
    assert top["open_work_order"]["visits_missed"] == 1 and listed["late"] == 1
    assert m.work_orders("open")[0]["late"]
    overdue = m._task_view(m.s.node(m.org, plant["weekly"][0]))
    assert overdue["overdue"] and overdue["next_due"] == "2026-12-26"
    assert m.generate(14)["work_orders"] == []

    # Sat 2 Jan (the first Saturday) comes and it's still open: the monthly lines join it.
    today.set("2027-01-02")
    result = m.generate(14)
    assert result["work_orders"] == [] and len(m.work_orders("open")) == 1
    [added] = result["lines_added"]
    assert added["work_order"]["id"] == wo["id"] and added["lines"] == MONTHLY and added["through"] == "2027-01-02"
    detail = m.work_order(wo["id"])
    assert len(detail["lines"]) == 18 + MONTHLY and detail["covers_to"] == "2027-01-02"
    assert m.generate(14)["lines_added"] == []  # once
    _same_after_rebuild(m)

    # Closed on Sunday 3 Jan with two lines not done: they stay due and go on the next one.
    today.set("2027-01-03")
    skipped_weekly, skipped_monthly = plant["weekly"][4], plant["monthly"][2]
    _tick_all(m, wo["id"], but=(skipped_weekly, skipped_monthly))
    with pytest.raises(Invalid, match="Say whether each line"):
        m.close_work_order(wo["id"])
    with pytest.raises(Invalid, match="reason"):
        m.close_work_order(wo["id"], not_done=[{"task_id": skipped_weekly}, {"task_id": skipped_monthly}])
    m.close_work_order(wo["id"], not_done=[{"task_id": skipped_weekly, "reason": "no access"},
                                           {"task_id": skipped_monthly, "reason": "reagent out"}])
    detail = m.work_order(wo["id"])
    assert {r["task_id"] for r in detail["released"]} == {skipped_weekly, skipped_monthly}
    assert skipped_monthly not in {t["id"] for t in detail["tasks"]}
    done = m._task_view(m.s.node(m.org, plant["monthly"][0]))
    assert done["last_done"] == "2027-01-03"
    owed = m._task_view(m.s.node(m.org, skipped_monthly))
    # Each stays due from its own visit, though it goes on the next one (9 Jan): the monthly line from
    # Sat 2 Jan, with Sunday still fine; the weekly one from 26 Dec, late since.
    assert owed["last_done"] is None and owed["next_due"] == "2027-01-02" and owed["overdue"] is False
    assert owed["scheduled_due"] == "2027-01-09"
    weekly_owed = m._task_view(m.s.node(m.org, skipped_weekly))
    assert weekly_owed["next_due"] == "2026-12-26" and weekly_owed["overdue"] is True
    _same_after_rebuild(m)

    # The next visit is the next Saturday after the close: the one that came while it was open is done.
    [nxt] = _package_wos(m.generate(14))
    assert nxt["visit_on"] == "2027-01-09"
    on = {line["task_id"] for line in nxt["lines"]}
    assert skipped_monthly in on and skipped_weekly in on and plant["monthly"][0] not in on
    assert len(on) == 18 + 1
    today.set("2027-01-09")
    _tick_all(m, nxt["id"])
    m.close_work_order(nxt["id"])
    assert not m.s.node(m.org, skipped_monthly)["last_done"] < "2027-01-09"
    assert not m._owed(m.s.node(m.org, skipped_monthly))
    _same_after_rebuild(m)


def test_findings_at_a_line_position_build_the_life_data(m, today):
    plant = _plant(m)
    pump = plant["pids"]["Circulation pump"]
    m.fit(pump, new_item={"name": "Pump", "serial": "P1"}, on="2026-01-01")
    weekly, _, _ = _packages(m, plant)
    [wo] = _package_wos(m.generate(14))
    assert {"id": pump, "name": "Circulation pump"} in [
        {k: p[k] for k in ("id", "name")} for p in m.work_order(wo["id"])["line_positions"]]
    today.set("2026-11-14")
    _tick_all(m, wo["id"])
    with pytest.raises(Invalid, match="line"):
        m.close_work_order(wo["id"], [{"kind": "inspect", "finding": "ok", "position_id": plant["lagoon"] + "x"}])
    m.close_work_order(wo["id"], [{"kind": "replace", "position_id": pump, "failure_mode_text": "Seal leak",
                                   "new_item": {"name": "Pump", "serial": "P2"}}])
    rows = m.life_data(pump)
    assert [r["c"] for r in rows] == [0, 1] and rows[0]["failure_mode"] == "Seal leak"
    _same_after_rebuild(m)


def test_one_home_package_and_what_can_join(m):
    plant = _plant(m)
    weekly, _, _ = _packages(m, plant)
    other = m.create_position("Shed")["id"]
    with pytest.raises(Invalid, match="already in Lagoon weekly check"):
        m.create_package("Again", position_id=plant["lagoon"], tasks=[plant["weekly"][0]])
    shed_task = m.create_task(other, "Sweep shed", 1, "weeks")["id"]
    # The shed is another asset: a package's tasks are all on one asset.
    with pytest.raises(Invalid, match="Sweep shed is on Shed, another asset: a package's tasks are all on one asset"):
        m.add_package_task(weekly["id"], shed_task)
    counter = m.add_point(plant["pids"]["Circulation pump"], "Run hours", kind="counter", unit="hours")
    by_use = m.create_task(plant["pids"]["Circulation pump"], "Pump service", 500, "hours",
                           point_id=counter["id"])["id"]
    with pytest.raises(Invalid, match="by use"):
        m.add_package_task(weekly["id"], by_use)
    with pytest.raises(Invalid, match="isn't one of"):
        m.create_package("Odd layer", parent_id=weekly["id"], every=1, unit="months", day=15)
    with pytest.raises(Invalid):
        m.update_package(weekly["id"], timing="from_last_visit")  # it has layers


def test_package_events_project_and_replay(m, today):
    plant = _plant(m)
    pkg = m.create_package("Fence walk", position_id=plant["pids"]["Fence"], every=2, unit="weeks",
                           weekday="Saturday", tasks=plant["weekly"][12:14])
    _same_after_rebuild(m)
    m.add_package_task(pkg["id"], plant["weekly"][14], visit_rule="nth", every_nth=2)
    node = m.s.node(m.org, pkg["id"])
    assert node["members"][-1] == {"task_id": plant["weekly"][14], "visit_rule": "nth", "every_nth": 2}
    _same_after_rebuild(m)
    m.update_package(pkg["id"], name="Fence and gate walk", tolerance=2,
                     tasks=[{"task_id": plant["weekly"][12], "suppresses": [plant["weekly"][13]]}])
    node = m.s.node(m.org, pkg["id"])
    assert node["name"] == "Fence and gate walk" and node["tolerance"] == {"amount": 2, "unit": "days"}
    _same_after_rebuild(m)
    removed = m.remove_package_task(pkg["id"], plant["weekly"][14])
    assert removed["removed"]["task_id"] == plant["weekly"][14]
    assert plant["weekly"][14] not in {t["task_id"] for t in removed["tasks"]}
    assert m._task_view(m.s.node(m.org, plant["weekly"][14])).get("package") is None
    _same_after_rebuild(m)
    paused = m.pause_package(pkg["id"], "fence contractor on site")
    assert paused["status"] == "paused"
    assert paused["flags"] == ["no_return_date"]
    # Paused: its tasks are held, neither raised on their own nor overdue.
    made = m.generate(14)["work_orders"]
    assert not {w["task"]["id"] for w in made if w.get("task")} & set(plant["weekly"][12:14])
    held = m._task_view(m.s.node(m.org, plant["weekly"][12]))
    assert held["held"] and not held["overdue"] and held["next_due"] is None
    _same_after_rebuild(m)
    assert m.resume_package(pkg["id"])["status"] == "active"
    _same_after_rebuild(m)
    m.retire_package(pkg["id"])
    assert m.package(pkg["id"])["status"] == "retired"
    assert m.create_package("Fence again", position_id=plant["pids"]["Fence"], tasks=[plant["weekly"][12]])
    with pytest.raises(Invalid, match="joined Fence again"):
        m.restore_package(pkg["id"])
    _same_after_rebuild(m)
    m.remove_package_task(m.packages()["packages"][0]["id"], plant["weekly"][12])
    restored = m.restore_package(pkg["id"])
    assert restored["status"] == "active" and restored["task_count"] == 2
    assert m._task_view(m.s.node(m.org, plant["weekly"][12]))["package"]["id"] == pkg["id"]
    _same_after_rebuild(m)


def test_from_last_visit_counts_from_the_close(m, today):
    plant = _plant(m)
    pkg = m.create_package("Gate check", position_id=plant["pids"]["Gate"], timing="from_last_visit", every=10,
                           unit="days", tasks=plant["weekly"][15:18])
    [wo] = _package_wos(m.generate(14))
    assert wo["visit_on"] == "2026-11-09"
    today.set("2026-11-12")
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    assert m.package(pkg["id"])["next_visit"] == "2026-11-22"
    _same_after_rebuild(m)


def test_propose_groups_by_cadence_area_and_trade_and_saves_nothing(m):
    plant = _plant(m)
    sixth = m.create_task(plant["pids"]["Acid doser"], "Calibrate probe", 4, "weeks")
    count = m.s.event_count(m.org)
    out = m.propose_packages(position_id=plant["lagoon"])
    assert m.s.event_count(m.org) == count and out["saved"] is False
    by = {d["cadence"]: d for d in out["drafts"]}
    assert len(by["weekly"]["tasks"]) == 18 and by["weekly"]["name"] == "Lagoon weekly check"
    assert by["weekly"]["create"]["position_id"] == plant["lagoon"]
    assert len(by["monthly"]["tasks"]) == MONTHLY + 1
    assert any("Mixes 1 months, 4 weeks" in w for w in by["monthly"]["warnings"])
    assert len(by["quarterly"]["tasks"]) == 3
    assert sixth["id"] in by["monthly"]["create"]["tasks"]
    # A ready create makes it.
    made = m.create_package(**by["weekly"]["create"])
    assert made["task_count"] == 18
    again = m.propose_packages(position_id=plant["lagoon"])
    assert "weekly" not in {d["cadence"] for d in again["drafts"]} and again["already_in_packages"] == 18


def test_lines_marked_during_the_visit_are_saved_and_used_at_close(m, today):
    plant = _plant(m)
    pump = plant["pids"]["Circulation pump"]
    m.fit(pump, new_item={"name": "Pump", "serial": "P1"}, on="2026-01-01")
    _packages(m, plant)
    [wo] = _package_wos(m.generate(14))
    today.set("2026-11-14")
    lines = {line["task_id"]: line for line in wo["lines"]}
    skipped, problem = plant["weekly"][0], next(t for t, line in lines.items() if line.get("position_id") == pump)
    marks = len(_events(m, "work_order.line_marked"))
    out = m.mark_line(wo["id"], skipped, "not_done", reason="gate locked")
    assert out["marked"]["state"] == "not_done" and out["previous"] == {"state": "todo"}
    _same_after_rebuild(m)
    m.mark_line(wo["id"], skipped, "not_done", reason="gate locked")  # the same mark again: nothing new
    assert len(_events(m, "work_order.line_marked")) == marks + 1
    m.mark_line(wo["id"], skipped, "not_done", reason="gate locked, no key")  # overwrites
    finding = {"kind": "replace", "failure_mode_text": "Seal leak", "new_item": {"name": "Pump", "serial": "P2"}}
    m.mark_line(wo["id"], problem, "problem", finding=finding)
    with pytest.raises(Invalid, match="finding"):
        m.mark_line(wo["id"], problem, "problem")
    with pytest.raises(Invalid, match="reason"):
        m.mark_line(wo["id"], skipped, "not_done")
    other = plant["weekly"][6]
    m.mark_line(wo["id"], other, "done")
    m.mark_line(wo["id"], other, "todo")  # cleared
    detail = m.work_order(wo["id"])
    states = {line["task_id"]: line for line in detail["lines"]}
    assert states[skipped]["state"] == "not_done" and states[skipped]["reason"] == "gate locked, no key"
    assert states[problem]["state"] == "problem" and states[problem]["done"]
    assert states[other]["state"] == "todo" and not states[other]["done"]
    _same_after_rebuild(m)

    # Another device (or the same one after a refresh) closes it: the saved marks count.
    phone = Maintenance(m.s, m.org, "field")
    for line in phone.work_order(wo["id"])["lines"]:
        if line["state"] == "todo" and line["task_id"] != skipped:
            phone.check_item(wo["id"], line["index"])
    closed = phone.close_work_order(wo["id"])
    assert [r["task_id"] for r in closed["released"]] == [skipped]
    assert closed["released"][0]["reason"] == "gate locked, no key"
    assert [a["kind"] for a in closed["actions"]] == ["replace"]
    rows = phone.life_data(pump)
    assert [r["c"] for r in rows] == [0, 1] and rows[0]["failure_mode"] == "Seal leak"
    assert phone.s.node(m.org, problem)["last_done"] == "2026-11-14"
    assert phone.s.node(m.org, skipped)["last_done"] is None
    _same_after_rebuild(m)


def test_a_saved_mark_still_needs_the_other_lines_answered(m, today):
    plant = _plant(m)
    _packages(m, plant)
    [wo] = _package_wos(m.generate(14))
    m.mark_line(wo["id"], plant["weekly"][0], "not_done", reason="rain")
    with pytest.raises(Invalid, match="Say whether each line"):
        m.close_work_order(wo["id"])
    m.mark_line(wo["id"], plant["weekly"][0], "todo")
    assert m.work_order(wo["id"])["lines"][0]["state"] == "todo"
    with pytest.raises(Invalid, match="work package"):
        plain = m.open_work_order(plant["lagoon"], "Leak")
        m.mark_line(plain["id"], plant["weekly"][0], "done")


# ---- pausing, seasons and equipment out of service -------------------------------------------

def test_a_pause_freezes_the_open_work_order_and_ends_by_itself(m, today):
    plant = _plant(m)
    weekly, _, _ = _packages(m, plant)
    [wo] = _package_wos(m.generate(14))  # Sat 14 Nov
    today.set("2026-11-16")
    assert m.work_orders("open")[0]["late"] and m.work_orders("open")[0]["days_late"] == 1
    with pytest.raises(Invalid, match="reason"):
        m.pause_package(weekly["id"], "", until="2026-11-30")
    paused = m.pause_package(weekly["id"], "lagoon drained for repairs", until="2026-11-30")
    assert paused["status"] == "paused" and paused["pause"]["text"] == "paused until 30 Nov 2026"
    assert paused["flags"] == [] and paused["open_work_order"]["paused"]
    frozen = m.work_orders("open")[0]
    assert frozen["paused"] and not frozen["late"] and frozen["days_late"] == 0 and frozen["visits_missed"] == 0
    assert m.packages()["late"] == 0
    assert not m._task_view(m.s.node(m.org, plant["weekly"][0]))["overdue"]
    _same_after_rebuild(m)
    today.set("2026-11-25")
    assert m.generate(14)["work_orders"] == [] and m.generate(14)["lines_added"] == []
    assert m.tree()[0]["inside"]["overdue"] == 0

    # Back by itself on the return date; the late clock carries on from then.
    today.set("2026-11-30")
    back = m.package(weekly["id"])
    assert back["status"] == "active" and back["flags"] == ["past_return_date"]
    wo_now = m.work_orders("open")[0]
    assert wo_now["late"] and not wo_now["paused"]
    assert wo_now["days_late"] == 1 and wo_now["visits_missed"] == 1  # the paused days and visits don't count
    assert m.resume_package(weekly["id"])["flags"] == []  # acknowledged
    _same_after_rebuild(m)


def test_an_open_ended_pause_is_flagged_and_holds_its_tasks(m, today):
    plant = _plant(m)
    weekly, _, _ = _packages(m, plant)
    paused = m.pause_package(weekly["id"], "contractor on site")
    assert paused["flags"] == ["no_return_date"] and paused["pause"]["text"] == "paused, with no return date"
    today.set("2027-03-01")
    assert m.generate(14)["work_orders"] == []
    held = m._task_view(m.s.node(m.org, plant["monthly"][0]))
    assert held["held"] and held["next_due"] is None and not held["overdue"]
    with pytest.raises(Invalid, match="paused already"):
        m.pause_package(weekly["id"], "again")
    _same_after_rebuild(m)


def _paused_through_december(m, today, full_visit):
    plant = _plant(m)
    weekly, _, _ = _packages(m, plant)
    nth = m.create_task(plant["pids"]["Gate"], "Oil gate hinges", 1, "months")["id"]
    m.add_package_task(weekly["id"], nth, visit_rule="nth", every_nth=4)  # visits 1, 5, 9: 7 Nov, 5 Dec, 2 Jan
    [wo] = _package_wos(m.generate(14))
    today.set("2026-11-14")
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    today.set("2026-11-15")
    m.pause_package(weekly["id"], "algae bloom", until="2026-12-14", full_visit=full_visit)
    assert m.generate(14)["work_orders"] == []
    today.set("2026-12-14")
    [back] = _package_wos(m.generate(14))
    return plant, nth, back


def test_the_first_visit_back_is_a_full_one(m, today):
    plant, nth, back = _paused_through_december(m, today, full_visit=True)
    assert back["visit_on"] == "2026-12-19"  # the paused visits aren't made up
    on = {line["task_id"] for line in back["lines"]}
    # The 5 Dec first-Saturday lines (monthly, quarterly; the covered cell clean left off) and the
    # every-4th task whose turn fell in the pause.
    assert set(plant["monthly"]) - on == {plant["cell"]} and set(plant["quarterly"]) <= on and nth in on
    assert len(on) == 18 + 9 + 3 + 1
    _same_after_rebuild(m)
    today.set("2026-12-19")
    _tick_all(m, back["id"])
    m.close_work_order(back["id"])
    [nxt] = _package_wos(m.generate(14))
    assert len(nxt["lines"]) == 18  # only the first visit back is full


def test_without_a_full_visit_it_carries_on(m, today):
    plant, nth, back = _paused_through_december(m, today, full_visit=False)
    assert back["visit_on"] == "2026-12-19" and len(back["lines"]) == 18
    _same_after_rebuild(m)


def test_a_season_raises_only_in_season_and_is_never_late_outside_it(m, today):
    plant = _plant(m)
    with pytest.raises(Invalid):
        m.create_package("Bad", position_id=plant["lagoon"], season={"months": [13]})
    summer = m.create_package("Lagoon summer check", position_id=plant["lagoon"], unit="weeks",
                              weekday="Saturday", tolerance=1, tasks=plant["weekly"],
                              season={"start": "12-01", "end": "02-28"})
    assert summer["season"]["text"] == "from 1 Dec to 28 Feb" and not summer["in_season"]
    assert summer["next_visit"] == "2026-12-05"
    assert m.generate(14)["work_orders"] == []
    view = m._task_view(m.s.node(m.org, plant["weekly"][0]))
    assert view["next_due"] == "2026-12-05" and not view["overdue"]
    _same_after_rebuild(m)
    today.set("2027-02-22")
    [wo] = _package_wos(m.generate(14))
    assert wo["visit_on"] == "2026-12-05"  # nothing was raised since: still to do, once for them all
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    [wo] = _package_wos(m.generate(14))
    assert wo["visit_on"] == "2027-02-27"
    today.set("2027-03-10")
    [late] = [w for w in m.work_orders("open") if w.get("package")]
    assert late["out_of_season"] and not late["late"] and late["days_late"] == 0
    _tick_all(m, wo["id"])
    m.close_work_order(wo["id"])
    assert m.package(summer["id"])["next_visit"] == "2027-12-04"
    m.update_package(summer["id"], season={})
    assert m.package(summer["id"])["season"] is None
    _same_after_rebuild(m)


def test_equipment_out_of_service_holds_its_tasks(m, today):
    plant = _plant(m)
    pump = plant["pids"]["Circulation pump"]
    own = m.create_task(pump, "Check seal", 1, "weeks")["id"]  # outside any package
    _packages(m, plant)
    with pytest.raises(Invalid, match="reason"):
        m.take_out_of_service(pump, "", until="2026-11-25")
    out = m.take_out_of_service(pump, "pump away for a rebuild", until="2026-11-25")
    assert out["out_of_service"]["now"] and m.position(pump)["out_of_service"]["until"] == "2026-11-25"
    _same_after_rebuild(m)
    result = m.generate(14)
    [wo] = _package_wos(result)
    pump_tasks = set(plant["weekly"][3:6])
    assert len(wo["lines"]) == 15 and not pump_tasks & {line["task_id"] for line in wo["lines"]}
    assert own not in {w["task"]["id"] for w in result["work_orders"] if w.get("task")}
    held = m._task_view(m.s.node(m.org, plant["weekly"][3]))
    assert held["out_of_service"]["reason"] == "pump away for a rebuild" and not held["overdue"]
    assert held["next_due"] >= "2026-11-25"
    assert m._task_view(m.s.node(m.org, own))["next_due"] == "2026-11-25"
    today.set("2026-11-20")
    assert not m._task_view(m.s.node(m.org, own))["overdue"]
    # The open 14 Nov work order's 15 lines are late; the pump's tasks (and its own) aren't counted.
    assert m.tree()[0]["inside"]["overdue"] == 15
    m.return_to_service(pump)
    assert m.position(pump)["out_of_service"] is None
    assert m._task_view(m.s.node(m.org, own))["overdue"]  # due again: it was due 16 Nov
    _same_after_rebuild(m)
    item = m.create_item("Spare pump", serial="S1")["id"]
    m.take_out_of_service(item, "awaiting parts")
    assert m.item(item)["out_of_service"]["flag"] == "no_return_date"
    _same_after_rebuild(m)


# ---- the Explorer's Packages tab: layered proposals, one batch, a branch's packages -------

def test_propose_on_a_weekday_layers_the_longer_cadences_and_saves_nothing(m):
    plant = _plant(m)
    count = m.s.event_count(m.org)
    out = m.propose_packages(position_id=plant["lagoon"], weekday="Saturday")
    assert m.s.event_count(m.org) == count and out["saved"] is False and out["weekday"] == "saturday"
    by = {d["cadence"]: d for d in out["drafts"]}
    weekly, monthly, quarterly = by["weekly"], by["monthly"], by["quarterly"]
    assert weekly["layer_of"] is None and weekly["cadence_text"] == "every Saturday"
    assert weekly["create"]["weekday"] == "saturday" and weekly["create"]["position_id"] == plant["lagoon"]
    assert monthly["layer_of"] == quarterly["layer_of"] == weekly["ref"]
    assert monthly["create"]["parent_id"] == f"@{weekly['ref']}" and "position_id" not in monthly["create"]
    assert monthly["cadence_text"] == "the first Saturday of every month"
    assert quarterly["cadence_text"] == "the first Saturday of every 3 months"
    # Tops come before their layers.
    refs = [d["ref"] for d in out["drafts"]]
    assert refs.index(weekly["ref"]) < refs.index(monthly["ref"])
    with pytest.raises(Invalid, match="day of the week"):
        m.propose_packages(position_id=plant["lagoon"], weekday="someday")


def test_a_cadence_off_the_top_packages_visits_is_a_package_of_its_own(m):
    site = m.create_position("Site")["id"]
    fortnightly = m.create_task(site, "Hose down", 2, "weeks")["id"]
    monthly = m.create_task(site, "Test alarms", 1, "months")["id"]
    odd = m.create_task(site, "Flush lines", 10, "days")["id"]
    out = m.propose_packages(position_id=site, weekday="friday")
    by = {d["create"]["tasks"][0]: d for d in out["drafts"]}
    assert by[fortnightly]["layer_of"] is None and by[fortnightly]["cadence_text"] == "every 2 weeks on Friday"
    # The first Friday of the month isn't always one of a fortnightly package's Fridays.
    assert by[monthly]["layer_of"] is None and "position_id" in by[monthly]["create"]
    assert by[odd]["layer_of"] is None and "weekday" not in by[odd]["create"]


def test_create_packages_makes_tops_and_layers_in_one_go_or_nothing(m):
    plant = _plant(m)
    drafts = m.propose_packages(position_id=plant["lagoon"], weekday="saturday")["drafts"]
    batch = [{"ref": d["ref"], **d["create"], **({"tolerance": 1} if not d["layer_of"] else {})} for d in drafts]
    # A refusal anywhere (here the last: a task in two packages) writes nothing.
    bad = [*batch, {"name": "Again", "position_id": plant["lagoon"], "tasks": [plant["weekly"][0]]}]
    count = m.s.event_count(m.org)
    with pytest.raises(Invalid, match=r"Nothing was made: package 4 \(Again\)"):
        m.create_packages(bad)
    assert m.s.event_count(m.org) == count and m.packages()["packages"] == []
    with pytest.raises(Invalid, match="isn't an earlier package"):
        m.create_packages([{"name": "Layer", "parent_id": "@nope", "every": 1, "unit": "months"}])
    out = m.create_packages(batch)
    assert [c["name"] for c in out["created"]] == [d["name"] for d in drafts]
    listed = m.packages()["packages"]
    top = next(p for p in listed if p["parent"] is None)
    assert {x["name"] for x in top["layers"]} == {"Lagoon monthly check", "Lagoon quarterly check"}
    assert top["tolerance"]["amount"] == 1
    _same_after_rebuild(m)


def _genset(m):
    """A generator set where each trade's shortest task sits on one sub-position and its
    longer ones on others: the top package must reach them all."""
    top = m.create_position("Generator set")["id"]
    engine = m.create_position("Engine", parent_id=top)["id"]
    pos = {name: m.create_position(name, parent_id=parent)["id"] for name, parent in (
        ("Cooling", engine), ("Lubrication", engine), ("Battery", top), ("Alternator", top))}
    tasks = {
        "coolant": m.create_task(pos["Cooling"], "Check coolant level", 1, "months", trade="Mechanic")["id"],
        "oil": m.create_task(pos["Lubrication"], "Change oil", 3, "months", trade="Mechanic")["id"],
        "battery": m.create_task(pos["Battery"], "Test battery", 3, "months", trade="Electrician")["id"],
        "load": m.create_task(pos["Alternator"], "Load bank test", 6, "months", trade="Electrician")["id"]}
    return {"top": top, "engine": engine, "pos": pos, "tasks": tasks}


def test_a_drafted_top_package_sits_where_its_layers_tasks_are_too(m):
    g = _genset(m)
    drafts = m.propose_packages(position_id=g["top"], weekday="monday")["drafts"]
    by = {d["create"]["tasks"][0]: d for d in drafts}
    battery, load = by[g["tasks"]["battery"]], by[g["tasks"]["load"]]
    coolant, oil = by[g["tasks"]["coolant"]], by[g["tasks"]["oil"]]
    assert load["layer_of"] == battery["ref"] and oil["layer_of"] == coolant["ref"]
    # Not Battery (its own task's position): the lowest position holding the layer's task as well.
    assert battery["create"]["position_id"] == g["top"]
    assert coolant["create"]["position_id"] == g["engine"]
    # As the Package the tasks… table sends them: every draft, tops with the tolerance.
    batch = [{"ref": d["ref"], **d["create"], **({} if d["layer_of"] else {"tolerance": 1, "tolerance_unit": "days"})}
             for d in drafts]
    out = m.create_packages(batch)
    assert [c["name"] for c in out["created"]] == [d["name"] for d in drafts]
    listed = {p["name"]: p for p in m.packages()["packages"]}
    assert len(listed) == 4
    held = {t["task_id"] for p in listed.values() for t in m.package(p["id"])["tasks"]}
    assert held == set(g["tasks"].values())
    assert m.propose_packages(position_id=g["top"], weekday="monday")["drafts"] == []
    _same_after_rebuild(m)


def test_a_top_with_no_layers_stays_on_its_own_tasks_position(m):
    g = _genset(m)
    drafts = m.propose_packages(position_id=g["pos"]["Battery"], weekday="monday")["drafts"]
    assert [d["create"]["position_id"] for d in drafts] == [g["pos"]["Battery"]]


def test_packages_for_a_branch_and_the_rcm_task_cards_name_theirs(m):
    plant = _plant(m)
    weekly, monthly, _ = _packages(m, plant)
    other = m.create_position("Workshop")["id"]
    m.create_package("Workshop check", position_id=other, every=1, unit="weeks", weekday="monday",
                     tasks=[m.create_task(other, "Sweep", 1, "weeks")["id"]])
    pump = plant["pids"]["Circulation pump"]
    names = {p["name"] for p in m.packages(position_id=plant["lagoon"])["packages"]}
    assert names == {"Lagoon weekly check", "Lagoon monthly check", "Lagoon quarterly check"}
    # On the pump: the lagoon's package holds its tasks, so it shows there too.
    assert "Lagoon weekly check" in [p["name"] for p in m.packages(position_id=pump)["packages"]]
    assert [p["name"] for p in m.packages(position_id=other)["packages"]] == ["Workshop check"]
    with pytest.raises(Invalid, match="not both"):
        m.packages(position_id=pump, location_id="x")
    # A task card in the RCM names its package and where the package is.
    fn = m.add_function(pump, "Circulate water")
    ff = m.add_functional_failure(fn["id"], "No flow")
    fm = m.add_failure_mode(pump, "Bearing worn", functional_failure_id=ff["id"])
    m.link_task(plant["weekly"][3], fm["id"])
    [card] = m.rcm_mode(fm["id"])["tasks"]
    assert card["package"] == {"id": weekly["id"], "name": "Lagoon weekly check",
                               "subject": {"kind": "position", "id": plant["lagoon"], "name": "Lagoon"}}


def test_task_table_lists_every_task_below_with_its_failure_mode_and_package(m):
    plant = _plant(m)
    weekly, _, _ = _packages(m, plant)
    pump = plant["pids"]["Circulation pump"]
    fn = m.add_function(pump, "Circulate water")
    ff = m.add_functional_failure(fn["id"], "No flow")
    fm = m.add_failure_mode(pump, "Bearing worn", functional_failure_id=ff["id"])
    m.link_task(plant["quarterly"][0], fm["id"])
    loose = m.create_task(pump, "Wipe down", 2, "weeks")["id"]
    out = m.task_table(position_id=pump)
    rows = {r["id"]: r for r in out["tasks"]}
    grease = rows[plant["quarterly"][0]]
    assert grease["modes"] == [{"id": fm["id"], "text": "Bearing worn", "function": "Circulate water",
                                "failure": "No flow"}]
    assert grease["package"]["name"] == "Lagoon quarterly check" and grease["subject"]["id"] == pump
    assert rows[loose]["package"] is None and rows[loose]["modes"] == [] and rows[loose]["why_not"] is None
    assert rows[plant["weekly"][3]]["package"]["id"] == weekly["id"]
    # Only the branch: the lagoon's other positions' tasks aren't on the pump's table.
    assert all(r["subject"]["id"] == pump for r in out["tasks"])
    assert len(m.task_table(position_id=plant["lagoon"])["tasks"]) == len(plant["weekly"]) + 10 + 3 + 1
    with pytest.raises(Invalid, match="position_id or location_id"):
        m.task_table()


def test_task_table_rolls_up_every_level_below_in_one_read(m):
    """The Explorer's Maintenance tab: a row shows its own tasks and every task on the positions
    below it, at any depth, each saying where it sits (twins told apart); a row with no tasks of its
    own still lists those below; another asset's tasks and retired tasks stay out."""
    station = m.create_position("Station")["id"]
    pumps = [m.create_position(f"Pump {i}", parent_id=station)["id"] for i in (1, 2)]
    motors = [m.create_position("Drive motor", parent_id=p)["id"] for p in pumps]
    bearing = m.create_position("Bearing", parent_id=motors[0])["id"]
    walk = m.create_task(station, "Walk round", 1, "weeks")["id"]
    checks = [m.create_task(mo, "Check the motor", 3, "months")["id"] for mo in motors]
    grease = m.create_task(bearing, "Grease", 6, "months")["id"]
    gone = m.create_task(pumps[1], "Old check", 1, "months")["id"]
    m.retire_task(gone, "replaced")
    other = m.create_position("Other site")["id"]
    m.create_task(other, "Not ours", 1, "weeks")

    rows = {r["id"]: r for r in m.task_table(position_id=station)["tasks"]}
    assert set(rows) == {walk, *checks, grease}
    assert rows[grease]["subject"]["within"] == "Pump 1 › Drive motor"
    assert [rows[c]["subject"]["within"] for c in checks] == ["Station › Pump 1", "Station › Pump 2"]
    # A row with no tasks of its own: everything below it, at any depth.
    below = m.task_table(position_id=pumps[0])["tasks"]
    assert {r["id"] for r in below} == {checks[0], grease}
    assert m.task_table(position_id=pumps[1])["total"] == 1
    # The shared helper: the node and everything below, cut to the asset opened (?root=).
    assert m.subtree_ids(station) == {station, *pumps, *motors, bearing}
    assert m.subtree_ids(pumps[0], within=station) == {pumps[0], motors[0], bearing}
    with pytest.raises(Invalid, match="isn't inside the asset opened"):
        m.subtree_ids(other, within=station)
    with pytest.raises(Invalid, match="isn't inside the asset opened"):
        m.task_table(position_id=other, within=station)
    # A place picked with one asset open: only that asset's positions there.
    site = m.create_location("Yard")["id"]
    m.update_position(station, location_id=site)
    m.update_position(other, location_id=site)
    m.create_task(other, "Other's yard check", 1, "weeks")
    at = {r["subject"]["id"] for r in m.task_table(location_id=site, within=station)["tasks"]}
    assert other not in at and station in at
    assert other in {r["subject"]["id"] for r in m.task_table(location_id=site)["tasks"]}


def test_a_levels_forecast_covers_exactly_its_subtree(m):
    """The Explorer's Maintenance tab: Forecast… on a level runs the forecast for that position and
    everything below it (subtree_ids), inside the asset opened: nothing above it, beside it or in
    another asset."""
    from backend.maintenance import position_forecast as pf

    station = m.create_position("Station")["id"]
    pumps = [m.create_position(f"Pump {i}", parent_id=station)["id"] for i in (1, 2)]
    motor = m.create_position("Drive motor", parent_id=pumps[0])["id"]
    bearing = m.create_position("Bearing", parent_id=motor)["id"]
    own = {
        station: m.create_task(station, "Walk round", 1, "months")["id"],
        pumps[0]: m.create_task(pumps[0], "Align", 3, "months")["id"],
        pumps[1]: m.create_task(pumps[1], "Align", 3, "months")["id"],
        motor: m.create_task(motor, "Check the motor", 3, "months")["id"],
        bearing: m.create_task(bearing, "Grease", 6, "months")["id"],
    }
    other = m.create_position("Other site")["id"]
    m.create_task(other, "Not ours", 1, "months")

    for level in (station, pumps[0], motor, bearing):
        out = pf.position_forecast(m, level, root=station, period="month", periods=12)
        inside = m.subtree_ids(level, within=station)
        assert {p["position"]["id"] for p in out["by_position"]} == inside
        assert {t["id"] for t in out["tasks"]} == {own[p] for p in inside}
    with pytest.raises(Invalid):
        pf.position_forecast(m, other, root=station)


# ---- where a package lives: the meeting point of its tasks (Derryn, 22 Nov 2026) ----------

def _mower(m):
    top = m.create_position("Mower")["id"]
    engine = m.create_position("Engine", parent_id=top)["id"]
    plugs = m.create_position("Plugs", parent_id=engine)["id"]
    deck = m.create_position("Deck", parent_id=top)["id"]
    return {
        "top": top, "engine": engine, "plugs": plugs, "deck": deck,
        "oil": m.create_task(engine, "Change oil", 1, "months")["id"],
        "plug": m.create_task(plugs, "Check plugs", 1, "months")["id"],
        "blade": m.create_task(deck, "Sharpen blades", 1, "months")["id"],
    }


def test_a_task_from_a_sibling_branch_joins_and_moves_the_home_up(m):
    w = _mower(m)
    pkg = m.create_package("Engine monthly", position_id=w["engine"], every=1, unit="months", tasks=[w["oil"], w["plug"]])
    assert pkg["subject"]["id"] == w["engine"]
    assert pkg["asset"]["id"] == w["top"]
    # The deck isn't inside the engine, but it's on the same asset: it joins, and the package now
    # lives where its tasks meet, the mower.
    out = m.add_package_task(pkg["id"], w["blade"])
    assert out["subject"]["id"] == w["top"]
    assert out["made_on"]["id"] == w["engine"]
    assert {t["task_id"] for t in out["tasks"]} == {w["oil"], w["plug"], w["blade"]}
    # Listed for the deck and for the mower (it holds a task there, and lives there).
    assert pkg["id"] in [p["id"] for p in m.packages(position_id=w["deck"])["packages"]]
    # Taken out again, it moves back down; with only the plugs' task left, it lives at the plugs.
    assert m.remove_package_task(pkg["id"], w["blade"])["subject"]["id"] == w["engine"]
    assert m.remove_package_task(pkg["id"], w["oil"])["subject"]["id"] == w["plugs"]
    # A retired task no longer counts towards where it meets.
    m.add_package_task(pkg["id"], w["blade"])
    m.retire_task(w["blade"])
    assert m.package(pkg["id"])["subject"]["id"] == w["plugs"]
    _same_after_rebuild(m)


def test_a_package_made_above_its_tasks_lives_where_they_meet(m):
    w = _mower(m)
    pkg = m.create_package("Engine checks", position_id=w["top"], every=1, unit="months", tasks=[w["oil"], w["plug"]])
    assert pkg["subject"]["id"] == w["engine"]
    assert pkg["made_on"]["id"] == w["top"]
    empty = m.create_package("Not yet", position_id=w["deck"], every=1, unit="months")
    assert empty["subject"]["id"] == w["deck"]


def test_a_task_on_another_asset_is_refused_with_the_reason(m):
    w = _mower(m)
    other = m.create_position("Second mower")["id"]
    elsewhere = m.create_task(other, "Wash it", 1, "weeks")["id"]
    pkg = m.create_package("Engine monthly", position_id=w["engine"], every=1, unit="months", tasks=[w["oil"]])
    with pytest.raises(Invalid, match="Wash it is on Second mower, another asset: a package's tasks are all on one "
                                      "asset, and this one's are on Mower. Make a package on Second mower for it."):
        m.add_package_task(pkg["id"], elsewhere)
    with pytest.raises(Invalid, match="another asset"):
        m.create_package("Across", position_id=w["top"], every=1, unit="weeks", tasks=[elsewhere])


def test_packaged_tasks_first_visit_is_never_a_whole_cycle_late(m, today):
    """Dec 2026: tasks first due on the 23rd, packaged into visits on the first Monday of every
    1, 3, 6 and 12 months. Each first visit is the pattern's first date on or after the tasks'
    due date (the yearly one 6 Dec 2027), never a cycle later (it was 6 Nov 2028)."""
    today.set("2026-11-23")
    gen = m.create_position("Generator set")["id"]
    for name, every in (("Check coolant", 1), ("Change oil", 3), ("Check belt", 6), ("Change air filter", 12)):
        m.create_task(gen, name, every, "months", trade="Mechanic")
    drafts = m.propose_packages(position_id=gen, weekday="monday")["drafts"]
    made = m.create_packages([{**d["create"], "ref": d["ref"]} for d in drafts])
    visits = sorted(m.package(p["id"])["next_visit"] for p in made["created"])
    assert visits == ["2027-01-04", "2027-03-01", "2027-06-07", "2027-12-06"]
    # A month-pattern cadence anchored after its date in the anchor's month starts the next month.
    assert Cadence(12, "months", "2027-11-23", weekday="Monday", nth=1).on_or_after("2027-11-23").isoformat() \
        == "2027-12-06"
    assert Cadence(12, "months", "2027-11-01", weekday="Monday", nth=1).on_or_after("2027-11-01").isoformat() \
        == "2027-11-01"
    _same_after_rebuild(m)


def test_a_paused_package_says_its_first_visit_once_back(m, today):
    """PLN-RET-01: "None while it's paused" beside its task's next planned date. A package paused until a
    day says the first visit from that day: visits inside the pause are skipped."""
    plant = _plant(m)
    pkg = m.create_package("Fence walk", position_id=plant["pids"]["Fence"], every=2, unit="weeks",
                           weekday="Saturday", tasks=plant["weekly"][12:14])
    before = m.package(pkg["id"])["next_visit"]
    paused = m.pause_package(pkg["id"], "fence contractor on site", until="2026-12-01")
    assert paused["status"] == "paused" and paused["next_visit"] is None
    after = paused["after_pause"]
    assert after >= "2026-12-01" and after >= before
    assert date.fromisoformat(after).strftime("%A") == "Saturday"
    # No return date: nothing to say.
    m.resume_package(pkg["id"])
    assert m.pause_package(pkg["id"], "open-ended").get("after_pause") is None


def test_a_paused_fixed_date_package_lists_its_first_visit_back(m, today):
    """PLN-RET-01: the Packages list said "—" for a paused package's next visit while its page said
    21 Dec. A fixed-date package (the 21st of each month) paused across one of its dates: the visit
    inside the pause is skipped and the dates after it are kept, and the list row carries the same
    first visit back as the package page."""
    today.set("2026-11-09")
    plant = _plant(m)
    pkg = m.create_package("Gate service", position_id=plant["pids"]["Gate"], every=1, unit="months", day=21,
                           anchor="2026-10-21", tasks=plant["weekly"][15:16])
    assert m.package(pkg["id"])["next_visit"] == "2026-11-21"
    m.pause_package(pkg["id"], "gate replaced", until="2026-12-01")
    page = m.package(pkg["id"])
    assert page["next_visit"] is None and page["after_pause"] == "2026-12-21"  # 21 Nov skipped, 21 Dec kept
    assert page["pause"]["until"] == "2026-12-01" and page["pause"]["on"]
    [row] = [r for r in m.packages()["packages"] if r["id"] == pkg["id"]]
    assert row["status"] == "paused" and row["next_visit"] is None and row["after_pause"] == page["after_pause"]


# ---- a problem found on a line, coded for life data (Dec 2026) ---------------------------------

def test_a_line_found_failed_ends_that_items_life_in_an_interval(m, today):
    """A line marked found failed (or degraded) on the visit is an inspection's finding at its own position:
    the seal's life ends between its last good check and the visit, by the mode named."""
    plant = m.create_position("Basin")["id"]
    pump = m.create_position("Pump", parent_id=plant, position_class="Pump")["id"]
    valve = m.create_position("Valve", parent_id=plant, position_class="Valve")["id"]
    m.fit(pump, new_item={"name": "Pump A"}, on="2026-01-10")
    m.fit(valve, new_item={"name": "Valve A"}, on="2026-01-10")
    leaks = m.add_failure_mode(pump, "Seal leaks")["id"]
    tasks = [m.create_task(pump, "Check the seal", 1, "weeks")["id"],
             m.create_task(valve, "Check the valve", 1, "weeks")["id"],
             m.create_task(valve, "Check the gauge", 1, "weeks")["id"]]
    pkg = m.create_package("Weekly", position_id=plant, every=1, unit="weeks", weekday="Saturday",
                           anchor="2026-11-02", tasks=tasks)
    first = m.raise_package_visit(pkg["id"])["work_order"]
    lines = {line["task_id"]: line for line in first["lines"]}
    # What a finding there can name comes with the line.
    assert lines[tasks[0]]["failure_modes"] == [{"id": leaks, "text": "Seal leaks"}]
    assert lines[tasks[1]]["failure_modes"] == []
    # The one its task is for, where it's for just one: a problem starts on that.
    assert "failure_mode_id" not in lines[tasks[0]]
    m.link_task(tasks[0], leaks)
    assert [x.get("failure_mode_id") for x in m.work_order(first["id"])["lines"]] == [leaks, None, None]
    m.link_task(tasks[0], m.add_failure_mode(pump, "Seizes")["id"])
    assert "failure_mode_id" not in m.work_order(first["id"])["lines"][0]
    for tid in tasks:
        m.mark_line(first["id"], tid, "done")
    today.set("2026-11-14")
    m.close_work_order(first["id"])
    second = m.raise_package_visit(pkg["id"])["work_order"]
    m.mark_line(second["id"], tasks[0], "problem", finding={
        "kind": "inspect", "finding": "found_failed", "failure_mode_id": leaks, "notes": "Dripping"})
    m.mark_line(second["id"], tasks[1], "problem", finding={"kind": "inspect", "finding": "degraded", "notes": "Stiff"})
    # A problem saved the old way (words only) still closes as it did.
    m.mark_line(second["id"], tasks[2], "problem", finding={"kind": "other", "notes": "Cracked glass"})
    today.set("2026-11-21")
    closed = m.close_work_order(second["id"])
    found = {(a["position"]["id"], a["kind"], a["finding"], a["notes"]) for a in closed["actions"]}
    assert found == {(pump, "inspect", "found_failed", "Dripping"), (valve, "inspect", "degraded", "Stiff"),
                     (valve, "other", None, "Cracked glass")}
    assert next(a for a in closed["actions"] if a["finding"] == "found_failed")["failure_mode"]["id"] == leaks
    assert "failure_modes" not in closed["lines"][0]  # only while there's something to answer
    [row] = m.class_life_data("Pump")["rows"]
    # In service 10 Jan 2026; last good on 14 Nov (308 days), found failed on 21 Nov (315 days).
    assert row["c"] == 2 and (row["xl"], row["xr"]) == (308, 315)
    [other] = m.class_life_data("Valve")["rows"]
    assert other["c"] == 1  # wear isn't a failure
    _same_after_rebuild(m)


def test_a_task_due_says_its_package_has_a_work_order_open(m, today):
    """What's to come next on a package whose visit is open and late says so: that visit is the one to do."""
    pump = m.create_position("Compressor")["id"]
    oil, belt = (m.create_task(pump, name, 1, "months")["id"] for name in ("Check the oil", "Check the belt"))
    pkg = m.create_package("Monthly service", position_id=pump, every=1, unit="months", anchor="2026-11-05",
                           tasks=[{"task_id": oil}, {"task_id": belt, "visit_rule": "nth", "every_nth": 2}])["id"]
    job = m.raise_package_visit(pkg)["work_order"]
    today.set("2026-12-20")
    rows = {t["id"]: t for t in m.due_tasks(60)}
    assert rows[oil]["overdue"] and rows[oil]["open_work_order"]["id"] == job["id"]
    assert rows[belt]["open_work_order"] is None and not rows[belt]["overdue"]
    assert {t["package"]["open_work_order"]["number"] for t in rows.values()} == {job["number"]}
    assert m.raise_package_visit(pkg)["raised"] is False  # there's nothing to raise until it's closed
    m.close_work_order(job["id"], not_done=[{"task_id": oil, "reason": "The plant was running"}])
    assert all("open_work_order" not in t["package"] for t in m.due_tasks(60))
