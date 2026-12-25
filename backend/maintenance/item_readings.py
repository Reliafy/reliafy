"""The meters of the items built from a product's design, read and entered many at a time.

An item built from a design has its own copy of the design's positions (products.py), so its counters and their
readings are its own. Two ways in for a whole fleet's, both all or nothing:

* the design's Readings table (``table`` and ``save``): the items down, their meters across, typed or pasted;
* the tree sheet (hierarchy.py): rows whose ID or Path is a built item's position, on its Built items sheet or
  among the Hierarchy rows, take their Counter, Reading and Read on alone (``Built``). The design says what
  positions an item has, so nothing else in those rows is read.

What a reading typed against a counter does is one rule here (``step``), for these and for the sheet's other rows.
"""

from __future__ import annotations

from backend.codes import near_name
from backend.maintenance.core import meter_life as _meter_life
from backend.maintenance.service import (
    USAGE_UNITS, Invalid, Maintenance, _is_calendar, _norm_unit, _readings, dated,
)

SEP = " > "
#: The Built items sheet's columns: (field, heading, what it is).
BUILT_COLUMNS = [
    ("id", "ID", "Reliafy's id for the position. Leave it as exported: it's how a row finds its position."),
    ("path", "Path", "The built item, then where the part sits in it (Forklift · FL-03 > Mast). An item's serial "
                     "does for its name (FL-03 > Mast). It's read to find the position, never to move it."),
    ("serial", "Item serial", "The built item's serial number, for reference."),
    ("counter", "Counter", "What the meter counts, its unit (hours, cycles, km, starts). With a Reading, a counter "
                           "read by hand is added where the position has none in that unit."),
    ("reading", "Reading", "What it reads, a number (3000). Blank: left as it is."),
    ("read_on", "Read on", "When it was read: a date (2026-12-06). Blank: the day of the import. Change it with a "
                           "new reading: one dated on or before the counter's last is left alone."),
]
MAX_METERS = 40  # the table's columns; past it, the parts with a life and no counter yet are left out first
MAX_CELLS = 5_000  # readings saved in one go
#: What says a row means a position of its own, not a built item's: a sheet's rows of new assets.
_ITS_OWN = ("tag", "position_class", "description", "location", "item", "item_id")


def _squash(text) -> str:
    return " ".join(str(text or "").split())


def _fold(parts) -> tuple:
    return tuple(_squash(p).casefold() for p in parts)


def shown(m: Maintenance, point: dict) -> list[dict]:
    """A counter's readings as the meter on it now showed them. What's typed is what a meter shows, so once the
    meter has been replaced the old one's readings aren't compared with it."""
    rows = _readings(m.s, m.org, point, m.tz)
    now = (rows[-1].get("meter") or 0) if rows else 0
    return [{**x, "value": _meter_life.face(x)} for x in rows if (x.get("meter") or 0) == now]


def step(m: Maintenance, point: dict | None, c: dict, retyped: bool = False) -> dict:
    """What a reading ``c`` ({value, on}) does against the counter it's typed for (None: there's none in its
    unit yet): {action, problem, note, reading}. The action is add (a counter, with it), read (a reading on
    the counter), correct (``retyped``: the reading of that same day, typed again; ``reading`` is the one it
    corrects) or None (it's there already, or it's left alone, as the note says)."""
    out: dict = {"action": None, "problem": None, "note": None, "reading": None}
    if point is None:
        return out | {"action": "add"}
    if point.get("source") == "automated":
        return out | {"note": f"{point['name']} is read by a feed: its reading is left alone."}
    if point.get("derived"):
        return out | {"note": f"{point['name']} is worked out from a signal channel: its reading is left alone."}
    readings = shown(m, point)
    last = readings[-1] if readings else None
    if last is not None and any(x["on"] == c["on"] and float(x["value"]) == c["value"] for x in readings):
        return out
    if retyped and last is not None and last["on"] == c["on"]:
        if last.get("swap"):
            return out | {"problem": f"{point['name']}'s meter was replaced on {c['on']}, reading "
                                     f"{float(last['value']):g}: correct that on the counter itself, or give a later day."}
        before = [x for x in readings if x["on"] < c["on"]]
        if before and c["value"] < float(before[-1]["value"]):
            return out | {"problem": _below(point, c, before[-1])}
        return out | {"action": "correct", "reading": last["id"]}
    if last is None or last["on"] < c["on"]:
        if last is not None and c["value"] < float(last["value"]):
            return out | {"problem": _below(point, c, last)}
        return out | {"action": "read"}
    text = (f"{point['name']} already has a reading on or after {c['on']} ({float(last['value']):g} on {last['on']}): "
            "this one is left alone.")
    return out | ({"problem": f"{point['name']} was read on {last['on']} ({float(last['value']):g}), after "
                              f"{c['on']}: give the day this one was read."} if retyped else {"note": text})


def _below(point: dict, c: dict, last: dict) -> str:
    return (f"Reading {c['value']:g} is below {point['name']}'s last ({float(last['value']):g} on {last['on']}): a "
            "counter only goes up. If its meter was replaced, record that first (Meter replaced).")


def write(m: Maintenance, position_id: str, c: dict) -> None:
    """Record a checked reading: ``c`` is {unit, value, on, action, point, reading}."""
    if c["action"] == "correct":
        m.correct_reading(c["reading"], value=c["value"], reason="Typed again for the same day")
        return
    point = c.get("point")
    if c["action"] == "add":
        point = m.add_point(position_id, "", kind="counter", unit=c["unit"])["id"]
    m.record_reading(point, c["value"], on=c["on"])


def use_unit(text) -> str | None:
    """A unit of use as counters keep it (hours, km), or None for calendar time or nothing."""
    unit = _norm_unit(str(text or "").strip()) if str(text or "").strip() else ""
    return unit if unit and not _is_calendar(unit) else None


class Meters:
    """The workspace's counters by where they are, in one read."""

    def __init__(self, m: Maintenance):
        self.m = m
        points = {p["id"]: p for p in m.s.nodes(m.org, "MeasurementPoint")
                  if p.get("kind") == "counter" and not p.get("retired")}
        self.on: dict[str, list[dict]] = {}
        for src, dst in m.s.pairs(m.org, "ON"):
            if src in points:
                self.on.setdefault(dst, []).append(points[src])
        for held in self.on.values():
            held.sort(key=lambda p: (p.get("source") == "automated", p["name"].lower(), p["id"]))

    def at(self, position_id: str) -> list[dict]:
        """The counters of a position, then those of the item fitted there now."""
        fitted = self.m._top_item(position_id)
        return self.on.get(position_id, []) + (self.on.get(fitted["id"], []) if fitted else [])

    def find(self, position_id: str, unit: str) -> dict | None:
        return next((p for p in self.at(position_id) if _norm_unit(p.get("unit")) == unit), None)

    def last(self, point: dict) -> dict | None:
        readings = shown(self.m, point)
        return readings[-1] if readings else None


def counted(m: Maintenance, position_id: str) -> bool:
    """Whether the items built from a position's design count their use: the design has a meter, or one of them a
    counter. Its items then have ages to fly a mission from, so a new one there starts as today."""
    top = m._top_of(position_id)
    if not top.get("design"):
        return False
    if m.design_meters(top["id"]):
        return True
    meters = Meters(m)
    return any(meters.at(pid) for t in m._built_tops(top["id"]) if not t.get("retired")
               for pid in m._unit_map(t["id"]).values())


def built_serials(m: Maintenance, position_id: str) -> list[str]:
    """The serials (a name where one has none) of the items built from a position's design, in order: a
    mission made on the design is worked out for each of them too. Empty where it's in no design."""
    top = m._top_of(position_id)
    if not top.get("design"):
        return []
    return sorted((m._built_serial(t) or t["name"] for t in m._built_tops(top["id"]) if not t.get("retired")), key=str.lower)


def _in_order(m: Maintenance, top_id: str) -> list[tuple[dict, list[str]]]:
    """A tree's live positions, each with its path from the top, a position before what's inside it."""
    out: list[tuple[dict, list[str]]] = []
    stack: list[tuple[str, list[str]]] = [(top_id, [])]
    seen = set()
    while stack:
        pid, above = stack.pop()
        node = m.s.node(m.org, pid)
        if pid in seen or node is None or node.get("retired"):
            continue
        seen.add(pid)
        path = [*above, node["name"]]
        out.append((node, path))
        inside = [c for c in m.s.inn(m.org, pid, "PART_OF") if c["label"] == "Position"]
        stack.extend((c["id"], path) for c in sorted(inside, key=lambda c: (c["name"].lower(), c["id"]), reverse=True))
    return out


def _life_units(m: Maintenance, fetch, pids: list[str]) -> dict[str, str]:
    """{position id: the unit of use its life in use counts (hours, km)}; calendar lives left out."""
    out: dict[str, str] = {}
    if fetch is None:
        return out
    for pid in pids:
        link = m.in_use_link(pid)
        doc = fetch(link["model_type"], link["model_id"]) if link and link["model_type"] == "model" else None
        unit = use_unit((doc.results or {}).get("unit")) if doc is not None else None
        if unit:
            out[pid] = unit
    return out


# ---- the design's Readings table -------------------------------------------------------------

def _product(m: Maintenance, product_id: str) -> dict:
    design = m._get(product_id, "Position")
    if not design.get("design"):
        raise Invalid(f"{design['name']} isn't a product.")
    return design


def table(m: Maintenance, fetch, product_id: str) -> dict:
    """Every built item's meters: {product, today, meters [{key, design_position_id, name, path, unit, whole}],
    left_out, items [{top_position_id, serial, name, cells {key: {position_id, value, on, fed}}}], design_meters
    (what the design gives each item: design_meters.py), parts [{id, path, unit}] (the design's positions, each
    with the unit its life counts)}.

    A meter is a design position and a unit of use: the whole item first (its own counter ages every part with
    none of its own), then each part with a counter on the design or on any item, or whose life counts use."""
    design = _product(m, product_id)
    meters = Meters(m)
    tree = _in_order(m, design["id"])
    tops = sorted((t for t in m._built_tops(design["id"]) if not t.get("retired")),
                  key=lambda t: (m._built_serial(t).lower(), t["name"].lower()))
    units = {t["id"]: m._unit_map(t["id"]) for t in tops}
    lives = _life_units(m, fetch, [p["id"] for p, _path in tree])
    given: dict[str, set] = {}  # the design's own meters: each item built gets them
    for x in m.design_meters(design["id"]):
        given.setdefault(x["position_id"], set()).add(x["unit"])
    wanted: list[dict] = []
    for p, path in tree:
        whole = p["id"] == design["id"]
        counted = given.get(p["id"], set()) | {_norm_unit(c.get("unit")) for c in meters.on.get(p["id"], [])}
        for t in tops:
            built = units[t["id"]].get(p["id"])
            counted |= {_norm_unit(c.get("unit")) for c in meters.at(built)} if built else set()
        by_life = set(lives.values()) if whole else {lives[p["id"]]} if p["id"] in lives else set()
        if whole and not (counted or by_life):
            by_life = {"hours"}
        for unit in sorted(counted | by_life, key=lambda u: (USAGE_UNITS.index(u) if u in USAGE_UNITS else 99, u)):
            wanted.append({"key": f"{p['id']}:{unit}", "design_position_id": p["id"], "name": p["name"],
                           "path": SEP.join(path[1:]), "unit": unit, "whole": whole, "counted": unit in counted})
    kept = wanted
    if len(wanted) > MAX_METERS:
        first = [w for w in wanted if w["whole"] or w["counted"]] + [w for w in wanted if not (w["whole"] or w["counted"])]
        keep = {w["key"] for w in first[:MAX_METERS]}
        kept = [w for w in wanted if w["key"] in keep]
    items = []
    for t in tops:
        cells = {}
        for w in kept:
            pid = units[t["id"]].get(w["design_position_id"])
            if not pid:
                continue  # the item hasn't this part
            point = meters.find(pid, w["unit"])
            last = meters.last(point) if point else None
            cells[w["key"]] = {"position_id": pid, "value": None if last is None else float(last["value"]),
                               "on": last and last["on"],
                               "fed": bool(point and (point.get("source") == "automated" or point.get("derived")))}
        items.append({"top_position_id": t["id"], "serial": m._built_serial(t), "name": t["name"], "cells": cells})
    return {"product": {"id": design["id"], "name": design["name"]}, "today": m.today(),
            "meters": [{k: v for k, v in w.items() if k != "counted"} for w in kept],
            "left_out": len(wanted) - len(kept), "items": items, "design_meters": m.design_meters(design["id"]),
            "parts": [{"id": p["id"], "path": SEP.join(path[1:]), "unit": lives.get(p["id"])} for p, path in tree]}


def save(m: Maintenance, product_id: str, readings, on=None) -> dict:
    """Record readings typed into the table: [{position_id, unit, value, on?}], ``on`` the day for those with
    none (today). Every one is checked first; with any problem nothing is written: {ok, saved, counters,
    problems [{position_id, unit, text}]}. A reading of a counter's last day, typed again, corrects it."""
    design = _product(m, product_id)
    if not isinstance(readings, list) or not readings:
        raise Invalid("Type at least one reading.")
    if len(readings) > MAX_CELLS:
        raise Invalid(f"At most {MAX_CELLS:,} readings at a time.")
    mine = {pid for t in m._built_tops(design["id"]) if not t.get("retired") for pid in m._unit_map(t["id"]).values()}
    meters = Meters(m)
    problems, ready, seen = [], [], set()
    for r in readings:
        pid, unit = str((r or {}).get("position_id") or ""), use_unit((r or {}).get("unit"))
        try:
            if pid not in mine:
                raise Invalid(f"That position isn't on an item built from {design['name']}.")
            if not unit:
                raise Invalid(f"A counter counts use, such as {', '.join(USAGE_UNITS[:4])}.")
            if (pid, unit) in seen:
                raise Invalid("This meter is given twice.")
            seen.add((pid, unit))
            c = {"unit": unit, "value": number(r.get("value")), "on": read_day(m, r.get("on") or on)}
        except Invalid as err:
            problems.append({"position_id": pid, "unit": unit or r.get("unit"), "text": str(err)})
            continue
        point = meters.find(pid, unit)
        found = step(m, point, c, retyped=True)
        text = found["problem"] or found["note"]
        if text:
            problems.append({"position_id": pid, "unit": unit, "text": text})
        elif found["action"]:
            ready.append((pid, c | {"action": found["action"], "point": point and point["id"],
                                    "reading": found["reading"]}))
    if problems:
        return {"ok": False, "saved": 0, "counters": 0, "problems": problems}
    m.check_limits()  # one change, however many events
    for pid, c in ready:
        write(m, pid, c)
    return {"ok": True, "saved": len(ready), "counters": sum(1 for _p, c in ready if c["action"] == "add"),
            "problems": []}


def number(value) -> float:
    try:
        out = float(str(value).replace(",", "").strip())
    except ValueError:
        raise Invalid(f"Reading '{value}' isn't a number.") from None
    if not 0 <= out < float("inf"):
        raise Invalid(f"Reading '{value}' must be 0 or more.")
    return out


def read_day(m: Maintenance, text) -> str:
    if text in (None, ""):
        return m.today()
    day, _ = dated(text, None, "Read on date", today=m.today())
    if day > m.latest_day():
        raise Invalid(f"Read on ({day}) is in the future.")
    return day


# ---- the tree sheet ------------------------------------------------------------------------------

class Row:
    """A sheet's row about a built item's position."""

    __slots__ = ("n", "sheet", "position_id", "counter")

    def __init__(self, n, sheet, position_id, counter):
        self.n, self.sheet, self.position_id, self.counter = n, sheet, position_id, counter


class Built:
    """The items built from designs, as the sheet finds them: by a position's ID, or by a path that starts with
    the item's name or its serial."""

    def __init__(self, m: Maintenance):
        self.m = m
        self.tops: dict[str, dict] = {}  # top position id -> {id, name, serial, product}
        for p in m.s.nodes(m.org, "Position"):
            if p.get("design") and not p.get("retired") and m._parent(p["id"]) is None:
                for t in m._built_tops(p["id"]):
                    if not t.get("retired"):
                        self.tops[t["id"]] = {"id": t["id"], "name": t["name"], "serial": m._built_serial(t),
                                              "product": p["id"], "product_name": p["name"]}
        self.named: dict[tuple, list[dict]] = {}
        self.serials: dict[tuple, list[dict]] = {}
        for t in self.tops.values():
            self.named.setdefault(_fold([t["name"]]), []).append(t)
            if t["serial"]:
                self.serials.setdefault(_fold([t["serial"]]), []).append(t)
        self._parts: dict[str, list[tuple[dict, list[str]]]] = {}

    def parts(self, top_id: str) -> list[tuple[dict, list[str]]]:
        if top_id not in self._parts:
            self._parts[top_id] = _in_order(self.m, top_id)
        return self._parts[top_id]

    def holds(self, position_id: str) -> bool:
        """Whether a position is a built item's (its top's, or a part's)."""
        node = self.m.s.node(self.m.org, position_id, "Position") if position_id else None
        return bool(node and not node.get("retired") and self.m._top_of(position_id)["id"] in self.tops)

    def item_of(self, first: str, own: set) -> dict | None:
        """The built item a path's first level names; None when none does. ``own``: the names the file gives
        rows of their own to (a new asset that happens to have a built item's serial)."""
        found = self.named.get(_fold([first])) or ([] if _fold([first]) in own else self.serials.get(_fold([first]), []))
        if len(found) > 1:
            raise Invalid(f"{len(found)} built items are {first}: start its Path with the item's whole name "
                          f"({found[0]['name']}), or give the ID column from an export.")
        return found[0] if found else None

    def place(self, item: dict, inside: list[str]) -> str:
        """The position at a path inside a built item: by the whole path, else by the part's name when only one
        has it."""
        if not inside:
            return item["id"]
        parts = [(p, path[1:]) for p, path in self.parts(item["id"])[1:]]
        hit = [p for p, path in parts if _fold(path) == _fold(inside)] or \
            [p for p, path in parts if len(inside) == 1 and _fold(path[-1:]) == _fold(inside)]
        if len(hit) == 1:
            return hit[0]["id"]
        where = SEP.join([item["name"], *inside])
        if hit:
            raise Invalid(f"{len(hit)} parts of {item['name']} are called {inside[-1]}: give the whole path "
                          f"({SEP.join([item['name'], *next(p for x, p in parts if x is hit[0])])}).")
        names = [SEP.join(path) for _p, path in parts]
        near = near_name(SEP.join(inside), names)
        if near:
            raise Invalid(f"{where} isn't a part of {item['name']}. Did you mean {SEP.join([item['name'], near])}?")
        listed = ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")
        raise Invalid(f"{where} isn't a part of {item['name']}, which was built from the design {item['product_name']}. "
                      f"{'Its parts: ' + listed if names else 'It has no parts'}. Add a part on the design, then apply "
                      "the change to the item.")


def take(plan, rows: list[tuple[int, dict]], cols: dict, sheet: str, split, theirs, only: bool = False) -> list:
    """The rows of ``rows`` that aren't about built items; those that are go to ``plan.built_rows``, or to its
    problems. ``split`` reads a path cell; ``theirs(id, parts)`` is whether the register has the position already.
    ``only``: the Built items sheet, where every row is one."""
    built, m = plan.built, plan.m
    rest = []

    def get(raw, f):
        return raw.get(cols[f], "") if f in cols else ""

    def parts_of(raw):
        return split(get(raw, "path")) or ([_squash(get(raw, "name"))] if get(raw, "name") and not get(raw, "parent_id")
                                           else [])

    own = set() if only else {_fold(parts_of(raw)) for _n, raw in rows
                              if len(parts_of(raw)) == 1 and any(get(raw, f) for f in _ITS_OWN)}
    for n, raw in rows:
        pid, parts = str(get(raw, "id") or ""), parts_of(raw)
        try:
            if not theirs(pid, parts) and (built.holds(pid) or only or parts):
                item = None if built.holds(pid) else built.item_of(parts[0], own) if parts else None
                at = pid if built.holds(pid) else built.place(item, parts[1:]) if item else None
                if at is None and only:
                    raise Invalid(f"{SEP.join(parts) or 'This row'} isn't an item built from a design. Its Path starts "
                                  "with a built item's name or serial; other positions go on the Hierarchy sheet.")
                if at is not None:
                    plan.built_rows.append(Row(n, sheet, at, _cells(m, built, at, raw, get)))
                    if not only and any(get(raw, f) for f in (*_ITS_OWN, "installed_on")):
                        plan.built_extra += 1
                    continue
        except Invalid as err:
            plan.problem(sheet, n, str(err).rstrip(".") + ".")
            continue
        rest.append((n, raw))
    return rest


def _cells(m: Maintenance, built: Built, pid: str, raw: dict, get) -> dict | None:
    """A built item's row: {unit, value, on}, or None with no reading in it (a blank one is left as it is)."""
    unit_text, value = str(get(raw, "counter") or "").strip(), str(get(raw, "reading") or "").strip()
    if not value:
        return None
    if not unit_text:
        held = [p for p in m.s.inn(m.org, pid, "ON") if p["label"] == "MeasurementPoint" and p.get("kind") == "counter"
                and not p.get("retired")]
        if len(held) != 1:
            raise Invalid("Say what the reading counts in Counter (hours, km).")
        unit_text = held[0].get("unit") or ""
    unit = use_unit(unit_text)
    if not unit:
        raise Invalid(f"Counter '{unit_text}' isn't a unit of use: a counter counts use, such as "
                      f"{', '.join(USAGE_UNITS[:4])}.")
    return {"unit": unit, "value": number(value), "on": read_day(m, get(raw, "read_on"))}


def check_rows(plan) -> None:
    """Each built item's row against the counters there: its action, or a problem, or a note."""
    if not plan.built_rows:
        return
    meters = Meters(plan.m)
    seen: dict[tuple, int] = {}
    for r in plan.built_rows:
        c = r.counter
        if not c:
            continue
        key = (r.position_id, c["unit"])
        if key in seen:
            plan.problem(r.sheet, r.n, f"Row {seen[key]} gives this meter's reading too.")
            continue
        seen[key] = r.n
        point = meters.find(r.position_id, c["unit"])
        found = step(plan.m, point, c)
        if found["problem"]:
            plan.problem(r.sheet, r.n, found["problem"])
        elif found["note"]:
            plan.note(r.sheet, r.n, found["note"] + ("" if "feed" in found["note"] or "signal" in found["note"]
                                                     else " For a new reading, change its Read on too."))
        c |= {"action": found["action"], "point": point and point["id"]}


def export_rows(m: Maintenance, fetch=None, position_id: str | None = None) -> list[dict]:
    """The Built items sheet's rows: every built item's positions, one row for each counter read by hand with its
    last reading, or one row with the unit its life counts (when it has one) and the reading blank to fill in.
    With position_id: a built item's branch, or every item built from the design it's in."""
    built = Built(m)
    tops = sorted(built.tops.values(), key=lambda t: (t["product_name"].lower(), t["serial"].lower(), t["name"].lower()))
    inside = None
    if position_id:
        top = m._top_of(position_id)
        if top["id"] in built.tops:
            tops, inside = [built.tops[top["id"]]], {p["id"] for p in m._tree_positions(position_id)}
        else:
            tops = [t for t in tops if t["product"] == top["id"]]
    meters = Meters(m)
    units: dict[str, str] = {}  # design position id -> the unit its life counts
    looked: set[str] = set()
    rows = []
    for t in tops:
        parts = built.parts(t["id"])
        ask = [p["design_position_id"] for p, _path in parts if p.get("design_position_id") not in (None, *looked)]
        looked.update(ask)
        units |= _life_units(m, fetch, [x for x in ask if m.s.node(m.org, x)])
        for p, path in parts:
            if inside is not None and p["id"] not in inside:
                continue
            base = {"id": p["id"], "path": SEP.join(path), "serial": t["serial"], "counter": "", "reading": "",
                    "read_on": ""}
            held = [c for c in meters.at(p["id"]) if c.get("source") != "automated" and not c.get("derived")]
            for c in held:
                last = meters.last(c)
                rows.append(base | {"counter": c.get("unit") or "", "reading": f"{float(last['value']):.12g}" if last else "",
                                    "read_on": last["on"] if last else ""})
            if not held:
                rows.append(base | {"counter": units.get(p.get("design_position_id") or "", "")})
    return rows
