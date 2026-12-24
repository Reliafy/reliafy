"""Maintenance webhooks: who may set them up, what each event sends, and that
events go out in order, once each, whatever fails in between. Nothing here
makes a request: ``post`` stands in for the one place that does
(backend/tests/test_outbound.py covers that)."""

import hashlib
import hmac
import json
import threading
import time
from datetime import timedelta

import mongomock
import pytest

from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance import importer, webhook_events, webhook_runner
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore, MongoEventLog
from backend.services import outbound, webhooks
from backend.tests.test_api_tools import A, B, env, maint  # noqa: F401 - fixtures

ORG = "user-1"
URL = "https://tool.example/hook"
ALL = list(webhook_events.EVENT_TYPES)


class Receiver:
    """What the address was sent, and what it answers next (200 once ``answers`` is empty)."""

    def __init__(self):
        self.sent, self.answers, self.on_send = [], [], None

    def post(self, url, body, headers):
        self.sent.append({"url": url, "body": body, "headers": headers, "json": json.loads(body)})
        if self.on_send:
            self.on_send()
        answer = self.answers.pop(0) if self.answers else 200
        if isinstance(answer, Exception):
            raise answer
        return outbound.Reply(answer, 12, "ok" if answer == 200 else "sorry")

    def types(self):
        return [s["json"]["type"] for s in self.sent]

    def ids(self):
        return [s["json"]["id"] for s in self.sent]


@pytest.fixture()
def clock(monkeypatch):
    """The webhook modules' clock, which a test can move on."""
    from backend.clock import utc_now

    moved = {"by": timedelta()}
    monkeypatch.setattr(webhooks, "_now", lambda: utc_now() + moved["by"])
    monkeypatch.setattr(webhook_runner, "_now", lambda: utc_now() + moved["by"])

    def forward(**kw):
        moved["by"] += timedelta(**kw)
    return forward


@pytest.fixture()
def receiver(monkeypatch):
    r = Receiver()
    monkeypatch.setattr(outbound, "post", r.post)
    monkeypatch.setattr(outbound, "check", outbound.clean_url)  # no lookups
    return r


@pytest.fixture()
def db(monkeypatch):
    from backend import config, db as db_module

    d = mongomock.MongoClient()["webhooks_test"]
    monkeypatch.setattr(db_module, "_db", d)
    monkeypatch.setattr(db_module, "_simulated", True)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://app.example")
    monkeypatch.setattr(config, "COMPUTE_QUEUE", None)
    webhooks.ensure_indexes(d)
    return d


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def hook(db, m, events=ALL, url=URL):
    return webhooks.create(db, m.org, "user-1", url, events, webhook_events.EVENT_TYPES,
                           webhook_runner.position(m.s))[0]


def state(db, id):
    return db.webhook_endpoints.find_one({"_id": id})


def raise_work(m, position, title="Check the seal"):
    return m.open_work_order(position, title)


# ---- signing ----------------------------------------------------------------------------

def test_signature_known_vector():
    """printf '1767225600.{"id":"e1","type":"test"}' | openssl dgst -sha256 -hmac whsec_test_secret"""
    body = b'{"id":"e1","type":"test"}'
    assert webhooks.signature("whsec_test_secret", 1767225600, body) == \
        "v1=5d8a13d702d78773da8498b7e2f178255723f0065363d0f14636dee095ad7d3f"
    assert webhooks.headers("whsec_test_secret", "e1", "test", body, 1767225600) == {
        "Content-Type": "application/json", "User-Agent": "Reliafy-Webhooks/1", "Reliafy-Event-Id": "e1",
        "Reliafy-Event": "test", "Reliafy-Timestamp": "1767225600",
        "Reliafy-Signature": "v1=5d8a13d702d78773da8498b7e2f178255723f0065363d0f14636dee095ad7d3f"}


def test_what_arrives_can_be_checked_with_the_secret(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    _, secret = webhooks.create(db, ORG, "user-1", URL, ALL, webhook_events.EVENT_TYPES, webhook_runner.position(m.s))
    raise_work(m, pid)
    webhook_runner.run(db, m.s, ORG)
    got = receiver.sent[0]
    stamp = got["headers"]["Reliafy-Timestamp"]
    assert abs(int(stamp) - time.time()) < 60
    want = hmac.new(secret.encode(), stamp.encode() + b"." + got["body"], hashlib.sha256).hexdigest()
    assert got["headers"]["Reliafy-Signature"] == f"v1={want}"
    assert got["headers"]["Reliafy-Event-Id"] == got["json"]["id"]


# ---- what's sent ------------------------------------------------------------------------

def test_work_order_bodies(db, m, receiver):
    site = m.create_location("Yallourn")["id"]
    station = m.create_position("Pump station", location_id=site)["id"]
    pump = m.create_position("Pump 1", parent_id=station, tag="P-101")["id"]
    hook(db, m)
    wo = m.open_work_order(pump, "Seal leaking", notes="Drip under the pump", due="2026-05-01")
    m.close_work_order(wo["id"], actions=[{"kind": "repair", "failure_mode_text": "Seal worn", "notes": "New seal"}],
                       notes="Done, no leak")
    other = m.open_work_order(pump, "Noise")
    m.cancel_work_order(other["id"], "Raised twice")
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened", "work_order.closed", "work_order.opened", "work_order.cancelled"]
    opened, closed, _, cancelled = (s["json"] for s in receiver.sent)
    assert opened["workspace"] == {"id": ORG, "name": "Personal"} and opened["test"] is False
    assert opened["created_at"].endswith("+00:00")
    w = opened["data"]["work_order"]
    assert w["subject"] == {"kind": "position", "id": pump, "name": "Pump 1", "tag": "P-101",
                            "path": "Pump station › Pump 1"}
    assert w["location"]["name"] == "Yallourn"
    # Read after it was closed, it still says what was opened.
    assert (w["id"], w["number"], w["title"], w["status"], w["due"], w["notes"]) == (
        wo["id"], wo["number"], "Seal leaking", "open", "2026-05-01", "Drip under the pump")
    assert w["url"] == f"https://app.example/maintenance/work-orders/{wo['id']}"
    done = closed["data"]["work_order"]
    assert (done["id"], done["status"], done["close_notes"]) == (wo["id"], "closed", "Done, no leak")
    assert [(a["kind"], a["failure_mode"], a["notes"]) for a in done["actions"]] == [("repair", "Seal worn", "New seal")]
    assert cancelled["data"]["work_order"]["cancel_reason"] == "Raised twice"
    assert cancelled["data"]["work_order"]["status"] == "cancelled"


def test_a_work_packages_work_order_is_one_opened_event(db, m, receiver):
    pump = m.create_position("Pump")["id"]
    tasks = [m.create_task(pump, name, 1, "weeks", outcome="on_condition")["id"]
             for name in ("Check seal", "Check oil")]
    m.create_package("Weekly", position_id=pump, every=1, unit="weeks", tasks=tasks)
    hook(db, m)
    m.generate(30)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened"]
    w = receiver.sent[0]["json"]["data"]["work_order"]
    assert w["package"]["name"] == "Weekly" and w["lines_total"] == 2
    assert {x["name"] for x in w["lines"]} == {"Check seal", "Check oil"}
    assert w["lines"][0]["subject"]["name"] == "Pump"


def test_old_work_brought_in_sends_nothing(db, m, receiver):
    """An import is one event holding the past jobs in it: none of them is news to anyone."""
    from backend.maintenance import importer

    pump = m.create_position("Pump")["id"]
    id = hook(db, m)["_id"]
    out = importer.run(m, [
        {"position": "Pump", "external_id": f"40{n}", "title": "Seal leaking", "opened": "2020-11-08",
         "closed": "2020-11-09", "failed": "yes", "failure_mode": "Seal worn"} for n in range(12)], kind="work_orders")
    assert len(m.s.nodes(m.org, "WorkOrder")) == 12, out
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == [] and state(db, id)["cursor"] == webhook_runner.position(m.s)
    # Work done here from then on is.
    raise_work(m, pump)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened"]


def test_a_repair_job_raised_from_a_finding_is_an_opened_event(db, m, receiver):
    pump = m.create_position("Pump")["id"]
    wo = m.open_work_order(pump, "Check the pump")
    closed = m.close_work_order(wo["id"], [{"kind": "inspect", "finding": "degraded", "notes": "Seal weeping"}])
    hook(db, m)
    made = m.raise_follow_up(wo["id"], closed["follow_ups"][0]["key"])
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened"]
    assert receiver.sent[0]["json"]["data"]["work_order"]["number"] == made["number"]


def test_parts_ordered_and_received(db, m, receiver):
    store = m.create_location("Main store")["id"]
    part = m.create_part("S-100", "Mechanical seal", manufacturer="Acme")["id"]
    id = hook(db, m)["_id"]
    order = m.place_part_order(part, store, 4, supplier="Bearing Supplies", reference="PO 881", expected="2026-05-01")["id"]
    m.update_part_order(order, quantity=5)
    m.receive_part_order(order, 2, unit_cost=130, note="Box damaged")
    receipt = m.s.log.since(0)[-1]["payload"]
    m.s.apply(ORG, "part_order.received", receipt, "somebody else")  # the same delivery, at the same moment
    m.undo_part_receipt(order)
    m.cancel_part_order(order, "None left")
    webhook_runner.run(db, m.s, ORG)
    kinds = [s["json"]["type"].removeprefix("part_order.") for s in receiver.sent]
    assert [k for i, k in enumerate(kinds) if not i or kinds[i - 1] != k] == [
        "placed", "changed", "received", "changed", "cancelled"]
    got = [s["json"] for s in receiver.sent if s["json"]["type"] == "part_order.received"]
    assert len({e["id"] for e in got}) == 1  # one id, so a receiver drops the repeat
    assert got[0]["data"]["receipt"] == {"quantity": 2, "on": m.today(), "unit_cost": 130, "note": "Box damaged"}
    said = receiver.sent[0]["json"]["data"]["part_order"]
    assert said["part"] == {"id": part, "part_number": "S-100", "name": "Mechanical seal", "unit": "each",
                            "manufacturer": "Acme"}
    assert (said["supplier"], said["reference"], said["store"]["name"], said["url"]) == (
        "Bearing Supplies", "PO 881", "Main store", "https://app.example/maintenance/stores?tab=orders")
    assert state(db, id)["cursor"] == webhook_runner.position(m.s)


def test_a_problem_reported_and_what_became_of_it(db, m, receiver, tmp_path, monkeypatch):
    from backend.maintenance import captures, photos, runtime
    from backend.maintenance.runtime import requests_for

    monkeypatch.setattr(runtime, "_capture_store", captures.FileCaptureStore(str(tmp_path / "captures")))
    monkeypatch.setattr(runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path / "photos")))
    pump = m.create_position("Pump 1", tag="P-101")["id"]
    hook(db, m)
    r = requests_for(m)
    a, b, c = (r.make(f"request-{n}", words, pump, "high", "Sam")["id"]
               for n, words in enumerate(("Seal leaking", "Paint chipped", "Puddle")))
    job = r.raise_job(a)
    r.decline(b, "In March")
    r.link(c, job["id"])
    r.reopen(b)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["request.made"] * 3 + [
        "request.answered", "work_order.opened", "work_order.priority_set", "request.answered",
        "request.answered"]  # opened again: nobody's answer yet
    made, raised, declined, linked = (receiver.sent[n]["json"]["data"]["request"] for n in (0, 3, 6, 7))
    assert (made["number"], made["words"], made["priority"], made["reported_by"]) == (
        1, "Seal leaking", "high", {"id": "tester", "name": "Sam"})
    assert made["subject"]["tag"] == "P-101" and made["url"] == f"https://app.example/maintenance/inbox/{a}"
    assert "answer" not in made
    assert (raised["answer"], raised["work_order"]["number"], raised["answered_by"]) == ("job_raised", 1, "Someone")
    assert (declined["answer"], declined["reason"]) == ("declined", "In March") and "work_order" not in declined
    assert (linked["answer"], linked["work_order"]["id"]) == ("added_to_job", job["id"])


def test_an_alarm_is_the_work_order_and_the_alarm(db, m, receiver):
    pump = m.create_position("Pump")["id"]
    point = m.add_point(pump, "Vibration", kind="condition", unit="mm/s", alarm_above=7.1)["id"]
    hook(db, m)
    m.record_reading(point, 8.2)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened", "alarm.raised"]
    opened, alarm = (s["json"] for s in receiver.sent)
    assert alarm["id"] == f"{opened['id']}-alarm"
    a = alarm["data"]["alarm"]
    assert "8.2 mm/s" in a["message"] and "7.1" in a["message"]
    assert (a["point"]["id"], a["point"]["name"], a["point"]["unit"], a["point"]["alarm_above"]) == (
        point, "Vibration", "mm/s", 7.1)
    assert a["subject"]["name"] == "Pump"
    assert alarm["data"]["work_order"]["id"] == opened["data"]["work_order"]["id"]


def test_proposal_bodies(db, m, receiver):
    pump = m.create_position("Pump")["id"]
    task = m.create_task(pump, "Replace seal", 100, "days", outcome="fixed_interval")["id"]
    hook(db, m)
    m._emit("proposal.made", {"id": "p1", "task_id": task, "kind": "interval", "class_name": "Pump",
                              "current": {"interval": 100, "unit": "days"},
                              "proposed": {"interval": 150, "unit": "days"}, "reason": "It lasts longer.",
                              "made_on": "2026-03-01"})
    m.decide_proposal("p1", False, "Not yet")
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["proposal.made", "proposal.decided"]
    made, decided = (s["json"]["data"]["proposal"] for s in receiver.sent)
    assert (made["status"], made["decided_on"], made["proposed"]) == ("pending", None, {"interval": 150, "unit": "days"})
    assert made["task"] == {"id": task, "name": "Replace seal"} and made["subject"]["name"] == "Pump"
    assert (decided["id"], decided["status"], decided["note"]) == ("p1", "rejected", "Not yet")
    assert decided["current"] == {"interval": 100, "unit": "days"} and decided["reason"] == "It lasts longer."


def test_a_device_change_is_the_events_inside_it_once(db, m, receiver):
    """An op applied twice (its second a no-op in the graph) sends its events once."""
    pump = m.create_position("Pump")["id"]
    hook(db, m)
    inner = {"type": "work_order.opened", "payload": {
        "id": "w1", "number": 7, "title": "From a phone", "type": "repair", "position_id": pump, "task_id": None,
        "due": None, "notes": "", "on": "2026-03-01"}}
    op = {"op_id": "0b5e5f5e-0000-4000-8000-000000000001", "apply_id": "a1", "device_id": "d", "events": [inner]}
    events = webhook_events.of_logged({"seq": 5, "id": "logged-1", "type": "op.applied", "at": "t", "payload": op})
    again = webhook_events.of_logged({"seq": 6, "id": "logged-2", "type": "op.applied", "at": "t", "payload": op})
    assert [e["type"] for e in events] == ["work_order.opened"] and events[0]["id"] == again[0]["id"]


def test_an_issued_draft_sends_what_it_did_each_once(db, m, receiver):
    """A draft that opens one job and leaves nothing on another: two messages, the same ids when read again."""
    pump = m.create_position("Pump")["id"]
    old, kept = (m.create_task(pump, name, 6, "months")["id"] for name in ("Check vibration", "Grease"))
    wo = m.open_work_order(None, None, "preventive", old)
    draft = m.open_draft("No more vibration checks", changes=[
        {"do": "tasks.retire", "args": {"task_id": old, "reason": "Monitored"}},
        {"do": "tasks.update", "args": {"task_id": kept, "interval": 3, "unit": "months"}},
        {"do": "work_orders.open", "args": {"position_id": pump, "title": "Fit the monitor"}}])
    hook(db, m)
    m.preview_draft(draft["id"])
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == []  # nothing has happened yet
    m.issue_draft(draft["id"])
    webhook_runner.run(db, m.s, ORG)
    webhook_runner.run(db, m.s, ORG)
    said = {s["json"]["type"]: s["json"] for s in receiver.sent}
    assert sorted(receiver.types()) == ["work_order.cancelled", "work_order.opened"]
    assert said["work_order.cancelled"]["data"]["work_order"]["number"] == wo["number"]
    assert said["work_order.opened"]["data"]["work_order"]["title"] == "Fit the monitor"
    logged = next(e for e in m.s.events(ORG, 50) if e["type"] == "plan_draft.issued")
    assert [e["id"] for e in webhook_events.of_logged(logged)] == receiver.ids()


def test_history_brought_in_sends_nothing(db, m, receiver):
    pump = m.create_position("Pump")["id"]
    hook(db, m)
    importer.run(m, [{"position": "Pump", "title": f"Job {year}", "closed": f"{year}-06-05"} for year in (2023, 2024, 2025)],
                 kind="work_orders")
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == [] and len(m.s.inn(ORG, pump, "ON")) == 3


def test_only_the_events_asked_for(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m, ["work_order.closed"])
    wo = raise_work(m, pid)
    m.close_work_order(wo["id"], actions=[{"kind": "repair"}])
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.closed"]
    assert state(db, ep["_id"])["cursor"] == webhook_runner.position(m.s)


def test_long_notes_are_cut():
    assert len(webhook_events._clip("x" * 9000)) == webhook_events.MAX_TEXT


# ---- order, gaps and restarts ------------------------------------------------------------

def test_events_go_in_order_and_once_across_a_restart(db, tmp_path, receiver):
    """A process stops part way (its receiver down); the next one, with a graph of its own
    built from the same log, carries on from the event it stopped at."""
    path = str(tmp_path / "m.db")
    first = Maintenance(GraphStore(path, PROJECTORS), ORG, "tester")
    pid = first.create_position("Pump")["id"]
    ep = hook(db, first)
    raise_work(first, pid, "Before")
    webhook_runner.run(db, first.s, ORG)
    receiver.answers = [503]
    for n in range(3):
        raise_work(first, pid, f"Job {n}")
    webhook_runner.run(db, first.s, ORG)
    assert state(db, ep["_id"])["tries"] == 1
    second = Maintenance(GraphStore(path, PROJECTORS), ORG, "tester")
    raise_work(second, pid, "After")
    db.webhook_endpoints.update_one({"_id": ep["_id"]}, {"$set": {"next_attempt_at": None}})  # its time has come
    webhook_runner.run(db, second.s, ORG)
    webhook_runner.run(db, second.s, ORG)
    assert [s["json"]["data"]["work_order"]["title"] for s in receiver.sent] == [
        "Before", "Job 0", "Job 0", "Job 1", "Job 2", "After"]
    assert len(set(receiver.ids())) == 5  # the retry has the same id
    assert receiver.sent[1]["body"] == receiver.sent[2]["body"]


def test_an_event_past_a_gap_waits_for_the_gap(db, receiver):
    """Another process has taken a number and not written its event yet: what comes after it
    isn't sent ahead of it, and the late one isn't missed."""
    log = MongoEventLog(mongomock.MongoClient()["log"])
    ours = Maintenance(GraphStore(":memory:", PROJECTORS, log), ORG, "tester")
    pid = ours.create_position("Pump")["id"]
    ep = hook(db, ours)

    def opened(seq, id, title):
        log._events.insert_one({"_id": f"e{seq}", "seq": seq, "org": ORG, "type": "work_order.opened",
                                "at": "2026-03-01T00:00:00+00:00", "actor": "", "payload": {
                                    "id": id, "number": seq, "title": title, "type": "repair", "position_id": pid,
                                    "task_id": None, "due": None, "notes": "", "on": "2026-03-01"}})
    at = webhook_runner.position(ours.s)
    log._counters.update_one({"_id": log._counter_id}, {"$inc": {"seq": 2}})
    opened(at + 2, "w2", "Second")
    ours.s.sync()
    again = webhook_runner.run(db, ours.s, ORG)
    assert receiver.sent == [] and again is not None and state(db, ep["_id"])["cursor"] == at
    opened(at + 1, "w1", "First")
    ours.s.sync()
    webhook_runner.run(db, ours.s, ORG)
    assert [s["json"]["data"]["work_order"]["title"] for s in receiver.sent] == ["First", "Second"]


def test_a_send_that_died_before_it_was_written_down_isnt_repeated_by_the_log(db, m, receiver, monkeypatch):
    """Delivered and logged, but the process died before the cursor moved: the next run
    moves on without sending it again."""
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid)
    real = webhooks.move
    monkeypatch.setattr(webhooks, "move", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("died")))
    with pytest.raises(RuntimeError):
        webhook_runner.run(db, m.s, ORG)
    monkeypatch.setattr(webhooks, "move", real)
    webhook_runner.run(db, m.s, ORG)
    assert len(receiver.sent) == 1 and state(db, ep["_id"])["cursor"] == webhook_runner.position(m.s)


def test_two_processes_send_each_event_once(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    for n in range(12):
        raise_work(m, pid, f"Job {n}")
    receiver.on_send = lambda: time.sleep(0.01)
    threads = [threading.Thread(target=webhook_runner.run, args=(db, m.s, ORG)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    webhook_runner.run(db, m.s, ORG)
    assert [s["json"]["data"]["work_order"]["title"] for s in receiver.sent] == [f"Job {n}" for n in range(12)]


def test_a_process_that_lost_its_lease_changes_nothing(db, m, receiver, clock):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid)
    held = webhooks.claim(db, ep["_id"], "one")
    assert webhooks.claim(db, ep["_id"], "two") is None
    clock(seconds=61)  # the first has gone quiet
    assert webhooks.claim(db, ep["_id"], "two") is not None
    assert webhooks.move(db, held, 99) is False
    assert webhooks.switch_off(db, held, "no") is False
    assert state(db, ep["_id"])["cursor"] == ep["cursor"]


def test_a_new_webhook_starts_from_now(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    raise_work(m, pid, "Before it")
    hook(db, m)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == []


def test_a_run_out_of_time_says_theres_more(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    raise_work(m, pid)
    assert webhook_runner.run(db, m.s, ORG, budget=-1) is not None
    assert receiver.sent == []
    assert webhook_runner.run(db, m.s, ORG) is None
    assert len(receiver.sent) == 1


# ---- failing, retrying and going off ------------------------------------------------------

def test_retries_wait_longer_each_time_then_it_goes_off(db, m, receiver, clock, monkeypatch):
    from backend.services import email as email_service

    mails = []
    monkeypatch.setattr(email_service, "send", lambda to, subject, body, **kw: mails.append((to, subject, body)))
    db.users.insert_one({"_id": ORG, "email": "owner@example.org"})
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid)
    receiver.answers = [500, outbound.SendError("No answer within 5 seconds."), 302, 404, 500, 500, 500, 500]
    waits = []
    for n in range(webhooks.MAX_TRIES):
        before = webhooks._now()
        again = webhook_runner.run(db, m.s, ORG)
        assert len(receiver.sent) == n + 1
        if n < len(webhooks.RETRY_AFTER):
            waits.append(round((again - before).total_seconds() / 60))
            webhook_runner.run(db, m.s, ORG)  # too soon: nothing goes
            assert len(receiver.sent) == n + 1
            clock(seconds=(again - before).total_seconds() + 1)
        else:
            assert again is None
    assert waits == [1, 5, 15, 60, 180, 360, 720] and sum(waits) / 60 < 24
    off = state(db, ep["_id"])
    assert off["status"] == "off" and "8 tries" in off["reason"] and "answered 500" in off["reason"]
    [(to, subject, body)] = mails
    assert to == "owner@example.org" and "tool.example" in subject and "answered 500" in body
    assert URL not in body + subject  # the host only: an address can hold a key
    [row] = webhooks.deliveries(db, ORG, ep["_id"])
    assert row["status"] == "failed" and len(row["attempts"]) == 8
    assert [a["status"] for a in row["attempts"]][:4] == [500, None, 302, 404]
    assert "final address" in row["attempts"][2]["error"] and "No answer" in row["attempts"][1]["error"]
    # Off: nothing more goes until it's turned back on.
    raise_work(m, pid, "While it was off")
    assert webhook_runner.run(db, m.s, ORG) is None and len(receiver.sent) == 8


@pytest.mark.parametrize("start, titles", [("last", ["Stuck", "While off", "After"]), ("now", ["After"])])
def test_turning_it_back_on(db, m, receiver, clock, start, titles):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid, "Stuck")
    receiver.answers = [500] * webhooks.MAX_TRIES
    for _ in range(webhooks.MAX_TRIES):
        webhook_runner.run(db, m.s, ORG)
        clock(hours=13)
    assert state(db, ep["_id"])["status"] == "off"
    raise_work(m, pid, "While off")
    receiver.sent.clear()
    webhooks.resume(db, ORG, ep["_id"], start, webhook_runner.position(m.s))
    raise_work(m, pid, "After")
    webhook_runner.run(db, m.s, ORG)
    assert [s["json"]["data"]["work_order"]["title"] for s in receiver.sent] == titles
    stuck = next(d for d in webhooks.deliveries(db, ORG, ep["_id"]) if len(d["attempts"]) > 2)
    assert stuck["status"] == ("delivered" if start == "last" else "skipped")


def test_pausing_keeps_the_place(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    webhooks.pause(db, ORG, ep["_id"])
    raise_work(m, pid)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == []
    with pytest.raises(webhooks.WebhookError, match="isn't on"):
        webhooks.pause(db, ORG, ep["_id"])
    with pytest.raises(webhooks.WebhookError, match="last .* or now"):
        webhooks.resume(db, ORG, ep["_id"], "yesterday", 0)
    webhooks.resume(db, ORG, ep["_id"], "last", 0)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.types() == ["work_order.opened"]
    with pytest.raises(webhooks.WebhookError, match="already on"):
        webhooks.resume(db, ORG, ep["_id"], "last", 0)


def test_paused_while_an_event_is_on_its_way(db, m, receiver):
    """The one being sent is written down, and no more go."""
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid, "One")
    raise_work(m, pid, "Two")
    receiver.on_send = lambda: webhooks.pause(db, ORG, ep["_id"])
    webhook_runner.run(db, m.s, ORG)
    receiver.on_send = None
    webhooks.resume(db, ORG, ep["_id"], "last", 0)
    webhook_runner.run(db, m.s, ORG)
    assert [s["json"]["data"]["work_order"]["title"] for s in receiver.sent] == ["One", "Two"]


def test_a_new_address_is_tried_at_once_and_unwanted_events_are_passed_over(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    wo = raise_work(m, pid)
    receiver.answers = [500]
    webhook_runner.run(db, m.s, ORG)
    webhooks.update(db, ORG, ep["_id"], webhook_events.EVENT_TYPES, url="https://new.example/hook")
    webhook_runner.run(db, m.s, ORG)
    assert [s["url"] for s in receiver.sent] == [URL, "https://new.example/hook"]
    m.cancel_work_order(wo["id"], "no")
    receiver.answers = [500]
    webhook_runner.run(db, m.s, ORG)
    webhooks.update(db, ORG, ep["_id"], webhook_events.EVENT_TYPES, events=["proposal.made"])
    webhook_runner.run(db, m.s, ORG)
    assert len(receiver.sent) == 3
    assert [d["status"] for d in webhooks.deliveries(db, ORG, ep["_id"])] == ["skipped", "delivered"]
    now = state(db, ep["_id"])
    assert now["tries"] == 0 and now["cursor"] == webhook_runner.position(m.s)


def test_an_address_thats_no_longer_public_isnt_sent_to(db, m, monkeypatch):
    """The rules are checked when it's sent as well as when it was saved."""
    pid = m.create_position("Pump")["id"]
    monkeypatch.setattr(outbound, "check", outbound.clean_url)
    ep = hook(db, m)
    monkeypatch.setattr(outbound, "_lookup", lambda host, port: ["10.1.2.3"])
    raise_work(m, pid)
    webhook_runner.run(db, m.s, ORG)
    [row] = webhooks.deliveries(db, ORG, ep["_id"])
    assert row["status"] == "waiting" and "public internet" in row["attempts"][0]["error"]
    assert "10.1.2.3" not in json.dumps(row)


# ---- the log -----------------------------------------------------------------------------

def test_the_log_drops_bodies_once_settled_and_expires(db, m, receiver):
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    wo = raise_work(m, pid)
    receiver.answers = [500]
    webhook_runner.run(db, m.s, ORG)
    waiting = db.webhook_deliveries.find_one({"endpoint_id": ep["_id"]})
    assert waiting["body"] and "expires_at" not in waiting  # not dropped while it's still to go
    db.webhook_endpoints.update_one({"_id": ep["_id"]}, {"$set": {"next_attempt_at": None}})
    webhook_runner.run(db, m.s, ORG)
    done = db.webhook_deliveries.find_one({"endpoint_id": ep["_id"]})
    assert "body" not in done and done["status"] == "delivered"
    assert abs((webhook_runner._utc(done["expires_at"]) - webhooks._now()).days - 30) <= 1
    [row] = webhooks.deliveries(db, ORG, ep["_id"])
    assert row["record"] == f"#{wo['number']}" and [a["status"] for a in row["attempts"]] == [500, 200]
    assert row["attempts"][0]["answer"] == "sorry" and row["attempts"][1]["ms"] == 12


def test_the_secret_is_never_read_back(db, m, receiver, caplog):
    _, secret = webhooks.create(db, ORG, "user-1", URL, ALL, webhook_events.EVENT_TYPES, 0)
    ep = webhooks.endpoints(db, ORG)[0]
    seen = [webhooks.public(ep, True), webhooks.public(ep, False), webhooks.deliveries(db, ORG, ep["_id"])]
    assert secret.startswith("whsec_") and len(secret) > 40
    assert secret not in json.dumps(seen) and "secret" not in json.dumps(seen)
    assert "url" not in webhooks.public(ep, False) and webhooks.public(ep, False)["host"] == "tool.example"
    from backend.log_redaction import redact_secrets
    assert secret not in redact_secrets(f"boom {secret} here")
    assert secret not in caplog.text


@pytest.fixture()
def mails(db, monkeypatch):
    """Who was told a webhook went off."""
    from backend import config
    from backend.services import email as email_service

    sent = []
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(email_service, "send", lambda to, subject, body, **kw: sent.append(to))
    for uid, verified in (("left", True), ("owner", True), ("second", True), ("unsure", False)):
        db.users.insert_one({"_id": uid, "email": f"{uid}@example.org", "email_verified": verified})
    return sent


def goes_off(db, workspace, made_by):
    ep, _ = webhooks.create(db, workspace, made_by, URL, ALL, webhook_events.EVENT_TYPES, 0)
    assert webhooks.switch_off(db, ep, "It didn't answer.") is True


def test_the_teams_owner_is_told_not_whoever_set_it_up(db, receiver, mails):
    db.teams.insert_one({"_id": "t1", "name": "Crew", "owner_uid": "owner", "members": [
        {"uid": "owner", "role": "owner"}, {"uid": "second", "role": "member"}]})
    goes_off(db, "team:t1", made_by="left")
    assert mails == ["owner@example.org"]


def test_a_personal_workspaces_owner_is_told_at_a_verified_address_only(db, receiver, mails):
    goes_off(db, "owner", made_by="owner")
    goes_off(db, "unsure", made_by="unsure")
    assert mails == ["owner@example.org"]


@pytest.mark.parametrize("workspace, name, said", [
    ("team:t1", "Crew", 'from the team "Crew" to tool.example.'),
    # Plain text, so nothing is turned into HTML; a name never starts a line of its own.
    ("team:t1", "R&D <b>\r\nBcc: x@example.org", 'from the team "R&D <b> Bcc: x@example.org" to tool.example.'),
    ("team:t1", "N" * 300, f'from the team "{"N" * 79}…" to tool.example.'),
    ("owner", None, "from your personal workspace to tool.example.")])
def test_the_email_names_the_workspace(db, receiver, mails, monkeypatch, workspace, name, said):
    from backend.services import email as email_service

    sent = []
    monkeypatch.setattr(email_service, "send", lambda to, subject, body, **kw: sent.append((body, kw)))
    db.teams.insert_one({"_id": "t1", "name": name, "owner_uid": "owner", "members": [{"uid": "owner", "role": "owner"}]})
    goes_off(db, workspace, made_by="left")
    [(body, more)] = sent
    assert body.splitlines()[0] == f"Reliafy has stopped sending maintenance events {said}"
    assert more == {}  # no HTML part


@pytest.mark.parametrize("first", [{"role": "member"}, {"role": "owner", "disabled": True}])
def test_another_administrator_is_told_once_the_first_has_stopped(db, receiver, mails, first):
    """A server with its own accounts: the first administrator stays the team's owner on record."""
    db.teams.insert_one({"_id": "t1", "name": "Works", "organisation": True, "owner_uid": "owner", "members": [
        {"uid": "owner", "role": first["role"]}, {"uid": "second", "role": "owner"}]})
    db.local_accounts.insert_one({"_id": "owner", "disabled": first.get("disabled", False)})
    db.local_accounts.insert_one({"_id": "second", "disabled": False})
    goes_off(db, "team:t1", made_by="owner")
    assert mails == ["second@example.org"]


# ---- the plan ----------------------------------------------------------------------------

def test_off_the_plan_it_waits_a_day_then_goes_off(db, m, receiver, clock, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"o@example.org"})
    db.users.insert_one({"_id": ORG, "email": "o@example.org", "email_verified": True, "plan": "pro"})
    pid = m.create_position("Pump")["id"]
    ep = hook(db, m)
    raise_work(m, pid)
    db.users.update_one({"_id": ORG}, {"$set": {"plan": "free"}})
    webhook_runner.run(db, m.s, ORG)
    clock(hours=20)
    webhook_runner.run(db, m.s, ORG)
    assert receiver.sent == [] and state(db, ep["_id"])["status"] == "on"
    db.users.update_one({"_id": ORG}, {"$set": {"plan": "pro"}})
    webhook_runner.run(db, m.s, ORG)  # paid again in time: nothing was lost
    assert len(receiver.sent) == 1
    db.users.update_one({"_id": ORG}, {"$set": {"plan": "free"}})
    webhook_runner.run(db, m.s, ORG)
    clock(hours=25)
    webhook_runner.run(db, m.s, ORG)
    off = state(db, ep["_id"])
    assert off["status"] == "off" and "Pro plan" in off["reason"] and len(receiver.sent) == 1


# ---- waking it ----------------------------------------------------------------------------

def _wait(until, seconds=5.0):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        time.sleep(0.01)
    return until()


@pytest.fixture()
def woken(db, m, monkeypatch):
    """A runner on the test's own store, listening to it."""
    r = webhook_runner.Runner(lambda: db, lambda: m.s)
    monkeypatch.setattr(webhook_runner, "_runner", r)
    webhook_runner.attach(m.s)
    return r


def test_a_write_wakes_the_sender_and_never_waits_for_it(db, m, receiver, woken):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    webhook_runner.changed(ORG)
    receiver.on_send = lambda: time.sleep(0.3)
    started = time.monotonic()
    raise_work(m, pid)
    assert time.monotonic() - started < 0.25
    assert _wait(lambda: receiver.types() == ["work_order.opened"])


def test_a_sender_that_breaks_doesnt_break_the_write(db, m, woken, monkeypatch):
    pid = m.create_position("Pump")["id"]
    monkeypatch.setattr(woken, "notify", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    assert raise_work(m, pid)["id"]


def test_with_no_webhooks_nothing_stays_running(db, m, woken):
    m.create_position("Pump")
    assert _wait(lambda: woken._thread is None)
    for n in range(5):
        m.create_position(f"Pump {n}")
    assert woken._thread is None  # known to have none: a write doesn't even start one


def test_start_up_carries_on_with_what_was_waiting(db, m, receiver, monkeypatch):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    raise_work(m, pid)
    monkeypatch.setattr(webhook_runner, "_runner", webhook_runner.Runner(lambda: db, lambda: m.s))
    webhook_runner.start()
    assert _wait(lambda: len(receiver.sent) == 1)


# ---- through the queue ----------------------------------------------------------------------

@pytest.fixture()
def tasks(monkeypatch):
    """The queue, configured, keeping the tasks made on it."""
    from backend import config
    from backend.services import compute_queue

    monkeypatch.setattr(config, "COMPUTE_QUEUE", "projects/p/locations/l/queues/q")
    monkeypatch.setattr(config, "COMPUTE_CALLBACK_URL", "https://web.example/internal/compute/callback")
    monkeypatch.setattr(config, "COMPUTE_INVOKER_SA", "web@example.iam")
    made = []

    class Answer:
        def __init__(self, code):
            self.status_code, self.text = code, ""

    class Session:
        def post(self, url, json, timeout):
            if json["task"]["name"] in [t["name"] for t in made]:
                return Answer(409)
            made.append(json["task"])
            return Answer(200)
    monkeypatch.setattr(compute_queue, "_authorized_session", lambda: Session())
    return made


def test_with_a_queue_a_write_queues_one_call_for_a_few_seconds_of_writes(db, m, receiver, tasks):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    raise_work(m, pid)
    at = webhooks._now()
    for _ in range(3):
        webhook_runner.queue(ORG, at)
    [task] = tasks
    call = task["httpRequest"]
    assert call["url"] == "https://web.example/internal/webhooks/run"
    assert call["oidcToken"] == {"serviceAccountEmail": "web@example.iam", "audience": call["url"]}
    assert ORG not in task["name"] and receiver.sent == []
    assert webhook_runner.run_queued(db, m.s, ORG) == {"ok": True, "again": None}
    assert len(receiver.sent) == 1


def test_a_retry_is_queued_for_when_its_due(db, m, receiver, tasks):
    pid = m.create_position("Pump")["id"]
    hook(db, m)
    raise_work(m, pid)
    receiver.answers = [500]
    before = webhooks._now()
    webhook_runner.run_queued(db, m.s, ORG)
    [task] = tasks
    from datetime import datetime
    due = datetime.fromisoformat(task["scheduleTime"].replace("Z", "+00:00"))
    assert 58 <= (due - before).total_seconds() <= 70


def test_the_scheduled_job_sweeps(db, m, receiver, tasks):
    from backend.maintenance import daily

    assert webhook_runner.sweep(db) == {} and tasks == []
    hook(db, m)
    assert webhook_runner.sweep(db, dry_run=True) == {"webhooks": 1} and tasks == []
    assert daily.run(db, m.s)["webhooks"] == 1 and len(tasks) == 1
    assert daily.run(db, m.s)["webhooks"] == 1  # every time the job runs, not once a day


# ---- the routes -------------------------------------------------------------------------------

@pytest.fixture()
def api(db, monkeypatch, receiver):
    from fastapi.testclient import TestClient

    from backend import config
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {f"{n}@example.org" for n in ("owner", "member", "other")})
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    monkeypatch.setattr(webhook_runner, "_runner", webhook_runner.Runner(lambda: db, lambda: store))
    monkeypatch.setattr(webhook_runner.Runner, "notify", lambda self, org, look=False: None)
    who = {"uid": "owner"}
    for n in ("owner", "member", "other"):
        db.users.insert_one({"_id": n, "email": f"{n}@example.org", "email_verified": True, "plan": "pro"})
    db.teams.insert_one({"_id": "t1", "name": "Crew", "owner_uid": "owner", "invites": [], "members": [
        {"uid": "owner", "email": "owner@example.org", "role": "owner"},
        {"uid": "member", "email": "member@example.org", "role": "member"}]})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": who["uid"], "email": f"{who['uid']}@example.org", "name": who["uid"], "email_verified": True}
    try:
        yield {"client": TestClient(app), "as": lambda uid: who.update(uid=uid), "store": store, "app": app}
    finally:
        app.dependency_overrides.clear()


TEAM = {"X-Workspace-Id": "t1"}


def test_set_up_test_read_and_delete(api, db, receiver):
    c = api["client"]
    empty = c.get("/api/maintenance/webhooks").json()
    assert empty["webhooks"] == [] and empty["can_manage"] and empty["plan"]
    assert [e["type"] for e in empty["events"]] == ALL
    made = c.post("/api/maintenance/webhooks", json={"url": URL, "events": ["work_order.opened"]}).json()
    id, secret = made["webhook"]["id"], made["secret"]
    assert made["webhook"]["url"] == URL and made["webhook"]["status"] == "on"
    listed = c.get("/api/maintenance/webhooks")
    assert secret not in listed.text and listed.json()["webhooks"][0]["url"] == URL
    result = c.post(f"/api/maintenance/webhooks/{id}/test").json()
    assert result["delivered"] and result["status"] == 200
    sent = receiver.sent[0]["json"]
    assert sent["type"] == "test" and sent["test"] is True and sent["id"].startswith("test-")
    receiver.answers = [500]
    assert not c.post(f"/api/maintenance/webhooks/{id}/test").json()["delivered"]
    log = c.get(f"/api/maintenance/webhooks/{id}/deliveries").json()["deliveries"]
    assert [d["status"] for d in log] == ["failed", "delivered"] and all(d["test"] for d in log)
    assert state(db, id)["tries"] == 0  # a test never counts against it
    changed = c.patch(f"/api/maintenance/webhooks/{id}", json={"events": ["alarm.raised", "work_order.opened"]})
    assert changed.json()["webhook"]["events"] == ["work_order.opened", "alarm.raised"]
    again = c.post(f"/api/maintenance/webhooks/{id}/secret").json()["secret"]
    assert again != secret and state(db, id)["secret"] == again
    assert c.post(f"/api/maintenance/webhooks/{id}/pause").json()["webhook"]["status"] == "paused"
    assert c.post(f"/api/maintenance/webhooks/{id}/resume", json={"from": "now"}).json()["webhook"]["status"] == "on"
    assert c.delete(f"/api/maintenance/webhooks/{id}").json() == {"deleted": id}
    assert db.webhook_deliveries.count_documents({}) == 0
    assert c.delete(f"/api/maintenance/webhooks/{id}").status_code == 404


@pytest.mark.parametrize("body, why", [
    ({"events": ALL}, "Give the address"), ({"url": "http://tool.example", "events": ALL}, "https"),
    ({"url": "https://10.0.0.1/", "events": ALL}, "public internet"), ({"url": URL}, "list of event types"),
    ({"url": URL, "events": []}, "at least one"), ({"url": URL, "events": ["work_order.exploded"]}, "no event called"),
    ({"url": URL, "events": [{"a": 1}]}, "list of event types"), ({"url": 7, "events": ALL}, "Give the address")])
def test_refused_set_ups(api, body, why):
    r = api["client"].post("/api/maintenance/webhooks", json=body)
    assert r.status_code == 422 and why in r.json()["detail"]


def test_limits(api, monkeypatch):
    c = api["client"]
    id = c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}).json()["webhook"]["id"]
    assert "already a webhook" in c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}).json()["detail"]
    monkeypatch.setattr(webhooks, "MAX_ENDPOINTS", 1)
    r = c.post("/api/maintenance/webhooks", json={"url": "https://two.example/", "events": ALL})
    assert r.status_code == 422 and "at most 1" in r.json()["detail"]
    monkeypatch.setattr(webhooks, "TESTS_PER_HOUR", 1)
    assert c.post(f"/api/maintenance/webhooks/{id}/test").status_code == 200
    assert c.post(f"/api/maintenance/webhooks/{id}/test").status_code == 429


def test_only_whoever_runs_the_workspace_changes_them(api):
    c = api["client"]
    id = c.post("/api/maintenance/webhooks", json={"url": URL + "?key=k1", "events": ALL}, headers=TEAM).json()["webhook"]["id"]
    api["as"]("member")
    seen = c.get("/api/maintenance/webhooks", headers=TEAM)
    assert seen.status_code == 200 and not seen.json()["can_manage"]
    assert seen.json()["webhooks"][0]["host"] == "tool.example" and "k1" not in seen.text
    for method, path in (("post", ""), ("patch", f"/{id}"), ("delete", f"/{id}"), ("post", f"/{id}/pause"),
                         ("post", f"/{id}/resume"), ("post", f"/{id}/secret"), ("post", f"/{id}/test"),
                         ("get", f"/{id}/deliveries")):
        kw = {"json": {}} if method in ("post", "patch") else {}
        r = getattr(c, method)(f"/api/maintenance/webhooks{path}", headers=TEAM, **kw)
        assert r.status_code == 403, (method, path)


def test_one_workspace_never_sees_anothers(api):
    c = api["client"]
    id = c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}).json()["webhook"]["id"]
    assert c.get("/api/maintenance/webhooks", headers=TEAM).json()["webhooks"] == []
    assert c.delete(f"/api/maintenance/webhooks/{id}", headers=TEAM).status_code == 404
    api["as"]("other")
    assert c.get("/api/maintenance/webhooks").json()["webhooks"] == []
    assert c.get(f"/api/maintenance/webhooks/{id}/deliveries").status_code == 404
    assert c.post(f"/api/maintenance/webhooks/{id}/test").status_code == 404


def test_free_signed_out_frozen_and_without_maintenance(api, db, monkeypatch):
    from backend import config
    from backend.auth import get_current_user

    c = api["client"]
    id = c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}).json()["webhook"]["id"]
    db.users.update_one({"_id": "owner"}, {"$set": {"plan": "free"}})
    listed = c.get("/api/maintenance/webhooks").json()
    assert listed["plan"] is False and listed["can_manage"] is False
    r = c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL})
    assert r.status_code == 402 and r.json()["code"] == "pro_required" and r.json()["upgrade"]
    assert c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}, headers=TEAM).json()["code"] == \
        "team_frozen"
    assert c.delete(f"/api/maintenance/webhooks/{id}").status_code == 200  # theirs to take away, whatever the plan
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    assert c.get("/api/maintenance/webhooks").status_code == 404
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    assert c.get("/api/maintenance/webhooks").status_code == 404
    del api["app"].dependency_overrides[get_current_user]
    assert c.get("/api/maintenance/webhooks").status_code == 401
    assert c.post("/api/maintenance/webhooks", json={}).status_code == 401


@pytest.mark.usefixtures("mcp_on")
def test_the_tools_read_the_list_and_change_nothing(maint, receiver):  # noqa: F811 - the fixture
    _, secret = webhooks.create(maint.db, A, A, URL + "/key-1234", ALL, ALL, 0)
    r = maint.post("/api/v1/maintenance/list.webhooks")
    assert r.status_code == 200 and [w["host"] for w in r.json()["webhooks"]] == ["tool.example"]
    assert secret not in r.text and "key-1234" not in r.text  # nor the address, which can carry a key
    assert maint.post("/api/v1/maintenance/list.webhooks", uid=B).status_code == 404
    named = [p for p in maint.client.get("/api/v1/openapi.json", headers={
        "Authorization": f"Bearer {maint.token[A]}"}).json()["paths"] if "webhook" in p]
    assert named == ["/api/v1/maintenance/list.webhooks"]


def test_a_deleted_teams_webhooks_go_with_it(api, db):
    from backend.services import teams

    c = api["client"]
    c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL}, headers=TEAM)
    teams.delete_team(db, db.teams.find_one({"_id": "t1"}))
    assert db.webhook_endpoints.count_documents({}) == 0


def test_the_queues_route_takes_only_the_queues_token(api, db, tasks, receiver, monkeypatch):
    from backend.services import oidc

    c = api["client"]
    assert c.post("/internal/webhooks/run", json={"workspace": "owner"}).status_code == 401
    claims = {"email": "someone@example.iam", "email_verified": True}
    monkeypatch.setattr(oidc, "_verify_token", lambda token, audience: claims)
    auth = {"Authorization": "Bearer x"}
    assert c.post("/internal/webhooks/run", json={"workspace": "owner"}, headers=auth).status_code == 401
    claims["email"] = "web@example.iam"
    m = Maintenance(api["store"], "owner", "owner")
    pid = m.create_position("Pump")["id"]
    c.post("/api/maintenance/webhooks", json={"url": URL, "events": ALL})
    raise_work(m, pid)
    r = c.post("/internal/webhooks/run", json={"workspace": "owner"}, headers=auth)
    assert r.json() == {"ok": True, "again": None} and receiver.types() == ["work_order.opened"]


def test_a_time_out_in_production_config_is_short():
    assert outbound.DEADLINE <= 10 and outbound.TIMEOUT <= outbound.DEADLINE
