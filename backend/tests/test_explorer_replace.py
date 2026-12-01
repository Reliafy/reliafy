"""#989: Replace on a fitted position (the Explorer's Replace…), a renewal: the old item comes out
with how it ended, the new one goes in the same day. With work management on it's a work order
closed at once with a replace action; off, a removal and a fit. Either way the history is the same."""

import pytest

from backend import config
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "org-replace", "tester")


def _brake(m):
    pid = m.create_position("Brake 1")["id"]
    m.fit(pid, new_item={"name": "Brake unit", "serial": "BR-001"}, on="2025-03-01")
    return pid


@pytest.mark.parametrize("work_orders", [True, False])
def test_replace_ends_the_old_fitment_and_starts_the_new_one(m, monkeypatch, work_orders):
    monkeypatch.setattr(config, "WORK_MANAGEMENT", work_orders)
    pid = _brake(m)
    old = m.current_fitment(pid)
    out = m.replace(pid, on="2026-06-10", reason="failure", failure_mode_text="Worn pads",
                    new_item={"name": "Brake unit", "serial": "BR-002"})
    new = m.current_fitment(pid)
    assert new["id"] != old["id"] and new["from"] == "2026-06-10"
    assert out["fitted"]["item"]["serial"] == "BR-002"
    ended = next(f for f in m._fitments_at(pid) if f["id"] == old["id"])
    assert ended["to"] == "2026-06-10" and ended["end_reason"] == "failure" and ended["failure_mode_id"]
    # With work orders on, the work order that recorded it is closed.
    wos = m.work_orders() if work_orders else []
    if work_orders:
        assert [w["status"] for w in wos] == ["closed"] and wos[0]["title"] == "Replace Brake unit"


def test_replace_needs_something_fitted_and_a_date_after_it_went_in(m, monkeypatch):
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    empty = m.create_position("Brake 2")["id"]
    with pytest.raises(Invalid, match="fit an item instead"):
        m.replace(empty, on="2026-01-01")
    pid = _brake(m)
    with pytest.raises(Invalid, match="before it went in"):
        m.replace(pid, on="2024-01-01")


def test_a_replacement_with_no_name_is_named_after_what_it_replaces(m, monkeypatch):
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    pid = _brake(m)
    out = m.replace(pid, on="2026-06-10", new_item={"serial": "BR-003"})
    assert out["fitted"]["item"]["name"] == "Brake unit" and out["fitted"]["item"]["serial"] == "BR-003"
