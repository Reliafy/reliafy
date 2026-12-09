"""report_problem: problems agents report.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from backend.services import billing as billing_service

from backend.mcp.context import _db
from backend.mcp.plans import DATA_NOTICE

from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# The tools (see "Tools with actions" below :func:`_tool`)
# ---------------------------------------------------------------------------


# ---- Problems agents report (agent_reports) --------------------------------------------------

_REPORT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                          open_world_hint=False)
_ReportKind = Literal["error", "confusing_result", "missing_capability", "wrong_default", "docs", "other"]
_ReportStatus = Literal["new", "acknowledged", "fixed", "wont_fix", "duplicate"]


def _report_call(fn, *args, **kwargs):
    from backend.services import agent_reports

    try:
        return fn(*args, **kwargs)
    except agent_reports.Invalid as exc:
        raise ToolError(str(exc)) from None
    except LookupError as exc:
        raise ToolError(str(exc)) from None


def report_problem_report(
    ctx: Context,
    kind: _ReportKind,
    summary: Annotated[str, Field(description="One line: what went wrong.")],
    tool: Optional[str] = None,
    report_action: Annotated[Optional[str], Field(description="The tool's action (or kind) involved.")] = None,
    trying: Annotated[Optional[str], Field(description="What you were trying to do for the user.")] = None,
    expected: Optional[str] = None,
    happened: Annotated[Optional[str], Field(description="What happened instead (the error text, if any).")] = None,
    detail: Annotated[Optional[str], Field(description="Anything else that helps reproduce it, e.g. the arguments.")] = None,
) -> dict[str, Any]:
    """File a report when a tool got in your way; returns its report_id. Tell the user."""
    from backend.services import agent_reports

    user = _auth._caller(ctx)
    out = _report_call(agent_reports.create, _db(), user["uid"], kind=kind, summary=summary, tool=tool,
                       action=report_action, trying=trying, expected=expected, happened=happened, detail=detail,
                       client=(getattr(ctx, "client_id", None) or None))
    out["next"] = "report_problem status with this report_id shows whether it's been looked at and fixed."
    return out


def report_problem_status(ctx: Context, report_id: Optional[str] = None) -> dict[str, Any]:
    """A report you filed (or your latest): new, acknowledged, fixed (fixed_in: the release), wont_fix or duplicate."""
    from backend.services import agent_reports

    return _report_call(agent_reports.mine, _db(), _auth._caller(ctx)["uid"], report_id)


def _operator(ctx: Context) -> None:
    if not billing_service.is_admin_user(_auth._caller(ctx)):
        raise ToolError("Only Reliafy's operators can do that.")


def report_problem_triage(ctx: Context, status: Optional[_ReportStatus] = None) -> dict[str, Any]:
    """Operators: every user's reports, newest first."""
    from backend.services import agent_reports

    _operator(ctx)
    return {**agent_reports.all_reports(_db(), status), "data_notice": DATA_NOTICE}


def report_problem_update(
    ctx: Context, report_id: str, status: Optional[_ReportStatus] = None,
    note: Annotated[Optional[str], Field(description="Shown to the reporter.")] = None,
    fixed_in: Annotated[Optional[str], Field(description="The release that fixed it, e.g. a date.")] = None,
) -> dict[str, Any]:
    """Operators: set a report's status, note and fixed_in."""
    from backend.services import agent_reports

    _operator(ctx)
    return _report_call(agent_reports.update, _db(), report_id, status=status, note=note, fixed_in=fixed_in)
