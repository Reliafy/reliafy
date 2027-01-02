"""What a page's address opens: the record behind "/data/abc?compare=site", by the same table the search reads
(global_search._COLLECTIONS), in the viewer's active workspace."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from backend.services import global_search
from backend.services.access import AccessCtx

# The search's kinds in the words an attachment is labelled with (maintenance/ops/report_handover.py LINK_KINDS).
_KIND = {"dataset": "dataset", "model": "model", "rbd": "diagram", "fault_tree": "diagram", "analysis": "analysis"}
# A saved plan for a test says so: beside what's been found, its name can read as a result.
_PLANS = ("demonstration_test", "sequential_test", "comparison_test")


def record_at(db, ctx: AccessCtx, url: str) -> dict | None:
    """What an address in the app opens: {kind, title, found}. None for an address that isn't a record's page
    (a web address, a list, a tool). found False: it's a record's page, and there's no such record in this
    workspace, so nobody else here could open it."""
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        return None
    for kind, collection, base, _ in global_search._COLLECTIONS:
        if not parts.path.startswith(base):
            continue
        record_id = parts.path[len(base):].strip("/").split("/")[0]
        if not record_id or record_id == "new":
            return None
        doc = db[collection].find_one({"$and": [{"_id": record_id}, global_search._scope(db, ctx, collection)]},
                                      {"name": 1, "kind": 1})
        label = "forecast" if collection == "fleets" else _KIND.get(kind, "link")
        if doc is None:
            return {"kind": label, "title": "", "found": False}
        if collection == "strategy_analyses" and doc.get("kind") in _PLANS:
            label = "test_plan"
        name = str(doc.get("name") or "").strip()
        split = (parse_qs(parts.query).get("compare") or [""])[0].strip()
        if collection == "datasets" and split:
            return {"kind": "comparison", "title": f"{name}: compared by {split}", "found": True}
        return {"kind": label, "title": name, "found": True}
    return None
