"""Sends a workspace's maintenance events to its webhooks, from the event log.

Never on the request that made the event: a write only wakes this
(:func:`attach` listens to the store). Then

* with nothing set up, a background thread in this process sends them, and
  looks again when a retry is due (and every :data:`POLL` seconds, for events
  other processes wrote), for as long as an endpoint is on;
* with the job queue configured (``COMPUTE_QUEUE``), the thread only queues a
  call to ``POST /internal/webhooks/run`` (``backend/routers/webhooks.py``),
  which sends them there; retries are queued for when they're due. A write that
  dies before its call is queued is picked up by the next one, or by the
  scheduled job (:func:`sweep`).

Order and gaps: events are read by sequence number from the endpoint's cursor
up to the position this process's graph is at. The graph never steps past a
number another process has taken and not written yet (``GraphStore.sync``), so
neither does this. The log keeps every event, so an endpoint can be a day (or a
month) behind and carry on from where it was.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from backend import config
from backend.clock import utc_now as _now
from backend.maintenance import webhook_events
from backend.maintenance.service import Maintenance
from backend.services import compute_queue, webhooks

logger = logging.getLogger(__name__)

PATH = "/internal/webhooks/run"
BATCH = 500        # logged events read at a time
BUDGET = 25.0      # seconds one workspace gets before the next has its turn
POLL = 60.0        # seconds between looks when nothing has woken it
AGAIN = 5.0        # seconds before looking again at an endpoint another process is sending to
BUCKET = 5         # seconds of writes that share one queued call
KNOWN_NONE = 30.0  # seconds a workspace found to have no endpoint on is left alone for

PLAN_REASON = "Webhooks need the Pro plan, and this workspace hasn't been on it for a day."
ACCESS_REASON = "This workspace hasn't had Maintenance for a day."


# ---- who may send -----------------------------------------------------------------------

def workspace_of(db, org: str) -> dict:
    """What a body says about the workspace: its id and name."""
    if org.startswith("team:"):
        team = db.teams.find_one({"_id": org[len("team:"):]}, {"name": 1}) or {}
        return {"id": org, "name": team.get("name") or "Team"}
    return {"id": org, "name": "Personal"}


def may_not_send(db, org: str) -> str | None:
    """Why the workspace's webhooks may not go out now, or None. Its owner has the plan
    webhooks need and the use of Maintenance: checked when they're set up, and here again."""
    from backend.maintenance.access import allowed
    from backend.services import access as access_service, billing, email_trust

    owner = org
    if org.startswith("team:"):
        team = db.teams.find_one({"_id": org[len("team:"):]})
        if team is None:
            return ACCESS_REASON
        if access_service.team_frozen(db, team, billing):
            return PLAN_REASON
        owner = team.get("owner_uid")
    if config.AUTH_DISABLED:
        return None if config.MAINTENANCE_ENABLED else ACCESS_REASON
    doc = db.users.find_one({"_id": owner}) or {}
    user = {"uid": owner, "email": doc.get("email"), "email_verified": email_trust.profile_flag(db, owner, doc)}
    if not allowed(user):
        return ACCESS_REASON
    return None if billing.api_access_allowed(db, user) else PLAN_REASON


# ---- sending ----------------------------------------------------------------------------

def position(store) -> int:
    """How far into the log the graph is: everything up to here has been read, with no gap."""
    token = getattr(store, "read_token", None)
    return token()[1] if token else store._applied()


def run(db, store, org: str, budget: float = BUDGET) -> datetime | None:
    """Send what's waiting for every endpoint of a workspace that's on. When to come back:
    a time (a retry, or there was more than ``budget`` seconds of it), or None."""
    if not config.MAINTENANCE_ENABLED or not webhooks.any_on(db, org):
        return None
    reason = may_not_send(db, org)
    if reason:
        webhooks.hold(db, org, reason)
        return _now() + timedelta(hours=1) if webhooks.any_on(db, org) else None
    on = [doc for doc in webhooks.endpoints(db, org) if doc["status"] == webhooks.ON]
    if any(doc.get("held_since") for doc in on):
        webhooks.unhold(db, org)
    until = time.monotonic() + budget
    due = [_run_endpoint(db, store, doc["_id"], until) for doc in on]
    return min((d for d in due if d is not None), default=None)


def _run_endpoint(db, store, id: str, until: float) -> datetime | None:
    holder = uuid.uuid4().hex
    doc = webhooks.claim(db, id, holder)
    if doc is None:
        still = db.webhook_endpoints.find_one({"_id": id, "status": webhooks.ON}, {"_id": 1})
        return _now() + timedelta(seconds=AGAIN) if still else None
    try:
        return _send(db, store, doc, holder, until)
    finally:
        webhooks.release(db, id, holder)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _send(db, store, doc: dict, holder: str, until: float) -> datetime | None:
    """Events after the endpoint's cursor, one at a time and in order, until there are no
    more, one isn't delivered, or the time is up."""
    org, id = doc["owner_id"], doc["_id"]
    if doc.get("next_attempt_at") and _utc(doc["next_attempt_at"]) > _now():
        return _utc(doc["next_attempt_at"])
    workspace = workspace_of(db, org)
    while True:
        upto = position(store)  # first, so every event up to it is there to read
        logged = store.events(org, BATCH, since=doc["cursor"])
        seen = [e for e in logged if e["seq"] <= upto]
        for e in seen:
            for n, event in enumerate(webhook_events.of_logged(e)):
                if doc.get("part_of") == e["seq"] and n < doc["part"]:
                    continue  # this part of it went before
                # Anything changed since (paused, other events wanted, a new address) counts from here.
                current = webhooks.claim(db, id, holder)
                if current is None:
                    return None
                doc = current
                if doc["cursor"] >= e["seq"]:
                    return _now()  # turned back on "from now" meanwhile: this one is passed over
                if event["type"] not in doc["events"]:
                    continue
                if time.monotonic() > until:
                    return _now()
                safe = {**event, "id": _safe_id(event["id"]), "record": webhook_events.label(event)}
                state, _ = webhooks.deliver(db, doc, safe, lambda: webhook_events.body(
                    Maintenance(store, org, "", time_zone=_zone(db, org)), workspace, safe))
                if state == webhooks.FAILED:
                    return None
                if state == webhooks.WAITING:
                    fresh = db.webhook_endpoints.find_one({"_id": id, "status": webhooks.ON}, {"next_attempt_at": 1})
                    return _utc(fresh["next_attempt_at"]) if fresh and fresh.get("next_attempt_at") else None
                if not webhooks.move(db, doc, doc["cursor"], e["seq"], n + 1, tries=0, next_attempt_at=None,
                                     last_delivered_at=_now()):
                    return _now() + timedelta(seconds=AGAIN)
                doc = {**doc, "part_of": e["seq"], "part": n + 1, "tries": 0, "next_attempt_at": None}
        if seen:
            if not webhooks.move(db, doc, seen[-1]["seq"]):
                return _now() + timedelta(seconds=AGAIN)
            doc = {**doc, "cursor": seen[-1]["seq"], "part_of": None, "part": 0}
        if len(seen) < BATCH:
            # Nothing more up to here. One past a gap is read once the graph is past it too.
            return _now() + timedelta(seconds=AGAIN) if len(seen) < len(logged) else None
        if time.monotonic() > until:
            return _now()


def _zone(db, org: str) -> str | None:
    from backend.services import time_zones

    return time_zones.of_owner(db, org)


def _safe_id(id: str) -> str:
    """The event's id as it can go in a header. Ids are ours; a device's own are hashed if
    they hold anything a header can't."""
    return id if re.fullmatch(r"[A-Za-z0-9._-]{1,120}", id) else hashlib.sha256(id.encode("utf-8")).hexdigest()


# ---- what wakes it ----------------------------------------------------------------------

class Runner:
    """This process's sender: one thread, started by the first write (or at start-up, when
    an endpoint is on), that ends itself when no endpoint is."""

    def __init__(self, get_db, get_store):
        self._db, self._store = get_db, get_store
        self._lock = threading.Lock()
        self._woken: set[str] = set()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._none: dict[str, float] = {}  # workspace -> until when it's known to have no endpoint on

    def notify(self, org: str, look: bool = False) -> None:
        """A workspace's log has something new (``look``: its endpoints do). Returns at once:
        a workspace with no webhooks costs a write nothing but this."""
        with self._lock:
            if look:
                self._none.pop(org, None)
            elif self._none.get(org, 0.0) > time.monotonic():
                return
            self._woken.add(org)
            self._wake.set()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="maintenance-webhooks", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        due: dict[str, float] = {}
        while True:
            with self._lock:
                woken, self._woken = self._woken, set()
                self._wake.clear()
            now = time.monotonic()
            for org in sorted(woken | {org for org, at in due.items() if at <= now}):
                due.pop(org, None)
                try:
                    wait = self._turn(org)
                except Exception as err:  # noqa: BLE001 - the next turn tries again; nothing is lost
                    logger.warning("webhooks: %s: %s", type(err).__name__, err)
                    wait = POLL
                if wait is not None:
                    due[org] = time.monotonic() + wait
            if due:
                self._wake.wait(max(min(due.values()) - time.monotonic(), 0.0))
                continue
            with self._lock:
                if not self._woken:
                    self._thread = None  # nothing to wait for: the next write starts another
                    return

    def _turn(self, org: str) -> float | None:
        """Send (or queue) a workspace's. Seconds until it needs another look; None for when
        it's next written to."""
        db = self._db()
        if not webhooks.any_on(db, org):
            with self._lock:
                self._none[org] = time.monotonic() + KNOWN_NONE
            return None
        if queued():
            queue(org, _now())
            return None
        again = run(db, self._store(), org)
        return POLL if again is None else min(POLL, max(0.0, (again - _now()).total_seconds()))

    def start(self) -> None:
        """At start-up: carry on with what was waiting when the last process stopped."""
        if not queued():
            for org in webhooks.owners_on(self._db()):
                self.notify(org)


_runner: Runner | None = None


def runner() -> Runner:
    global _runner
    if _runner is None:
        from backend import db as db_module
        from backend.maintenance import runtime

        _runner = Runner(lambda: db_module.get_db(), lambda: runtime.get_store())
    return _runner


def changed(org: str) -> None:
    """An endpoint was made, changed or turned back on: look at the workspace now. With the
    queue, again once the other processes will have noticed that it has one."""
    runner().notify(org, look=True)
    if queued():
        try:
            queue(org, _now() + timedelta(seconds=KNOWN_NONE + BUCKET))
        except compute_queue.QueueError:
            logger.warning("webhooks: a later look wasn't queued; the scheduled job looks too")


def attach(store):
    """Have the store's writes wake the sender. Returns the store."""
    store.listeners.append(lambda org: runner().notify(org))
    return store


def start() -> None:
    """At start-up (backend/main.py). Never stops the app starting."""
    if not config.MAINTENANCE_ENABLED:
        return
    try:
        runner().start()
    except Exception:  # noqa: BLE001 - the next write, or the scheduled job, starts it
        logger.exception("webhooks: couldn't look for waiting events at start-up")


# ---- through the queue ------------------------------------------------------------------

def queued() -> bool:
    return compute_queue.own_url(PATH) is not None


def queue(org: str, at: datetime) -> None:
    """Queue a run of the workspace's webhooks for ``at``. Calls for the same few seconds are
    one: each is named after them, and runs once they're over, so it finds every event
    written in them."""
    bucket = math.floor(at.timestamp() / BUCKET) + 1
    name = f"webhooks-{hashlib.sha256(org.encode('utf-8')).hexdigest()[:20]}-{bucket}"
    compute_queue.enqueue_own(name, PATH, {"workspace": org},
                              datetime.fromtimestamp(bucket * BUCKET + 1, timezone.utc))


def run_queued(db, store, org: str) -> dict:
    """One queued call: send, and queue the next when there's more to come."""
    again = run(db, store, org)
    if again is not None:
        queue(org, max(again, _now()))
    return {"ok": True, "again": again.isoformat() if again else None}


def sweep(db, dry_run: bool = False) -> dict:
    """For the scheduled job, every time it runs: queue a run for every workspace with an
    endpoint on (or wake the thread), so nothing waits on a call that was never queued.
    ``{"webhooks": how many}``, or {} for none. Never raises."""
    try:
        owners = webhooks.owners_on(db)
        for org in [] if dry_run else owners:
            queue(org, _now()) if queued() else runner().notify(org, look=True)
    except Exception:  # noqa: BLE001 - the daily run goes on; the next one sweeps again
        logger.exception("webhooks: the sweep failed")
        return {"webhooks": "failed"}
    return {"webhooks": len(owners)} if owners else {}
