"""Raising many jobs in one run: the lists over the whole workspace are worked out once, not once a job
(marks.py), and are never out of date. All synthetic data."""

from datetime import date, timedelta

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore, RehearsalStore, scratch_copy

ORG = "user-many"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _asset(m, i, packages=2):
    pump = m.create_position(f"Pump {i}")["id"]
    start = (date.fromisoformat(m.today()) + timedelta(days=3)).isoformat()
    out = []
    for j in range(packages):
        task = m.create_task(pump, f"Check {j}", 1 + j, "months")["id"]
        out.append(m.create_package(f"Service {i}-{j}", position_id=pump, every=1 + j, unit="months",
                                    anchor=start, tasks=[task])["id"])
    return pump, out


def _whole_reads(m, monkeypatch):
    """Counts each read of every record of a kind."""
    counted, real = {}, m.s.nodes

    def nodes(org, label):
        counted[label] = counted.get(label, 0) + 1
        return real(org, label)

    monkeypatch.setattr(m.s, "nodes", nodes)
    return counted


def test_a_run_reads_every_package_and_job_a_fixed_number_of_times(m, monkeypatch):
    for i in range(3):
        _asset(m, i)
    counted = _whole_reads(m, monkeypatch)
    assert len(m._generate_packages(7)["work_orders"]) == 6
    few = dict(counted)
    for i in range(3, 12):
        _asset(m, i)
    counted.clear()
    assert len(m._generate_packages(7)["work_orders"]) == 18
    # Three times the jobs, and nothing that grows with the workspace is read in full more often (the
    # working days are one record, or one for each place with its own).
    assert {k: v for k, v in counted.items() if v > few.get(k, 0) and k != "WorkingDays"} == {}


def test_the_numbers_run_on_and_none_is_given_twice(m):
    for i in range(4):
        _asset(m, i)
    out = m._generate_packages(7)["work_orders"]
    assert [w["number"] for w in out] == list(range(1, 9))
    # Somebody else takes the next one while this run is still going.
    other = Maintenance(m.s, ORG, "someone else")
    pump, _ = _asset(other, 9)
    assert other.open_work_order(pump, "Fix the leak")["number"] == 9
    assert m.open_work_order(pump, "Fix the guard")["number"] == 10


def test_a_change_to_a_package_shows_at_once(m):
    pump, (first, second) = _asset(m, 1)
    member = m.package(first)["tasks"][0]["task_id"]
    assert m._package_index()[member]["active"]
    m.open_work_order(pump, "Something else")  # writes no package: the list is kept
    kept = m._package_index()
    m.open_work_order(pump, "And another")
    assert m._package_index() is kept
    m.pause_package(first, reason="Laid up")
    assert not m._package_index()[member]["active"]
    m.retire_package(second)
    assert len(m._package_index()) == 1


def test_a_package_changed_by_somebody_else_shows_after_the_next_change(m):
    pump, (first, _) = _asset(m, 1)
    member = m.package(first)["tasks"][0]["task_id"]
    assert m._package_index()[member]["active"]
    Maintenance(m.s, ORG, "someone else").pause_package(first, reason="Laid up")
    m.open_work_order(pump, "Fix the leak")
    assert not m._package_index()[member]["active"]


@pytest.mark.sqlite_only
def test_a_package_changed_by_another_process_on_the_same_file_shows_after_the_next_change(tmp_path):
    path = str(tmp_path / "graph.db")
    here = Maintenance(GraphStore(path, PROJECTORS), ORG, "tester")
    pump, (first, _) = _asset(here, 1)
    member = here.package(first)["tasks"][0]["task_id"]
    assert here._package_index()[member]["active"]
    Maintenance(GraphStore(path, PROJECTORS), ORG, "someone else").pause_package(first, reason="Laid up")
    here.open_work_order(pump, "Fix the leak")
    assert not here._package_index()[member]["active"]


def test_a_pause_ends_by_itself_on_its_day(m, monkeypatch):
    pump, (first, _) = _asset(m, 1)
    member = m.package(first)["tasks"][0]["task_id"]
    back = date.fromisoformat(m.today()) + timedelta(days=2)
    m.pause_package(first, until=back.isoformat(), reason="Laid up")
    assert not m._package_index()[member]["active"]
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: back)
    m._memo.clear()  # as the next event does; the list itself is kept
    assert m._package_index()[member]["active"]


def test_what_a_rehearsal_undid_isnt_kept(m):
    pump, (first, _) = _asset(m, 1)
    member = m.package(first)["tasks"][0]["task_id"]
    tried = Maintenance(scratch_copy(m.s, ORG, RehearsalStore), ORG, "tester")

    def write(type, payload):
        tried._memo.clear()
        tried.s.project(ORG, type, payload)

    tried._emit = write
    with pytest.raises(Invalid):
        with tried.s.step():
            tried.pause_package(first, reason="Laid up")
            assert not tried._package_index()[member]["active"]
            raise Invalid("Changed our minds.")
    tried._memo.clear()
    assert tried._package_index()[member]["active"]
    assert m._package_index()[member]["active"]


def test_a_rebuilt_graph_gives_the_same_lists(m):
    _asset(m, 1)
    before, listed = m.s.snapshot(), m._package_index()
    m.s.rebuild()
    assert m.s.snapshot() == before
    m._memo.clear()
    assert m._package_index() == listed and m._package_index() is not listed
