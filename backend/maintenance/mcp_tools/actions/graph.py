"""Graph queries in Cypher: ``graph_schema`` and ``graph_query``, answered only for the people
``access.graph_query_allowed`` lets run them (everyone else is told there is no such action).
"""
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance import graph_cypher
from backend.maintenance.access import graph_query_allowed
from backend.maintenance.runtime import get_store
from backend.mcp.auth import _caller
from backend.mcp.context import _db
from backend.services import access as access_service


def graph_caller(ctx: Context, name: str) -> tuple[dict, list[str]]:
    """The caller, and the workspaces they may read (their own, their teams'),
    or the same refusal as a tool that isn't there."""
    user = _caller(ctx)
    if not graph_query_allowed(user):
        raise ToolError(f"Unknown action: {name[len('maintenance_'):]}")
    teams = access_service.user_teams(_db(), user["uid"])
    return user, [user["uid"], *(access_service.team_principal(t["_id"]) for t in teams)]


def graph_run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except graph_cypher.GraphQueryError as err:
        raise ToolError(str(err)) from None


def maintenance_graph_schema(ctx: Context) -> dict[str, Any]:
    """The maintenance graph as maintenance graph_query sees it, for this workspace: each node label
    with its count and property keys (type, how many have it), each relationship type with its
    count and the labels it connects, the conventions (dates are ISO text, open statuses, retired
    flags, how the structures link), worked example queries that run as they are, the limits, and
    how current the copy is. Read it before writing a query."""
    user, readable = graph_caller(ctx, "maintenance_graph_schema")
    return graph_run(graph_cypher.graph_schema, get_store(), user["uid"], readable)


def maintenance_graph_query(
        cypher: Annotated[str, Field(description=(
            "One read-only Cypher statement. Match on {ns: $ns, org: $org} (passed for you). No CREATE, "
            "MERGE, SET, DELETE, REMOVE, CALL, procedures or plugin functions."))],
        ctx: Context,
        params: Annotated[dict[str, Any] | None, Field(description=(
            "Values for the query's other $parameters, e.g. {\"id\": \"...\"}. Not org or ns."))] = None,
        limit: Annotated[int | None, Field(ge=1, le=graph_cypher.HARD_MAX_ROWS, description=(
            "Most rows to return (default 1000, at most 5000)."))] = None,
        include_props: Annotated[bool | None, Field(description=(
            "Also give each node's whole stored record (nested values: checklists, stock moves, "
            "nameplates) as props."))] = None) -> dict[str, Any]:
    """Your own read-only Cypher on this workspace's maintenance graph (a copy in Neo4j kept up
    to date in the background), for questions the other tools don't answer in one call: what's
    downstream of a position, items of a class fitted in an area, open work with no redundancy,
    failures by class, spares short. Read maintenance graph_schema first (labels, relationships,
    worked examples) and maintenance guide topic graph. Returns columns and rows (nodes as label,
    id and plain properties; dates as ISO text), truncated with a note past the limits, and
    freshness: how current the copy is."""
    user, readable = graph_caller(ctx, "maintenance_graph_query")
    return graph_run(graph_cypher.run_query, get_store(), user["uid"], cypher, params, limit,
                     bool(include_props), readable)
