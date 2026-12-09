"""Who is calling: a bearer token mapped to its user and plan, and the user of a tool call.

Part of the core MCP tools (see backend/mcp_server.py, which re-exports every name here).
:data:`BEARER_RESOLVERS` is read through ``backend.mcp_server`` at each call, where tests
replace it. :func:`_caller`, :func:`_owners` and :func:`_authenticate_request` are the real
ones; the rest of the package calls them as ``auth._caller(...)``, so a test replaces them here.
"""
from typing import Any, Callable, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from backend import config
from backend.services import billing as billing_service
from backend.services import oauth as oauth_service
from backend.services import tokens as tokens_service
from backend.services import usage as usage_service

from backend.mcp.context import _db


MCP_PRO_REQUIRED = (
    "MCP access with an API token is part of Reliafy Pro. Upgrade to Pro, then create an API "
    "token under Settings > API access (or sign in to Reliafy from your MCP client)."
)


# ---------------------------------------------------------------------------
# Auth: bearer token -> user
# ---------------------------------------------------------------------------

BearerResolver = Callable[[Any, str], Optional[dict]]


def _api_token_user(db, raw: str) -> dict | None:
    """Personal API tokens (``rlf_…``). ``verify`` also stamps ``last_used_at``."""
    if not raw.startswith("rlf_"):
        return None
    return tokens_service.verify(db, raw)


def _oauth_access_user(db, raw: str) -> dict | None:
    """OAuth access tokens (``rlfo_…``) minted for this MCP resource."""
    return oauth_service.verify_access_token(db, raw)


# Tried in order; the first to return a user wins. Each gets the raw bearer
# value and returns ``{uid, email, name, …}`` or None.
BEARER_RESOLVERS: list[BearerResolver] = [_api_token_user, _oauth_access_user]


def resolve_bearer(db, raw: str) -> dict | None:
    """Map a raw bearer token to its user, or None if no resolver accepts it."""
    raw = (raw or "").strip()
    if not raw:
        return None
    for resolver in _mcp_server().BEARER_RESOLVERS:
        user = resolver(db, raw)
        if user:
            if config.LOCAL_AUTH:
                # A local account that's been disabled: its tokens stop too.
                from backend import local_accounts

                role = local_accounts.account_role(db, user.get("uid") or "")
                if role in ("disabled", None):  # switched off, or no longer an account
                    return None
                if role == "read_only":
                    # A read-only account's tokens and connectors only read.
                    user = {**user, "via_token": True, "token_scopes": ["read"]}
            return user
    return None


def authenticate(db, authorization: str | None) -> tuple[int, dict | None, str]:
    """``(status, user, message)`` for an MCP request's Authorization header:
    200 with the user, 401 (missing/invalid) or 403 (valid API token, not
    entitled).

    The user carries ``mcp_plan``: 'pro' for anyone with API access (Pro,
    operators, self-hosted — the only way an ``rlf_`` token gets in), else
    the OAuth user's own plan, 'agent' (grandfathered) or 'free' (the daily
    allowance), which :func:`_gate` gates tools and quotas on."""
    scheme, _, raw = (authorization or "").partition(" ")
    if config.AUTH_DISABLED and not config.BILLING_ENABLED and not raw.strip():
        # Single-user mode (a local or self-hosted install with sign-in off):
        # MCP needs no token, like the app. AUTH_DISABLED is refused on Cloud Run,
        # and a deployment with billing on serves many accounts, so there a
        # request always needs a token whatever AUTH_DISABLED says.
        return 200, {"uid": config.DEV_USER_ID, "email": "dev@local", "name": "Dev User",
                     "email_verified": True, "mcp_plan": "pro"}, ""
    if scheme.lower() != "bearer" or not raw.strip():
        return 401, None, (
            "Sign in to Reliafy to use it from Claude (the client starts OAuth from this response), "
            "or send 'Authorization: Bearer rlf_…' with an API token from Settings > API access."
        )
    user = resolve_bearer(db, raw)
    if user is None:
        return 401, None, "Invalid, expired or revoked token."
    if not (tokens_service.has_scope(user, "read") or tokens_service.has_scope(user, "write")):
        return 403, None, (
            "This API token can only push data (ingest scope). To use Reliafy over MCP, create a token "
            "with the read (and write, for saving) scope under Settings > API access.")
    plan = billing_service.mcp_plan(db, user)
    if plan == "pro":
        return 200, {**user, "mcp_plan": "pro"}, ""
    if not user.get("via_oauth"):
        usage_service.record(db, uid=user["uid"], channel="mcp", feature="connect", outcome="locked",
                             plan=plan, client=usage_service.client_of(user))
        return 403, None, MCP_PRO_REQUIRED
    return 200, {**user, "mcp_plan": plan}, ""


def _caller(ctx: Context) -> dict:
    """The authenticated user the HTTP layer attached to this request."""
    request = ctx.request_context.request
    user = getattr(getattr(request, "state", None), "reliafy_user", None)
    if not user:
        raise ToolError("Not authenticated.")
    return user


def _owners(uid: str) -> list[str]:
    """Reads see the caller's own artifacts plus the shared samples (as /api/v1)."""
    return [uid, config.SAMPLE_OWNER]


def _authenticate_request(authorization: str | None) -> tuple[int, dict | None, str]:
    return authenticate(_db(), authorization)


def _mcp_server():
    """``backend.mcp_server``, read when called: tests replace some of its names
    (PRO_ONLY_TOOLS, BEARER_RESOLVERS, _JOINT_WAIT_S). It imports this package, so
    it can't be imported at the top."""
    from backend import mcp_server

    return mcp_server
