"""Run the maintenance tool's write actions on a ``Maintenance``, with no MCP request behind them.

``maintenance apply`` (apply.py) runs a batch of write actions sent by an agent. A draft of changes
(plan_drafts.py) stores the same list, ``[{do, args, ref?, confirm?}]``, and runs it later: on a throwaway
copy to show what it would do, and again when it's issued. Both go through the same action bodies, the
same argument check and the same refusals, so a draft can hold exactly what a batch can.

An action's text for an agent (the tool call that does it) is left out here: what comes back is the
message for people.
"""

from __future__ import annotations

import functools
import inspect
from types import SimpleNamespace

from backend.maintenance import apply as apply_mod
from backend.maintenance.core.errors import Invalid, work_management_on, work_orders_off


@functools.lru_cache(maxsize=1)
def _areas() -> dict:
    """{"positions": (function, its table, its argument model, the name it takes the request by)}, for
    every area whose actions write. The MCP modules are imported on first use: they import the service."""
    from mcp.server.mcpserver import Context
    from mcp.server.mcpserver.utilities.func_metadata import func_metadata

    from backend import mcp_server  # noqa: F401 - registers the tools, whatever imports first
    from backend.maintenance.mcp_tools.tools import AREA_FUNCTIONS
    from backend.mcp.server import _WRITE

    out = {}
    for area in AREA_FUNCTIONS:
        if area.table is None or area.selector != "action" or area.annotations is not _WRITE:
            continue
        asks = [p.name for p in inspect.signature(area.fn).parameters.values() if p.annotation is Context]
        out[area.name[len("maintenance_"):]] = (area.fn, area.table, func_metadata(area.fn, skip_names=asks), asks)
    return out


def tables() -> dict:
    """The write areas' tables, as :func:`apply.parse` takes them."""
    return {f"maintenance_{name}": ("action", table) for name, (_, table, _, _) in _areas().items()}


def parse(changes) -> list[dict]:
    """The changes checked for shape (apply.parse): each a write action a batch may carry."""
    return apply_mod.parse(changes, tables())


def _caller(m) -> SimpleNamespace:
    """What an action reads its caller from: the workspace it runs in. Who may do it was checked by
    whoever asked (the route, or the tool)."""
    user = {"uid": m.org, "mcp_plan": "pro"}
    state = SimpleNamespace(reliafy_user=user)
    return SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(state=state, base_url="")))


def _call(ctx, m):
    from backend.maintenance.mcp_tables import WORK_MANAGEMENT_ACTIONS

    def call(area: str, action: str, args: dict):
        from mcp.server.mcpserver.exceptions import ToolError
        from pydantic import ValidationError

        from backend.mcp_actions import check
        from backend.mcp_server import _validation_message

        fn, table, meta, asks = _areas()[area]
        if (area == "work_orders" or f"{area}.{action}" in WORK_MANAGEMENT_ACTIONS) and not work_management_on(m):
            raise work_orders_off(m)
        try:
            check("action", action, table, args)
            kwargs = meta.validate_arguments({**args, "action": action})
        except ValidationError as err:
            raise Invalid(_validation_message("action", action, err, {})) from None
        except ValueError as err:
            raise Invalid(str(err)) from None
        try:
            return fn(**dict.fromkeys(asks, ctx), **kwargs)
        except ToolError as err:
            # The refusal as the service said it, without the line that tells an agent which tool to call.
            said = err.__context__
            if isinstance(said, Invalid):
                raise said from None
            raise Invalid(str(err)) from None

    return call


def run(m, ops: list[dict], dry: bool = True) -> dict:
    """Run parsed changes in order on ``m``, stopping at the first that fails: apply.run_pass's answer
    ({results, failed})."""
    return apply_mod.run_pass(ops, _call(_caller(m), m), m, "stop", dry=dry)
