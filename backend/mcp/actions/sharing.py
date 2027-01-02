"""Share links and reports.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from backend.services import public_links as links_service
from backend.services import report_issues as issues_service
from backend.services import reports as reports_service
from backend.services import samples as samples_service

from backend.mcp.context import _db, _url

from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Share links: a read-only page anyone with the URL can open, no account needed
# ---------------------------------------------------------------------------
# The app's public links (backend/services/public_links.py), same rules:
# owner-only, never a shared sample, only the kinds with a public page. Every
# plan; on Free each call counts against the monthly allowance like any other.

_SHARE_KINDS = {
    "model": "models",
    "dataset": "datasets",
    "rbd": "rbds",
    "degradation_model": "degradation_models",
    "strategy_analysis": "strategy_analyses",
    "fleet": "fleets",
    "recurrent_model": "recurrent_models",
    "report": "reports",  # several of the above on one page (change share_report)
}
# Links made in the app that an agent sees and can revoke but not make: issues of a report are made and
# listed in the app only, so an agent has no id to share.
_LISTED_KINDS = {"report_issue": issues_service.COLLECTION}
_KIND_OF = {collection: kind for kind, collection in {**_SHARE_KINDS, **_LISTED_KINDS}.items()}
_ShareKind = Literal["model", "dataset", "rbd", "degradation_model", "strategy_analysis", "fleet",
                     "recurrent_model", "report"]


def _share_brief(db, link: dict) -> dict:
    doc = db[link["collection"]].find_one({"_id": link["artifact_id"]}, {"name": 1, "number": 1}) or {}
    out = links_service.public(link)
    return {
        "url": _url(out["path"]),
        "token": out["token"],
        "kind": _KIND_OF.get(link["collection"], link["collection"]),
        "id": link["artifact_id"],
        "name": doc.get("name"),
        # A copy of a report as it was, not the live one: which of its issues.
        **({"issue": doc.get("number")} if link["collection"] == issues_service.COLLECTION else {}),
        "label": out["label"],
        "protected": out["protected"],
        "expires_at": out["expires_at"],
        "created_at": out["created_at"],
    }


def share_link(
    ctx: Context,
    kind: Annotated[_ShareKind, Field(description="What to share: model (a fitted non-repairable model), dataset, rbd, "
                                                  "degradation_model, strategy_analysis, fleet, "
                                                  "recurrent_model (a repairable-system model) or report (made "
                                                  "with change share_report).")],
    id: Annotated[str, Field(description="The id of one of the user's own items of that kind (e.g. from "
                                         "list kind models or list kind rbds). Shared samples can't be shared.")],
    password: Annotated[bool, Field(description="Protect the link with a passphrase Reliafy generates. It is "
                                                "returned once, in this response only.")] = False,
    expires_in_days: Annotated[Optional[int], Field(ge=1, le=365, description="Days until the link stops "
                                                    "working (1–365). Omit for a link that lasts until revoked."
                                                    )] = None,
    label: Annotated[Optional[str], Field(max_length=80, description="Who or what the link is for, e.g. "
                                                                     "'for the client'. Shown only to the "
                                                                     "user.")] = None,
) -> dict[str, Any]:
    """Publish a read-only page of one of the user's own items that anyone with the URL can open,
    no account needed; each call makes a new link. password=true returns a generated passphrase once: tell the user
    to send it and the link separately. Confirm with the user before sharing."""
    user, db = _auth._caller(ctx), _db()
    collection = _SHARE_KINDS[kind]
    doc = db[collection].find_one({"_id": id}, {"owner_id": 1, "name": 1})
    if doc is not None and samples_service.is_sample(doc.get("owner_id")):
        hint = " Copy it first with change rbd_clone, then share the copy." if kind == "rbd" else ""
        raise ToolError(f"“{doc.get('name')}” is a shared sample, not one of the user's own items — it can't be "
                        f"shared with a link.{hint}")
    try:
        link = links_service.create_link(db, collection, id, user, label=label, expires_in_days=expires_in_days,
                                         generate_password=password, via="mcp")
    except links_service.PublicLinkError as exc:
        if exc.status == 404:
            raise ToolError(f"No {kind.replace('_', ' ')} with that id among the user's own items.") from None
        raise ToolError(str(exc)) from None
    out = _share_brief(db, link)
    if link.get("passphrase"):
        out["passphrase"] = link["passphrase"]
        out["note"] = ("Shown once: Reliafy keeps only a hash. Give the user the URL and the passphrase and tell "
                       "them to send the two to the recipient separately (the link one way, the passphrase "
                       "another). A lost passphrase can't be recovered: revoke the link and share again. The "
                       "user can rotate it from the Share dialog in the app.")
    else:
        out["note"] = "Anyone with this URL can view it, without an account, until it's revoked" + (
            " or expires." if link.get("expires_at") else ".")
    return out


def list_share_links(
    ctx: Context,
    kind: Annotated[Optional[_ShareKind], Field(description="Only links to items of this kind.")] = None,
    id: Annotated[Optional[str], Field(description="Only links to this item (with item_kind).")] = None,
) -> dict[str, Any]:
    """The user's live share links, newest first, optionally for one kind (item_kind) or
    item (item_id): URL, item, label, protected, expiry. Passphrases are never shown again."""
    user, db = _auth._caller(ctx), _db()
    links = links_service.list_links(db, user["uid"], _SHARE_KINDS[kind] if kind else None, id)
    return {"links": [_share_brief(db, link) for link in links], "count": len(links)}


def revoke_share_link(
    ctx: Context,
    token: Annotated[str, Field(description="The link's token (list kind share_links), or its full URL.")],
) -> dict[str, Any]:
    """Revoke a share link (by token or URL): it stops working at once. Can't be undone."""
    user, db = _auth._caller(ctx), _db()
    token = (token or "").strip().rstrip("/").rsplit("/p/", 1)[-1]
    link = links_service.resolve(db, token)
    if not token or not links_service.revoke(db, token, user["uid"]):
        raise ToolError("Share link not found among the user's links (list kind share_links shows them).")
    return {"revoked": True, "token": token, **({"id": link["artifact_id"],
                                                  "kind": _KIND_OF.get(link["collection"])} if link else {})}


# Reports (#30): several of the user's items on one share page, with a title,
# an author line and notes. Stored as a report (backend/services/reports.py)
# and published with an ordinary share link, so list kind share_links (kind
# "report") and change share_revoke manage it like any other.

_ReportItemKind = Literal["model", "dataset", "rbd", "degradation_model", "strategy_analysis",
                          "fleet", "recurrent_model", "alt_model", "fault_tree", "prediction",
                          "maintainability_prediction"]
# Kinds a report can hold besides those with a link of their own (_SHARE_KINDS).
_REPORT_ONLY_KINDS = {"alt_model": "alt_models", "fault_tree": "fault_trees",
                      "prediction": "reliability_predictions",
                      "maintainability_prediction": "maintainability_predictions"}
_REPORT_KINDS = {**{k: v for k, v in _SHARE_KINDS.items() if k != "report"}, **_REPORT_ONLY_KINDS}
_KIND_OF_REPORT_ITEM = {collection: kind for kind, collection in _REPORT_KINDS.items()}


class ReportItem(BaseModel):
    kind: _ReportItemKind = Field(description="The item's kind, as for change share_link; also alt_model (an "
                                              "accelerated life model), fault_tree, prediction (a "
                                              "reliability prediction) and maintainability_prediction, which "
                                              "go in a report only.")
    id: str = Field(description="The id of one of the user's own items of that kind, or of a shared sample.")
    note: Optional[str] = Field(default=None, max_length=reports_service.MAX_NOTE,
                                description="A short note shown above this item's section (plain text).")
    at: Optional[float] = Field(default=None, gt=0,
                                description="A non-repairable rbd only: the time its reliability is shown at, in the "
                                            "diagram's unit. Omit for the time it was last calculated at.")


def create_report(
    ctx: Context,
    title: Annotated[str, Field(min_length=1, max_length=reports_service.MAX_TITLE,
                                description="The report's title.")],
    items: Annotated[list[ReportItem], Field(min_length=1, max_length=reports_service.MAX_SECTIONS,
                                             description="The sections, in order: one item each, with an "
                                                         "optional note.")],
    author: Annotated[Optional[str], Field(max_length=reports_service.MAX_AUTHOR,
                                           description="The author and/or organisation line under the "
                                                       "title, e.g. 'Jane Doe, Acme Mining'.")] = None,
    introduction: Annotated[Optional[str], Field(max_length=reports_service.MAX_INTRO,
                                                 description="An introduction shown under the header (plain "
                                                             "text).")] = None,
    password: Annotated[bool, Field(description="Protect the link with a passphrase Reliafy generates, "
                                                "returned once, as for change share_link.")] = False,
    expires_in_days: Annotated[Optional[int], Field(ge=1, le=365, description="Days until the link stops "
                                                    "working (1–365). Omit for a link that lasts until revoked."
                                                    )] = None,
    label: Annotated[Optional[str], Field(max_length=80, description="Who or what the link is for. Shown only "
                                                                     "to the user.")] = None,
) -> dict[str, Any]:
    """Several of the user's items on one print-ready share page: a title, author line,
    introduction and a note per item, each item as its share page shows it. Same password, expiry and revoke as
    create_link. Write notes from the items' results, quoting their figures as returned. Confirm first."""
    user, db = _auth._caller(ctx), _db()
    sections = [{"collection": _REPORT_KINDS[it.kind], "artifact_id": it.id, "note": it.note or "", "at": it.at}
                for it in items]
    try:
        report = reports_service.create(db, user["uid"], {
            "title": title, "author": author or "", "introduction": introduction or "", "sections": sections})
    except reports_service.ReportError as exc:
        raise ToolError(str(exc)) from None
    try:
        link = links_service.create_link(db, "reports", report["_id"], user, label=label,
                                         expires_in_days=expires_in_days, generate_password=password, via="mcp")
    except links_service.PublicLinkError as exc:
        reports_service.delete(db, user["uid"], report["_id"])
        raise ToolError(str(exc)) from None
    out = {
        **_share_brief(db, link),
        "report_id": report["_id"],
        "sections": [{"kind": _KIND_OF_REPORT_ITEM.get(s["collection"]), "id": s["artifact_id"], "name": s["name"]}
                     for s in reports_service.public(db, report)["sections"]],
    }
    if link.get("passphrase"):
        out["passphrase"] = link["passphrase"]
        out["note"] = ("Shown once: Reliafy keeps only a hash. Give the user the URL and the passphrase and tell "
                       "them to send the two to the recipient separately.")
    else:
        out["note"] = "Anyone with this URL can view the report, without an account, until it's revoked" + (
            " or expires." if link.get("expires_at") else ".")
    return out
