"""What handing a failure report on needs beyond its own graph: the team's members and the records an address opens.
The routes and the MCP actions both call these."""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid
from backend.maintenance.people import People
from backend.services.access import AccessCtx
from backend.services.page_records import record_at


def person(db, ctx: AccessCtx, name, uid=None) -> tuple[str, str | None]:
    """Who a report is for: a member of this team by uid, or by the name or email typed, else the name as typed
    (someone outside Reliafy: it's written down, and they see nothing here). Returns (name, uid or None)."""
    return People(db, ctx.write_owner, ctx.user).person(name, uid)


def named(db, ctx: AccessCtx, uid) -> str | None:
    """A member's name by their id, in this workspace; None for somebody no longer in it."""
    return People(db, ctx.write_owner, ctx.user).named(uid)


def attach(m, db, ctx: AccessCtx, report_id: str, url, title="", by=None) -> dict:
    """Attach an address to a report, named and labelled by what it opens; a record that isn't in this workspace is
    refused, since nobody else here could open it."""
    url = str(url or "").strip()
    record = record_at(db, ctx, url)
    if record and not record["found"]:
        raise Invalid("That isn't in this workspace, so nobody else here could open it. Save it in this workspace first, "
                      "then attach it.")
    return m.attach_to_failure_report(report_id, url, str(title or "").strip() or (record or {}).get("title") or "",
                                      (record or {}).get("kind") or "link", by=by)
