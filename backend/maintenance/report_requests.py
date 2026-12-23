"""What handing a failure report on needs beyond its own graph: the team's members and the records an address opens.
The routes and the MCP actions both call these."""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid
from backend.services import teams
from backend.services.access import TEAM_PREFIX, AccessCtx, is_team_owner
from backend.services.page_records import record_at


def person(db, ctx: AccessCtx, name, uid=None) -> tuple[str, str | None]:
    """Who a report is for: a member of this team by uid, or by the name or email typed, else the name as typed
    (someone outside Reliafy: it's written down, and they see nothing here). Returns (name, uid or None)."""
    given = " ".join(str(name or "").split())
    team = teams.get_team(db, ctx.write_owner[len(TEAM_PREFIX):], ctx.uid) if is_team_owner(ctx.write_owner) else None
    members = (team or {}).get("members") or [ctx.user]
    found = next((x for x in members if uid and x.get("uid") == uid), None) or next(
        (x for x in members if given and given.casefold() in {str(x.get(k) or "").casefold() for k in ("name", "email")}), None)
    if found is None:
        return given, None
    return str(found.get("name") or found.get("email") or given), found.get("uid")


def named(db, ctx: AccessCtx, uid) -> str | None:
    """A member's name by their id, in this workspace; None for somebody no longer in it."""
    team = teams.get_team(db, ctx.write_owner[len(TEAM_PREFIX):], ctx.uid) if is_team_owner(ctx.write_owner) else None
    found = next((x for x in (team or {}).get("members") or [ctx.user] if uid and x.get("uid") == uid), None)
    return str(found.get("name") or found.get("email") or "") or None if found else None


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
