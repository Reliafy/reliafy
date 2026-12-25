"""Who owns the shared samples, and hiding them per user.

A fresh account shouldn't open to an empty workspace. We seed a small set of
realistic reliability datasets and fitted models **once**, stored under the
synthetic owner :data:`backend.config.SAMPLE_OWNER`, and surface them to every
user alongside their own data. Nothing is copied per user.

"Deleting" a sample is per-user: the sample's id is recorded in that user's
``hidden_samples`` set (on their ``users`` document) so it disappears from *their*
lists only — the shared copy other users see is untouched. Samples are
read-only: they can't be renamed or really deleted, only hidden.
"""

from __future__ import annotations

from backend import config


SAMPLE_OWNER = config.SAMPLE_OWNER


def is_sample(owner_id: str | None) -> bool:
    """True if a record belongs to the shared sample owner (read-only)."""
    return owner_id == SAMPLE_OWNER


# ---------------------------------------------------------------------------
# Per-user hiding ("delete" a sample for me only)
# ---------------------------------------------------------------------------

def hidden_sample_ids(db, uid: str) -> set[str]:
    """The sample ids this user has dismissed (empty set if none)."""
    doc = db.users.find_one({"_id": uid}) or {}
    return set(doc.get("hidden_samples") or [])


def hide_sample(db, uid: str, sample_id: str) -> None:
    """Hide a shared sample for one user without touching the shared copy."""
    db.users.update_one(
        {"_id": uid},
        {"$addToSet": {"hidden_samples": sample_id}},
        upsert=True,
    )


# Every collection that can hold a shared-sample artifact.
_SAMPLE_COLLECTIONS = (
    "datasets", "models", "rbds", "degradation_models", "tracked_items",
    "tracked_fleets", "rcm_studies", "strategy_analyses", "fleets", "reliability_predictions", "fault_trees",
    "maintainability_predictions",
)


def all_sample_ids(db) -> list[str]:
    """Ids of every shared-sample artifact across all collections.

    Queried live (not the seed lists) so it stays correct as samples change.
    """
    ids: list[str] = []
    for coll in _SAMPLE_COLLECTIONS:
        for doc in db[coll].find({"owner_id": SAMPLE_OWNER}, {"_id": 1}):
            ids.append(doc["_id"])
    return ids


def hide_all_samples(db, uid: str) -> int:
    """Hide every shared sample for one user. Returns how many were hidden."""
    ids = all_sample_ids(db)
    db.users.update_one(
        {"_id": uid},
        {"$set": {"hidden_samples": ids}},
        upsert=True,
    )
    return len(ids)
