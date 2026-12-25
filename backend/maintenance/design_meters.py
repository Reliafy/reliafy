"""The meters on a product's design (Dec 2026): the counters each item built from it gets.

A design isn't run, so it has no counter and no readings of its own. It says which counters an item has: an hour
meter on the whole truck, one on the engine. A build (``products.build_item``), and a part a design change adds to
the items built already (``design_apply``), puts a counter read by hand on the item's position for each: its own
from then on, as its fitments and failure reports are.

Two events, on a node of their own (label DesignMeter, a HAS_METER edge from the design position), so nothing that
reads measuring points meets one:

* ``design.meter_added {id, position_id, name, unit, on}``;
* ``design.meter_removed {id, on}``: the items built from now on don't get it; those built keep theirs.

What a build adds is an ordinary ``point.added``.
"""

from __future__ import annotations

from backend.maintenance.core import errors as _errors
from backend.maintenance.core import helpers as _helpers
from backend.maintenance.core import measurements as _measurements
from backend.maintenance.store import GraphStore, new_id

MAX_DESIGN_METERS = 60  # on one design


def _meter_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "DesignMeter", {"position_id": p["position_id"], "name": p["name"], "unit": p["unit"],
                                             "created": p["on"]})
    s.put_edge(org, "HAS_METER", p["position_id"], p["id"])


def _meter_removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": p["on"]})


PROJECTORS = {"design.meter_added": _meter_added, "design.meter_removed": _meter_removed}


def meter_name(unit: str) -> str:
    return "Hour meter" if unit == "hours" else f"{unit[:1].upper()}{unit[1:]} counter"


class DesignMeterOps:
    """Methods added to ``Maintenance``."""

    def _design_meters_on(self, position_id: str) -> list[dict]:
        held = [x for x in self.s.out(self.org, position_id, "HAS_METER") if not x.get("removed")]
        return sorted(held, key=lambda x: (x["unit"], x["name"].lower(), x["id"]))

    def design_meters(self, product_id: str) -> list[dict]:
        """A design's meters, the whole item's first: [{id, position_id, position, whole, name, unit}]."""
        design = self._get(product_id, "Position")
        if not design.get("design"):
            raise _errors.Invalid(f"{design['name']} isn't a product.")
        return [{"id": x["id"], "position_id": p["id"], "position": p["name"], "whole": p["id"] == design["id"],
                 "name": x["name"], "unit": x["unit"]}
                for p in self._tree_positions(design["id"]) if not p.get("retired")
                for x in self._design_meters_on(p["id"])]

    def add_design_meter(self, product_id: str, position_id=None, unit=None, name=None) -> list[dict]:
        """Give each item built from the design from now on a counter: on a position of the design (the whole
        item when none is given), in a unit of use."""
        design = self._live_design(product_id)
        position = self._get(str(position_id or design["id"]), "Position")
        if position.get("retired") or self._top_of(position["id"])["id"] != design["id"]:
            raise _errors.Invalid(f"{position['name']} isn't a part of {design['name']}'s design.")
        text = _helpers._text(unit, "unit")[:20]
        unit = _measurements._norm_unit(text)
        if not unit or _measurements._is_calendar(unit):
            raise _errors.Invalid(f"A counter counts use, e.g. {', '.join(_measurements.USAGE_UNITS[:4])}.")
        if any(x["unit"] == unit for x in self._design_meters_on(position["id"])):
            raise _errors.Invalid(f"{position['name']} has a meter in {unit} already.")
        if len(self.design_meters(design["id"])) >= MAX_DESIGN_METERS:
            raise _errors.Invalid(f"At most {MAX_DESIGN_METERS} meters on a design.")
        self._emit("design.meter_added", {"id": new_id(), "position_id": position["id"], "unit": unit,
                                          "name": _helpers._text(name, "meter's name") or meter_name(unit),
                                          "on": self.today()})
        return self.design_meters(design["id"])

    def remove_design_meter(self, product_id: str, meter_id: str) -> list[dict]:
        """Take a meter off the design. The items built already keep their counters and readings."""
        design = self._live_design(product_id)
        if not any(x["id"] == meter_id for x in self.design_meters(design["id"])):
            raise _errors.NotFound(f"Meter {meter_id}")
        self._emit("design.meter_removed", {"id": meter_id, "on": self.today()})
        return self.design_meters(design["id"])

    def _copy_design_meters(self, mapping: dict[str, str]) -> int:
        """Built positions take their design positions' meters, each a counter read by hand with no reading
        yet. ``mapping``: design position id -> built."""
        made = 0
        for src_id, dst_id in mapping.items():
            for x in self._design_meters_on(src_id):
                self._emit("point.added", {
                    "id": new_id(), "position_id": dst_id, "kind": "counter", "source": "manual", "tag": "",
                    "unit": x["unit"], "name": x["name"], "alarm_above": None, "alarm_below": None,
                    "on": self.today()})
                made += 1
        return made
