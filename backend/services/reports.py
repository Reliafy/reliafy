"""Reports (#30): several saved items composed into one public page.

A report is a small owned document — a title, an author/organisation line,
an introduction and an ordered list of sections, each pointing at one saved
item (a model, an analysis, a diagram, a fleet …) with an optional note. It
holds no results of its own: the public page renders each section through
the item's normal public view, live, so a report always shows the items as
they are now.

What was sent stays the same only in an issue of the report, a numbered copy
that never changes (:mod:`backend.services.report_issues`).

Publishing reuses the public share links unchanged (``public_links``): a
report is one more linkable collection, so it gets the same owner-only
creation, expiry, passphrase, revocation and noindex as any other share.
Nothing is published when a report is saved; a link is a separate, explicit
step.

A report belongs to a workspace, like a dataset or a model: its
``owner_id`` is the workspace's write principal (a uid for Personal,
``team:<id>`` for a team), so a team's members all see and edit the team's
reports, and the Personal workspace's reports never show in a team. Reports
made before this were all Personal (their items had to be), and their
``owner_id`` is already the uid: nothing to migrate.

Which items a report may hold: the workspace's own items and the shared
samples (which every account can already see). Ownership is checked when the
report is saved and again, per section, every time the page is opened: a
section whose item was deleted or moved shows as unavailable, never as
someone else's data. Public links stay Personal-only for now
(``public_links.owned_artifact``), so a team report is read in the app.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from backend.config import SAMPLE_OWNER
from backend.services import access
from backend.services import public_links
from backend.services import rbd_one_shot
from backend.services import samples as samples_service
from backend.clock import utc_now as _now
from backend.numbers import finite_or_none
from backend.services.rbds import saved_calc

COLLECTION = "reports"

# Items a report can hold: every kind with a public page, in the order the
# picker lists them.
ITEM_KINDS = {
    "models": "Non-repairable model",
    "recurrent_models": "Repairable model",
    "alt_models": "Accelerated life model",
    "degradation_models": "Degradation model",
    "rbds": "Block diagram",
    "fault_trees": "Fault tree",
    "reliability_predictions": "Reliability prediction",
    "maintainability_predictions": "Maintainability prediction",
    "strategy_analyses": "Strategy analysis",
    "fleets": "Fleet forecast",
    "datasets": "Dataset",
}



def kind_of(collection: str, doc: dict | None = None) -> str:
    """What a section's item is called: its collection's kind, and a condition and life model by its own
    name (it's kept with the life models)."""
    if collection == "models" and (doc or {}).get("kind") == "joint":
        return "Condition and life model"
    return ITEM_KINDS.get(collection, "")


MAX_SECTIONS = 12
MAX_TITLE = 160
MAX_AUTHOR = 160
MAX_INTRO = 5000
MAX_NOTE = 3000
MAX_REPORTS = 200


class ReportError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _text(value, limit: int, what: str, *, one_line: bool = False) -> str:
    text = str(value or "").strip()
    if one_line:
        text = " ".join(text.split())
    if len(text) > limit:
        raise ReportError(f"Keep the {what} under {limit:,} characters.")
    return text


def _time(value) -> float | None:
    """The time a section's diagram is read at, in the diagram's unit; None for its own."""
    if value is None or str(value).strip() == "":
        return None
    try:
        t = finite_or_none(float(value))
    except (TypeError, ValueError):
        t = None
    if t is None or t <= 0:
        raise ReportError("The time a section is shown at is a number above 0.")
    return t


def item_allowed(doc: dict | None, owner: str) -> bool:
    """Whether an item may appear in a report of the workspace ``owner`` (a
    uid or ``team:<id>``): the workspace's own, or a sample."""
    if doc is None:
        return False
    item_owner = doc.get("owner_id")
    return item_owner == owner or samples_service.is_sample(item_owner)


def clean_sections(db, owner: str, sections) -> list[dict]:
    if not isinstance(sections, list) or not sections:
        raise ReportError("Add at least one item to the report.")
    if len(sections) > MAX_SECTIONS:
        raise ReportError(f"A report can hold up to {MAX_SECTIONS} items.")
    out, seen = [], set()
    for raw in sections:
        if not isinstance(raw, dict):
            raise ReportError("Each section needs a collection and an artifact_id.")
        collection = raw.get("collection")
        artifact_id = str(raw.get("artifact_id") or "")
        if collection not in ITEM_KINDS:
            raise ReportError(f"'{collection}' can't go in a report.")
        if (collection, artifact_id) in seen:
            raise ReportError("Each item can appear in a report only once.")
        seen.add((collection, artifact_id))
        doc = db[collection].find_one({"_id": artifact_id}, {"owner_id": 1})
        if not item_allowed(doc, owner):
            if doc is not None and access.is_team_owner(doc.get("owner_id")):
                raise ReportError("A report holds items from its own workspace: switch to that team's "
                                  "workspace to report on its items.")
            raise ReportError("One of the items wasn't found in this workspace.", 404)
        out.append({
            "collection": collection,
            "artifact_id": artifact_id,
            "note": _text(raw.get("note"), MAX_NOTE, "section note"),
            **({"at": at} if collection == "rbds" and (at := _time(raw.get("at"))) else {}),
        })
    return out


def _fields(db, owner: str, body: dict) -> dict:
    title = _text(body.get("title"), MAX_TITLE, "title", one_line=True)
    if not title:
        raise ReportError("Give the report a title.")
    return {
        "name": title,
        "author": _text(body.get("author"), MAX_AUTHOR, "author line", one_line=True),
        "introduction": _text(body.get("introduction"), MAX_INTRO, "introduction"),
        "sections": clean_sections(db, owner, body.get("sections")),
    }


# ``owner`` below is always one workspace's principal: the uid (Personal) or
# ``team:<id>`` (a team), i.e. ``AccessCtx.write_owner``.

def create(db, owner: str, body: dict) -> dict:
    fields = _fields(db, owner, body)
    if db[COLLECTION].count_documents({"owner_id": owner}) >= MAX_REPORTS:
        raise ReportError(f"A workspace can keep up to {MAX_REPORTS} reports: delete one you no longer need.")
    now = _now()
    doc = {"_id": uuid.uuid4().hex, "owner_id": owner, "created_at": now, "updated_at": now, **fields}
    db[COLLECTION].insert_one(doc)
    return doc


def get_owned(db, owner: str, report_id: str) -> dict | None:
    doc = db[COLLECTION].find_one({"_id": report_id})
    return doc if doc is not None and doc.get("owner_id") == owner else None


def update(db, owner: str, report_id: str, body: dict) -> dict | None:
    if get_owned(db, owner, report_id) is None:
        return None
    fields = {**_fields(db, owner, body), "updated_at": _now()}
    db[COLLECTION].update_one({"_id": report_id, "owner_id": owner}, {"$set": fields})
    return get_owned(db, owner, report_id)


def delete(db, owner: str, report_id: str) -> bool:
    """Delete a report, its issues, and every public link to any of them (they'd show nothing)."""
    from backend.services import report_issues

    result = db[COLLECTION].delete_one({"_id": report_id, "owner_id": owner})
    if not result.deleted_count:
        return False
    db.public_links.delete_many({"collection": COLLECTION, "artifact_id": report_id})
    report_issues.delete_for_report(db, owner, report_id)
    return True


def list_reports(db, owner: str) -> list[dict]:
    return list(db[COLLECTION].find({"owner_id": owner}).sort("updated_at", -1))


def shown_on(db, collection: str, doc: dict) -> dict:
    """Where an item can be read by somebody it was sent to: ``{"links"}``, its own live public links, and
    ``{"reports"}``, the reports holding it (a diagram's section with a time of its own left out: it doesn't
    follow the diagram's)."""
    owner, item = doc["owner_id"], doc["_id"]
    held = [r for r in list_reports(db, owner) if any(
        s["collection"] == collection and s["artifact_id"] == item and not s.get("at") for s in r.get("sections") or [])]
    return {"links": len(public_links.list_links(db, owner, collection, item)), "reports": len(held)}


def _names(db, sections: list[dict]) -> dict:
    """(collection, id) -> the item's name and kind, one query per collection."""
    by_coll: dict[str, list[str]] = {}
    for s in sections:
        by_coll.setdefault(s["collection"], []).append(s["artifact_id"])
    names = {}
    for coll, ids in by_coll.items():
        for doc in db[coll].find({"_id": {"$in": ids}}, {"name": 1, "kind": 1}):
            names[(coll, doc["_id"])] = doc
    return names


def _iso(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat() if hasattr(value, "isoformat") else value


def public(db, doc: dict) -> dict:
    """A report as its owner sees it in the app."""
    names = _names(db, doc.get("sections") or [])
    return {
        "id": doc["_id"],
        "title": doc.get("name") or "",
        "author": doc.get("author") or "",
        "introduction": doc.get("introduction") or "",
        "sections": [
            {
                "collection": s["collection"],
                "artifact_id": s["artifact_id"],
                "kind": kind_of(s["collection"], names.get((s["collection"], s["artifact_id"]))),
                "name": (names.get((s["collection"], s["artifact_id"])) or {}).get("name"),
                "note": s.get("note") or "",
                **({"at": s["at"]} if s.get("at") else {}),
            }
            for s in doc.get("sections") or []
        ],
        "created_at": _iso(doc.get("created_at")),
        "updated_at": _iso(doc.get("updated_at")),
    }


# What says whether a diagram's figures change with time (rbd_one_shot.same_at_any_time).
_TIME_KEYS = ("id", "type", "data.repeat_of", "data.model.kind", "data.model.demand_rate", "data.model.demands")


def _any_time(graph: dict) -> bool:
    """One-shot blocks alone: the diagram has one figure, whatever the time, so none is asked for."""
    try:
        return rbd_one_shot.same_at_any_time(graph)
    except rbd_one_shot.OneShotError:
        return False


def pickable_items(db, owner: str, hidden: set | None = None) -> list[dict]:
    """Everything that could go in a report of the workspace ``owner``: its
    own items (newest first) and then the samples the user hasn't hidden.
    Each carries its kind and dates, so two items with one name can be told
    apart."""
    hidden = hidden or set()
    own, samples = [], []
    for coll in ITEM_KINDS:
        cursor = db[coll].find(
            {"owner_id": {"$in": [owner, SAMPLE_OWNER]}},
            {"name": 1, "kind": 1, "owner_id": 1, "updated_at": 1, "created_at": 1,
             **({"graph.unit": 1, "graph.repairable": 1, "graph.network": 1, "graph.tab_settings.network": 1,
                 "calc": 1, **{f"graph.nodes.{k}": 1 for k in _TIME_KEYS}} if coll == "rbds" else {})},
        )
        for doc in cursor:
            sample = samples_service.is_sample(doc.get("owner_id"))
            if sample and doc["_id"] in hidden:
                continue
            row = {
                "collection": coll,
                "artifact_id": doc["_id"],
                "kind": kind_of(coll, doc),
                "name": doc.get("name") or "Untitled",
                "is_sample": sample,
                "updated_at": _iso(doc.get("updated_at") or doc.get("created_at")),
                "created_at": _iso(doc.get("created_at")),
            }
            if coll == "rbds" and not (doc.get("graph") or {}).get("repairable"):
                # What the composer asks a time for: the diagram's unit, and the time it's read at if none is set.
                graph = doc.get("graph") or {}
                row["reads_at"] = {"unit": graph.get("unit") or "", "t": saved_calc(doc)["evaluate_at"],
                                   **({"network": True} if graph.get("network") else {}),
                                   **({"any_time": True} if _any_time(graph) else {})}
            (samples if sample else own).append(row)
    own.sort(key=lambda r: str(r["updated_at"] or ""), reverse=True)
    return own + samples
