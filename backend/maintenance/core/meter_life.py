"""A counter whose meter has been replaced (Dec 2026): what each reading is in the life of what it measures.

An old meter at 9,000 h, replaced by one reading 3 h: 9,003 h of life. A Reading node keeps ``value``, what
the meter showed; one from a later meter also carries ``meter`` (1 for the second meter, 2 for the third)
and ``offset``, what to add. Everything worked out from readings goes by life (``_readings`` and
``_manual_readings`` give it as ``value``, with what the meter showed as ``face``); what people read and
type stays what the meter shows.

The point's ``swaps`` [{id, on, last, first, start, offset}] are its replacements, oldest first: the old
meter's last reading, the new one's first, what the new one read when it was new to this (``start``), and
the offset of its readings. The events are in backend/maintenance/meter_swap.py. This module imports
nothing of the maintenance package's, so core/measurements.py can use it.
"""

from __future__ import annotations


def life(row: dict) -> dict:
    """A reading as life: itself, unless it was read on a later meter."""
    offset = row.get("offset")
    if not offset or "face" in row:
        return row
    return {**row, "face": row["value"], "value": _add(row["value"], offset)}


def life_value(row: dict) -> float:
    return life(row)["value"]


def face(row: dict) -> float:
    """What the meter showed."""
    return row.get("face", row["value"])


def time_of_day(row: dict) -> str:
    """What orders a day's readings of one meter: the time, "" when it isn't known, and an old meter's last
    reading after them all."""
    return row.get("at") or ("~" if row.get("swap_end") else "")


def _add(a: float, b: float) -> float:
    return round(float(a) + float(b), 6)


def with_offsets(swaps: list[dict]) -> list[dict]:
    """The swaps with each new meter's offset: the life when it was fitted less what it read then."""
    out, so_far = [], 0.0
    for swap in swaps:
        so_far = _add(_add(swap["last"], so_far), -swap["start"])
        out.append({**swap, "offset": so_far})
    return out


def meter_on(point: dict, day: str, before_swap: str | None = None) -> int:
    """Which meter a reading taken on ``day`` is from: 0 the first. On a day the meter was replaced, the
    new one (``before_swap``, a swap's id: as before that swap)."""
    swaps = point.get("swaps") or []
    if before_swap is not None:
        swaps = swaps[:next((i for i, s in enumerate(swaps) if s["id"] == before_swap), len(swaps))]
    return sum(1 for s in swaps if s["on"] <= day)


def reading_marks(point: dict, meter: int) -> dict:
    """What a Reading node carries for the meter it's from ({} for a point's first)."""
    if not meter:
        return {}
    return {"meter": meter, "offset": point["swaps"][meter - 1]["offset"]}


def fed(point: dict, rows: list[dict]) -> list[dict]:
    """A feed's daily readings as life. The day a meter was replaced has one reading, from whichever
    meter's own value it's nearer; before the new meter's feed starts, that day is its first reading."""
    swaps = point.get("swaps") or []
    if not swaps:
        return rows
    out = {}
    for row in rows:
        n = meter_on(point, row["on"])
        if n and swaps[n - 1]["on"] == row["on"]:
            swap = swaps[n - 1]
            if abs(row["value"] - swap["last"]) <= abs(row["value"] - swap["first"]):
                continue  # still the old meter's: the replacement's own reading stands for the day
        out[row["on"]] = life({**row, "offset": swaps[n - 1]["offset"]}) if n else row
    if rows:
        for swap in swaps:
            if rows[0]["on"] <= swap["on"]:
                out.setdefault(swap["on"], life({"on": swap["on"], "value": swap["first"], "offset": swap["offset"]}))
    return [out[day] for day in sorted(out)]
