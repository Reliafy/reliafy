"""The maintenance tool's changes and a team's approval rules. Every action called over MCP, the REST API or
the CLI goes through backend/maintenance/approvals/gate.py here (registry.run_action), and ``approvals.send``
makes the same call again to send a change a rule holds.

A change held back is refused with what the app's screens show, in words, and which action sends it; over REST
the same with ``needs_approval`` beside it (routers/api_tools.py), as the app's own routes answer.
"""

from __future__ import annotations

from typing import Any, Callable

from mcp.server.mcpserver.exceptions import ToolError

from backend.maintenance import apply as apply_mod
from backend.maintenance import write_classes
from backend.maintenance.approvals import gate


#: What is kept of a call besides its arguments, where they name something that's gone or changed by the time it's
#: approved (an upload, a saved mapping): ``{action: f(ctx, m, args) -> {do, args}}``.
KEPT_AS: dict[str, Callable[[Any, Any, dict], dict]] = {}
#: The actions whose dry run, which is what they do unless told otherwise, says what a rule would hold.
DRY_RUNS = frozenset({"workspace.import_history"})


def held_error(err: gate.Held) -> ToolError:
    said = "; ".join(err.answer["says"][:5])
    failed = ToolError(" ".join(filter(None, [str(err), said and f"It is: {said}.", err.answer["cost_note"], err.agent])))
    failed.held = err.answer
    return failed


def call(m_for: Callable[[Any], Any], ctx, action: str, args: dict, fn: Callable[..., Any]):
    """Run one action: ``fn()``, on the caller's workspace or, to see what it touches, on a copy of it.
    ``fn(**arguments)``: the same with those changed."""
    cls = write_classes.class_of_action(action, args)
    if cls is None:
        return fn()
    m = m_for(ctx)

    def run(on, **more):
        with apply_mod.acting(on, dry=gate.rehearsing(on)):
            return fn(**more)

    def keep() -> list[dict]:
        said = {**args, "dry_run": False} if dry else args
        return [KEPT_AS[action](ctx, m, said) if action in KEPT_AS else kept(action, said)]
    dry = action in DRY_RUNS and args.get("dry_run") is not False
    for_real = gate.ForReal(lambda on: run(on, dry_run=False),
                            lambda answer, held: {**answer, "needs_approval": held}) if dry else None
    try:
        return gate.through(m, gate.Change(cls, run, keep, for_real=for_real))
    except gate.Held as err:
        raise held_error(err) from None
    except gate.Sent as sent:
        return sent.answer


def kept(action: str, args: dict) -> dict:
    """A call as a draft holds it. A batch names what it deletes: this call did, by its id."""
    deleted = args.get(apply_mod.DELETES.get(action, ""))
    return {"do": action, "args": args, **({"confirm": deleted} if isinstance(deleted, str) else {})}


def acted(action, args):
    """The action a call comes to: for ``approvals.send`` with one change, that change's, so whatever goes
    with calling it (its place in the queue, the plan it needs) goes with sending it."""
    changes = args.get("changes") if action == "approvals.send" and isinstance(args, dict) else None
    do = changes[0].get("do") if isinstance(changes, list) and len(changes) == 1 and isinstance(changes[0], dict) else None
    return do if isinstance(do, str) and do != "apply" else action


def send(run_action: Callable, m, ctx, changes, reason: str, now: bool) -> dict:
    """``approvals.send``: the same change made again, to be sent for approval (or, with ``now``, made and
    approved after). Several go together, as ``apply`` takes them."""
    if not isinstance(changes, list) or not changes or not all(isinstance(c, dict) for c in changes):
        raise ToolError("changes is the change that was held, as [{do: 'tasks.update', args: {…}}].")
    for change in changes:
        do = change.get("do")
        if do not in write_classes.ACTIONS and do not in write_classes.WRITES_WHEN or do in ("apply", "approvals.send"):
            raise ToolError(f"{str(do)[:60]!r} isn't a change: do is a write action, e.g. 'tasks.update'.")
    # Sent is the change itself, never a dry run of it.
    changes = [{**c, "args": {**(c.get("args") or {}), "dry_run": False}} if c["do"] in DRY_RUNS else c for c in changes]
    if not gate.kinds(m):
        raise ToolError(gate.NOT_NEEDED)
    asking = gate.Asking(reason=reason, now=now)
    token = gate.ASKING.set(asking)
    try:
        answer = run_action(ctx, changes[0]["do"], changes[0].get("args") or {}) if len(changes) == 1 else \
            run_action(ctx, "apply", {"operations": changes, "dry_run": False})
    finally:
        gate.ASKING.reset(token)
    if not asking.settled:  # it changes nothing, so there was nothing to ask
        raise ToolError(gate.NOT_NEEDED)
    if asking.request and asking.now and isinstance(answer, dict):
        return {**answer, "approval": asking.request}
    return answer
