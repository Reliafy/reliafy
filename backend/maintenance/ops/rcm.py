"""Maintenance:
RCM on the positions: functions, functional failures, decisions, their notes, performance standards and the links between functional failures."""

from __future__ import annotations

from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _same_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import (
    MAX_STANDARDS, STANDARD_COMPARATORS, _basis_text, _notes_text, _same_key, _text, merged_notes, mode_notes,
    propose_split, shortened,
)
from backend.maintenance.core.limits import FUNCTION_NOTES, LONG_TEXT, SHORT_TEXT
from backend.maintenance.core.rcm_links import _rcm_links, _shares
from backend.maintenance.projectors.rcm import _STANDARD_FIELDS
from backend.maintenance.core import limits as _limits


class RcmOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    RCM on the positions: functions, functional failures, decisions, their notes, performance standards and the links between functional failures."""

    # ---- RCM on the positions: functions, functional failures, decisions -----------
    # The position tree is RCM's spine: a position performs functions, each fails
    # as functional failures, each caused by some of the position's failure
    # modes. A failure mode's decision (consequence, outcome, the evidence behind
    # it) is on the mode, and its scheduled task MITIGATES it. Nothing here is a
    # copy: the RCM tab is a view of this.

    @staticmethod
    def _next_order(nodes: list[dict]) -> int:
        return max((int(n.get("order") or 0) for n in nodes), default=0) + 1

    def _functions_of(self, position_id: str) -> list[dict]:
        found = [f for f in self.s.out(self.org, position_id, "PERFORMS") if not f.get("removed")]
        return sorted(found, key=lambda f: (f.get("order") or 0, f["text"].lower()))

    def _failures_of(self, function_id: str) -> list[dict]:
        found = [f for f in self.s.out(self.org, function_id, "FAILS_AS") if not f.get("removed")]
        return sorted(found, key=lambda f: (f.get("order") or 0, f["text"].lower()))

    def _ff_modes(self, ff_id: str) -> list[dict]:
        found = [m for m in self.s.out(self.org, ff_id, "CAUSED_BY")
                 if not m.get("merged_into") and not m.get("retired")]
        return sorted(found, key=lambda m: (m.get("order") or 0, m["text"].lower()))

    def _live_function(self, function_id: str) -> tuple[dict, dict]:
        """A function that hasn't been deleted, and the position performing it."""
        fn = self._get(function_id, "Function")
        if fn.get("removed"):
            raise Invalid("That function was deleted.")
        return fn, self.s.inn(self.org, function_id, "PERFORMS")[0]

    def _live_ff(self, ff_id: str) -> tuple[dict, dict, dict]:
        """A functional failure that hasn't been deleted, its function and position."""
        ff = self._get(ff_id, "FunctionalFailure")
        if ff.get("removed"):
            raise Invalid("That functional failure was deleted.")
        fn, position = self._live_function(self.s.inn(self.org, ff_id, "FAILS_AS")[0]["id"])
        return ff, fn, position

    def _ff_on(self, ff_id: str, position_id: str) -> dict:
        ff, _, position = self._live_ff(ff_id)
        if position["id"] != position_id:
            raise Invalid("That functional failure is on another position.")
        return ff

    def _on_spine(self, mode_id: str) -> bool:
        """Whether a failure mode is under one of its position's functional failures."""
        return any(not ff.get("removed") for ff in self.s.inn(self.org, mode_id, "CAUSED_BY"))

    def _fn_direct_modes(self, function_id: str) -> list[dict]:
        """The live failure modes directly under a function (no functional
        failure between), in order."""
        found = [m for m in self.s.out(self.org, function_id, "FAILS_DIRECTLY_AS")
                 if not m.get("merged_into") and not m.get("retired")]
        return sorted(found, key=lambda m: (m.get("order") or 0, m["text"].lower()))

    def _fn_on(self, function_id, position_id: str) -> dict:
        """A live function on that position."""
        if self.s.node(self.org, str(function_id), "Function") is None:
            raise Invalid("There's no function with that id in this workspace: pick one from the RCM tree.")
        fn, position = self._live_function(str(function_id))
        if position["id"] != position_id:
            raise Invalid("That function is on another position.")
        return fn

    def _direct_under(self, mode_id: str) -> str | None:
        """The live function a failure mode sits directly under, if any."""
        fns = [fn for fn in self.s.inn(self.org, mode_id, "FAILS_DIRECTLY_AS") if not fn.get("removed")]
        return fns[0]["id"] if fns else None

    # ---- notes and rationale on a function, performance standard or functional failure ----
    # Each RCM row has its title (text) and its notes: the long description,
    # where the rationale for it is written (plain text, line breaks kept, at
    # most LONG_TEXT). A failure mode's are its `notes` (failure_mode.analysed);
    # the others' are set whole by their own event, `<kind>.notes_set`.

    def _set_notes(self, kind: str, node: dict, value: str | None) -> None:
        """Write a row's notes (checked already by _notes_text; None: leave them)."""
        if value is not None and value != (node.get("notes") or ""):
            self._emit(f"{kind}.notes_set", {"id": node["id"], "notes": value})

    def _set_function_notes(self, fn: dict, value: str | None) -> None:
        """Write a function's notes and rationale (checked already; None: leave
        them). A function whose working behind its standard is still separate
        reads as its notes and the working together (merged_notes): the text
        saved replaces both, and the working is absorbed (function.working_merged)."""
        if value is None:
            return
        if not fn.get("standard_basis"):
            return self._set_notes("function", fn, value)
        if value != merged_notes(fn.get("notes"), fn["standard_basis"]):
            self._emit("function.working_merged", {"id": fn["id"], "notes": value})

    def merge_workings(self, dry_run: bool = True) -> dict:
        """One-off (Nov 2026): the working behind each live function's performance
        standard, still separate, put into its notes and rationale. Each such
        function gets function.working_merged with the text it reads as now
        (merged_notes), so nothing a user sees changes. dry_run (the default)
        only lists them; a second run finds none. Returns {dry_run, functions,
        merged: [{id, text, notes_chars, working_chars, merged_chars}]}."""
        merged = []
        for fn in sorted(self.s.nodes(self.org, "Function"), key=lambda n: n["id"]):
            working = str(fn.get("standard_basis") or "").strip()
            if fn.get("removed") or not working:
                continue
            text = merged_notes(fn.get("notes"), working)
            merged.append({"id": fn["id"], "text": fn.get("text") or "", "notes_chars": len(fn.get("notes") or ""),
                           "working_chars": len(working), "merged_chars": len(text), "_notes": text})
        if not dry_run:
            for row in merged:
                self._emit("function.working_merged", {"id": row["id"], "notes": row["_notes"]})
        return {"dry_run": dry_run, "functions": len(merged),
                "merged": [{k: v for k, v in row.items() if k != "_notes"} for row in merged]}

    def merge_decision_notes(self, dry_run: bool = True) -> dict:
        """One-off (Nov 2026): each failure mode's decision notes, kept apart
        before, put into the mode's notes and rationale. Each such live mode
        gets failure_mode.decision_notes_merged with the text it reads as now
        (mode_notes), so nothing a user sees changes. dry_run (the default)
        only lists them; a second run finds none. Returns {dry_run, modes,
        merged: [{id, text, notes_chars, decision_notes_chars, merged_chars}]}."""
        merged = []
        for fm in sorted(self.s.nodes(self.org, "FailureMode"), key=lambda n: n["id"]):
            extra = str(fm.get("decision_notes") or "").strip()
            if fm.get("merged_into") or fm.get("retired") or not extra:
                continue
            text = mode_notes(fm.get("notes"), extra)
            merged.append({"id": fm["id"], "text": fm.get("text") or "", "notes_chars": len(fm.get("notes") or ""),
                           "decision_notes_chars": len(extra), "merged_chars": len(text), "_notes": text})
        if not dry_run:
            for row in merged:
                self._emit("failure_mode.decision_notes_merged", {"id": row["id"], "notes": row["_notes"]})
        return {"dry_run": dry_run, "modes": len(merged),
                "merged": [{k: v for k, v in row.items() if k != "_notes"} for row in merged]}

    def set_rcm_notes(self, kind: str, row_id: str, notes) -> dict:
        """Set (replace) the notes on one RCM row: kind function, standard,
        functional_failure or failure_mode ("" clears them). Returns the row."""
        if kind == "function":
            return self.update_function(row_id, notes=notes)
        if kind == "standard":
            return self.update_standard(row_id, notes=notes)
        if kind == "functional_failure":
            return self.update_functional_failure(row_id, notes=notes)
        if kind == "failure_mode":
            self.update_failure_mode(row_id, notes=notes)
            return self.rcm_mode(row_id)
        raise Invalid("kind is function, standard, functional_failure or failure_mode.")

    def _function_notes(self, fn: dict | None, notes, standard_basis) -> str | None:
        """A function's notes and rationale from a request (None: leave them).
        They hold the working behind its performance standard (how the limits
        were worked out, Markdown is fine). standard_basis is the old name for
        that working, kept as an alias: it goes into the notes under a
        "Working" line, after the notes given (or the function's own), in place
        of a working not yet merged into them ("" drops that one)."""
        if standard_basis is None:
            return _notes_text(notes, FUNCTION_NOTES) if notes is not None else None
        working = _basis_text(standard_basis)
        base = notes if notes is not None else ((fn or {}).get("notes") or "")
        return _notes_text(merged_notes(_notes_text(base, FUNCTION_NOTES), working), FUNCTION_NOTES)

    def add_function(self, position_id: str, text, standard="", standard_basis="", notes=None) -> dict:
        """A function the position performs ('Pump 50 L/s of water at 4 bar'), with
        its performance standard if any and its notes and rationale (the reason
        for it and the working behind the standard; standard_basis: the old
        name for that working, added to the notes)."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        noted = self._function_notes(None, notes, standard_basis or None)
        fid = new_id()
        self._emit("function.added", {
            "id": fid, "position_id": position_id, "text": _text(text, "function", required=True, max_len=LONG_TEXT),
            "standard": _text(standard, "performance standard", max_len=LONG_TEXT),
            "order": self._next_order(self.s.out(self.org, position_id, "PERFORMS")),
        })
        if noted:
            self._emit("function.notes_set", {"id": fid, "notes": noted})
        return self._function_view(self._get(fid, "Function"))

    def update_function(self, function_id: str, text=None, standard=None, standard_basis=None, notes=None) -> dict:
        """Change a function's text, performance standard or its notes and
        rationale ("" clears the standard or the notes); standard_basis: the
        old name for the working behind the standard, written into the notes."""
        fn, _ = self._live_function(function_id)
        noted = self._function_notes(fn, notes, standard_basis)
        changes = {}
        if text is not None:
            changes["text"] = _text(text, "function", required=True, max_len=LONG_TEXT)
        if standard is not None:
            if self._standards_of(function_id):
                raise Invalid("This function's performance standard is its list of performance standards: change those "
                              "(maintenance failure_modes.update_standard, add_standard, remove_standard).")
            changes["standard"] = _text(standard, "performance standard", max_len=LONG_TEXT)
        changes = {k: v for k, v in changes.items() if (fn.get(k) or "") != v}
        if changes:
            self._emit("function.updated", {"id": function_id, "changes": changes, "on": self.today()})
        self._set_function_notes(fn, noted)
        return self._function_view(self._get(function_id, "Function"))

    def remove_function(self, function_id: str, cascade: bool = False, dry_run: bool = False) -> dict:
        """Delete a function and its functional failures. Their failure modes stay
        on the position (unassigned), with their decisions, tasks and history.
        Documents on the function are removed with it (documents_removed: the
        caller deletes a kept PDF's bytes). ``cascade``: everything under it goes
        too, and restore_rcm undoes it (rcm_delete.py); ``dry_run`` only counts
        what that would take."""
        if dry_run or cascade:
            return self.rcm_delete_preview("function", function_id) if dry_run else self.rcm_delete("function",
                                                                                                    function_id)
        fn, position = self._live_function(function_id)
        moved = links = 0
        for ff in self._failures_of(function_id):
            m, n = self._drop_ff(ff)
            moved, links = moved + m, links + n
        # Its modes with no functional failure between go to unassigned too.
        for mode in self._fn_direct_modes(function_id):
            self._emit("failure_mode.placed", {"id": mode["id"], "function_id": None})
            moved += 1
        docs = self.documents_of(function_id)
        for d in docs:
            self._emit("document.removed", {"id": d["id"], "on": self.today()})
        for st in self._standards_of(function_id):
            self._emit("standard.removed", {"id": st["id"], "on": self.today()})
        self._emit("function.removed", {"id": function_id, "on": self.today()})
        return {"removed": function_id, "position_id": position["id"], "failure_modes_unassigned": moved,
                "documents_removed": [d["id"] for d in docs], "links_removed": links}

    def function(self, function_id: str) -> dict:
        """One function in full: its text, performance standard, the working behind
        it (Markdown), its position, its functional failures and the documents on it."""
        fn, position = self._live_function(function_id)
        return {**self._function_view(fn), "position": {"id": position["id"], "name": position["name"]},
                "failures": [self._ff_view(ff) for ff in self._failures_of(function_id)],
                "documents": self.documents_of(function_id)}

    def add_functional_failure(self, function_id: str, text, standard_id=None, notes=None) -> dict:
        """A way the function fails ('No flow', 'Flow below 40 L/s'). standard_id:
        one of the function's performance standards it breaches (left out: the
        whole function, as a total loss does); notes: its rationale."""
        self._live_function(function_id)
        standard = self._standard_on(function_id, standard_id) if standard_id else None
        noted = _notes_text(notes) if notes is not None else ""
        fid = new_id()
        self._emit("functional_failure.added", {
            "id": fid, "function_id": function_id,
            "text": _text(text, "functional failure", required=True, max_len=LONG_TEXT),
            "order": self._next_order(self.s.out(self.org, function_id, "FAILS_AS")),
        } | ({"standard_id": standard["id"]} if standard else {}))
        if noted:
            self._emit("functional_failure.notes_set", {"id": fid, "notes": noted})
        return self._ff_view(self._get(fid, "FunctionalFailure"))

    def update_functional_failure(self, ff_id: str, text=None, standard_id=..., notes=None) -> dict:
        """Change a functional failure's text, the standard it breaches
        (standard_id: one of its function's; None: the whole function) or its
        notes ("" clears them)."""
        ff, fn, _ = self._live_ff(ff_id)
        noted = _notes_text(notes) if notes is not None else None
        changes: dict = {}
        if text is not None:
            value = _text(text, "functional failure", required=True, max_len=LONG_TEXT)
            if value != ff["text"]:
                changes["text"] = value
        now = [st["id"] for st in self.s.out(self.org, ff_id, "BREACHES") if not st.get("removed")]
        if standard_id is not ...:
            wanted = self._standard_on(fn["id"], standard_id)["id"] if standard_id else None
            if now != ([wanted] if wanted else []):
                changes["standard_id"] = wanted
        if changes:
            self._emit("functional_failure.updated", {"id": ff_id, "changes": changes})
        self._set_notes("functional_failure", ff, noted)
        # The standard it breached before (None: the whole function), so a batch can undo the change.
        return {**self._ff_view(self._get(ff_id, "FunctionalFailure")), "from_standard_id": now[0] if now else None}

    # ---- a function's performance standards, as a list --------------------------------
    # A function is one job (one verb, one object); how well it must do it can
    # be several numbers (flow and pressure; pH, alkalinity and hardness). Each
    # is one standard, and a functional failure may say which one it breaches.
    # A function's old single standard text stays on the node and shows as its
    # standard until the function has a list; the first list operation keeps
    # that text as the first item (nothing is split by the app: that's the
    # user's call, with split_standard).

    def _standards_of(self, function_id: str) -> list[dict]:
        found = [st for st in self.s.out(self.org, function_id, "HELD_TO") if not st.get("removed")]
        return sorted(found, key=lambda st: (st.get("order") or 0, str(st.get("text") or "").lower(), st["id"]))

    def _live_standard(self, standard_id: str) -> tuple[dict, dict]:
        """A standard that hasn't been removed, and its function (live)."""
        st = self._get(standard_id, "Standard")
        if st.get("removed"):
            raise Invalid("That performance standard was removed.")
        fn, _ = self._live_function(self.s.inn(self.org, standard_id, "HELD_TO")[0]["id"])
        return st, fn

    def _standard_on(self, function_id: str, standard_id) -> dict:
        if self.s.node(self.org, str(standard_id), "Standard") is None:
            raise Invalid("There's no performance standard with that id in this workspace.")
        st, fn = self._live_standard(str(standard_id))
        if fn["id"] != function_id:
            raise Invalid(f"“{st['text']}” is a performance standard of another function: pick one of this function's.")
        return st

    @staticmethod
    def _standard_fields(parameter, comparator, value, unit, when, source) -> dict:
        """The optional structured limit, checked: each given field as text
        (value a number, or text such as '7.2-7.8'); None leaves it out."""
        out = {}
        for key, given in (("parameter", parameter), ("comparator", comparator), ("unit", unit), ("when", when),
                           ("source", source)):
            if given is not None:
                out[key] = _text(given, key, max_len=SHORT_TEXT)
        if value is not None:
            if isinstance(value, bool):
                raise Invalid("value is a number or text, such as 7.2-7.8.")
            if isinstance(value, (int, float)):
                if value != value or value in (float("inf"), float("-inf")):
                    raise Invalid("value must be a number.")
                out["value"] = value
            else:
                out["value"] = _text(value, "value", max_len=SHORT_TEXT)
        if "comparator" in out and out["comparator"] and out["comparator"] not in STANDARD_COMPARATORS:
            raise Invalid(f"comparator is one of {', '.join(STANDARD_COMPARATORS)}.")
        return out

    def _standard_view(self, st: dict, breached_by: int | None = None) -> dict:
        out = {"id": st["id"], "text": st.get("text") or "", "order": st.get("order") or 0,
               "notes": st.get("notes") or ""}
        for key in _STANDARD_FIELDS:
            out[key] = st.get(key) if st.get(key) not in (None, "") else None
        if breached_by is not None:
            out["failures"] = breached_by  # how many functional failures breach it
        return out

    def _adopt_legacy_standard(self, fn: dict) -> None:
        """Before the first list item: a function's old single standard text
        becomes the list's first item, verbatim, so nothing is lost."""
        if (fn.get("standard") or "").strip() and not self._standards_of(fn["id"]):
            self._emit("standard.added", {"id": new_id(), "function_id": fn["id"], "text": fn["standard"].strip(),
                                          "order": 1, "on": self.today()})

    def add_standard(self, function_id: str, text, parameter=None, comparator=None, value=None, unit=None,
                     when=None, source=None, notes=None) -> dict:
        """A performance standard on a function: one parameter and one limit
        ('pH 7.2-7.8'), with the limit structured if wanted (parameter,
        comparator, value, unit), when it applies ('while the filter pump
        runs') and where it comes from ('AS 1926.3'), with its notes (the
        rationale). The function's old single standard text, if any, becomes
        the first item. One with the same text already: that one (given notes
        replace its own)."""
        fn, _ = self._live_function(function_id)
        wanted = _text(text, "performance standard", required=True, max_len=LONG_TEXT)
        fields = self._standard_fields(parameter, comparator, value, unit, when, source)
        noted = _notes_text(notes) if notes is not None else None
        if len(self._standards_of(function_id)) >= MAX_STANDARDS:
            raise Invalid(f"A function has at most {MAX_STANDARDS} performance standards.")
        self._adopt_legacy_standard(fn)
        have = self._standards_of(function_id)
        same = next((st for st in have if _same_text(st.get("text"), wanted)), None)
        if same is not None:
            if noted:
                self._set_notes("standard", same, noted)
            return self._standard_view(self._get(same["id"], "Standard"))
        sid = new_id()
        self._emit("standard.added", {"id": sid, "function_id": function_id, "text": wanted,
                                      "order": self._next_order(have), "on": self.today()}
                   | {k: v for k, v in fields.items() if v not in (None, "")})
        if noted:
            self._emit("standard.notes_set", {"id": sid, "notes": noted})
        return self._standard_view(self._get(sid, "Standard"))

    def update_standard(self, standard_id: str, text=None, parameter=None, comparator=None, value=None, unit=None,
                        when=None, source=None, notes=None) -> dict:
        """Change a standard's text, its structured limit or its notes ('' clears a field)."""
        st, _ = self._live_standard(standard_id)
        noted = _notes_text(notes) if notes is not None else None
        changes = self._standard_fields(parameter, comparator, value, unit, when, source)
        if text is not None:
            changes["text"] = _text(text, "performance standard", required=True, max_len=LONG_TEXT)
        changes = {k: v for k, v in changes.items() if (st.get(k) if st.get(k) not in (None, "") else "") != v}
        if changes:
            self._emit("standard.updated", {"id": standard_id, "changes": changes})
        self._set_notes("standard", st, noted)
        return self._standard_view(self._get(standard_id, "Standard"))

    def remove_standard(self, standard_id: str, cascade: bool = False, dry_run: bool = False) -> dict:
        """Take a standard off its function. A functional failure that breached it
        goes back to breaching the whole function. ``cascade``: those functional
        failures go with it, with their modes and tasks (rcm_delete.py);
        ``dry_run`` only counts."""
        if dry_run or cascade:
            return self.rcm_delete_preview("standard", standard_id) if dry_run else self.rcm_delete("standard",
                                                                                                    standard_id)
        st, fn = self._live_standard(standard_id)
        breached = [ff for ff in self.s.inn(self.org, standard_id, "BREACHES") if not ff.get("removed")]
        self._emit("standard.removed", {"id": standard_id, "on": self.today()})
        return {"removed": standard_id, "function_id": fn["id"], "failures_unlinked": len(breached)}

    def reorder_standards(self, function_id: str, standard_ids) -> dict:
        """The function's standards in the order given (every live one named once)."""
        fn, _ = self._live_function(function_id)
        have = self._standards_of(function_id)
        ids = [str(x) for x in (standard_ids or [])]
        if sorted(ids) != sorted(st["id"] for st in have):
            raise Invalid("Name each of the function's performance standards once (standard_ids), in the order wanted.")
        by_id = {st["id"]: st for st in have}
        for n, sid in enumerate(ids, start=1):
            if (by_id[sid].get("order") or 0) != n:
                self._emit("standard.updated", {"id": sid, "changes": {"order": n}})
        # The order before, so a batch can undo it.
        return {**self._function_view(self._get(function_id, "Function")), "previous_ids": [st["id"] for st in have]}

    def move_standard(self, standard_id, function_id, functional_failure_ids=None) -> dict:
        """Move a performance standard to another function, on the same position
        or another (a workshop rearranging the analysis as it's discussed). The
        standard moves alone: the functional failures that breached it stay
        with their function and breach the whole function there ("No
        standard"); the answer names them. functional_failure_ids: failures of
        the new function that breach it from now on (an undo puts the breaches
        back this way). It goes last among the new function's standards.
        Dragging a standard on the RCM tab carries its failures too: one batch
        of this, then move_functional_failure for each (standard_id: this one)."""
        if not standard_id or self.s.node(self.org, str(standard_id), "Standard") is None:
            raise Invalid("There's no performance standard with that id in this workspace.")
        st, fn_from = self._live_standard(str(standard_id))
        _, source = self._live_function(fn_from["id"])
        if not function_id:
            raise Invalid("Say which function to move it to (function_id).")
        if self.s.node(self.org, str(function_id), "Function") is None:
            raise Invalid("There's no function with that id in this workspace: pick one from the RCM tree.")
        fn_to, target = self._live_function(str(function_id))
        if fn_to["id"] == fn_from["id"]:
            raise Invalid(f"It's already a performance standard of {shortened(fn_to['text'])[0]}: pick another function "
                          "(to change the order of a function's performance standards, reorder them).")
        if target.get("retired"):
            raise Invalid(f"{target['name']} has been retired: pick a function on a position that's still in use.")
        if len(self._standards_of(fn_to["id"])) >= MAX_STANDARDS:
            raise Invalid(f"A function has at most {MAX_STANDARDS} performance standards.")
        theirs = {ff["id"] for ff in self._failures_of(fn_to["id"])}
        wanted = sorted({str(x) for x in (functional_failure_ids or [])})
        stray = [x for x in wanted if x not in theirs]
        if stray:
            raise Invalid("functional_failure_ids are functional failures of the function it moves to.")
        # The new function's old single text becomes its list's first item, as
        # adding a standard there would make it, so nothing is hidden.
        self._adopt_legacy_standard(fn_to)
        unlinked = sorted(ff["id"] for ff in self.s.inn(self.org, st["id"], "BREACHES") if not ff.get("removed"))
        previous = [x["id"] for x in self._standards_of(fn_from["id"])]
        self._emit("standard.moved", {
            "id": st["id"], "function_id": fn_to["id"], "from_function_id": fn_from["id"],
            "position_id": target["id"], "from_position_id": source["id"],
            "order": self._next_order(self._standards_of(fn_to["id"])),
            "functional_failure_ids": wanted, "unlinked_functional_failure_ids": unlinked, "on": self.today(),
        })
        n = len(unlinked)
        return {"moved": st["id"], "function_id": fn_to["id"], "from_function_id": fn_from["id"],
                "position_id": target["id"], "from_position_id": source["id"],
                "standard": self._standard_view(self._get(st["id"], "Standard")),
                # The failures that breached it (they stay, under no standard), so a batch can undo
                # the move, and the old function's order before, to put it back in its place.
                "unlinked_functional_failure_ids": unlinked, "failures_unlinked": n, "previous_ids": previous,
                **({"note": f"{n} functional failure{' that breached it stays' if n == 1 else 's that breached it stay'}"
                            " with the old function, under no performance standard."} if n else {})}

    def split_standard(self, function_id: str, standards=None, dry_run: bool = True) -> dict:
        """Turn a function's old single standard text into a list, one standard
        per line: proposed from its ';' and line breaks (dry run, the default:
        nothing written), or as given in ``standards`` ([{text, when?, source?}],
        the user's edited list) and written with dry_run false. Only for a
        function that has the text and no list yet; the text itself stays."""
        fn, _ = self._live_function(function_id)
        legacy = (fn.get("standard") or "").strip()
        if self._standards_of(function_id):
            raise Invalid("This function has its list of performance standards already: add to it, or change the ones there.")
        if not legacy:
            raise Invalid("This function has no performance standard text to split: add performance standards instead.")
        if standards is None:
            proposed = [{"text": part} for part in propose_split(legacy)]
        else:
            if not isinstance(standards, list) or not standards:
                raise Invalid("standards is a list of {text, when?, source?}, at least one.")
            proposed = []
            for i, item in enumerate(standards):
                if not isinstance(item, dict):
                    raise Invalid(f"standards[{i}] is an object {{text, parameter?, comparator?, value?, unit?, "
                                  "when?, source?}.")
                stray = sorted(set(item) - {"text", *_STANDARD_FIELDS})
                if stray:
                    raise Invalid(f"standards[{i}] takes text, {', '.join(_STANDARD_FIELDS)}; not "
                                  f"{', '.join(stray)}.")
                row = {"text": _text(item.get("text"), "performance standard", required=True, max_len=LONG_TEXT)}
                # Each line's structured limit too, as add_standard takes it.
                fields = self._standard_fields(*(item.get(k) for k in _STANDARD_FIELDS))
                row |= {k: v for k, v in fields.items() if v not in (None, "")}
                proposed.append(row)
        if len(proposed) > MAX_STANDARDS:
            raise Invalid(f"A function has at most {MAX_STANDARDS} performance standards.")
        seen: list[str] = []
        for row in proposed:
            key = _same_key(row["text"])
            if key in seen:
                raise Invalid(f"“{row['text']}” is listed twice.")
            seen.append(key)
        if dry_run or standards is None:
            return {"dry_run": True, "function": {"id": fn["id"], "text": fn["text"]}, "standard": legacy,
                    "proposed": proposed,
                    "detail": "Nothing written: edit the lines, then send them back as standards with dry_run false."}
        for n, row in enumerate(proposed, start=1):
            self._emit("standard.added", {"id": new_id(), "function_id": function_id, "text": row["text"],
                                          "order": n, "on": self.today()}
                       | {k: row[k] for k in _STANDARD_FIELDS if row.get(k) not in (None, "")})
        return {"dry_run": False, **self._function_view(self._get(function_id, "Function"))}

    def _drop_ff(self, ff: dict) -> tuple[int, int]:
        """Delete a functional failure: its links to failures above and below go
        first, then its modes are left unassigned. Returns (modes, links)."""
        links = self._drop_links(ff["id"])
        modes = self._ff_modes(ff["id"])
        for mode in modes:
            self._emit("failure_mode.assigned", {"id": mode["id"], "functional_failure_id": None})
        self._emit("functional_failure.removed", {"id": ff["id"], "on": self.today()})
        return len(modes), links

    def remove_functional_failure(self, ff_id: str, cascade: bool = False, dry_run: bool = False) -> dict:
        """Delete a functional failure. Its failure modes stay on the position
        (unassigned), with their decisions, tasks and history. ``cascade``: its
        modes and their tasks go too (rcm_delete.py); ``dry_run`` only counts."""
        if dry_run or cascade:
            return self.rcm_delete_preview("functional_failure", ff_id) if dry_run else self.rcm_delete(
                "functional_failure", ff_id)
        ff, _, position = self._live_ff(ff_id)
        moved, links = self._drop_ff(ff)
        return {"removed": ff_id, "position_id": position["id"], "failure_modes_unassigned": moved,
                "links_removed": links}

    def assign_failure_mode(self, mode_id: str, functional_failure_id, function_id=None) -> dict:
        """Put a failure mode under one of its position's functional failures, or
        (function_id, with no functional failure) directly under one of its
        functions, or under none (both None: unassigned). The same record
        wherever it goes: its scores, decision and tasks are untouched."""
        fm, position = self._live_mode(mode_id)
        if functional_failure_id and function_id:
            raise Invalid("Give a functional failure or a function, not both.")
        target = self._ff_on(functional_failure_id, position["id"]) if functional_failure_id else None
        fn = self._fn_on(function_id, position["id"]) if function_id else None
        now = [ff["id"] for ff in self.s.inn(self.org, mode_id, "CAUSED_BY") if not ff.get("removed")]
        direct = self._direct_under(mode_id)
        # Where it was (None: under none), so a batch can undo the change.
        was = {"from_functional_failure_id": now[0] if now else None, "from_function_id": direct}
        if (target and now == [target["id"]]) or (fn and direct == fn["id"]) or (not target and not fn
                                                                              and not now and not direct):
            return self._mode_view(fm) | was
        if direct and not fn:
            self._emit("failure_mode.placed", {"id": mode_id, "function_id": None})
        if now and not target:
            self._emit("failure_mode.assigned", {"id": mode_id, "functional_failure_id": None})
        if target:
            self._emit("failure_mode.assigned", {"id": mode_id, "functional_failure_id": target["id"],
                                                 "order": self._next_order(self._ff_modes(target["id"]))})
        elif fn:
            self._emit("failure_mode.placed", {"id": mode_id, "function_id": fn["id"],
                                               "order": self._next_order(self._fn_direct_modes(fn["id"]))})
        return self._mode_view(self._get(mode_id, "FailureMode")) | was

    # ---- a functional failure caused by others -----------------------------------------
    # A functional failure results from other functional failures on the same tree:
    # usually on positions inside its own (its failure-mode questions are answered
    # there), but also beside it or on the same position. Only a failure causing
    # itself, directly or round a loop, is refused. Links are analysis, not history:
    # deleting or retiring the cause, or a move that takes one end to another tree,
    # drops the link and says so; nothing is refused for having links.

    def _tree_root_id(self, position_id: str) -> str:
        """The top of a position's tree (itself when it has no parent)."""
        up = self._ancestor_ids(position_id)
        return up[-1] if up else position_id

    def _links_off_tree(self, moving: set, target_root: str) -> list[tuple[str, str]]:
        """The links of functional failures moving to a tree whose top is
        ``target_root`` whose other end (not moving with them) is on another tree."""
        out = []
        for ff_id in sorted(moving):
            for c in self.s.out(self.org, ff_id, "RESULTS_FROM"):
                cp = self._ff_position_id(c["id"])
                if c["id"] not in moving and (not cp or self._tree_root_id(cp) != target_root):
                    out.append((ff_id, c["id"]))
            for e in self.s.inn(self.org, ff_id, "RESULTS_FROM"):
                ep = self._ff_position_id(e["id"])
                if e["id"] not in moving and (not ep or self._tree_root_id(ep) != target_root):
                    out.append((e["id"], ff_id))
        return out

    def _ff_position_id(self, ff_id: str) -> str | None:
        """The position whose function fails as this functional failure."""
        fns = self.s.inn(self.org, ff_id, "FAILS_AS")
        on = self.s.inn(self.org, fns[0]["id"], "PERFORMS") if fns else []
        return on[0]["id"] if on else None

    def _link_event(self, type: str, effect_id: str, cause_id: str) -> None:
        self._emit(type, {"id": effect_id, "cause_id": cause_id,
                          "position_id": self._ff_position_id(effect_id),
                          "cause_position_id": self._ff_position_id(cause_id), "on": self.today()})

    def _drop_links(self, ff_id: str, causes: bool = True, effects: bool = True) -> int:
        """Unlink a functional failure from the failures it causes (effects) and
        the ones it results from (causes). Returns how many links went."""
        pairs = ([(e["id"], ff_id) for e in self.s.inn(self.org, ff_id, "RESULTS_FROM")] if effects else []) + \
                ([(ff_id, c["id"]) for c in self.s.out(self.org, ff_id, "RESULTS_FROM")] if causes else [])
        for effect_id, cause_id in pairs:
            self._link_event("functional_failure.unlinked", effect_id, cause_id)
        return len(pairs)

    def link_cause(self, ff_id: str, cause_id) -> dict:
        """Say that functional failure ``ff_id`` results from ``cause_id``, another
        functional failure on the same tree: on a position inside ff_id's (the
        usual case), beside it or on the same position. Refused: a failure causing
        itself, and a link that would close a loop. Linking what's already linked
        changes nothing."""
        if not cause_id:
            raise Invalid("Say which functional failure causes it (cause_id).")
        effect, _, here = self._live_ff(ff_id)
        cause, _, there = self._live_ff(str(cause_id))
        for pos in (here, there):
            if pos.get("retired"):
                raise Invalid(f"{pos['name']} has been retired: pick a position that's still in use.")
        if cause["id"] == effect["id"]:
            raise Invalid("A functional failure can't cause itself.")
        if self._tree_root_id(there["id"]) != self._tree_root_id(here["id"]):
            raise Invalid(f"{there['name']} is on another tree: pick a functional failure on the same tree as "
                          f"{here['name']} (inside it, beside it or on it).")
        linked = {c["id"] for c in self.s.out(self.org, effect["id"], "RESULTS_FROM")}
        if cause["id"] in linked:
            return self.functional_failure(effect["id"]) | {"changed": False}
        seen, stack = set(), [cause["id"]]
        while stack:
            at = stack.pop()
            if at == effect["id"]:
                raise Invalid(f"That would go round in a circle: {shortened(cause['text'])[0]} already results "
                              f"from {shortened(effect['text'])[0]}. Unlink that first, or swap them.")
            if at not in seen:
                seen.add(at)
                stack.extend(c["id"] for c in self.s.out(self.org, at, "RESULTS_FROM"))
        if len(linked) >= _limits.MAX_CAUSES:
            raise Invalid(f"A functional failure can have at most {_limits.MAX_CAUSES} causes: unlink one first.")
        self._link_event("functional_failure.linked", effect["id"], cause["id"])
        return self.functional_failure(effect["id"]) | {"changed": True}

    def unlink_cause(self, ff_id: str, cause_id) -> dict:
        """Take a cause off a functional failure. Unlinking what isn't linked
        changes nothing; a link that no longer counts can be unlinked."""
        if not cause_id:
            raise Invalid("Say which cause to unlink (cause_id).")
        effect = self._get(ff_id, "FunctionalFailure")
        cause = self._get(str(cause_id), "FunctionalFailure")
        changed = self.s.edge(self.org, "RESULTS_FROM", effect["id"], cause["id"]) is not None
        if changed:
            self._link_event("functional_failure.unlinked", effect["id"], cause["id"])
        # changed: whether there was a link to take off (a batch undoes only a real change).
        if effect.get("removed"):
            return self._ff_view(effect) | {"changed": changed}
        return self.functional_failure(effect["id"]) | {"changed": changed}

    def functional_failure(self, ff_id: str) -> dict:
        """A functional failure with its function, position and failure modes, the
        failures below it that it results from (causes), the ones above that it
        causes (effects), and whether everything under it is answered (covered)."""
        ff, fn, position = self._live_ff(ff_id)
        index = self._rcm_index()
        modes = [self._rcm_mode_view(m, index["tasks_of"].get(m["id"], []), _shares(index, m["id"]))
                 for m in index["own"].get(ff["id"], [])]
        return {**self._ff_view(ff), "function": {"id": fn["id"], "text": fn["text"]},
                "position": {"id": position["id"], "name": position["name"]}, "modes": modes,
                **_rcm_links(index, ff["id"])}

    def _links_leaving(self, position_id: str, new_parent: str | None) -> list[tuple[str, str]]:
        """The links a re-parented position would take to another tree: one end on
        it or inside it, the other outside it and not on the new parent's tree."""
        links = self.s.pairs(self.org, "RESULTS_FROM")
        if not links:
            return []
        kids: dict[str, list] = {}
        for src, dst in self.s.pairs(self.org, "PART_OF"):
            kids.setdefault(dst, []).append(src)
        inside, stack = set(), [position_id]
        while stack:
            at = stack.pop()
            if at not in inside:
                inside.add(at)
                stack.extend(kids.get(at, []))
        fn_pos = {fn: pos for pos, fn in self.s.pairs(self.org, "PERFORMS")}
        ff_pos = {ff: fn_pos.get(fn) for fn, ff in self.s.pairs(self.org, "FAILS_AS")}
        new_root = self._tree_root_id(new_parent) if new_parent else position_id
        roots: dict[str, str] = {}

        def root(pid):
            if pid not in roots:
                roots[pid] = self._tree_root_id(pid)
            return roots[pid]

        out = []
        for e, c in links:
            ein, cin = ff_pos.get(e) in inside, ff_pos.get(c) in inside
            if ein == cin:
                continue
            other = ff_pos.get(c) if ein else ff_pos.get(e)
            if not other or root(other) != new_root:
                out.append((e, c))
        return out
