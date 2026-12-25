"""Work required by law: who inspected it, the result and the certificate, said as its job is closed (Dec 2026).

A task that a law, a regulation or a standard requires (its ``source``: working_days.py) has to be shown to have been
done: by whom, with what result, and with what proof. Closing its job asks. None of it is needed to close: a device or
a script that knows nothing of it closes as it always did, and what's missing is said on the job and on the list of
legal work (legal_work.py) until somebody gives it.

It's kept on the job, by task, so a job opened again takes its results with it (close_corrections.py). A failed one
moves the next date as any work done does: it was done. The list says "Failed" until something later passes.

* ``work_order.legal_answered {id, on, answers: [{task_id, who?, result?, number?, expires?}]}``: what was said of the
  tasks a job did. ``who``: whoever inspected or did it, as written; ``result``: one of :data:`RESULTS`; ``number``:
  the certificate's or the report's; ``expires``: the day the certificate runs out. Written with the close, or later
  for what was left out then. It only fills in what hasn't been said: changing it is putting the close right.
* ``legal`` on ``work_order.close_reworded``: {task_id: answer}, all of them as they should have been.

A job can say it for a task of its own that was done, one it did as well, and one that failed on the job it was
raised from: inspected again once the fault was put right.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _dicts, _text
from backend.maintenance.core.measurements import _subject
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.store import GraphStore
from backend.maintenance.working_days import LAW

#: What an inspection came to, and how it's written.
RESULTS = {"passed": "Passed", "conditions": "Passed with conditions", "failed": "Failed"}
FAILED = "failed"
FIELDS = ("who", "result", "number", "expires")
_WHAT = {"who": "who inspected it", "result": "the result", "number": "the certificate or report number",
         "expires": "the day the certificate runs out"}


def _legal_answered(s: GraphStore, org: str, p: dict) -> None:
    held = dict((s.node(org, p["id"]) or {}).get("legal") or {})
    for a in p["answers"]:
        said = {k: a[k] for k in FIELDS if a.get(k)}
        held[a["task_id"]] = {**said, **(held.get(a["task_id"]) or {})}  # two people at once: the first stands
    s.patch_node(org, p["id"], {"legal": held})


PROJECTORS = {"work_order.legal_answered": _legal_answered}


# ---- in words --------------------------------------------------------------------------

def _long(day: str) -> str:
    return date_text(day, "exact") or day


def said_in_words(x: dict, name: str = "") -> str:
    """One answer in a line: "Annual inspection: passed, by Harbour Cranes, certificate C-104, runs out on 3 Mar 2027"."""
    said = [RESULTS[x["result"]].lower() if x.get("result") else "", f"by {x['who']}" if x.get("who") else "",
            f"certificate {x['number']}" if x.get("number") else "",
            f"runs out on {_long(x['expires'])}" if x.get("expires") else ""]
    text = ", ".join(filter(None, said)) or "nothing said"
    return f"{name}: {text}" if name else text


def put_right(was: list[dict], now: list[dict]) -> list[str]:
    """What's different between two versions of what was said, in short lines."""
    before, after = ({x["task_id"]: x for x in rows} for rows in (was, now))
    out = []
    for task_id in dict.fromkeys([*after, *before]):
        old, new = before.get(task_id) or {}, after.get(task_id) or {}
        which = f"{new.get('name') or old.get('name')}: " if len({*before, *after}) > 1 else ""
        for key, words in (("result", "the result was"), ("who", "it was inspected by"),
                           ("number", "the certificate is"), ("expires", "the certificate runs out on")):
            a, b = _shown(key, old.get(key)), _shown(key, new.get(key))
            if a != b:
                out.append(f"{which}{words} {b}{f', not {a}' if a else ''}" if b else f"{which}{_WHAT[key]} was taken out")
    return out


def _shown(key: str, value: str | None) -> str:
    return "" if not value else RESULTS[value].lower() if key == "result" else _long(value) if key == "expires" else value


def export_rows(r) -> Iterator[dict]:
    """The workspace's export: a row for each task a closed job answered for."""
    laws = {t["id"]: t.get("reference") or "" for t in r.nodes("Task")}
    for w in r.nodes("WorkOrder"):
        for task_id, said in (w.get("legal") or {}).items():
            if said and w["status"] == "closed":
                yield {"work_order_id": w["id"], "number": w["number"], "task_id": task_id, "task": r.name(task_id),
                       "law": laws.get(task_id), "on": w["closed"], "who": said.get("who"),
                       "result": RESULTS.get(said.get("result") or ""), "certificate": said.get("number"),
                       "expires": said.get("expires")}


class LegalResultOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what a job says of the work a law requires."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- which tasks a job answers for -------------------------------------------------

    def by_law(self, wo: dict) -> bool:
        """Whether a job does a task required by law."""
        return any(t.get("source") == LAW for t in self.s.out(self.org, wo["id"], "FOR"))

    def _legal_tasks(self, wo: dict, also: list[dict] | None = None, held=()) -> dict[str, dict]:
        """{task id: {task, again}} of the tasks a job may say a result for. ``also``: the ones it's closing as done
        too (left out: those it was closed with). ``again``: it failed on the job this one was raised from. ``held``:
        ids already answered for, which stay whatever the task has been changed to since."""
        too = also if also is not None else [
            t for x in wo.get("credited") or [] if (t := self.s.node(self.org, x["id"], "Task"))]
        out = {t["id"]: {"task": t, "again": False} for t in [*self.s.out(self.org, wo["id"], "FOR"), *too]
               if t.get("source") == LAW or t["id"] in held}
        for source in self.s.out(self.org, wo["id"], "FOLLOWS_UP"):
            for task_id, said in (source.get("legal") or {}).items():
                task = self.s.node(self.org, task_id, "Task")
                if said.get("result") == FAILED and task and (task_id in held or (
                        task.get("source") == LAW and not task.get("retired"))):
                    out.setdefault(task_id, {"task": task, "again": True})
        return out

    # ---- what's given, checked ---------------------------------------------------------

    def _legal_answers(self, wo: dict, given, day: str, can: dict[str, dict], released=()) -> dict[str, dict]:
        """What was said, checked: {task_id: {who, result, number, expires}}, a field left out or blank as None.
        ``day``: when the work was done."""
        out: dict[str, dict] = {}
        for x in _dicts(given or (), "legal answers"):
            unknown = sorted(set(x) - {"task_id", *FIELDS})
            if unknown:
                raise Invalid(f"What's said of work required by law is {{task_id, {', '.join(FIELDS)}}}, not {unknown[0]}.")
            task_id = str(x.get("task_id") or (next(iter(can)) if len(can) == 1 else ""))
            if not task_id:
                raise Invalid("Say which task each result is for (task_id): this job does more than one that's required by "
                              "law." if can else "No task on this job is required by law, so there's no result to give.")
            name = (self.s.node(self.org, task_id, "Task") or {}).get("name") or task_id
            if task_id in released:
                raise Invalid(f"{name} is given as not done, so it has no result.")
            if task_id not in can:
                raise Invalid(f"{name} isn't a task required by law that this job did.",
                              agent="maintenance get.work_order lists them: legal[].task_id.")
            if task_id in out:
                raise Invalid(f"{name} is given twice.")
            result = x.get("result") or None
            if result is not None and result not in RESULTS:
                raise Invalid("The result is passed, conditions (passed with conditions) or failed.")
            expires = _day(x["expires"], "day the certificate runs out") if x.get("expires") else None
            if expires and expires < day:
                raise Invalid(f"The certificate would run out on {_long(expires)}, before the work was done ({_long(day)}). "
                              "Check the two days.")
            out[task_id] = {"who": _text(x.get("who"), "name of who inspected it") or None, "result": result,
                            "number": _text(x.get("number"), "certificate or report number") or None, "expires": expires}
        return out

    def _say_legal(self, wo: dict, said: dict[str, dict], day: str) -> None:
        answers = [{"task_id": tid, **{k: v for k, v in a.items() if v}} for tid, a in said.items() if any(a.values())]
        if answers:
            self._emit("work_order.legal_answered", {"id": wo["id"], "on": day, "answers": answers})

    def _legal_says(self, said: dict[str, dict]) -> list[str]:
        """The same in words, for whoever is asked to approve it."""
        return [said_in_words(a, (self.s.node(self.org, tid) or {}).get("name") or "") for tid, a in said.items() if any(a.values())]

    # ---- after the close ---------------------------------------------------------------

    def add_legal_result(self, work_order_id: str, legal) -> dict:
        """Say what a closed job left out about work required by law: who inspected it, the result, the certificate's
        number or the day it runs out. Only what's still blank: anything already said is put right with correct_close,
        which asks why."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        number = f"#{wo['number']}"
        if wo["status"] in OPEN_STATUSES:
            raise Invalid(f"{number} is still open: give the result as you close it.")
        if wo["status"] != "closed":
            raise Invalid(f"{number} was cancelled, so there's no result to give.")
        held = wo.get("legal") or {}
        new: dict[str, dict] = {}
        for task_id, a in self._legal_answers(wo, legal, wo["closed"], self._legal_tasks(wo)).items():
            was = held.get(task_id) or {}
            for k, v in a.items():
                if v and was.get(k) and v != was[k]:
                    raise Invalid(f"{number} already says {_WHAT[k]}: {_shown(k, was[k])}. To change it, correct the close "
                                  "and say why.")
            new[task_id] = {k: v for k, v in a.items() if v and not was.get(k)}
        if not any(new.values()):
            raise Invalid("Give who inspected it, the result, the certificate's number or the day it runs out." if not any(
                any(x.get(k) for k in FIELDS) for x in legal or ()) else f"{number} says that already.")

        def write(_approval: str | None) -> dict:
            self._say_legal(wo, new, self.today())
            return self.work_order(wo["id"])

        # A rule on closing is about what a close says, whenever that's given.
        return self.decide_one("close_job", {
            "work_order_ids": [wo["id"]], "cost": self.cost_for_everyone(wo["id"]), "private_labour": self.private_labour(wo["id"]),
            "job_type": wo.get("type"), "says": [f"Add to the close of job {number} “{wo['title']}”", *self._legal_says(new)]},
            {"do": "work_orders.legal_result", "args": {"work_order_id": wo["id"], "legal": list(legal)}}, wo["id"], write)

    # ---- for a job's page --------------------------------------------------------------

    def legal_said(self, wo: dict) -> list[dict]:
        """What a job says of each task, for its close in words: [{task_id, name, who?, result?, number?, expires?}]."""
        return [{"task_id": tid, "name": (self.s.node(self.org, tid) or {}).get("name") or "", **said}
                for tid, said in (wo.get("legal") or {}).items() if said]

    def _legal_view(self, wo: dict, documents: list[dict]) -> dict:
        """``legal`` of a job that does work required by law ({} for one that doesn't): a row a task, ``{task_id, name,
        law, on: {kind, id, name}, again, who, result, number, expires, expired, missing: [who, result, proof]}``.
        Open: what closing it asks. ``law``: which one, as written on the task. Proof is a file or link on the job, or
        the certificate's number."""
        if wo["status"] == "cancelled":
            return {}
        can, held, closed = self._legal_tasks(wo), wo.get("legal") or {}, wo["status"] == "closed"
        for tid in held:  # what was said stays, whatever the task has been changed to since
            if tid not in can and (task := self.s.node(self.org, tid, "Task")):
                can[tid] = {"task": task, "again": False}
        rows = []
        for tid, x in can.items():
            said, task = held.get(tid) or {}, x["task"]
            if closed and x["again"] and not said:
                continue  # it could have been inspected again here, and wasn't
            missing = [k for k in ("who", "result") if not said.get(k)] + (
                [] if said.get("number") or documents else ["proof"]) if closed else []
            rows.append({"task_id": tid, "name": task["name"], "law": task.get("reference") or "",
                         "on": self._subject_brief(_subject(self.s, self.org, task)), "again": x["again"],
                         **{k: said.get(k) for k in FIELDS},
                         "expired": bool(said.get("expires") and said["expires"] < self.today()), "missing": missing})
        return {"legal": rows} if rows else {}
