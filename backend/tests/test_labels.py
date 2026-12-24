"""What a printed label's code opens (backend/maintenance/labels.py): its asset, in whichever of the person's
workspaces has it, and nothing about it to anybody else."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.maintenance.service import Maintenance
from backend.tests.maintenance_people import (
    ENDED, FREE, LAPSED, M, MARK, MEMBER_FREE, MEMBER_PRO, OWNER, PRO, deployment, seed,
)


@pytest.fixture
def on(monkeypatch):
    d = deployment(monkeypatch, for_pro=True)
    yield d | {"client": TestClient(d["app"], raise_server_exceptions=False)}
    d["app"].dependency_overrides.clear()


def _scan(d, uid, id, team=None):
    return d["client"].get(f"{M}/scan/{id}", headers=d["as_"](uid, team))


def test_it_opens_in_the_workspace_that_has_it_whichever_is_open(on):
    ids = seed(Maintenance(on["store"], "team:t-live", OWNER))
    own = seed(Maintenance(on["store"], PRO, PRO))
    for kind in ("position", "item", "location"):
        for uid, team in ((OWNER, None), (MEMBER_PRO, "t-frozen"), (MEMBER_PRO, "t-live"), (MEMBER_FREE, None)):
            got = _scan(on, uid, ids[f"{kind}_id"], team)
            assert got.json() == {"workspace": "t-live", "kind": kind, "id": ids[f"{kind}_id"], "all": True}
        assert _scan(on, PRO, own[f"{kind}_id"]).json()["workspace"] == "personal"


def test_it_says_nothing_to_anybody_it_isnt_for(on):
    """Signed out it asks for a sign-in, whatever the id. Signed in, not theirs answers as never used does."""
    ids = seed(Maintenance(on["store"], "team:t-live", OWNER))
    out = [_scan(on, None, i) for i in (ids["position_id"], "0" * 32)]
    assert [r.status_code for r in out] == [401, 401] and out[0].content == out[1].content
    for uid in (PRO, FREE, LAPSED):
        theirs, never = _scan(on, uid, ids["position_id"]), _scan(on, uid, "0" * 32)
        assert theirs.status_code == never.status_code == 404 and MARK not in theirs.text
        assert theirs.text.replace(ids["position_id"], "") == never.text.replace("0" * 32, "")
    # What isn't an asset isn't found either, though it's their own.
    for other in ("work_order_id", "task_id", "part_id", "report_id"):
        assert _scan(on, OWNER, ids[other]).status_code == 404


def test_it_works_after_a_rename_and_a_move(on):
    m = Maintenance(on["store"], PRO, PRO)
    other = m.create_position("Other plant")["id"]
    pump = m.create_position("Pump", parent_id=m.create_position("Plant")["id"])["id"]
    m.update_position(pump, name="Booster")
    m.update_position(pump, parent_id=other)
    assert _scan(on, PRO, pump).json()["id"] == pump


def test_a_free_account_opens_its_tree_and_an_ended_plan_everything(on):
    m = Maintenance(on["store"], FREE, FREE)
    pump = m.create_position("Pump")["id"]
    assert _scan(on, FREE, pump).json() == {"workspace": "personal", "kind": "position", "id": pump, "all": False}
    ids = seed(Maintenance(on["store"], ENDED, ENDED))
    assert _scan(on, ENDED, ids["position_id"]).json()["all"] is True


def test_a_shelfs_label_opens_the_part_in_its_store(on):
    m = Maintenance(on["store"], "team:t-live", OWNER)
    store, part = m.create_location("Main store")["id"], m.create_part("S-100", "Seal")["id"]
    m.adjust_stock(part, store, 4, "bought")
    code = f"{part[:12]}-{store[:12]}"
    got = _scan(on, MEMBER_FREE, code).json()
    assert (got["workspace"], got["kind"], got["part_id"], got["location_id"]) == ("t-live", "stock", part, store)
    assert _scan(on, PRO, code).status_code == 404


def test_maintenance_off_opens_nothing(on, monkeypatch):
    from backend import config

    pump = Maintenance(on["store"], PRO, PRO).create_position("Pump")["id"]
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    assert _scan(on, PRO, pump).status_code == 404
