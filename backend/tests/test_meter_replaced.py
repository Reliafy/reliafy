"""A counter's meter replaced (Dec 2026): the use goes on from the old meter's.

The worked example: the old meter reads 9,000 h when it comes off and the new one 3 h: 9,003 h of life.
Tasks and packages by use go by life, so none of them moves; readings are typed as the new meter shows
them.
"""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 12, 23)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(clock.day, time(12), tzinfo=timezone.utc))
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-meters", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _pump(m, *readings, source="manual"):
    pump = m.create_position("Pump")["id"]
    meter = m.add_point(pump, "Hour meter", kind="counter", unit="hours", source=source,
                        **({"tag": "PUMP-H"} if source == "automated" else {}))["id"]
    for value, on in readings:
        m.record_reading(meter, value, on=on)
    return pump, meter


def _due_at(m, tid):
    m._memo.clear()
    return m._task_view(m._get(tid, "Task"))["limits"][0]["due_at_reading"]


def test_an_old_meter_at_9000_and_a_new_one_reading_3_is_9003_hours_of_life(m, today):
    pump, meter = _pump(m, (8_000, "2026-09-01"), (8_900, "2026-12-01"))
    oil = m.create_task(pump, "Change oil", 500, "hours", last_done="2026-12-01")["id"]
    assert _due_at(m, oil) == 9_400
    with pytest.raises(Invalid, match="Meter replaced"):
        m.record_reading(meter, 3)
    out = m.replace_meter(meter, 3, 9_000)
    assert out["reading"] == 9_003
    assert out["meter"]["reading"] == 3 and out["meter"]["since"] == "2026-12-23"
    [swap] = out["meter"]["replaced"]
    assert (swap["last_reading"], swap["first_reading"], swap["life"], swap["by"]) == (9_000, 3, 9_003, "tester")
    assert _due_at(m, oil) == 9_400  # it goes by life
    # Readings are typed as the new meter shows them; life goes on.
    today.set("2027-01-20")
    out = m.record_reading(meter, 120)
    assert out["reading"] == 9_120 and out["meter"]["reading"] == 120
    assert out["rate_per_day"] == round((9_120 - 8_000) / (date(2027, 1, 20) - date(2026, 9, 1)).days, 3)
    assert [r.get("meter_replaced") for r in out["readings"]] == [None, "first", "last", None, None]
    assert [(r["value"], r.get("life")) for r in out["readings"]] == [
        (120, 9_120), (3, 9_003), (9_000, None), (8_900, None), (8_000, None)]
    with pytest.raises(Invalid, match="lower than the reading of 120 on 2027-01-20"):
        m.record_reading(meter, 110)
    # The task is done at 9,403 h of life.
    today.set("2027-03-01")
    m.record_reading(meter, 403)
    wo = m.open_work_order(None, None, task_id=oil, type="preventive")
    m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert _due_at(m, oil) == 9_903
    _same_after_rebuild(m)


def test_a_package_by_hours_visits_on_as_before(m, today):
    pump, meter = _pump(m, (8_000, "2026-09-01"), (8_900, "2026-12-01"))
    task = m.create_task(pump, "Service", 500, "hours")["id"]
    pkg = m.create_package("500 h", position_id=pump, every=500, unit="hours", anchor_reading=8_800, tasks=[task])["id"]
    before = [v["hours"] for v in m.package(pkg)["next_visits"][:3]]
    assert before == [9_300, 9_800, 10_300]
    m.replace_meter(meter, 2, 8_990)
    assert [v["hours"] for v in m.package(pkg)["next_visits"][:3]] == before
    _same_after_rebuild(m)


def test_no_last_reading_uses_the_last_one_recorded(m):
    _, meter = _pump(m, (8_900, "2026-12-01"))
    out = m.replace_meter(meter, 0, on="2026-12-10", note="Display dead")
    assert out["reading"] == 8_900 and out["meter"]["replaced"][0]["note"] == "Display dead"
    _, new = _pump(m)
    with pytest.raises(Invalid, match="nothing has been recorded"):
        m.replace_meter(new, 0)
    assert m.replace_meter(new, 5, 100)["reading"] == 105


def test_a_second_hand_meter_starts_from_what_it_read(m, today):
    _, meter = _pump(m, (8_900, "2026-12-01"))
    out = m.replace_meter(meter, 4_210, 9_000, started_at=4_200)
    assert out["reading"] == 9_010
    today.set("2027-01-20")
    assert m.record_reading(meter, 4_300)["reading"] == 9_100
    # Replaced again: the life goes on over both.
    out = m.replace_meter(meter, 1, 4_310)
    assert out["reading"] == 9_111 and len(out["meter"]["replaced"]) == 2
    today.set("2027-02-20")
    assert m.record_reading(meter, 50)["reading"] == 9_160
    # A reading backdated to before a replacement is the meter's of that day.
    assert m.record_reading(meter, 4_250, on="2027-01-02")["reading"] == 9_160
    with pytest.raises(Invalid, match="higher than the later reading of 4300"):
        m.record_reading(meter, 4_305, on="2027-01-10")
    _same_after_rebuild(m)


def test_readings_the_day_it_was_replaced(m, today):
    """A reading of the old meter that morning, with its time; the new one's that afternoon."""
    _, meter = _pump(m, (8_900, "2026-12-01"))
    m.record_reading(meter, 8_995, at="2026-12-23T08:30")
    m.replace_meter(meter, 0, 9_000)
    early = next(r["id"] for r in m.point(meter)["readings"] if r["value"] == 8_995)
    m.correct_reading(early, value=8_996, reason="Typo")
    m.correct_reading(next(r["id"] for r in m.point(meter)["readings"] if r["value"] == 8_996), value=8_995, reason="No")
    out = m.record_reading(meter, 4, at="2026-12-23T11:00")
    assert out["reading"] == 9_004
    assert [r["value"] for r in out["readings"] if r["status"] in ("ok", "correction")] == [4, 0, 9_000, 8_995, 8_900]
    _same_after_rebuild(m)


def test_a_replacements_numbers_put_right_and_undone(m, today):
    pump, meter = _pump(m, (8_900, "2026-12-01"))
    oil = m.create_task(pump, "Change oil", 500, "hours")["id"]
    m.replace_meter(meter, 3, 9_000)
    today.set("2027-01-20")
    rid = m.record_reading(meter, 120)["readings"][0]["id"]
    m.set_last_done(oil, "2027-01-20")
    assert _due_at(m, oil) == 9_620
    out = m.correct_meter_replacement(meter, last_reading=9_050, reason="Read it off the photo")
    assert out["reading"] == 9_170 and out["meter"]["replaced"][0]["last_reading"] == 9_050
    assert _due_at(m, oil) == 9_670
    with pytest.raises(Invalid, match="can't be higher"):
        m.correct_meter_replacement(meter, first_reading=130, reason="x")
    with pytest.raises(Invalid, match="part of a meter replacement"):
        m.void_reading(next(r["id"] for r in out["readings"] if r["value"] == 9_050), "x")
    with pytest.raises(Invalid, match="read since"):
        m.undo_meter_replacement(meter, "Wrong pump")
    m.void_reading(rid, "Wrong pump")
    out = m.undo_meter_replacement(meter, "Wrong pump")
    assert out["reading"] == 8_900 and "meter" not in out
    today.set("2027-01-21")
    assert m.record_reading(meter, 8_950)["reading"] == 8_950
    _same_after_rebuild(m)


def test_what_a_job_restarted_follows_a_corrected_meter(m, today):
    """An overhaul closes with the old meter read as 35,388 h; two digits had changed places, and it was 33,588 h.
    What the overhaul restarted counts from the right one: a service at 37,588 h, a seal at 45,588 h."""
    pump, meter = _pump(m, (33_000, "2026-11-01"), (33_300, "2026-12-01"))
    overhaul = m.create_task(pump, "Overhaul the pump", 5, "years")["id"]
    service_, seal, typed = (m.create_task(pump, name, every, "hours")["id"] for name, every in (
        ("4,000-hour service", 4_000), ("Change the mechanical seal", 12_000), ("Check the coupling", 1_000)))
    own = m.create_task(pump, "Sample the oil", 250, "hours")["id"]
    pkg = m.create_package("250 h visit", position_id=pump, every=250, unit="hours", anchor_reading=33_000, tasks=[own])["id"]
    m.set_restart_links(overhaul, [{"kind": "task", "id": service_}, {"kind": "task", "id": seal}, {"kind": "package", "id": pkg}])
    m.replace_meter(meter, 0, 35_388)
    job = m.open_work_order(pump, "Overhaul the pump", task_id=overhaul)["id"]
    m.close_work_order(job, [{"kind": "repair"}])
    m.restart_schedule("task", typed, "Read off the plate", reading=34_000)

    def due():
        m._memo.clear()
        return [_due_at(m, x) for x in (service_, seal, typed)] + [m.package(pkg)["next_visits"][0]["hours"]]
    assert due() == [39_388, 47_388, 35_000, 35_638]
    m.correct_meter_replacement(meter, last_reading=33_588, reason="Two digits changed places")
    assert due() == [37_588, 45_588, 35_000, 33_838]  # the one typed stays as it was typed
    m._memo.clear()
    assert [x["reading"] for x in m.s.node(m.org, seal)["restarts"]] == [33_588]
    _same_after_rebuild(m)
    # Taken back, the counter goes on from its last reading.
    m.undo_meter_replacement(meter, "It was the other pump")
    assert due() == [37_300, 45_300, 35_000, 33_550]
    # ... and a replacement recorded after the job was closed is read too.
    m.replace_meter(meter, 0, 33_600, on="2026-12-23")
    assert due() == [37_600, 45_600, 35_000, 33_850]
    _same_after_rebuild(m)


def test_replacements_refused(m, today):
    pump, meter = _pump(m, (8_900, "2026-12-01"))
    temp = m.add_point(pump, "Bearing temperature", kind="condition", unit="C")["id"]
    for args, why in (((meter, 3, 8_800), "last reading can't be lower"), ((meter, None, 9_000), "Give first_reading"),
                      ((meter, 3, 9_000, "2027-01-01"), "today or an earlier day"),
                      ((meter, 3, 9_000, "2026-11-01"), "after that day"),
                      ((meter, 3, 9_000, None, 5), "when it was fitted"), ((temp, 3, 40), "doesn't count use")):
        with pytest.raises(Invalid, match=why):
            m.replace_meter(*args)
    with pytest.raises(Invalid, match="has not been replaced"):
        m.undo_meter_replacement(meter, "x")


def test_a_feeds_counter_goes_on_too(m, today, monkeypatch):
    """A telematics hour count: the new unit's lower values are life from the replacement on."""
    now = datetime.now(timezone.utc)
    today.set(now.date().isoformat())
    _, meter = _pump(m, source="automated")

    def feed(value, days_ago):
        m.ingest([{"tag": "PUMP-H", "value": value, "time": (now - timedelta(days=days_ago)).isoformat()}])
    feed(8_900, 20)
    feed(8_990, 5)
    out = m.replace_meter(meter, 3, 9_000, on=(now - timedelta(days=4)).date().isoformat())
    assert out["reading"] == 9_003 and out["meter"]["reading"] == 3  # until the new unit sends
    feed(40, 1)
    out = m.point(meter)
    assert out["reading"] == 9_040 and out["meter"]["reading"] == 40
    from backend.maintenance.core.measurements import _readings

    rows = [r["value"] for r in _readings(m.s, m.org, m._get(meter, "MeasurementPoint"))]
    assert rows == [8_900, 8_990, 9_003, 9_040]
    _same_after_rebuild(m)


def test_points_whose_meter_was_never_replaced_are_unchanged(m):
    _, meter = _pump(m, (8_900, "2026-12-01"))
    node = m._get(meter, "MeasurementPoint")
    assert "swaps" not in node and "meter" not in m.point(meter)
    assert not {"meter", "offset", "swap"} & set(m.s.inn(m.org, meter, "OF")[0])


def test_the_reading_points_of_a_job_ask_what_the_meter_shows(m, today):
    pump, meter = _pump(m, (8_900, "2026-12-01"))
    oil = m.create_task(pump, "Change oil", 500, "hours", last_done="2026-12-01")["id"]
    m.replace_meter(meter, 3, 9_000)
    today.set("2027-01-20")
    wo = m.open_work_order(None, None, task_id=oil, type="preventive")
    [asked] = m.work_order(wo["id"])["reading_points"]
    assert asked["reading"] == 3
    m.close_work_order(wo["id"], [{"kind": "repair"}], readings=[{"point_id": meter, "value": 60}])
    assert m.point(meter)["reading"] == 9_060 and _due_at(m, oil) == 9_560
