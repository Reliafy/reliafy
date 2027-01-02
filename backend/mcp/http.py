"""The ``/mcp`` HTTP endpoint (ASGI): the off switch, authentication and the rate limit in
front of the SDK's Streamable HTTP transport, and the request log.

Part of the core MCP tools (see backend/mcp_server.py, which re-exports every name here).
"""
import logging
import time
from contextlib import asynccontextmanager

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from backend import config
from backend.services import mcp_switch
from backend.services import oauth as oauth_service
from backend.services import usage as usage_service

from backend.mcp.context import _db
from backend.mcp import auth as _auth
from backend.mcp.plans import _usage_plan
from backend.mcp.server import mcp

#: The MCP layer's one logger, under the name it has always had, so its log lines read as before.
logger = logging.getLogger("backend.mcp_server")


# ---------------------------------------------------------------------------
# HTTP endpoint (ASGI): auth in front of the SDK's Streamable HTTP transport
# ---------------------------------------------------------------------------

class McpHttpApp:
    """The ``/mcp`` ASGI endpoint.

    Refuses every request while MCP is switched off (503, before anything
    else), authenticates the rest (401 / 403 / 429 before the MCP layer sees
    it), attaches the user to the request scope for the tools, and hands the
    request to the SDK's session manager, whose task group must be running —
    :meth:`lifespan` is entered from the FastAPI app's lifespan. A fresh
    manager is built per lifespan (the SDK allows one ``run()`` per manager).
    """

    def __init__(self, server: MCPServer):
        self.server = server
        self._manager = None

    @asynccontextmanager
    async def lifespan(self):
        self.server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            # DNS-rebinding protection guards servers on localhost that trust
            # the browser. Every request here must carry a bearer token a
            # browser won't attach on its own, and the Host varies by
            # deployment (reliafy.com, Cloud Run, self-hosted), so it's off.
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        manager = self.server.session_manager
        async with manager.run():
            self._manager = manager
            try:
                yield
            finally:
                self._manager = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":  # pragma: no cover - mounted on an HTTP route
            return
        if not await mcp_switch.is_on():
            # Switched off: answered before authentication, so no client
            # starts an OAuth sign-in or holds a request open.
            mcp_switch.log_refusal(scope["method"], scope["path"])
            await JSONResponse({"detail": mcp_switch.OFF_MESSAGE}, status_code=503,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        status, user, message = await anyio.to_thread.run_sync(
            _auth._authenticate_request, Headers(scope=scope).get("authorization"))
        if user is None:
            # 401 carries the RFC 9728 pointer Claude needs to start OAuth
            # sign-in (and to refresh when an access token expires).
            headers = {"WWW-Authenticate": oauth_service.www_authenticate(
                "invalid_token" if message.startswith("Invalid") else None)} if status == 401 else None
            await JSONResponse({"detail": message}, status_code=status, headers=headers)(scope, receive, send)
            return
        try:
            from backend.services.api_rate import _rate_check

            _rate_check(user["uid"])
        except HTTPException as exc:
            await JSONResponse({"detail": exc.detail}, status_code=exc.status_code)(scope, receive, send)
            return
        if scope["method"] != "POST":
            # Stateless: no sessions to DELETE, and nothing will ever be pushed
            # on a standalone GET stream — which would otherwise hold an idle
            # connection open until the platform timeout. The spec lets a
            # server answer 405 here; clients then just POST.
            await JSONResponse({"detail": "Use POST — this MCP server is stateless."},
                               status_code=405, headers={"Allow": "POST"})(scope, receive, send)
            return
        if self._manager is None:
            await JSONResponse({"detail": "The MCP service is starting — retry shortly."},
                               status_code=503)(scope, receive, send)
            return
        scope = {**scope, "state": {**(scope.get("state") or {}), "reliafy_user": user}}
        # Keep the first few KB of the body as it streams past, to read the
        # JSON-RPC method(s): for the request log below, and to note
        # initialize / tools/list in usage (tool calls log themselves).
        body, done = bytearray(), [False]
        response = {"status": 0, "type": "", "started": None, "finished": False}
        started = time.monotonic()

        async def receive_tap():
            message = await receive()
            if message["type"] == "http.request" and len(body) <= _SNIFF_BYTES:
                body.extend(message.get("body", b"")[: _SNIFF_BYTES + 1 - len(body)])
                done[0] = not message.get("more_body", False)
            return message

        async def send_tap(message):
            if message["type"] == "http.response.start":
                response["status"] = message["status"]
                response["started"] = time.monotonic() - started
                response["type"] = Headers(raw=message.get("headers") or []).get("content-type", "")
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                response["finished"] = True
            await send(message)

        # A request that outlives the cap is ended here: one left open holds
        # the instance (and its bill) until the platform's own timeout.
        with anyio.move_on_after(config.MCP_REQUEST_TIMEOUT_S) as cap:
            try:
                await self._manager.handle_request(scope, receive_tap, send_tap)
            finally:
                _log_request(bytes(body) if done[0] else None, response,
                             time.monotonic() - started, user)
        if cap.cancelled_caught and response["started"] is None:
            await JSONResponse({"detail": "The request took too long and was stopped."},
                               status_code=504)(scope, receive, send)
            return
        if usage_service.enabled() and done[0] and len(body) <= _SNIFF_BYTES:
            methods = _protocol_methods(bytes(body))
            if methods:
                await anyio.to_thread.run_sync(_log_protocol, user, methods, response["status"])


_SNIFF_BYTES = 8192


def _log_word(value) -> str:
    """A name a client sent, for one log line: short, on one line, "?" when it isn't text."""
    if not isinstance(value, str):
        return "?"
    return "".join(c if c.isprintable() else " " for c in value[:80])


def _rpc_summary(raw: bytes | None) -> str:
    """What a JSON-RPC body (or batch) carries, for the request log: each
    message's method, or ``response`` for a client's reply. Never the
    params or results."""
    import json

    if raw is None:
        return "(body not read)"
    if len(raw) > _SNIFF_BYTES:
        return "(large body)"
    try:
        msg = json.loads(raw or b"null")
    except ValueError:
        return "(not JSON)"
    items = msg if isinstance(msg, list) else [msg]
    parts = []
    for m in items:
        if not isinstance(m, dict):
            parts.append("?")
        elif "method" in m:
            name = _log_word(m["method"])
            if name == "tools/call":
                params = m.get("params")
                name += ":" + _log_word(params.get("name") if isinstance(params, dict) else None)
            parts.append(name)
        else:
            parts.append("response")
    return ",".join(parts) or "(empty)"


def _log_request(raw: bytes | None, response: dict, seconds: float, user: dict) -> None:
    """One line per MCP request: its method(s), how it was answered and how
    long the request stayed open, slow ones (over 10 s) as a warning."""
    started = response["started"]
    line = ("%s: status %s, %s, response %s, open %.2f s, client %s" % (
        _rpc_summary(raw), response["status"] or "-", response["type"] or "no type",
        ("started after %.2f s, %s" % (started, "complete" if response["finished"] else "NOT complete"))
        if started is not None else "not started",
        seconds, usage_service.client_of(user)))
    logger.log(logging.WARNING if seconds > 10 else logging.INFO, "MCP request %s", line,
               extra={"duration_ms": round(seconds * 1000, 1)})


def _protocol_methods(raw: bytes) -> list[str]:
    """The initialize / tools/list methods in a JSON-RPC body (or batch)."""
    import json

    try:
        msg = json.loads(raw or b"null")
    except ValueError:
        return []
    items = msg if isinstance(msg, list) else [msg]
    return [m["method"] for m in items
            if isinstance(m, dict) and m.get("method") in ("initialize", "tools/list")]


def _log_protocol(user: dict, methods: list[str], status: int) -> None:
    try:
        db = _db()
        for method in methods:
            usage_service.record(
                db, uid=user["uid"], channel="mcp", feature=method,
                outcome="ok" if 200 <= status < 300 else "error",
                plan=_usage_plan(user), client=usage_service.client_of(user))
    except Exception:  # noqa: BLE001
        logger.warning("could not log an MCP connection", exc_info=True)


mcp_http_app = McpHttpApp(mcp)
