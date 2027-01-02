"""MCP tools for Reliafy Maintenance.

Registered on the MCP server only when ``MAINTENANCE_ENABLED``, and listed only
to people who may use Maintenance. They act on the caller's personal workspace,
like the other MCP tools.

A few tools, each doing one area's work (Anthropic's guidance for tools agents
use: fewer, namespaced, well described):

* reads: ``maintenance overview`` (start here), ``maintenance guide`` (how-tos
  by topic), ``maintenance get.…`` / ``maintenance list.…`` (any kind of record, by
  ``kind``) and ``maintenance view_photo`` (an image, which can't share the
  others' structured output);
* writes: ``maintenance_<area>(action, ...)``, one per area;
* graph queries in Cypher (#423): ``maintenance graph_schema`` and
  ``maintenance graph_query``, listed and answered only for the people
  ``access.graph_query_allowed`` lets run them (everyone else is told there's no
  such tool), as is the guide's ``graph`` topic.

Reads and writes are separate tools: Claude approves a tool, not an action, and
an API token's scope follows the tool's read / write annotation. Each tool's
arguments are the union of its actions'; :func:`check` holds every call to its
action's own (the tables in mcp_tables.py, which also write the tool's description).
Gating, the heavy slots and the usage log go by ``tool.action`` (see
``mcp_server._tool``'s ``call_key``).

Layout: each area is a plain function (its signature and docstring are its schema and text)
in ``actions/<area>.py``; ``tools.py`` is the one table of them, in the order they are
registered; ``registry.py`` holds what registration fills and ``register`` / ``unregister``;
``shared.py`` is what the actions share (the caller's workspace, refusals as tool errors, the
argument shapes several areas take). A new area function goes in its ``actions`` module with
one line in ``tools.py``; a new action of an area is a row in its table (mcp_tables.py) and a
branch in its function. This module is the way in: it exposes every name read from outside.
"""

from backend.maintenance import apply as apply_mod  # noqa: F401
from backend.maintenance import mcp_guide  # noqa: F401
from backend.maintenance.progression import PROGRESSION  # noqa: F401
from backend.mcp_actions import Table, check  # noqa: F401
from backend.mcp_actions import choice as _choice  # noqa: F401

# The tables (what each action takes) and the helpers that stand on their own live in
# mcp_tables.py and mcp_helpers.py; they are read through here too, the same objects under the same names.
from backend.maintenance.mcp_tables import (  # noqa: F401
    PRO_FIT_CALLS, HEAVY_CALLS, Measurement, Trigger, Rule, Restoration, Support, OlderThan, Shutdown,
    Resources, GET_KINDS, LIST_KINDS, POSITIONS, FITMENTS, ITEMS, FAILURE_MODES, FAILURE_REPORTS, PRODUCTS,
    TASKS, PROPOSALS, WORK_ORDERS, PACKAGES, MEASUREMENTS, SIGNALS, SIGNAL_DATA, LOCATIONS, PARTS,
    STRUCTURE_ACTIONS, RELIABILITY, POSITION_MODELS, TOPOLOGY, ITEM_CLASSES, MANUFACTURERS, ATTACHMENTS,
    RCM, PLANS, PLAN_DATA, STORES, STORE_DATA, WORKSPACE, WORK_MANAGEMENT_ACTIONS, TABLES,
)
from backend.maintenance.mcp_helpers import (  # noqa: F401
    _d, _tree_row, _not_found, _lean_rcm, _choice_words, _mode_clock, rcm_apply_interval,
)
from backend.maintenance.mcp_helpers import _LABELS, _CALCULATOR, _db_handle  # noqa: F401

# What registration fills, and the two functions that do it.
from backend.maintenance.mcp_tools.registry import (  # noqa: F401
    AREAS, BODIES, GRAPH_TOOL_NAMES, GUIDE_ONLY, MODELS, READ_KEYS, TOOL_NAMES, TOOL_TABLES, _ORIGINAL,
    register, scope_of, unregister,
)
