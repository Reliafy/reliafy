"""Who may use Reliafy Maintenance while it's in development.

On when ``MAINTENANCE_ENABLED``; then everyone on a single-user install (sign-in
off), and on a deployment only operators (``ADMIN_EMAILS``) and the addresses in
``MAINTENANCE_EMAILS``. Graph queries in Cypher (#423) are narrower still:
:func:`graph_query_allowed`.

The asset tree and failure reports are wider (Derryn, 12 Dec 2026): every
signed-in account, in its own workspaces, may use the tree (positions, items,
locations, what's fitted, failure modes) and the failure reports on it
(:func:`tree_allowed`). Since 22 Dec 2026 that includes the tree's Excel import and
export (without counters and item classes) and FME(C)A scoring (functions, failure
modes, their scores and criticality: fmea_read.py), without the RCM's decisions. The rest (tasks, work orders, packages, strategy,
parts and stock, measurements, models) stays with :func:`allowed`.
"""

from __future__ import annotations

from backend import config


def allowed(user: dict | None) -> bool:
    if not config.MAINTENANCE_ENABLED or not user:
        return False
    if config.AUTH_DISABLED:
        return True
    from backend.services import billing as billing_service

    email = (user.get("email") or "").strip().lower()
    trusted = billing_service.email_trusted(user)
    return trusted and (email in config.MAINTENANCE_EMAILS or billing_service.is_admin_user(user))


def tree_allowed(user: dict | None) -> bool:
    """Whether the caller may use the asset tree and its failure reports: anyone
    signed in, with Maintenance on. Everyone :func:`allowed` is, too."""
    return bool(config.MAINTENANCE_ENABLED and user)


def access_payload(user: dict | None) -> dict:
    """What the app asks on load (GET /api/maintenance/access): ``allowed`` (all of
    Maintenance), ``tree`` (the asset tree and failure reports), ``graph``."""
    full = allowed(user)
    return {"allowed": full, "tree": full or tree_allowed(user), "graph": graph_query_allowed(user)}


def graph_query_allowed(user: dict | None) -> bool:
    """Who may run their own Cypher on the maintenance graph (#423): only the
    addresses in ``GRAPH_QUERY_EMAILS`` (empty: no one), and only with
    Maintenance. Never from operator status alone. Every way in (the app's API,
    MCP, the guide) asks this."""
    if not config.GRAPH_QUERY_EMAILS or not user or not allowed(user):
        return False
    email = (user.get("email") or "").strip().lower()
    if not email or email not in config.GRAPH_QUERY_EMAILS:
        return False
    from backend.services import billing as billing_service

    return billing_service.email_trusted(user)
