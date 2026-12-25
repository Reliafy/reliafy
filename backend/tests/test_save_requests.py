"""services/save_requests.py: the creation check and the dataset a save names or uploads."""
from __future__ import annotations

import importlib
import io
import json
from types import SimpleNamespace

import pytest

from backend.fitting import FitError
from backend.services import access, billing, datasets, save_requests
from backend.services.access import AccessCtx


def _ctx(**over) -> AccessCtx:
    base = dict(user={"uid": "u1", "email": "a@example.com"}, uid="u1", workspace=access.PERSONAL, write_owner="u1",
                read_owners=["u1"], list_owners="u1")
    return AccessCtx(**{**base, **over})


def _body(response) -> dict:
    return json.loads(response.body)


def test_a_frozen_team_is_refused_before_any_cap_is_looked_at(monkeypatch):
    monkeypatch.setattr(billing, "would_exceed_cap", lambda *a: pytest.fail("the cap was checked"))
    got = save_requests.creation_denied(object(), _ctx(workspace="t1", write_owner="team:t1", frozen=True), "models")
    assert got.status_code == 402
    assert _body(got) == {"detail": access.FROZEN_MSG, "code": "team_frozen", "upgrade": True}


def test_a_view_only_member_is_refused():
    got = save_requests.creation_denied(object(), _ctx(workspace="t1", member_view_only=True), "models")
    assert got.status_code == 402
    assert _body(got)["code"] == "member_pro_required"


def test_a_personal_workspace_at_its_cap_gets_the_upgrade_answer(monkeypatch):
    seen = []
    monkeypatch.setattr(billing, "is_admin_user", lambda user: False)
    monkeypatch.setattr(billing, "would_exceed_cap", lambda db, uid, kind: seen.append((uid, kind)) or True)
    monkeypatch.setattr(billing, "cap_message", lambda db, uid, kind: f"limit of {kind} for {uid}")
    got = save_requests.creation_denied(object(), _ctx(), "rcm_studies")
    assert got.status_code == 402
    assert _body(got) == {"detail": "limit of rcm_studies for u1", "code": "cap", "upgrade": True}
    assert seen == [("u1", "rcm_studies")]


def test_under_the_cap_nothing_is_refused(monkeypatch):
    monkeypatch.setattr(billing, "is_admin_user", lambda user: False)
    monkeypatch.setattr(billing, "would_exceed_cap", lambda db, uid, kind: False)
    assert save_requests.creation_denied(object(), _ctx(), "models") is None


def test_an_operator_and_a_team_workspace_have_no_cap(monkeypatch):
    monkeypatch.setattr(billing, "would_exceed_cap", lambda *a: pytest.fail("the cap was checked"))
    monkeypatch.setattr(billing, "is_admin_user", lambda user: True)
    assert save_requests.creation_denied(object(), _ctx(), "models") is None
    monkeypatch.setattr(billing, "is_admin_user", lambda user: False)
    assert save_requests.creation_denied(object(), _ctx(workspace="t1", write_owner="team:t1"), "models") is None


def test_a_named_dataset_is_fetched_as_the_writing_owner(monkeypatch):
    found = object()
    calls = []
    monkeypatch.setattr(datasets, "get_dataset", lambda db, id_, owner_id=None: calls.append((id_, owner_id)) or found)
    monkeypatch.setattr(datasets, "create_dataset", lambda *a: pytest.fail("an upload was stored"))
    upload = SimpleNamespace(filename="x.csv", file=io.BytesIO(b"a\n1\n"))
    assert save_requests.resolve_dataset(object(), _ctx(write_owner="team:t1"), "d1", upload) is found
    assert calls == [("d1", "team:t1")]


def test_a_named_dataset_that_is_not_there_is_an_error(monkeypatch):
    monkeypatch.setattr(datasets, "get_dataset", lambda *a, **k: None)
    with pytest.raises(FitError, match="^Dataset not found.$"):
        save_requests.resolve_dataset(object(), _ctx(), "nope", None)


@pytest.mark.parametrize("filename, stored_as", [("lives.csv", "lives.csv"), ("", "dataset.csv"), (None, "dataset.csv")])
def test_an_upload_becomes_a_dataset(monkeypatch, filename, stored_as):
    made = object()
    calls = []
    monkeypatch.setattr(datasets, "create_dataset", lambda db, name, data, owner: calls.append((name, data, owner)) or made)
    upload = SimpleNamespace(filename=filename, file=io.BytesIO(b"x,c\n5,0\n"), size=8)
    assert save_requests.resolve_dataset(object(), _ctx(), None, upload) is made
    assert calls == [(stored_as, b"x,c\n5,0\n", "u1")]


@pytest.mark.parametrize("dataset_id", [None, ""])
def test_neither_a_dataset_nor_a_file_is_an_error(dataset_id):
    with pytest.raises(FitError, match="Provide a CSV file or a dataset_id."):
        save_requests.resolve_dataset(object(), _ctx(), dataset_id, None)


NAMES = [("models", "_creation_denied", "creation_denied"), ("degradation", "_creation_denied", "creation_denied"),
         ("alt", "_creation_denied", "creation_denied"), ("recurrent", "_creation_denied", "creation_denied"),
         ("fleet", "_creation_denied", "creation_denied"), ("rcm", "_creation_denied", "creation_denied"),
         ("predictions", "_creation_denied", "creation_denied"), ("maintainability", "_creation_denied", "creation_denied"),
         ("alt", "_resolve_dataset", "resolve_dataset"), ("recurrent", "_resolve_dataset", "resolve_dataset"),
         ("degradation", "_resolve_dataset", "resolve_dataset")]


@pytest.mark.parametrize("router, name, shared", NAMES, ids=[f"{r}.{n}" for r, n, _ in NAMES])
def test_each_routers_name_is_the_shared_helper(router, name, shared):
    assert getattr(importlib.import_module(f"backend.routers.{router}"), name) is getattr(save_requests, shared)
