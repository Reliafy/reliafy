"""The degradation models list reads every model's tracked items in one query: the same
items, in the same order, as reading each model's on its own, without their readings."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import mongomock

from backend.services import degradation as svc
from backend.services.access import SAMPLE_OWNER


def test_items_by_model_matches_list_items_per_model():
    db = mongomock.MongoClient()["deg_batch"]
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [
        ("i1", "m1", "me"), ("i2", "m1", "me"), ("i3", "m1", "someone"),  # someone else's: not mine to read
        ("i4", "m2", "owner2"),  # a model shared with me: its owner's items ride along
        ("i5", "m3", SAMPLE_OWNER), ("i6", "m3", "me"),  # a sample's items (one hidden below)
    ]
    for k, (iid, mid, owner) in enumerate(rows):
        db.tracked_items.insert_one({"_id": iid, "id": iid, "model_id": mid, "owner_id": owner, "name": iid,
                                     "created_at": t0 + timedelta(days=k), "measurements": [{"t": 1, "y": 2}],
                                     "prediction": {"failure_time": 100 - k}})
    models = [SimpleNamespace(id="m1", owner_id="me"), SimpleNamespace(id="m2", owner_id="owner2"),
              SimpleNamespace(id="m3", owner_id=SAMPLE_OWNER), SimpleNamespace(id="m4", owner_id="me")]
    read = ["me", SAMPLE_OWNER]
    hidden = {"i5"}
    batch = svc.items_by_model(db, models, read, hidden)
    for m in models:
        one = svc.list_items(db, m.id, [*read, m.owner_id], hidden)
        assert [i.id for i in batch[m.id]] == [i.id for i in one], m.id
        assert svc.tracking_rollup(batch[m.id]) == svc.tracking_rollup(one)
    assert [i.id for i in batch["m1"]] == ["i2", "i1"]
    assert [i.id for i in batch["m2"]] == ["i4"]
    assert [i.id for i in batch["m3"]] == ["i6"]
    assert batch["m4"] == []
    # The readings stay in the database: a list needs the count and the predictions only.
    assert all(i.measurements == [] for items in batch.values() for i in items)
    assert svc.items_by_model(db, [], read) == {}
