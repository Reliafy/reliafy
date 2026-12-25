"""Putting a wrong close right (Dec 2026): the wrong day, "replaced" when it was repaired, or the wrong job.

A closed job is corrected by opening it again and closing it again, in one step: everything its close did is undone,
then it's closed as it should have been, through the same code as any other close. So whatever hangs on a close (what
was fitted, last done, readings, restarts, visits, parts, lives) follows without a second set of rules for each. It
can also just be opened again, when it was closed by mistake. The first version stays on the job (``corrections``)
and in its history.

It's checked on a copy first, whole. It's refused, saying what stands in the way, when a later record rests on the
close (close_events.py: ``since``): the item it fitted has come out again, the next visit is done. Nothing is guessed.

* ``work_order.reopened {id, on, reason, by, by_name, correcting, was, back, unlink, link, struck, stock, reread}``:
  the close is undone. ``correcting``: it's closed again at once. ``was``: the first version, in words. ``back``
  [[id, fields]]: each record the close changed, as it was. ``unlink`` [[type, from, to]] and ``link`` [[type, from,
  to, props]]: links it made and took away. ``struck`` {actions, fitments, readings, parts, items}: what it recorded,
  which no longer counts and stays in the log (``items``: made by it and used for nothing else, now retired).
  ``stock`` [{part_id, location_id, delta, reason, on, work_order_id, counted}]: parts back where they came from
  (``counted``: the shelf has been counted since, so what's on it stands).
  ``reread`` [[point, day]]: counters whose readings changed, for tasks by use.
* ``work_order.close_reworded {id, notes, reason, on, by, by_name, was, legal?}``: only what nothing else rests on was
  put right: the closing notes, and with ``legal`` who inspected work required by law, the result and the certificate
  (legal_results.py; all of its answers, as they should have been).
* ``corrects`` on ``work_order.closed``: this is the corrected close, so the job still says who closed it first.

A struck action keeps its record under another label (``StruckAction``), as nothing that counts work may find it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Iterable

from backend.maintenance.approvals import gate as _gate
from backend.maintenance.close_events import MAX_REPLAY, CloseRead, Since, job_that_caused
from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _text
from backend.maintenance.core.measurements import _reread_tasks
from backend.maintenance.core.signed import signature
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.legal_results import FIELDS as LEGAL_FIELDS, put_right as legal_put_right, said_in_words
from backend.maintenance.long_work import when_settled
from backend.maintenance.part_returns import _used_before_count
from backend.maintenance.projectors.records import _stock_adjusted
from backend.maintenance.store import GraphStore

#: What a close changes that is put back as it was, by label; and what isn't, as it's worked out from the rest.
BACK, WORKED_OUT = {"Task", "WorkPackage", "WorkOrder", "Fitment"}, {"Stock", "MeasurementPoint"}
#: What a close makes: struck out, by the word it's struck under; and what stays, as it may be used by now.
STRUCK = {"Action": "actions", "Fitment": "fitments", "Reading": "readings", "PartUse": "parts"}
STAYS = {"Item", "FailureMode", "WorkOrder", "Stock"}
#: The parts of a close somebody can put right.
PARTS = ("on", "actions", "notes", "readings", "not_done", "restarts", "count_from_done", "legal")
#: Those nothing recorded later can rest on: they can be put right whatever has happened since.
ONLY_SAID = frozenset({"notes", "legal"})
#: What happens to a raised job that isn't work on it.
_NOT_WORK = {"work_order.visit_set", "visit.joined", "work_order.needs_copied", "work_order.assigned",
             "work_order.package_lines_added"}
_DID = {"replace": "Replaced", "repair": "Repaired", "inspect": "Inspected", "other": "Other work on"}
_WAS = {"replace": "replaced", "repair": "repaired", "inspect": "inspected", "other": "other work"}
_FOUND = {"ok": "OK", "degraded": "getting worse", "found_failed": "found failed"}
_WHY = {"planned": "planned", "other": "other reason"}


# ---- the projectors --------------------------------------------------------------------

def _reopened(s: GraphStore, org: str, p: dict) -> None:
    struck, said = p["struck"], {"on": p["on"], "reason": p["reason"]}
    for action_id in struck["actions"]:
        node = s.node(org, action_id)
        s.put_node(org, action_id, "StruckAction", {k: v for k, v in node.items() if k not in ("id", "label")}
                   | {"work_order_id": p["id"], "struck_on": p["on"]})
    for kind in ("fitments", "readings"):
        for id in struck[kind]:
            s.patch_node(org, id, {"voided": True, "voided_on": p["on"], "voided_reason": p["reason"]})
    for id in struck["parts"]:
        s.patch_node(org, id, {"removed": True, "removed_on": p["on"], "removed_reason": p["reason"]})
    for id in struck["items"]:
        s.patch_node(org, id, {"retired": True, "retired_on": p["on"], "retired_reason": f"Recorded by mistake: {p['reason']}"})
    for type, src, dst in p["unlink"]:
        s.delete_edge(org, type, src, dst)
    for type, src, dst, props in p["link"]:
        s.put_edge(org, type, src, dst, props)
    for id, fields in p["back"]:
        s.patch_node(org, id, fields)
    for move in p["stock"]:
        (_used_before_count if move["counted"] else _stock_adjusted)(s, org, move)
    for point_id, day in p["reread"]:
        _reread_tasks(s, org, point_id, day)
    job = s.node(org, p["id"])
    changes: dict = {"corrections": [*(job.get("corrections") or []), {
        **said, **signature(p), "how": "corrected" if p["correcting"] else "reopened", "was": p["was"]}]}
    if not p["correcting"]:
        changes["status_history"] = [*(job.get("status_history") or []),
                                     {"status": job["status"], "on": p["on"], "note": p["reason"]} | signature(p)]
    s.patch_node(org, p["id"], changes)


def _close_reworded(s: GraphStore, org: str, p: dict) -> None:
    job = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"close_notes": p["notes"], **({"legal": p["legal"]} if "legal" in p else {}), "corrections": [*(job.get("corrections") or []), {
        "on": p["on"], "reason": p["reason"], **signature(p), "how": "corrected", "was": p["was"]}]})


PROJECTORS = {"work_order.reopened": _reopened, "work_order.close_reworded": _close_reworded}


# ---- a close in words ------------------------------------------------------------------

def did(a: dict) -> str:
    """One thing done, in a line: "Replaced Pump A with Pump B: seal worn"."""
    thing = a.get("item") or a.get("position") or "it"
    text = f"{_DID[a['kind']]} {thing}" + (f" with {a['with']}" if a.get("with") else "")
    more = a.get("failure") or _FOUND.get(a.get("finding") or "") or (
        _WHY.get(a.get("reason") or "") if a["kind"] == "replace" else None)
    if a.get("failure") and a.get("finding"):
        more = f"{_FOUND[a['finding']]}, {a['failure']}"
    return text + (f": {more}" if more else "")


def put_right(was: dict, now: dict) -> list[str]:
    """What's different between two versions of a close, in short lines, what matters most first."""
    out, before, after = [], was.get("actions") or [], now.get("actions") or []
    if [did(a) for a in before] != [did(a) for a in after]:
        if len(before) == len(after) == 1 and before[0]["kind"] != after[0]["kind"]:
            out.append(f"it was {_WAS[after[0]['kind']]}, not {_WAS[before[0]['kind']]}")
        elif not after:
            out.append("no work was recorded, not " + "; ".join(did(a) for a in before))
        else:
            out.append("; ".join(did(a) for a in after) + ", not " + ("; ".join(did(a) for a in before) or "nothing recorded"))
    if was["on"] != now["on"]:
        out.append(f"it was done on {_long(now['on'])}, not {_long(was['on'])}")
    out += legal_put_right(was.get("legal") or [], now.get("legal") or [])
    if (was.get("notes") or "") != (now.get("notes") or ""):
        out.append("the closing notes were put right")
    return out or ["details of what was done were put right"]


def _long(day: str) -> str:
    return date_text(day, "exact") or day


def _plain(value):
    """An answer with nothing in it left out, to compare two."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items() if v not in (None, "", [], {}, False)}
    return [_plain(x) for x in value] if isinstance(value, (list, tuple)) else value


class CloseCorrectionOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: putting a close right, and opening a job again."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    settled: set  # approvals/gate_ops.py
    let_through: bool
    #: The job whose close is being put right, while it's closed again.
    correcting: str | None = None

    # ---- the close as it stands --------------------------------------------------------

    def _closed_job(self, work_order_id: str) -> dict:
        job = self._get(work_order_id, "WorkOrder")
        number = f"#{job['number']}"
        if job["status"] in OPEN_STATUSES:
            raise Invalid(f"{number} is open, so there's no close to put right.")
        if job["status"] == "cancelled":
            raise Invalid(f"{number} was cancelled, not closed. Raise a new job if the work is to be done after all.")
        if job.get("imported"):
            raise Invalid(f"{number} came in with an import, closed already. Put it right in the sheet, or on the asset's history.")
        return job

    def close_said(self, job: dict) -> dict:
        """A closed job's close in words: ``{on, notes, actions: [{kind, item, with, position, failure, finding, reason, notes}]}``,
        and with work required by law on it, ``legal: [{task_id, name, who, result, number, expires}]``."""
        actions = []
        for a in sorted(self.s.out(self.org, job["id"], "INCLUDES"), key=lambda a: a["on"]):
            said = self._action_failure(a)
            new = self.s.out(self.org, a["id"], "STARTS")
            old = said["ended"] or (said["item"] if a["kind"] != "replace" else None)
            actions.append({k: v for k, v in {
                "kind": a["kind"], "item": self._item_name(old), "with": self._item_name(new[0]) if new else None,
                "position": said["at"] and said["at"]["name"], "failure": said["mode"] and said["mode"]["text"],
                "finding": a.get("finding"), "reason": said["ended"] and said["ended"].get("end_reason"),
                "notes": a.get("notes")}.items() if v})
        legal = self.legal_said(job)
        return {"on": job["closed"], "notes": job.get("close_notes") or "", "actions": actions} | ({"legal": legal} if legal else {})

    def _item_name(self, fitment: dict | None) -> str | None:
        item = self.s.inn(self.org, fitment["id"], "IN") if fitment else []
        return item[0]["name"] if item else None

    def _first_version(self, job: dict, read: CloseRead | None) -> dict:
        """The close as it stands, to keep: what it said, and who closed the job."""
        signed = self.signed_job(job)
        by = signed.get("closed_by") or (read.closed.get("actor") if read else None)
        return self.close_said(job) | ({"by": by, "by_name": signed.get("closed_by_name") or self.name_of(by)} if by else {})

    def corrections_of(self, job: dict) -> list[dict]:
        """Each time a job's close was put right, or it was opened again, the first first, for its page: ``{on, by_name,
        reason, how: corrected|reopened, words: [what was put right], was: {on, by_name, notes, did: [lines]}}``.
        ``job``: signed (who_did.py)."""
        said = job.get("corrections") or []
        after = [x["was"] for x in said[1:]] + ([self.close_said(job)] if said and job["status"] == "closed" else [None])
        return [{**{k: x.get(k) for k in ("on", "by_name", "reason", "how")},
                 "words": put_right(x["was"], now) if now and x["how"] == "corrected" else [],
                 "was": {**{k: x["was"].get(k) for k in ("on", "by_name", "notes")},
                         "did": [*(did(a) for a in x["was"]["actions"]),
                                 *(said_in_words(a, a["name"]) for a in x["was"].get("legal") or [])]}}
                for x, now in zip(said, after)]

    # ---- the answers it was closed with ------------------------------------------------

    def _answers(self, job: dict, read: CloseRead) -> dict:
        """What the job was closed with, as close_work_order takes it, with what has been put right since."""
        lines = (read.was.get(job["id"]) or job).get("checklist") or job.get("checklist") or []
        marked = sum(1 for c in lines if c.get("task_id") and not c.get("step") and self._line_state(c) == "problem"
                     and (c.get("mark") or {}).get("finding"))  # closing records these itself
        recorded = [i for i, e in enumerate(read.events) if e["type"] == "action.recorded"]
        given = recorded[:len(recorded) - marked]
        actions = [self._answer(job, read.events[i:j]) for i, j in zip(given, [*recorded[1:], len(read.events)])]
        actions += [self._answer(job, [e]) for e in read.events if e["type"] == "action.failure_said" and e["payload"].get("made")]
        chosen = {e["id"]: e["choice"] for e in (*read.of("task.credited"), *read.of("schedule.restarted")) if e.get("choice")}
        dropped = [{"work_order_id": id} for id, fields in read.changed.items()
                   if id != job["id"] and read.was[id]["label"] == "WorkOrder" and "cancel_reason" in fields]
        dropped += [{"work_order_id": e["id"], "task_id": e["task_id"]} for e in read.of("work_order.line_taken_off")]
        restarts = {"also_did": [e["id"] for e in read.of("task.credited")], "choices": chosen, "cancel": dropped}
        return {
            "on": job["closed"], "actions": actions, "notes": job.get("close_notes") or "",
            "readings": [x for x in (self._reading_answer(e, job["closed"]) for e in read.of("reading.added")) if x],
            "not_done": [{"task_id": e["task_id"], "reason": e["reason"]} for e in read.of("work_order.task_released")],
            "restarts": {k: v for k, v in restarts.items() if v},
            "count_from_done": [e["id"] for e in read.of("task.counts_from_set")],
            "legal": self._legal_as_said(job.get("legal"))}

    def _answer(self, job: dict, events: list[dict]) -> dict:
        """One action as it was given, from its events: itself, then what was used doing it."""
        action = self.s.node(self.org, events[0]["payload"]["id"])
        said = self._action_failure(action)
        out = {"kind": action["kind"], "finding": action.get("finding"), "notes": action.get("notes") or "",
               "failure_mode_id": said["mode"] and said["mode"]["id"], "cause": action.get("cause"),
               "position_id": said["at"]["id"] if said["at"] and said["at"]["id"] != self._own_position(job) else None}
        if action["kind"] == "replace":
            out["reason"] = said["ended"] and said["ended"].get("end_reason")
            new = self.s.out(self.org, action["id"], "STARTS")
            out["item_id"] = self.s.inn(self.org, new[0]["id"], "IN")[0]["id"] if new else None
        for e in events[1:]:
            line = self.s.node(self.org, e["payload"]["id"], "PartUse") if e["type"] == "work_order.part_used" else None
            if line and not line.get("removed"):
                out |= {"part_id": line.get("part_id"), "quantity": line["quantity"], "from_location_id": line.get("issued_from")}
        return {k: v for k, v in out.items() if v not in (None, "")}

    def _own_position(self, job: dict) -> str | None:
        return self._work_position(self.s.out(self.org, job["id"], "ON")[0])

    def _reading_answer(self, e: dict, closed: str) -> dict | None:
        """A reading taken at the close, as it stands now. None: it was struck out."""
        now = self.s.node(self.org, e["id"], "Reading")
        while now and now.get("voided") and now.get("replaced_by"):
            now = self.s.node(self.org, now["replaced_by"], "Reading")
        if not now or now.get("voided"):
            return None
        kept = {"point_id": e.get("point_id") or e.get("meter_id"), "value": now["value"], "note": now.get("note"),
                "task_id": now.get("task_id"), "on": now["on"] if now["on"] != closed else None}
        return {k: v for k, v in kept.items() if v not in (None, "")}

    # ---- what stands in the way --------------------------------------------------------

    def _in_the_way(self, job: dict, read: CloseRead) -> list[dict]:
        """What has come since that rests on the close: [{text, work_order?: {id, number}}]."""
        found: dict[str, dict] = {}

        def add(text: str, by: dict | None) -> None:
            found.setdefault(text, {"text": text} | ({"work_order": by} if by else {}))

        if read.unsure:
            add("something else was recorded at the same moment, and the record doesn't say which was part of this close", None)
        for id, label in read.made.items():
            if label not in STRUCK and label not in STAYS:
                add("the close recorded something that can't be undone", None)
        out_again = {x.id for x in read.since if "to" in x.fields}
        for x in read.since:
            if x.id in out_again and "to" not in x.fields:
                continue  # it came out again: that says it
            by = self._job_behind(x.event, read)
            on = _long(x.event["payload"].get("on") or self._day_of(x.event["at"])) + (f" (job #{by['number']})" if by else "")
            text = self._way_words(job, read, x, on)
            if text:
                add(text, by if by and by["id"] != job["id"] else None)
        return list(found.values())

    def _job_behind(self, e: dict, read: CloseRead) -> dict | None:
        """The job a later event was part of: the event says, or what it fitted or took off does."""
        p = e["payload"]
        did = [a for end in ("ENDS", "STARTS") for a in self.s.inn(self.org, p.get("fitment_id") or "", end) if a["id"] not in read.made]
        job_id = read.closers.get(p.get("close_id") or "") or p.get("work_order_id") or job_that_caused(e) \
            or (p.get("id") if e["type"].startswith("work_order.") else None) \
            or (self.s.inn(self.org, did[0]["id"], "INCLUDES")[0]["id"] if did else None)
        node = self.s.node(self.org, job_id or "", "WorkOrder")
        return {"id": node["id"], "number": node["number"]} if node else None

    def _way_words(self, job: dict, read: CloseRead, x: Since, on: str) -> str | None:
        """One later event that wrote over what the close did, in words. None: it doesn't matter."""
        kind = x.event["type"]
        if x.label in WORKED_OUT or kind.startswith("reading.") or x.id == job["id"]:
            return None  # stock and counters are worked out again; the job itself may have had notes since
        if x.label in ("PartUse", "Reading", "FailureMode") or (x.label == "Item" and x.fields != ("IN",)):
            return None
        node = self.s.node(self.org, x.id) or {}
        if x.label == "Item":
            return f"{node.get('name')} has been moved since, on {on}"
        if x.label == "Fitment":
            name = self._item_name(node) or "the item"
            if x.id not in read.made:
                return f"when {name} came out was changed since, on {on}"
            if kind in ("item.removed", "item.placed") or "to" in x.fields:
                return f"{name}, which it fitted, came out again on {on}"
            return f"work has been recorded on {name}, which it fitted, on {on}"
        if x.label == "WorkOrder":
            return f"job #{node.get('number')}, which it changed, has been worked on since, on {on}"
        if x.label not in ("Task", "WorkPackage"):
            return f"what it recorded was changed since, on {on}"
        if x.again:
            return f"{node.get('name')} was done on {on} too"
        if kind == "schedule.restarted":
            return f"{node.get('name')} was restarted since, on {on}"
        if kind in ("work_order.closed", "task.credited", "item.fitted", "visit.covered") and x.label == "Task":
            return f"{node.get('name')} was done again on {on}"
        return f"when {node.get('name')} is due was changed since, on {on}"

    def _refuse(self, job: dict, ways: list[dict]) -> None:
        """Say what stands in the way, and what to do about it."""
        jobs = sorted({w["work_order"]["number"] for w in ways if w.get("work_order")})
        first = f" Open {_list_of([f'#{n}' for n in jobs])} again first, the latest one before the others, then put this one right." \
            if jobs else ""
        texts = [w["text"] for w in ways]
        more = f"; and {len(texts) - 5} more" if len(texts) > 5 else ""
        raise Invalid(f"#{job['number']}'s close can't be undone: {'; '.join(texts[:5])}{more}.{first} "
                      "The closing notes, and what failed, can still be put right."
                      + (" So can who inspected it, the result and the certificate." if self._legal_tasks(job) else ""))

    # ---- undoing it --------------------------------------------------------------------

    def _undone(self, job: dict, read: CloseRead, reason: str, correcting: bool) -> dict:
        """The event that undoes a close (work_order.reopened), with everything it did put back."""
        live = {id: self.s.node(self.org, id) or {} for id in read.made}
        struck = {word: [id for id in read.made_as(label) if not live[id].get("voided") and not live[id].get("removed")]
                  for label, word in STRUCK.items()}
        gone = set(struck["actions"])
        links = {(type, src, dst) for id in struck["actions"] for type, src, dst in self._links_of(id)}
        links |= {x for x in read.linked if x[1] not in read.made and x[2] not in read.made}
        points: dict[str, str] = {}
        for id in struck["readings"]:
            point = self.s.out(self.org, id, "OF")[0]["id"]
            points[point] = min(live[id]["on"], points.get(point) or live[id]["on"])
        # Readings put in, or put right, since the close may have changed what a counter said on an earlier day.
        points |= {pid: min(day, points.get(pid) or day) for pid, day in read.reread.items()}
        last_done = max((read.was[id].get("last_done") or "" for id in read.changed if read.was[id]["label"] == "Task"), default="")
        # Who inspected it and the result go with the close, whenever they were given.
        said = {job["id"]: {"legal"}} if job.get("legal") else {}
        return {
            "id": job["id"], "on": self.today(), "reason": reason, "correcting": correcting, "was": self._first_version(job, read),
            "back": [[id, {k: read.was[id].get(k) for k in sorted(fields | said.get(id, set()))}] for id, fields in sorted(read.changed.items())
                     if fields and read.was[id]["label"] in BACK and id not in gone],
            "unlink": sorted([*x] for x in links),
            "link": sorted([*x, props] for x, props in read.unlinked.items()
                           if x[1] not in read.made and x[2] not in read.made),
            "struck": struck | {"items": []}, "stock": self._parts_back(job, struck["parts"], live),
            "reread": sorted([pid, day] for pid, day in points.items() if day <= last_done or pid in points and struck["readings"])}

    def _links_of(self, action_id: str) -> Iterable[tuple[str, str, str]]:
        for type in ("FOUND", "ENDS", "STARTS", "ON"):
            for x in self.s.out(self.org, action_id, type):
                yield type, action_id, x["id"]
        for x in self.s.inn(self.org, action_id, "INCLUDES"):
            yield "INCLUDES", x["id"], action_id

    def _parts_back(self, job: dict, parts: list[str], live: dict[str, dict]) -> list[dict]:
        """The parts the close used, back in the stores they came from, on the day they left."""
        return [{"part_id": live[id]["part_id"], "location_id": live[id]["issued_from"], "delta": live[id]["quantity"],
                 "reason": f"not used after all: job #{job['number']}'s close was put right",
                 "on": live[id]["issued_on"], "work_order_id": job["id"],
                 "counted": self._counted_since(live[id]["part_id"], live[id]["issued_from"], live[id]["issued_on"])}
                for id in parts if live[id].get("issued_from")]

    def _nothing_displaced(self, read: CloseRead) -> None:
        """What the close took off is back in place, unless it's been taken out again: refused when it's
        somewhere else by now, or gone."""
        for id in read.changed:
            fitment = self.s.node(self.org, id)
            if read.was[id]["label"] != "Fitment" or not fitment or fitment.get("to") or fitment.get("voided"):
                continue
            item, at = self.s.inn(self.org, id, "IN")[0], self.s.out(self.org, id, "AT")[0]
            if item.get("retired"):
                raise Invalid(f"{item['name']} would be back in {at['name']}, but it has been retired since. If it was never "
                              "taken out, restore it first.")
            others = [f for f in self.s.out(self.org, item["id"], "IN") if f["id"] != id and f.get("to") is None and not f.get("voided")]
            if others:
                where = self.s.out(self.org, others[0]["id"], "AT")[0]["name"]
                raise Invalid(f"{item['name']} would be back in {at['name']}, but it has been in {where} since "
                              f"{_long(others[0]['from'])}. Put that right on the item's page first.")
            there = self.current_fitment(at["id"])
            if there and there["id"] != id:
                raise Invalid(f"{item['name']} would be back in {at['name']}, but {self._item_name(there)} is fitted there now.")

    # ---- the jobs raised since ---------------------------------------------------------

    def _jobs_raised_since(self, job: dict, read: CloseRead) -> list[dict]:
        """The open jobs raised since for the same tasks or package."""
        tasks = {t["id"] for t in self.s.out(self.org, job["id"], "FOR")} | {
            x[2] for x in read.unlinked if x[0] == "FOR" and x[1] == job["id"]}
        packages = {x["id"] for x in self.s.out(self.org, job["id"], "RAISED_FROM")}
        found = []
        for id, had in read.later.items():
            w = self.s.node(self.org, id, "WorkOrder")
            if w and w["status"] in OPEN_STATUSES and (
                    tasks & {t["id"] for t in self.s.out(self.org, id, "FOR")}
                    or packages & {x["id"] for x in self.s.out(self.org, id, "RAISED_FROM")}):
                found.append({"id": id, "number": w["number"], "touched": bool(had - _NOT_WORK or self._job_started(w)
                                                                              or w.get("planned_for"))})
        return found

    def _still_right(self, wo_id: str) -> bool:
        """On a copy where this job was just cancelled: whether one raised now would be for the same day."""
        w = self._get(wo_id, "WorkOrder")
        roots = self.s.out(self.org, wo_id, "RAISED_FROM")
        if roots:
            return self._package_state(self._get(roots[0]["id"], "WorkPackage"))["next_visit"] == w.get("visit_on")
        tasks = self.s.out(self.org, wo_id, "FOR")
        return all(self._task_view(t).get("next_due") == w.get("due") for t in tasks)

    def _drop_raised(self, ids: list[str], why: str) -> None:
        for id in ids:  # raised again on the right day, so no visit is skipped
            self.cancel_work_order(id, why)

    # ---- doing it ----------------------------------------------------------------------

    def _open_again(self, undone: dict) -> None:
        self._emit("work_order.reopened", undone)

    def _close_as(self, job: dict, answers: dict, given: set[str]) -> dict:
        """Close it with the answers put right. ``given``: the ones somebody gave, checked as theirs."""
        self.replacing.add(job["id"])  # a rule on closing was asked about the whole correction
        held = self.correcting
        self.correcting = job["id"]
        try:
            # What it cancelled the first time may not be offered now: only what somebody asks for has to be.
            return self.close_work_order(job["id"], **answers, rehearse=None if "restarts" in given else {})
        finally:
            self.correcting = held
            self.replacing.discard(job["id"])

    def _not_used_now(self, read: CloseRead) -> list[str]:
        """The items the close made that are fitted nowhere now, and have nothing else on record."""
        since = {x.id for x in read.since}
        return [id for id in read.made_as("Item") if id not in since and not (self.s.node(self.org, id) or {}).get("retired")
                and not self._current_fitment_of_item(id)
                and all(f.get("voided") for f in self.s.out(self.org, id, "IN"))]

    def _on_the_record(self, job: dict, reason: str, says: list[str], do: str, args: dict, write, trial=None) -> dict:
        """Ask whoever has to agree to a job being closed (approvals/gate.py), then make the change. ``trial``: the copy
        it was tried on. It's asked for at what the job costs now or would, whichever is more, so putting it right later
        is no smaller a thing to ask."""
        tried = [self, trial] if trial else [self]

        def checked(approval: str | None) -> dict:
            # What it changes in the plan is what the first close did, unless it's given now: then it was looked at.
            held, same = self.let_through, not {"restarts", "count_from_done"} & set(args)
            self.let_through = held or same
            try:
                self.settled |= {"close_job", "skip_visit"}
                for e in trial.s.log.since(0, MAX_REPLAY) if trial else ():
                    _gate.check(self, e["type"], e["payload"])  # all of it, before the first is written
                return write(approval)
            finally:
                self.let_through = held

        return self.decide_one("close_job", {
            "work_order_ids": [job["id"]], "cost": max(m.cost_for_everyone(job["id"]) for m in tried),
            "private_labour": self.private_labour(job["id"]), "job_type": job.get("type"), "says": [*says, f"Why: {reason}"]},
            {"do": do, "args": {"work_order_id": job["id"], "reason": reason, **args}}, job["id"], checked)

    def reopen_work_order(self, work_order_id: str, reason: str) -> dict:
        """Open a job that was closed by mistake: everything its close did is undone, and it's open again as it was
        before. Its first close stays in its history. Refused, saying what stands in the way, when something recorded
        since rests on it."""
        self._need_work_management()
        reason = _text(reason, "reason", required=True)
        return self._put_right(lambda: self._to_reopen(self._closed_job(work_order_id), reason))

    def _put_right(self, work_out: Callable[[], Callable[[], dict]]) -> dict:
        """Worked out with nothing locked, and again if somebody records something meanwhile (long_work.py): from where
        the log had been read to, so the last try can keep everybody else waiting for the moment it takes."""
        with self._reading_kept():
            return when_settled(self, work_out, lambda do: do(), hold_last=True)

    def _to_reopen(self, job: dict, reason: str) -> Callable[[], dict]:
        """A job opened again, tried on a copy: what does it."""
        read = self.close_read(job)
        ways = self._in_the_way(job, read)
        if ways:
            self._refuse(job, ways)
        undone, raised = self._undone(job, read, reason, False), self._jobs_raised_since(job, read)
        copy = self._copies()[1]
        copy._open_again(undone)
        copy._nothing_displaced(read)
        undone["struck"]["items"] = unused = copy._not_used_now(read)
        drop = [x for x in raised if not x["touched"]]

        def write(_approval: str | None) -> dict:
            self._open_again(undone)
            self._drop_raised([x["id"] for x in drop], f"Job #{job['number']} was opened again, so this isn't due yet")
            return self.work_order(job["id"]) | {"reopened": self._followed(drop, [x for x in raised if x["touched"]], unused)}

        return lambda: self._on_the_record(job, reason, [
            f"Open job #{job['number']} “{job['title']}” again: it was closed {_long(job['closed'])}"],
            "work_orders.reopen", {}, write, copy)

    def _followed(self, cancelled: list[dict], left: list[dict], unused: list[str]) -> dict:
        """What else changed with it, for the answer."""
        return {"cancelled": [{k: x[k] for k in ("id", "number")} for x in cancelled],
                "left": [{k: x[k] for k in ("id", "number")} for x in left],
                "items_retired": [{"id": id, "name": (self.s.node(self.org, id) or {}).get("name", "")} for id in unused]}

    def correct_close(self, work_order_id: str, reason: str, on=None, actions=None, notes=None, readings=None,
                      not_done=None, restarts=None, count_from_done=None, legal=None) -> dict:
        """Put a closed job's close right: the day it was done, what was done, its closing notes. Give only what was
        wrong, as close_work_order takes it: the rest stays as it was. The job is opened and closed again in one step,
        so what was fitted, last done, readings, restarts, visits, parts and lives all follow. The first version stays
        in its history. Refused, saying what stands in the way, when something recorded since rests on it; nothing rests
        on the notes or on who inspected work required by law and its result (``legal``: each task given is that task's
        whole answer, the others stay)."""
        self._need_work_management()
        reason = _text(reason, "reason", required=True)
        given = {k: v for k, v in zip(PARTS, (on, actions, notes, readings, not_done, restarts, count_from_done, legal)) if v is not None}
        if "on" in given:
            given["on"] = _day(on, "day it was done", self.today())
            if given["on"] > max(self.today(), self.latest_day()):
                raise Invalid("The day it was done can't be in the future.")
        if "notes" in given:
            given["notes"] = _text(notes, "notes")
        return self._put_right(lambda: self._to_correct(self._closed_job(work_order_id), reason, given))

    def _to_correct(self, job: dict, reason: str, given: dict) -> Callable[[], dict]:
        """A close put right, tried on a copy: what does it. ``given``: what somebody said was wrong."""
        said = dict(given)
        if "legal" in given:
            given = {**given, "legal": self._legal_put_right(job, given)}
        if given and set(given) <= {"on", *ONLY_SAID} and given.get("on", job["closed"]) == job["closed"]:
            return self._reword(job, reason, given, said)
        read = self.close_read(job)
        was = self._answers(job, read)
        wrong = {k: v for k, v in given.items() if _plain(v) != _plain(was[k])}
        if not wrong:
            raise Invalid(f"#{job['number']} says that already: change the day, what was done, or the closing notes.")
        if set(wrong) <= ONLY_SAID:
            return self._reword(job, reason, wrong, {k: said[k] for k in wrong})
        ways = self._in_the_way(job, read)
        if ways:
            self._refuse(job, ways)
        answers = {**was, **wrong}
        left_undone = {x if isinstance(x, str) else x.get("task_id") for x in answers["not_done"] if isinstance(x, (str, dict))}
        if "legal" not in wrong:  # a line that turns out not to have been done takes what was said of it along
            answers["legal"] = [x for x in was["legal"] if x["task_id"] not in left_undone]
        undone, raised = self._undone(job, read, reason, True), self._jobs_raised_since(job, read)
        copy = self._copies()[1]
        copy._open_again(undone)
        copy._close_as(job, answers, set(wrong))
        copy._nothing_displaced(read)
        undone["struck"]["items"] = unused = copy._not_used_now(read)
        differs = put_right(undone["was"], copy.close_said(copy._get(job["id"], "WorkOrder")))
        moved = []
        for x in raised:  # cancelled there, so whether one raised now would be the same can be seen
            copy._drop_raised([x["id"]], "")
            if not copy._still_right(x["id"]):
                moved.append(x)
        drop = [x for x in moved if not x["touched"]]

        def write(_approval: str | None) -> dict:
            self._open_again(undone)
            self._close_as(job, answers, set(wrong))
            self._drop_raised([x["id"] for x in drop], f"Raised from a date that was put right on job #{job['number']}")
            return self.work_order(job["id"]) | {"corrected": {"words": differs} | self._followed(
                drop, [x for x in moved if x["touched"]], unused)}

        return lambda: self._on_the_record(job, reason, [
            f"Correct the close of job #{job['number']} “{job['title']}”: {'; '.join(differs)}"],
            "work_orders.correct_close", said, write, copy)

    def _reword(self, job: dict, reason: str, given: dict, said: dict) -> Callable[[], dict]:
        """Only what was said is wrong (ONLY_SAID): nothing rests on it. ``said``: the same as it was given."""
        was, notes = self._first_version(job, None), given.get("notes", job.get("close_notes") or "")
        legal = {x["task_id"]: {k: x[k] for k in LEGAL_FIELDS if x.get(k)} for x in given["legal"]} if "legal" in given else None
        now = {**was, "notes": notes} | ({"legal": self.legal_said({**job, "legal": legal})} if legal is not None else {})
        same = notes == was["notes"] and not legal_put_right(was.get("legal") or [], now.get("legal") or [])
        differs = [] if same else put_right(was, now)
        if not differs:
            raise Invalid(f"#{job['number']} says that already: change the day, what was done, or the closing notes.")

        def write(_approval: str | None) -> dict:
            self._emit("work_order.close_reworded", {
                "id": job["id"], "notes": notes, "reason": reason, "on": self.today(), "was": was,
                **({"legal": legal} if legal is not None else {})})
            return self.work_order(job["id"]) | {"corrected": {"words": differs, **self._followed([], [], [])}}

        words = f"Correct the close of job #{job['number']} “{job['title']}”: {'; '.join(differs)}" if legal is not None \
            else f"Change the closing notes of job #{job['number']} “{job['title']}”"
        return lambda: self._on_the_record(job, reason, [words], "work_orders.correct_close", said, write)

    @staticmethod
    def _legal_as_said(held: dict | None) -> list[dict]:
        return [{"task_id": tid, **a} for tid, a in sorted((held or {}).items()) if a]

    def _legal_put_right(self, job: dict, given: dict) -> list[dict]:
        """Every answer about work required by law as it should have been: those given now, and the rest as they were."""
        held = {tid: a for tid, a in (job.get("legal") or {}).items() if a}
        # A line it's now said to have done, or a task it did as well, can have one too.
        also = [self.s.node(self.org, x["id"], "Task") for x in job.get("credited") or []] + (
            [self.s.node(self.org, x["task_id"], "Task") for x in job.get("released") or []] if "not_done" in given else [])
        now = self._legal_answers(job, given["legal"], given.get("on") or job["closed"], self._legal_tasks(
            job, [t for t in also if t] + self._did_too(given.get("restarts")), held))
        return self._legal_as_said({**held, **{tid: {k: v for k, v in a.items() if v} for tid, a in now.items()}})

    # ---- before it's done --------------------------------------------------------------

    def close_answers(self, work_order_id: str) -> dict:
        """What a closed job was closed with, for the form that puts it right: ``{can, in_the_way: [{text, work_order?}],
        answers, said, names: {id: name}}``. ``can`` false: only its closing notes can be."""
        job = self._closed_job(work_order_id)
        read = self.close_read(job)
        ways = self._in_the_way(job, read)
        answers = self._answers(job, read)
        return {"can": not ways, "in_the_way": ways, "answers": answers, "said": self.close_said(job),
                "names": {id: node.get("name") or node.get("text") for a in answers["actions"]
                          for id in (a.get(k) for k in ("item_id", "part_id", "from_location_id", "position_id", "failure_mode_id"))
                          if id and (node := self.s.node(self.org, id))}}


def _list_of(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
