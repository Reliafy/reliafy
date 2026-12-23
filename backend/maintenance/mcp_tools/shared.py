"""What the maintenance tool's actions share: the caller's workspace (``m_for``), the service's
refusals said as tool errors (``run``), the work-management gate, deleting stored bytes only
on a real run, and the argument shapes several areas take (dates, costs, notes).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import config
from backend.maintenance import apply as apply_mod
from backend.maintenance.access import allowed
from backend.maintenance.approvals.gate import Held
from backend.maintenance.mcp_helpers import _choice_words, _not_found
from backend.maintenance.mcp_tools.gate import held_error
from backend.maintenance.runtime import get_store, remove_document, remove_photo
from backend.maintenance.runtime import remove_function as remove_function_and_documents
from backend.maintenance.service import (
    Invalid, Maintenance, NeedsChoice, NotFound, WorkManagementOff, work_management_on,
)
from backend.mcp.auth import _caller
from backend.mcp.context import _db
from backend.services import time_zones


def m_for(ctx: Context) -> Maintenance:
    # Inside a batch, every operation acts on the batch's Maintenance (the dry
    # pass's throwaway copy, then the live one). Whoever started the batch, or
    # the draft these actions are run for (write_actions.py), was let in then.
    active = apply_mod.ACTIVE_M.get()
    if active is not None:
        return active
    user = _caller(ctx)
    if not allowed(user):
        raise ToolError("Reliafy Maintenance isn't available on your account yet.")
    return Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(_db(), user["uid"]))


def run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except NotFound as err:
        raise ToolError(_not_found(err, getattr(fn, "__self__", None))) from None
    except NeedsChoice as err:
        # The choices in words, so an agent can ask the user and send the move again.
        failed = ToolError(f"{err} {_choice_words(err.choice)}")
        failed.choice = err.choice
        raise failed from None
    except Held as err:
        raise held_error(err) from None
    except Invalid as err:
        # The people's message, then the tool call that does it, when there is one.
        raise ToolError(" ".join(filter(None, [str(err), getattr(err, "agent", "")]))) from None


def work_orders_gate() -> None:
    """Work management turned off (WORK_MANAGEMENT): its actions and reads refuse,
    saying so."""
    if not work_management_on():
        err = WorkManagementOff()
        raise ToolError(f"{err} {err.agent}")


# Bytes kept outside the event log (a PDF's, a photo's) are deleted only on a
# real run: a batch's dry pass changes the throwaway copy alone.
def remove_photo_bytes(m, photo_id):
    if apply_mod.DRY.get():
        return (m.remove_photo(photo_id), {"removed": photo_id})[1]
    return remove_photo(m, photo_id)


def remove_document_bytes(m, document_id):
    return m.remove_document(document_id) if apply_mod.DRY.get() else remove_document(m, document_id)


def remove_function_bytes(m, function_id):
    return m.remove_function(function_id) if apply_mod.DRY.get() else remove_function_and_documents(m, function_id)


def base_url(ctx: Context) -> str:
    return config.PUBLIC_BASE_URL or str(ctx.request_context.request.base_url).rstrip("/")


def none_is_null(value):
    """'none' (or '') for an id that can be taken away: null."""
    return None if value in ("none", "") else value

DateText = Annotated[str | None, Field(description=(
    "A date like 2026-10-13. Default: today (the workspace's, in its time zone)."))]

Precision = Literal["exact", "month", "year", "estimated"]

RoughDate = Annotated[str | None, Field(description=(
    "A date like 2026-10-13, or 2022-03 / 2022 when only the month or year is known "
    "(the precision follows). Default: today (the workspace's)."))]

ItemDate = Annotated[dict[str, str] | None, Field(description=(
    "{date: '2022' | '2022-03' | '2022-03-15', precision?: exact|month|year|estimated (from the "
    "date's form if left out; estimated = a guess, e.g. 'about 6 months ago'), source?: where it "
    "came from, e.g. 'receipt', 'serial date code', \"owner's estimate\"}. Never invent a day: give "
    "'2022' with precision year rather than 2022-07-01."))]

ReplacementCost = Annotated[dict[str, Any] | None, Field(description=(
    "{amount, currency?: 3-letter code (AUD), source?: e.g. 'supplier quote', as_of?: date of the "
    "price (default today)}."))]

WholeNote = Annotated[str | None, Field(description="Replaces the WHOLE note. To add to it, use append_note.")]

AppendNote = Annotated[str | None, Field(description=(
    "A line to add to the end of the notes, dated today; the rest is kept."))]
