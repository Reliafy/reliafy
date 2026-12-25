"""The maintenance plan of one asset or place: who owns it, when it's reviewed, and its versions.

A plan (node ``Plan``, ``PLAN_FOR`` a position or a location) covers every task and package on what it's
for and everything below. It holds none of them: they're read from the asset, so there's only ever one
answer to "what's the plan". An asset with tasks and no plan record works exactly as it did.

**One plan covers each thing.** A part inside with a plan of its own is left out of the plan above it, and
an asset's own plan comes before its place's.

**Versions.** Issuing a draft for the plan (plan_drafts.py), or marking it as it stands, gives the plan its
next number, with the date, who and a note (``plan.issued``). What a comparison shows is kept with the
version when it's made, so two versions are compared by reading them and never by replaying the log: a
summary (each task's and package's name, timing, hours and cost, with a fingerprint of its instructions,
steps and needs), and the words behind those fingerprints. Words are kept once, however many versions they
stay the same in (node ``PlanWords``): each version adds only what no earlier one had.

A version is also a place in the log. One whose summary or words weren't kept (made in an earlier shape,
or too large to keep) is worked out again from the events up to it, when there are few enough of them
(MAX_REPLAY) to do that while somebody waits; past that the comparison says it can't.

New events (older logs replay unchanged): ``plan.created``, ``plan.updated``, ``plan.retired``,
``plan.issued``.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

from backend.maintenance import how_often, plan_year
from backend.maintenance import task_season as _task_season
from backend.maintenance.checklist_answers import steps_text
from backend.maintenance.long_work import when_settled
from backend.maintenance.store import GraphStore, new_id
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _day, _text
from backend.maintenance.core.measurements import _on_event_only, _subject

REVIEW_UNITS = ("months", "years")
MAX_PLANS = 5000
#: The summary's shape. One stored in an earlier shape is worked out again from the log.
SUMMARY = 1
#: Past this many tasks a version keeps its totals only.
MAX_SUMMARY_TASKS = 3000
#: The new words one version may add, as bytes of JSON (they're part of one record in the log).
MAX_WORDS_BYTES = 4_000_000
#: The longest history a version is worked out again from (a few seconds' work).
MAX_REPLAY = 25_000
NEXT_VISITS = 12
#: The fields that say how often a task or a package is done, by the record's label.
OFTEN = {"Task": ("interval", "unit", "also_interval", "also_unit", "rule", "season", "excluding", "trigger"),
         "WorkPackage": ("every", "unit", "timing", "pattern")}
MAX_PARTS = 2000

# ---- the projectors ------------------------------------------------------------------


def _created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Plan", {
        "name": p["name"], "owner": p.get("owner") or "", "reason": p.get("reason") or "",
        "review_every": p.get("review_every"), "review_unit": p.get("review_unit"),
        "next_review": p.get("next_review"), "last_review": None, "version": 0, "issued_on": None,
        "created": p["on"], "by": p.get("by"), "by_name": p.get("by_name") or "", "retired": False})
    s.put_edge(org, "PLAN_FOR", p["id"], p["subject"]["id"])


def _updated(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {**p["changes"], "updated_on": p["on"], "updated_by": p.get("by")})


def _retired(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"retired": True, "retired_on": p["on"], "retired_reason": p.get("reason") or ""})


def _version_id(plan_id: str, version: int) -> str:
    return f"{plan_id}-v{version}"


def _words_id(plan_id: str, print: str) -> str:
    return f"{plan_id}-w-{print}"


def _issued(s: GraphStore, org: str, p: dict) -> None:
    nid = _version_id(p["id"], p["version"])
    if s.node(org, nid) is not None:
        return  # marked twice at the same moment: the first in the log counts
    for key, said in (p.get("words") or {}).items():
        s.put_node(org, _words_id(p["id"], key), "PlanWords", {"plan_id": p["id"], "said": said})
    s.put_node(org, nid, "PlanVersion", {
        "plan_id": p["id"], "version": p["version"], "on": p["on"], "by": p.get("by"),
        "by_name": p.get("by_name") or "", "note": p.get("note") or "",
        "draft": p.get("draft"), "summary": p.get("summary")})
    s.put_edge(org, "VERSION_OF", nid, p["id"])
    s.patch_node(org, p["id"], {"version": p["version"], "issued_on": p["on"]})


PROJECTORS = {"plan.created": _created, "plan.updated": _updated, "plan.retired": _retired, "plan.issued": _issued}

# ---- a version's summary --------------------------------------------------------------------

#: What two versions are compared by, in the order they're shown.
TASK_FIELDS = ("name", "on", "every", "counts_from", "package", "kind", "source", "reference", "trade", "hours", "cost")
PACKAGE_FIELDS = ("name", "every", "window", "trade", "status", "tasks")
#: Long ones, and each with nothing in it: a summary has their fingerprints, and the words are kept apart.
WORDING: dict = {"instructions": "", "steps": [], "needs": {}}


def _print(value) -> str | None:
    if value in (None, "", [], {}):
        return None
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:12]


def _compared(was: list[dict], now: list[dict], fields, prints=()) -> dict:
    """What's in one list and not the other, and what differs in both."""
    a, b = {x["id"]: x for x in was}, {x["id"]: x for x in now}
    changed = []
    for rid in a.keys() & b.keys():
        x, y = a[rid], b[rid]
        rows = [{"field": f, "was": x.get(f), "now": y.get(f)} for f in fields if x.get(f) != y.get(f)]
        rows += [{"field": f, "wording": True} for f in prints
                 if (x.get("prints") or {}).get(f) != (y.get("prints") or {}).get(f)]
        if rows:
            changed.append({"id": rid, "name": y["name"], "on": y.get("on"), "fields": rows})

    def tidy(rows):
        return sorted(({k: v for k, v in r.items() if k not in ("prints", "texts")} for r in rows),
                      key=lambda r: (str(r["name"]).lower(), r["id"]))

    return {"added": tidy(b[r] for r in b.keys() - a.keys()), "removed": tidy(a[r] for r in a.keys() - b.keys()),
            "changed": tidy(changed)}


class _LogUpTo:
    """A workspace's own events up to a version, numbered from 1: a log a scratch graph is built from."""

    def __init__(self, org: str, events: list[dict]):
        self._org, self._events = org, events  # the list may grow: a graph on it then catches up

    def since(self, seq: int, limit: int | None = None) -> list[dict]:
        return [{**e, "org": self._org, "seq": i}
                for i, e in enumerate(self._events[seq:seq + limit if limit else None], seq + 1)]

    def count(self, org: str) -> int:
        return len(self._events)

    def recent(self, org: str, limit: int, since: int | None = None, type: str | None = None) -> list[dict]:
        return [e for e in reversed(self.since(since or 0)) if type is None or e["type"] == type][:limit]

    def next_number(self, org: str, kind: str, floor: int = 0) -> int:
        return floor + 1


def _marks(event: dict, plan_id: str, version: int) -> bool:
    """Whether this event gave the plan that version: on its own, or among a draft's."""
    inner = event["payload"].get("events") or [] if event["type"] == "plan_draft.issued" else [event]
    return any(e["type"] == "plan.issued" and e["payload"].get("id") == plan_id
               and e["payload"].get("version") == version for e in inner)


class PlanOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: plan records and their versions."""

    # -- which plan covers what --------------------------------------------------------------

    def _plans_live(self) -> list[tuple[dict, dict]]:
        """Every plan in use, with what it's for (one whose asset has been retired isn't in use)."""
        memo = self._memo.get("plans_live")
        if memo is None:
            memo = []
            for plan in self.s.nodes(self.org, "Plan"):
                on = [] if plan.get("retired") else self.s.out(self.org, plan["id"], "PLAN_FOR")
                if on and not on[0].get("retired"):
                    memo.append((plan, on[0]))
            self._memo["plans_live"] = memo
        return memo

    def _plan_of_node(self, node_id: str) -> dict | None:
        return next((plan for plan, on in self._plans_live() if on["id"] == node_id), None)

    def _plan_over(self, node: dict) -> dict | None:
        """The plan that covers a position or place: its own, else the nearest above it in the assets,
        else its place's."""
        up = [node["id"], *self._ancestor_ids(node["id"])]
        if node["label"] == "Position":
            place = self._located(node["id"])[0]
            if place is not None:
                up += [place["id"], *self._ancestor_ids(place["id"])]
        return next((plan for plan in (self._plan_of_node(nid) for nid in up) if plan), None)

    def _plan_scope(self, node: dict) -> tuple[set[str], list[dict]]:
        """What a plan on ``node`` covers: the ids of the positions and places, and the parts left out
        because they have a plan of their own ([{plan, subject}])."""
        ids, read = self._subtree(node["id"])

        def below(on):
            found = set(self.positions_inside(on["id"], read)) | {on["id"]}
            return found | set(self._location_ids_in(on["id"])) if on["label"] == "Location" else found

        # A part inside; or, for a place, an asset with its own plan that has only some positions there.
        others = [(plan, on, below(on)) for plan, on in self._plans_live() if on["id"] != node["id"]
                  and (on["id"] in ids or (node["label"] == "Location" and on["label"] == "Position"))]
        left_out = []
        for plan, on, theirs in sorted(others, key=lambda x: -len(x[2])):  # one inside another is left out with it
            if theirs & ids:
                ids -= theirs
                left_out.append({"plan": {"id": plan["id"], "name": plan["name"]}, "subject": self._subject_brief(on)})
        return ids, sorted(left_out, key=lambda x: x["subject"]["name"].lower())

    # -- the record ------------------------------------------------------------------------------

    def _plan_node(self, plan_id: str) -> dict:
        plan = self._get(str(plan_id or ""), "Plan")
        if plan.get("retired"):
            raise Invalid("That plan has been retired.")
        return plan

    def _plan_subject(self, plan_id: str) -> dict:
        """The asset or place a plan is for."""
        return self.s.out(self.org, plan_id, "PLAN_FOR")[0]

    def _plan_view(self, plan: dict) -> dict:
        due = plan.get("next_review")
        return {k: plan.get(k) for k in ("id", "name", "owner", "reason", "review_every", "review_unit", "next_review",
                                         "last_review", "version", "issued_on", "created", "by", "by_name")} | {
            "subject": self._subject_brief(self._plan_subject(plan["id"])), "retired": bool(plan.get("retired")),
            "review_due": bool(due and due <= self.today())}

    def plans(self) -> list[dict]:
        """Every plan in use, by name."""
        return sorted((self._plan_view(plan) for plan, _ in self._plans_live()),
                      key=lambda p: (p["name"].lower(), p["id"]))

    def plan(self, plan_id: str) -> dict:
        """One plan's record with its versions, newest first (each without its summary)."""
        plan = self._get(str(plan_id or ""), "Plan")
        return self._plan_view(plan) | {"versions": self._plan_versions(plan["id"])}

    def _plan_versions(self, plan_id: str) -> list[dict]:
        """A plan's versions, newest first: who made each, when and with what note; the draft it came from with its
        reason; and the yeses it was issued on (``approval``)."""
        found = sorted(self.s.inn(self.org, plan_id, "VERSION_OF"), key=lambda v: v["version"], reverse=True)
        out = []
        for v in found:
            draft = self.s.node(self.org, (v.get("draft") or {}).get("id") or "", "PlanDraft") or {}
            out.append({k: v.get(k) for k in ("version", "on", "by", "by_name", "note", "draft")} | {
                "reason": draft.get("reason") or "", "approval": self._issued_on(draft.get("approval_id")),
                "year": (v.get("summary") or {}).get("year")})
        return out

    def _issued_on(self, approval_id: str | None) -> dict | None:
        """The request a draft was issued on: ``{id, status, after, said: [{by, for, on, text}]}``, each yes with
        what was said with it. None: nobody had to approve it."""
        r = self.s.node(self.org, approval_id or "", "ApprovalRequest")
        return r and {"id": r["id"], "status": r["status"], "after": bool(r["after"]), "said": [
            {"by": a["by"]["name"], "for": (a.get("for") or {}).get("name"), "on": a["on"], "text": a["text"]}
            for a in r["answers"] if a["answer"] == "approve" and not a.get("late")]}

    def _review(self, every, unit) -> dict:
        if every in (None, "", 0):
            return {"review_every": None, "review_unit": None}
        try:
            n = float(every)
        except (TypeError, ValueError):
            n = 0.0
        unit = str(unit or "months")
        if isinstance(every, bool) or not n.is_integer() or not 1 <= n <= 120 or unit not in REVIEW_UNITS:
            raise Invalid("A plan is reviewed every so many months or years: a whole number from 1 to 120.")
        return {"review_every": int(n), "review_unit": unit}

    def create_plan(self, subject_id: str, name: str = "", owner: str = "", reason: str = "", review_every=None,
                    review_unit: str = "months", next_review=None) -> dict:
        """Start a plan record for an asset, a part of one, or a place. Nothing else changes: its tasks and
        packages are the ones already there. name: what it's for, when left out. next_review: a date;
        left out, one review interval from today."""
        node = self.s.node(self.org, str(subject_id or ""))
        if node is None or node["label"] not in ("Position", "Location"):
            raise NotFound(subject_id)
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired: restore it first.")
        if node["id"] in self._design_ids() or node.get("design_of"):
            raise Invalid(f"{node['name']} is in a product's design: make the plan on an item built from it.")
        if self._plan_of_node(node["id"]):
            raise Invalid(f"{node['name']} has a plan already.")
        review = self._review(review_every, review_unit)
        due = _day(next_review, "next review") if next_review else (
            add_interval(self.today(), review["review_every"], review["review_unit"]) if review["review_every"] else None)
        self._quota("Plan", MAX_PLANS, what="plans")
        pid = new_id()
        self._emit("plan.created", {
            "id": pid, "subject": {"kind": node["label"].lower(), "id": node["id"]},
            "name": _text(name, "name") or node["name"], "owner": _text(owner, "owner"),
            "reason": _text(reason, "reason"), **review, "next_review": due, **self._signed_by(), "on": self.today()})
        return self.plan(pid)

    def update_plan(self, plan_id: str, name=None, owner=None, reason=None, review_every=..., review_unit=None,
                    next_review=..., reviewed: bool = False) -> dict:
        """Change a plan's record. reviewed: it was reviewed today, so the next is one interval on (unless
        next_review says when)."""
        plan = self._plan_node(plan_id)
        changes: dict = {}
        if name is not None:
            changes["name"] = _text(name, "name", required=True)
        if owner is not None:
            changes["owner"] = _text(owner, "owner")
        if reason is not None:
            changes["reason"] = _text(reason, "reason")
        if review_every is not ... or review_unit is not None:
            changes |= self._review(plan.get("review_every") if review_every is ... else review_every,
                                    review_unit or plan.get("review_unit"))
        if reviewed:
            changes["last_review"] = self.today()
            now = {**plan, **changes}
            changes["next_review"] = add_interval(self.today(), now["review_every"], now["review_unit"]) \
                if now.get("review_every") else None
        if next_review is not ...:
            changes["next_review"] = _day(next_review, "next review") if next_review else None
        changes = {k: v for k, v in changes.items() if v != plan.get(k)}
        if changes:
            self._emit("plan.updated", {"id": plan["id"], "changes": changes, **self._signed_by(), "on": self.today()})
        return self.plan(plan["id"])

    def retire_plan(self, plan_id: str, reason: str = "") -> dict:
        """Take a plan record away. Its tasks and packages stay as they are, under the plan above it, if any."""
        plan = self._plan_node(plan_id)
        waiting = [d for d in self.s.nodes(self.org, "PlanDraft")
                   if d.get("plan_id") == plan["id"] and d["status"] in ("open", "sent")]
        if waiting:
            raise Invalid(f"Draft {waiting[0]['number']} (“{waiting[0]['title']}”) is still to be issued for this "
                          "plan: issue or withdraw it first.")
        self._emit("plan.retired", {"id": plan["id"], "reason": _text(reason, "reason"), **self._signed_by(),
                                    "on": self.today()})
        return {"retired": plan["id"], "name": plan["name"]}

    # -- the plan as it is ------------------------------------------------------------------------------

    def _plan_every(self, task: dict) -> str:
        """How often a task is done, in words, from its own settings."""
        if _on_event_only(task):
            return f"On event: {(self._trigger_view(task.get('trigger')) or {}).get('text') or ''}".strip(": ")
        if task.get("rule"):
            words = how_often.describe(task["rule"])
        else:
            words = _every(task["interval"], task["unit"])
        if task.get("also_interval") and task.get("also_unit"):
            words += f" or {_every(task['also_interval'], task['also_unit'])}, whichever comes first"
        said = _task_season.describe(task) if task.get("season") or task.get("excluding") else ""
        return f"{words}, {said}" if said else words

    def _often_words(self, label: str, fields: dict) -> str | None:
        """How often a task or package with these fields is done, in words; None when they don't say (a long
        one is only kept as its fingerprint)."""
        if any(isinstance(fields.get(k), dict) and set(fields[k]) == {"print"} for k in OFTEN.get(label, ())):
            return None
        try:
            return self._plan_every(fields) if label == "Task" else self._cadence_text(fields)
        except KeyError:
            return None

    def plan_page(self, subject_id: str) -> dict:
        """The plan of an asset or place, whether or not it has a record: every task there and why it
        exists, its package, when it's next due, and what a year of it takes; the packages with their next
        visits; failure modes with no task, tasks with no failure mode or no package; the drafts and
        versions. A figure nobody has entered is None, and counted in ``year`` (no_cost, no_hours)."""
        with self._read_in_bulk():
            return self._plan_page(subject_id)

    def _plan_page(self, subject_id: str) -> dict:
        node = self.s.node(self.org, str(subject_id or ""))
        if node is not None and node["label"] == "Plan" and not node.get("retired"):
            node = self._plan_subject(node["id"])
        if node is None or node.get("retired") or node["label"] not in ("Position", "Location"):
            raise NotFound(subject_id)
        ids, left_out = self._plan_scope(node)
        plan = self._plan_of_node(node["id"])
        over = None if plan else self._plan_over(node)
        year, year_note = self._plan_year(ids)
        tasks = self._plan_tasks(node, ids, year)
        packages = self._plan_packages(ids, year, {t["package"]["id"] for t in tasks if t["package"]})
        index = self._rcm_index()
        modes = [fm | {"_on": pid} for pid in ids for fm in index["modes"].get(pid, [])]
        no_task = [{"id": fm["id"], "text": fm["text"], "consequence": fm.get("consequence"),
                    "outcome": fm.get("outcome"), "position": self._subject_brief(index["positions"].get(fm["_on"])) | {"within": self._within(fm["_on"])}}
                   for fm in modes if not index["tasks_of"].get(fm["id"])]
        places = sum(1 for i in ids if (self.s.node(self.org, i) or {}).get("label") == "Location")
        drafts = [d for d in self.drafts() if d["status"] in ("open", "sent")
                  and (d["plan_id"] == plan["id"] if plan else self._draft_is_here(d["id"], ids))]
        return {
            "subject": self._subject_brief(node), "path": self._plan_path(node),
            "plan": self._plan_view(plan) if plan else None,
            "covered_by": {"id": over["id"], "name": over["name"],
                           "subject": self._subject_brief(self._plan_subject(over["id"]))} if over else None,
            "covers": {"positions": len(ids) - places, "places": places, "left_out": left_out,
                       "on": self._plan_parts(node, ids)},
            "tasks": tasks, "packages": packages, "modes": len(modes),
            "modes_without_task": sorted(no_task, key=lambda x: (x["position"]["name"].lower(), x["text"].lower())),
            "item_tasks": self._plan_item_tasks(ids),
            # None when there are too many tasks to add up in one go; year_note says so.
            "year": None if year_note else {
                **year["totals"], "from": year["from"], "to": year["to"], "no_cost": year["no_cost"],
                "no_hours": year["no_hours"], "not_on_dates": year["not_on_dates"]},
            "year_note": year_note,
            "next_visits": _next_visits(year), "drafts": drafts,
            "versions": self._plan_versions(plan["id"]) if plan else []}

    def _plan_path(self, node: dict) -> list[dict]:
        """What the asset or place is inside, top first: the places an asset is at, then the assets above it."""
        path = self._position_path(node["id"])
        if node["label"] != "Position":
            return path
        at = self._located(path[0]["id"] if path else node["id"])[0]
        places = self._location_path(at["id"]) + [at] if at else []
        return [{"id": x["id"], "name": x["name"], "kind": "Location"} for x in places] + path

    def _plan_parts(self, node: dict, ids: set[str]) -> list[dict]:
        """What a task here can be on: the asset or place itself, then what's inside it, by name (the first
        MAX_PARTS)."""
        inside = sorted((self._subject_brief(self.s.node(self.org, i)) for i in ids if i != node["id"]),
                        key=lambda p: (p["name"].lower(), p["id"]))
        return [self._subject_brief(node), *inside[:MAX_PARTS]]

    def _plan_year(self, ids: set[str]) -> tuple[dict, str | None]:
        """(the year over ``ids``, None), or an empty one and why it couldn't be added up."""
        try:
            return plan_year.year_of(self, ids), None
        except Invalid as err:
            return {"tasks": {}, "undated": {}, "packages": {}}, str(err)

    def _draft_is_here(self, draft_id: str, ids: set[str]) -> bool:
        """Whether a draft for no plan in particular changes something among ``ids``."""
        from backend.maintenance.plan_drafts import _places

        d = self.s.node(self.org, draft_id)
        if d.get("plan_id"):
            return False
        for nid in (d.get("basis") or {}).get("records") or {}:
            node = self.s.node(self.org, nid)
            if node is not None and any(p["id"] in ids for p in _places(self, node)):
                return True
        return any(isinstance(v, str) and v in ids
                   for op in d.get("changes") or [] for v in (op.get("args") or {}).values())

    def _plan_tasks(self, node: dict, ids: set[str], year: dict) -> list[dict]:
        out = []
        for row in self.task_table(position_id=node["id"])["tasks"]:
            if row["subject"]["id"] not in ids:
                continue
            task, y = self.s.node(self.org, row["id"]), year["tasks"].get(row["id"])
            line = plan_year._line(y) if y else None
            out.append({k: row[k] for k in ("id", "name", "subject", "modes", "kind", "source", "reference", "package",
                                            "trade", "next_due", "overdue", "next", "why_not", "on_event", "support")} | {
                "every": self._plan_every(task), "year": line and {**line, "parts": _parts(y)},
                "hours_each": plan_year.hours_each(row), "cost_each": (row["cost"] or {}).get("amount")})
        return out

    def _plan_packages(self, ids: set[str], year: dict, holding: set[str]) -> list[dict]:
        """The packages that live here, or hold a task that's here: top packages with their layers after."""
        out = []
        for pkg in self.s.nodes(self.org, "WorkPackage"):
            if pkg.get("retired"):
                continue
            home = self._package_subject(pkg)
            if not (home and home["id"] in ids) and pkg["id"] not in holding:
                continue
            brief = self._package_brief(pkg)
            root = self._package_chain(pkg)[-1]
            visits = year["packages"].get(root["id"]) if root["id"] == pkg["id"] else None
            mine = [t for t in year["tasks"].values() if t["package_id"] == root["id"]]
            out.append({
                "id": pkg["id"], "name": pkg["name"], "status": brief["status"], "every": brief["cadence"]["text"],
                "subject": brief["subject"], "parent": brief["parent"], "trade": brief["trade"],
                "tasks": brief["task_count"], "next_visit": brief["next_visit"], "shutdown": bool(brief["shutdown"]),
                "open_work_order": brief["open_work_order"], "window": _window(brief["overlap"]),
                "visits": len(visits["dates"]) if visits else None,
                "hours": _sum(mine, "hours_each") if visits else None,
                "cost": _sum(mine, "cost_each", plan_year.visit_costs(self, mine)) if visits else None})
        tops = {p["id"]: p["name"] for p in out}
        return sorted(out, key=lambda p: ((tops.get((p["parent"] or {}).get("id")) or p["name"]).lower(),
                                          p["parent"] is not None, p["name"].lower(), p["id"]))

    def _plan_item_tasks(self, ids: set[str]) -> list[dict]:
        """Tasks on the items fitted here: they follow the item when it moves, so they aren't the plan's."""
        out = []
        for task in self.s.nodes(self.org, "Task"):
            item = None if task.get("retired") else _subject(self.s, self.org, task)
            if item is not None and item["label"] == "Item" and not item.get("retired") \
                    and self._work_position(item) in ids:
                out.append({"id": task["id"], "name": task["name"], "item": self._subject_brief(item),
                            "every": self._plan_every(task)})
        return sorted(out, key=lambda t: (t["name"].lower(), t["id"]))

    # -- versions -----------------------------------------------------------------------------------------

    def _plan_summary(self, node: dict) -> dict:
        """The plan on ``node`` in short, as a version keeps it, with each task's long texts in full
        (``texts``), which a version keeps apart."""
        ids, _ = self._plan_scope(node)
        year, year_note = self._plan_year(ids)
        tasks = []
        for tid, row in ((t["id"], t) for t in self._plan_tasks(node, ids, year)):
            task = self.s.node(self.org, tid)
            texts = {"instructions": task.get("instructions") or "", "steps": steps_text(task),
                     "needs": task.get("resources") or {}}
            tasks.append({
                "id": tid, "name": row["name"], "on": row["subject"]["name"], "every": row["every"],
                "counts_from": self.counts_from(task)["words"],
                "package": row["package"]["name"] if row["package"] else None, "kind": row["kind"],
                "source": row["source"], "reference": row["reference"], "trade": row["trade"],
                "hours": row["hours_each"], "cost": row["cost_each"],
                "prints": {k: _print(v) for k, v in texts.items()}, "texts": texts})
        packages = [{k: p[k] for k in ("id", "name", "every", "window", "trade", "status", "tasks")}
                    for p in self._plan_packages(ids, year, set())]
        return {"format": SUMMARY, "tasks": tasks, "packages": packages, "count": len(tasks), "year": None if year_note else {
            **{k: year["totals"][k] for k in ("visits", "jobs", "labour_hours", "cost")},
            "no_cost": year["no_cost"], "no_hours": year["no_hours"], "from": year["from"], "to": year["to"]}}

    def _to_keep(self, plan: dict, summary: dict) -> tuple[dict, dict]:
        """(a summary as a version keeps it, {fingerprint: the words} no earlier version of the plan has).
        ``words`` in the summary says whether they're kept: not when there are too many of them."""
        if len(summary["tasks"]) > MAX_SUMMARY_TASKS:
            return {**summary, "tasks": None, "packages": None, "words": False}, {}
        kept = [v.get("summary") or {} for v in self.s.inn(self.org, plan["id"], "VERSION_OF")]
        had = {key for one in kept if one.get("words") for t in one["tasks"] for key in t["prints"].values()}
        words = {t["prints"][k]: said for t in summary["tasks"] for k, said in t["texts"].items()
                 if t["prints"][k] and t["prints"][k] not in had}
        fits = len(json.dumps(words)) <= MAX_WORDS_BYTES
        tasks = [{k: v for k, v in t.items() if k != "texts"} for t in summary["tasks"]]
        return {**summary, "tasks": tasks, "words": fits}, words if fits else {}

    def _version_of(self, plan: dict, note: str, draft: dict | None = None) -> dict:
        """The plan as it is now, as its next version (a ``plan.issued``)."""
        summary, words = self._to_keep(plan, self._plan_summary(self._plan_subject(plan["id"])))
        return {"id": plan["id"], "version": int(plan.get("version") or 0) + 1, "note": note, **self._signed_by(),
                "on": self.today(), "draft": {k: draft[k] for k in ("id", "number", "title")} if draft else None,
                "summary": summary, "words": words}

    def _issue_version(self, plan: dict, note: str, draft: dict | None = None) -> int:
        """Give the plan its next number, as it is now."""
        payload = self._version_of(plan, note, draft)
        self._emit("plan.issued", payload)
        return payload["version"]

    def mark_plan_version(self, plan_id: str, note: str = "") -> dict:
        """Name the plan as it stands: its next version, with no draft."""
        note = _text(note, "note", max_len=2000)

        def as_it_is() -> dict:
            with self._read_in_bulk():
                return self._version_of(self._plan_node(plan_id), note)

        when_settled(self, as_it_is, lambda payload: self._emit("plan.issued", payload))
        return self.plan(plan_id)

    def _plan_version(self, plan: dict, version) -> dict:
        try:
            nid = _version_id(plan["id"], int(version))
        except (TypeError, ValueError):
            raise Invalid("A version is its number, or now for the plan as it is.") from None
        node = self.s.node(self.org, nid, "PlanVersion")
        if node is None:
            raise Invalid(f"{plan['name']} has no version {version}.")
        return node

    def _as_at_versions(self, plan: dict, versions):
        """For each of a plan's versions, lowest first, ``(version, m)``: a Maintenance on the workspace as it
        was when the plan got that version, rebuilt from the log on a graph of its own. One replay serves
        them all, so ``m`` is only good until the next is asked for."""
        wanted, taken = sorted(set(versions)), []
        store = GraphStore(":memory:", self.s._projectors, log=_LogUpTo(self.org, taken), series=self.s.series,
                           snapshots=self.s.snapshots, version=getattr(self.s, "version", 1))
        for e in reversed(self.s.events(self.org, self.s.event_count(self.org))):
            taken.append(e)
            if not wanted or not _marks(e, plan["id"], wanted[0]):
                continue
            store.sync()
            on = self.s.node(self.org, _version_id(plan["id"], wanted[0]))["on"]
            yield wanted.pop(0), type(self)(store, self.org, self.actor, time_zone=self.time_zone, as_of=on)
        if wanted:
            raise Invalid(f"Version {wanted[0]} isn't in the log any more.")

    def _version_summaries(self, plan: dict, versions, wording: bool) -> tuple[list[tuple[dict, dict]], bool]:
        """([(the version as listed, its summary)], whether any had to be worked out again from the log). A
        version is its number, or "now": the plan as it is."""
        nodes = [None if v in (None, "", "now") else self._plan_version(plan, v) for v in versions]
        found: dict = {}
        again = set()
        for v in filter(None, nodes):
            had = v.get("summary") or {}
            if had.get("format") == SUMMARY and had.get("tasks") is not None:
                found[v["version"]] = had
            if v["version"] not in found or (wording and not had.get("words")):
                again.add(v["version"])
        if again and self.s.event_count(self.org) > MAX_REPLAY:  # too long to wait for
            if again - set(found):
                raise Invalid(f"Version {min(again - set(found))} can't be compared: what was in it wasn't kept "
                              "when it was made, and there's too much history here to work it out again.")
            again = set()
        for version, then in self._as_at_versions(plan, again) if again else ():
            found[version] = then._plan_summary(then._plan_subject(plan["id"]))
        if None in nodes:
            with self._read_in_bulk():
                found[None] = self._plan_summary(self._plan_subject(plan["id"]))
        return [({k: v.get(k) for k in ("version", "on", "by", "by_name", "note")}, found[v["version"]]) if v else
                ({"version": None, "on": self.today()}, found[None]) for v in nodes], bool(again)

    def _said(self, plan_id: str, task: dict, what: str):
        """A task's instructions, steps or needs, as a version has them."""
        if "texts" in task:
            return task["texts"][what]
        key = task["prints"][what]
        kept = self.s.node(self.org, _words_id(plan_id, key), "PlanWords") if key else None
        return kept["said"] if kept else WORDING[what]

    def compare_plan_versions(self, plan_id: str, a, b="now", wording: bool = False) -> dict:
        """What changed in a plan between two versions (``b`` "now": the plan as it is): tasks and packages
        added, taken out and changed, field by field, and the year each came to. wording: also the words of
        instructions, steps and needs that changed; ``no_words`` lists a version whose words weren't kept,
        and what changed in them is then only named."""
        plan = self._plan_node(plan_id)
        sides, rebuilt = self._version_summaries(plan, (a, b), wording)
        (one, was), (two, now) = sides
        tasks = _compared(was["tasks"], now["tasks"], TASK_FIELDS, WORDING)
        no_words = [v["version"] for v, s in sides if v["version"] and not s.get("words") and s["tasks"]
                    and "texts" not in s["tasks"][0]] if wording else []
        if wording and not no_words:
            before, after = ({t["id"]: t for t in side["tasks"]} for side in (was, now))
            for row in tasks["changed"]:
                for f in row["fields"]:
                    if f.get("wording"):
                        f["was"], f["now"] = (self._said(plan["id"], side[row["id"]], f["field"])
                                              for side in (before, after))
        return {"plan": {"id": plan["id"], "name": plan["name"]}, "a": {**one, "year": was["year"]},
                "b": {**two, "year": now["year"]}, "tasks": tasks,
                "packages": _compared(was["packages"], now["packages"], PACKAGE_FIELDS),
                "rebuilt": rebuilt, "no_words": no_words}


# ---- helpers -------------------------------------------------------------------------------------------------


def _every(interval, unit: str) -> str:
    n = float(interval)
    return f"every {unit[:-1] if unit.endswith('s') else unit}" if n == 1 else f"every {n:,.6g} {unit}"


def _sum(tasks: list[dict], what: str, visits: float = 0.0) -> float | None:
    """What some tasks come to in a year, with their visits' own costs; None when no figure is entered."""
    known = [t[what] * t["count"] for t in tasks if t[what] is not None] + ([visits] if visits else [])
    return round(sum(known), 2) if known else None


def _parts(y: dict) -> float | None:
    """What a task's parts and consumables come to in a year; None when none are priced."""
    return round(y["materials_each"] * y["count"], 2) if y["materials_each"] else None


def _window(overlap: dict | None) -> str | None:
    """How early and late a visit may be, in words; None when neither is set (or for a layer)."""
    if not overlap or not (overlap["early_days"] or overlap["late_days"]):
        return None

    def days(n):
        return f"{n} day{'s' if n != 1 else ''}"

    return f"{days(overlap['early_days'])} early, {days(overlap['late_days'])} late"


def _next_visits(year: dict) -> list[dict]:
    """What comes next, soonest first: each package's visits (with how many tasks are done on it) and the
    tasks done on their own, first on its Next due."""
    if not year.get("to"):
        return []  # too many to add up
    rows: dict[tuple, dict] = {}
    last = (date.fromisoformat(year["to"]) + timedelta(days=1)).isoformat()  # the day a year on counts too (plan_year.py)
    for t in [*year["tasks"].values(), *year["undated"].values()]:
        package = year["packages"].get(t.get("package_id"))
        for on in t["days"][:NEXT_VISITS]:
            if on > last:
                break
            row = rows.setdefault((on, package["id"] if package else t["id"]), {
                "on": on, "overdue": False, "tasks": 0, **(
                    {"kind": "package", "id": package["id"], "name": package["name"]} if package else
                    {"kind": "task", "id": t["id"], "name": t["name"], "position": t["position"]})})
            row["tasks"] += 1
            row["overdue"] = row["overdue"] or (t["overdue"] and on == t["next"])
    return sorted(rows.values(), key=lambda r: (r["on"], r["name"].lower(), r["id"]))[:NEXT_VISITS]
