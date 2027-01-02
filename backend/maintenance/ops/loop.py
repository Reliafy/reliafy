"""Maintenance: closing the loop: costs and proposals."""

from __future__ import annotations

from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.core.dates_costs import _cost_value
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _flat_events, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.core.terms import CALENDAR_UNITS
from backend.maintenance.decision_timing import words
from backend.maintenance.projectors.records import class_id


class LoopOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: closing the loop: costs and proposals."""

    # ---- closing the loop: costs, proposals -------------------------------------------

    def set_class_costs(self, position_class: str, planned_cost=None, failure_cost=None,
                        availability_target=None, downtime_hours=..., downtime_rate=...) -> dict:
        """What a planned replacement and a failure cost for this class of position,
        and the availability a hidden (protective) function must reach: what the
        proposed intervals are optimised against. downtime_hours (a failure's time out
        of use) and downtime_rate (an hour out of use): failure_costs.py; left out, kept."""
        name = self._class_name(position_class)
        if downtime_hours is not ... or downtime_rate is not ...:
            self.set_class_downtime(name, downtime_hours, downtime_rate)
            if (planned_cost, failure_cost, availability_target) == (None, None, None):
                return self.position_class(name)
        node = self.s.node(self.org, class_id(self.org, name)) or {}
        out = {}
        for key, value in (("planned_cost", planned_cost), ("failure_cost", failure_cost),
                           ("availability_target", availability_target)):
            if value is None or value == "":
                out[key] = node.get(key)
                continue
            out[key] = _number(value, key.replace("_", " "), -MAX_AMOUNT, MAX_AMOUNT)
        if out["planned_cost"] is not None and out["failure_cost"] is not None:
            if out["planned_cost"] < 0 or out["failure_cost"] <= out["planned_cost"]:
                raise Invalid("A failure must cost more than a planned replacement (and neither below 0).")
        if out["availability_target"] is not None and not (0 < out["availability_target"] < 1):
            raise Invalid("The availability target is between 0 and 1, e.g. 0.99.")
        self._emit("class.costs_set", {"id": class_id(self.org, name), "name": name, **out})
        return self.position_class(name)

    def _class_name(self, position_class) -> str:
        """A class some position has, as its key (``_resolve_class``: a free-text class,
        case and spacing aside, or a design class by its key, design position id or
        label), or NotFound."""
        name = _text(position_class, "class", required=True)
        key = self._resolve_class(name)
        if key is None:
            raise NotFound(name)
        return key

    def set_class_replacement_cost(self, position_class: str, replacement_cost) -> dict:
        """What an item doing this class's job costs to replace ({amount, currency,
        source, as_of}): the default for items with no replacement cost of their own.
        None clears it."""
        name = self._class_name(position_class)
        cost = _cost_value(replacement_cost, today=self.today())
        self._emit("class.updated", {"id": class_id(self.org, name), "name": name,
                                     "changes": {"replacement_cost": cost}})
        return self.position_class(name)

    def _class_entry(self, name: str) -> dict:
        """A class's view with nothing counted yet: its names, costs, model, replacement cost, documents."""
        node = self.s.node(self.org, class_id(self.org, name)) or {}
        return {**self._class_view(name), "positions": 0, "fitments": 0, "failures": 0,
                "costs": {k: node.get(k) for k in ("planned_cost", "failure_cost", "availability_target",
                                                   "downtime_hours", "downtime_rate")},
                "model": node.get("model"), "replacement_cost": node.get("replacement_cost"),
                "documents": self.documents_of(class_id(self.org, name))}

    def position_class(self, position_class: str) -> dict:
        key = self._resolve_class(position_class)
        found = key is not None and next((c for c in self.position_classes() if c["class_key"] == key), None)
        if not found and key and key.startswith("design:"):
            # A design position before any item is built from it: a class with no members yet, whose
            # costs can be set on the product's design (they reach the positions built from it).
            found = self._class_entry(key)
        if not found:
            raise NotFound(position_class)
        return {**found, "proposals": [p for p in self.proposals("pending")
                                       if " ".join((p.get("class_name") or "").lower().split())
                                       == " ".join(key.lower().split())],
                # What its lives can be counted in: days, or a unit of use its positions' counters count.
                "life_units": self.life_units(key)}

    def proposals(self, status: str | None = "pending") -> list[dict]:
        """Proposed changes to tasks. Each names its task and the position it's on, with that
        position's ``path`` (the way down to it, top first: "Pump station › HLP-01 › Mechanical
        seal"), so proposals on like positions are told apart."""
        from backend.maintenance.loop import plain_reason

        out = []
        for pr in self.s.nodes(self.org, "Proposal"):
            if status and pr.get("status") != status:
                continue
            task = self.s.out(self.org, pr["id"], "ABOUT")
            position = task and self.s.out(self.org, task[0]["id"], "ON")
            where = None
            if position:
                where = {"id": position[0]["id"], "name": position[0]["name"]}
                if position[0].get("label") == "Position":
                    where["path"] = " › ".join([x["name"] for x in self._position_path(position[0]["id"])]
                                               + [position[0]["name"]])
            out.append({k: pr.get(k) for k in ("id", "kind", "current", "proposed", "status",
                                                "made_on", "decided_on", "class_name")} | {
                "reason": plain_reason(pr.get("reason")),
                "task": {"id": task[0]["id"], "name": task[0]["name"],
                         # How often it's done now, in words: a pattern or a second limit the interval alone doesn't say.
                         **({"how_often": words(task[0])} if pr.get("status") == "pending" else {})} if task else None,
                "position": where,
            })
        return sorted(out, key=lambda p: p["made_on"] or "", reverse=True)

    def decide_proposal(self, proposal_id: str, accept: bool, note="") -> dict:
        pr = self._get(proposal_id, "Proposal")
        if pr.get("status") != "pending":
            raise Invalid("That proposal has already been decided or superseded.")
        task = self.s.out(self.org, proposal_id, "ABOUT")[0]
        if accept:
            if pr["kind"] == "interval":
                self.update_task(task["id"], interval=pr["proposed"]["interval"], unit=pr["proposed"]["unit"])
            elif pr["kind"] == "retire":
                self.retire_task(task["id"], "accepted proposal: " + (pr.get("reason") or "")[:200])
        self._emit("proposal.decided", {"id": proposal_id, "decision": "accepted" if accept else "rejected",
                                        "on": self.today(), "note": _text(note, "note")})
        return self.with_package_fit(next(p for p in self.proposals(None) if p["id"] == proposal_id),
                                     *([task["id"]] if accept else []))

    def explain_task(self, task_id: str) -> dict:
        """Why a task is what it is now: where it came from, every change to it and the
        proposals behind them, newest first."""
        task = self._get(task_id, "Task")
        mine = []
        for e in _flat_events(self.s.events(self.org, 5000)):
            pl = e["payload"]
            if pl.get("id") == task_id or pl.get("task_id") == task_id:
                mine.append({"on": e["at"][:10], "type": e["type"], "by": e.get("actor"),
                             "detail": {k: v for k, v in pl.items() if k not in ("id", "task_id", "position_id")}})
        decided = [p for p in self.proposals(None) if p["task"] and p["task"]["id"] == task_id]
        return {"task": self._task_view(task), "history": mine, "proposals": decided}

    def class_life_data(self, position_class: str, unit: str | None = None) -> dict:
        """Every fitment at every position of a class, pooled: the data for one life
        model of that kind of position. Lives in days on the calendar (``unit`` None or
        days, as always); in a unit of use (hours, km, cycles) they're what each
        position's counter in that unit went up by while the item was fitted
        (:meth:`life_data_in_use`), with the lives the readings can't bound listed in
        ``excluded`` (not counted) and the counters used in ``counters``."""
        key = self._resolve_class(position_class)
        use = self._life_unit(unit)
        rows, excluded, counters = [], [], {}
        for p in (self._class_members(key) if key else []):
            here = {"position": p["name"], "position_id": p["id"]}
            if use is None:
                rows += [{**r, **here} for r in self.life_data(p["id"])]
                continue
            got = self.life_data_in_use(p["id"], use)
            rows += [{**r, **here} for r in got["rows"]]
            excluded += [{**r, **here} for r in got["excluded"]]
            if got["counter"]:
                counters[got["counter"]["id"]] = got["counter"]
        if not rows and not excluded and not (key and self._class_members(key, retired=True)):
            raise NotFound(position_class)
        out = {**self._class_view(key), "rows": sorted(rows, key=lambda r: r["from"]),
               "failures": sum(1 for r in rows if r["c"] != 1), "suspensions": sum(1 for r in rows if r["c"] == 1),
               "uncertain": sum(1 for r in rows if "xl" in r)}
        if use is None:
            return out
        failed_out = sum(1 for r in excluded if r["status"] == "failed")
        note = (f"Lives in {use}: what each position's {use} counter (its own, or the one above it) went up "
                "by while the item was fitted. Between readings the counter is known only to lie between "
                "them, so a failure's life is a range (interval censored) unless readings on the days pin it.")
        if excluded:
            note += (f" {len(excluded)} fitment{'s' if len(excluded) != 1 else ''} left out "
                     f"({failed_out} of them failures): the readings can't bound "
                     f"{'their lives' if len(excluded) != 1 else 'its life'}; see excluded for why.")
        return out | {"unit": use, "excluded": sorted(excluded, key=lambda r: r["from"]),
                      "counters": sorted(counters.values(), key=lambda c: c["name"].lower()), "note": note}

    @staticmethod
    def _life_unit(unit) -> str | None:
        """None for lives on the calendar (counted in days), else the unit of use."""
        if unit is None or str(unit).strip() == "":
            return None
        u = _norm_unit(unit)
        if u == "days":
            return None
        if u in CALENDAR_UNITS:
            raise Invalid("Lives on the calendar are counted in days: give unit days, or a counter's unit "
                          "(hours, km, cycles) for lives by use.")
        if len(u) > 40:
            raise Invalid("A unit of use is a short name, like hours, km or cycles.")
        return u
