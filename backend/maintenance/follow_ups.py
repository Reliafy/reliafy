"""The repair job a closed work order's finding still needs, raised once (Dec 2026).

A closed work order may have found something failed, degraded or wrong that nobody fixed on it. Each such
finding (``follow_ups`` on the work order's read, each with its ``key``) can have a corrective work order
raised for it. One new event ties the two together (older logs replay unchanged):

* ``work_order.follow_up_raised {id, key, work_order_id, replaces, on}``: for the finding ``key`` of the
  closed work order ``id``, the repair job ``work_order_id``. ``replaces``: the repair job this finding had
  before (cancelled since, or never opened), or null.

It's written just before the repair job's own ``work_order.opened``, and claims the finding: the projector
takes it only while the finding still has the job ``replaces`` names. The log is applied in one order by
every server process, so when two people raise the same finding at once, on one server or two, the first
event in the log has it everywhere, and only its job is opened; the other person gets that job back.

A repair job raised before this event has no link: its finding is offered again, as it was then.
"""

from __future__ import annotations

import time

from backend.maintenance.checklist_answers import line_findings
from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Changed, Invalid
from backend.maintenance.core.helpers import shortened
from backend.maintenance.core.limits import LONG_TEXT
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.legal_results import FAILED
from backend.maintenance.store import GraphStore

#: What an inspection found, in words. Anything else marked on a visit's line is "a problem".
FOUND = {"found_failed": "found failed", "degraded": "found degraded"}
FIXES = ("replace", "repair")
#: How long to wait for a repair job another server has claimed the finding for and is about to open.
OPENING_WAIT = 3.0


class _Taken(Exception):
    """Somebody else's repair job has the finding: this one isn't opened."""


def _follow_up_raised(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    held = wo.get("follow_ups") or {}
    if (held.get(p["key"]) or {}).get("work_order_id") != p["replaces"]:
        return  # another repair job got there first
    s.patch_node(org, p["id"], {
        "follow_ups": {**held, p["key"]: {"work_order_id": p["work_order_id"], "on": p["on"]}}})
    # The repair job opens in the next event: until then this edge has no node at its near end.
    s.put_edge(org, "FOLLOWS_UP", p["work_order_id"], p["id"])


PROJECTORS = {"work_order.follow_up_raised": _follow_up_raised}


def findings(wo: dict) -> list[dict]:
    """A closed work order's findings that nobody fixed on it, from its read, each with the corrective
    work order it needs (``title``, ``notes``):

    * each line of a package's work order marked as a problem (found failed, degraded, or something
      else), unless the line's own answer or an action given at the close replaced or repaired it;
    * each inspection that found something failed or degraded, at a position where nothing was replaced
      or repaired on the same work order (one a position);
    * each checklist line that failed, or whose number was outside its limits (checklist_answers.py), at a
      position nothing was done at. These are there while the job is still open too;
    * each task required by law whose result was that it failed (legal_results.py), whatever was done here: the
      repair job is where it can be inspected again."""
    on = next(({"kind": k, **{x: wo[k].get(x) for x in ("id", "name")}} for k in ("position", "item", "location")
               if wo.get(k)), None)
    if wo.get("status") in OPEN_STATUSES:
        return line_findings(wo, set(), f"Raised from work order #{wo['number']}", on)
    if wo.get("status") != "closed":
        return []
    own = (wo.get("position") or {}).get("id")

    def at(action: dict) -> str | None:
        return (action.get("position") or {}).get("id") or own

    actions = list(wo.get("actions") or [])
    problems = [line for line in wo.get("lines") or [] if line.get("state") == "problem" and line.get("finding")]
    # Closing records each problem as an action too: leave the actions the person gave at the close. An
    # action where nothing was fitted doesn't say where it was, so it's matched by what it says.
    for line in problems:
        said = line["finding"]
        same = [a for a in actions if (a["kind"], a.get("finding") or None, a.get("notes") or "")
                == (said.get("kind"), said.get("finding") or None, said.get("notes") or "")
                and (a.get("position") or {}).get("id") in (line.get("position_id"), None)]
        if same:
            actions.remove(next((a for a in same if a.get("position")), same[0]))
    fixed = {at(a) for a in actions if a["kind"] in FIXES}
    source = f"Raised from work order #{wo['number']}, closed {date_text(wo.get('closed'), 'exact') or ''}"
    out: list[dict] = []
    seen: set = set()
    for line in problems:
        said, subject, pid = line["finding"], line.get("subject"), line.get("position_id")
        if said.get("kind") in FIXES or not subject or pid in fixed:
            continue
        found = said["finding"] if said.get("kind") == "inspect" and said.get("finding") in FOUND else "problem"
        notes = said.get("notes") or ""
        mode = said.get("failure_mode_text") or next(
            (a["failure_mode"]["text"] for a in wo.get("actions") or []
             if a.get("failure_mode") and a["failure_mode"]["id"] == said.get("failure_mode_id")), "")
        seen.add(pid)
        out.append(_finding(f"line:{line['task_id']}", subject, found, notes, mode or notes or line["name"], source,
                            line["name"]))
    for a in actions:
        pid = at(a)
        if a["kind"] != "inspect" or a.get("finding") not in FOUND or not pid or pid in fixed or pid in seen:
            continue
        seen.add(pid)
        where = a.get("position") or wo["position"]
        mode = (a.get("failure_mode") or {}).get("text")
        out.append(_finding(pid, {"kind": "position", "id": pid, "name": where.get("name") or ""}, a["finding"],
                            a.get("notes") or "", mode or FOUND[a["finding"]], source))
    for x in wo.get("legal") or []:
        if x["result"] != FAILED or not x["on"] or x["on"]["id"] in seen:
            continue
        name = x["on"]["name"]
        out.append({"key": f"legal:{x['task_id']}", "finding": "failed", "subject": x["on"], "line": x["name"], "notes": "",
                    "job": {"title": shortened(f"Fix {name}: failed “{x['name']}”")[0],
                            "notes": shortened(f"{source}: failed “{x['name']}”, which is required by law. Inspected again "
                                               "once it's fixed? Give the result as you close this job.", LONG_TEXT)[0]}})
    return out + line_findings(wo, fixed, source, on)


def _finding(key: str, subject: dict, found: str, notes: str, what: str, source: str, line: str | None = None) -> dict:
    said = f"{source}: {FOUND.get(found, 'a problem')}{f' on “{line}”' if line else ''}. {notes}".rstrip()
    name = subject.get("name")
    return {"key": key, "finding": found, "subject": subject, "line": line, "notes": notes,
            "job": {"title": shortened(f"Fix {name}: {what}" if name else f"Fix {what}")[0],
                    "notes": shortened(said, LONG_TEXT)[0]}}


class FollowUpOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: repair jobs from a closed job's findings."""

    def _follow_up_view(self, wo: dict) -> dict:
        """For a work order's read (``wo``, as built so far): ``follow_ups``, each finding that needs a
        repair job with the one raised for it (``work_order``; None: none, or it was cancelled), and
        ``raised_from``, the work order whose finding this one is the repair job for."""
        node = self.s.node(self.org, wo["id"], "WorkOrder") or {}
        source = self.s.out(self.org, wo["id"], "FOLLOWS_UP")
        rows = []
        for f in findings(wo):
            job = self._repair_job(node, f["key"])[1]
            live = job is not None and job["status"] != "cancelled"
            rows.append({**f, "work_order": {k: job[k] for k in ("id", "number", "title", "status")} if live else None})
        # A checklist line keeps the repair job raised for it, whatever it's answered with after.
        raised = {}
        for c in wo.get("checklist") or []:
            job = self._repair_job(node, f"check:{c['key']}")[1] if c.get("key") else None
            if job is not None and job["status"] != "cancelled":
                raised[c["key"]] = {k: job[k] for k in ("id", "number", "title", "status")}
        lines = {"checklist": [{**c, "work_order": raised[c["key"]]} if c.get("key") in raised else c
                               for c in wo["checklist"]]} if raised else {}
        return {**lines, "follow_ups": rows,
                "raised_from": {k: source[0][k] for k in ("id", "number", "title")} if source else None}

    def _repair_job(self, closed: dict, key: str) -> tuple[str | None, dict | None]:
        """The repair job a finding was last claimed for: its id, and the job (None: not opened)."""
        held = ((closed.get("follow_ups") or {}).get(key) or {}).get("work_order_id")
        return held, self.s.node(self.org, held, "WorkOrder") if held else None

    def raise_follow_up(self, work_order_id: str, key) -> dict:
        """Raise the corrective work order one finding of a closed work order still needs, or a checklist line
        that failed on one still open (``key``: one of its read's ``follow_ups``), linked both ways. A finding has one repair job: asked again, or by two
        people at once, the first is given back, with ``already_raised`` true and a ``message`` saying so.
        One that was cancelled doesn't count. Returns the repair job."""
        self._need_work_management()
        closed = self.work_order(work_order_id)
        found = next((f for f in closed["follow_ups"] if f["key"] == key), None)
        if closed["status"] != "closed" and found is None:
            raise Invalid("A repair job is raised from a closed work order's findings. Close this one first, with "
                          "what was found." if closed["status"] != "cancelled" else
                          "This work order was cancelled, so it has no findings to raise a repair job for.")
        if found is None:
            raise Invalid("That isn't one of this work order's findings that still needs work. Reload the page to see "
                          "them.", agent="key is one of follow_ups[].key on maintenance get.work_order.")
        give_up = time.monotonic() + OPENING_WAIT
        beaten = 0
        while beaten < 3:
            with self.s.exclusive():  # one at a time in this process; the claim settles it between processes
                self._memo.clear()  # anything read before the wait may be out of date
                held, job = self._repair_job(self._get(work_order_id, "WorkOrder"), found["key"])
                if job is not None and job["status"] != "cancelled":
                    return {**self.work_order(job["id"]), "already_raised": True,
                            "message": f"#{job['number']} was already raised for this, so no second job was made."}
                # Claimed but not open yet: another server may be opening it now. Give it a moment.
                if held is None or job is not None or time.monotonic() >= give_up:
                    try:
                        return {**self._open_repair_job(work_order_id, found, held), "already_raised": False,
                                "message": ""}
                    except _Taken:
                        beaten += 1
                        give_up = time.monotonic() + OPENING_WAIT
            time.sleep(0.05)
        raise Changed("Other people are raising this repair job too. Reload the page to see it.")

    def _open_repair_job(self, closed_id: str, found: dict, replaces: str | None) -> dict:
        """Open the finding's repair job, once its claim on the finding is in the log and stands."""
        def claim(job_id: str) -> None:
            self._emit("work_order.follow_up_raised", {"id": closed_id, "key": found["key"], "work_order_id": job_id,
                                                       "replaces": replaces, "on": self.today()})
            if self._repair_job(self._get(closed_id, "WorkOrder"), found["key"])[0] != job_id:
                raise _Taken

        on = {f"{found['subject']['kind']}_id": found["subject"]["id"]}
        return self.open_work_order(on.pop("position_id", None), found["job"]["title"], type="corrective",
                                    notes=found["job"]["notes"], claim=claim, **on)
