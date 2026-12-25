"""Maintenance: failure modes: from RCM, added by hand, or typed in at a failure."""

from __future__ import annotations

from backend.maintenance import fmea, rcm_decisions
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _same_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _notes_text, _text, mode_notes
from backend.maintenance.core.limits import LONG_TEXT, MAX_LIST


class FailureModeOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    failure modes: from RCM, added by hand, or typed in at a failure."""

    # ---- failure modes: from RCM, added by hand, or typed in at a failure ----------

    def _modes_on(self, position_id: str) -> list[dict]:
        """A position's failure modes, less those merged into another."""
        return [fm for fm in self.s.out(self.org, position_id, "CAN_FAIL_AS")
                if not fm.get("merged_into") and not fm.get("retired")]

    def failure_modes_above(self, position_id: str) -> list[dict]:
        """The failure modes analysed on the positions above this one (its FME(C)A or
        RCM is often done a level up: a pump set's modes cover its coupling), nearest
        first: [{position: {id, name}, modes: [{id, text}]}], each position once, those
        with no modes left out. What a failure report at this position can name."""
        out, n = [], 0
        for a in reversed(self._position_path(position_id)):
            if a.get("kind") != "Position" or n >= MAX_LIST:
                continue
            modes = sorted(self._modes_on(a["id"]), key=lambda m: m["text"].lower())[:MAX_LIST - n]
            if modes:
                n += len(modes)
                out.append({"position": {"id": a["id"], "name": a["name"]},
                            "modes": [{"id": m["id"], "text": m["text"]} for m in modes]})
        return out

    def _mode_ref(self, position_id: str, failure_mode_id=None, failure_mode_text=None, above=False) -> tuple | None:
        """Check the failure mode a failure names (nothing is written): ("id", id)
        for one of the position's modes, ("text", text) for one in words, or None.
        above: a mode on a position above this one may be named too (a failure
        report: the FME(C)A done a level up)."""
        text = _text(failure_mode_text, "failure mode")
        if failure_mode_id and text:
            raise Invalid("Name the failure mode by its id or in words, not both.")
        if failure_mode_id:
            fm = next((m for m in self.s.out(self.org, position_id, "CAN_FAIL_AS") if m["id"] == failure_mode_id), None)
            if fm is None and above:
                ids = {a["id"] for a in self._position_path(position_id) if a.get("kind") == "Position"}
                holder = self.s.inn(self.org, failure_mode_id, "CAN_FAIL_AS")
                if holder and holder[0]["id"] in ids:
                    fm = self.s.node(self.org, failure_mode_id, "FailureMode")
            if fm is None:
                # A mode moved away is on its new position: say where, so the failure goes there.
                elsewhere = self.s.inn(self.org, failure_mode_id, "CAN_FAIL_AS")
                if elsewhere:
                    raise Invalid(f"That failure mode is on {elsewhere[0].get('name')}, not this position.")
                raise Invalid("That failure mode isn't on this position.")
            return ("id", fm.get("merged_into") or fm["id"])
        return ("text", text) if text else None

    def _mode_id(self, position_id: str, ref: tuple | None) -> str | None:
        """The id for a checked reference: a mode named in words is the position's
        mode of that name (case and spacing aside), or a new one marked ad hoc."""
        if ref is None:
            return None
        kind, value = ref
        if kind == "id":
            return value
        found = next((fm for fm in self._modes_on(position_id) if _same_text(fm["text"], value)), None)
        if found:
            return found["id"]
        fid = new_id()
        self._emit("failure_mode.added", {"id": fid, "position_id": position_id, "text": value, "function": "",
                                          "failure": "", "consequence": None, "outcome": None, "ad_hoc": True})
        return fid

    def _mode_view(self, fm: dict) -> dict:
        """A failure mode as lists show it. functional_failure ({id, text}): the one it's under in the position's RCM;
        ``failure`` is only the words typed with the mode itself."""
        if not self.cmms:  # the asset tree alone (access.py): its decision is the rest of Maintenance's
            fm = {k: v for k, v in fm.items() if k not in ("outcome", "outcomes")}
        return {k: fm.get(k) for k in ("id", "text", "function", "failure", "consequence", "outcome")} | {
            "ad_hoc": bool(fm.get("ad_hoc")),
            "functional_failure": next(({"id": ff["id"], "text": ff["text"]} for ff in self.s.inn(self.org, fm["id"], "CAUSED_BY")
                                        if not ff.get("removed")), None),
        } | ({"outcomes": [o["outcome"] for o in fm["outcomes"]]} if fm.get("outcomes") else {})

    def class_failure_modes(self, position_id: str) -> list[str]:
        """Failure modes recorded at other positions of the same class and not
        on this one: what to offer when something here fails."""
        position = self._get(position_id, "Position")
        cls = self._class_key(position)
        if not cls:
            return []
        here = {" ".join(fm["text"].lower().split()) for fm in self._modes_on(position_id)}
        found: dict[str, str] = {}
        for p in self._class_members(cls, retired=True):
            if p["id"] == position_id:
                continue
            for fm in self._modes_on(p["id"]):
                key = " ".join(fm["text"].lower().split())
                if key and key not in here:
                    found.setdefault(key, fm["text"])
        return sorted(found.values(), key=str.lower)[:MAX_LIST]

    def add_failure_mode(self, position_id: str, text, function="", failure="", consequence="",
                         functional_failure_id=None, function_id=None) -> dict:
        """A failure mode on a position (how it fails: 'Bearing worn', 'Seal
        leaking'). Failures and tasks can then name it. With
        functional_failure_id (one of the position's), it goes under that
        functional failure in the position's RCM; with function_id (one of the
        position's functions) and no functional failure, directly under that
        function, as an FMEA worksheet reads (the RCM shows it as "no
        functional failure yet")."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        text = _text(text, "failure mode", required=True)
        if functional_failure_id and function_id:
            raise Invalid("Give a functional failure or a function, not both.")
        ff = self._ff_on(functional_failure_id, position_id) if functional_failure_id else None
        fn = self._fn_on(function_id, position_id) if function_id else None
        same = next((fm for fm in self._modes_on(position_id) if _same_text(fm["text"], text)), None)
        if same:
            raise Invalid(f"{same['text']} is already a failure mode here (id {same['id']}).")
        fid = new_id()
        self._emit("failure_mode.added", {
            "id": fid, "position_id": position_id, "text": text, "function": _text(function, "function"),
            "failure": _text(failure, "functional failure"), "consequence": _text(consequence, "consequence") or None,
            "outcome": None,
        })
        if ff:
            self._emit("failure_mode.assigned", {"id": fid, "functional_failure_id": ff["id"],
                                                 "order": self._next_order(self._ff_modes(ff["id"]))})
        elif fn:
            self._emit("failure_mode.placed", {"id": fid, "function_id": fn["id"],
                                               "order": self._next_order(self._fn_direct_modes(fn["id"]))})
        return self._mode_view(self._get(fid, "FailureMode"))

    def score_failure_mode(self, mode_id: str, changes) -> dict:
        """A failure mode's FME(C)A: its cause, local and next higher effects,
        detection method, severity / occurrence / detection (1 to 10), the
        recommended action (owner, due date, status) and the criticality figures
        (failure rate and its time unit and source, mode ratio α, loss probability
        β, operating time t, severity class). ``changes`` names the fields to set
        (fmea.FIELDS); None or "" clears one. The end effect is the RCM's effects
        (update_failure_mode). Returns the mode with rpn, ap and cm worked out."""
        fm, _ = self._live_mode(mode_id)
        try:
            cleaned = fmea.validate_changes(changes)
        except fmea.FmeaError as err:
            raise Invalid(str(err)) from None
        changed = {k: v for k, v in cleaned.items() if fm.get(k) != v}
        if changed:
            self._emit("failure_mode.scored", {"id": mode_id, "changes": changed})
        return self.rcm_mode(mode_id)

    def _live_mode(self, mode_id: str) -> tuple[dict, dict]:
        fm = self._get(mode_id, "FailureMode")
        if fm.get("merged_into"):
            raise Invalid("That failure mode was merged into another.")
        if fm.get("retired"):
            raise Invalid("That failure mode was deleted (restore brings it back).")
        return fm, self.s.inn(self.org, mode_id, "CAN_FAIL_AS")[0]

    def update_failure_mode(self, mode_id: str, text=None, function=None, failure=None, consequence=None,
                            effects=None, notes=None) -> dict:
        """Change a failure mode. Editing an ad-hoc mode (typed in at a failure)
        confirms it as a formal one. effects and notes are its RCM analysis."""
        fm, position = self._live_mode(mode_id)
        analysed = {}
        if effects is not None:
            analysed["effects"] = _text(effects, "effects", max_len=LONG_TEXT)
        if notes is not None:
            analysed["notes"] = _notes_text(notes)
        if "notes" in analysed and str(fm.get("decision_notes") or "").strip():
            # Its decision's notes are still apart: they read with the mode's notes
            # (mode_notes), and the text saved takes both in.
            value = analysed.pop("notes")
            if value != mode_notes(fm.get("notes"), fm["decision_notes"]):
                self._emit("failure_mode.decision_notes_merged", {"id": mode_id, "notes": value})
        analysed = {k: v for k, v in analysed.items() if (fm.get(k) or "") != v}
        if analysed:
            self._emit("failure_mode.analysed", {"id": mode_id, "changes": analysed})
        changes = {}
        if text is not None:
            changes["text"] = _text(text, "failure mode", required=True)
            same = next((m for m in self._modes_on(position["id"])
                         if m["id"] != mode_id and _same_text(m["text"], changes["text"])), None)
            if same:
                raise Invalid(f"{same['text']} is already a failure mode here: merge the two instead.")
        if function is not None:
            changes["function"] = _text(function, "function")
        if failure is not None:
            changes["failure"] = _text(failure, "functional failure")
        if consequence is not None:
            changes["consequence"] = _text(consequence, "consequence") or None
            if fm.get("consequence") == rcm_decisions.HIDDEN_ALIAS and changes["consequence"] != fm["consequence"] \
                    and "hidden" not in fm:
                # The old value "hidden" was the first answer too: keep it when the category is set.
                self._emit("failure_mode.analysed", {"id": mode_id, "changes": {"hidden": True}})
        if fm.get("ad_hoc"):
            changes["ad_hoc"] = False
        if changes:
            self._emit("failure_mode.updated", {"id": mode_id, "changes": changes})
        return self._mode_view(self._get(mode_id, "FailureMode"))

    def merge_failure_mode(self, mode_id: str, into_mode_id: str) -> dict:
        """Fold one failure mode into another on the same position: the failures
        recorded against it, findings and tasks move to the other, and it leaves
        the list (a duplicate, or a mode typed in at a failure that is one of
        the position's RCM modes)."""
        fm, position = self._live_mode(mode_id)
        into, into_position = self._live_mode(into_mode_id)
        if mode_id == into_mode_id:
            raise Invalid("Pick two different failure modes.")
        if position["id"] != into_position["id"]:
            raise Invalid("Both failure modes must be on the same position.")
        self._emit("failure_mode.merged", {"id": mode_id, "into_id": into_mode_id, "on": self.today()})
        return self.position(position["id"])
