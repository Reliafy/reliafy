"""Names that tests (and extensions) replace on ``backend.mcp_server`` at run time.

When the MCP layer was one module, replacing ``mcp_server._caller`` changed what every tool
saw. Code in this package gets the same by calling these: each looks the name up on
``backend.mcp_server`` at the moment of the call. The real functions are in
backend/mcp/auth.py (``_caller``, ``_owners``, ``_authenticate_request``) and
backend/mcp_server.py (``_run_in_slot``).

A replaced constant (``PRO_ONLY_TOOLS``, ``BEARER_RESOLVERS``, ``_JOINT_WAIT_S``) is read the
same way where it is used: ``_mcp_server().NAME``.
"""


def _mcp_server():
    """``backend.mcp_server``, imported when first needed (it imports this package)."""
    from backend import mcp_server

    return mcp_server


def _caller(*args, **kwargs):
    return _mcp_server()._caller(*args, **kwargs)


def _owners(*args, **kwargs):
    return _mcp_server()._owners(*args, **kwargs)


def _run_in_slot(*args, **kwargs):
    return _mcp_server()._run_in_slot(*args, **kwargs)


def _authenticate_request(*args, **kwargs):
    return _mcp_server()._authenticate_request(*args, **kwargs)
