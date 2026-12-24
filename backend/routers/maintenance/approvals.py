"""Approvals: a team's groups, rules and stand-ins, and its requests (backend/maintenance/approvals/).

Who acts is whoever is signed in to the app, never a name in the request: these routes are the only
place that says so to Maintenance (``m.signed_in``). An API token or a connected app that tries to
answer is told why it can't, rather than only that it isn't signed in.
"""

from __future__ import annotations

from fastapi import Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.errors import client_message
from backend.maintenance.approvals import rules
from backend.maintenance.approvals.setup_ops import NotYours
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import WriteDenied, _run, maintenance, maintenance_write, router
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access

# What an API token and a connected app's sign-in start with (services/tokens.py, services/oauth.py).
_TOOL_TOKENS = ("Bearer rlf_", "Bearer rlfo_")
TOOLS_CANT = ("Only a person signed in to Reliafy can do this. An API token, a script or an assistant can ask for "
              "approval, but can't give it. Open it in the app.")


def people_only(request: Request) -> None:
    """Runs before sign-in is checked, so a tool's token is told why, not just refused."""
    if (request.headers.get("authorization") or "").startswith(_TOOL_TOKENS):
        raise HTTPException(status_code=403, detail=TOOLS_CANT)


PEOPLE = [Depends(people_only)]


def _signed_in(m: Maintenance, ctx: AccessCtx) -> Maintenance:
    m.signed_in = {"uid": ctx.uid, "name": ctx.user.get("name") or ctx.user.get("email")}
    return m


def reading(ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> Maintenance:
    return _signed_in(m, ctx)


def answering(ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> Maintenance:
    """For an answer, or naming your own stand-in: someone who can only view the workspace may, when a
    rule names them (approvals/people.py may_answer). A frozen team changes nothing."""
    denied = access_service.workspace_write_denial(ctx) if ctx.frozen else None
    if denied is not None:
        raise WriteDenied(*denied)
    m.read_only = None  # what they answer is theirs to write, and the last yes makes what was asked for
    return _signed_in(m, ctx)


def changing(ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance_write)) -> Maintenance:
    return _signed_in(m, ctx)


def _said(fn, *args, **kwargs) -> JSONResponse:
    """``_run``, with 403 for something this person may not do."""
    def go():
        try:
            return fn(*args, **kwargs)
        except NotYours as err:
            raise HTTPException(status_code=403, detail=client_message(err)) from None
    return _run(go)


def _with(fn, body: dict, *also: str):
    """``fn``, refused when something in ``body`` beside the rule isn't used there: it may be meant for the rule."""
    def go(*args):
        rules.only(body, ("rule", "rev", *also), "The request")
        return fn(*args)
    return go


# ---- setting them up -------------------------------------------------------------------------

@router.get("/approvals/settings")
def approval_settings(m: Maintenance = Depends(reading)) -> JSONResponse:
    """The team's approval rules and groups, what's wrong with any, who can be asked, stand-ins, and
    whether you may change them. In a personal workspace: why it has none."""
    return _said(m.approval_settings)


@router.get("/approvals/history")
def approval_history(limit: int = 50, m: Maintenance = Depends(reading)) -> JSONResponse:
    """Who changed the groups and rules, when, and what, before and after."""
    return _said(m.approval_history, limit)


@router.post("/approvals/groups", dependencies=PEOPLE)
def add_approval_group(body: dict = Body(...), m: Maintenance = Depends(changing)) -> JSONResponse:
    """A group: ``{name, people: [user id]}``. Owner and administrators."""
    return _said(m.save_approval_group, body.get("name"), body.get("people"))


@router.put("/approvals/groups/{group_id}", dependencies=PEOPLE)
def save_approval_group(group_id: str, body: dict = Body(...), m: Maintenance = Depends(changing)) -> JSONResponse:
    """``{name, people, rev}``; ``rev``: the one you read, so nobody's change is lost under yours."""
    return _said(m.save_approval_group, body.get("name"), body.get("people"), group_id, body.get("rev"))


@router.delete("/approvals/groups/{group_id}", dependencies=PEOPLE)
def remove_approval_group(group_id: str, m: Maintenance = Depends(changing)) -> JSONResponse:
    return _said(m.remove_approval_group, group_id)


@router.post("/approvals/rules", dependencies=PEOPLE)
def add_approval_rule(body: dict = Body(...), m: Maintenance = Depends(changing)) -> JSONResponse:
    """A rule: ``{what: [kind], when: {at?, by_law?, safety?, cost_from?, deferred_days_from?, job_types?},
    steps: [{group_id or people, need: any | all | number}], own?, remind_days?, then_ask?, after?, name?}``."""
    return _said(_with(m.save_approval_rule, body), body.get("rule"))


@router.put("/approvals/rules/{rule_id}", dependencies=PEOPLE)
def save_approval_rule(rule_id: str, body: dict = Body(...), m: Maintenance = Depends(changing)) -> JSONResponse:
    """``{rule, rev}``. Requests already sent keep the steps they were sent with."""
    return _said(_with(m.save_approval_rule, body), body.get("rule"), rule_id, body.get("rev"))


@router.delete("/approvals/rules/{rule_id}", dependencies=PEOPLE)
def remove_approval_rule(rule_id: str, rev: int | None = None, m: Maintenance = Depends(changing)) -> JSONResponse:
    return _said(m.remove_approval_rule, rule_id, rev)


@router.post("/approvals/try")
def try_approval(body: dict = Body(...), m: Maintenance = Depends(reading)) -> JSONResponse:
    """"Try it": the rules a made-up change would meet and who would be asked. ``{kind, context, rule?,
    rule_id?, author?}``; ``rule``: one being written, tried with the saved ones. Saves nothing."""
    return _said(_with(m.try_approval, body, "kind", "context", "rule_id", "author"), body.get("kind"), body.get("context"), body.get("rule"), body.get("rule_id"),
                 body.get("author"))


@router.post("/approvals/stand-ins", dependencies=PEOPLE)
def set_stand_in(body: dict = Body(...), m: Maintenance = Depends(answering)) -> JSONResponse:
    """Who answers for you while you're away: ``{stand_in, from, to}`` (``person``: an administrator, for
    someone else)."""
    return _said(m.set_stand_in, body.get("stand_in"), body.get("from"), body.get("to"), body.get("person"))


@router.delete("/approvals/stand-ins/{stand_in_id}", dependencies=PEOPLE)
def remove_stand_in(stand_in_id: str, m: Maintenance = Depends(answering)) -> JSONResponse:
    return _said(m.remove_stand_in, stand_in_id)


# ---- requests -----------------------------------------------------------------------------------

@router.get("/approvals/waiting")
def approvals_waiting(count: bool = False, m: Maintenance = Depends(reading)) -> JSONResponse:
    """What waits for you, what you sent that still waits, and (owner and administrators) what nobody can
    answer. ``count``: only how many wait for you, and whether the team uses approvals at all (``on``),
    for the menu."""
    return _said(lambda: {"count": m.approvals_waiting_count(), "on": m.approvals_used()} if count
                 else m.approvals_waiting_for_me())


@router.get("/approvals/about/{node_id}")
def approvals_about(node_id: str, m: Maintenance = Depends(reading)) -> JSONResponse:
    """The requests about a task, package, job, asset or draft, those waiting first."""
    return _said(lambda: {"requests": m.approvals_about(node_id)})


@router.get("/approvals")
def list_approvals(status: str | None = None, limit: int = 100, m: Maintenance = Depends(reading)) -> JSONResponse:
    """The team's requests, newest first (status: waiting, approved, rejected, sent_back, withdrawn).
    Also over MCP and the CLI: maintenance list.approvals."""
    return _said(m.approvals, status, limit)


@router.get("/approvals/{request_id}")
def get_approval(request_id: str, m: Maintenance = Depends(reading)) -> JSONResponse:
    """One request: its steps, who has answered and who hasn't, and what you can do with it. Also over
    MCP and the CLI: maintenance get.approval."""
    return _said(m.approval_request, request_id)


@router.post("/approvals/{request_id}/answer", dependencies=PEOPLE)
def answer_approval(request_id: str, body: dict = Body(...), m: Maintenance = Depends(answering)) -> JSONResponse:
    """``{answer: approve | reject | send_back, text?, for_person?}``, as whoever is signed in. ``for_person``:
    the person you stand in for."""
    return _said(m.answer_approval, request_id, body.get("answer"), body.get("text"), body.get("for_person"))


@router.post("/approvals/{request_id}/withdraw")
def withdraw_approval(request_id: str, body: dict = Body(default={}), m: Maintenance = Depends(changing)) -> JSONResponse:
    """Take back a request that's still waiting: whoever sent it, or an administrator."""
    return _said(m.withdraw_approval, request_id, body.get("reason"))


@router.post("/approvals/{request_id}/again")
def ask_approval_again(request_id: str, body: dict = Body(default={}), m: Maintenance = Depends(changing)) -> JSONResponse:
    """Send a request again with today's rules: one sent back, rejected, or still waiting."""
    return _said(m.ask_approval_again, request_id, body.get("reason"))


@router.post("/approvals/{request_id}/retry", dependencies=PEOPLE)
def retry_approved(request_id: str, m: Maintenance = Depends(changing)) -> JSONResponse:
    """Make an approved change that couldn't be made when it was approved."""
    return _said(m.retry_approved, request_id)
