"""access.list_query: the one query behind every list of saved things."""
from __future__ import annotations

import importlib

import pytest

from backend.config import SAMPLE_OWNER
from backend.services import access


def test_one_owner_reads_their_own_and_the_samples():
    assert access.list_query("u1") == {"owner_id": {"$in": ["u1", SAMPLE_OWNER]}}


def test_a_list_of_owners_is_used_as_given():
    assert access.list_query(["u1", "team:t1"]) == {"owner_id": {"$in": ["u1", "team:t1"]}}
    assert access.list_query([]) == {"owner_id": {"$in": []}}


@pytest.mark.parametrize("shared", [frozenset(), set(), [], (), None])
def test_nothing_shared_adds_nothing(shared):
    assert access.list_query("u1", shared) == {"owner_id": {"$in": ["u1", SAMPLE_OWNER]}}


def test_shared_ids_are_added_in_order():
    assert access.list_query("u1", {"b", "a", "c"}) == {
        "$or": [{"owner_id": {"$in": ["u1", SAMPLE_OWNER]}}, {"_id": {"$in": ["a", "b", "c"]}}]}
    assert access.list_query(["team:t1"], ["z", "y"])["$or"][1] == {"_id": {"$in": ["y", "z"]}}


@pytest.mark.parametrize("owner", [None, 5, ("u1",), {"u1"}])
def test_an_owner_that_is_neither_text_nor_a_list_is_refused(owner):
    with pytest.raises(TypeError, match="owner must be str or list"):
        access.list_query(owner)


MODULES = ["alt", "datasets", "degradation", "fleet", "maintainability", "models", "rbds", "rcm", "recurrent",
           "reliability_prediction", "strategy_store"]


@pytest.mark.parametrize("module", MODULES)
def test_each_services_own_name_is_the_shared_query(module):
    assert importlib.import_module(f"backend.services.{module}")._list_query is access.list_query
