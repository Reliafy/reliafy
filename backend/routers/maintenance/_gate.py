"""The app's changes and a team's approval rules: every route that writes goes through
backend/maintenance/approvals/gate.py on its way in, because it's declared on a router of
:class:`WriteRoute`s. Nothing in a route module has to remember to.

A change a rule covers answers 409 with ``needs_approval`` (which rules, who would be asked, what it
changes) and writes nothing. The same request again with ``X-Approval: send`` (and why, in
``X-Approval-Reason``, percent-encoded) sends it: 202, with ``sent_for_approval``, the request. With
``X-Approval: now``, where the rules allow that, it's made and answered as usual, and its approval asked
for after.

One save on a screen can be several requests (a task, then what it needs, then the failure modes it's for). So
the first one held answers ``together: true``, and is sent again with ``X-Approval: gather``: it's put in a
draft, named in the answer's ``X-Approval-Draft``, and answers as if it had been made. The rest of the save
goes the same way with that header, and issuing the draft sends the lot (approvals/gather.py).

A plan change sent for approval waits as what was sent: the route function's name and its arguments
(``{do: "app.update_task", args: {task_id, body}}``). When it's approved, the function runs again with those,
as whoever sent it. So a route that changes a plan is a plain ``def`` that takes what it needs as arguments,
and does anything outside the log through ``m.afterwards``.
"""

from __future__ import annotations

import contextvars
import copy
import functools
import inspect
import io
import json
from urllib.parse import unquote

from fastapi import HTTPException
from fastapi.dependencies.utils import get_typed_signature
from fastapi.params import Depends
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from starlette.datastructures import UploadFile  # what a route is given; FastAPI's is a kind of it

from backend.errors import client_message
from backend.maintenance import write_classes
from backend.maintenance.approvals import files, gate, gather
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.service import Maintenance
from backend.maintenance.store import ids_from

HEADER, REASON, DRAFT = "x-approval", "x-approval-reason", "x-approval-draft"
#: While a save is being gathered: the draft it's going in, "" before there is one. None: it isn't.
_GATHERING: contextvars.ContextVar[str | None] = contextvars.ContextVar("maintenance_gathering", default=None)
#: The changes the app has, by route function name.
ENDPOINTS: dict[str, object] = {}
#: What is kept of a change besides what was sent, where that names something that can change while it waits:
#: ``{route: f(m, the arguments kept) -> them}``.
KEPT_WITH: dict[str, object] = {}
#: The routes whose dry run says what a rule would hold: a file, looked at once before it's brought in.
DRY_RUNS = frozenset({"import_sheet"})


def held_response(err: gate.Held, together: bool = False) -> JSONResponse:
    return JSONResponse(status_code=err.status, content={"detail": client_message(err), "needs_approval": err.answer,
                                                         "together": together})


def refused_response(err: Invalid) -> JSONResponse:
    return JSONResponse(status_code=getattr(err, "status", 422), content={"detail": client_message(err)})


def sent_response(sent: gate.Sent) -> JSONResponse:
    return JSONResponse(status_code=202, content=sent.answer)


class WriteRoute(APIRoute):
    """A route whose function, when it can change something, goes through the approvals gate."""

    def __init__(self, path, endpoint, **options):
        if set(options.get("methods") or ("GET",)) - {"GET", "HEAD"}:
            endpoint = gated(endpoint)
        super().__init__(path, endpoint, **options)

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handler(request) -> Response:
            how = (request.headers.get(HEADER) or "").strip().lower()
            if how == "gather":
                token = _GATHERING.set((request.headers.get(DRAFT) or "").strip())
                try:
                    return await handle(request)
                finally:
                    _GATHERING.reset(token)
            if how not in ("send", "now"):
                return await handle(request)
            reason = unquote(request.headers.get(REASON) or "")
            token = gate.ASKING.set(gate.Asking(reason=reason, now=how == "now"))
            try:
                return await handle(request)
            finally:
                gate.ASKING.reset(token)
        return handler


def _refused(answer) -> bool:
    return getattr(answer, "status_code", 200) >= 400


def _also_says(answer: Response, held: dict) -> JSONResponse:
    return JSONResponse(content={**json.loads(bytes(answer.body)), "needs_approval": held})


def gated(endpoint):
    """The function, going through the gate as its class says (write_classes.py)."""
    if getattr(endpoint, "is_gated", False):
        return endpoint
    name = endpoint.__name__
    ENDPOINTS[name] = endpoint
    gate.SCREENS[name] = functools.partial(run_again, name)

    @functools.wraps(endpoint)
    def run(**given):
        key = next((k for k, v in given.items() if isinstance(v, Maintenance)), None)
        if key is None:
            return ENDPOINTS[name](**given)
        m, cls = given[key], write_classes.class_of_route(name, given)
        gathering = _GATHERING.get()
        if gathering is not None and cls == write_classes.PLAN:
            try:
                answer, draft = gather.add(m, name, _to_keep(m, endpoint, given), gathering or None)
            except Invalid as err:
                return refused_response(err)
            except NotFound:
                return JSONResponse(status_code=404, content={"detail": "Not found."})
            return JSONResponse(content=answer, headers={DRAFT: draft})
        dry = name in DRY_RUNS and given.get("dry_run") is True
        change = gate.Change(
            cls, lambda on: ENDPOINTS[name](**(given if on is m else _afresh(given) | {key: on})),
            lambda: [{"do": f"{write_classes.SCREEN_AREA}.{name}",
                      "args": _to_keep(m, endpoint, given) | ({"dry_run": False} if dry else {})}], _refused,
            gate.ForReal(lambda on: ENDPOINTS[name](**_afresh(given) | {key: on, "dry_run": False}), _also_says) if dry else None)
        try:
            return gate.through(m, change)
        except gate.Held as err:
            return held_response(err, together=cls == write_classes.PLAN)
        except gate.Sent as sent:
            return sent_response(sent)
        except Invalid as err:
            return refused_response(err)

    @functools.wraps(endpoint)
    async def run_async(**given):
        m = next((v for v in given.values() if isinstance(v, Maintenance)), None)
        if m is not None:
            m.recording = write_classes.class_of_route(name, given) not in (write_classes.PLAN, write_classes.EACH)
        return await endpoint(**given)

    found = run_async if inspect.iscoroutinefunction(endpoint) else run
    found.is_gated = True
    return found


# ---- a change kept, and made again -----------------------------------------------------------------

def _afresh(given: dict) -> dict:
    """The arguments for one more run: a run may change its body, and reads an upload to the end."""
    out = {}
    for name, value in given.items():
        if isinstance(value, UploadFile):
            value.file.seek(0)
            data = value.file.read()
            value.file.seek(0)
            out[name] = UploadFile(io.BytesIO(data), filename=value.filename, size=len(data), headers=value.headers)
        else:
            out[name] = copy.deepcopy(value) if isinstance(value, (dict, list)) else value
    return out


@functools.lru_cache(maxsize=None)
def _signature(endpoint) -> inspect.Signature:
    return get_typed_signature(endpoint)


def _to_keep(m, endpoint, given: dict) -> dict:
    """What a person sent: the arguments that aren't the server's own."""
    out = {}
    for name, p in _signature(endpoint).parameters.items():
        if isinstance(p.default, Depends) or name not in given or given[name] is None:
            continue
        value = given[name]
        if isinstance(value, UploadFile):
            value.file.seek(0)
            value = files.packed(value.filename or "", value.file.read())
        out[name] = value
    also = KEPT_WITH.get(endpoint.__name__)
    return also(m, out) if also else out


def run_again(name: str, m: Maintenance, args: dict) -> dict:
    """Make a kept change on ``m``, as the person ``m`` acts for: its answer, or Invalid with why it can't be."""
    endpoint, given = ENDPOINTS[name], {}
    args, ids = dict(args), args.get(gather.IDS)
    args.pop(gather.IDS, None)
    for key, p in _signature(endpoint).parameters.items():
        if isinstance(p.default, Depends):
            given[key] = _supply(p.default.dependency or p.annotation, m)
        elif key in args:
            value = copy.deepcopy(args[key])
            if files.is_packed(value):
                filename, data = files.unpacked(value)
                value = UploadFile(io.BytesIO(data), filename=filename)
            given[key] = value
        else:  # left out then: what the route takes for it
            given[key] = getattr(p.default, "default", None) if p.default is not inspect.Parameter.empty else None
            given[key] = None if given[key] is ... else given[key]
    with ids_from(ids):
        answer = endpoint(**given)
    body = json.loads(bytes(answer.body) or b"null") if isinstance(answer, Response) else answer
    if _refused(answer):
        raise Invalid(str((body or {}).get("detail") or "It was refused."))
    return body if isinstance(body, dict) else {"result": body}


def _supply(call, m: Maintenance):
    """What a dependency of a route gives it, for the person ``m`` acts for."""
    from backend.auth import get_current_user
    from backend.db import get_db, get_session
    from backend.routers.maintenance import _base
    from backend.services.access import get_access

    if call in (_base.maintenance, _base.maintenance_write, _base.maintenance_report, _base.tree_maintenance,
                _base.tree_maintenance_write):
        return m
    if call is get_session:
        return get_db()
    if call in (get_current_user, get_access):
        user = _person(get_db(), m)
        return user if call is get_current_user else _access(get_db(), m, user)
    return call(**{name: _supply(p.default.dependency or p.annotation, m)
                   for name, p in _signature(call).parameters.items() if isinstance(p.default, Depends)})


def _person(db, m: Maintenance) -> dict:
    found = db.users.find_one({"_id": m.actor}) or {}
    return {"uid": m.actor, "email": found.get("email"), "name": found.get("name") or m.signed_in_as or None}


def _access(db, m: Maintenance, user: dict):
    """The access of whoever a change is made for, in the change's workspace: what it was approved with,
    if they have left the team since."""
    from backend.config import SAMPLE_OWNER
    from backend.services.access import PERSONAL, TEAM_PREFIX, AccessCtx, get_access

    team = m.org[len(TEAM_PREFIX):] if m.org.startswith(TEAM_PREFIX) else PERSONAL
    try:
        return get_access(user=user, session=db, x_workspace_id=team)
    except HTTPException:
        return AccessCtx(user=user, uid=user["uid"], workspace=team, write_owner=m.org, read_owners=[m.org, SAMPLE_OWNER],
                         list_owners=[m.org], time_zone=m.time_zone)
