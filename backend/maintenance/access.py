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

``MAINTENANCE_FOR_PRO`` (off by default) opens the rest to Reliafy Pro, workspace by
workspace rather than person by person: a personal workspace whose user has Pro, and a
team's while its owner's Pro covers it, for every member (those with Pro change it, the
rest view, as everywhere in the app: backend/services/access.py). The people
:func:`allowed` lets in with it off keep what they had.

When a plan ends, nothing is deleted for it. A personal workspace that holds more than a
Free one can make (:data:`PRO_LABELS`) opens to read, and its tree and failure reports change
within the Free limits; a team's is read-only. The daily run raises nothing in either
(:func:`active`). A field report's content still goes on the day it shows, plan or no plan
(captures.retention_run), so the person whose workspace it is may still keep one or delete it
(``keep_reports``). With Pro again everything carries on from where it was.

Somebody who may only view a team's workspace may still report a problem in it (``report``,
work_requests.py): a request of their own and its photos, and nothing else. Not in a frozen team.

Every way in (the app's routes, MCP, API tokens, the CLI, ingest, the phone upload page,
field reports, offline sync, the daily run, search, Home, the menu) asks
:func:`access_of`, about a request's :class:`~backend.services.access.AccessCtx` or about
a person and the workspace they mean. ``allowed(ctx.user)`` asks about that person's own
workspace, so a route asks ``allowed(ctx)``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from backend import config
from backend.maintenance.core.errors import work_management_on

logger = logging.getLogger(__name__)

#: What only the rest of Maintenance makes, never the asset tree and failure reports alone: a
#: workspace without Pro holding any of it had Maintenance before, and may still read it all.
PRO_LABELS = ("Task", "WorkOrder", "WorkPackage", "MeasurementPoint", "OperatingPlan", "ModelLink",
              "SignalChannel", "Stock", "PartOrder", "Capture")

ENDED_MSG = ("Your Pro plan has ended, so tasks, work orders and the rest of Maintenance are read-only. Everything "
             "is kept, field reports until the day each one shows, and no work is raised meanwhile. With Pro again "
             "you carry on where you left off.")
PRO_MSG = ("Tasks, work orders, packages, readings, parts and forecasts on your asset tree are part of Reliafy Pro. "
           "Upgrade to Pro to use them.")


@dataclass(frozen=True)
class Access:
    """What one person may do with Maintenance in one workspace."""

    tree: bool = False  # the asset tree and its failure reports, to read
    all: bool = False  # all of Maintenance, to read
    edit: bool = False  # all of Maintenance, to change
    edit_tree: bool = False  # the tree and its failure reports, to change
    keep_reports: bool = False  # a field report's last day, to change: keep it, or delete it now
    report: bool = False  # to report a problem, whether or not anything else may be changed
    code: str | None = None  # why something here can't be changed: the refusal's code
    why: str | None = None  # ... and in words

    def read_only(self, keep_reports: bool = False) -> tuple[str, str] | None:
        """(message, code) a Maintenance made for this person refuses every change with, or None
        where all of it may be changed (Maintenance.read_only). ``keep_reports``: one made only to
        keep or delete a field report."""
        if self.edit or (keep_reports and self.keep_reports):
            return None
        return self.why or PRO_MSG, self.code or "pro_required"

    def refusal(self, tree: bool = False, keep_reports: bool = False) -> tuple[int, dict] | None:
        """(status, body) refusing a change here, or None where it may be made: as every other
        write refused for a plan (services/access.py). ``tree``: a change to the tree or its
        failure reports. ``keep_reports``: keeping or deleting a field report."""
        if self.edit or (tree and self.edit_tree) or (keep_reports and self.keep_reports):
            return None
        return 402, {"detail": self.why or PRO_MSG, "code": self.code or "pro_required", "upgrade": True}


NONE = Access()


def _person(user: dict) -> bool:
    """The people let in one by one: everyone where sign-in is off, else operators and
    MAINTENANCE_EMAILS."""
    if config.AUTH_DISABLED:
        return True
    from backend.services import billing as billing_service

    email = (user.get("email") or "").strip().lower()
    trusted = billing_service.email_trusted(user)
    return trusted and (email in config.MAINTENANCE_EMAILS or billing_service.is_admin_user(user))


def _has_pro(user: dict) -> bool:
    """Whether this person's plan brings Maintenance to their own workspace: Pro, an operator, or
    an install with no plans at all (billing off)."""
    from backend.db import get_db
    from backend.services import billing as billing_service

    return billing_service.premium_compute_allowed(get_db(), user)


def holds_records(org: str) -> bool:
    """Whether the workspace holds what only the rest of Maintenance makes. Kept until the graph
    changes (read_cache.py): every request of an account without Pro asks."""
    from backend.maintenance.read_cache import cached
    from backend.maintenance.runtime import get_store

    try:
        store = get_store()
        if not store.event_count(org):
            return False
        return cached(store, ("holds_records", org), lambda: any(store.count(org, label) for label in PRO_LABELS))
    except Exception:  # noqa: BLE001 - the rest of the app never fails for want of this answer
        logger.exception("Couldn't read whether a workspace holds maintenance records")
        return False


@dataclass(frozen=True)
class _Place:
    """The workspace asked about, and what the person is in it."""

    org: str
    personal: bool = True
    member: bool = True
    frozen: bool = False  # a team whose owner's Pro has ended
    view_only: bool = False  # a member of it without Pro
    public: bool = False  # a public link's reader


def _place_of(ctx) -> _Place:
    from backend.services import access as access_service

    return _Place(ctx.write_owner, ctx.is_personal, True, ctx.frozen, ctx.member_view_only,
                  access_service.is_public_link(ctx))


def _place(user: dict, org: str | None) -> _Place:
    """The workspace an owner id names, for someone with no request (an upload link's maker, a
    shared diagram's owner): membership and plans read as a request's are (get_access)."""
    uid = user.get("uid")
    if not org or org == uid:
        return _Place(org or uid)
    from backend.db import get_db
    from backend.services import access as access_service
    from backend.services import billing as billing_service

    db = get_db()
    team = next((t for t in access_service.user_teams(db, uid)
                 if access_service.team_principal(t["_id"]) == org), None)
    if team is None:
        return _Place(org, personal=False, member=False)
    return _Place(org, False, True, access_service.team_frozen(db, team, billing_service),
                  not access_service.member_can_edit(db, user, billing_service))


def access_of(who, org: str | None = None) -> Access:
    """What a person may do with Maintenance. ``who``: a request's AccessCtx (its active
    workspace), or a user, in the workspace of the owner id ``org`` (left out: their own)."""
    user = who if who is None or isinstance(who, dict) else who.user
    if not config.MAINTENANCE_ENABLED or not user:
        return NONE
    at = _place(user, org) if user is who else _place_of(who)
    person = _person(user)
    from backend.services import access as access_service

    # Why a team's workspace can't be changed, as the rest of the app says it.
    code, why = (("team_frozen", access_service.FROZEN_MSG) if at.frozen else
                 ("member_pro_required", access_service.MEMBER_PRO_MSG) if at.view_only else (None, None))
    may = at.member and code is None
    if not config.MAINTENANCE_FOR_PRO:
        return Access(tree=True, all=person, edit=person and may, edit_tree=may, keep_reports=person and may,
                      report=person and at.member and not at.frozen and not at.public, code=code, why=why)
    if at.public or not at.member:
        return NONE
    if at.personal:
        if person or _has_pro(user):
            return Access(tree=True, all=True, edit=True, edit_tree=True, keep_reports=True, report=True)
        if holds_records(at.org):
            return Access(tree=True, all=True, edit_tree=True, keep_reports=True, code="maintenance_ended",
                          why=ENDED_MSG)
        return Access(tree=True, edit_tree=True, code="pro_required", why=PRO_MSG)
    everything = person or not at.frozen or holds_records(at.org)
    return Access(tree=True, all=everything, edit=everything and may, edit_tree=may,
                  keep_reports=everything and may, report=everything and not at.frozen, code=code, why=why)


def allowed(who, org: str | None = None) -> bool:
    """Whether the caller may open all of Maintenance (to read, at least): see :func:`access_of`."""
    return access_of(who, org).all


def opens_in(db, team: dict):
    """``ask(user)``: whether a member of this team may open its Maintenance (to read, at least), as
    :func:`allowed` says of the team's workspace; what is the same for every member is looked up once."""
    from backend.services import access as access_service
    from backend.services import billing as billing_service

    everyone = config.MAINTENANCE_ENABLED and config.MAINTENANCE_FOR_PRO and (
        not access_service.team_frozen(db, team, billing_service)
        or holds_records(access_service.team_principal(team["_id"])))
    return lambda user: bool(everyone or (config.MAINTENANCE_ENABLED and _person(user)))


def tree_allowed(user: dict | None) -> bool:
    """Whether the caller may use the asset tree and its failure reports: anyone
    signed in, with Maintenance on. Everyone :func:`allowed` is, too."""
    return bool(config.MAINTENANCE_ENABLED and user)


def active(db, org: str) -> bool:
    """Whether work is raised in this workspace by itself (the daily run, daily.py): always, until
    Maintenance comes with Pro; then while its plan covers it. ``db``: the run's own database."""
    if not config.MAINTENANCE_FOR_PRO or not config.BILLING_ENABLED:
        return True
    from backend.services import access as access_service
    from backend.services import billing as billing_service
    from backend.services import email_trust

    if access_service.is_team_owner(org):
        team = db.teams.find_one({"_id": org[len(access_service.TEAM_PREFIX):]})
        return team is not None and not access_service.team_frozen(db, team, billing_service)
    if billing_service.account(db, org)["is_pro"]:
        return True
    doc = db.users.find_one({"_id": org}) or {}
    if (doc.get("email") or "").strip().lower() not in {*config.ADMIN_EMAILS, *config.MAINTENANCE_EMAILS}:
        return False  # before the address's verification is looked up
    return _person({**doc, "uid": org, "email_verified": email_trust.profile_flag(db, org, doc)})


def access_payload(who) -> dict:
    """What the app asks on load and on every change of workspace (GET /api/maintenance/access):
    ``allowed`` (all of Maintenance, to read at least), ``tree`` (the asset tree and failure
    reports), ``graph``; ``edit`` and ``edit_tree``, whether each may be changed, with ``why``
    not (and its ``code``); ``keep_reports``, whether a field report may be kept or deleted;
    ``report``, whether a problem may be reported;
    ``pro``, whether Pro would add something here; ``work_orders``, whether this workspace shows
    them."""
    a = access_of(who)
    return {"allowed": a.all, "tree": a.tree, "graph": graph_query_allowed(who), "edit": a.edit,
            "edit_tree": a.edit_tree, "keep_reports": a.keep_reports, "report": a.report, "code": a.code, "why": a.why,
            "pro": a.code in ("pro_required", "maintenance_ended"), "work_orders": _work_orders(who, a)}


def _work_orders(who, a: Access) -> bool:
    if not a.all or not work_management_on():
        return work_management_on()
    from backend.maintenance.runtime import get_store
    from backend.maintenance.workspace_settings import work_orders_chosen

    return work_orders_chosen(get_store(), who["uid"] if isinstance(who, dict) else who.write_owner)


def graph_query_allowed(who) -> bool:
    """Who may run their own Cypher on the maintenance graph (#423): only the
    addresses in ``GRAPH_QUERY_EMAILS`` (empty: no one), and only with
    Maintenance. Never from operator status alone. Every way in (the app's API,
    MCP, the guide) asks this."""
    if not config.GRAPH_QUERY_EMAILS or not who or not allowed(who):
        return False
    user = who if isinstance(who, dict) else who.user
    email = (user.get("email") or "").strip().lower()
    if not email or email not in config.GRAPH_QUERY_EMAILS:
        return False
    from backend.services import billing as billing_service

    return billing_service.email_trusted(user)
