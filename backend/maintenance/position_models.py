"""Life models on functional locations: the Explorer's Modelling tab.

A position (a functional location, or a position in a product's design) can
carry the life models that describe it: a Weibull fitted to its own failure
history, the model its position class pools, or any saved model (non-repairable,
repairable, degradation, accelerated life, condition and life) assigned by hand.
A link names the model; the model itself is never copied, so a refit or rename
in Models shows here, and one model can sit on many positions.

A link may say which of the position's failure modes it is for (none: every
failure of the position). The RCM uses the links: a failure mode's "Based on"
picker offers the position's models first, and the interval calculators start
from them when the decision has no evidence of its own.

Events (new types only; older logs replay unchanged):

* ``position.model_linked {id, position_id, model_type, model_id, role,
  failure_mode_ids, name, note, source, on}``: a model attached to a position.
  ``model_type`` is the store it lives in (:data:`MODEL_TYPES`); ``role`` how it
  came (:data:`ROLES`); ``name`` the model's name when linked (for the history
  and for reads that can't open the model); ``source`` what a fit was made from
  (scope, failures, suspensions, class) or the design position a built one came
  from.
* ``position.model_unlinked {id, on}``: taken off again (the model stays in
  Models).
* ``position.model_in_use_set {position_id, link_id}`` (Nov 2026): which of a position's
  rows is the model in use (one at a time). Without one, the in-use row is its own life
  model, else its RBD, else its prediction (:meth:`PositionModelOps.in_use_link`).
* ``position.model_relinked {id, model_id, name, note}`` (Nov 2026): a link pointed at
  another saved model of the same kind (or the same one), with the name and note it
  carries from then on. The link itself and what it is for stay as they were.

* ``position.model_rate_set {id, usage_rate, on}`` (Nov 2026): a row on a life on two clocks given its
  own usage rate (``usage_rate``: its second clock per unit of the first, starts per hour or landings
  per flight hour; null: back to the operating plan's, or the fleet's). Without one the rate comes
  from the position's operating plan when the second clock is starts or runs (a plan counts runs),
  else from the fleet's typical rate in the data.

An RBD is a row too (``model_type`` and ``role`` ``rbd``, Nov 2026: "every position can
either have a life model, an RBD, or a prediction"): a saved diagram, built from the
positions inside (each block the child's model in use, else a flagged placeholder) or
linked as it is. The link points at the diagram; nothing is copied.

A built item inherits its product design's links the way it inherits the RCM: at
build time each copied position gets the design position's links (role
``design``), its failure modes matched by their words. Since Dec 2026 a copy
follows the design's link (design_apply.py): a model linked, relinked or taken off
on the design reaches every built copy not relinked on the item (``overridden``,
set by ``position.model_relinked`` with ``own``); one taken off on the item stays off.

The graph side (the events, the reads of what's linked) is :class:`PositionModelOps`,
a mixin of ``Maintenance``. The model store side (reading the models, fitting a
new one from the position's history, what uses a model) is module functions,
called by the REST routes and the MCP tool with the reader's database
handle and owners. They live in the modules beside this one and every name is
imported back here, so ``position_models.<name>`` works for all of them:

* ``position_model_kinds``: the kinds of model and of link (``MODEL_TYPES``, ``ROLES``...);
* ``position_model_store``: reading the saved models, and what each row says;
* ``position_prediction_rows``: reliability prediction rows (the parts-count method);
* ``position_rbd_rows``: RBD rows;
* ``position_mission_rbds``: a position's missions;
* ``position_model_links``: a row's detail, linking, fitting and updating.

Each imports only from those above it in that list.
"""
# ruff: noqa: F401  (this module re-exports every name it had as one file)

from __future__ import annotations

import io
import logging
import re

from backend.errors import client_message
from backend.maintenance import model_basis
from backend.maintenance.store import GraphStore
from backend.maintenance.position_model_kinds import (
    MODEL_TYPES, ROLES, MAX_LINKS_EACH, FIT_SCOPES, FIT_DISTRIBUTIONS, EVIDENCE_TYPE,
)
from backend.maintenance.position_model_store import (
    fetcher, _num, _ci, _number, ENTERED_SOURCE_WORDS, entered_source_word, _quality, DIST_LABELS, summary,
    _alt_reference, bayes_source, rbds_using, _date_words, _PARAM_WORDS, edited_words, describe, _age_words,
    repairable_rate_now, ages_now, is_prediction, prediction_doc_of, _sig3, _round_number,
    prediction_covers, _qty_name, _placeholders, rbd_summary, rbd_source, _FLIGHT_HOURS, _USE_ALIASES,
    _unit_key, _counter_key, _unit_words, unit_check, stale, _curves, _params, origin_text, entered_source,
    source_text, usage_rate_for, two_clock_detail, _rows_for,
)
from backend.maintenance.position_prediction_rows import (
    PREDICTION_ROLES, _branch, _assigned, _line_type, _left_out_keys, prediction_lines, _prediction_links,
    default_environment, _previous_types, _no_lines_result, predict_position, _model_note, prediction_detail,
)
from backend.maintenance.position_rbd_rows import (
    _model_words, _rbd_resolver, rbd_blocks, _convert, _HOURS_IN, _factor, _TIME_WORDS, _measure,
    _count_measure, _one, _rate_per, OTHER_LIFE_TYPES, COMBINED_KINDS, _modes, _alternative, combined_rows,
    combined_words, MAX_NEST, _descendant_units, _open_covariates_below, _tree_parts, rbd_derive_build,
    _tree_graph, build_rbd, new_rbd, built_rbd_link, _unrewired, _rewired, _add_new_blocks, link_rbd,
)
from backend.maintenance.position_mission_rbds import (
    _NOT_COPIED, _REPAIR_DIAGRAM_KEYS, _REPAIR_BLOCK_KEYS, _model_measure, mission_measures,
    _mission_source_rbd, _mission_copy, _mission_blocks, build_mission_rbd, _counted_on_hours, _block_model,
    _block_model_name, _fresh_mission_graph, mission_out_of_date, _PHASE_BLOCK_LISTS, _PHASE_BLOCK_MAPS,
    _phase_block_ids, follow_tree_redundancy, NEVER_FAILS_SOURCE, follow_never_fails, set_never_fails,
    refresh_mission_rbd, _mission_rbd_of, _mission_phases, _mission_changes, save_position_mission, _inside,
    _one_block_graph, flyable_links, blockable_positions,
)
from backend.maintenance.position_model_links import (
    detail, model_uses, positions_using, link_saved, cm_label, link_from_class, fit_position_model,
    bayes_position,
)
from backend.maintenance import store as _store_mod
from backend.maintenance.core import errors as _errors
from backend.maintenance.projectors import records as _records
from backend.maintenance.core import limits as _limits
from backend.maintenance.core import helpers as _helpers


# ---- projectors ---------------------------------------------------------------------------

_KEPT = ("position_id", "model_type", "model_id", "role", "name", "note", "source")


def _model_linked(s: GraphStore, org: str, p: dict) -> None:
    # The order it was linked in among the position's live links, so "the latest" holds between
    # links made on the same day (ids are random); replays give the same numbers.
    seq = 1 + max((x.get("linked_seq") or 0 for x in s.out(org, p["position_id"], "HAS_MODEL")), default=0)
    s.put_node(org, p["id"], "ModelLink", {k: p.get(k) for k in _KEPT}
               | {"failure_mode_ids": list(p.get("failure_mode_ids") or []), "linked_on": p.get("on"),
                  "linked_seq": seq, "removed": False})
    s.put_edge(org, "HAS_MODEL", p["position_id"], p["id"])


def _model_unlinked(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"removed": True, "unlinked_on": p.get("on")})
    if node and node.get("position_id"):
        s.delete_edge(org, "HAS_MODEL", node["position_id"], p["id"])


def _model_in_use_set(s: GraphStore, org: str, p: dict) -> None:
    for x in s.out(org, p["position_id"], "HAS_MODEL"):
        s.patch_node(org, x["id"], {"in_use": x["id"] == p["link_id"]})


def _model_relinked(s: GraphStore, org: str, p: dict) -> None:
    # own (Dec 2026): a built item's copy of its design's link, relinked on the item: its own from now on.
    s.patch_node(org, p["id"], {"model_id": p["model_id"], "name": p["name"], "note": p["note"]}
                 | ({"overridden": True} if p.get("own") else {}))


def _model_rate_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"usage_rate": p.get("usage_rate")})


PROJECTORS = {
    "position.model_rate_set": _model_rate_set,
    "position.model_linked": _model_linked,
    "position.model_unlinked": _model_unlinked,
    "position.model_in_use_set": _model_in_use_set,
    "position.model_relinked": _model_relinked,
}


# ---- the graph side (a mixin of Maintenance) ----------------------------------------------

class PositionModelOps:
    """Methods added to ``Maintenance``."""

    def _model_links(self, position_id: str) -> list[dict]:
        live = [x for x in self.s.out(self.org, position_id, "HAS_MODEL") if not x.get("removed")]
        return sorted(live, key=lambda x: (x.get("linked_on") or "", x.get("linked_seq") or 0, x["id"]))

    def _model_link_view(self, link: dict) -> dict:
        modes = []
        for mid in link.get("failure_mode_ids") or []:
            fm = self.s.node(self.org, mid)
            if fm:
                modes.append({"id": fm["id"], "text": fm.get("text", ""),
                              "gone": bool(fm.get("retired") or fm.get("merged_into"))})
        return {"id": link["id"], "position_id": link.get("position_id"), "model_type": link.get("model_type"),
                "model_id": link.get("model_id"), "role": link.get("role"), "name": link.get("name") or "",
                "note": link.get("note") or "", "source": link.get("source") or None, "failure_modes": modes,
                "linked_on": link.get("linked_on"), "usage_rate": link.get("usage_rate")} \
            | ({"follows_design": not link.get("overridden")} if link.get("role") == "design" else {})

    def position_models(self, position_id: str) -> list[dict]:
        """The models attached to a position, oldest first, the one in use marked (``in_use``)."""
        self._get(position_id, "Position")
        links = self._model_links(position_id)
        used = self._in_use_of(links)
        return [self._model_link_view(x) | {"in_use": x["id"] == used} for x in links]

    @staticmethod
    def _in_use_of(links: list[dict]) -> str | None:
        """The id of the row in use among a position's live links: the one set, else its own life
        model (the latest), else its RBD, else its prediction."""
        if not links:
            return None
        set_one = next((x for x in links if x.get("in_use")), None)
        if set_one:
            return set_one["id"]
        for roles in (None, ("rbd",), ("prediction",)):
            group = [x for x in links if (x.get("role") in roles if roles else x.get("role") not in ("rbd", "prediction"))]
            if group:
                return group[-1]["id"]  # the latest (links are oldest first)
        return links[-1]["id"]

    def in_use_link(self, position_id: str) -> dict | None:
        """The position's model in use (a link view), or None."""
        links = self._model_links(position_id)
        used = self._in_use_of(links)
        return next((self._model_link_view(x) | {"in_use": True} for x in links if x["id"] == used), None)

    def use_position_model(self, position_id: str, link_id: str) -> dict:
        """Make one of the position's rows the model in use."""
        self._get(position_id, "Position")
        if not any(x["id"] == link_id for x in self._model_links(position_id)):
            raise _errors.Invalid("That model isn't on this position (use_link_id: one of its models).")
        self._emit("position.model_in_use_set", {"position_id": position_id, "link_id": link_id})
        return self.in_use_link(position_id)

    def all_position_models(self, position_ids=None) -> list[dict]:
        """Every model attached to a position in use (only these positions, when given)."""
        wanted = set(position_ids) if position_ids is not None else None
        out = []
        for link in self.s.nodes(self.org, "ModelLink"):
            pid = link.get("position_id")
            if link.get("removed") or (wanted is not None and pid not in wanted):
                continue
            pos = self.s.node(self.org, pid, "Position")
            if pos is None or pos.get("retired"):
                continue
            out.append(self._model_link_view(link))
        used = {pid: self._in_use_of(self._model_links(pid)) for pid in {x["position_id"] for x in out}}
        for x in out:
            x["in_use"] = used.get(x["position_id"]) == x["id"]
        return sorted(out, key=lambda x: (x["position_id"] or "", x["linked_on"] or "", x["id"]))

    def model_link(self, link_id: str) -> dict:
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise _errors.Invalid("That model was taken off its position.")
        return self._model_link_view(link)

    def class_model_of(self, position_id: str) -> dict | None:
        """The position class's fitted model ({position_class, model_id, ...}), or None."""
        p = self._get(position_id, "Position")
        name = self._class_key(p)
        if not name:
            return None
        node = self.s.node(self.org, _records.class_id(self.org, name)) or {}
        model = node.get("model")
        return {"position_class": self._class_label(node.get("name") or name), "class_key": node.get("name") or name,
                **model} if model and model.get("model_id") else None

    def class_models(self) -> dict:
        """Each position class with a fitted model: {class name: {model_id, fitted_on,
        failures (pooled when it was fitted), failures_now (pooled today), unit}}. A
        position of the class can take it (From the class…), and failures_now above
        failures says the class has had new failures since the fit. ``suspensions`` and
        ``suspensions_now`` likewise; ``out_of_date`` (model_basis.change: {failures,
        suspensions, dates_changed, text}, or None) whenever the records differ from those
        it was fitted on, in either direction."""
        out: dict[str, dict] = {}
        for node in self.s.nodes(self.org, "PositionClass"):
            model = node.get("model") or {}
            name = node.get("name")
            if not name or not model.get("model_id"):
                continue
            rows = self.class_model_rows(name, model)
            now = s_now = None
            if rows is not None:
                # Counted as the class fit counts them (a life above 0), so a fit made today reads 0 new.
                now, s_now = model_basis.counts(rows)
            out[name] = {"model_id": model["model_id"], "fitted_on": model.get("fitted_on"),
                         "failures": model.get("failures"), "failures_now": now,
                         "suspensions": model.get("suspensions"), "suspensions_now": s_now,
                         "out_of_date": model_basis.change(model, rows) if rows is not None else None,
                         "unit": model.get("unit")}
        return out

    def class_model_rows(self, name: str, model: dict | None = None) -> list[dict] | None:
        """The class's life records now, counted in its model's unit (as its fit counted
        them); None when there's nothing pooled (no positions left) or they can't be read."""
        unit = (model or {}).get("unit")
        try:
            use = self._life_unit(unit)
        except _errors.Invalid:
            use = None
        try:
            return self.class_life_data(name, use)["rows"]
        except (_errors.NotFound, _errors.Invalid):
            return None

    def class_model_out_of_date(self, name: str) -> dict | None:
        """model_basis.change for the class's fitted model against its records now, or None."""
        node = self.s.node(self.org, _records.class_id(self.org, name)) or {}
        model = node.get("model") or {}
        if not model.get("model_id"):
            return None
        rows = self.class_model_rows(node.get("name") or name, model)
        return model_basis.change(model, rows) if rows is not None else None

    def _mode_ids_on(self, position_id: str, failure_mode_ids) -> list[str]:
        ids = []
        for mid in failure_mode_ids or []:
            mid = str(mid or "").strip()
            if mid and mid not in ids:
                ids.append(mid)
        if len(ids) > _limits.MAX_LIST:
            raise _errors.Invalid(f"Name at most {_limits.MAX_LIST} failure modes.")
        on = {fm["id"] for fm in self._modes_on(position_id)}
        stray = [mid for mid in ids if mid not in on]
        if stray:
            raise _errors.Invalid("Pick failure modes of this position (failure_mode_ids: ids from its failure modes); "
                             f"not one of them: {', '.join(stray[:5])}.")
        return ids

    def link_position_model(self, position_id: str, model_type: str, model_id: str, role: str = "assigned",
                            failure_mode_ids=None, name: str = "", note: str = "", source: dict | None = None,
                            replace_link_id: str | None = None) -> dict:
        """Attach a model to a position (a link: the model isn't copied). failure_mode_ids:
        the failure modes it describes (none: every failure there). replace_link_id: a
        model on the position this one takes the place of (it's taken off)."""
        p = self._get(position_id, "Position")
        if p.get("retired"):
            raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
        if model_type not in MODEL_TYPES:
            raise _errors.Invalid(f"The model type is one of {', '.join(MODEL_TYPES)}.")
        if role not in ROLES:
            raise _errors.Invalid(f"The role is one of {', '.join(ROLES)}.")
        model_id = _helpers._text(model_id, "model id", required=True)
        modes = self._mode_ids_on(position_id, failure_mode_ids)
        live = self._model_links(position_id)
        if replace_link_id:
            old = next((x for x in live if x["id"] == replace_link_id), None)
            if old is None:
                raise _errors.Invalid("The model to replace isn't on this position (replace_link_id: one of its models).")
        for x in live:
            if x["id"] != replace_link_id and x.get("model_type") == model_type and x.get("model_id") == model_id \
                    and sorted(x.get("failure_mode_ids") or []) == sorted(modes):
                raise _errors.Invalid(f"“{x.get('name') or 'That model'}” is already on {p['name']}"
                                 f"{' for those failure modes' if modes else ''}.")
        if len(live) - (1 if replace_link_id else 0) >= MAX_LINKS_EACH:
            raise _errors.Invalid(f"A position can carry at most {MAX_LINKS_EACH} models: take one off first.")
        day = self.today()
        if replace_link_id:
            self._emit("position.model_unlinked", {"id": replace_link_id, "on": day})
        link_id = _store_mod.new_id()
        self._emit("position.model_linked", {
            "id": link_id, "position_id": position_id, "model_type": model_type, "model_id": model_id,
            "role": role, "failure_mode_ids": modes, "name": _helpers._text(name, "model's name")[:_limits.SHORT_TEXT],
            "note": _helpers._text(note, "note"), "source": source or None, "on": day})
        # On a product's design: the items built from it take it too (design_apply.py).
        if replace_link_id:
            self._flow_design_unlink(replace_link_id)
        self._flow_design_link(link_id)
        return self.model_link(link_id)

    def unlink_position_model(self, link_id: str) -> dict:
        """Take a model off its position (the model stays in Models)."""
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise _errors.Invalid("That model was already taken off.")
        self._emit("position.model_unlinked", {"id": link_id, "on": self.today()})
        self._flow_design_unlink(link_id)
        return {"unlinked": link_id, "position_id": link.get("position_id"), "name": link.get("name") or ""}

    def relink_position_model(self, link_id: str, model_id: str, name: str, note: str = "") -> dict:
        """Point a link at another saved model of its kind (or leave it on the same one),
        with the name and note it carries from now on. The link, its position and the
        failure modes it is for stay."""
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise _errors.Invalid("That model was taken off its position.")
        self._emit("position.model_relinked", {
            "id": link_id, "model_id": _helpers._text(model_id, "model id", required=True),
            "name": _helpers._text(name, "model's name", required=True)[:_limits.SHORT_TEXT],
            "note": _helpers._text(note, "note")} | ({"own": True} if link.get("role") == "design" else {}))
        self._flow_design_relink(link_id)
        return self.model_link(link_id)

    def set_link_usage_rate(self, link_id: str, usage_rate) -> dict:
        """A row on a life on two clocks given its own usage rate (its second clock per unit of
        the first), or (``usage_rate`` None) put back on the operating plan's rate (or the fleet's)."""
        from backend import two_clocks

        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise _errors.Invalid("That model was taken off its position.")
        rate = None
        if usage_rate not in (None, ""):
            try:
                rate = two_clocks.check_rate(usage_rate)
            except two_clocks.TwoClockError as exc:
                raise _errors.Invalid(str(exc)) from None
        self._emit("position.model_rate_set", {"id": link_id, "usage_rate": rate})
        return self.model_link(link_id)

    def plan_usage_rate(self, position_id: str) -> dict | None:
        """Starts per running hour from the position's operating plan (its own, or the one
        it runs to), over the next 12 months, by RePyability's ``UsageForecast.rate``:
        {rate, text, holder}. None without a plan, or a plan that says nothing of starts
        (a rate of hours a day) or gives no hours."""
        from datetime import date, timedelta

        duty = self.duty_of(position_id)
        if not duty:
            return None
        start = date.fromisoformat(self.today())
        try:
            usage = duty["plan"].forecast(start, start + timedelta(days=365))
            rate = float(usage.rate("starts", per="hours"))
        except (KeyError, ValueError, TypeError):
            return None
        holder = self.s.node(self.org, duty["holder"]) if duty.get("holder") else None
        where = "" if not holder or holder.get("id") == position_id else f" of {holder.get('name', '')}"
        return {"rate": rate, "plan": duty.get("text") or "", "holder": duty.get("holder"),
                "text": f"From the operating plan{where} ({duty.get('text') or 'as planned'}) over the next 12 months."}

    def _copy_model_links(self, mapping: dict) -> int:
        """A built item's positions take their design positions' models (role design),
        each failure mode matched by its words. ``mapping``: design position id → built."""
        made = 0
        day = self.today()
        for src_id, dst_id in mapping.items():
            links = self._model_links(src_id)
            if not links:
                continue
            by_text = {(fm.get("text") or "").strip().lower(): fm["id"] for fm in self._modes_on(dst_id)}
            for x in links:
                modes = []
                for mid in x.get("failure_mode_ids") or []:
                    fm = self.s.node(self.org, mid)
                    got = fm and by_text.get((fm.get("text") or "").strip().lower())
                    if got and got not in modes:
                        modes.append(got)
                self._emit("position.model_linked", {
                    "id": _store_mod.new_id(), "position_id": dst_id, "model_type": x.get("model_type"),
                    "model_id": x.get("model_id"), "role": "design", "failure_mode_ids": modes,
                    "name": x.get("name") or "", "note": x.get("note") or "",
                    "source": {"design_position_id": src_id, "design_role": x.get("role"), "design_link_id": x["id"]},
                    "on": day})
                made += 1
        return made

    def decisions_using(self) -> dict:
        """Every live failure mode's decision evidence: {(type, id): [{failure_mode_id, text,
        position_id, position}]} (a combination's members' own evidence too)."""
        out: dict = {}
        for fm in self.s.nodes(self.org, "FailureMode"):
            if fm.get("retired") or fm.get("merged_into"):
                continue
            refs = [fm.get("evidence")] + [o.get("evidence") for o in fm.get("outcomes") or []]
            keys = {(e.get("type"), e.get("id")) for e in refs if isinstance(e, dict) and e.get("id")}
            if not keys:
                continue
            pos = self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
            entry = {"failure_mode_id": fm["id"], "text": fm.get("text", ""),
                     "position_id": pos[0]["id"] if pos else None, "position": pos[0]["name"] if pos else ""}
            for key in keys:
                out.setdefault(key, []).append(entry)
        return out


