"""Webhooks: a workspace's addresses that are told when something happens, how
each message is signed and sent, and the log of what was sent.

What there is to send, and when, is the maintenance side's
(``backend/maintenance/webhook_runner.py`` reads the event log and calls this);
this module knows nothing about work orders. ``docs/api.md`` ("Webhooks") is
the contract with whoever receives them.

* ``webhook_endpoints``: one per address: who owns it (``owner_id``, the
  workspace), the events it wants, its signing secret, its state (``on``,
  ``paused`` by hand, ``off`` by the app with the reason) and its cursor: the
  event log's sequence number everything up to which is settled. The cursor
  moves only when an event is delivered (or isn't wanted), so nothing is
  skipped, and one event at a time goes out, in order.
* ``webhook_deliveries``: the log: one per endpoint and event (``_id`` is the
  two together, so an event has one however often it's come to), with its
  attempts. A TTL index drops one 30 days after it's settled. The body is kept
  only while it's still to be delivered, so that every try sends the same.

**One sender at a time.** Several server processes run this. Each takes a lease
on an endpoint (:func:`claim`) before it sends, and every change it then makes
holds only while the lease and the cursor are still the ones it had. A process
that dies between sending an event and writing that down leaves it to be sent
again: delivery is at least once, and the receiver drops a repeat by its id.

**The secret** is made here, shown once (when it's made), and never read back:
:func:`public` is what every read returns.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from pymongo import ReturnDocument

from backend.clock import utc_iso, utc_now as _now
from backend.services import outbound

logger = logging.getLogger(__name__)

MAX_ENDPOINTS = 10          # a workspace's
#: How long after each failed try the next one comes. When they've all failed (about 22
#: hours after the first) the endpoint is switched off.
RETRY_AFTER = tuple(timedelta(minutes=m) for m in (1, 5, 15, 60, 180, 360, 720))
MAX_TRIES = len(RETRY_AFTER) + 1
KEEP_LOG = timedelta(days=30)
LEASE = timedelta(seconds=60)
MAX_ATTEMPTS_KEPT = 20      # of a delivery that's been carried on with more than once
TESTS_PER_HOUR = 20         # a workspace's
SECRET_PREFIX = "whsec_"
USER_AGENT = "Reliafy-Webhooks/1"

ON, PAUSED, OFF = "on", "paused", "off"
WAITING, DELIVERED, FAILED, SKIPPED = "waiting", "delivered", "failed", "skipped"

_LONG_AGO = datetime(2000, 1, 1, tzinfo=timezone.utc)


class WebhookError(ValueError):
    """A refusal, with the status a route answers."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def ensure_indexes(db) -> None:
    db.webhook_endpoints.create_index([("owner_id", 1), ("created_at", 1)])
    db.webhook_endpoints.create_index([("status", 1)])
    db.webhook_deliveries.create_index([("endpoint_id", 1), ("created_at", -1)])
    db.webhook_deliveries.create_index([("owner_id", 1)])
    db.webhook_deliveries.create_index([("expires_at", 1)], expireAfterSeconds=0)


# ---- signing ----------------------------------------------------------------------------

def signature(secret: str, timestamp: int, body: bytes) -> str:
    """The ``Reliafy-Signature`` header: ``v1=`` and the HMAC-SHA256, in hex, of the
    timestamp, a full stop and the body, keyed with the endpoint's secret."""
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("ascii") + body, hashlib.sha256)
    return f"v1={mac.hexdigest()}"


def headers(secret: str, event_id: str, type: str, body: bytes, timestamp: int) -> dict[str, str]:
    return {"Content-Type": "application/json", "User-Agent": USER_AGENT,
            "Reliafy-Event-Id": event_id, "Reliafy-Event": type,
            "Reliafy-Timestamp": str(timestamp), "Reliafy-Signature": signature(secret, timestamp, body)}


def encode(body: dict) -> bytes:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")


def _new_secret() -> str:
    return SECRET_PREFIX + secrets.token_urlsafe(32)


# ---- endpoints --------------------------------------------------------------------------

def public(endpoint: dict, manager: bool) -> dict:
    """An endpoint as it's read back. Never its secret; its whole address only for whoever
    manages it (an address can carry a key of its own), else its host."""
    out = {"id": endpoint["_id"], "host": urlsplit(endpoint["url"]).netloc, "events": list(endpoint["events"]),
           "status": endpoint["status"], "reason": endpoint.get("reason") or "",
           "failed_tries": endpoint.get("tries", 0) if endpoint["status"] == ON else 0,
           "created_at": utc_iso(endpoint.get("created_at")), "last_delivered_at": utc_iso(endpoint.get("last_delivered_at")),
           "next_attempt_at": utc_iso(endpoint.get("next_attempt_at")) if endpoint["status"] == ON else None}
    if manager:
        out["url"] = endpoint["url"]
    return out


def endpoints(db, owner: str) -> list[dict]:
    return list(db.webhook_endpoints.find({"owner_id": owner}).sort("created_at", 1))


def endpoint(db, owner: str, id: str) -> dict:
    doc = db.webhook_endpoints.find_one({"_id": str(id), "owner_id": owner})
    if doc is None:
        raise WebhookError("Not found.", 404)
    return doc


def any_on(db, owner: str | None = None) -> bool:
    """Whether anything is waiting to be told (in one workspace, or in any)."""
    query = {"status": ON} | ({"owner_id": owner} if owner else {})
    return db.webhook_endpoints.find_one(query, {"_id": 1}) is not None


def owners_on(db) -> list[str]:
    """The workspaces with an endpoint that's on."""
    return sorted(db.webhook_endpoints.distinct("owner_id", {"status": ON}))


def _events(chosen, types) -> list[str]:
    if not isinstance(chosen, (list, tuple)) or not all(isinstance(c, str) for c in chosen):
        raise WebhookError("events is a list of event types.")
    unknown = [c for c in chosen if c not in types]
    if unknown:
        raise WebhookError(f"There's no event called {unknown[0][:60]!r}. The events are {', '.join(types)}.")
    picked = [t for t in types if t in chosen]
    if not picked:
        raise WebhookError("Pick at least one event.")
    return picked


def _address(url) -> str:
    try:
        return outbound.check(url)
    except outbound.Refused as err:
        raise WebhookError(str(err)) from None


def create(db, owner: str, uid: str, url, events, types, cursor: int) -> tuple[dict, str]:
    """A new endpoint, on from now (``cursor``: the log's position), and its secret: the
    only time the secret is returned."""
    picked = _events(events, types)
    if db.webhook_endpoints.count_documents({"owner_id": owner}) >= MAX_ENDPOINTS:
        raise WebhookError(f"A workspace has at most {MAX_ENDPOINTS} webhooks. Delete one first.")
    address = _address(url)
    if db.webhook_endpoints.find_one({"owner_id": owner, "url": address}, {"_id": 1}):
        raise WebhookError("There's already a webhook to that address. Change its events instead.")
    secret = _new_secret()
    now = _now()
    doc = {"_id": uuid.uuid4().hex, "owner_id": owner, "url": address, "events": picked, "secret": secret,
           "status": ON, "reason": "", "cursor": int(cursor), "part_of": None, "part": 0, "tries": 0,
           "next_attempt_at": None, "lease_by": None, "lease_until": _LONG_AGO, "created_by": uid,
           "created_at": now, "updated_at": now}
    db.webhook_endpoints.insert_one(doc)
    return doc, secret


def _set(db, doc: dict, **changes) -> dict:
    out = db.webhook_endpoints.find_one_and_update(
        {"_id": doc["_id"], "owner_id": doc["owner_id"]}, {"$set": {**changes, "updated_at": _now()}},
        return_document=ReturnDocument.AFTER)
    if out is None:
        raise WebhookError("Not found.", 404)
    return out


def update(db, owner: str, id: str, types, url=None, events=None) -> dict:
    """Change an endpoint's address or its events. A new address is tried at once with
    whatever is waiting."""
    doc = endpoint(db, owner, id)
    changes: dict = {}
    if events is not None:
        changes["events"] = _events(events, types)
        dropped = db.webhook_deliveries.update_many(
            {"endpoint_id": doc["_id"], "status": WAITING, "type": {"$nin": changes["events"]}}, _skipped())
        if dropped.modified_count:  # what was being tried again isn't wanted any more
            changes |= {"tries": 0, "next_attempt_at": None}
    if url is not None:
        address = _address(url)
        if db.webhook_endpoints.find_one({"owner_id": owner, "url": address, "_id": {"$ne": doc["_id"]}}, {"_id": 1}):
            raise WebhookError("There's already a webhook to that address.")
        if address != doc["url"]:
            changes |= {"url": address, "tries": 0, "next_attempt_at": None}
    if not changes:
        raise WebhookError("Give a new address or new events.")
    return _set(db, doc, **changes)


def _skipped() -> dict:
    """The change that marks deliveries passed over: they won't be sent."""
    return {"$set": {"status": SKIPPED, "expires_at": _now() + KEEP_LOG}, "$unset": {"body": ""}}


def new_secret(db, owner: str, id: str) -> tuple[dict, str]:
    """Replace an endpoint's secret, which is returned this once. What's sent from now is
    signed with it."""
    secret = _new_secret()
    return _set(db, endpoint(db, owner, id), secret=secret), secret


def pause(db, owner: str, id: str) -> dict:
    doc = endpoint(db, owner, id)
    if doc["status"] != ON:
        raise WebhookError("That webhook isn't on.")
    return _set(db, doc, status=PAUSED, reason="")


def resume(db, owner: str, id: str, start, position: int) -> dict:
    """Turn a paused or switched-off endpoint back on: ``start`` "last" carries on from the
    event it stopped at, "now" passes over everything up to ``position``."""
    doc = endpoint(db, owner, id)
    if doc["status"] == ON:
        raise WebhookError("That webhook is already on.")
    if start not in ("last", "now"):
        raise WebhookError("Say where to start: from is last (carry on from where it stopped) or now.")
    changes = {"status": ON, "reason": "", "tries": 0, "next_attempt_at": None, "held_since": None}
    if start == "now":
        changes |= {"cursor": max(int(position), doc["cursor"]), "part_of": None, "part": 0}
        db.webhook_deliveries.update_many(
            {"endpoint_id": doc["_id"], "status": {"$in": [WAITING, FAILED]}, "test": {"$ne": True}}, _skipped())
    return _set(db, doc, **changes)


def delete(db, owner: str, id: str) -> None:
    doc = endpoint(db, owner, id)
    db.webhook_endpoints.delete_one({"_id": doc["_id"], "owner_id": owner})
    db.webhook_deliveries.delete_many({"endpoint_id": doc["_id"]})


# ---- the log ----------------------------------------------------------------------------

def deliveries(db, owner: str, id: str, limit: int = 50) -> list[dict]:
    """An endpoint's log, newest first."""
    doc = endpoint(db, owner, id)
    rows = db.webhook_deliveries.find({"endpoint_id": doc["_id"], "owner_id": owner}, {"body": 0}) \
        .sort("created_at", -1).limit(max(1, min(int(limit), 200)))
    return [{"id": d["event_id"], "type": d["type"], "record": d.get("record", ""), "test": bool(d.get("test")),
             "status": d["status"], "happened_at": utc_iso(d.get("happened_at")), "created_at": utc_iso(d["created_at"]),
             "attempts": [{**a, "at": utc_iso(a["at"])} for a in d.get("attempts") or []]} for d in rows]


# ---- sending ----------------------------------------------------------------------------

def _try(doc: dict, event_id: str, type: str, body: bytes) -> dict:
    """One attempt, as the log keeps it: when, the answer's status, how long it took, what
    went wrong ("" for nothing) and the start of the answer."""
    started = time.monotonic()
    at = _now()
    out = {"at": at, "status": None, "ms": 0, "error": "", "answer": ""}
    try:
        reply = outbound.post(doc["url"], body, headers(doc["secret"], event_id, type, body, int(at.timestamp())))
    except (outbound.Refused, outbound.SendError) as err:
        return {**out, "ms": int((time.monotonic() - started) * 1000), "error": str(err)}
    out |= {"status": reply.status, "ms": reply.ms, "answer": reply.excerpt}
    if 300 <= reply.status < 400:
        out["error"] = f"The address redirects (it answered {reply.status}). Give the final address."
    elif not 200 <= reply.status < 300:
        out["error"] = f"The address answered {reply.status}."
    return out


def send_test(db, owner: str, id: str, make_body) -> dict:
    """Send a test event now, once, and log it. ``make_body(event id, moment)`` is its JSON."""
    from backend.services import rate_limit

    doc = endpoint(db, owner, id)
    if not rate_limit.consume(db, f"webhook-test:{owner}", TESTS_PER_HOUR, 3600):
        raise WebhookError(f"At most {TESTS_PER_HOUR} tests an hour. Try again later.", 429)
    event_id, now = f"test-{uuid.uuid4().hex}", _now()
    attempt = _try(doc, event_id, "test", encode(make_body(event_id, utc_iso(now))))
    db.webhook_deliveries.insert_one({
        "_id": f"{doc['_id']}:{event_id}", "owner_id": owner, "endpoint_id": doc["_id"], "event_id": event_id,
        "type": "test", "record": "", "test": True, "status": FAILED if attempt["error"] else DELIVERED,
        "happened_at": now, "created_at": now, "attempts": [attempt], "expires_at": now + KEEP_LOG})
    return {**attempt, "at": utc_iso(attempt["at"]), "delivered": not attempt["error"]}


def claim(db, id: str, holder: str) -> dict | None:
    """Take (or keep) the endpoint's lease: the endpoint as it is now, or None when another
    process has it or it isn't on any more."""
    now = _now()
    return db.webhook_endpoints.find_one_and_update(
        {"_id": id, "status": ON, "$or": [{"lease_until": {"$lt": now}}, {"lease_by": holder}]},
        {"$set": {"lease_by": holder, "lease_until": now + LEASE}}, return_document=ReturnDocument.AFTER)


def release(db, id: str, holder: str) -> None:
    db.webhook_endpoints.update_one({"_id": id, "lease_by": holder},
                                    {"$set": {"lease_by": None, "lease_until": _LONG_AGO}})


def _held(doc: dict) -> dict:
    """The endpoint only while it's still the lease holder's and where it was: a change made
    under it (turned back on "from now", taken by another process) wins."""
    return {"_id": doc["_id"], "lease_by": doc["lease_by"], "cursor": doc["cursor"], "part": doc["part"]}


def move(db, doc: dict, cursor: int, part_of: int | None = None, part: int = 0, **changes) -> bool:
    """Move the cursor: everything up to event ``cursor`` is settled, and the first ``part``
    webhook events of event ``part_of`` after it. False when it wasn't ours to move."""
    place = {"cursor": int(cursor), "part_of": part_of, "part": int(part)}
    if not changes and all(doc.get(k) == v for k, v in place.items()):
        return True
    return db.webhook_endpoints.update_one(_held(doc), {"$set": place | changes}).matched_count == 1


def deliver(db, doc: dict, event: dict, make_body) -> tuple[str, dict]:
    """Send one event to an endpoint whose lease is held, and log the try: the delivery's
    state after it and the attempt. ``event`` is ``{id, type, at, record}``;
    ``make_body()`` is its JSON, made at the first try and the same at every one after.

    Delivered: the caller moves the cursor past it. Waiting: the endpoint has the time of
    the next try. Failed: that was the last try, and the endpoint is off."""
    key = f"{doc['_id']}:{event['id']}"
    kept = db.webhook_deliveries.find_one({"_id": key})
    if kept is not None and kept["status"] in (DELIVERED, SKIPPED):
        return kept["status"], {}  # sent, and the process died before it moved the cursor
    if kept is None or not kept.get("body"):
        body = encode(make_body())
        now = _now()
        db.webhook_deliveries.update_one(
            {"_id": key}, {"$set": {"body": body.decode("utf-8"), "status": WAITING}, "$unset": {"expires_at": ""},
                           "$setOnInsert": {
                               "owner_id": doc["owner_id"], "endpoint_id": doc["_id"], "event_id": event["id"],
                               "type": event["type"], "record": event.get("record", ""), "test": False,
                               "happened_at": event["at"], "created_at": now, "attempts": []}}, upsert=True)
        kept = {"attempts": [], **(kept or {}), "body": body.decode("utf-8")}
    attempt = _try(doc, event["id"], event["type"], kept["body"].encode("utf-8"))
    attempts = [*kept["attempts"], attempt][-MAX_ATTEMPTS_KEPT:]
    if not attempt["error"]:
        _settle(db, key, DELIVERED, attempts)
        return DELIVERED, attempt
    tries = int(doc.get("tries") or 0) + 1
    if tries < MAX_TRIES:
        db.webhook_deliveries.update_one({"_id": key}, {"$set": {"attempts": attempts}})
        db.webhook_endpoints.update_one(
            _held(doc), {"$set": {"tries": tries, "next_attempt_at": _now() + RETRY_AFTER[tries - 1]}})
        return WAITING, attempt
    _settle(db, key, FAILED, attempts)
    switch_off(db, doc, f"{tries} tries over about a day failed. The last: {attempt['error']}")
    return FAILED, attempt


def _settle(db, key: str, status: str, attempts: list[dict]) -> None:
    db.webhook_deliveries.update_one({"_id": key}, {
        "$set": {"status": status, "attempts": attempts, "expires_at": _now() + KEEP_LOG}, "$unset": {"body": ""}})


def switch_off(db, doc: dict, reason: str) -> bool:
    """Turn an endpoint off, saying why, and email the workspace's owner. False (and no email)
    when it had already been turned off, paused or moved on."""
    done = db.webhook_endpoints.update_one(
        _held(doc) | {"status": ON},
        {"$set": {"status": OFF, "reason": reason, "next_attempt_at": None, "off_at": _now()}}).modified_count == 1
    if done:
        logger.info("webhook %s switched off", doc["_id"])
        try:
            _tell(db, doc, reason)
        except Exception:  # noqa: BLE001 - it's off either way, and the settings page says why
            logger.exception("webhook %s: the email about it being off wasn't sent", doc["_id"])
    return done


def _runs(db, owner: str) -> str | None:
    """Who runs a workspace now: its owner; for a team, its owner. On a server with its own
    accounts the team's owner on record is always its first administrator: once they aren't
    one, or can't sign in, it's another who is and can."""
    if not owner.startswith("team:"):
        return owner
    team = db.teams.find_one({"_id": owner[len("team:"):]}) or {}
    uids = [m["uid"] for m in team.get("members", []) if m.get("role") == "owner"]
    gone = {a["_id"] for a in db.local_accounts.find({"_id": {"$in": uids}, "disabled": True}, {"_id": 1})}
    here = [uid for uid in uids if uid not in gone]
    return team["owner_uid"] if team.get("owner_uid") in here else next(iter(here), None)


def _workspace_words(db, owner: str) -> str:
    """The workspace in an email's sentence. A team's name is its owner's typing: one line of it."""
    from backend.services import email as email_service

    if not owner.startswith("team:"):
        return "your personal workspace"
    team = db.teams.find_one({"_id": owner[len("team:"):]}, {"name": 1}) or {}
    return f'the team "{email_service.clean_text(team.get("name"))}"'


def _tell(db, doc: dict, reason: str) -> None:
    from backend.services import email as email_service, email_trust

    uid = _runs(db, doc["owner_id"])
    user = db.users.find_one({"_id": uid}, {"email": 1, "email_verified": 1}) or {}
    to = user.get("email")
    if not to or email_trust.status(db, uid, user.get("email_verified")) != email_trust.VERIFIED:
        return
    host = urlsplit(doc["url"]).netloc
    email_service.send(
        to, f"Your Reliafy webhook to {host} is off",
        f"Reliafy has stopped sending maintenance events from {_workspace_words(db, doc['owner_id'])} to {host}."
        f"\n\n{reason}\n\n"
        f"Nothing is lost: when you turn it back on you can carry on from where it stopped, or start from "
        f"then.\n\n{email_service._app_url('/settings?tab=webhooks')}\n\n— Reliafy")


#: How long a workspace may be without the plan or Maintenance before its webhooks go off.
#: Until then they only wait, so a payment a few hours late costs nothing.
HOLD = timedelta(days=1)


def hold(db, owner: str, reason: str) -> None:
    """The workspace may not send just now: its endpoints wait, and after a day go off."""
    now = _now()
    db.webhook_endpoints.update_many({"owner_id": owner, "status": ON, "held_since": None},
                                     {"$set": {"held_since": now}})
    for doc in db.webhook_endpoints.find({"owner_id": owner, "status": ON, "held_since": {"$lte": now - HOLD}}):
        switch_off(db, doc, reason)


def unhold(db, owner: str) -> None:
    db.webhook_endpoints.update_many({"owner_id": owner, "held_since": {"$ne": None}}, {"$set": {"held_since": None}})
