"""The daily maintenance run: raise work orders for tasks coming due, and email
each person a digest when there's new work. With work orders turned off (on the
deployment, WORK_MANAGEMENT, or in a workspace, workspace_settings.py) it raises
none there: it refits stale models and emails their proposals and spares short only.

A workspace whose plan ended (access.active) is passed over: nothing is raised,
refitted or sent. Its schedule isn't touched, so with Pro again the next run raises
what is due then, each task and package once however many of its dates went by. Field
reports are deleted on the day they show in every workspace, that one included
(captures.retention_run).

A personal workspace's digest goes to its person. A team's goes to no one yet:
:func:`people_to_email` is where that would change.

Called from the scheduled content job (backend/services/content_jobs.py), so
it needs no scheduler of its own. Runs once a day: a ``maintenance_runs``
document per date makes a repeat a no-op. The run's time is the same for
everyone; each workspace's dates (what's due, what's overdue, the day a work
order is opened) are worked out in its own time zone.
"""

from __future__ import annotations

import logging
from datetime import date

from backend import config
from backend.maintenance import forecast, loop, webhook_runner
from backend.maintenance.access import active, allowed
from backend.maintenance.service import Maintenance, work_management_on
from backend.maintenance.working_days import DEFAULT_NOTICE_DAYS
from backend.services import time_zones
from backend.services.access import is_team_owner

logger = logging.getLogger(__name__)

#: How early a job is raised, unless its task or package has its own notice (working_days.py).
HORIZON_DAYS = DEFAULT_NOTICE_DAYS


def _digest(work_orders: list[dict], overdue: list[dict], proposals=(), short_spares=(),
            forecast_short=(), below_reorder=(), skipped=(), work_orders_on: bool = True) -> tuple[str, str]:
    n = len(work_orders)
    parts = [f"{n} new work order{'s' if n != 1 else ''}"] if n else []
    if proposals:
        parts.append(f"{len(proposals)} proposed change{'s' if len(proposals) != 1 else ''}")
    subject = "Reliafy Maintenance: " + " and ".join(parts)
    lines = ["New work orders for tasks coming due:", ""] if n else []
    for w in work_orders:
        where = (w.get("subject") or w.get("position") or {}).get("name", "")
        lines.append(f"  #{w['number']} {w['title']} ({where}), due {w.get('due') or 'now'}")
    if skipped:
        lines += ["", "Tasks that couldn't get a work order (the others did):"]
        for k in skipped[:10]:
            lines.append(f"  {k['task']['name']}: {k['why']}")
    if overdue:
        lines += ["", f"Overdue: {len(overdue)} task{'s' if len(overdue) != 1 else ''}."]
        for t in overdue[:10]:
            lines.append(f"  {t['name']} ({(t.get('subject') or t.get('position') or {}).get('name', '')}), "
                         f"due {t['next_due']}")
    if proposals:
        lines += ["", "The records changed a non-repairable model, and it proposes:"]
        for pr in proposals:
            to = pr.get("proposed")
            change = f"every {to['interval']:g} {to['unit']}" if to else "run to failure"
            lines.append(f"  {(pr.get('task') or {}).get('name', '')} ({(pr.get('position') or {}).get('name', '')}): {change}")
        lines.append("  Accept or reject them on the Maintenance page.")
    if short_spares:
        lines += ["", "Critical spares below the minimum kept on hand:"]
        for v in short_spares[:10]:
            lines.append(f"  {v['part']['part_number']} {v['part']['name']} for {v['position']['name']}: "
                         f"{v['usable_on_hand']:g} usable, keep {v['min_on_hand'] or 0:g}")
    if forecast_short:
        lines += ["", "Critical spares the failure forecast needs more of next month than are in stock:"]
        for v in forecast_short[:10]:
            lines.append(f"  {v['part']['part_number']} {v['part']['name']} for {v['position_class']}: "
                         f"≈ {v['expected']:.1f} expected, {v['usable_on_hand']:g} usable")
    if below_reorder:
        lines += ["", "Spares below the reorder point their lead time needs:"]
        for v in below_reorder[:10]:
            level = f"{v['service_level']:.1%}".replace(".0%", "%")
            need = (f"keep a pool of {v['hold']:g}" if v["repairable"]
                    else f"reorder at {v['reorder_at']:g}, hold {v['hold']:g}")
            lines.append(f"  {v['part']['part_number']} {v['part']['name']} for {v['position_class']}: "
                         f"{v['usable_on_hand']:g} usable, {need} ({level} service level)")
    base = (config.PUBLIC_BASE_URL or "https://reliafy.com").rstrip("/")
    lines += ["", f"Open them: {base}/maintenance" if work_orders_on else f"Open Reliafy: {base}/home", "",
              "Turn these emails off on the Maintenance page.", "", "— Reliafy"]
    return subject, "\n".join(lines)


def people_to_email(db, org: str) -> list[dict]:
    """Who a workspace's digest goes to, as their profiles: the person whose workspace it is, unless
    they turned it off, have no address or haven't Maintenance.

    A team's: nobody yet. To email a team, return the members who want its digest here (each one's
    own choice, kept per team, not ``maintenance_digest_off``, which is about their own workspace),
    those still in the team whose plans cover it; :func:`digest_for` then says so, and the app shows
    its switch."""
    if is_team_owner(org):
        return []
    user = {**(db.users.find_one({"_id": org}) or {}), "uid": org}
    if user.get("maintenance_digest_off") or not user.get("email") or not allowed(user):
        return []
    return [user]


def digest_for(org: str, user: dict) -> bool:
    """Whether the daily digest could reach this person for this workspace, so whether its switch does
    anything: their own workspace, an address to send to, and email set up on this install."""
    from backend.services import email as email_service

    return org == user.get("uid") and bool(user.get("email")) and email_service.enabled()


def _run_org(db, store, org: str, result: dict, dry_run: bool, email_service) -> None:
    """The daily run for one organisation: its work orders, refits and digest."""
    m = Maintenance(store, org, "scheduler", limited=False, time_zone=time_zones.of_owner(db, org))
    m.system = True  # no approval rule holds what falls due
    m.by_notice = True  # a task or package with its own notice is raised that many days before (working_days.py)
    if dry_run:
        # A task in an active work package goes on its package's work order, not its own.
        due = [t for t in m.tasks_to_raise(HORIZON_DAYS)
               if not t["open_work_order"] and not (t.get("package") or {}).get("active")]
        result["orgs"] += 1
        # Work management off: the run would raise none (generate raises nothing either).
        result["work_orders"] += (len(due) + m.packages_due(HORIZON_DAYS)) if work_management_on(m) else 0
        return
    # Each task stands alone: one that can't have its work order is reported in
    # the result and the digest, and the rest still get theirs.
    generated = m.generate(HORIZON_DAYS)
    made, skipped = generated["work_orders"], generated["skipped"]
    result["orgs"] += 1
    result["work_orders"] += len(made)
    if skipped:
        result["skipped_tasks"] = result.get("skipped_tasks", 0) + len(skipped)
    before = {pr["id"] for pr in m.proposals("pending")}
    try:
        refitted = loop.refit_stale(m, db)
    except Exception:  # noqa: BLE001 - a bad refit mustn't stop the run
        logger.exception("maintenance refit failed for %s", org)
        refitted = []
    new_proposals = [pr for pr in m.proposals("pending") if pr["id"] not in before]
    result["refitted"] = result.get("refitted", 0) + len(refitted)
    people = people_to_email(db, org) if made or new_proposals else []
    if not people:
        return
    # Work management off: the digest has no to-do list (only proposals and spares).
    overdue = [t for t in m.due_tasks(0) if t["overdue"]] if work_management_on(m) else []
    # Spares short ride along with an email that's going anyway; on their own they'd
    # repeat every day until restocked. So do critical spares a class's forecast
    # (#407) expects to need more of next month than there are, and parts below
    # the reorder point their lead time needs (#31).
    try:
        forecast_short, below_reorder = forecast.digest_spares(m)
    except Exception:  # noqa: BLE001 - a forecast that fails mustn't stop the digest
        logger.exception("maintenance forecast for the digest failed for %s", org)
        forecast_short, below_reorder = [], []
    subject, body = _digest(made, overdue, new_proposals, m.critical_spares_short(), forecast_short, below_reorder,
                            skipped, work_orders_on=work_management_on(m))
    for person in people:
        email_service.send(person["email"], subject, body)
        result["emails"] += 1


def _approval_reminders(db, store) -> int:
    """Move on the requests for approval a leaver held up, and work out who is due a reminder. Each is
    recorded on its request, which the app shows; none is emailed."""
    reminded = 0
    for org in store.orgs_with("ApprovalRequest"):
        try:
            m = Maintenance(store, org, "scheduler", limited=False, time_zone=time_zones.of_owner(db, org))
            m.system = True
            reminded += len(m.remind_approvals())
        except Exception:  # noqa: BLE001 - one team's trouble mustn't stop the others'
            logger.exception("approval reminders failed for %s", org)
    return reminded


def run(db, store, *, today: date | None = None, dry_run: bool = False) -> dict:
    """One daily run over every organisation with tasks."""
    from backend.services import email as email_service

    day = (today or time_zones.today()).isoformat()
    swept = webhook_runner.sweep(db, dry_run)  # every time the job runs, not once a day
    if db.maintenance_runs.find_one({"_id": day}):
        return {"step": "maintenance", "skipped": "already ran today"} | swept
    store.sync()
    result = {"step": "maintenance", "date": day, "orgs": 0, "work_orders": 0, "emails": 0}
    for org in store.orgs_with("Task"):
        # One organisation's trouble (a record the date maths can't place, a
        # failed email) mustn't stop the run for the others.
        try:
            if not active(db, org):
                result["paused"] = result.get("paused", 0) + 1
                continue
            _run_org(db, store, org, result, dry_run, email_service)
        except Exception:  # noqa: BLE001
            logger.exception("maintenance daily run failed for %s", org)
            result["failed"] = result.get("failed", 0) + 1
    if not dry_run:
        result["approval_reminders"] = _approval_reminders(db, store)
        # Field reports past their keep-until day: their content is deleted (captures.py).
        try:
            from backend.maintenance import runtime

            if store.orgs_with("Capture"):
                result["field_reports"] = runtime.retention_run(db, store)
        except Exception:  # noqa: BLE001 - retention mustn't stop the run being recorded
            logger.exception("field report retention failed")
            result["field_reports"] = {"failed": True}
    if not dry_run:
        db.maintenance_runs.insert_one({"_id": day, "result": result})
    logger.info("maintenance daily run: %s", result)
    return result | swept
