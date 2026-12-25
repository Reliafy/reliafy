"""Maintenance: parts and stock, and a position's parts list."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from backend.maintenance.store import new_id
from backend.services import time_zones
from backend.maintenance.core.dates_costs import _flag_value, critical_text
from backend.maintenance.core.errors import Invalid, LimitReached
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT, MAX_PART_LISTINGS
from backend.maintenance.core.measurements import _manual_readings
from backend.maintenance.projectors.records import PART_STOCKING, _stocking_fields, stock_id
from backend.maintenance.core import limits as _limits


class PartOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: parts and stock, and a position's parts list."""

    # ---- parts and stock ----------------------------------------------------------

    def create_part(self, part_number, name, manufacturer="", unit="each", unit_cost=None, notes="",
                    item_class_id=None, manufacturer_id=None) -> dict:
        """A part in the catalogue (a bearing, a seal kit, an anode; or a make and model
        of equipment), by part number. item_class_id: what kind of thing it is (the
        items made from it take it); manufacturer_id: its maker in the register."""
        number = _text(part_number, "part number", required=True)[:120]
        self._check_part_number(number)
        cid = self._live_class(item_class_id)["id"] if item_class_id else None
        maker = self._maker(manufacturer_id) if manufacturer_id else None
        pid = new_id()
        self._emit("part.created", {"id": pid, "part_number": number, "name": _text(name, "part's name", required=True)[:200],
                                    "manufacturer": _text(manufacturer or (maker or {}).get("name"), "manufacturer")[:120],
                                    "unit": _text(unit, "unit")[:20] or "each",
                                    "unit_cost": self._amount(unit_cost, "unit cost"), "notes": _text(notes, "notes"),
                                    "on": self.today()})
        if cid:
            self._emit("item_class.assigned", {"target_id": pid, "item_class_id": cid})
        if maker:
            self._emit("manufacturer.linked", {"target_id": pid, "manufacturer_id": maker["id"]})
        return self.part(pid)

    def _check_part_number(self, number: str) -> None:
        if any(pt["part_number"].lower() == number.lower() for pt in self.s.nodes(self.org, "Part")):
            raise Invalid(f"Part number {number} is already in the catalogue.")

    def update_part(self, part_id: str, **changes) -> dict:
        self._get(part_id, "Part")
        out = {k: _text(v, k)[:200] for k, v in changes.items()
               if k in ("name", "manufacturer", "unit", "notes") and v is not None}
        if "unit_cost" in changes:
            out["unit_cost"] = self._amount(changes["unit_cost"], "unit cost")
        out.update(_stocking_fields(changes))
        if out:
            self._emit("part.updated", {"id": part_id, "changes": out})
        return self.part(part_id)

    def supersede_part(self, part_id: str, by_part_id: str) -> dict:
        """The part is replaced by another (a new part number for the same job)."""
        self._get(part_id, "Part")
        self._live_part(by_part_id)
        if part_id == by_part_id:
            raise Invalid("A part can't supersede itself.")
        self._emit("part.superseded", {"id": part_id, "by_id": by_part_id})
        return self.part(part_id)

    def mark_interchangeable(self, part_id: str, other_part_id: str) -> dict:
        self._live_part(part_id)
        self._live_part(other_part_id)
        if part_id == other_part_id:
            raise Invalid("Pick two different parts.")
        self._emit("parts.interchangeable", {"a": part_id, "b": other_part_id})
        return self.part(part_id)

    def unlink_parts(self, part_id: str, other_part_id: str, relation="interchangeable") -> dict:
        """Take off a supersession recorded by mistake (part_id is no longer superseded
        by other_part_id) or an interchangeability between two parts."""
        pt = self._get(part_id, "Part")
        other = self._get(other_part_id, "Part")
        if relation == "superseded_by":
            if pt.get("superseded_by") != other["id"]:
                by = pt.get("superseded_by") and self.s.node(self.org, pt["superseded_by"])
                raise Invalid(f"{pt['part_number']} isn't superseded by {other['part_number']}"
                              + (f" (it's superseded by {by['part_number']})." if by else " (it isn't superseded)."))
            self._emit("part.supersession_cleared", {"id": part_id, "by_id": other["id"], "on": self.today()})
        elif relation == "interchangeable":
            if self.s.edge(self.org, "INTERCHANGEABLE", part_id, other["id"]) is None:
                raise Invalid(f"{pt['part_number']} and {other['part_number']} aren't marked interchangeable.")
            self._emit("parts.not_interchangeable", {"a": part_id, "b": other["id"], "on": self.today()})
        else:
            raise Invalid("The relation is superseded_by or interchangeable.")
        return self.part(part_id)

    def retire_part(self, part_id: str, reason="") -> dict:
        """Take a part out of the catalogue (it stays in the history and on the items
        made from it). No stock may be on hand, and no live parts-list entry or
        structure line may name it."""
        pt = self._get(part_id, "Part")
        if pt.get("retired"):
            raise Invalid("That part was already retired.")
        why = []
        held = [(st, self.s.out(self.org, st["id"], "AT")) for st in self._stocks(part_id) if (st.get("quantity") or 0) > 0]
        if held:
            where = ", ".join(f"{st['quantity']:g} at {at[0]['name'] if at else 'a location'}" for st, at in held[:3])
            why.append(f"{pt['part_number']} is in stock ({where}): issue or write it off first (maintenance parts.stock "
                       " with a negative quantity).")
        coming = self.part_orders("open", part_id=part_id)
        if coming:
            why.append(f"{sum(o['to_come'] for o in coming):g} are on order: receive them, or cancel what isn't coming, "
                       "first.")
        listed = self._listings_of(part_id)
        if listed:
            names = ", ".join(self.s.out(self.org, x["id"], "LISTED_AT")[0]["name"] for x in listed[:3])
            why.append(f"It is on the parts list of {names}: take it off first (parts.remove_listing).")
        above = [p for p in self.s.inn(self.org, part_id, "CONTAINS") if p["label"] == "Part"]
        if above:
            why.append(f"It is in the structure of {', '.join(a['part_number'] for a in above[:3])}: take it out "
                       "first (remove_component).")
        if why:
            raise Invalid(" ".join(why))
        self._emit("part.retired", {"id": part_id, "on": self.today(), "reason": _text(reason, "reason")})
        return {"retired": part_id}

    def restore_part(self, part_id: str) -> dict:
        pt = self._get(part_id, "Part")
        self._not_retired(pt)
        self._emit("part.restored", {"id": part_id, "on": self.today()})
        return self.part(part_id)

    def adjust_stock(self, part_id: str, location_id: str, delta, reason="", on=None, work_order_id=None) -> dict:
        """Receive (positive) or issue (negative) stock of a part at a location."""
        pt = self._get(part_id, "Part")
        loc = self._get(location_id, "Location")
        self._guard_design_location(loc, "stock")
        delta = _number(delta, "quantity", -MAX_AMOUNT, MAX_AMOUNT)
        if delta > 0 and pt.get("retired"):
            raise Invalid(f"Part {pt['part_number']} has been retired from the catalogue: restore it to receive "
                          "stock of it.")
        if delta > 0 and loc.get("retired"):
            raise Invalid(f"{loc['name']} has been retired: restore it first, or receive the stock elsewhere.")
        if delta == 0:
            raise Invalid("The quantity can't be 0.")
        stock = self.s.node(self.org, stock_id(part_id, location_id))
        if (stock or {}).get("quantity", 0) + delta < 0:
            raise Invalid(f"There are only {(stock or {}).get('quantity', 0):g} in stock there.")
        self._emit("stock.adjusted", {"part_id": part_id, "location_id": location_id, "delta": delta,
                                      "reason": _text(reason, "reason")[:200], "on": _day(on, today=self.today()),
                                      "work_order_id": work_order_id})
        return self.part(part_id)

    def _count_checked(self, part_id: str, location_id: str, counted, on=None) -> dict:
        """A stock count's payload, checked: the count, its date (not in the future) and the
        difference from what the system held on that day (moves booked after it stand)."""
        self._get(part_id, "Part")
        loc = self._get(location_id, "Location")
        self._guard_design_location(loc, "stock")
        qty = _number(counted, "count", 0, MAX_AMOUNT)
        day = _day(on, "count date", today=self.today())
        if day > self.today():
            raise Invalid(f"The count date can't be in the future: it's {self.today()} in this workspace.")
        stock = self.s.node(self.org, stock_id(part_id, location_id)) or {}
        after = sum(mv["delta"] for mv in stock.get("moves") or [] if mv["on"] > day)
        held = float(stock.get("quantity") or 0) - after
        delta = round(qty - held, 6)
        if float(stock.get("quantity") or 0) + delta < 0:
            raise Invalid(f"Counting {qty:g} on {day} leaves less than none now: {-after:g} were issued after it. "
                          "Check the count and the issues since.")
        return {"part_id": part_id, "location_id": location_id, "counted": qty, "delta": delta, "on": day,
                "held": held}

    def count_stock(self, part_id: str, location_id: str, counted, on=None, by="", reason="") -> dict:
        """Record a stock count: ``counted`` on the shelf at ``location_id`` on the day ``on`` (default
        today). The stock becomes the count plus anything received or issued after that day, and the
        part says when it was last counted."""
        p = self._count_checked(part_id, location_id, counted, on)
        held = p.pop("held")
        self._emit("stock.counted", {**p, "by": _text(by, "counted by")[:120],
                                     "reason": _text(reason, "reason")[:200] or f"Stock count {p['on']}",
                                     "was": held})
        return self.part(part_id)

    def count_stock_sheet(self, counts, dry_run: bool = True) -> dict:
        """A count sheet: rows of {part_id or part_number, location_id or location (its name), counted
        (or on_hand), on (or counted_on), by (or counted_by)}. Every row is checked first; with any
        error nothing is written. dry_run previews each row's change."""
        if not isinstance(counts, list) or not counts:
            raise Invalid("counts is a list of rows: {part_number, location, counted, on}.")
        if len(counts) > 2000:
            raise Invalid("A count sheet holds at most 2,000 rows: split it.")
        parts = {(pt.get("part_number") or "").strip().lower(): pt for pt in self.s.nodes(self.org, "Part")
                 if not pt.get("retired")}
        places = {}
        for loc in self.s.nodes(self.org, "Location"):
            if not loc.get("retired"):
                places.setdefault((loc.get("name") or "").strip().lower(), []).append(loc)
        rows, errors, seen = [], [], set()
        for i, raw in enumerate(counts, start=1):
            try:
                if not isinstance(raw, dict):
                    raise Invalid("each row is an object")
                pid = raw.get("part_id")
                if not pid:
                    pt = parts.get(str(raw.get("part_number") or "").strip().lower())
                    if pt is None:
                        raise Invalid(f"no part numbered {raw.get('part_number')!r} in the catalogue")
                    pid = pt["id"]
                lid = raw.get("location_id")
                if not lid:
                    found = places.get(str(raw.get("location") or "").strip().lower()) or []
                    if len(found) != 1:
                        raise Invalid(f"no single location named {raw.get('location')!r}" if not found else
                                      f"more than one location is named {raw.get('location')!r}: give location_id")
                    lid = found[0]["id"]
                if (pid, lid) in seen:
                    raise Invalid("this part and location are counted twice on the sheet")
                seen.add((pid, lid))
                counted = raw.get("counted", raw.get("on_hand"))
                p = self._count_checked(pid, lid, counted, raw.get("on", raw.get("counted_on")))
                pt = self.s.node(self.org, pid)
                loc = self.s.node(self.org, lid)
                rows.append({**p, "by": _text(raw.get("by", raw.get("counted_by", "")), "counted by")[:120],
                             "reason": _text(raw.get("reason", ""), "reason")[:200],
                             "part_number": pt.get("part_number"), "location": loc.get("name")})
            except Invalid as exc:
                errors.append({"row": i, "error": str(exc)})
        preview = [{"row": i, "part_number": r["part_number"], "location": r["location"], "on": r["on"],
                    "counted": r["counted"], "was": r["held"], "change": r["delta"]} for i, r in enumerate(rows, 1)]
        if errors or dry_run:
            return {"dry_run": True if not errors else dry_run, "ok": not errors, "errors": errors, "rows": preview}
        for r in rows:
            held = r.pop("held")
            for k in ("part_number", "location"):
                r.pop(k)
            self._emit("stock.counted", {**r, "reason": r["reason"] or f"Stock count {r['on']}", "was": held})
        return {"dry_run": False, "ok": True, "errors": [], "rows": preview}

    def set_reorder_point(self, part_id: str, location_id: str, reorder_point) -> dict:
        self._get(part_id, "Part")
        self._live_location(location_id)
        self._emit("stock.reorder_set", {"part_id": part_id, "location_id": location_id,
                                         "reorder_point": self._amount(reorder_point, "reorder point"),
                                         "on": self.today()})
        return self.part(part_id)

    def _stocks(self, part_id: str) -> list[dict]:
        return [st for st in self.s.inn(self.org, part_id, "OF") if st["label"] == "Stock"]

    def _stock_rows(self, stocks: list[dict]) -> list[dict]:
        """A part's stock by location, by location name."""
        locs = []
        for st in stocks:
            loc = self.s.out(self.org, st["id"], "AT")[0]
            locs.append({"location": {"id": loc["id"], "name": loc["name"]}, "quantity": st["quantity"],
                         "reorder_point": st.get("reorder_point"), "counted": st.get("counted"),
                         "keep_up_to": st.get("keep_up_to"), "shelf": st.get("shelf") or "",
                         "low": st.get("reorder_point") is not None and st["quantity"] <= st["reorder_point"]})
        return sorted(locs, key=lambda x: x["location"]["name"].lower())

    def part(self, part_id: str) -> dict:
        """A catalogue part: its stock by location, use over the last year, what
        supersedes it and what it's interchangeable with, and the positions whose
        parts lists name it (used_at), with critical_short when it's a critical
        spare at one of them and fewer are usable than that position keeps."""
        pt = self._get(part_id, "Part")
        stocks = self._stocks(part_id)
        today = date.fromisoformat(self.today())
        year_ago = (today - timedelta(days=365)).isoformat()
        used = sum(-mv["delta"] for st in stocks for mv in st.get("moves") or []
                   if mv["delta"] < 0 and mv["on"] >= year_ago and not (mv.get("moved") or mv.get("undone")))
        on_hand = sum(st["quantity"] for st in stocks)
        monthly = used / 12 if used else 0
        by = pt.get("superseded_by") and self.s.node(self.org, pt["superseded_by"])
        alike = self.s.out(self.org, part_id, "INTERCHANGEABLE")
        locs = self._stock_rows(stocks)
        used_at, critical_min, critical_short, critical_usable = [], None, False, None
        for listing in self._listings_of(part_id):
            position = self.s.out(self.org, listing["id"], "LISTED_AT")[0]
            used_at.append({"listing_id": listing["id"], "position": {"id": position["id"], "name": position["name"]},
                            **{k: listing.get(k) for k in ("role", "quantity", "critical", "min_on_hand")}})
            if listing.get("critical"):
                critical_min = max(critical_min or 0, listing.get("min_on_hand") or 0)
                view = self._listing_view(listing)
                critical_short = critical_short or view["short"]
                # Usable: the part, what supersedes it and its alternatives, as its parts lists count it.
                critical_usable = view["usable_on_hand"]
        return {
            "id": part_id, **{k: pt.get(k) for k in ("part_number", "name", "manufacturer", "unit", "unit_cost", "notes")},
            **{k: pt.get(k) for k in PART_STOCKING}, "retired": bool(pt.get("retired")),
            # Kept from the system it was imported from: its id there, the cost's currency, marked critical there.
            "external_id": pt.get("external_id", ""), "currency": pt.get("currency", ""),
            "critical": bool(pt.get("critical")),
            "superseded_by": by and {"id": by["id"], "part_number": by["part_number"], "name": by["name"]},
            "interchangeable": [{"id": a["id"], "part_number": a["part_number"], "name": a["name"]} for a in alike],
            "stock": locs, "on_hand": on_hand, **self._count_age(locs),
            "used_last_year": used, "months_of_cover": round(on_hand / monthly, 1) if monthly else None,
            "low": any(x["low"] for x in locs),
            "used_at": sorted(used_at, key=lambda u: u["position"]["name"].lower()),
            "critical_min": critical_min, "critical_short": critical_short, "critical_usable": critical_usable,
            "critical_text": critical_text(critical_min, critical_usable) if critical_min is not None else None,
            # What kind of thing it is, and its maker in the register (both optional).
            "item_class": self._class_brief(self._effective_class(pt)[0]),
            "manufacturer_entry": self._maker_brief(self._made_by(pt)[0]),
            "items": sum(1 for x in self.s.inn(self.org, part_id, "OF_PART") if x["label"] == "Item"),
            # Its indenture level and structure one level down (#435).
            **self._structure_summary(part_id, pt),
        }

    def _count_age(self, locs: list[dict]) -> dict:
        """When a part's stock was last counted: the oldest of its stores' last counts (a store
        holding it that was never counted makes it None), and how many days ago that was."""
        held = [x for x in locs if x["quantity"] or x.get("counted")]
        dated = [x["counted"]["on"] for x in held if x.get("counted")]
        oldest = min(dated) if dated and len(dated) == len(held) else None
        days = (date.fromisoformat(self.today()) - date.fromisoformat(oldest)).days if oldest else None
        return {"counted_on": oldest, "counted_days_ago": days}

    def parts(self, item_class_id=None, manufacturer_id=None) -> list[dict]:
        """The catalogue, by part number. item_class_id: only parts in that class or a
        class inside it; manufacturer_id: only that maker's ("none" for either: those
        with none)."""
        classes, maker = self._filter_ids(item_class_id, manufacturer_id)
        return [self.part(pt["id"]) for pt in sorted(self.s.nodes(self.org, "Part"),
                                                     key=lambda pt: pt["part_number"].lower())
                if not pt.get("retired") and self._kept(pt, classes, maker)]

    # ---- a position's parts list ------------------------------------------------------
    # Catalogue parts linked to a position (a PartListing: LISTED_AT the position,
    # LISTS the part): the part that replaces what's fitted (role "replacement"),
    # or a component or consumable its maintenance uses (a seal kit, a filter);
    # how many a job takes; whether it's a critical spare, with the least to keep on
    # hand; and compatibility notes. Stock stays the catalogue's. Per position only.

    PART_ROLES = ("replacement", "component", "consumable")

    def _listings_at(self, position_id: str) -> list[dict]:
        return [x for x in self.s.inn(self.org, position_id, "LISTED_AT")
                if x["label"] == "PartListing" and not x.get("removed")]

    def _listings_of(self, part_id: str) -> list[dict]:
        """The live parts-list entries naming a part, at positions still in the plant."""
        out = []
        for x in self.s.inn(self.org, part_id, "LISTS"):
            if x["label"] != "PartListing" or x.get("removed"):
                continue
            position = self.s.out(self.org, x["id"], "LISTED_AT")
            if position and not position[0].get("retired"):
                out.append(x)
        return out

    def _listing(self, listing_id: str) -> dict:
        node = self._get(listing_id, "PartListing")
        if node.get("removed"):
            raise Invalid("That entry was already taken off the parts list.")
        return node

    def _part_role(self, role) -> str:
        role = role or "component"
        if role not in self.PART_ROLES:
            raise Invalid(f"A part's role is one of {', '.join(self.PART_ROLES)}.")
        return role

    @staticmethod
    def _per_job(quantity) -> float:
        qty = _number(1 if quantity in (None, "") else quantity, "quantity per job", 0, MAX_AMOUNT)
        if qty <= 0:
            raise Invalid("The quantity per job must be more than 0.")
        return qty

    def _keep_on_hand(self, critical: bool, min_on_hand, quantity: float):
        """The least to keep on hand: only for a critical spare, enough for one job
        unless said otherwise."""
        if not critical:
            return None
        if min_on_hand in (None, ""):
            return quantity
        return _number(min_on_hand, "minimum on hand", 0, MAX_AMOUNT)

    def _part_brief(self, pt: dict) -> dict:
        rows = self._stock_rows(self._stocks(pt["id"]))
        return {**{k: pt.get(k) for k in ("id", "part_number", "name", "manufacturer", "unit", "unit_cost")},
                "on_hand": sum(r["quantity"] for r in rows),
                "stock": [{"location": r["location"], "quantity": r["quantity"]} for r in rows]}

    def _successors(self, pt: dict) -> list[dict]:
        """What supersedes a part, in order (B supersedes A, then C supersedes B)."""
        out, seen, nxt = [], {pt["id"]}, pt.get("superseded_by")
        while nxt and nxt not in seen:
            node = self.s.node(self.org, nxt, "Part")
            if node is None:
                break
            seen.add(nxt)
            out.append(node)
            nxt = node.get("superseded_by")
        return out

    def _listing_view(self, listing: dict) -> dict:
        """A parts-list entry with its part's stock, what to use instead if the part
        has been superseded, and its interchangeable alternatives. usable_on_hand
        counts the part, its successors and its alternatives in every store; a
        critical spare is short when that's below its minimum."""
        pt = self.s.out(self.org, listing["id"], "LISTS")[0]
        position = self.s.out(self.org, listing["id"], "LISTED_AT")[0]
        chain = self._successors(pt)
        skip = {pt["id"]} | {c["id"] for c in chain}
        alts = {}
        for src in [pt] + chain:
            for a in self.s.out(self.org, src["id"], "INTERCHANGEABLE"):
                if a["id"] not in skip:
                    alts[a["id"]] = a
        brief = self._part_brief(pt)
        successors = [self._part_brief(c) for c in chain]
        alternatives = [self._part_brief(a) for a in sorted(alts.values(), key=lambda a: a["part_number"].lower())]
        usable = brief["on_hand"] + sum(x["on_hand"] for x in successors + alternatives)
        critical = bool(listing.get("critical"))
        minimum = listing.get("min_on_hand") if critical else None
        short = critical and usable < (minimum or 0)
        words = []
        if successors:
            words.append(f"{pt['part_number']} is superseded: use {successors[-1]['part_number']} instead.")
        if critical:
            words.append(f"Critical spare: keep {minimum or 0:g} on hand; {usable:g} usable in stock"
                         + (f", short by {(minimum or 0) - usable:g}." if short else "."))
        return {
            "id": listing["id"], "role": listing["role"], "quantity": listing["quantity"], "critical": critical,
            "min_on_hand": minimum, "notes": listing.get("notes", ""),
            "position": {"id": position["id"], "name": position["name"]},
            "part": brief,
            "superseded_by": successors and {k: successors[0][k] for k in ("id", "part_number", "name")} or None,
            "use_instead": successors[-1] if successors else None, "alternatives": alternatives,
            "usable_on_hand": usable, "short": short, "summary": " ".join(words),
            "critical_text": critical_text(minimum, usable) if critical else None,
        }

    def _parts_list(self, position_id: str) -> list[dict]:
        """A position's parts list: the replacement first, then components and
        consumables, each by part number."""
        views = [self._listing_view(x) for x in self._listings_at(position_id)]
        return sorted(views, key=lambda v: (self.PART_ROLES.index(v["role"]), v["part"]["part_number"].lower()))

    def position_parts(self, position_id: str) -> dict:
        p = self._get(position_id, "Position")
        return {"position": {"id": p["id"], "name": p["name"]}, "parts_list": self._parts_list(position_id)}

    def add_position_part(self, position_id: str, part_id: str, role="component", quantity=1, critical=False,
                          min_on_hand=None, notes="") -> dict:
        """Put a catalogue part on a position's parts list. role: replacement (the
        part that replaces what's fitted: one per position), component or
        consumable (used in its maintenance)."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        pt = self._live_part(part_id)
        role = self._part_role(role)
        listings = self._listings_at(position_id)
        if any(self.s.out(self.org, x["id"], "LISTS")[0]["id"] == part_id for x in listings):
            raise Invalid(f"{pt['part_number']} is already on this position's parts list: change that entry instead.")
        if role == "replacement":
            self._one_replacement(listings)
        if len(listings) >= _limits.MAX_PARTS_EACH:
            raise LimitReached(f"A position's parts list holds at most {_limits.MAX_PARTS_EACH} parts.")
        self._quota("PartListing", MAX_PART_LISTINGS, what="parts-list entries")
        qty = self._per_job(quantity)
        critical = _flag_value(critical, "critical")
        self._emit("position_part.listed", {
            "id": new_id(), "position_id": position_id, "part_id": part_id, "role": role, "quantity": qty,
            "critical": critical, "min_on_hand": self._keep_on_hand(critical, min_on_hand, qty),
            "notes": _text(notes, "notes"), "on": self.today()})
        return self.position_parts(position_id)

    def _one_replacement(self, listings: list[dict], but: str | None = None) -> None:
        for x in listings:
            if x["role"] == "replacement" and x["id"] != but:
                pt = self.s.out(self.org, x["id"], "LISTS")[0]
                raise Invalid(f"{pt['part_number']} is already this position's replacement part. Make it a "
                              "component, or take it off the list, first.")

    def update_position_part(self, listing_id: str, role=None, quantity=None, critical=None, min_on_hand=...,
                             notes=None) -> dict:
        """Change a parts-list entry. min_on_hand: ... leaves it; None goes back to
        one job's worth. Taking the critical flag off drops the minimum."""
        listing = self._listing(listing_id)
        position_id = self.s.out(self.org, listing_id, "LISTED_AT")[0]["id"]
        changes = {}
        if role is not None:
            changes["role"] = self._part_role(role)
            if changes["role"] == "replacement":
                self._one_replacement(self._listings_at(position_id), but=listing_id)
        if quantity is not None:
            changes["quantity"] = self._per_job(quantity)
        if critical is not None:
            changes["critical"] = _flag_value(critical, "critical")
        if notes is not None:
            changes["notes"] = _text(notes, "notes")
        is_critical = changes.get("critical", listing.get("critical", False))
        if not is_critical:
            if listing.get("min_on_hand") is not None:
                changes["min_on_hand"] = None
        elif min_on_hand is not ... or not listing.get("critical"):
            given = None if min_on_hand is ... else min_on_hand
            changes["min_on_hand"] = self._keep_on_hand(True, given, changes.get("quantity", listing["quantity"]))
        changes = {k: v for k, v in changes.items() if v != listing.get(k)}
        if changes:
            self._emit("position_part.updated", {"id": listing_id, "changes": changes})
        return self.position_parts(position_id)

    def remove_position_part(self, listing_id: str) -> dict:
        """Take a part off a position's parts list (the catalogue keeps it)."""
        self._listing(listing_id)
        position_id = self.s.out(self.org, listing_id, "LISTED_AT")[0]["id"]
        self._emit("position_part.removed", {"id": listing_id, "on": self.today()})
        return self.position_parts(position_id)

    def critical_spares(self) -> list[dict]:
        """Every critical spare on a parts list at a position still in the plant."""
        out = []
        for listing in self.s.nodes(self.org, "PartListing"):
            if listing.get("removed") or not listing.get("critical"):
                continue
            if self.s.out(self.org, listing["id"], "LISTED_AT")[0].get("retired"):
                continue
            out.append(self._listing_view(listing))
        return sorted(out, key=lambda v: (v["position"]["name"].lower(), v["part"]["part_number"].lower()))

    def critical_spares_short(self) -> list[dict]:
        """Critical spares with fewer usable in stock than their position keeps."""
        return [v for v in self.critical_spares() if v["short"]]

    def readings_past_alarm(self) -> list[dict]:
        """Condition points whose latest reading is at or past an alarm limit (as
        :meth:`point` sets its status), with what they measure: the list Home's "Needs
        attention" shows whether or not work orders are on (with them on, an alarm also
        opens an inspection)."""
        out = []
        for mp in self.s.nodes(self.org, "MeasurementPoint"):
            above, below = mp.get("alarm_above"), mp.get("alarm_below")
            if mp.get("retired") or (above is None and below is None):
                continue
            if mp.get("source") == "automated":
                latest = self.s.series.latest(self.org, mp["id"])
                current = latest and {"value": self._fed_life(mp, latest), "on": time_zones.day_of(
                    datetime.fromisoformat(latest["t"]), self.tz)}
            else:
                readings = _manual_readings(self.s, self.org, mp["id"])
                current = readings[-1] if readings else None
            if not current:
                continue
            value = current["value"]
            status = "high" if above is not None and value >= above else \
                "low" if below is not None and value <= below else None
            if status is None:
                continue
            on = self.s.out(self.org, mp["id"], "ON")
            out.append({"id": mp["id"], "name": mp["name"], "unit": mp.get("unit", ""), "reading": value,
                        "read_on": current.get("on"), "status": status,
                        "limit": above if status == "high" else below,
                        "on": on and {"kind": on[0]["label"].lower(), "id": on[0]["id"], "name": on[0]["name"]}
                        or None})
        return sorted(out, key=lambda r: ((r["on"] or {}).get("name", "").lower(), r["name"].lower()))

    def spares_cover(self, include_unlisted: bool = False) -> dict:
        """Where the spares don't cover the plant: critical spares below their
        minimum (short), positions whose critical replacement part has none usable
        in stock at all (no_spare), and with include_unlisted, positions with no
        parts list (without_parts_list)."""
        views = self.critical_spares()
        out = {"short": [v for v in views if v["short"]],
               "no_spare": [v for v in views if v["role"] == "replacement" and v["usable_on_hand"] <= 0]}
        if include_unlisted:
            out["without_parts_list"] = [
                {"id": p["id"], "name": p["name"], "path": [a["name"] for a in self._position_path(p["id"])]}
                for p in sorted(self.s.nodes(self.org, "Position"), key=lambda p: p["name"].lower())
                if not p.get("retired") and not self._listings_at(p["id"])]
        return out
