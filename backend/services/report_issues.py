"""Issues of a report: numbered, dated copies that never change.

A report and its links always show the items as they are now. What was sent can't be opened again once
anything in it changes, so a report can be issued: the page is built as it reads then and kept whole,
with a number, a date and a note ("Rev B, sent to the customer"). Nothing in an issue is worked out
again. Deleting a model, or the app itself moving on, leaves it as it was.

What is kept (one document per issue, so MongoDB's 16 MB a document is the limit of one issue):

* ``page``: the built page (:func:`backend.routers.report_view.build`), compressed JSON, with
  ``as_of`` beside it: the day, time zone and currency it was read with, for the few things a page
  works out as it's drawn. ``format`` says which shape it has, for code that reads it years later.
* ``basis``: what it was made of (:mod:`backend.services.report_basis`), to say later whether
  the report has changed since.

What a reader may not see is left out when an issue is served and not when it's stored
(:func:`page_of`), so a stricter rule covers the issues already made.

Numbers count up for each report and aren't used again after a delete: the count is on the report, and
taking a number and counting it are one step, so two people issuing at once get two numbers.

An issue belongs to its report's workspace and goes with its report. A public link to one is an
ordinary link (``public_links``, collection ``report_issues``) and ends with it.
"""

from __future__ import annotations

import json
import uuid
import zlib
from datetime import date
from typing import Callable

from pymongo import ReturnDocument

from backend.clock import utc_now as _now
from backend.services import currency, public_links, report_basis, time_zones
from backend.services import reports as reports_service
from backend.services.reports import ReportError, _iso, _text

COLLECTION = "report_issues"

#: The shape of a stored page. Raise it when the shape changes, and keep reading the earlier ones.
FORMAT = 1

MAX_NOTE = 200
#: How many issues a report keeps.
MAX_ISSUES = 100
#: The most one issue may take, compressed: MongoDB refuses a document over 16 MB.
MAX_BYTES = 12 * 1024 * 1024
#: The most it may be before that, so opening one never takes all the memory there is.
MAX_RAW = 96 * 1024 * 1024

# Beside an issue's curves, where a live page offers bounds at the reader's own level.
NO_BOUNDS_HERE = "An issue keeps the curves and figures, not the model behind them, so no other bounds are worked out here."
TOO_BIG = ("This report is too big to issue. Take out a section, or split it into two reports: long tables of data "
           "take the most room.")

#: Everything about an issue but what's in it, for the lists.
_HEADER = {"page": 0, "basis": 0}


def _packed(value) -> bytes:
    raw = json.dumps(value, separators=(",", ":"), default=str).encode()
    if len(raw) > MAX_RAW:
        raise ReportError(TOO_BIG, 413)
    return zlib.compress(raw, 6)


def _opened(data: bytes) -> dict:
    return json.loads(zlib.decompress(data))


def _without_asking(section: dict) -> dict:
    """A section with nothing left in it to ask the server with. A model's page answers a new time from
    the live model through the paths in its ``functions``: in an issue that would be a model that may
    have changed since, or be gone. Its curves and saved figures stand."""
    artifact = section.get("artifact") or {}
    results = artifact.get("results")
    if not isinstance(results, dict) or not isinstance(results.get("functions"), dict):
        return section
    functions = results["functions"]
    kept = {k: v for k, v in functions.items() if k != "model_id" and not k.endswith("_path")}
    if functions.get("confidence_path"):
        kept["bands_note"] = NO_BOUNDS_HERE
    return {**section, "artifact": {**artifact, "results": {**results, "functions": kept}}}


def _as_stored(db, page: dict, owner: str, today: date) -> dict:
    return {
        **page,
        "sections": [_without_asking({k: v for k, v in s.items() if k != "item_id"}) for s in page["sections"]],
        "as_of": {"today": today.isoformat(), "time_zone": time_zones.of_owner(db, owner),
                  "currency": currency.of_owner(db, owner)},
    }


def make(db, owner: str, report: dict, page: dict, made_of: dict, note, today: date, by: dict | None) -> dict:
    """Issue ``report`` as ``page`` reads now (built for ``owner``, its workspace), keeping what it was
    ``made_of`` beside it. The note is checked and the page packed before a number is taken, so a
    refusal uses none."""
    note = _text(note, MAX_NOTE, "note", one_line=True)
    kept = _packed(_as_stored(db, page, owner, today))
    basis = _packed(made_of)
    if len(kept) + len(basis) > MAX_BYTES:
        raise ReportError(TOO_BIG, 413)
    if db[COLLECTION].count_documents({"report_id": report["_id"]}) >= MAX_ISSUES:
        raise ReportError(f"A report keeps up to {MAX_ISSUES} issues: delete one you no longer need.")
    counted = db[reports_service.COLLECTION].find_one_and_update(
        {"_id": report["_id"], "owner_id": owner}, {"$inc": {"issues_made": 1}},
        projection={"issues_made": 1}, return_document=ReturnDocument.AFTER)
    if counted is None:
        raise ReportError("Report not found.", 404)
    doc = {
        "_id": uuid.uuid4().hex,
        "owner_id": owner,
        "report_id": report["_id"],
        "number": counted["issues_made"],
        "name": report.get("name") or "",
        "note": note,
        "date": today.isoformat(),
        "created_at": _now(),
        "updated_by": by,
        "format": FORMAT,
        "page": kept,
        "basis": basis,
        "size": len(kept) + len(basis),
    }
    db[COLLECTION].insert_one(doc)
    if reports_service.get_owned(db, owner, report["_id"]) is None:
        # Deleted by somebody else while this was being made: an issue goes with its report.
        db[COLLECTION].delete_one({"_id": doc["_id"]})
        raise ReportError("Report not found.", 404)
    return doc


def of_report(db, owner: str, report_id: str) -> list[dict]:
    """A report's issues, newest first, without what's in them."""
    return list(db[COLLECTION].find({"report_id": report_id, "owner_id": owner}, _HEADER).sort("number", -1))


def get_owned(db, owner: str, report_id: str, issue_id: str) -> dict | None:
    return db[COLLECTION].find_one({"_id": issue_id, "report_id": report_id, "owner_id": owner})


def latest(db, owner: str, report_ids: list[str]) -> dict:
    """``{report id: {"count", "number", "date"}}`` for the reports that have been issued: how many
    issues each keeps, and its last one."""
    out: dict[str, dict] = {}
    rows = db[COLLECTION].find({"owner_id": owner, "report_id": {"$in": report_ids}},
                               {"report_id": 1, "number": 1, "date": 1}).sort("number", 1)
    for d in rows:
        out[d["report_id"]] = {"count": out.get(d["report_id"], {}).get("count", 0) + 1,
                               "number": d["number"], "date": d["date"]}
    return out


def changed_since(db, owner: str, report_id: str, made_of: Callable[[], dict]) -> dict | None:
    """What has changed in a report since its last issue: ``{"number", "changes"}`` (``changes`` empty
    when nothing has), or None when it has no issue. ``made_of()``: what the report is made of now."""
    last = db[COLLECTION].find_one({"report_id": report_id, "owner_id": owner}, {"page": 0}, sort=[("number", -1)])
    if last is None:
        return None
    then = _opened(last["basis"])
    if then.get("v") != report_basis.VERSION:
        return {"number": last["number"], "changes": []}  # compared by rules this app no longer has: say nothing
    now = json.loads(json.dumps(made_of(), default=str))
    return {"number": last["number"], "changes": report_basis.changes(then, now)}


def public(doc: dict) -> dict:
    """An issue as its report's list shows it, in the app."""
    return {
        "id": doc["_id"],
        "report_id": doc["report_id"],
        "number": doc["number"],
        "title": doc.get("name") or "",
        "note": doc.get("note") or "",
        "date": doc["date"],
        "created_at": _iso(doc.get("created_at")),
        "by": (doc.get("updated_by") or {}).get("name"),
    }


def page_of(doc: dict, *, shared: bool) -> dict:
    """An issue's page as it was, by today's rules on what a reader may see: the same ones a live
    report's page goes through (``shared``: read through its link and not in the app)."""
    page = public_links.report_page(_opened(doc["page"]), shared=shared)
    return {**page, "sections": [_without_asking(s) for s in page["sections"]],
            "issue": {"number": doc["number"], "date": doc["date"], "note": doc.get("note") or ""}}


def delete(db, owner: str, report_id: str, issue_id: str) -> bool:
    """Delete an issue and end every public link to it. Its number isn't used again."""
    if not db[COLLECTION].delete_one({"_id": issue_id, "report_id": report_id, "owner_id": owner}).deleted_count:
        return False
    db.public_links.delete_many({"collection": COLLECTION, "artifact_id": issue_id})
    return True


def delete_for_report(db, owner: str, report_id: str) -> None:
    """A deleted report's issues, and every link to them."""
    ids = [d["_id"] for d in db[COLLECTION].find({"report_id": report_id, "owner_id": owner}, {"_id": 1})]
    if ids:
        db.public_links.delete_many({"collection": COLLECTION, "artifact_id": {"$in": ids}})
        db[COLLECTION].delete_many({"_id": {"$in": ids}})


def about_links(db, links: list[dict]) -> dict:
    """``{issue id: {"report_id", "number", "date", "title"}}`` for the links that are to an issue, so a
    list of links can say which issue of which report each one opens."""
    ids = [link["artifact_id"] for link in links if link["collection"] == COLLECTION]
    if not ids:
        return {}
    return {d["_id"]: {"report_id": d["report_id"], "number": d["number"], "date": d["date"], "title": d["name"]}
            for d in db[COLLECTION].find({"_id": {"$in": ids}}, _HEADER)}
