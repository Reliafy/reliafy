"""Maintenance: items, fitments and placements."""

from __future__ import annotations

from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import FIT_DATE_NEEDED, UNKNOWN, _check_order, _end_reason, dated
from backend.maintenance.core.errors import Invalid, work_management_on, work_orders_off
from backend.maintenance.core.helpers import _day, _text
from backend.maintenance.core import limits as _limits


class ItemOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: items, fitments and placements."""

    # ---- items, fitments, placements --------------------------------------------

    def create_item(self, name, serial="", part_number="", manufacturer="", notes="", model="",
                    nameplate=None, part_id=None, **details) -> dict:
        """A new item. ``details``: any of ITEM_DETAILS (dates, replacement cost,
        warranty), as update_item takes them. part_id: the catalogue part (make and
        model) it is; its name, part number and manufacturer fill in any not given,
        and it takes the part's item class unless it's given its own."""
        details = {k: v for k, v in details.items() if k in self.ITEM_DETAILS and v not in (None, "", {})}
        for key, value in details.items():
            self.ITEM_DETAILS[key](value, self.today())  # checked before anything is written
        part = self._live_part(part_id) if part_id else None
        if part:
            name = name or part["name"]
            part_number = part_number or part["part_number"]
            manufacturer = manufacturer or part.get("manufacturer", "")
        self._quota("Item", _limits.MAX_ITEMS)
        iid = new_id()
        self._emit("item.created", {
            "id": iid, "name": _text(name, "item's name", required=True), "serial": _text(serial, "serial"),
            "part_number": _text(part_number, "part number"), "manufacturer": _text(manufacturer, "manufacturer"),
            "model": _text(model, "model"), "notes": _text(notes, "notes"), "on": self.today(),
        } | ({"part_id": part["id"]} if part else {}))
        if nameplate or details:
            self.update_item(iid, nameplate=nameplate, **details)
        return self._get(iid, "Item")

    def _item_from(self, item_id=None, new_item=None) -> str:
        if item_id:
            self._live_item(item_id)
            if self._current_fitment_of_item(item_id):
                raise Invalid("That item is already fitted somewhere. Remove it there first.")
            return item_id
        if new_item:
            return self.create_item(**{k: new_item.get(k) for k in
                                       ("name", "serial", "part_number", "manufacturer", "notes", "model",
                                        "nameplate", "part_id", *self.ITEM_DETAILS)})["id"]
        raise Invalid("Say which item: an existing one, or a new one with a name.")

    def place_item(self, item_id: str, location_id: str, on=None) -> dict:
        """Record where an item that isn't fitted is from ``on`` (a spare in a store,
        one away at a repairer): today with no date, never before it got where it is
        now or came out of its last position. A fitted item is where its position
        is: set the position's location instead."""
        item = self._live_item(item_id)
        self._guard_design_location(self._live_location(location_id), "items")
        fitted = self._current_fitment_of_item(item_id)
        if fitted:
            position = self.s.out(self.org, fitted["id"], "AT")[0]
            where = self._location_view(position["id"])
            raise Invalid(f"{item['name']} is fitted to {position['name']}, so it is where that position is"
                          f"{' (' + where['display'] + ')' if where else ' (no location set yet)'}. Set the "
                          "position's location instead (its location_id), or remove the item "
                          "first if it has left the position.")
        here = next((p for p in self.s.out(self.org, item_id, "IN")
                     if p["label"] == "Placement" and p.get("to") is None), None)
        last = self._last_removal(item_id)
        if on in (None, ""):
            day = max(self.today(), here["from"] if here else "", last["to"] if last else "")
        else:
            day = _day(on, today=self.today())
            if here and day < here["from"]:
                where = self.s.out(self.org, here["id"], "AT")
                raise Invalid(f"It has been at {where[0]['name'] if where else 'its location'} since {here['from']}; "
                              "a move can't be dated before that.")
            if last and day < last["to"]:
                position = self.s.out(self.org, last["id"], "AT")[0]
                raise Invalid(f"It came out of {position['name']} on {last['to']}; it can't be placed before that.")
        self._emit("item.placed", {"item_id": item_id, "location_id": location_id,
                                   "placement_id": new_id(), "on": day})
        return self.item(item_id)

    def adopt_placements(self, dry_run: bool = True) -> dict:
        """A one-off tidy-up for placements recorded on fitted items, from before a
        fitted item was simply where its position is. Each fitted item placed while
        fitted (no earlier than it went in) gives its position that location, when the
        position has none set on it and doesn't already inherit that one. Placements
        made before the item went in (where a spare was kept) are left alone, as are
        positions with a location of their own. dry_run: only say what would change."""
        changes, skipped = [], []
        for item in sorted(self.s.nodes(self.org, "Item"), key=lambda i: i["name"].lower()):
            fitment = self._current_fitment_of_item(item["id"])
            here = fitment and max((p for p in self.s.out(self.org, item["id"], "IN")
                                    if p["label"] == "Placement" and p.get("to") is None),
                                   key=lambda p: p["from"], default=None)
            placed = here and self.s.out(self.org, here["id"], "AT")
            if not placed:
                continue
            position = self.s.out(self.org, fitment["id"], "AT")[0]
            entry = {"item": {"id": item["id"], "name": item["name"]},
                     "position": {"id": position["id"], "name": position["name"]},
                     "placed_at": {"id": placed[0]["id"], "name": placed[0]["name"]}, "placed_on": here["from"]}
            own, (now, _) = self._own_location(position["id"]), self._located(position["id"])
            if here["from"] < fitment["from"]:
                skipped.append({**entry, "why": "placed before it was fitted (where it was kept before)"})
            elif own:
                skipped.append({**entry, "why": f"the position has its own location already: {own['name']}"
                                if own["id"] != placed[0]["id"] else "the position is already there"})
            elif now and now["id"] == placed[0]["id"]:
                skipped.append({**entry, "why": "the position already inherits that location"})
            else:
                changes.append({**entry, "location_now": now and {"id": now["id"], "name": now["name"]}})
        if not dry_run:
            for change in changes:
                self.update_position(change["position"]["id"], location_id=change["placed_at"]["id"])
        return {"dry_run": dry_run, "changes": changes, "skipped": skipped}

    def _fitments_at(self, position_id: str) -> list[dict]:
        return [f for f in self.s.inn(self.org, position_id, "AT") if f["label"] == "Fitment" and not f.get("voided")]

    def _fitments_of(self, item_id: str) -> list[dict]:
        return [f for f in self.s.out(self.org, item_id, "IN") if f["label"] == "Fitment" and not f.get("voided")]

    def _need_work_management(self) -> None:
        """Refuse where work orders are turned off (on the deployment, or in this workspace)."""
        if not work_management_on(self):
            raise work_orders_off(self)

    def current_fitment(self, position_id: str) -> dict | None:
        return next((f for f in self._fitments_at(position_id) if f.get("to") is None), None)

    def _current_fitment_of_item(self, item_id: str) -> dict | None:
        return next((f for f in self._fitments_of(item_id) if f.get("to") is None), None)

    def fit(self, position_id: str, item_id=None, new_item=None, on=None, from_precision=None,
            date_unknown=False, require_date=False) -> dict:
        """Fit an item to an empty position (a first install, or after a removal).
        ``on`` may be known only roughly: "2022", "2022-03", or a day with
        from_precision estimated. ``date_unknown`` (or from_precision "unknown"): when it went
        in isn't known; recorded as on or before ``on`` (today if not given), never as new.
        ``require_date``: refuse a fit with neither a date nor date_unknown (the API, the
        tree import and the Fit form; code fitting something made today needn't)."""
        self._get(position_id, "Position")
        self._not_a_design(position_id)
        if self.current_fitment(position_id):
            raise Invalid("Something is already fitted here. Replace it through a work order, "
                          "or remove it first." if work_management_on(self) else
                          "Something is already fitted here. Remove it first (saying how it ended), "
                          "then fit the new one.")
        if from_precision == UNKNOWN:
            date_unknown, from_precision = True, None
        if date_unknown:
            day, precision = dated(on, None, "fitted date", today=self.today())[0], UNKNOWN
        else:
            if require_date and not str(on or "").strip():
                raise Invalid(FIT_DATE_NEEDED)
            day, precision = dated(on, from_precision, "fitted date", today=self.today())
        iid = self._item_from(item_id, new_item)
        self.note_done_before_fit(position_id, day)  # keep tasks read it back (restart.py)
        self._emit("item.fitted", {"fitment_id": new_id(), "item_id": iid, "position_id": position_id, "on": day,
                                   "task_readings": self._renewal_readings(position_id, day)}
                   | ({"from_precision": precision} if precision != "exact" else {}))
        if precision != UNKNOWN:
            self._restart_after_fit(position_id, day)  # packaged tasks set to restart (restart_links.py)
        return self.position(position_id)

    def replace(self, position_id: str, on=None, reason=None, failure_mode_id=None, failure_mode_text=None,
                item_id=None, new_item=None, notes="") -> dict:
        """Replace the fitted item: a renewal (the Explorer's Replace…). The old item comes out on
        ``on`` with how it ended (reason failure, naming its mode by id or in words, planned or
        other: a mode with no reason is a failure) and the new one (item_id, or new_item; with
        neither, a new item named after what it replaces) goes in the same day, renewing the
        position's tasks. With work management on it's recorded as work orders record it: a work
        order on the position, closed at once with a replace action (so the history says what was
        done, as every work-order action does); off, as a removal and a fit."""
        self._get(position_id, "Position")
        self._not_a_design(position_id)
        current = self.current_fitment(position_id)
        if current is None:
            raise Invalid("Nothing is fitted here to replace: fit an item instead.")
        day, _ = dated(on, None, "replacement date", today=self.today())
        _check_order(current["from"], current.get("from_precision"), day, "exact")
        ref = self._mode_ref(position_id, failure_mode_id, failure_mode_text)
        reason = _end_reason(reason, ref)
        new_item = {k: v for k, v in (new_item or {}).items() if v not in (None, "")} or None
        if not item_id and not (new_item or {}).get("name"):
            new_item = {**(new_item or {}), "name": self._replacement_name(position_id)}
        if item_id:
            self._get(item_id, "Item")
        if work_management_on(self):
            old = self.s.inn(self.org, current["id"], "IN")
            title = f"Replace {old[0]['name'] if old else 'the item'}"[:200]
            wo = self.open_work_order(position_id, title, type="corrective" if reason == "failure" else "preventive",
                                      notes=notes, opened=day)
            action = {"kind": "replace", "reason": reason, "failure_mode_id": failure_mode_id or None,
                      "failure_mode_text": failure_mode_text or None, "item_id": item_id or None, "new_item": new_item}
            self.replacing.add(wo["id"])  # what went in is recorded: no rule on closing a job holds it
            try:
                self.close_work_order(wo["id"], actions=[action], on=day, notes=notes)
            except Invalid:
                self.cancel_work_order(wo["id"], "Replacement not recorded")
                raise
            finally:
                self.replacing.discard(wo["id"])
            return self.position(position_id)
        self.remove(position_id, day, reason, failure_mode_id, failure_mode_text)
        return self.fit(position_id, item_id, None if item_id else new_item, day)

    def remove(self, position_id: str, on=None, reason=None, failure_mode_id=None, failure_mode_text=None,
               to_precision=None) -> dict:
        """Take the fitted item out, with no work order (a correction, or an item
        moved elsewhere). A failure names its mode by id, or in words
        (failure_mode_text: the position's mode of that name, or a new ad-hoc one)."""
        current = self.current_fitment(position_id)
        if current is None:
            raise Invalid("Nothing is fitted here.")
        day, precision = dated(on, to_precision, "removal date", today=self.today())
        _check_order(current["from"], current.get("from_precision"), day, precision)
        ref = self._mode_ref(position_id, failure_mode_id, failure_mode_text)
        reason = _end_reason(reason, ref)
        self._emit("item.removed", {"fitment_id": current["id"], "on": day, "reason": reason,
                                    "failure_mode_id": self._mode_id(position_id, ref)}
                   | ({"to_precision": precision} if precision != "exact" else {}))
        return self.position(position_id)
