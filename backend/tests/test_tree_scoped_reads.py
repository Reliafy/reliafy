"""One asset's tree and Summary roll-up read only that asset (Maintenance.tree_rows with
``within`` and rollup.rollup): the rows and numbers are exactly what cutting the whole
register's read down to the asset gives, and nothing on another asset's positions (its
tasks' due dates, its points' readings) is worked out to get them."""

import pytest

from backend.maintenance import rollup
from backend.maintenance.service import PROJECTORS, Maintenance, NotFound
from backend.maintenance.store import GraphStore

ORG = "org-scoped"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester", as_of="2026-12-01")


def _register(m):
    """Two sites; a plant at one with a fitted pump, tasks on positions and items, an
    alarm, a failure report and RCM; a second plant at the other site with its own; an
    empty product; a spare at each site."""
    north = m.create_location("North site")["id"]
    south = m.create_location("South site")["id"]
    out = {"north": north, "south": south}
    for name, site in (("Plant A", north), ("Plant B", south)):
        top = m.create_position(name, location_id=site)["id"]
        line = m.create_position(f"{name} line", parent_id=top)["id"]
        pump = m.create_position(f"{name} pump", parent_id=line, position_class="Pump")["id"]
        m.create_position(f"{name} empty slot", parent_id=line, position_class="Motor")
        m.fit(m.create_position(f"{name} spare slot", parent_id=top)["id"], new_item={"name": f"{name} other unit"})
        m.fit(pump, new_item={"name": f"{name} pump unit", "serial": f"{name}-1"})
        m.create_task(pump, f"{name} inspect", 6, "months", start="2026-01-01")  # overdue
        m.create_task(line, f"{name} walk down", 1, "years", start="2026-06-01")
        point = m.add_point(pump, f"{name} vibration", alarm_above=7)["id"]
        m.record_reading(point, 9, on="2026-11-30")
        m.file_failure_report(pump, f"{name} seal leak", occurred_on="2026-11-20")
        m.add_function(pump, f"{name} pump water")
        m.add_failure_mode(pump, f"{name} seal wears")
        spare = m.create_item(f"{name} spare seal")["id"]
        m.place_item(spare, site)
        out[name] = top
    out["empty"] = m.create_position("Empty product")["id"]
    m.create_item("Loose bearing")
    return out


def _whole_then_cut(monkeypatch):
    """The read as it was: the whole register, worked out in full, then cut to the asset."""
    whole = Maintenance._tree_read

    def read(self, within=None, shape_only=False):
        full = whole(self)
        return self._tree_within(full, within) if within is not None else full

    monkeypatch.setattr(Maintenance, "_tree_read", read)


def test_rows_and_roll_up_numbers_are_unchanged(m, monkeypatch):
    t = _register(m)
    nodes = [t["Plant A"], t["Plant B"], t["empty"], t["north"], t["south"]]
    pump_a = next(p["id"] for p in m.s.nodes(ORG, "Position") if p["name"] == "Plant A pump")
    line_a = next(p["id"] for p in m.s.nodes(ORG, "Position") if p["name"] == "Plant A line")
    scoped_tree = {n: m.tree_rows(n) for n in nodes}
    scoped_rollup = {(n, w): rollup.rollup(m, n, w) for n, w in
                     [(n, n) for n in nodes] + [(pump_a, t["Plant A"]), (line_a, t["north"]), (t["north"], None)]}
    whole_tree = m.tree_rows()
    _whole_then_cut(monkeypatch)
    assert {n: m.tree_rows(n) for n in nodes} == scoped_tree
    assert {k: rollup.rollup(m, *k) for k in scoped_rollup} == scoped_rollup
    assert m.tree_rows() == whole_tree
    # The numbers are real ones, not blanks from a read that skipped them.
    pump = next(r for r in scoped_tree[t["Plant A"]]["positions"] if r["id"] == pump_a)
    assert pump["status"]["overdue"] == 1 and pump["status"]["alarms"] == 1 and pump["status"]["open_reports"] == 1
    assert next(r for r in scoped_tree[t["Plant A"]]["positions"] if r["id"] == t["Plant A"])["inside"]["overdue"] >= 1
    assert [s["name"] for s in scoped_tree[t["north"]]["spares"]] == ["Plant A spare seal"]
    assert scoped_rollup[(t["Plant A"], t["Plant A"])]["inside"]["tasks"] == 2
    assert scoped_tree[t["empty"]]["positions"][0]["id"] == t["empty"]
    assert len(scoped_tree[t["empty"]]["positions"]) == 1


def test_another_assets_records_are_never_worked_out(m, monkeypatch):
    t = _register(m)
    tasks_seen, points_seen = [], []
    due, latest = Maintenance._tree_task_due, Maintenance._latest_value
    monkeypatch.setattr(Maintenance, "_tree_task_due",
                        lambda self, task, *a, **k: tasks_seen.append(task["name"]) or due(self, task, *a, **k))
    monkeypatch.setattr(Maintenance, "_latest_value",
                        lambda self, mp: points_seen.append(mp["name"]) or latest(self, mp))
    m.tree_rows(t["Plant A"])
    assert sorted(tasks_seen) == ["Plant A inspect", "Plant A walk down"] and points_seen == ["Plant A vibration"]
    tasks_seen.clear(), points_seen.clear()
    m.tree_rows(t["empty"])
    m.tree_rows(t["south"])
    assert sorted(tasks_seen) == ["Plant B inspect", "Plant B walk down"] and points_seen == ["Plant B vibration"]
    tasks_seen.clear(), points_seen.clear()
    # The roll-up counts records; it never works out anything on a position.
    for node in (t["Plant A"], t["empty"], t["north"]):
        rollup.rollup(m, node, node)
    assert tasks_seen == [] and points_seen == []
    # The whole register still works everything out.
    m.tree_rows()
    assert len(tasks_seen) == 4 and len(points_seen) == 2


def test_an_unknown_asset_is_still_refused(m):
    _register(m)
    with pytest.raises(NotFound):
        m.tree_rows("nope")
    with pytest.raises(NotFound):
        rollup.rollup(m, "nope")
