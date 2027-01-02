"""What the log says failed: what jobs recorded, and removals, without anybody having filed a failure report. The failure
ranking (failure_ranking.py) and Performance (performance/availability.py) both count these, so they agree.

**What says something failed:** an inspection that found it failed; an item taken off, or replaced, because it failed;
and a repair that names its failure mode. Where no item is fitted, the position itself failed, once the failure mode is
named: that's the position the failure mode is on.

**What is one failure:** a failure lasts from when it's found until it's repaired or taken off. So

* one job is one failure: what it found failed and what it repaired or replaced, at one asset or at one inside the other;
* something found failed on one job and put right on a later one is one failure, dated when it was found, however long
  the gap: at the same asset, or inside it on the job raised for the repair;
* whatever fails after a repair is another failure, on the same item too;
* and two failure modes are two failures. One that names none goes with one that does.

It's counted on the inner asset, with the failure mode that was named.

Each is then matched with the failure reports (:func:`not_reported`): a report at the same position within
``SAME_FAILURE_DAYS`` days, naming the same failure mode, or where either names none, is about the same failure. One
report answers for at most one of them.

The evidence for a life model (``life_data``) counts something else: an item's life from when it was fitted to its first
failure, once an item. What fails again after a repair isn't another life, and a position with nothing fitted has none.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable
from datetime import date
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from backend.maintenance.service import Maintenance

#: A failure in the log this close to a report at the same position is the same failure.
SAME_FAILURE_DAYS = 14
FOUND_FAILED, REPAIRED = "found failed at an inspection", "a repair"
TAKEN_OFF, REPLACED = "removed for a failure", "replaced for a failure"
#: On one day, what is found comes before its repair, and a repair before the item goes.
_ORDER = (FOUND_FAILED, REPAIRED, REPLACED, TAKEN_OFF)


class Recorded(NamedTuple):
    #: {id, position_id, day, mode_id, item, source, job, fitment_id}
    failures: list[dict]
    #: Repairs, and findings with no item fitted, that name no failure mode and go with no failure that's counted: {id,
    #: day, job, source, position_id, places}. With no position it's one of ``places``, those a visit's job was for; one
    #: that has neither wasn't on an asset, and isn't here.
    unnamed: list[dict]


@dataclasses.dataclass
class _Sign:
    """One thing the log has that something failed, or was repaired."""
    id: str
    day: str
    source: str
    position_id: str | None
    fitted: str | None  # the time of the item it was on there
    mode_id: str | None
    job: str | None
    open: bool = True  # found, and not yet repaired or taken off

    def row(self) -> dict[str, Any]:
        return {"id": self.id, "position_id": self.position_id, "day": self.day, "mode_id": self.mode_id, "source": self.source,
                "job": self.job}


def _agree(a: str | None, b: str | None) -> bool:
    return not a or not b or a == b


class _Log:
    """What the log has, each kind of record and link read once."""

    def __init__(self, m: Maintenance):
        self.m = m
        self.job_of = {action: job for job, action in m.s.pairs(m.org, "INCLUDES")}
        self.mode_of = dict(m.s.pairs(m.org, "FOUND"))
        self.repairs = dict(m.s.pairs(m.org, "FOLLOWS_UP"))  # a job raised for what another found
        self.at = dict(m.s.pairs(m.org, "AT"))
        self.fitments = {f["id"]: f for f in m.s.nodes(m.org, "Fitment") if f["id"] in self.at}
        self.on: dict[str, list[str]] = {}
        for src, dst in m.s.pairs(m.org, "ON"):
            self.on.setdefault(src, []).append(dst)
        self._mode_at: dict[str, str] = {}
        self._above: dict[str, set[str]] = {}
        self._places: dict[str, tuple[str | None, list[str]]] = {}

    def nested(self, a: str, b: str) -> bool:
        return a == b or a in self.above(b) or b in self.above(a)

    def above(self, position_id: str) -> set[str]:
        """The positions this one is inside."""
        if position_id not in self._above:
            self._above[position_id] = {x["id"] for x in self.m._position_path(position_id) if x["kind"] == "Position"}
        return self._above[position_id]

    def places(self, job_id: str | None) -> tuple[str | None, list[str]]:
        """The position a job is on, if it's on one, and those its lines are at."""
        if not job_id:
            return None, []
        if job_id not in self._places:
            on = next((x for x in self.on.get(job_id) or [] if self.m.s.node(self.m.org, x, "Position")), None)
            job = self.m.s.node(self.m.org, job_id, "WorkOrder") or {}
            self._places[job_id] = on, list(dict.fromkeys(x["position_id"] for x in job.get("lines") or [] if x.get("position_id")))
        return self._places[job_id]

    def bare(self, action_id: str) -> str | None:
        """Where work was with nothing fitted there. An action keeps the item it was on, not the position; but the failure
        mode it names is one of the position's, and one that's been found stays on it (``_check_mode_move``). Naming
        none, it's the position its job is on."""
        mode = self.mode_of.get(action_id)
        if mode:
            self._mode_at = self._mode_at or {x: at for at, x in self.m.s.pairs(self.m.org, "CAN_FAIL_AS")}
            return self._mode_at.get(mode)
        on, lines = self.places(self.job_of.get(action_id))
        return on or (lines[0] if len(lines) == 1 else None)

    def signs(self) -> list[_Sign]:
        out, known = [], set()
        ended_by = {}
        for action, fitment in self.m.s.pairs(self.m.org, "ENDS"):
            ended_by[fitment] = action
        replaced = set(ended_by.values())
        for a in self.m.s.nodes(self.m.org, "Action"):
            kind, mode = a.get("kind"), self.mode_of.get(a["id"])
            if kind == "replace" and mode and a["id"] not in replaced:  # nothing was fitted to take off
                source = REPLACED
            elif kind == "repair" or kind == "inspect" and a.get("finding") == "found_failed":
                source = REPAIRED if kind == "repair" else FOUND_FAILED
            else:
                continue
            known.add(a["id"])
            fitted = next((x for x in self.on.get(a["id"]) or [] if x in self.fitments), None)
            out.append(_Sign(a["id"], str(a["on"])[:10], source, self.at[fitted] if fitted else self.bare(a["id"]), fitted, mode,
                             self.job_of.get(a["id"])))
        for f in self.fitments.values():
            if f.get("voided"):
                continue
            seen = f.get("found_failed")
            if seen and seen.get("action_id") not in known:
                out.append(_Sign(f["id"], seen["on"][:10], FOUND_FAILED, self.at[f["id"]], f["id"], None, seen.get("work_order_id")))
            if f.get("end_reason") == "failure" and f.get("to"):
                action = ended_by.get(f["id"], "")
                out.append(_Sign(f["id"], f["to"][:10], TAKEN_OFF, self.at[f["id"]], f["id"],
                                 f.get("failure_mode_id") or self.mode_of.get(action), self.job_of.get(action)))
        return out


def recorded_failures(m: Maintenance, positions: Iterable[str] | None = None) -> Recorded:
    """The failures the log has at these positions (every one, when None), not yet matched with the reports. They're
    worked out over the whole workspace either way, so an asset has the same ones whichever level it's asked about at."""
    log = _Log(m)
    wanted = None if positions is None else set(positions)
    jobs: dict[str, list[_Sign]] = {}
    for x in log.signs():
        jobs.setdefault(x.job or x.id, []).append(x)
    failures: list[_Sign] = []
    unnamed: list[_Sign] = []
    waiting: dict[str, list[_Sign]] = {}  # by position: found, and not yet put right
    for signs in sorted(jobs.values(), key=lambda s: min((x.day, _ORDER.index(x.source), x.id) for x in s)):
        found = _joined(log, [x for x in signs if x.position_id and (x.mode_id or x.source != REPAIRED)])
        put_right = [x for x in signs if x.source != FOUND_FAILED]
        for x in found:
            x.open = not any(p.position_id and _agree(p.mode_id, x.mode_id) and log.nested(p.position_id, x.position_id or "")
                             for p in put_right)
            was = _still_open(log, waiting, x)
            if was is None:
                failures.append(x)
                if x.open:
                    waiting.setdefault(x.position_id or "", []).append(x)
            else:
                was.mode_id, was.open = was.mode_id or x.mode_id, x.open
                was.fitted = was.fitted or x.fitted
                if x.position_id and x.position_id != was.position_id and was.position_id in log.above(x.position_id):
                    was.position_id, was.fitted = x.position_id, x.fitted
                    waiting.setdefault(x.position_id, []).append(was)
        for x in signs:
            if not x.position_id:
                unnamed.append(x)
            elif x.source == REPAIRED and not x.mode_id:
                known = any(log.nested(y.position_id or "", x.position_id) for y in found)
                while (was := _still_open(log, waiting, x)) is not None:
                    was.open, known = False, True
                if not known:
                    unnamed.append(x)
    # With nothing fitted, something found failed counts once its failure mode is named, there or on its repair.
    unnamed += [x for x in failures if not x.mode_id and not x.fitted]
    failures = [x for x in failures if x.mode_id or x.fitted]

    def shown(x: _Sign) -> dict | None:
        places = [] if x.position_id else log.places(x.job)[1]
        if wanted is not None and x.position_id not in wanted and not wanted.intersection(places):
            return None
        return {**x.row(), "places": places}

    kept = []
    for x in failures:
        if wanted is None or x.position_id in wanted:
            item = x.fitted and m.s.inn(m.org, x.fitted, "IN")
            kept.append({**x.row(), "fitment_id": x.fitted if x.source in (FOUND_FAILED, TAKEN_OFF) else None,
                         "item": item[0] if item else None})
    return Recorded(kept, [r for x in unnamed if (r := shown(x)) and (r["position_id"] or r["places"])])


def _joined(log: _Log, found: list[_Sign]) -> list[_Sign]:
    """One job's, those that are the same failure made one: named ones first, so one that names none goes with what was
    named."""
    kept: list[_Sign] = []
    for x in sorted(found, key=lambda x: (not x.mode_id, x.source == REPAIRED)):
        same = next((i for i, k in enumerate(kept) if _agree(k.mode_id, x.mode_id)
                     and log.nested(k.position_id or "", x.position_id or "")), None)
        if same is None:
            kept.append(x)
            continue
        k = kept[same]
        # On the inner one; at the same one, what became of the item says more than its repair.
        if k.source == REPAIRED if k.position_id == x.position_id else k.position_id in log.above(x.position_id or ""):
            kept[same] = dataclasses.replace(x, mode_id=k.mode_id or x.mode_id)
    return kept


def _still_open(log: _Log, waiting: dict[str, list[_Sign]], x: _Sign) -> _Sign | None:
    """The failure already found that ``x`` is the same one as, or puts right: at its position, on the same item; or
    found by the job that ``x``'s was raised from, at an asset it's inside or that's inside it."""
    def same_item(was: _Sign) -> bool:
        if was.fitted == x.fitted:
            return True
        # Found before anybody had said what was fitted there, and it was there already.
        return was.fitted is None and x.fitted is not None and log.fitments[x.fitted]["from"][:10] <= was.day

    def open_at(position_id: str | None) -> list[_Sign]:
        return [w for w in waiting.get(position_id or "", [])
                if w.open and w.position_id == position_id and _agree(w.mode_id, x.mode_id)]

    here = next((w for w in open_at(x.position_id) if same_item(w)), None)
    source = log.repairs.get(x.job or "")
    if here or not source:
        return here
    return next((w for found in waiting.values() for w in found if w.open and w.job == source and _agree(w.mode_id, x.mode_id)
                 and w.position_id != x.position_id and log.nested(w.position_id or "", x.position_id or "")), None)


def _same(r: dict, e: dict) -> bool:
    if r["position_id"] != e["position_id"]:
        return False
    if abs((date.fromisoformat(r["occurred_on"]) - date.fromisoformat(e["day"])).days) > SAME_FAILURE_DAYS:
        return False
    return _agree(r.get("failure_mode_id"), e.get("mode_id"))


def not_reported(reports: list[dict], events: list[dict]) -> list[dict]:
    """The events (oldest first) that none of these reports is about; each report answers for one."""
    taken: set = set()
    kept = []
    for e in sorted(events, key=lambda e: e["day"]):
        match = next((r for r in reports if r["id"] not in taken and _same(r, e)), None)
        if match is None:
            kept.append(e)
        else:
            taken.add(match["id"])
    return kept


def _many(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def unnamed_words(found: list[dict]) -> dict[str, str] | None:
    """What's said of those that named no failure mode, so aren't counted: ``what`` they are, and the ``rest`` of it."""
    n = len(found)
    findings = sum(1 for x in found if x["source"] == FOUND_FAILED)
    repairs = n - findings
    what = [_many(repairs, "repair")] if repairs else []
    what += [_many(findings, "inspection that found something failed", "inspections that found something failed")] if findings else []
    return {"what": " and ".join(what), "rest": " named no failure mode, so " + (
        "it isn't counted as a failure here." if n == 1 else "they aren't counted as failures here.")} if found else None
