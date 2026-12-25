"""Maintenance: reading failure reports, and life counted by use."""

from __future__ import annotations

from datetime import date
from statistics import median

from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.core.dates_costs import UNKNOWN, _flag_value, date_range
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day
from backend.maintenance.core.limits import MAX_REPORT_LIST
from backend.maintenance.core.measurements import (
    _carrier_counter, _is_calendar, _readings, _use_chain, _use_counter_at,
)
from backend.maintenance.core.terms import (
    OPEN_REPORT_STATUSES, REPORT_CONSEQUENCES, REPORT_SORTS, REPORT_STATUSES,
    REPORT_STATUS_WORDS, counts_as_failure,
)

# What a life row (life_data) says of how long a fitment lasted.
LIFE_KEYS = ("x", "xl", "xr", "from", "from_precision")


class FailureReportReadOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    reading failure reports, and life counted by use."""

    # ---- reading them -------------------------------------------------------------------

    def _report_scope(self, position_id: str, below: bool = True) -> list[str]:
        """The positions whose failure reports show at a position: itself and, with
        below, every live position inside it as the tree pane nests them (a position
        carried by the item fitted there is inside too). The one place that says what
        "this level and below" means for reports: the list reads it, and the tree
        roll-up sums its rows along the same nesting."""
        if not below:
            return [position_id]
        out, queue, seen = [position_id], [position_id], {position_id}
        while queue and len(out) < self._MAX_BELOW:
            nid = queue.pop(0)
            holders = [nid]
            fitted = self.current_fitment(nid)
            item = fitted and self.s.inn(self.org, fitted["id"], "IN")
            if item:
                holders.append(item[0]["id"])
            for holder in holders:
                for c in self.s.inn(self.org, holder, "PART_OF"):
                    if c["label"] == "Position" and c["id"] not in seen and not c.get("retired"):
                        seen.add(c["id"])
                        out.append(c["id"])
                        queue.append(c["id"])
        return out

    def _repeat_check(self, r: dict, reports: list[dict]) -> dict:
        """Worked out on read, never stored: the reports at the same position (any
        status but rejected, this one aside) that occurred after the fix: the latest
        corrective action done, else the verification, else the report itself. A planned
        check that says the day it counts from is taken at its word (set). waiting: how many
        actions are still open, so a clean record since isn't read as the fix's."""
        done = [a["done_on"] for a in r.get("actions") or [] if a.get("done_on")]
        verified = (r.get("verification") or {}).get("verified_on")
        planned = (r.get("check") or {}).get("since")
        since = planned or (max(done) if done else verified or r["occurred_on"])
        later = [x for x in reports if x["id"] != r["id"] and x.get("position_id") == r["position_id"]
                 and counts_as_failure(x) and x["occurred_on"] > since]
        same = r.get("failure_mode_id")
        return {"since": since, **({"set": True} if planned else {}), "repeats": len(later), "waiting": self._open_actions(r),
                "same_mode_repeats": sum(1 for x in later if same and x.get("failure_mode_id") == same),
                "latest": max((x["occurred_on"] for x in later), default=None)}

    def _report_can(self, r: dict) -> dict:
        """Whether the report can be closed now, and if not why (for the sign-off card). without_check: true
        when only its check stands in the way, so saying why closes it."""
        reasons = []
        if r["status"] not in OPEN_REPORT_STATUSES:
            reasons.append(f"{self._report_label(r)} is {REPORT_STATUS_WORDS[r['status']].lower()}: reopen it first.")
        if r.get("to_look_at"):  # nothing failed: what was found is all it needs (the sign-off note)
            return {"close": not reasons} | ({"reasons": reasons} if reasons else {})
        stopped, unchecked, still_open = bool(reasons), self._not_checked(r), self._actions_still_open(r)
        reasons += [why for why in (unchecked, still_open) if why]
        return {"close": not reasons} | ({"reasons": reasons} if reasons else {}) | (
            {"without_check": True} if unchecked and not still_open and not stopped else {})

    def _report_item_view(self, r: dict) -> dict | None:
        """The item on a report, from its snapshot (never the live fitment); exists says
        whether the item is still in the register."""
        if not r.get("item_id"):
            return None
        return {"id": r["item_id"], "name": r.get("item_name") or "", "serial": r.get("item_serial") or "",
                "part": {"id": r["part_id"], "part_number": r.get("part_number") or "",
                         "name": r.get("part_name") or ""} if r.get("part_id") else None,
                "item_class": {"id": r["item_class_id"], "name": r.get("item_class_name") or ""}
                if r.get("item_class_id") else None,
                "exists": self.s.node(self.org, r["item_id"], "Item") is not None}

    @staticmethod
    def _open_actions(r: dict) -> int:
        return sum(1 for a in r.get("actions") or [] if a.get("status") == "open")

    def _action_view(self, a: dict) -> dict:
        """A corrective action, with the work order it links (number, title, status).
        For an account without work orders (``cmms`` off), the action alone: no link,
        and no id it couldn't open (a typed reference, work_order_ref, stays)."""
        a = {**a, "plan": self._action_plan_view(a["plan"])} if a.get("plan") else a  # report_plan.py
        if not self.cmms:
            return {**{k: v for k, v in a.items() if k != "work_order_id"}, "work_order": None}
        wo = a.get("work_order_id") and self.s.node(self.org, a["work_order_id"], "WorkOrder")
        return {**a, "work_order": {"id": wo["id"], "number": wo["number"], "title": wo.get("title"),
                                    "status": wo.get("status")} if wo else None}

    def _report_in_life_data(self, r: dict) -> dict:
        """What the report does to the life data: counts (the item fitted is failed on the
        day it occurred), the fitment and its item; or why it doesn't count."""
        if r.get("status") == "rejected":
            return {"counts": False, "why": "rejected: not counted as a failure"}
        if r.get("to_look_at"):
            return {"counts": False, "why": "something to look at: not counted as a failure unless it's confirmed as one"}
        if r.get("status") == "no_fault_found":
            return {"counts": False, "removal": True,
                    "why": "no fault found: kept as a removal, not counted as a failure (if the item came off for "
                           "it, its life there ends as still working, censored)"}
        if not self.s.node(self.org, r["position_id"], "Position"):
            return {"counts": False, "why": "its position is gone"}
        fitments = self._fitments_at(r["position_id"])
        for fid, rep in self._reports_by_fitment(r["position_id"], fitments).items():
            if rep["id"] == r["id"]:
                f = next(x for x in fitments if x["id"] == fid)
                item = self.s.inn(self.org, fid, "IN")
                life = next((x for x in self.life_data(r["position_id"]) if x["fitment_id"] == fid), None)
                return {"counts": True, "on": r["occurred_on"], "fitment_id": fid,
                        # How long it had been fitted when it failed (days; xl to xr when a date is rough).
                        "life": life and {k: life[k] for k in LIFE_KEYS if k in life},
                        "item": self._item_brief(item[0]) if item else None,
                        "replaced": bool(f.get("to")), "found_failed": bool(f.get("found_failed"))}
        others = [x for x in self.s.inn(self.org, r["position_id"], "REPORTED_AT")
                  if x["label"] == "FailureReport" and x["id"] != r["id"] and counts_as_failure(x)]
        if others and r.get("item_id"):
            return {"counts": False, "why": "an earlier report already counts this item's failure here: a repeat "
                                            "failure of the same fitted item"}
        if not r.get("item_id"):
            # Filed at a position with nothing fitted: kept at the position, not in any item's life.
            return {"counts": False, "no_item": True,
                    "why": "nothing was fitted at this position that day, so there's no item's life for it to end. "
                           "It stays on record at the position; to count it, edit the report to name the item, or "
                           "record what was fitted there in the position's history"}
        return {"counts": False, "why": "no item was fitted there on that day"}

    def failure_report(self, report_id: str) -> dict:
        """A failure report in full: its facts, position (with path), item snapshot,
        failure mode, investigation, corrective actions, verification, repeat_check,
        closure or rejection, history, photos, and can (whether it can close, and why
        not)."""
        r = self._get(report_id, "FailureReport")
        position = self.s.node(self.org, r["position_id"]) or {}
        fm = r.get("failure_mode_id") and self.s.node(self.org, r["failure_mode_id"], "FailureMode")
        reports = self.s.nodes(self.org, "FailureReport")
        return {
            "id": r["id"], "number": r["number"], "label": self._report_label(r),
            **{k: r.get(k) for k in ("title", "description", "status", "consequence", "occurred_on", "found_by",
                                     "filed_on")},
            **({"reference": r["reference"]} if r.get("reference") else {}),
            "position": {"id": r["position_id"], "name": position.get("name"),
                         "path": [{"id": a["id"], "name": a["name"]} for a in self._position_path(r["position_id"])]},
            "item": self._report_item_view(r),
            "failure_mode": self._report_mode_view(fm, r["position_id"]) if fm else None,
            "investigation": r.get("investigation"), "actions": [self._action_view(a) for a in r.get("actions") or []],
            "life_data": self._report_in_life_data(r),
            "verification": r.get("verification"),
            "repeat_check": self._repeat_check(r, reports), "earlier_here": self._earlier_here(r, reports),
            "closed": r.get("closed"), "rejected": self._rejected_view(r), "no_fault_found": r.get("no_fault_found"),
            "to_look_at": bool(r.get("to_look_at")), "with": self.report_given(r), "notes": r.get("notes") or [],
            "links": r.get("links") or [], "check": r.get("check"), "earlier_checks": r.get("earlier_checks") or [], "duplicates": self._duplicates_of(r),
            "fitted_since": self._fitted_since(r),
            "history": r.get("history") or [],
            "photos": self.photos_of(r["id"]), "open_actions": self._open_actions(r), "can": self._report_can(r),
            **self._report_stops(r),  # when its asset was stopped (stops.py)
        }

    def _rejected_view(self, r: dict) -> dict | None:
        """The rejection, with the report it repeats named (duplicate_report), not just its id."""
        rejected = r.get("rejected")
        if not rejected or not rejected.get("duplicate_of"):
            return rejected
        return {**rejected, "duplicate_report": self._report_ref(rejected["duplicate_of"])}

    def _report_mode_view(self, fm: dict, position_id: str) -> dict:
        """A report's failure mode; on, when it's analysed on another position (one above)."""
        view = {"id": fm["id"], "text": fm["text"], "ad_hoc": bool(fm.get("ad_hoc"))}
        holder = self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
        if holder and holder[0]["id"] != position_id:
            view["on"] = {"id": holder[0]["id"], "name": holder[0].get("name")}
        return view

    def _report_brief(self, r: dict, root_id: str | None, cache: dict) -> dict:
        """A report in a list. level: the names from the scope's root down to its
        position, the root left out ([] at the root itself; the whole path when the
        scope has no root)."""
        pid = r["position_id"]
        if pid not in cache:
            position = self.s.node(self.org, pid) or {}
            path = self._position_path(pid) if position else []
            cache[pid] = (position, [a["id"] for a in path] + [pid], [a["name"] for a in path] + [position.get("name")])
        position, ids, names = cache[pid]
        level = names[ids.index(root_id) + 1:] if root_id in ids else names
        fm = r.get("failure_mode_id")
        if fm and fm not in cache:
            cache[fm] = self.s.node(self.org, fm, "FailureMode")
        mode = fm and cache[fm]
        history = r.get("history") or []
        return {
            "id": r["id"], "number": r["number"], "label": self._report_label(r),
            **{k: r.get(k) for k in ("title", "status", "consequence", "occurred_on", "found_by")},
            "position": {"id": pid, "name": position.get("name")}, "level": level,
            "failure_mode": {"id": mode["id"], "text": mode["text"]} if mode else None,
            "item": {"id": r["item_id"], "name": r.get("item_name") or "", "serial": r.get("item_serial") or ""}
            if r.get("item_id") else None,
            "part": {"id": r["part_id"], "part_number": r.get("part_number") or ""} if r.get("part_id") else None,
            "open_actions": self._open_actions(r), "last_change": history[-1] if history else None,
            "to_look_at": bool(r.get("to_look_at")), "filed_on": r.get("filed_on"),
            "failure": counts_as_failure(r), "closed_on": (r.get("closed") or {}).get("on"),
            "with": r.get("with") and {k: r["with"].get(k) for k in ("name", "uid", "due")},
            "duplicate_of": self._report_ref((r.get("rejected") or {}).get("duplicate_of")),
        }

    def failure_reports(self, position_id=None, below=True, location_id=None, item_id=None, status=None,
                        consequence=None, failure_mode_id=None, part_id=None, since=None, until=None, q=None,
                        sort="newest", limit=100, offset=0) -> dict:
        """The reports in a scope: a position (with below, every position inside it
        too), a location (the positions there, set or inherited, or inside it), an
        item (the reports that involve it), or the whole workspace. status: open (the
        four open statuses), one status, or all (default). consequence, failure_mode_id
        and part_id filter; since / until bound occurred_on; q matches the title,
        description, who found it, the failure mode, the position's name and an
        imported report's reference (its number in the old system). sort:
        newest (default), oldest, status (in flow order), consequence (safety first) or
        position. counts are by status over the scope and the other filters, so the
        chips say how many each status has. A product's design position (scope kind
        design) lists the reports on the items built from it, each with its unit."""
        given = [k for k, v in (("position_id", position_id), ("location_id", location_id), ("item_id", item_id)) if v]
        if len(given) > 1:
            raise Invalid("One scope at a time: position_id (with below), location_id or item_id; none for the "
                          "whole workspace.")
        if status not in (None, "all", "open") and status not in REPORT_STATUSES:
            raise Invalid(f"status is open, all, or one of {', '.join(REPORT_STATUSES)}.")
        if consequence not in (None, "") and consequence not in REPORT_CONSEQUENCES:
            raise Invalid(f"consequence is one of {', '.join(REPORT_CONSEQUENCES)}.")
        if sort not in REPORT_SORTS:
            raise Invalid(f"sort is one of {', '.join(REPORT_SORTS)}.")
        since = _day(since, "since date") if since else None
        until = _day(until, "until date") if until else None
        if since and until and since > until:
            raise Invalid("since is after until.")
        try:
            limit, offset = int(limit), int(offset)
        except (TypeError, ValueError):
            raise Invalid("limit and offset are whole numbers.")
        if not 1 <= limit <= MAX_REPORT_LIST or offset < 0:
            raise Invalid(f"limit is 1 to {MAX_REPORT_LIST}; offset is 0 or more.")

        reports = self.s.nodes(self.org, "FailureReport")
        root_id = None
        # A design position (a product's, or one inside it): no report is filed there,
        # so its list is the reports on the items built from the product, each at the
        # position implementing it and below (products.py _design_report_scope). Each
        # row's level is under its own item's position, and it says which item (unit).
        units: dict = {}
        position = self._get(position_id, "Position") if position_id else None
        below_on = (_flag_value(below, "below") if isinstance(below, str) else bool(below)) if position else True
        if position and self._design_root_of(position_id):
            at = self._design_report_scope(position_id, below=below_on)
            reports = [r for r in reports if r.get("position_id") in at]
            units = {r["id"]: at[r["position_id"]] for r in reports}
            scope = {"kind": "design", "id": position_id, "name": position["name"], "positions": len(at),
                     "items": len({unit["top_position_id"] for _, unit in at.values()})}
        elif position:
            ids = self._report_scope(position_id, below_on)
            wanted = set(ids)
            reports = [r for r in reports if r.get("position_id") in wanted]
            root_id = position_id
            scope = {"kind": "position", "id": position_id, "name": position["name"], "positions": len(ids)}
        elif location_id:
            loc = self._get(location_id, "Location")
            wanted = {p["id"] for p, _, _ in self._positions_at(self._location_ids_in(location_id))}
            reports = [r for r in reports if r.get("position_id") in wanted]
            scope = {"kind": "location", "id": location_id, "name": loc["name"], "positions": len(wanted)}
        elif item_id:
            item = self._get(item_id, "Item")
            reports = [r for r in reports if r.get("item_id") == item_id]
            scope = {"kind": "item", "id": item_id, "name": item.get("name"),
                     "positions": len({r["position_id"] for r in reports})}
        else:
            scope = {"kind": "workspace", "id": None, "name": None,
                     "positions": sum(1 for p in self.s.nodes(self.org, "Position") if not p.get("retired"))}

        cache: dict = {}

        def brief(r: dict) -> dict:
            if r["id"] in units:
                root, unit = units[r["id"]]
                return self._report_brief(r, root, cache) | {"unit": unit}
            return self._report_brief(r, root_id, cache)

        if failure_mode_id:
            # One id, or several joined by commas (the ranking's group of modes of the same name).
            wanted_modes = {x.strip() for x in str(failure_mode_id).split(",") if x.strip()}
            reports = [r for r in reports if r.get("failure_mode_id") in wanted_modes]
        if part_id:
            reports = [r for r in reports if r.get("part_id") == part_id]
        if consequence:
            reports = [r for r in reports if r.get("consequence") == consequence]
        if since:
            reports = [r for r in reports if r["occurred_on"] >= since]
        if until:
            reports = [r for r in reports if r["occurred_on"] <= until]
        words = " ".join(str(q or "").lower().split())
        if words:
            def matches(r):
                b = brief(r)
                haystack = [r.get("title"), r.get("description"), r.get("found_by"), b["position"]["name"],
                            b["failure_mode"] and b["failure_mode"]["text"], r.get("reference")]
                return any(words in str(h).lower() for h in haystack if h)
            reports = [r for r in reports if matches(r)]
        counts = {s: 0 for s in REPORT_STATUSES} | {"open": 0}
        for r in reports:
            counts[r["status"]] += 1
            counts["open"] += r["status"] in OPEN_REPORT_STATUSES
        closing = self._closing([r for r in reports if counts_as_failure(r)])
        not_failures = sum(1 for r in reports if not counts_as_failure(r))  # so the count can be squared with the ranking's
        undecided = sum(1 for r in reports if r.get("to_look_at") and r["status"] in OPEN_REPORT_STATUSES)  # of those
        if status == "open":
            reports = [r for r in reports if r["status"] in OPEN_REPORT_STATUSES]
        elif status not in (None, "all"):
            reports = [r for r in reports if r["status"] == status]

        # Newest first (by when it occurred, then its number); the other sorts keep that
        # order within each group (sorts are stable).
        reports.sort(key=lambda r: (r["occurred_on"], r["number"]), reverse=True)
        if sort == "oldest":
            reports.reverse()
        elif sort == "status":
            reports.sort(key=lambda r: REPORT_STATUSES.index(r["status"]))
        elif sort == "consequence":
            reports.sort(key=lambda r: REPORT_CONSEQUENCES.index(r["consequence"])
                         if r.get("consequence") in REPORT_CONSEQUENCES else len(REPORT_CONSEQUENCES))
        elif sort == "position":
            reports.sort(key=lambda r: " › ".join(n for n in brief(r)["level"] if n).lower())
        page = reports[offset:offset + limit]
        return {"reports": [brief(r) for r in page], "total": len(reports),
                "counts": counts, "scope": scope, "closing": closing, "not_failures": not_failures,
                "undecided": undecided}

    @staticmethod
    def _closing(reports: list[dict]) -> dict:
        """How long the closed ones took, from the day each was reported to the day it was signed off."""
        days = sorted((date.fromisoformat(r["closed"]["on"]) - date.fromisoformat(r["filed_on"])).days
                      for r in reports if r["status"] == "closed" and (r.get("closed") or {}).get("on") and r.get("filed_on"))
        return {"closed": len(days), "median_days": median(days) if days else None, "longest_days": days[-1] if days else None}

    def _position_reports(self, position_id: str) -> dict:
        """The reports raised at a position itself (not inside it): how many are open,
        how many in all, and when the latest occurred."""
        own = [r for r in self.s.inn(self.org, position_id, "REPORTED_AT") if r["label"] == "FailureReport"]
        return {"open": sum(1 for r in own if r["status"] in OPEN_REPORT_STATUSES), "total": len(own),
                "latest_on": max((r["occurred_on"] for r in own), default=None)}

    def _open_reports_here(self, position_id: str, limit: int = 3) -> list[dict]:
        """The newest few of a position's own open failure reports, for its page and Summary."""
        still = [r for r in self.s.inn(self.org, position_id, "REPORTED_AT")
                 if r["label"] == "FailureReport" and r["status"] in OPEN_REPORT_STATUSES]
        still.sort(key=lambda r: (r["occurred_on"], r["number"]), reverse=True)
        out = []
        for r in still[:limit]:
            row = {"id": r["id"], "label": self._report_label(r),
                   **{k: r.get(k) for k in ("title", "status", "occurred_on")},
                   **({"to_look_at": True} if r.get("to_look_at") else {})}
            mode = r.get("failure_mode_id") and self.s.node(self.org, r["failure_mode_id"], "FailureMode")
            if mode:  # how it failed, already said: a replacement's form starts from it
                row["failure_mode"] = {"id": mode["id"], "text": mode["text"]}
            out.append(row)
        return out

    def _reported_failures(self, fitments: list[dict]) -> dict[str, dict]:
        """The fitments a failure report ended (:meth:`life_data`), each with the day it
        failed, how long it had been fitted and the report: {fitment_id: row}. For an
        item's page, whose fitments are at several positions."""
        places = {at[0]["id"] for f in fitments if (at := self.s.out(self.org, f["id"], "AT"))}
        wanted = {f["id"] for f in fitments}
        out: dict[str, dict] = {}
        for pid in sorted(places):
            if any(r["label"] == "FailureReport" for r in self.s.inn(self.org, pid, "REPORTED_AT")):
                out |= {row["fitment_id"]: {"on": row["failed_on"], "report": row["report"],
                                            **{k: row[k] for k in LIFE_KEYS if k in row}}
                        for row in self.life_data(pid) if row.get("report") and row["fitment_id"] in wanted}
        return out

    def items(self, item_class_id=None, manufacturer_id=None) -> list[dict]:
        """Every item, by name, with where it is, its item class and its manufacturer in
        the register. item_class_id: only items in that class or a class inside it (by
        their own class, else their part's); manufacturer_id: only that maker's. Either
        may be "none": the items with no class, or with no manufacturer linked."""
        classes, maker = self._filter_ids(item_class_id, manufacturer_id)
        out = []
        for item in sorted(self.s.nodes(self.org, "Item"), key=lambda i: i["name"].lower()):
            if item.get("retired") or not self._kept(item, classes, maker):
                continue
            fitment = self._current_fitment_of_item(item["id"])
            where = self.whereabouts(item["id"])
            cls, mk = self._effective_class(item)[0], self._made_by(item)[0]
            out.append({
                **self._item_brief(item),
                "fitted_to": fitment and self._fitment_view(fitment)["position"],
                "location": where["location"] and {k: where["location"][k] for k in ("id", "name", "display", "how")},
                "last_at": where["last_at"] and where["last_at"]["location"] and {
                    k: where["last_at"]["location"][k] for k in ("id", "name", "display")},
                "item_class": cls and {"id": cls["id"], "name": cls["name"]},
                "manufacturer_entry": mk and {"id": mk["id"], "name": mk["name"]},
            })
        return out

    def locations(self, of=None) -> list[dict]:
        """The places you look after, by name; of: a product's id (its design locations)
        or a built unit's top position (the locations it carries) instead."""
        realm = self._realm_of(of) if of not in (None, "") else None
        out = []
        for loc in sorted(self.s.nodes(self.org, "Location"), key=lambda n: n["name"].lower()):
            if loc.get("retired") or self._location_realm(loc) != realm:
                continue
            parent = self._parent(loc["id"])
            out.append({"id": loc["id"], "name": loc["name"], "description": loc.get("description", ""),
                        "parent": parent and {"id": parent["id"], "name": parent["name"]},
                        "display": self._location_brief(loc)["display"]})
        return out

    def _reports_by_fitment(self, position_id: str, fitments: list[dict]) -> dict[str, dict]:
        """Each fitment's first failure report at this position that isn't rejected: the
        report's item's fitment that covers the day it occurred (a report with no item:
        the item fitted then, the one that went in first when two meet on that day). One
        report counts for at most one fitment."""
        reports = sorted((r for r in self.s.inn(self.org, position_id, "REPORTED_AT")
                          if r["label"] == "FailureReport" and counts_as_failure(r)
                          and r.get("occurred_on")),
                         key=lambda r: (r["occurred_on"], r["number"]))
        if not reports:
            return {}
        today = self.today()
        spans = []
        for f in sorted(fitments, key=lambda f: f["from"]):
            item = self.s.inn(self.org, f["id"], "IN")
            spans.append((f, item[0]["id"] if item else None))
        out: dict[str, dict] = {}
        for r in reports:
            day = r["occurred_on"]
            match = next((f for f, item_id in spans
                          if (not r.get("item_id") or r["item_id"] == item_id) and f["from"] <= day <= (f.get("to") or today)),
                         None)
            # Filed on the day an item was swapped, a report names the item fitted that evening (the one
            # that went in): the failure is the one that came out that day.
            if match is not None and match["from"] == day:
                match = next((f for f, _ in spans if f.get("to") == day and f["id"] != match["id"]), match)
            if match is not None:
                out.setdefault(match["id"], r)
        return out

    def life_data(self, position_id: str, _spans: dict | None = None) -> list[dict]:
        """One row per fitment at this position: its life in days, and whether it
        ended in a failure (``c`` = 0) or not (``c`` = 1: removed on purpose, or
        still fitted, censored today). Reliafy's censoring convention.

        A fitment whose start or end is known only roughly (a month, a year, an
        estimate) has a life between ``xl`` and ``xr`` days, the shortest and longest
        the dates allow. A failure then is interval censored (``c`` = 2, ``x`` the
        middle); anything else is censored at the shortest (``x`` = ``xl``), the life
        it surely reached. Exact rows are as they always were.

        Failures known another way (Nov 2026), each ending the row's life once (the
        first failure of that item there; later ones on the same fitment are repeat
        events, not more rows):
        - a failure report (not rejected) on the item fitted: failed on the day it
          occurred (``c`` = 0), even while the item is still fitted, or if it came out
          later for another reason; a work order that later replaces it for the same
          failure ends the same row, so it's never counted twice (``report``);
        - an inspection that found it failed (fitment.found_failed): it failed between
          the last good check and the finding (``c`` = 2, ``xl`` / ``xr``; ``found_failed``).
          A report dated before the finding wins: it says when it failed.

        ``_spans`` (a dict), when given, gets each fitment's dates as day ranges, for its
        life counted by use (:meth:`life_data_in_use`): {fitment_id: (start (lo, hi),
        end (lo, hi), failed)}."""
        today = self.today()
        rows = []
        fitments = self._fitments_at(position_id)
        reported = self._reports_by_fitment(position_id, fitments)
        for f in fitments:
            to = f.get("to")
            end, end_p = to or today, to and f.get("to_precision")
            failed = f.get("end_reason") == "failure"
            report, found = reported.get(f["id"]), f.get("found_failed")
            mode_id = f.get("failure_mode_id")
            lower = None  # the last day it was known good, for a found-failed finding
            how = None
            if report and (not found or report["occurred_on"] < found["on"]):
                if not failed or report["occurred_on"] <= end:
                    end, end_p = report["occurred_on"], None
                failed, how = True, "report"
                mode_id = mode_id or report.get("failure_mode_id")
            elif found:
                end, end_p, lower, failed, how = found["on"], None, found.get("last_good") or f["from"], True, "found_failed"
                named = not mode_id and found.get("action_id") and self.s.out(self.org, found["action_id"], "FOUND")
                mode_id = mode_id or (named[0]["id"] if named else None)
            days = (date.fromisoformat(end) - date.fromisoformat(f["from"])).days
            c, extra = 0 if failed else 1, {}
            from_p = f.get("from_precision")
            if _spans is not None:
                end_span = (date.fromisoformat(lower), date.fromisoformat(end)) if lower is not None \
                    else date_range(end, end_p)
                _spans[f["id"]] = (date_range(f["from"], from_p), end_span, failed)
            if from_p == UNKNOWN:
                # Fitted on or before its recorded day: it lasted at least the days since, so a
                # lower bound on its life, failed or not (right-censored), never an exact life.
                e_lo = date_range(end, end_p)[0]
                c, days = 1, max(0, (e_lo - date.fromisoformat(f["from"])).days)
                extra = {"from_precision": UNKNOWN, "to_precision": end_p or None,
                         "note": "fitted date unknown: counted as lasting at least this long"}
            elif lower is not None:
                s_lo, s_hi = date_range(f["from"], from_p)
                lo = max(0, (date.fromisoformat(lower) - s_hi).days)
                hi = max(lo, (date.fromisoformat(end) - s_lo).days)
                if hi > lo:
                    c, days = 2, round((lo + hi) / 2)
                    extra = {"xl": lo, "xr": hi, "from_precision": from_p or "exact", "to_precision": None}
                else:
                    days = hi
            elif from_p not in (None, "exact") or end_p not in (None, "exact"):
                s_lo, s_hi = date_range(f["from"], from_p)
                e_lo, e_hi = date_range(end, end_p)
                s_hi, e_lo = min(s_hi, e_hi), max(e_lo, s_lo)
                lo = max(0, (e_lo - s_hi).days)
                hi = max(lo, (e_hi - s_lo).days)
                if failed and hi > lo:
                    c, days = 2, round((lo + hi) / 2)
                else:
                    days = lo
                extra = {"xl": lo, "xr": hi, "from_precision": from_p or "exact", "to_precision": end_p or None}
            view = self._fitment_view(f)
            fm = mode_id and self.s.node(self.org, mode_id)
            row = {
                "fitment_id": f["id"],
                "item": view["item"] and view["item"]["name"], "from": f["from"], "to": to,
                "x": days, "c": c,
                "failure_mode": fm["text"] if fm else None,
                "status": "failed" if failed else "still fitted" if to is None else "removed",
                **extra,
            }
            if how == "report":
                row |= {"failed_on": end, "report": {"id": report["id"], "label": self._report_label(report)}}
            elif how == "found_failed":
                row |= {"failed_on": end, "found_failed": {"on": found["on"], "last_good": found.get("last_good"),
                                                           "work_order_id": found.get("work_order_id")}}
            rows.append(row)
        return sorted(rows, key=lambda r: r["from"])

    # ---- life counted by use (flight hours, km, cycles) --------------------------------

    def _use_counter(self, position_id: str, unit: str) -> dict | None:
        """The counter that counts a position's use in ``unit``: its own, else the nearest
        position (or item) above it with one, else the one on the item it's inside (a truck's
        hour meter kept on its serial). A propeller runs whenever its air vehicle flies, so its
        flight hours are the air vehicle's."""
        return (_use_counter_at(self.s, self.org, position_id, unit)
                or _carrier_counter(self.s, self.org, position_id, unit))

    def life_units(self, position_class: str) -> list[str]:
        """The units a class's lives can be counted in: days, and the unit of every use
        counter its positions have (their own or one above them)."""
        key = self._resolve_class(position_class)
        units: list[str] = []
        for p in (self._class_members(key) if key else []):
            for node_id in _use_chain(self.s, self.org, p["id"]):
                for mp in self.s.inn(self.org, node_id, "ON"):
                    if mp["label"] == "MeasurementPoint" and mp.get("kind") == "counter" \
                            and not mp.get("retired") and not _is_calendar(mp.get("unit")):
                        u = _norm_unit(mp.get("unit"))
                        if u and u not in units:
                            units.append(u)
        return ["days", *sorted(units)]

    def life_data_in_use(self, position_id: str, unit: str) -> dict:
        """One row per fitment at this position with its life in ``unit`` of use, from
        the counter that counts the position's use (:meth:`_use_counter`), never made up:
        a life is what the counter went up by while the item was fitted.

        The counter's value on a day between two readings isn't known, only that it lay
        between them. So a failure's life runs from the most it can have been to the
        least: interval censored (``c`` = 2, ``xl`` / ``xr``, ``x`` the middle) unless
        readings on the days themselves pin it (``c`` = 0). Anything not failed is
        censored at the least use it surely had (``c`` = 1). A life the readings can't
        bound is left out and listed in ``excluded`` with why: no counter, no reading
        while it was fitted, or a failure with no reading after it (or none before it
        went in) to bound it from above.

        Returns {"rows", "excluded", "counter" ({id, name, unit, position} or None)}."""
        spans: dict = {}
        calendar_rows = self.life_data(position_id, _spans=spans)
        counter = self._use_counter(position_id, unit)
        if counter is None:
            return {"rows": [], "counter": None, "excluded": [
                {"fitment_id": r["fitment_id"], "item": r["item"], "from": r["from"], "to": r["to"],
                 "status": r["status"], "reason": f"no {unit} counter on this position or above it"}
                for r in calendar_rows]}
        readings = [r for r in _readings(self.s, self.org, counter, self.tz) if r.get("value") is not None]
        holder = self.s.out(self.org, counter["id"], "ON")
        about = {"id": counter["id"], "name": counter["name"], "unit": counter.get("unit"),
                 "position": holder and {"id": holder[0]["id"], "name": holder[0]["name"]}}

        def at_or_before(day: date) -> float | None:
            found = [r for r in readings if r["on"][:10] <= day.isoformat()]
            return float(found[-1]["value"]) if found else None

        def at_or_after(day: date) -> float | None:
            found = [r for r in readings if r["on"][:10] >= day.isoformat()]
            return float(found[0]["value"]) if found else None

        rows, excluded = [], []
        for r in calendar_rows:
            (s_lo, s_hi), (e_lo, e_hi), failed = spans[r["fitment_id"]]
            if r.get("from_precision") == UNKNOWN:
                failed = False  # fitted on or before its day: at least the use since, censored
            start_least, start_most = at_or_before(s_lo), at_or_after(s_hi)
            end_least, end_most = at_or_before(e_lo), at_or_after(e_hi)
            least = None if end_least is None or start_most is None else max(0.0, end_least - start_most)
            most = None if end_most is None or start_least is None else max(0.0, end_most - start_least)
            base = {k: v for k, v in r.items() if k not in ("x", "c", "xl", "xr")}
            reason = None
            if least is None:
                reason = f"no {unit} reading while it was fitted"
            elif failed and most is None:
                reason = (f"failed after the last {unit} reading: a reading after the failure counts it"
                          if end_most is None else f"no {unit} reading before it went in to count from")
            if reason:
                excluded.append({k: base.get(k) for k in ("fitment_id", "item", "from", "to", "status")}
                                | {"reason": reason})
                continue
            if failed and most > least:
                rows.append(base | {"x": round((least + most) / 2, 2), "c": 2, "xl": round(least, 2),
                                    "xr": round(most, 2)})
            else:
                rows.append(base | {"x": round(least, 2), "c": 0 if failed else 1})
        return {"rows": rows, "excluded": excluded, "counter": about}
