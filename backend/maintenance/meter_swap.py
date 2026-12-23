"""Meter replaced (Dec 2026): a counter's meter fails or is changed, and the new one starts low.

``replace_meter`` takes the old meter's last reading and the new one's first, and what it measures goes
on from where it was: an old meter at 9,000 h and a new one reading 3 h is 9,003 h of life. Tasks and
packages by use go by life, so none of them move; readings are typed as the new meter shows them. The
numbers are core/meter_life.py's.

``correct_meter_replacement`` puts wrong numbers right and ``undo_meter_replacement`` takes back one
recorded by mistake, before the new meter has been read again.

Events: ``point.meter_replaced``, ``point.meter_replacement_corrected``, ``point.meter_replacement_undone``.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from backend.maintenance.core import meter_life
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.core.measurements import _readings, _reread_tasks, _short_day, _task_point
from backend.maintenance.store import GraphStore, new_id
from backend.services import time_zones


# ---- the projectors -----------------------------------------------------------------------------

def _set_swaps(s: GraphStore, org: str, point_id: str, swaps: list[dict]) -> None:
    """The point's replacements, and each later meter's readings with its offset."""
    swaps = meter_life.with_offsets(swaps)
    s.patch_node(org, point_id, {"swaps": swaps})
    for r in s.inn(org, point_id, "OF"):
        meter = r.get("meter") or 0
        if r["label"] == "Reading" and 0 < meter <= len(swaps) and r.get("offset") != swaps[meter - 1]["offset"]:
            s.patch_node(org, r["id"], {"offset": swaps[meter - 1]["offset"]})


def _meter_replaced(s: GraphStore, org: str, p: dict) -> None:
    point = s.node(org, p["point_id"])
    swaps = list(point.get("swaps") or [])
    swap = {"id": p["id"], "on": p["on"], "last": p["last_reading"], "first": p["first_reading"],
            "start": p.get("started_at") or 0, "note": p.get("note", ""), "by": p.get("by"),
            **{k: p[k] for k in ("last_id", "first_id") if p.get(k)}}
    before = len(swaps)
    _set_swaps(s, org, p["point_id"], [*swaps, swap])
    if point.get("source") != "automated":  # a feed's readings are in the time series
        after = s.node(org, p["point_id"])
        for rid, value, meter in ((p.get("last_id"), p["last_reading"], before),
                                  (p.get("first_id"), p["first_reading"], before + 1)):
            if rid:
                s.put_node(org, rid, "Reading", {"on": p["on"], "value": value, "note": "", "swap": p["id"],
                                                 **({"swap_end": True} if meter == before else {}),
                                                 **meter_life.reading_marks(after, meter)})
                s.put_edge(org, "OF", rid, p["point_id"])
    if p["on"] > (point.get("latest_on") or ""):
        s.patch_node(org, p["point_id"], {"latest_on": p["on"]})
    _reread_tasks(s, org, p["point_id"], p["on"])


def _replacement_corrected(s: GraphStore, org: str, p: dict) -> None:
    point = s.node(org, p["point_id"])
    swaps = [{**x, "last": p["last_reading"], "first": p["first_reading"], "start": p.get("started_at") or 0,
              "corrected_on": p["corrected_on"], "reason": p["reason"]} if x["id"] == p["id"] else x
             for x in point.get("swaps") or []]
    swap = next(x for x in swaps if x["id"] == p["id"])
    for key in ("last", "first"):
        if swap.get(f"{key}_id"):
            s.patch_node(org, swap[f"{key}_id"], {"value": swap[key]})
    _set_swaps(s, org, p["point_id"], swaps)
    _reread_tasks(s, org, p["point_id"], swap["on"])


def _replacement_undone(s: GraphStore, org: str, p: dict) -> None:
    point = s.node(org, p["point_id"])
    swap = next(x for x in point["swaps"] if x["id"] == p["id"])
    for key in ("last_id", "first_id"):
        if swap.get(key):
            s.patch_node(org, swap[key], {"voided": True, "voided_on": p["on"], "voided_reason": p["reason"]})
    _set_swaps(s, org, p["point_id"], [x for x in point["swaps"] if x["id"] != p["id"]])
    _reread_tasks(s, org, p["point_id"], swap["on"])


PROJECTORS = {"point.meter_replaced": _meter_replaced,
              "point.meter_replacement_corrected": _replacement_corrected,
              "point.meter_replacement_undone": _replacement_undone}


# ---- the reads and the actions --------------------------------------------------------------------

class MeterSwapOps:
    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def _meter_view(self, point: dict, latest: dict | None) -> dict:
        """What a point's read adds once its meter has been replaced: {meter: {reading (what the meter
        shows), since, replaced: [{id, on, last_reading, first_reading, started_at, life, note}]}}. Its own
        ``reading`` is life."""
        swaps = point.get("swaps") or []
        if not swaps:
            return {}
        last = swaps[-1]
        return {"meter": {
            "reading": meter_life.face(latest) if latest else last["first"], "since": last["on"],
            "replaced": [{"id": x["id"], "on": x["on"], "last_reading": x["last"], "first_reading": x["first"],
                          "started_at": x["start"], "life": meter_life.life_value({"value": x["first"],
                                                                                  "offset": x["offset"]}),
                          "note": x.get("note", ""), "by": x.get("by"),
                          "corrected_on": x.get("corrected_on")} for x in reversed(swaps)]}}

    def replace_meter(self, point_id: str, first_reading, last_reading=None, on=None, started_at=None,
                      note="") -> dict:
        """The counter's meter was replaced on ``on`` (today): the old one's last reading (left out: the
        last one recorded, as when it can't be read) and the new one's first. ``started_at``: what the new
        meter read when it was fitted, when that wasn't 0 (a second-hand one). The use goes on from the
        old meter's. The answer is the point, its reading in life."""
        point = self._counter_for_swap(point_id)
        day = _day(on, today=self.today())
        if day > self.today():
            raise Invalid("Give the day the meter was replaced: today or an earlier day.")
        rows = _readings(self.s, self.org, point, self.tz)
        swaps = point.get("swaps") or []
        if swaps and day < swaps[-1]["on"]:
            raise Invalid(f"{point['name']}'s meter was replaced on {_short_day(swaps[-1]['on'])} already: give a "
                          "later day, or undo that replacement first.")
        later = next((r for r in rows if r["on"] > day), None)
        if later is not None:
            raise Invalid(f"{point['name']} read {meter_life.face(later):,.10g} on {_short_day(later['on'])}, after that "
                          "day. Give a later day, or strike out the readings the old meter didn't take.")
        latest = rows[-1] if rows else None
        if last_reading in (None, ""):
            if latest is None:
                raise Invalid("Give last_reading: what the old meter read when it came off (nothing has been "
                              "recorded for it).")
            last_reading = meter_life.face(latest)
        last, first, start = self._swap_numbers(point, last_reading, first_reading, started_at, latest)
        ids = {} if point.get("source") == "automated" else {"last_id": new_id(), "first_id": new_id()}
        if latest and latest["on"] == day and meter_life.face(latest) == last:
            ids.pop("last_id", None)  # recorded already, that day
        self._emit("point.meter_replaced", {
            "id": new_id(), "point_id": point["id"], "on": day, "last_reading": last, "first_reading": first,
            "started_at": start, "note": _text(note, "note"), "by": self.actor, **ids})
        return self.point(point["id"])

    def correct_meter_replacement(self, point_id: str, replacement_id=None, last_reading=None, first_reading=None,
                                  started_at=None, reason="") -> dict:
        """Put a meter replacement's numbers right (the latest one, unless ``replacement_id`` names
        another): the life since moves with them."""
        point = self._counter_for_swap(point_id)
        swap = self._swap(point, replacement_id)
        i = point["swaps"].index(swap)
        why = _text(reason, "reason", required=True)
        rows = [r for r in _readings(self.s, self.org, point, self.tz)
                if r.get("id") not in (swap.get("last_id"), swap.get("first_id"))]
        manual = point.get("source") != "automated"
        old = [r for r in rows if (r.get("meter") or 0) == i and r["on"] <= swap["on"]] if manual else []
        new = [r for r in rows if (r.get("meter") or 0) == i + 1] if manual else []
        given = {k: swap[at] if v in (None, "") else v for k, at, v in (
            ("last", "last", last_reading), ("first", "first", first_reading), ("start", "start", started_at))}
        last, first, start = self._swap_numbers(point, given["last"], given["first"], given["start"],
                                                old[-1] if old else None)
        if new and first > meter_life.face(new[0]):
            raise Invalid(f"The new meter read {meter_life.face(new[0]):,.10g} on {_short_day(new[0]['on'])}: its first "
                          "reading can't be higher.")
        if (last, first, start) == (swap["last"], swap["first"], swap["start"]):
            raise Invalid("Those are the numbers it has: give the right last_reading, first_reading or started_at.")
        if not manual:
            done = next((t for t in self.s.nodes(self.org, "Task") if (t.get("last_done") or "") >= swap["on"]
                         and (_task_point(self.s, self.org, t) or {}).get("id") == point["id"]), None)
            if done is not None:
                raise Invalid(f"{done['name']} has been done since, at a reading from the feed. Set what it was last "
                              "done at instead.")
        self._emit("point.meter_replacement_corrected", {
            "id": swap["id"], "point_id": point["id"], "last_reading": last, "first_reading": first,
            "started_at": start, "corrected_on": self.today(), "reason": why, "by": self.actor})
        return self.point(point["id"])

    def undo_meter_replacement(self, point_id: str, reason="") -> dict:
        """Take back the latest meter replacement, recorded by mistake, before the new meter was read again."""
        point = self._counter_for_swap(point_id)
        swap = self._swap(point, None)
        why = _text(reason, "reason", required=True)
        since = next((r for r in _readings(self.s, self.org, point, self.tz) if r["on"] >= swap["on"]
                      and "face" in r and r.get("id") != swap.get("first_id")
                      and (r.get("id") or r["on"] > swap["on"])), None)
        if since is not None:
            raise Invalid(f"The new meter has been read since ({since['face']:,.10g} on {_short_day(since['on'])}), so the "
                          "replacement stays. Correct its numbers instead" +
                          (", or strike out those readings first." if since.get("id") else "."))
        self._emit("point.meter_replacement_undone", {"id": swap["id"], "point_id": point["id"], "on": self.today(),
                                                      "reason": why, "by": self.actor})
        return self.point(point["id"])

    def _fed_now(self, point: dict, latest: dict) -> dict:
        """A feed's latest reading, as point's read holds it: {value (life), at, face}. The new meter's first
        reading when it has been replaced since."""
        if not point.get("swaps"):
            return {"value": latest["value"], "at": latest["t"], "face": latest["value"]}
        day = time_zones.day_of(datetime.fromisoformat(latest["t"]), self.tz)
        now = meter_life.fed(point, [{"on": day, "value": latest["value"], "at": latest["t"]}])[-1]
        return {"value": now["value"], "at": now.get("at") or now["on"], "face": meter_life.face(now)}

    def _fed_life(self, point: dict, latest: dict) -> float:
        return self._fed_now(point, latest)["value"]

    def _meter_marks(self, r: dict) -> dict:
        """What a reading in a point's list says once the meter was replaced: life (what it comes to), and
        meter_replaced (last: the old meter's last; first: the new one's first)."""
        return ({"life": meter_life.life_value(r)} if r.get("offset") else {}) | (
            {"meter_replaced": "last" if r.get("swap_end") else "first"} if r.get("swap") else {})

    @staticmethod
    def _not_a_swap(r: dict) -> None:
        if r.get("swap"):
            raise Invalid("That reading is part of a meter replacement: correct the replacement, or undo it "
                          "(Meter replaced, on the measurement).")

    def _counter_for_swap(self, point_id) -> dict:
        point = self._live_point(str(point_id or ""))
        if point.get("kind", "counter") != "counter" or point.get("derived"):
            raise Invalid(f"{point['name']} doesn't count use, so its readings may go down: record what the new one "
                          "reads as any other reading.")
        return point

    def _swap(self, point: dict, swap_id) -> dict:
        swaps = point.get("swaps") or []
        if not swaps:
            raise Invalid(f"{point['name']}'s meter has not been replaced.")
        found = swaps[-1] if swap_id in (None, "") else next((x for x in swaps if x["id"] == str(swap_id)), None)
        if found is None:
            raise Invalid(f"{point['name']} has no meter replacement with id {swap_id}: point's meter.replaced lists "
                          "them.")
        return found

    def _swap_numbers(self, point, last, first, start, latest) -> tuple[float, float, float]:
        last = _number(last, "last_reading", 0, MAX_AMOUNT)
        if first in (None, ""):
            raise Invalid("Give first_reading: what the new meter reads.")
        first = _number(first, "first_reading", 0, MAX_AMOUNT)
        start = 0.0 if start in (None, "") else _number(start, "started_at", 0, MAX_AMOUNT)
        if latest is not None and last < meter_life.face(latest):
            raise Invalid(f"The old meter read {meter_life.face(latest):,.10g} on {_short_day(latest['on'])}: its last "
                          "reading can't be lower.")
        if start > first:
            raise Invalid(f"The new meter can't have read {start:,.10g} when it was fitted and {first:,.10g} after: give what "
                          "it read when it was fitted in started_at (0 for a new one).")
        return last, first, start
