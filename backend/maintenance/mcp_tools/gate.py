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


def held_error(err: gate.Held) -> ToolError:
    said = "; ".join(err.answer["says"][:5])
    failed = ToolError(" ".join(filter(None, [str(err), said and f"It is: {said}.", err.agent])))
    failed.held = err.answer
    return failed


def call(m_for: Callable[[Any], Any], ctx, action: str, args: dict, fn: Callable[[], Any]):
    """Run one action: ``fn()``, on the caller's workspace or, to see what it touches, on a copy of it."""
    cls = write_classes.class_of_action(action, args)
    if cls is None or cls == write_classes.FREE:
        return fn()
    m = m_for(ctx)

    def run(on):
        with apply_mod.acting(on, dry=gate.rehearsing(on)):
            return fn()
    if not gate.kinds(m) and gate.ASKING.get() is None:
        return run(m)
    try:
        return gate.through(m, gate.Change(cls, run, lambda: [{"do": action, "args": args}]))
    except gate.Held as err:
        raise held_error(err) from None
    except gate.Sent as sent:
        return sent.answer


def send(run_action: Callable, ctx, changes, reason: str, now: bool) -> dict:
    """``approvals.send``: the same change made again, to be sent for approval (or, with ``now``, made and
    approved after). Several go together, as ``apply`` takes them."""
    if not isinstance(changes, list) or not changes or not all(isinstance(c, dict) for c in changes):
        raise ToolError("changes is the change that was held, as [{do: 'tasks.update', args: {…}}].")
    for change in changes:
        do = change.get("do")
        if do not in write_classes.ACTIONS and do not in write_classes.WRITES_WHEN or do in ("apply", "approvals.send"):
            raise ToolError(f"{str(do)[:60]!r} isn't a change: do is a write action, e.g. 'tasks.update'.")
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
