"""Work order numbers come from the event log's counter (Dec 2026), so two server processes sharing one
log never give out the same one, on every path that raises a job; numbers already given stay."""

import threading
import uuid
from datetime import date

from backend.maintenance import sync
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore, MongoEventLog, SqliteEventLog, open_sqlite
from backend.services import time_zones

ORG = "user-wn"


def _together(*jobs):
    """Run the jobs at the same moment, each on its own thread; their results in order."""
    gate, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def go(i, job):
        gate.wait()
        try:
            out[i] = job()
        except Exception as err:  # noqa: BLE001 - handed back to the test
            out[i] = err

    threads = [threading.Thread(target=go, args=(i, job)) for i, job in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _server(shared_mongo):
    """One server process: its own graph, over the shared log."""
    return Maintenance(GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo())), ORG, "tester")


def _numbers(m):
    m.s.sync()
    return sorted(w["number"] for w in m.s.nodes(ORG, "WorkOrder"))


def test_two_servers_raising_fifty_jobs_each_give_a_hundred_numbers(shared_mongo):
    _fifty_each(_server(shared_mongo), _server(shared_mongo))


def test_two_processes_on_one_sqlite_log_do_too(tmp_path):
    def server():
        log = SqliteEventLog(open_sqlite(str(tmp_path / "log.db")))
        return Maintenance(GraphStore(":memory:", PROJECTORS, log), ORG, "tester")

    _fifty_each(server(), server())


def _fifty_each(a, b):
    pump = a.create_position("Pump")["id"]
    b.s.sync()

    def burst(who):
        return [who.open_work_order(pump, "Leaking")["number"] for _ in range(50)]

    got = _together(lambda: burst(a), lambda: burst(b))
    numbers = [n for each in got for n in each]
    assert len(numbers) == 100 and len(set(numbers)) == 100
    assert _numbers(a) == _numbers(b) == sorted(numbers)
    assert a.s.snapshot() == b.s.snapshot()
    before = a.s.snapshot()
    a.s.rebuild()
    assert a.s.snapshot() == before


def test_a_server_behind_the_log_doesnt_reuse_a_number(shared_mongo, monkeypatch):
    """The other server's jobs haven't reached this one's graph yet: its highest number is stale."""
    a, b = _server(shared_mongo), _server(shared_mongo)
    pump = a.create_position("Pump")["id"]
    assert [a.open_work_order(pump, "Leaking")["number"] for _ in range(3)] == [1, 2, 3]
    b.s.sync()
    monkeypatch.setattr(b.s, "nodes", lambda org, label=None: [])
    assert b._next_number() == 4


def test_numbers_already_given_stay_and_the_next_carries_on(monkeypatch):
    """A log from before the counter: jobs numbered 1, 2 and 7 keep their numbers; the next is 8."""
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    pump = m.create_position("Pump")["id"]
    for n in (1, 2, 7):
        m._emit("work_order.opened", {"id": f"old-{n}", "number": n, "title": f"Old {n}", "type": "corrective",
                                      "position_id": pump, "task_id": None, "due": None, "notes": "",
                                      "on": "2026-01-01"})
    assert m.open_work_order(pump, "Leaking")["number"] == 8
    m.s.rebuild()
    assert _numbers(m) == [1, 2, 7, 8]
    # Each workspace counts its own.
    other = Maintenance(m.s, "user-wn-other", "x")
    assert other.open_work_order(other.create_position("Pump")["id"], "Leaking")["number"] == 1


def test_every_path_that_raises_a_job_counts_from_the_log(shared_mongo, monkeypatch):
    """By hand, a task's, a package's visit, an alarm, and a reading a device sends later (run on a copy
    of the workspace, whose own log is empty)."""
    monkeypatch.setattr(time_zones, "today", lambda zone=None: date(2026, 11, 9))
    a, b = _server(shared_mongo), _server(shared_mongo)
    tank = a.create_position("Tank")["id"]
    level = a.add_point(tank, "Level", kind="condition", unit="mm", alarm_above=100)["id"]
    temp = a.add_point(tank, "Temperature", kind="condition", unit="C", alarm_above=80)["id"]
    alone = a.create_task(tank, "Clean the strainer", 1, "weeks")["id"]
    round_ = a.create_task(tank, "Look it over", 1, "weeks")["id"]
    a.create_package("Weekly", position_id=tank, every=1, unit="weeks", weekday="Saturday", anchor="2026-11-02",
                     tasks=[round_])
    assert a.open_work_order(tank, "Leaking")["number"] == 1
    # Numbers another server has given out that this graph hasn't seen: the counter alone knows.
    assert [b.s.next_number(ORG, "WorkOrder", 0) for _ in range(3)] == [2, 3, 4]
    assert a.open_work_order(None, None, type="preventive", task_id=alone)["number"] == 5
    assert [w["number"] for w in a.generate(14)["work_orders"]] == [6]
    a.record_reading(level, 120)
    assert _numbers(a) == [1, 5, 6, 7]
    assert b.s.next_number(ORG, "WorkOrder", 0) == 8
    op = {"op_id": str(uuid.uuid4()), "device_seq": 1, "command": "measurements.record",
          "args": {"point_id": temp, "value": 95}, "expects": {}, "clock_offset_ms": 0, "depends_on": [],
          "device_time": time_zones.now().strftime("%Y-%m-%dT%H:%M:%SZ")}
    out = sync.push(a, {"device_id": "phone-1", "device_tz": "UTC", "ops": [op]})
    assert out["ops"][0]["status"] == "applied", out
    assert _numbers(a) == [1, 5, 6, 7, 9]
