"""Every action's own arguments as JSON schema (guide(action=...), the REST spec, the CLI),
and the guide tool's function.

Part of the core MCP tools (see backend/mcp_server.py, which re-exports every name here, and
registers ``guide`` after the tools with actions).
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import config
from backend import mcp_guide

from backend.mcp import registry as _registry
from backend.mcp.registry import TABLES
from backend.mcp.server import mcp

# Taken by assignment, not `from ... import`: Python compiles a method call on an imported name
# another way, and the split keeps every function's compiled code exactly as it was.
ACTION_SCHEMAS = _registry.ACTION_SCHEMAS


# ---- Every action's own arguments: guide(action=…) and the REST spec -------------------------


def full_schema(name: str) -> Optional[dict]:
    """A tool's arguments over all its actions (the first action's wins where
    two share a name), with their $defs; a tool without actions: as registered."""
    rows = [v for (tool, _), v in ACTION_SCHEMAS.items() if tool == name]
    if not rows:
        tool = mcp._tool_manager.get_tool(name)
        return tool.parameters if tool is not None else None
    props: dict = {}
    defs: dict = {}
    for row in rows:
        for k, v in row["properties"].items():
            props.setdefault(k, v)
        defs.update(row["$defs"])
    return {"type": "object", "properties": props, "$defs": defs}


def _refs(node, out: set) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            out.add(ref[len("#/$defs/"):])
        for v in node.values():
            _refs(v, out)
    elif isinstance(node, list):
        for v in node:
            _refs(v, out)


def action_arguments(tool: str, action: str) -> Optional[dict]:
    """One action's arguments as a JSON schema: properties, required and the
    $defs they use."""
    row = ACTION_SCHEMAS.get((tool, action))
    if row is None:
        return None
    needed: set = set()
    _refs(row["properties"], needed)
    seen: set = set()
    while needed - seen:
        n = (needed - seen).pop()
        seen.add(n)
        _refs(row["$defs"].get(n, {}), needed)
    out: dict[str, Any] = {"type": "object", "properties": row["properties"], "required": row["required"]}
    if seen:
        out["$defs"] = {n: row["$defs"][n] for n in sorted(seen) if n in row["$defs"]}
    return out


def _all_tables() -> dict:
    out = dict(TABLES)
    if config.MAINTENANCE_ENABLED:
        from backend.maintenance import mcp_tools as maintenance_tools

        out.update(maintenance_tools.TOOL_TABLES)
    return out


def action_schema(spec: str) -> dict[str, Any]:
    """One action in full ("analyse.fit", "maintenance.positions.create"):
    what it does, its arguments in a line and as JSON schema, and the call."""
    tool, _, action = spec.replace(" ", ".", 1).partition(".")
    tables = _all_tables()
    if tool not in tables or action not in tables[tool][1] or (tool, action) not in ACTION_SCHEMAS:
        known = ", ".join(f"{t}.<{s}>" for t, (s, _) in tables.items())
        raise ToolError(f"No action '{spec}'. Give '<tool>.<action>', e.g. 'analyse.fit' ({known}).")
    selector = tables[tool][0]
    row = ACTION_SCHEMAS[(tool, action)]
    return {"tool": tool, selector: action, "does": row["does"], "takes": row["takes"],
            "arguments": action_arguments(tool, action),
            "call": f"{tool}({selector}='{action}', args={{…}})"}


_GuideTopic = Literal[tuple(mcp_guide.TOPICS)]  # type: ignore[valid-type]


def guide(ctx: Context, topic: Annotated[Optional[_GuideTopic], Field(description=(
        "The how-to to read; leave it out for the list of topics."))] = None,
          action: Annotated[Optional[str], Field(description=(
              "'<tool>.<action>', e.g. 'analyse.fit': that action's full argument schema."))] = None,
          ) -> dict[str, Any]:
    topics = {name: summary for name, (summary, _) in mcp_guide.TOPICS.items()}
    out: dict[str, Any] = {}
    if action is not None:
        out["action"] = action_schema(action)
    if topic is not None:
        out.update({"topic": topic, "guide": mcp_guide.TOPICS[topic][1]})
    if topic is None or action is None:
        out["topics"] = topics
    return out


guide.__doc__ = ("How-tos by topic, and any action's schema "
                 "(action='analyse.fit'). Read the topic before a new task.")
