"""The core MCP tools, in parts. ``backend/mcp_server.py`` is the way in: it imports these
modules in the order the tools are registered and re-exports every name, so import from
there (``from backend.mcp_server import ...``), as the REST twin, Reliafy Maintenance's tools
and the tests do.

Imports here are absolute, so ``from mcp.server...`` inside this package is still the MCP SDK.
"""
