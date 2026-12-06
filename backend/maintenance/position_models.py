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
``design``), its failure modes matched by their words. A change to the design
afterwards doesn't reach the built item by itself.

The graph side (the events, the reads of what's linked) is :class:`PositionModelOps`,
a mixin of ``Maintenance``. The model store side (reading the models, fitting a
new one from the position's history, what uses a model) is the module functions
below, called by the REST routes and the MCP tool with the reader's database
handle and owners.
"""

from __future__ import annotations

import io
import logging
import re

from backend.errors import client_message
from backend.maintenance import model_basis
from backend.maintenance.store import GraphStore

#: Where a linked model lives: the saved non-repairable models (also condition and
#: life, regression and competing risks), repairable, degradation and accelerated life.
#: covariate_record: an NSWC-11 covariate model with covariates left open at the position
#: (covariate_positions.py).
MODEL_TYPES = ("model", "recurrent_model", "degradation_model", "alt_model", "rbd", "covariate_record")
#: How a model came to the position: chosen from the library, fitted from history,
#: the position class's model, copied from the product design it was built from, or a
#: Bayesian update of a baseline with its history (backend/services/bayes_life.py).
ROLES = ("assigned", "fitted", "class", "design", "bayesian", "prediction", "rbd", "library")
MAX_LINKS_EACH = 50  # models on one position
FIT_SCOPES = ("auto", "position", "class")
FIT_DISTRIBUTIONS = ("weibull", "best", "lognormal", "exponential", "gamma")

#: The evidence type an RCM decision uses for each kind of model (rcm_decisions.CHECKED_TYPES).
EVIDENCE_TYPE = {"model": "model", "degradation_model": "degradation_model"}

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
    s.patch_node(org, p["id"], {"model_id": p["model_id"], "name": p["name"], "note": p["note"]})


def _model_rate_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"usage_rate": p.get("usage_rate")})


PROJECTORS = {
    "position.model_rate_set": _model_rate_set,
    "position.model_linked": _model_linked,
    "position.model_unlinked": _model_unlinked,
    "position.model_in_use_set": _model_in_use_set,
    "position.model_relinked": _model_relinked,
}


def _sv():
    from backend.maintenance import service

    return service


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
                "linked_on": link.get("linked_on"), "usage_rate": link.get("usage_rate")}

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
        sv = _sv()
        self._get(position_id, "Position")
        if not any(x["id"] == link_id for x in self._model_links(position_id)):
            raise sv.Invalid("That model isn't on this position (use_link_id: one of its models).")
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
            raise _sv().Invalid("That model was taken off its position.")
        return self._model_link_view(link)

    def class_model_of(self, position_id: str) -> dict | None:
        """The position class's fitted model ({position_class, model_id, ...}), or None."""
        sv = _sv()
        p = self._get(position_id, "Position")
        name = self._class_key(p)
        if not name:
            return None
        node = self.s.node(self.org, sv.class_id(self.org, name)) or {}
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
        sv = _sv()
        unit = (model or {}).get("unit")
        try:
            use = self._life_unit(unit)
        except sv.Invalid:
            use = None
        try:
            return self.class_life_data(name, use)["rows"]
        except (sv.NotFound, sv.Invalid):
            return None

    def class_model_out_of_date(self, name: str) -> dict | None:
        """model_basis.change for the class's fitted model against its records now, or None."""
        node = self.s.node(self.org, _sv().class_id(self.org, name)) or {}
        model = node.get("model") or {}
        if not model.get("model_id"):
            return None
        rows = self.class_model_rows(node.get("name") or name, model)
        return model_basis.change(model, rows) if rows is not None else None

    def _mode_ids_on(self, position_id: str, failure_mode_ids) -> list[str]:
        sv = _sv()
        ids = []
        for mid in failure_mode_ids or []:
            mid = str(mid or "").strip()
            if mid and mid not in ids:
                ids.append(mid)
        if len(ids) > sv.MAX_LIST:
            raise sv.Invalid(f"Name at most {sv.MAX_LIST} failure modes.")
        on = {fm["id"] for fm in self._modes_on(position_id)}
        stray = [mid for mid in ids if mid not in on]
        if stray:
            raise sv.Invalid("Pick failure modes of this position (failure_mode_ids: ids from its failure modes); "
                             f"not one of them: {', '.join(stray[:5])}.")
        return ids

    def link_position_model(self, position_id: str, model_type: str, model_id: str, role: str = "assigned",
                            failure_mode_ids=None, name: str = "", note: str = "", source: dict | None = None,
                            replace_link_id: str | None = None) -> dict:
        """Attach a model to a position (a link: the model isn't copied). failure_mode_ids:
        the failure modes it describes (none: every failure there). replace_link_id: a
        model on the position this one takes the place of (it's taken off)."""
        sv = _sv()
        p = self._get(position_id, "Position")
        if p.get("retired"):
            raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
        if model_type not in MODEL_TYPES:
            raise sv.Invalid(f"The model type is one of {', '.join(MODEL_TYPES)}.")
        if role not in ROLES:
            raise sv.Invalid(f"The role is one of {', '.join(ROLES)}.")
        model_id = sv._text(model_id, "model id", required=True)
        modes = self._mode_ids_on(position_id, failure_mode_ids)
        live = self._model_links(position_id)
        if replace_link_id:
            old = next((x for x in live if x["id"] == replace_link_id), None)
            if old is None:
                raise sv.Invalid("The model to replace isn't on this position (replace_link_id: one of its models).")
        for x in live:
            if x["id"] != replace_link_id and x.get("model_type") == model_type and x.get("model_id") == model_id \
                    and sorted(x.get("failure_mode_ids") or []) == sorted(modes):
                raise sv.Invalid(f"“{x.get('name') or 'That model'}” is already on {p['name']}"
                                 f"{' for those failure modes' if modes else ''}.")
        if len(live) - (1 if replace_link_id else 0) >= MAX_LINKS_EACH:
            raise sv.Invalid(f"A position can carry at most {MAX_LINKS_EACH} models: take one off first.")
        day = self.today()
        if replace_link_id:
            self._emit("position.model_unlinked", {"id": replace_link_id, "on": day})
        link_id = sv.new_id()
        self._emit("position.model_linked", {
            "id": link_id, "position_id": position_id, "model_type": model_type, "model_id": model_id,
            "role": role, "failure_mode_ids": modes, "name": sv._text(name, "model's name")[:sv.SHORT_TEXT],
            "note": sv._text(note, "note"), "source": source or None, "on": day})
        return self.model_link(link_id)

    def unlink_position_model(self, link_id: str) -> dict:
        """Take a model off its position (the model stays in Models)."""
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise _sv().Invalid("That model was already taken off.")
        self._emit("position.model_unlinked", {"id": link_id, "on": self.today()})
        return {"unlinked": link_id, "position_id": link.get("position_id"), "name": link.get("name") or ""}

    def relink_position_model(self, link_id: str, model_id: str, name: str, note: str = "") -> dict:
        """Point a link at another saved model of its kind (or leave it on the same one),
        with the name and note it carries from now on. The link, its position and the
        failure modes it is for stay."""
        sv = _sv()
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise sv.Invalid("That model was taken off its position.")
        self._emit("position.model_relinked", {
            "id": link_id, "model_id": sv._text(model_id, "model id", required=True),
            "name": sv._text(name, "model's name", required=True)[:sv.SHORT_TEXT],
            "note": sv._text(note, "note")})
        return self.model_link(link_id)

    def set_link_usage_rate(self, link_id: str, usage_rate) -> dict:
        """A row on a life on two clocks given its own usage rate (its second clock per unit of
        the first), or (``usage_rate`` None) put back on the operating plan's rate (or the fleet's)."""
        from backend import two_clocks

        sv = _sv()
        link = self._get(link_id, "ModelLink")
        if link.get("removed"):
            raise sv.Invalid("That model was taken off its position.")
        rate = None
        if usage_rate not in (None, ""):
            try:
                rate = two_clocks.check_rate(usage_rate)
            except two_clocks.TwoClockError as exc:
                raise sv.Invalid(str(exc)) from None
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
                    "id": _sv().new_id(), "position_id": dst_id, "model_type": x.get("model_type"),
                    "model_id": x.get("model_id"), "role": "design", "failure_mode_ids": modes,
                    "name": x.get("name") or "", "note": x.get("note") or "",
                    "source": {"design_position_id": src_id, "design_role": x.get("role")}, "on": day})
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


# ---- the model store side ----------------------------------------------------------------

def fetcher(db, owners, hidden=frozenset()):
    """fetch(model_type, model_id): the saved model a reader can open, or None
    (each looked up once)."""
    from backend.services import alt as alt_service
    from backend.services import degradation as degradation_service
    from backend.services import models as models_service
    from backend.services import recurrent as recurrent_service

    from backend.services import rbds as rbds_service
    from backend.services import strategy_store

    from backend.maintenance import covariate_positions
    from backend.services import reliability_prediction as prediction_service

    getters = {"prediction": prediction_service.get_prediction, "model": models_service.get_model, "recurrent_model": recurrent_service.get_model,
               "degradation_model": degradation_service.get_model, "alt_model": alt_service.get_model,
               "rbd": rbds_service.get_rbd, "covariate_record": covariate_positions.record_doc,
               # A saved calculation an RCM decision links (a P-F interval the forecast counts a check by).
               "strategy_analysis": strategy_store.get_analysis}
    memo: dict = {}

    def fetch(model_type, model_id):
        key = (model_type, model_id)
        if key not in memo:
            get = getters.get(model_type)
            memo[key] = None if get is None or not model_id or model_id in hidden else get(db, model_id, owners)
        return memo[key]

    return fetch


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _ci(p: dict | None):
    ci = (p or {}).get("ci")
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        return _num(ci[0]), _num(ci[1])
    return _num((p or {}).get("lower")), _num((p or {}).get("upper"))


def _number(id_, label, value, lower=None, upper=None, unit="", bound=""):
    return {"id": id_, "label": label, "value": _num(value), "lower": _num(lower), "upper": _num(upper),
            "unit": unit or "", "bound": bound}


# Where a typed-in model's numbers come from, as Add a life model… offers them: the word its
# "Data behind it" shows in place of Assumed (Assumed stays for one typed in with no source).
ENTERED_SOURCE_WORDS = {"supplier's figure": "Supplier's figure", "handbook": "Handbook", "our estimate": "Our estimate"}


def entered_source_word(doc) -> str:
    """The source chosen for a typed-in model ("Supplier's figure", "Handbook", "Our estimate"),
    read from its notes' first line ("Supplier's figure: DS-200"), or "" for none of them."""
    said = entered_source(doc).split(":", 1)[0].strip().replace("\u2019", "'").lower()
    return ENTERED_SOURCE_WORDS.get(said, "")


def _quality(count, kind: str, *, assumed=False, warning=None, what="failures", source="") -> dict:
    """One word on how much to trust a fit, with why: Assumed (parameters typed in, no
    data), or the source they were typed in from (Supplier's figure, Handbook, Our
    estimate), Check (the fit came with a warning), Rough (under 5 failures), Fair (under
    15) or Good. The thresholds are the fitting's own (loop.FEW_FAILURES, fitting.FEW_FAILURES)."""
    if assumed and source:
        return {"word": source, "tone": "neutral",
                "why": f"Its parameters were typed in ({source.lower()}), not fitted to data."}
    if assumed:
        return {"word": "Assumed", "tone": "neutral", "why": "Its parameters were typed in, not fitted to data."}
    if warning:
        return {"word": "Check", "tone": "warning", "why": str(warning)[:300]}
    if count is None:
        return {"word": "", "tone": "neutral", "why": ""}
    few, enough = (3, 8) if kind == "degradation" else (5, 15)
    n = int(count)
    said = f"{n:,} {what if n != 1 else what.rstrip('s')}"
    if n < few:
        return {"word": "Rough", "tone": "warning", "why": f"{said}: treat the numbers as rough."}
    if n < enough:
        return {"word": "Fair", "tone": "neutral", "why": f"{said}: usable, with wide bounds."}
    return {"word": "Good", "tone": "success", "why": f"{said}."}


DIST_LABELS = {"weibull": "Weibull", "exponential": "Exponential", "lognormal": "Lognormal", "normal": "Normal",
               "gamma": "Gamma", "loglogistic": "Log-logistic", "gumbel": "Gumbel"}


def summary(model_type: str, doc) -> dict:
    """A saved model in a row: its kind in words, family, unit, the headline numbers
    (with bounds where it has them), the data behind it and a one-word quality."""
    if model_type == "covariate_record":
        from backend.maintenance import covariate_positions

        return covariate_positions.summary(doc)
    r = dict(getattr(doc, "results", None) or {})
    unit = r.get("unit") or ""
    out = {"name": doc.name, "unit": unit, "family": "life", "kind": "", "numbers": [], "counts": {},
           "quality": _quality(None, "life"), "path": None, "trend": None,
           # The two-sided bounds' level: 90%; a repairable fit saved before the rule kept 95%.
           "ci_level": float(r.get("ci_level") or (0.95 if model_type == "recurrent_model" else 0.9))}
    if model_type == "model":
        kind = getattr(doc, "kind", "distribution")
        dist = r.get("distribution_id") or getattr(doc, "distribution_id", "")
        out["path"] = f"/models/m/{doc.id}"
        # "Adjust for conditions…" on its row (model_adjust.py): a single-distribution life model.
        from backend.services import model_adjust

        try:
            out["adjustable"] = model_adjust.why_not(doc) is None
        except Exception:  # noqa: BLE001 - an odd old document: not offered
            out["adjustable"] = False
        split = r.get("split") or {}
        failed = split.get("failed")
        if failed is None and isinstance((r.get("plot") or {}).get("scatter"), dict):
            failed = len(r["plot"]["scatter"].get("x") or [])
        out["counts"] = {"failures": failed, "suspensions": split.get("running"), "n": r.get("n")}
        assumed = not getattr(doc, "dataset_id", "") and kind == "distribution"
        if kind == "joint":
            out.update(family="condition", kind="Condition and life", path=f"/models/joint/{doc.id}")
            out["counts"] = {"failures": r.get("n_events"), "suspensions": r.get("n_running"), "n": r.get("n_items")}
            if r.get("marker"):
                out["numbers"].append({"id": "marker", "label": "Reading", "text": r["marker"]
                                       + (f" ({r['marker_unit']})" if r.get("marker_unit") else "")})
            out["quality"] = _quality(r.get("n_events"), "life")
            return out
        if kind == "competing_risks":
            out["kind"] = "Competing risks"
            out["counts"] = {"failures": r.get("failed"), "suspensions": r.get("running"), "n": r.get("n")}
            out["quality"] = _quality(r.get("failed"), "life")
            return out
        params = {str(p.get("name")): p for p in r.get("params") or []}
        label = DIST_LABELS.get(dist) or r.get("distribution") or dist or "Model"
        spec = getattr(doc, "spec", None) or {}
        if assumed and spec.get("params_only") and not spec.get("per_demand") and dist in DIST_LABELS:
            # Typed in: its numbers, so the row can offer Edit parameters… (no unlink and enter again).
            out["entered"] = {"distribution": dist, "unit": spec.get("unit") or unit,
                              "params": {k: _num(v.get("value")) for k, v in params.items()}}
        if spec.get("version") and int(spec["version"]) > 1:
            # Edited since it was saved (Edit parameters…): which version this is, when, and what it was.
            out["edited"] = edited_words(spec)
        if kind == "regression":
            # A covariate (e.g. proportional-hazards) model as fitted: its covariates, and the figures at the
            # training data's averages; the stress at a position is set where it's used (an RBD block, a calculation).
            names = [c.get("name") for c in (r.get("functions") or {}).get("covariates") or [] if c.get("name")]
            means = r.get("at_covariate_means") or {}
            out["kind"] = r.get("distribution") or "Covariate model"
            out["covariates"] = names
            out["covariate_words"] = f"covariate model, covariates: {', '.join(names)}" if names else "covariate model"
            if r.get("tvc"):
                # One kind, covariate models, however fitted (Derryn, 22 Nov 2026): the data is the note.
                out["covariate_words"] += ", fitted from readings that change over time"
            if means.get("mttf") is not None:
                out["numbers"].append(_number("mean", "Mean life", means.get("mttf"), None, None, unit))
            if means.get("b10") is not None:
                out["numbers"].append(_number("b10", "B10 life", means.get("b10"), None, None, unit))
            if means.get("covariates"):
                at = ", ".join(f"{c.get('name')} {_num(c.get('value')):g}" for c in means["covariates"]
                               if _num(c.get("value")) is not None)
                out["numbers"].append({"id": "reference", "label": "at", "text": f"the fit's average covariates ({at})"})
            out["quality"] = _quality(failed, "life", warning=r.get("fit_warning"))
            return out
        if kind == "two_clock":
            # Two clocks: what one unit of the second clock costs, and the life at the fleet's typical rate
            # (the row's own rate, from the position's operating plan or set by hand, is in the detail).
            from backend import two_clocks

            words = two_clocks.results_words(r)
            k = params.get("k") or {}
            out["kind"] = r.get("distribution") or "Two clocks"
            if k.get("value") is not None:
                lo, hi = _ci(k)
                label = f"{words['first_word'][:1].upper()}{words['first_word'][1:]} per {words['second_one']}"
                out["numbers"].append(_number("k", label, k.get("value"), lo, hi, unit))
            row = next((x for x in r.get("rate_table") or [] if x.get("label") == "Typical"), None)
            if row and row.get("b10") is not None:
                out["numbers"].append(_number("b10", f"B10 life at {row.get('rate_words')}", row["b10"],
                                              row.get("b10_lower"), None, unit, "lower"))
            out["quality"] = _quality(failed, "life")
            return out
        if r.get("method") == "bayesian_update":
            # Posterior medians with 90% credible intervals (bayes_life.py), never confidence bounds.
            bayes = r.get("bayes") or {}
            out["kind"] = f"{label} (Bayesian)"
            out["credible"] = True
            out["credible_level"] = float(r.get("credible_level") or 0.9)
            out["bayes_source"] = bayes_source(r)
            if dist == "weibull" and "alpha" in params and "beta" in params:
                lo, hi = _ci(params["alpha"])
                out["numbers"].append(_number("char_life", "Characteristic life", params["alpha"].get("value"), lo, hi,
                                              unit, "credible"))
                lo, hi = _ci(params["beta"])
                out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi, "", "credible"))
            for key, label_ in (("mean", "Mean life"), ("b10", "B10 life")):
                b = bayes.get(key) or {}
                if b.get("point") is not None:
                    out["numbers"].append(_number(key, label_, b.get("point"), b.get("lower"), b.get("upper"), unit,
                                                  "credible"))
            out["quality"] = {"word": "Bayesian", "tone": "neutral",
                              "why": bayes.get("label") or "A Bayesian update of a baseline with this history."}
            return out
        out["kind"] = label if kind == "distribution" else (r.get("distribution") or label)
        hr = _num((r.get("extras") or {}).get("hr"))
        if kind == "distribution" and hr is not None and hr != 1:
            # Adjusted for conditions (model_adjust.py): its scale isn't the parameter shown, so the
            # row gives the ratio (and a Weibull's shape, which it keeps); mean and B10 follow, with hr.
            out["adjusted"] = r.get("adjusted") or {"hazard_ratio": hr}
            if dist == "weibull" and "beta" in params:
                lo, hi = _ci(params["beta"])
                out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi))
            out["numbers"].append(_number("hr", "Hazard ratio", hr, None, None, ""))
        elif kind == "distribution" and dist == "weibull" and "alpha" in params and "beta" in params:
            lo, hi = _ci(params["alpha"])
            out["numbers"].append(_number("char_life", "Characteristic life", params["alpha"].get("value"), lo, hi, unit))
            lo, hi = _ci(params["beta"])
            out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi))
        elif kind == "distribution" and dist == "exponential" and "failure_rate" in params:
            rate = _num(params["failure_rate"].get("value"))
            lo, hi = _ci(params["failure_rate"])
            out["numbers"].append(_number("mtbf", "MTBF", 1 / rate if rate else None, 1 / hi if hi else None,
                                          1 / lo if lo else None, unit))
        life = r.get("life") or {}
        mttf = life.get("mttf") or {}
        if mttf.get("value") is not None:
            out["numbers"].append(_number("mean", "Mean life", mttf.get("value"), mttf.get("lower"), None, unit,
                                          "lower"))
        b10 = next((b for b in life.get("b_lives") or [] if b.get("label") == "B10"), None)
        if b10 and b10.get("value") is not None:
            out["numbers"].append(_number("b10", "B10 life", b10.get("value"), b10.get("lower"), None, unit, "lower"))
        out["quality"] = _quality(failed, "life", assumed=assumed, warning=r.get("fit_warning"),
                                  source=entered_source_word(doc) if assumed else "")
        return out
    if model_type == "recurrent_model":
        out["path"] = f"/models/recurrent/{doc.id}"
        family = (r.get("family") or "").upper()
        model = r.get("model") or {}
        out["family"] = "repairable"
        out["kind"] = f"Repairable ({family})" if family else f"Repairable ({model.get('name') or 'model'})"
        rate_lo, rate_hi = (r.get("rocof_ci") or [None, None])[:2] if r.get("rocof_ci") else (None, None)
        if r.get("rocof") is not None:
            out["numbers"].append(_number("rate", "Failure rate now", r.get("rocof"), rate_lo, rate_hi,
                                          f"per {unit.lower().rstrip('s')}" if unit else ""))
        if r.get("mtbf") is not None:
            lo, hi = (r.get("mtbf_ci") or [None, None])[:2] if r.get("mtbf_ci") else (None, None)
            out["numbers"].append(_number("mtbf", "MTBF now", r.get("mtbf"), lo, hi, unit))
        growth = r.get("growth") or (r.get("trend") or {}).get("trend")
        words = {"deteriorating": "Getting worse", "increasing": "Getting worse", "improving": "Getting better",
                 "decreasing": "Getting better", "steady": "Steady", "none": "Steady", "constant": "Steady"}
        if growth:
            out["trend"] = words.get(str(growth).lower(), str(growth).capitalize())
        out["counts"] = {"failures": r.get("n_events"), "systems": r.get("n_systems")}
        out["quality"] = _quality(r.get("n_events"), "life", assumed=not getattr(doc, "dataset_id", ""),
                                  what="failures")
        return out
    if model_type == "degradation_model":
        out["path"] = f"/models/degradation/{doc.id}"
        out["family"] = "degradation"
        out["kind"] = "Degradation"
        path = (r.get("path_model") or {}).get("name")
        if r.get("threshold") is not None:
            mu = r.get("measurement_unit") or ""
            out["numbers"].append({"id": "threshold", "label": "Fails at",
                                   "text": f"{_num(r['threshold']):g}{(' ' + mu) if mu else ''}"
                                           + (f" · {path.lower()} path" if path else "")})
        life_model = r.get("life_model") or {}
        if life_model.get("mean") is not None:
            out["numbers"].append(_number("mean", "Mean life", life_model.get("mean"), None, None, unit))
        out["counts"] = {"units": r.get("n_units"), "readings": r.get("n_measurements")}
        out["quality"] = _quality(r.get("n_units"), "degradation", what="units measured")
        return out
    if model_type == "alt_model":
        out["path"] = f"/models/alt/{doc.id}"
        out["family"] = "accelerated"
        out["kind"] = f"Accelerated life ({r.get('distribution') or 'model'})"
        out["counts"] = {"failures": r.get("n_failures"), "n": r.get("n")}
        out["quality"] = _quality(r.get("n_failures"), "life")
        # The model as fitted: its stresses, and the life at its lowest tested level (the stress at a
        # position is set where the model is used: an RBD block, a calculation).
        labels = [st.get("label") or st.get("column") or "" for st in r.get("stresses") or []]
        out["covariates"] = labels
        plain = [re.sub(r"\s*\(.*?\)", "", x).strip().lower() or x for x in labels]  # "Temperature (°C)" → "temperature"
        out["covariate_words"] = f"accelerated life, stress: {', '.join(plain)}" if labels else "accelerated life"
        ref = _alt_reference(r)
        if ref:
            lo, hi = (ref["level"].get("own") or {}).get("life_ci") or (None, None)
            out["numbers"].append(_number("char_life", "Characteristic life", ref["level"].get("characteristic_life"),
                                          lo, hi, unit))
            out["numbers"].append({"id": "reference", "label": "at", "text": f"its lowest tested stress ({ref['words']})"})
        return out
    return out


def _alt_reference(results: dict) -> dict | None:
    """An ALT's lowest tested level, {level, stress, words}: the reference its row and plot show."""
    levels = sorted([lvl for lvl in results.get("levels") or [] if lvl.get("stress")], key=lambda lvl: lvl["stress"])
    if not levels:
        return None
    stresses = results.get("stresses") or []
    words = []
    for i, v in enumerate(levels[0]["stress"]):
        st = stresses[i] if i < len(stresses) else {}
        unit = st.get("unit") or ""
        words.append(f"{st.get('label') or st.get('column') or 'stress'} {_num(v):g}{(' ' + unit) if unit else ''}")
    return {"level": levels[0], "stress": levels[0]["stress"], "words": ", ".join(words)}


def bayes_source(results: dict) -> str:
    """A Bayesian update's Source in words: its baseline and its data ("Bayesian update of an
    assumed seal-and-bearing baseline · 0 failures, 1 suspension")."""
    bayes = results.get("bayes") or {}
    split = results.get("split") or {}
    f, s = int(split.get("failed") or 0), int(split.get("running") or 0)
    base = (bayes.get("baseline") or {}).get("name") or "a baseline"
    return (f"Bayesian update of {base} · {f} failure{'' if f == 1 else 's'}, "
            f"{s} suspension{'' if s == 1 else 's'}")


def rbds_using(db, owners, hidden=frozenset()) -> dict:
    """{model id: [{id, name}]}: the reader's RBDs with a block on each saved model."""
    from backend.services import rbds as rbds_service

    keys = ("modelId", "model_id", "saved_model_id")
    out: dict = {}
    for rbd in rbds_service.list_rbds(db, owners, hidden):
        seen = set()
        for node in (rbd.graph or {}).get("nodes") or []:
            data = node.get("data") or {}
            for part in ("model", "repair"):
                m = data.get(part)
                if isinstance(m, dict):
                    for k in keys:
                        if isinstance(m.get(k), str) and m[k]:
                            seen.add(m[k])
        for mid in seen:
            out.setdefault(mid, []).append({"id": rbd.id, "name": rbd.name})
    return out


def _date_words(iso) -> str:
    try:
        from datetime import datetime as _dt

        d = _dt.fromisoformat(str(iso).replace("Z", "+00:00"))
        return f"{d.day} {d.strftime('%b %Y')}"
    except (TypeError, ValueError):
        return ""


_PARAM_WORDS = {"alpha": "α", "beta": "β", "failure_rate": "failure rate", "mu": "μ", "sigma": "σ"}


def edited_words(spec: dict) -> dict | None:
    """A model edited from parameters: {version, at, was, text} ("Version 2, edited 2 Dec 2026; was
    Weibull, alpha 3,000, beta 1.4, in hours"), or None for one never edited."""
    version = int((spec or {}).get("version") or 1)
    if version <= 1:
        return None
    prev = ((spec or {}).get("versions") or [{}])[-1] or {}
    nums = ", ".join(f"{_PARAM_WORDS.get(p.get('name'), p.get('name'))} {_num(p.get('value')):,g}" for p in prev.get("params") or []
                     if isinstance(p, dict) and isinstance(p.get("value"), (int, float)))
    dist = DIST_LABELS.get(prev.get("distribution_id")) or prev.get("distribution_id") or ""
    was = ", ".join(x for x in (dist, nums) if x) + (f", in {str(prev.get('unit')).lower()}" if prev.get("unit") else "")
    at = _date_words(spec.get("edited_at") or prev.get("to"))
    text = f"Version {version}, edited{' ' + at if at else ''}" + (f"; version {version - 1} was {was}" if was else "")
    return {"version": version, "at": spec.get("edited_at") or prev.get("to"), "was": was, "text": text}


def describe(m, db, owners, hidden, links: list[dict], age: float | None = None) -> list[dict]:
    """Each link with its model's summary (``model`` null when the reader can't open it
    any more: deleted, or not theirs) and what uses the model: the RCM decisions that
    link it as evidence and the RBDs with a block on it; ``unit_check``: a life in a unit no counter
    ageing its position counts (:func:`unit_check`), else None."""
    fetch = fetcher(db, owners, hidden)
    decisions = m.decisions_using() if links else {}
    rbds = rbds_using(db, owners, hidden) if links else {}
    # The tasks whose interval an Optimise rests on each model ("sets the interval of").
    from backend.maintenance.task_optimise import tasks_set_by

    sets = tasks_set_by(m, db, owners, hidden, [x["model_id"] for x in links if x["model_type"] in ("model", "degradation_model")])
    out = []
    checked: dict = {}  # (position, unit): its unit check, worked out once
    for link in links:
        doc = fetch(link["model_type"], link["model_id"])
        etype = EVIDENCE_TYPE.get(link["model_type"])
        used = decisions.get((etype, link["model_id"]), []) if etype else []
        if link["model_type"] == "rbd":
            model = rbd_summary(db, owners, doc, age) if doc is not None else None
        else:
            model = summary(link["model_type"], doc) if doc is not None else None
        if link["model_type"] == "recurrent_model" and model is not None:
            model = repairable_rate_now(m, link, doc, model)
        text = (model or {}).get("bayes_source") or source_text(link)
        if link.get("role") == "assigned" and doc is not None and link["model_type"] == "model" \
                and not (link.get("source") or {}).get("adjusted"):
            # A model typed in with where its numbers come from (#1013): "Supplier's figure: DS-200".
            said = entered_source(doc)
            if said:
                text = said
        if (link.get("source") or {}).get("binding_words"):  # covariates fixed here (covariate_positions.py)
            text = f"{text} ({link['source']['binding_words']})"
        elif link.get("role") == "library" and doc is not None and link["model_type"] == "model":
            # A record with every covariate set here (a pipe's length...): its covariates, fixed, read
            # from the saved model (one saved before covariates kept only its length).
            from backend.maintenance.library_models import covariates_of

            fixed = covariates_of(getattr(doc, "results", None))
            if fixed["words"]:
                text = f"{text} (fixed here: {fixed['words']})"
        if link["model_type"] == "rbd":
            text = rbd_source(link, model)
        if model and model.get("covariate_words") and link.get("role") in ("assigned", "design"):
            text = f"{text} ({model['covariate_words']})"
        if model and is_prediction(link):
            # A parts count (or a built item's copy of its design's): said as one, with what it
            # covers in the headline and its figures rounded as the parts count rounds them (W4).
            pred = prediction_doc_of(db, owners, link, doc)
            model = {**model, "kind": "Prediction (parts count)", "family": "life",
                     "numbers": [_round_number(n) for n in model.get("numbers") or []],
                     "quality": {"word": "Predicted", "tone": "neutral",
                                 "why": "A handbook parts count: no failure data behind it, and no bounds."}}
            covers = prediction_covers((pred.results or {}) if pred is not None else {})
            if covers:
                model["covers"] = covers
        check = None
        if model and model.get("family") == "life" and link["model_type"] == "model":
            key = (link.get("position_id"), model.get("unit"))
            if key not in checked:
                checked[key] = unit_check(m, *key)
            check = checked[key]
        out.append({**link, "model": model,
                    "source_text": text, "stale": stale(m, link), "unit_check": check,
                    "used_by": {"decisions": used, "rbds": rbds.get(link["model_id"], []),
                                "tasks": sets.get(link["model_id"], [])}})
    return out


def _age_words(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.3g}"


def repairable_rate_now(m, link: dict, doc, model: dict) -> dict:
    """A repairable model's row: its failure rate and MTBF "now" at the position's age (its item's
    counter, else its duty since fitted: the age missions read, rbd_tree_plan.block_age), from the
    model's own intensity. Where no age can be read, or the model can't be evaluated at one, the
    stored figures stay, labelled with where they're taken (the end of its record, or the horizon of
    a model typed in), never "now"."""
    from backend import recurrent as recurrent_fit
    from backend.maintenance import rbd_tree_plan
    from backend.units import unit_in_text

    r = getattr(doc, "results", None) or {}
    unit = r.get("unit") or ""
    nums = model.get("numbers") or []
    if not any(n.get("id") in ("rate", "mtbf") for n in nums):
        return model
    age, rate = None, None
    position = m.s.node(m.org, link.get("position_id")) if link.get("position_id") else None
    if position is not None and unit:
        try:
            age = _num(rbd_tree_plan.block_age(m, position, unit).get("age"))
        except Exception:  # noqa: BLE001 - no age: the stored figures, said where they're from
            age = None
    if age is not None and age > 0 and (r.get("model") or {}).get("id") and r.get("params"):
        try:
            live = recurrent_fit._as_cif_model({"model_id": r["model"]["id"], "params": r["params"]})
            rate, _ = recurrent_fit._rates_at(live, age)
        except Exception:  # noqa: BLE001 - a family with no closed-form intensity
            rate = None
    words = unit_in_text(unit) or unit.lower()
    if rate is not None and rate > 0:
        at = f"at {_age_words(age)} {words} (its age now)"
        out = []
        for n in nums:
            if n.get("id") == "rate":
                n = {**_number("rate", "Failure rate now", rate, None, None, n.get("unit")), "at": at}
            elif n.get("id") == "mtbf":
                n = {**_number("mtbf", "MTBF now", 1.0 / rate, None, None, n.get("unit")), "at": at}
            out.append(n)
        return {**model, "numbers": out, "rate_age": age}
    ref = _num(r.get("horizon")) if r.get("from_params") else _num(r.get("end_of_observation"))
    where = "the model's horizon" if r.get("from_params") else "the end of its record"
    at = f"at {_age_words(ref)} {words} ({where})" if ref else f"at {where}"
    out = []
    for n in nums:
        if n.get("id") == "rate":
            n = {**n, "label": "Failure rate", "at": at}
        elif n.get("id") == "mtbf":
            n = {**n, "label": "MTBF", "at": at}
        out.append(n)
    return {**model, "numbers": out}


def ages_now(m, fetch, position_id: str) -> list[dict]:
    """Each life attached to a position (not its RBD or a parts count), with the fitted item's age now
    in that life's own unit: the age its forecasts, missions and model panel read
    (rbd_tree_plan.block_age). A life in a measure of use reads the nearest counter in that unit: the
    item's own, the position's, one on a position above it, or one on the asset it's at (a set, an
    aircraft), so a counter on the asset ages every part in it. Each row: {link_id, model, unit, age,
    basis, note, fitted_on, counter {id, name, on {id, name, kind}}} or {link_id, model, unit, age None,
    reason}; with ``unit_check`` where no counter ageing it counts its life's unit (:func:`unit_check`).
    ``life_data`` stays the calendar (days in service, for fitting)."""
    from backend.maintenance import rbd_tree_plan

    position = m.s.node(m.org, position_id)
    if position is None:
        return []
    out = []
    for link in m._model_links(position_id):
        if link.get("model_type") == "rbd" or is_prediction(link):
            continue
        doc = fetch(link["model_type"], link["model_id"])
        unit = str(((getattr(doc, "results", None) or {}).get("unit") or "") if doc is not None else "").strip()
        row = {"link_id": link["id"], "model": link.get("name") or "", "unit": unit}
        check = unit_check(m, position_id, unit) if link.get("model_type") == "model" else None
        if check:
            row["unit_check"] = check
        if not unit:
            out.append(row | {"age": None, "reason": "its life has no unit" if doc is not None
                              else "its model can't be opened"})
            continue
        got = rbd_tree_plan.block_age(m, position, unit)
        if got.get("age") is None:
            out.append(row | {"age": None, "reason": got.get("reason") or "no age to read"})
            continue
        row |= {"age": round(float(got["age"]), 2), "basis": got.get("basis") or "", "note": got.get("note") or "",
                "fitted_on": got.get("fitted_on")}
        counter = got.get("counter")
        if counter and counter.get("id"):
            held = m.s.out(m.org, counter["id"], "ON")
            row["counter"] = {"id": counter["id"], "name": counter.get("name") or "",
                              "on": held and {"id": held[0]["id"], "name": held[0].get("name") or "",
                                              "kind": held[0]["label"].lower()} or None,
                              "reading": counter.get("reading"), "read_on": counter.get("read_on")}
            # Read some days ago: the age is the reading plus what its plan (or rate) adds since.
            if got.get("projected"):
                row["projected"] = {"added": round(float(got["projected"]["added"]), 2), "by": got["projected"]["by"]}
        out.append(row)
    return out


def is_prediction(link: dict) -> bool:
    """A parts-count row: the position's own (role prediction), or a built item's copy of its
    design's (role design, from a prediction)."""
    return link.get("role") == "prediction" or (
        link.get("role") == "design" and (link.get("source") or {}).get("design_role") == "prediction")


def prediction_doc_of(db, owners, link: dict, model_doc=None):
    """The saved parts count behind a parts-count row (its own link names it; a built item's copy
    reads it from the model), or None."""
    from backend.services import reliability_prediction as rp

    pid = (link.get("source") or {}).get("prediction_id") or (
        (getattr(model_doc, "results", None) or {}).get("prediction_id") if model_doc is not None else None)
    return rp.get_prediction(db, pid, owners) if pid else None


def _sig3(x: float) -> float:
    import math

    if not x:
        return x
    return round(x, 2 - int(math.floor(math.log10(abs(x)))))


def _round_number(n: dict) -> dict:
    """A parts count's figure shown to three significant figures (``text``), as its own page
    writes it, so one page never shows 5,768 and 5,770 for the same MTBF."""
    if not isinstance(n, dict) or n.get("text") or not isinstance(n.get("value"), (int, float)):
        return n
    v = _sig3(float(n["value"]))
    unit = str(n.get("unit") or "").lower()
    shown = f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.3g}"
    return {**n, "text": f"{shown}{(' ' + unit) if unit else ''}"}  # the value itself stays exact


def prediction_covers(results: dict) -> dict | None:
    """What a parts count leaves out, for its headline: {short ("electronics only: 3 lines left
    out"), words (with the lines' names), left_out: [{name, quantity, why}]}, or None when it
    covers its whole parts list. Why: "MTBF 5,768 h · All failures of this position" over a
    count that left out the battery, propellers and airframe overstated what it covers."""
    def q(ln):
        n = ln.get("quantity") or 1
        return ln.get("name") or ln.get("reference") or "a line", n

    out = []
    for key, why in (("excluded", "not an electronic part"), ("unassigned", "no handbook part type"),
                     ("needs_conditions", "needs its conditions"), ("left_out", "left out by hand")):
        for ln in results.get(key) or []:
            name, n = q(ln)
            out.append({"name": name, "quantity": n, "why": why})
    if not out:
        return None
    k = len(out)
    electronic = any(x["why"] == "not an electronic part" for x in out)
    lead = "electronics only" if electronic else "part of the parts list"
    short = f"{lead}: {k} line{'s' if k != 1 else ''} left out"
    names = "; ".join(_qty_name(x) for x in out[:8])
    more = f" and {k - 8} more" if k > 8 else ""
    return {"short": short, "words": f"{short[0].upper()}{short[1:]} ({names}{more})", "left_out": out}


def _qty_name(x: dict) -> str:
    return x["name"] if x["quantity"] == 1 else f"{x['name']} ×{x['quantity']:g}"


def _placeholders(graph: dict) -> list[str]:
    """The blocks of a built diagram with no model (or, built before, a placeholder)."""
    out = []
    for n in (graph or {}).get("nodes") or []:
        d = n.get("data") or {}
        if (d.get("model") or {}).get("placeholder") or (
                n.get("type") == "component" and not d.get("model") and not d.get("rbd")
                and d.get("state") not in ("working", "failed")):
            out.append(d.get("label") or n.get("id"))
    return out


def rbd_summary(db, owners, doc, age: float | None = None) -> dict:
    """An RBD in a row: the system's mean life, B10 and (with ``age``) reliability there, from the exact
    analysis (no simulation: a repairable diagram's availability is simulated on its own page),
    and its placeholders."""
    from backend.services import rbds as rbds_service

    from backend.services import rbd_placeholders

    graph = doc.graph or {}
    unit = graph.get("unit") or ""
    blocks = [n for n in graph.get("nodes") or [] if n.get("type") not in ("input", "output")]
    # Placeholders counted through every sub-system (W2, 19 Nov 2026): a diagram of six
    # sub-systems whose 27 blocks are all placeholders says "27 of 27", never "1 placeholder".
    resolve_subsystem, _ = rbds_service.resolvers(db, owners)
    t = rbd_placeholders.tally(graph, resolve_subsystem)
    ph = list(t["names"])
    most = rbd_placeholders.mostly(t)
    out = {"name": doc.name, "unit": unit, "family": "rbd", "kind": "RBD", "numbers": [], "trend": None,
           # blocks: the diagram's own; placeholders: basic blocks that are placeholders, at any depth.
           "counts": {"blocks": len(blocks), "placeholders": t["placeholders"], "basic_blocks": t["basic"],
                      "basic_placeholders": t["placeholders"], "nested": rbd_placeholders.nested(t)},
           "placeholders": ph, "placeholder_blocks": rbd_placeholders.summary(t),
           "path": f"/systems/b/{doc.id}", "repairable": bool(graph.get("repairable")),
           "quality": ({"word": f"{t['placeholders']:,} of {t['basic']:,} need a model" if rbd_placeholders.nested(t)
                        else f"{t['placeholders']} need{'s' if t['placeholders'] == 1 else ''} a model",
                        "tone": "danger" if most else "warning",
                        "why": (f"{rbd_placeholders.words(t).capitalize()} ({rbd_placeholders.names_text(t)}): "
                                "the figures aren't real until each has one.")}
                       if ph else {"word": "", "tone": "neutral", "why": ""})}
    if graph.get("repairable"):
        out["numbers"].append({"id": "reference", "label": "", "text": "a repairable diagram: open it to simulate "
                                                                       "availability"})
        return out
    try:
        res = rbds_service.analyze_graph(db, graph, owners, at_times=[float(age)] if age else None)
    except Exception as err:  # noqa: BLE001 - a row says why rather than failing the read
        out["analysis_error"] = client_message(err, where="position RBD analysis")[:300]
        return out
    # A non-repairable diagram has no repair, so its mean is the mean life (time to the
    # system's first failure), never an MTBF; one that can be infinite (a cure fraction, a
    # block that never fails) isn't shown as a number. The system curve is exact from the
    # blocks' point models, so neither has bounds: the note says so.
    exact = "no bounds: the system curve is exact from the blocks' point models"
    mean = _number("mean", "Mean life", res.get("mttf"), None, None, unit) | {"note": exact}
    if mean["value"] is None:
        mean = {**mean, "text": "not finite (the system may never fail)", "note": ""}
    out["numbers"].append(mean)
    b10 = _number("b10", "B10 life", (res.get("blife") or {}).get("b10"), None, None, unit)
    out["numbers"].append(b10 | {"note": exact if b10["value"] is not None else ""})
    at = res.get("at") or {}
    if age and at.get("sf"):
        r = _num(at["sf"][0])
        u = unit.lower()
        out["numbers"].append({"id": "reference", "label": "", "text": f"reliability {r:.1%} at {_num(age):g}{(' ' + u) if u else ''}"
                               if r is not None else ""})
        out["at_age"] = {"age": float(age), "reliability": r}
    out["curves"] = {"x": res.get("time"), "sf": (res.get("system") or {}).get("sf"), "hf": None, "sf_lower": None,
                     "sf_upper": None, "band": None, "what": "System reliability"}
    return out


def rbd_source(link: dict, model: dict | None) -> str:
    """An RBD row's Source: "Built from 5 positions inside · 2 need a model" or "Linked: <name>"."""
    src = link.get("source") or {}
    counts = (model or {}).get("counts") or {}
    ph = counts.get("basic_placeholders", len((model or {}).get("placeholders") or []))
    basic = counts.get("basic_blocks") or 0
    if ph and basic > 1 and counts.get("nested"):
        tail = f" · {ph:,} of {basic:,} basic blocks {'needs' if ph == 1 else 'need'} a model"
    else:
        tail = f" · {ph} {'needs' if ph == 1 else 'need'} a model" if ph else ""
    if src.get("built_from") is not None:
        n = int(src["built_from"])
        return f"Built from {n} position{'s' if n != 1 else ''} inside{tail}"
    if src.get("new"):
        return f"New RBD{' (one block for the position itself)' if src['new'] == 'self' else ''}{tail}"
    return f"Linked: {(model or {}).get('name') or link.get('name') or 'an RBD'}{tail}"


_FLIGHT_HOURS = frozenset({"flight hour", "flight hours", "fh", "flight hrs", "flight hr"})
_USE_ALIASES = {"landing": "landings", "start": "starts", "cycle": "cycles", "kilometre": "km", "kilometres": "km",
                "kilometer": "km", "kilometers": "km"}


def _unit_key(unit) -> str:
    """A life's or counter's unit, as the two are compared for the unit check: flight hours apart from
    other running hours (an engine runs on the ground too), else one spelling per measure."""
    from backend.services import running_clock

    text = " ".join(str(unit or "").lower().split()).rstrip(".")
    if text in _FLIGHT_HOURS:
        return "flight hours"
    if running_clock.is_running_hours(text):
        return "hours"
    return _USE_ALIASES.get(text, text)


def _counter_key(counter: dict) -> str:
    """A counter's measure for the unit check. Counters keep running hours as "hours" however they
    were named (a flight hours counter ages a life in hours), so one named for flight hours
    ("Airframe flight hours") is read as flight hours."""
    key = _unit_key(counter.get("unit"))
    if key == "hours" and "flight" in str(counter.get("name") or "").lower():
        return "flight hours"
    return key


def _unit_words(unit) -> str:
    key = _unit_key(unit)
    return "running hours" if key == "hours" else str(unit or "").strip().lower()


def unit_check(m, position_id: str | None, unit) -> str | None:
    """A life whose unit no counter that ages its position counts (its own, or one above it, as ages
    read them): an engine's life in running hours on an aircraft whose counters count flight hours
    and landings. Worked out when read, so a counter added after the life is checked too. The
    words to show, or None: a calendar life, no counters at all (it runs at its duty), or a counter
    in its unit."""
    from backend.maintenance.service import _is_calendar, _use_chain

    if not position_id or not str(unit or "").strip() or _is_calendar(str(unit)):
        return None
    position = m.s.node(m.org, position_id)
    if not position:
        return None
    counters = []
    for nid in _use_chain(m.s, m.org, position_id):
        for mp in m.s.inn(m.org, nid, "ON"):
            if mp.get("label") == "MeasurementPoint" and mp.get("kind") == "counter" and not mp.get("retired") \
                    and not _is_calendar(mp.get("unit") or ""):
                counters.append(mp)
    if not counters or any(_counter_key(c) == _unit_key(unit) for c in counters):
        return None
    units = list(dict.fromkeys(_unit_words(_counter_key(c)) for c in counters))
    life = _unit_words(unit)
    said = f"Its life is in {life}, but the counters that age {position['name']} count {' and '.join(units)}"
    reader = m._use_counter(position_id, unit)
    if reader is not None:
        clock = _unit_words(_counter_key(reader))
        return (f"{said}: its age is read from {reader['name']} ({clock}). "
                f"Check the life's unit: {life} and {clock} aren't the same clock.")
    return f"{said}: none counts {life}, so its age can't be read from them. Check the life's unit, or add a {life} counter."


def stale(m, link: dict) -> str | None:
    """Why a model fitted from maintenance records is out of date, or None: the records it
    was fitted on (at the position, or pooled over its class) differ from today's, in
    either direction (a failure since, a record corrected or deleted, changed dates). A
    class model attached as it is (From the class…) is out of date when the class's is.
    Said as labelled facts and what to do: "Out of date: fitted on 8 failures, 5
    suspensions; records now 5 failures, 4 suspensions. Refit it"."""
    role = link.get("role")
    src = link.get("source") or {}
    sv = _sv()
    if role == "class":
        got = m.class_model_out_of_date(src.get("class_key") or src.get("class_name") or "")
        return f"Out of date: the class model is {got['text'][0].lower()}{got['text'][1:]}. Refit the class's model" \
            if got else None
    if role not in ("fitted", "bayesian") or src.get("failures") is None:
        return None
    try:
        if src.get("scope") == "class":
            rows = m.class_life_data(src.get("class_key") or src.get("class_name") or "")["rows"]
        elif src.get("scope") == "position":
            rows = m.life_data(link["position_id"])
        else:
            return None
    except (sv.NotFound, sv.Invalid):
        return None
    from backend.maintenance import rcm_evidence

    texts = {(f.get("text") or "").strip().lower() for f in link.get("failure_modes") or []}
    rows = _rows_for(m, rcm_evidence.in_window(rows, src.get("window")), texts)
    if role == "bayesian":
        # An update keeps the failures it took, not its suspensions: out of date when there are more.
        more = model_basis.counts(rows)[0] - int(src["failures"])
        return f"{more} failure{'s' if more != 1 else ''} since it was updated: update it with them" if more > 0 \
            else None
    got = model_basis.change(src, rows)
    return f"Out of date: {got['text'][0].lower()}{got['text'][1:]}. Refit it" if got else None


def _curves(model_type: str, doc, db, owners) -> dict | None:
    """The plot's lines: reliability and hazard over time, with the reliability's 90%
    two-sided bounds where the model has them (``band`` says the level)."""
    r = dict(doc.results or {})
    if model_type == "model" and doc.kind == "joint":
        s = r.get("survival_new") or {}
        if s.get("x") and s.get("sf"):
            return {"x": s["x"], "sf": s["sf"], "sf_lower": s.get("sf_lower"), "sf_upper": s.get("sf_upper"),
                    "hf": None, "what": "Reliability of a new unit",
                    "band": {"kind": "confidence", "level": float(r.get("confidence") or 0.95)}
                    if s.get("sf_lower") else None}
        return None
    if model_type == "alt_model":
        # At its lowest tested level, with the Wald band: the model as fitted (a position's stress is set
        # where the model is used).
        ref = _alt_reference(r)
        if not ref:
            return None
        from backend.services import alt as alt_service

        try:
            ev = alt_service.evaluate(db, doc.id, list(ref["stress"]), owners)
        except Exception:  # noqa: BLE001 - no plot rather than a failed read
            return None
        c = ev.get("curves") or {}
        band = (ev.get("bounds") or {}).get("band") or {}
        out = {"x": c.get("x"), "sf": c.get("sf"), "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
               "band": None, "what": f"Reliability at its lowest tested stress ({ref['words']})"}
        if band.get("x") and band.get("lower") and len(band["x"]) == len(band["lower"]):
            import numpy as np

            x = np.asarray(c.get("x") or [], dtype=float)
            if len(x):
                out["sf_lower"] = np.interp(x, band["x"], band["lower"]).tolist()
                out["sf_upper"] = np.interp(x, band["x"], band["upper"]).tolist()
                out["band"] = {"kind": "confidence", "level": float((ev.get("bounds") or {}).get("confidence") or 0.9)}
        return out if out["x"] and out["sf"] else None
    if model_type == "model":
        c = (r.get("functions") or {}).get("curves") or {}
        if not c.get("x") or not c.get("sf"):
            return None
        out = {"x": c["x"], "sf": c["sf"], "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
               "what": "Reliability at the fit's average covariates" if doc.kind == "regression" else "Reliability",
               "band": None}
        if model_type == "model" and (doc.spec or {}).get("method") == "bayesian_update":
            # The posterior-predictive band: the credible interval on R(t) at each age (SurPyval's cri),
            # from the model rebuilt from its recipe; never confidence bounds.
            from backend.services import bayes_life

            level = float(r.get("credible_level") or bayes_life.LEVEL)
            try:
                band = bayes_life.rebuild(doc.spec).cri(c["x"], alpha_ci=1 - level)
                out["sf_lower"] = [bayes_life._f(v) for v in band[:, 0]]
                out["sf_upper"] = [bayes_life._f(v) for v in band[:, 1]]
                out["band"] = {"kind": "credible", "level": level}
            except Exception:  # noqa: BLE001 - the line stands without its band
                pass
        elif model_type == "model" and doc.kind in ("distribution", "discrete") and doc.dataset_id:
            from backend.services import models as models_service

            try:
                cb = models_service.confidence(db, doc.id, {"on": "sf"}, owners)
                if cb.get("lower") and len(cb["lower"]) == len(c["x"]):
                    out["sf_lower"], out["sf_upper"] = cb.get("lower"), cb.get("upper")
                    out["band"] = {"kind": "confidence", "level": round(1.0 - float(cb.get("alpha_ci") or 0.1), 6)}
            except Exception:  # noqa: BLE001 - the line stands without its bounds
                pass
        return out
    if model_type == "degradation_model":
        c = (r.get("life_model") or {}).get("curves") or {}
        if c.get("x") and c.get("sf"):
            return {"x": c["x"], "sf": c["sf"], "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
                    "what": "Reliability (from the wear reaching its limit)"}
        return None
    if model_type == "recurrent_model":
        mcf = r.get("mcf") or {}
        x, y = mcf.get("x") or mcf.get("t"), mcf.get("y") or mcf.get("mcf") or mcf.get("model")
        if isinstance(x, list) and isinstance(y, list) and len(x) == len(y) and x:
            return {"x": x, "mcf": y, "what": "Expected failures so far (mean cumulative function)"}
        return None
    return None


def _params(doc) -> list[dict]:
    rows = []
    for p in (doc.results or {}).get("params") or []:
        if not isinstance(p, dict) or "value" not in p:
            continue
        lo, hi = _ci(p)
        rows.append({"name": str(p.get("name")), "label": p.get("part_label") or "", "value": _num(p.get("value")),
                     "lower": lo, "upper": hi, "meaning": p.get("meaning") or ""})
    return rows


def origin_text(link: dict, doc) -> str:
    """Where the model's time starts, in words."""
    unit = ((doc.results or {}).get("unit") or "").lower() if doc is not None else ""
    if link.get("role") == "fitted":
        return "Days in service, from the day each item was fitted to the position."
    if link.get("model_type") == "recurrent_model":
        return f"The system's age{f' in {unit}' if unit else ''}: failures and repairs counted from the start of records."
    return f"Age since new{f', in {unit}' if unit else ''}, as in the saved model."


def entered_source(doc) -> str:
    """Where a typed-in model's numbers come from, as saved with it (its notes' first line), or ""
    for a fitted model or one saved without."""
    spec = getattr(doc, "spec", None) or {}
    if not spec.get("params_only"):
        return ""
    first = str(spec.get("notes") or "").strip().splitlines()
    return first[0][:160] if first else ""


def source_text(link: dict, position_name: str = "") -> str:
    """How the model came to the position, in words."""
    src = link.get("source") or {}
    role = link.get("role")
    if role == "fitted":
        f, s = src.get("failures") or 0, src.get("suspensions") or 0
        counts = f"{f} failure{'' if f == 1 else 's'}, {s} suspension{'' if s == 1 else 's'}"
        if src.get("window"):
            from backend.maintenance.rcm_decisions import window_words

            counts += f", only {window_words(src['window'])}"
        if src.get("scope") == "class":
            return f"Fitted from the class {src.get('class_name') or ''}'s pooled history: {counts}".replace("  ", " ")
        if src.get("scope") == "design":
            return f"Fitted from the built units' history: {counts}"
        return f"Fitted from this position's history: {counts}"
    if role == "class":
        return f"From the class {src.get('class_name') or ''}".strip()
    if role == "bayesian":
        return src.get("label") or f"Bayesian update of {src.get('baseline') or 'a baseline'}"
    if role == "design":
        if src.get("design_role") == "prediction":
            return "From the product's design: its parts count"
        return "From the product's design"
    if role == "library" and not src.get("adjusted"):
        from backend.maintenance.library_models import source_text as library_source

        return library_source(src)
    if role == "prediction":
        env = src.get("environment_name") or src.get("environment") or ""
        return f"Predicted from its parts list (parts count{', ' + env if env else ''})"
    if src.get("adjusted"):
        adj = src["adjusted"]
        base = src.get("library") and role == "library"
        if base:
            from backend.maintenance.library_models import source_text as library_source

            start = library_source(src)
        else:
            start = f"From {adj.get('from_name') or 'a saved model'}"
        return f"{start}, adjusted for conditions (×{float(adj.get('hazard_ratio') or 1):.4g} hazard)"
    return f"Assigned: {link.get('name') or 'a saved model'}"


def detail(m, db, owners, hidden, link_id: str, age: float | None = None) -> dict:
    """One link in full, for the panel: the model's summary, its parameters with bounds,
    the plot's lines, the data behind it (counts, unit, where time starts), what uses it
    and the notes. An RBD: its blocks (each block's model and the position it came from)
    and the system figures (``age``: the reliability there)."""
    link = m.model_link(link_id)
    [row] = describe(m, db, owners, hidden, [link], age)
    doc = fetcher(db, owners, hidden)(link["model_type"], link["model_id"])
    pos = m.s.node(m.org, link["position_id"], "Position") or {}
    if link["model_type"] == "rbd":
        return {**row, "position": {"id": pos.get("id"), "name": pos.get("name", "")}, "params": [],
                "curves": (row.get("model") or {}).get("curves"), "origin": "", "model_notes": "",
                "blocks": rbd_blocks(m, link, doc, _rbd_resolver(db, owners)) if doc is not None else [], "stress_note": None, "prediction": None}
    notes = ""
    if doc is not None:
        notes = str(((doc.spec or {}).get("notes")) or (doc.results or {}).get("notes") or "")
        if not isinstance(notes, str):
            notes = ""
    return {**row, "position": {"id": pos.get("id"), "name": pos.get("name", "")},
            "two_clock": two_clock_detail(m, db, owners, link, doc),
            "source_text": row["source_text"],
            "params": _params(doc) if doc is not None else [],
            "curves": _curves(link["model_type"], doc, db, owners) if doc is not None else None,
            "origin": origin_text(link, doc), "model_notes": notes[:2000],
            # A covariate model is shown as fitted: the stress is set where it's used.
            "stress_note": (f"Covariates: {(link.get('source') or {})['binding_words']}." if (
                link.get("source") or {}).get("binding_words") else
                "Shown as fitted. The stress (or covariates) at this position is set where the model is "
                "used: an RBD block or a calculation." if (row.get("model") or {}).get("covariate_words")
                else None),
            "prediction": prediction_detail(db, owners, link, doc) if is_prediction(link) else None}


def usage_rate_for(m, link: dict, doc) -> dict | None:
    """The usage rate (second clock per unit of the first) a row on a life on two clocks uses,
    and where it came from: the row's own (set by hand) first, then the position's operating plan
    (only when the second clock is starts or runs: a plan counts runs, not landings or cycles),
    then the fleet's typical rate in the data it was fitted to. {rate, source (set | plan | fleet),
    text, plan (the plan's rate, when it applies), clocks (the words), plan_refused (a plan that
    can't give this unit, in words)}; None for any other model."""
    from backend import two_clocks

    if doc is None or getattr(doc, "kind", "") != two_clocks.KIND:
        return None
    words = two_clocks.results_words(doc.results)
    runs = words["second_word"].lower() in two_clocks.RUN_UNITS
    plan = m.plan_usage_rate(link["position_id"]) if link.get("position_id") else None
    refused = None
    if plan is not None and not runs:
        # The plan counts runs (its starts), so it can't say how many landings or cycles the unit makes.
        refused = (f"The operating plan counts runs, not {words['second_word']}: set the {words['rate_unit']} "
                   "here.")
        plan = None
    own = link.get("usage_rate")
    base = {"clocks": words, "plan_refused": refused}
    if own is not None:
        return {**base, "rate": float(own), "source": "set", "plan": plan,
                "text": "Set here by hand" + (f" (the operating plan gives {two_clocks.rate_words(plan['rate'], words)})."
                                               if plan else ".")}
    if plan is not None:
        return {**base, "rate": plan["rate"], "source": "plan", "plan": plan, "text": plan["text"]}
    typical = (doc.results or {}).get("default_rate")
    lead = refused or (f"No operating plan here says how often it starts: set the {words['rate_unit']}." if runs
                       else f"Set the {words['rate_unit']} this position sees.")
    if typical is None:
        return {**base, "rate": None, "source": None, "plan": None, "text": lead}
    return {**base, "rate": float(typical), "source": "fleet", "plan": None,
            "text": f"{lead} Until then this is the typical rate in the data it was fitted to."}


def two_clock_detail(m, db, owners, link: dict, doc) -> dict | None:
    """A row on a life on two clocks: the rate it uses and where from, and the life at it."""
    from backend import two_clocks
    from backend.services import models as models_service

    rate = usage_rate_for(m, link, doc)
    if rate is None:
        return None
    out = {"usage_rate": rate, "at_rate": None, "clocks": rate.get("clocks")}
    if rate["rate"] is None:
        return out
    try:
        live = models_service.two_clock_live(db, doc, owners)
        out["at_rate"] = two_clocks.at_rate(live, rate["rate"], (doc.results or {}).get("unit") or "",
                                            {"kind": rate["source"], "text": rate["text"]})
    except Exception:  # noqa: BLE001 - the row still shows; the life waits for a working model
        out["at_rate"] = None
    return out


def model_uses(m, position_id: str) -> dict:
    """Where the saved models sit on positions, seen from one position (the Assign list groups by it):
    {top: {id, name} (the top of the position's own tree, a product or an asset), uses: [{model_type,
    model_id, position_id, position_name, top_id, top_name, here}]}, ``here`` when the position is in the
    same tree."""
    top = m._top_of(position_id)
    tops: dict = {}
    uses = []
    for link in m.s.nodes(m.org, "ModelLink"):
        pid = link.get("position_id")
        if link.get("removed") or not link.get("model_id"):
            continue
        pos = m.s.node(m.org, pid, "Position")
        if pos is None or pos.get("retired"):
            continue
        if pid not in tops:
            try:
                tops[pid] = m._top_of(pid)
            except Exception:  # noqa: BLE001 - a position whose tree can't be read is left out
                tops[pid] = None
        t = tops[pid]
        if t is None:
            continue
        uses.append({"model_type": link.get("model_type") or "model", "model_id": link["model_id"],
                     "position_id": pid, "position_name": pos.get("name") or "", "top_id": t["id"],
                     "top_name": t.get("name") or "", "here": t["id"] == top["id"]})
    uses.sort(key=lambda u: (not u["here"], u["top_name"].lower(), u["position_name"].lower()))
    return {"top": {"id": top["id"], "name": top.get("name") or ""}, "uses": uses}


def positions_using(m, model_id: str) -> list[dict]:
    """The positions a saved model is assigned to (the model page's "Used in"): [{model_id,
    position_id, position_name, top_id, top_name}], retired positions and removed links left out."""
    out = []
    for link in m.s.nodes(m.org, "ModelLink"):
        if link.get("removed") or link.get("model_id") != model_id:
            continue
        pid = link.get("position_id")
        pos = m.s.node(m.org, pid, "Position")
        if pos is None or pos.get("retired"):
            continue
        try:
            top = m._top_of(pid) or {}
        except Exception:  # noqa: BLE001 - a position whose tree can't be read is named alone
            top = {}
        out.append({"model_id": model_id, "position_id": pid, "position_name": pos.get("name") or "",
                    "top_id": top.get("id"), "top_name": top.get("name") or ""})
    return out


def link_saved(m, db, owners, hidden, position_id: str, model_type: str, model_id: str, failure_mode_ids=None,
               note: str = "", replace_link_id: str | None = None) -> dict:
    """Attach a saved model the reader can open (theirs or a sample) to a position."""
    sv = _sv()
    if model_type not in MODEL_TYPES:
        raise sv.Invalid(f"The model type is one of {', '.join(MODEL_TYPES)}.")
    doc = fetcher(db, owners, hidden)(model_type, str(model_id or ""))
    if doc is None:
        raise sv.NotFound(f"Model {model_id}")
    adjusted = (getattr(doc, "spec", None) or {}).get("adjusted") if model_type == "model" else None
    source = {"adjusted": {k: adjusted.get(k) for k in ("from_model_id", "from_name", "hazard_ratio")}} \
        if adjusted else None
    return m.link_position_model(position_id, model_type, doc.id, "assigned", failure_mode_ids, doc.name, note,
                                 source, replace_link_id)


def cm_label(m, p: dict) -> str:
    """A position's class as shown (product › … › position for a design class)."""
    return m._class_label(m._class_key(p))


def link_from_class(m, db, owners, hidden, position_id: str, failure_mode_ids=None, note: str = "",
                    replace_link_id: str | None = None) -> dict:
    """Attach the position class's fitted model to the position."""
    sv = _sv()
    p = m._get(position_id, "Position")
    cm = m.class_model_of(position_id)
    if cm is None:
        if not m._class_key(p):
            raise sv.Invalid(f"{p['name']} has no position class: set one, or assign a saved model.")
        raise sv.Invalid(f"The class {cm_label(m, p)} has no fitted life model yet. Fit one from its pooled history: "
                         "on the Models tab, choose Fit a life model.",
                         agent="Fit it with maintenance reliability.fit_class_model.")
    doc = fetcher(db, owners, hidden)("model", cm["model_id"])
    return m.link_position_model(position_id, "model", cm["model_id"], "class", failure_mode_ids,
                                 doc.name if doc is not None else f"{cm['position_class']} (class model)", note,
                                 {"class_name": cm["position_class"], "class_key": cm["class_key"]}, replace_link_id)


def _rows_for(m, rows: list[dict], texts: set[str]) -> list[dict]:
    """Life rows for the failure modes named (their words, lower case): a failure by
    another mode censors the row at the life it surely reached (it survived these modes
    that long). With none named every failure counts."""
    if not texts:
        return rows
    out = []
    for r in rows:
        if r["c"] == 1:
            out.append(r)
            continue
        f = m.s.node(m.org, r.get("fitment_id")) if r.get("fitment_id") else None
        fm = f and f.get("failure_mode_id") and m.s.node(m.org, f["failure_mode_id"])
        if fm and (fm.get("text") or "").strip().lower() in texts:
            out.append(r)
        else:
            out.append({k: v for k, v in r.items() if k not in ("xl", "xr")}
                       | {"c": 1, "x": r["xl"] if r["c"] == 2 else r["x"]})
    return out


def fit_position_model(m, db, position_id: str, distribution: str = "weibull", failure_mode_ids=None,
                       scope: str = "auto", note: str = "", replace_link_id: str | None = None,
                       window: dict | None = None) -> dict:
    """Fit a non-repairable model to a position's own failure history (a design position:
    the history of the units built from it), or to its class's pooled history when its own
    is thin (scope auto), save it to Models and attach it (role fitted). failure_mode_ids:
    the failure modes it's for (failures by other modes count as suspensions). window
    ({since?, until?}, ISO days): only the lives whose fitment started then ("since 2022"),
    recorded on the link (source.window, with the lives and failures it used) and in the name."""
    import pandas as pd

    from backend.maintenance import loop
    from backend.services import datasets as datasets_service
    from backend.services import models as models_service

    sv = _sv()
    if distribution not in FIT_DISTRIBUTIONS:
        raise sv.Invalid(f"The distribution is one of {', '.join(FIT_DISTRIBUTIONS)}.")
    if scope not in FIT_SCOPES:
        raise sv.Invalid(f"The scope is one of {', '.join(FIT_SCOPES)}.")
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
    modes = m._mode_ids_on(position_id, failure_mode_ids)
    texts = {(m.s.node(m.org, mid) or {}).get("text", "").strip().lower() for mid in modes}
    design = m._design_root_of(position_id)
    if design:
        own, own_scope = m.design_rollup(position_id)["life_data"]["rows"], "design"
    else:
        own, own_scope = m.life_data(position_id), "position"

    from backend.maintenance import rcm_decisions, rcm_evidence

    try:
        window = rcm_decisions.clean_window(window)
    except rcm_decisions.RcmValidationError as err:
        raise sv.Invalid(str(err)) from None
    if window:
        window = {k: window[k] for k in ("since", "until") if k in window}

    def usable(rows):
        rows = rcm_evidence.in_window(rows, window)
        rows = [r for r in _rows_for(m, rows, texts) if (r["xr"] if r["c"] == 2 else r["x"]) > 0]
        return rows, sum(1 for r in rows if r["c"] != 1)

    needed = 1 if distribution == "exponential" else loop.MIN_FAILURES
    rows, failures = usable(own)
    used, class_name, class_key = own_scope, "", ""
    class_failures = None
    if scope == "class" or (scope == "auto" and failures < needed):
        class_key = m._class_key(p)
        class_name = m._class_label(class_key)
        if class_key:
            try:
                crows, class_failures = usable(m.class_life_data(class_key)["rows"])
            except sv.NotFound:
                crows, class_failures = [], 0
            if scope == "class" or class_failures >= needed:
                rows, failures, used = crows, class_failures, "class"
        elif scope == "class":
            raise sv.Invalid(f"{p['name']} has no position class to pool from.")
    if failures < needed:
        whose = "its class's pooled history" if used == "class" else (
            "the units built from it" if used == "design" else "this position's history")
        also = (f" (its class {class_name} has {class_failures})" if class_failures is not None and used != "class"
                else "")
        for_modes = (" for those failure modes" if modes else "") + (
            f" among {rcm_decisions.window_words(window)}" if window else "")
        hint = " With one failure, fit exponential (a constant failure rate) until more are on record." \
            if failures == 1 and distribution != "exponential" else ""
        raise sv.Invalid(f"{whose[0].upper()}{whose[1:]} has {failures} failure{'s' if failures != 1 else ''}"
                         f"{for_modes}{also}; a {distribution} model needs at least {needed}.{hint} "
                         "Or assign a saved model instead.")
    buf = io.StringIO()
    if any(r["c"] == 2 for r in rows):
        pd.DataFrame(loop._interval_rows(rows), columns=["shortest", "longest", "censored"]).to_csv(buf, index=False)
        mapping = {"xl": "shortest", "xr": "longest", "c": "censored"}
    else:
        pd.DataFrame({"days": [r["x"] for r in rows], "censored": [r["c"] for r in rows]}).to_csv(buf, index=False)
        mapping = {"x": "days", "c": "censored"}
    what = p["name"] if used != "class" else class_name
    if modes:
        words = ", ".join(sorted((m.s.node(m.org, mid) or {}).get("text", "") for mid in modes))
        what = f"{what}: {words}"
    spans = f", {rcm_decisions.window_words(window).split(' fitted ', 1)[-1].split(' (')[0]}" if window else ""
    name = f"{what[:150]} (from maintenance records{spans})"
    dataset = datasets_service.create_dataset(db, f"{what[:150]}: maintenance life data.csv",
                                              buf.getvalue().encode(), m.org)
    model = models_service.save_model(db, name, dataset, distribution, mapping, [], None, "days", owner_id=m.org)
    source = {"scope": used, "failures": failures, "suspensions": len(rows) - failures,
              "records": model_basis.records_key(rows), "distribution": model.distribution_id} | (
                  {"class_name": class_name, "class_key": class_key} if used == "class" else {}) | (
                  {"window": {**window, "lives": len(rows), "failures": failures}} if window else {})
    return m.link_position_model(position_id, "model", model.id, "fitted", modes, model.name, note, source,
                                 replace_link_id)


def bayes_position(m, db, owners, hidden, position_id: str, baseline: dict | None = None, trust: str = "guide",
                   exclude=(), age=None, save: bool = False, name: str | None = None, note: str = "",
                   replace_link_id: str | None = None, owner_id: str | None = None) -> dict:
    """A Bayesian update of a baseline with this position's history (bayes_life.py): the
    preview (``save`` false: what the prior says, the history it uses, the update, the plot),
    or saved to Models and attached here (role bayesian). ``baseline`` left out: the position
    class's model. ``exclude``: fitment ids to leave out."""
    from backend.services import bayes_life

    sv = _sv()
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
    spec = dict(baseline or {})
    if not spec:
        cm = m.class_model_of(position_id)
        if cm is None:
            words = (f"{p['name']} has no class model to start from: pick a saved model, give numbers you know or a "
                     "B10 you believe.")
            if save:
                raise sv.Invalid(f"Pick a baseline: {words}")
            # The preview says so in words (not a refusal): the dialog shows it while the class's model is chosen.
            return {"needs_baseline": True, "words": words, "position": {"id": p["id"], "name": p["name"]}}
        spec = {"model_id": cm["model_id"]}
    try:
        base = bayes_life.baseline_from(db, owners, hidden, spec)
        rows = bayes_life.position_rows(m, position_id, base.get("unit") or "days", exclude)
        model, result, priors = bayes_life.update(base, trust, rows, age)
    except bayes_life.BayesError as err:
        raise sv.Invalid(str(err)) from None
    result["position"] = {"id": p["id"], "name": p["name"]}
    if not save:
        return result
    if model is None:
        raise sv.Invalid("There's no history at this position to update with yet: the baseline stands as it is.")
    doc = bayes_life.save(db, owner_id or m.org, model, result, priors, name, note)
    source = {"method": bayes_life.METHOD, "label": result["label"], "baseline": base["name"],
              "baseline_model_id": base.get("model_id"), "trust": result["trust"]["id"], "scope": "position",
              "failures": result["counts"]["failures"], "suspensions": result["counts"]["suspensions"]}
    link = m.link_position_model(position_id, "model", doc.id, "bayesian", None, doc.name, note, source,
                                 replace_link_id)
    return {**link, "update": {k: result[k] for k in ("words", "posterior", "b10", "mean", "counts", "label")}}


# ---- reliability prediction rows (the parts-count method) ---------------------------------
#
# A position's predicted failure rate from its parts list (Derryn, 9 Nov 2026: "failure
# prediction in the sense of the parts/component method; this is the only place that should
# go"): the parts listed at the position and every position inside it (replacement parts and
# components; consumables aren't in it), together with, on a product's design, the parts of its
# bill of materials that no parts list in it has (a part on both is counted once, from the parts
# lists, with what's inside it). Each part takes a handbook part type (MIL-HDBK-217F base rate) and a
# quality factor, or an NSWC-11 mechanical component with its conditions (a covariate model); the environment is set once on the position (default: the nearest position
# above with a prediction, else the handbook's ground fixed). The parts count itself is
# backend/services/reliability_prediction.py. It's saved as a reliability prediction (on the
# Predictions page, linked back to the position) and as an exponential model at its rate, so
# the RCM, the calculators and RBDs use it like any model; the link (role prediction) names the
# model and the prediction.

PREDICTION_ROLES = ("replacement", "component")


def _branch(m, root_id: str) -> list[tuple[str, list[str]]]:
    """The position and every position inside it, each with its path below the root."""
    out, stack = [], [(root_id, [])]
    while stack:
        pid, path = stack.pop()
        out.append((pid, path))
        kids = sorted([c for c in m.s.inn(m.org, pid, "PART_OF") if c["label"] == "Position" and not c.get("retired")],
                      key=lambda c: c["name"].lower(), reverse=True)
        stack += [(c["id"], path + [c["name"]]) for c in kids]
    return out


def _assigned(assign: dict | None, previous: dict, part_id, reference) -> dict:
    a = (assign or {}).get(part_id) or (assign or {}).get(reference) or previous.get(reference) or {}
    return a if isinstance(a, dict) else {"record_id": a}


def _line_type(a: dict) -> dict:
    """What a line takes from its assignment: a handbook part type (and a quality factor, or
    None for the part type's default; an NSWC-11 part type: its conditions and, for a rate per
    cycle, its cycles an hour), a rate of the user's own per part, or left out as not an
    electronic part."""
    out = {"record_id": a.get("record_id") or None, "quality_factor": a.get("quality_factor") or None}
    if a.get("record_id") and isinstance(a.get("conditions"), dict) and a["conditions"]:
        out["conditions"] = dict(a["conditions"])
    if a.get("record_id") and a.get("cycles_per_hour") not in (None, ""):
        out["cycles_per_hour"] = a["cycles_per_hour"]
    for k in ("environment", "quality"):  # a handbook part's own covariates (record_covariates.py)
        if a.get("record_id") and a.get(k) not in (None, ""):
            out[k] = a[k]
    if a.get("record_id") and isinstance(a.get("covariates"), dict) and a["covariates"]:
        out["covariates"] = dict(a["covariates"])
    if a.get("rate_per_million_hours") not in (None, ""):
        out["rate_per_million_hours"] = a["rate_per_million_hours"]
    if a.get("excluded"):
        out["excluded"] = True
    return out


def _left_out_keys(left_out) -> set[str]:
    return {str(k) for k in (left_out or []) if isinstance(k, (str, int)) and str(k)}


def prediction_lines(m, position_id: str, assign: dict | None = None, previous: dict | None = None,
                     left_out=None) -> dict:
    """The parts-count lines for a position: {lines (each with part_id, and listing_id and
    position {id, name} when it's on a parts list), source ("parts lists", "bill of materials" or
    "parts lists and bill of materials"), positions, warnings}. A product's design counts both: its
    positions' parts lists, then the parts of its bill of materials that none of them lists (so a
    part added to a parts list never takes the bill of materials' other lines away, and a part on
    both is counted once, as its parts lists have it). ``assign`` {part id or part number:
    {record_id, quality_factor} or {rate_per_million_hours} or {excluded: true}} and ``previous`` (the last prediction's, by part
    number) give part types. ``left_out`` [listing id or part number]: lines left out of this
    prediction (they stay on the parts list); None takes the last prediction's (``previous``'s
    ``_left_out``)."""
    from backend.services import reliability_prediction as rp

    root = m._get(position_id, "Position")
    previous = previous or {}
    out_keys = _left_out_keys(previous.get("_left_out") if left_out is None else left_out)
    lines, warnings, n, branch = [], [], 0, []
    for pid, path in _branch(m, position_id):
        n += 1
        branch.append({"id": pid, "name": path[-1] if path else root["name"], "depth": len(path)})
        here = None
        for x in m._listings_at(pid):
            view = m._listing_view(x)
            if view["role"] not in PREDICTION_ROLES:
                continue
            here = here or view["position"]
            part = view["part"]
            ref = part.get("part_number") or ""
            a = _assigned(assign, previous, part["id"], ref)
            if a.get("record_id") and not a.get("conditions"):
                # A part on an NSWC-11 model its position fixes covariates of starts from them.
                from backend.maintenance import covariate_positions

                fixed = covariate_positions.prediction_conditions(m, pid, a["record_id"])
                if fixed:
                    a = {**a, "conditions": {k: v for k, v in fixed.items() if k != "cycles_per_hour"},
                         **({"cycles_per_hour": fixed["cycles_per_hour"]} if "cycles_per_hour" in fixed else {})}
            lines.append({"part_id": part["id"], "listing_id": view["id"], "position": dict(here), "role": view["role"],
                          "name": part.get("name") or ref or "Part", "reference": ref,
                          "quantity": view.get("quantity") or 1, "assembly": list(path), **_line_type(a),
                          "left_out": view["id"] in out_keys})
    source = "parts lists"
    if root.get("design"):
        # A product's design: its bill of materials too, less the parts a parts list has already.
        on_lists = len(lines)
        bom = rp.lines_from_product(m, position_id, skip=frozenset(ln["reference"].lower() for ln in lines
                                                                   if ln["reference"]))
        if bom.get("lines") or not on_lists:
            warnings += bom.get("warnings") or []
        for ln in bom.get("lines") or []:
            a = _assigned(assign, previous, None, ln.get("reference"))
            lines.append({**ln, "part_id": None, **_line_type(a),
                          "left_out": bool(ln.get("reference")) and ln.get("reference") in out_keys})
        if len(lines) > on_lists or not on_lists:
            source = "parts lists and bill of materials" if on_lists else "bill of materials"
    return {"lines": lines, "source": source, "positions": n, "warnings": warnings,
            "position": {"id": root["id"], "name": root["name"]}, "branch": branch}


def _prediction_links(m, position_id: str) -> list[dict]:
    return [x for x in m.position_models(position_id) if x.get("role") == "prediction"]


def default_environment(m, position_id: str) -> str:
    """The environment a new prediction starts from: this position's last, else the nearest
    position above with one, else the handbook's default."""
    from backend.services import reliability_prediction as rp

    pid = position_id
    seen = set()
    while pid and pid not in seen:
        seen.add(pid)
        for x in _prediction_links(m, pid):
            env = (x.get("source") or {}).get("environment")
            if env:
                return env
        parent = m._parent(pid)
        pid = parent["id"] if parent and parent.get("label") == "Position" else None
    return rp.DEFAULT_ENVIRONMENT


def _previous_types(db, owners, m, position_id: str) -> dict:
    """The part types the position's last prediction used, by part number."""
    from backend.services import reliability_prediction as rp

    out = {}
    for x in _prediction_links(m, position_id):
        doc = rp.get_prediction(db, (x.get("source") or {}).get("prediction_id") or "", owners)
        inputs = (doc.inputs or {}) if doc else {}
        for ln in (inputs.get("lines") or []) + (inputs.get("left_out") or []):
            if ln.get("reference") and (ln.get("record_id") or ln.get("excluded")
                                        or ln.get("rate_per_million_hours") is not None):
                out[ln["reference"]] = _line_type(ln)
        # The lines left out of it (by parts-list entry; a bill of materials' by part number).
        keys = [ln.get("listing_id") or ln.get("reference") for ln in inputs.get("left_out") or []]
        out["_left_out"] = [k for k in keys if k]
    return out


def _no_lines_result(environment: str, mission_time) -> dict:
    """The result when every line is left out of the prediction: nothing counted."""
    from backend.services import reliability_prediction as rp

    env = rp.environment_code(environment or rp.DEFAULT_ENVIRONMENT)
    hours = mission_time if isinstance(mission_time, (int, float)) and mission_time > 0 else rp.DEFAULT_MISSION_HOURS
    return {"failure_rate_per_million_hours": 0.0, "failure_rate_per_hour": 0.0, "mtbf_hours": None,
            "reliability_at_mission": None, "mission_time_hours": hours, "lines": [], "excluded": [],
            "unassigned": [], "warnings": [], "counts": {"lines": 0, "assigned": 0, "unassigned": 0, "excluded": 0},
            "environment": {"code": env}}


def predict_position(m, db, owners, hidden, position_id: str, environment: str | None = None,
                     mission_time=None, assign: dict | None = None, save: bool = False, note: str = "",
                     replace_link_id: str | None = None, owner_id: str | None = None, left_out=None) -> dict:
    """The parts count for a position: previewed (``save`` false: the lines with their part
    types, the environment and the result), or saved as a prediction and an exponential model and
    attached (role prediction; an earlier prediction on the position is replaced). ``left_out``
    [parts-list entry id or part number]: lines kept on the parts list but left out of this
    prediction (None: the last prediction's). The result's lines are the counted lines only, in
    order; the left-out ones are its ``left_out`` and the saved inputs' ``left_out``."""
    from backend.db import to_doc
    from backend.schema import ReliabilityPrediction
    from backend.services import models as models_service
    from backend.services import reliability_prediction as rp

    sv = _sv()
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
    env = environment or default_environment(m, position_id)
    if left_out is not None and not isinstance(left_out, list):
        raise sv.Invalid("left_out must be a list of parts-list entry ids (or part numbers).")
    got = prediction_lines(m, position_id, assign, _previous_types(db, owners, m, position_id), left_out)
    if not got["lines"] and save:
        raise sv.Invalid(f"{p['name']} has no parts list (nor anything inside it): add the parts it's made of to its "
                         "parts list first.")
    plain = ("part_id", "listing_id", "position", "role", "left_out")
    counted = [{k: v for k, v in ln.items() if k not in plain} for ln in got["lines"] if not ln["left_out"]]
    skipped = [ln for ln in got["lines"] if ln["left_out"]]
    raw = {"environment": env, "mission_time": mission_time, "notes": note or "",
           "lines": counted or [{"name": "-"}]}
    try:
        inputs = rp.normalise_inputs(raw)
        if counted:
            results = rp.results_for(inputs)
        else:
            inputs["lines"] = []
            results = _no_lines_result(inputs["environment"], inputs["mission_time"])
    except rp.PredictionError as err:
        raise sv.Invalid(str(err)) from None
    # What was left out, kept with the prediction (so refreshing it leaves them out again).
    inputs["left_out"] = [{"listing_id": ln.get("listing_id"), "name": ln["name"], "reference": ln.get("reference") or "",
                           "quantity": ln.get("quantity") or 1, "assembly": list(ln.get("assembly") or []),
                           **{k: v for k, v in _line_type(ln).items() if v is not None}} for ln in skipped]
    results["left_out"] = [{"name": ln["name"], "reference": ln.get("reference") or "", "quantity": ln.get("quantity") or 1}
                           for ln in skipped]
    results.setdefault("counts", {})["left_out"] = len(skipped)
    preview = {**got, "environment": inputs["environment"], "mission_time": inputs["mission_time"], "results": results}
    if not save:
        return preview
    rate = results.get("failure_rate_per_hour")
    if not rate:
        raise sv.Invalid("No part on the list has a handbook part type yet: choose one for each part (the "
                         "others are left out), then save.")
    owner = owner_id or m.org
    inputs["position"] = {"id": p["id"], "name": p["name"]}
    name = f"{p['name']}: parts count"[:200]
    pred = ReliabilityPrediction(id=sv.new_id(), name=name, owner_id=owner, inputs=inputs, results=results)
    db[rp.COLLECTION].insert_one(to_doc(pred))
    env_info = results.get("environment") or {}
    model = models_service.import_model(
        db, owner, f"{p['name']} (predicted, parts count)"[:200], "exponential", unit="Hours",
        params=[{"name": "failure_rate", "value": float(rate)}],
        notes=_model_note(p["name"], results, env_info.get("name") or inputs["environment"]))
    db.models.update_one({"_id": model.id}, {"$set": {"results.method": "parts_count",
                                                      "results.prediction_id": pred.id}})
    old = replace_link_id or next((x["id"] for x in _prediction_links(m, position_id)), None)
    counts = results.get("counts") or {}
    source = {"prediction_id": pred.id, "environment": inputs["environment"],
              "environment_name": env_info.get("name"), "mission_time": inputs["mission_time"],
              "rate_per_million_hours": results.get("failure_rate_per_million_hours"),
              "mtbf_hours": results.get("mtbf_hours"), "lines": counts.get("lines"), "assigned": counts.get("assigned"),
              "parts_source": got["source"]}
    link = m.link_position_model(position_id, "model", model.id, "prediction", None, model.name, note, source, old)
    return {**link, "prediction": {"id": pred.id, "results": results}}


def _model_note(name: str, results: dict, environment: str) -> str:
    """The saved model's note: which handbooks its parts count used (and the Navy's statement when
    NSWC-11 is one)."""
    books = [h["short_name"] for h in results.get("handbooks") or []] or ["MIL-HDBK-217F"]
    note = f"A {' and '.join(books)} parts count of {name}'s parts list in {environment}."
    if results.get("disclaimer"):
        note += " " + results["disclaimer"]
    return note


def prediction_detail(db, owners, link: dict, model_doc=None) -> dict | None:
    """The saved prediction behind a prediction row (or a built item's copy of one): every line's
    contribution, the factors and the handbook, as the Predictions page shows them."""
    doc = prediction_doc_of(db, owners, link, model_doc)
    if doc is None:
        return None
    return {"id": doc.id, "name": doc.name, "results": doc.results, "environment": (doc.inputs or {}).get("environment"),
            "mission_time": (doc.inputs or {}).get("mission_time")}


# ---- RBD rows ---------------------------------------------------------------------------

def _model_words(model: dict) -> str:
    if not isinstance(model, dict):
        return ""
    name = model.get("name") or model.get("distribution") or model.get("distribution_id") or "model"
    params = ", ".join(f"{p.get('name')} {_num(p.get('value')):g}" for p in model.get("params") or []
                       if _num(p.get("value")) is not None)
    return f"{name}{(' (' + params + ')') if params and not model.get('name') else ''}"


def _rbd_resolver(db, owners):
    from backend.services import rbds as rbds_service

    return rbds_service.resolvers(db, owners)[0]


def rbd_blocks(m, link: dict, doc, resolve_subsystem=None) -> list[dict]:
    """An RBD's blocks for the panel: each block's label, its model in words (placeholder or not),
    and the position it came from (a block built from a position inside this one). A sub-system
    whose blocks are all placeholders is a placeholder too; one with some says how many
    (``inside``: {basic, placeholders})."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_placeholders

    t = rbd_placeholders.tally(doc.graph or {}, resolve_subsystem)

    kids = {rbd_derive._bid(c["id"]): c for c in m.s.inn(m.org, link["position_id"], "PART_OF")
            if c["label"] == "Position"}
    out = []
    for n in (doc.graph or {}).get("nodes") or []:
        if n.get("type") in ("input", "output"):
            continue
        d = n.get("data") or {}
        model = d.get("model") or {}
        sub = d.get("rbd") or {}
        kid = kids.get(n.get("id"))
        row = t["by_node"].get(str(n.get("id"))) or {}
        whole = bool(row) and row["basic"] > 0 and row["placeholders"] == row["basic"]
        out.append({"id": n.get("id"), "label": d.get("label") or n.get("id"), "type": n.get("type"),
                    "model": (f"RBD: {sub.get('name') or 'a sub-system'}" if sub else _model_words(model)) or "—",
                    "placeholder": bool(model.get("placeholder")) or (bool(sub) and whole) or (
                        not sub and not model and n.get("type") == "component" and d.get("state") not in ("working", "failed")),
                    **({"inside": {"basic": row["basic"], "placeholders": row["placeholders"]}}
                       if sub and row else {}),
                    "source": d.get("model_source") or None,
                    "position": {"id": kid["id"], "name": kid["name"]} if kid else None})
    return out


def _convert(dist_id: str, params: list[dict], factor: float) -> list[dict] | None:
    """A distribution's parameters with time multiplied by ``factor`` (one model unit = factor
    diagram units); None for one this can't convert."""
    import math

    p = {x["name"]: float(x["value"]) for x in params}
    if dist_id == "weibull" and {"alpha", "beta"} <= set(p):
        return [{"name": "alpha", "value": p["alpha"] * factor}, {"name": "beta", "value": p["beta"]}]
    if dist_id == "exponential" and "failure_rate" in p:
        return [{"name": "failure_rate", "value": p["failure_rate"] / factor}]
    if dist_id == "lognormal" and {"mu", "sigma"} <= set(p):
        return [{"name": "mu", "value": p["mu"] + math.log(factor)}, {"name": "sigma", "value": p["sigma"]}]
    if dist_id == "normal" and {"mu", "sigma"} <= set(p):
        return [{"name": "mu", "value": p["mu"] * factor}, {"name": "sigma", "value": p["sigma"] * factor}]
    return None


_HOURS_IN = {"hour": 1.0, "day": 24.0, "week": 168.0, "month": 730.5, "year": 8766.0, "minute": 1 / 60}


def _factor(model_unit: str, diagram_unit: str) -> float | None:
    """Diagram units in one model unit, for two time units; running time ("flight hours") counts in
    its clock unit (hours), as the diagram's analysis reads it. None for units of different kinds."""
    from backend.services.rbd_analysis import _operating_base
    from backend.units import normalize_unit

    a = _operating_base(model_unit) or normalize_unit(model_unit) or "hour"
    b = _operating_base(diagram_unit) or normalize_unit(diagram_unit) or "hour"
    if a == b:
        return 1.0
    if a in _HOURS_IN and b in _HOURS_IN:
        return _HOURS_IN[a] / _HOURS_IN[b]
    return None


_TIME_WORDS = ("second", "minute", "hour", "day", "week", "month", "year")


def _measure(unit) -> str:
    """What a model's life is counted in: "time" for any time unit, else the count (landings)."""
    from backend.units import normalize_unit

    from backend.services.rbd_analysis import _operating_base

    key = normalize_unit(unit) or "hour"
    return "time" if key in _TIME_WORDS or _operating_base(unit) in _TIME_WORDS else key


def _count_measure(unit) -> bool:
    return bool(unit) and _measure(unit) != "time"


def _one(unit) -> str:
    from backend.units import singular_unit, unit_in_text

    return (singular_unit(unit_in_text(unit or "hours")) or unit or "hour").lower()


def _rate_per(link: dict | None, diagram_unit: str):
    """A row's usage rate (its count per running hour) per unit of the diagram's time, or None."""
    raw = (link or {}).get("usage_rate")
    if raw in (None, ""):
        return None
    hours = _factor(diagram_unit, "Hours")
    return float(raw) * hours if hours else None


#: Model rows that are a life of another kind (not combined in series with the life models): named
#: on the mission when they're left out.
OTHER_LIFE_TYPES = {"alt_model": "an accelerated-life model", "degradation_model": "a degradation model",
                    "recurrent_model": "a repairable model"}

#: Saved-model kinds a position's life models are combined from (one block each).
COMBINED_KINDS = ("distribution", "regression", "two_clock")


def _modes(x: dict) -> set:
    return {f["id"] for f in x.get("failure_modes") or [] if not f.get("gone")}


def _alternative(a: dict, ad, b: dict, bd) -> str | None:
    """Why two life-model rows describe the same failures (so only one counts), or None when they
    are different ways of failing that compete: for failure modes that don't overlap, or for every
    failure but on different measures (flight hours and landings)."""
    ma, mb = _modes(a), _modes(b)
    if ma and mb:
        return None if not ma & mb else "both are for the same failure mode"
    if _measure((ad.results or {}).get("unit")) == _measure((bd.results or {}).get("unit")):
        return ("both cover every failure of the position on the same measure" if not ma and not mb else
                "one covers every failure of the position, on the same measure")
    return None


def combined_rows(m, fetch, position_id: str, in_use: dict, in_use_doc) -> tuple[list, list]:
    """The life models a position's block is made of: ([(row, model)] counted, [why each other
    row isn't]). The row in use first, then each other life model (latest first) that is a
    different way of failing (:func:`_alternative`); rows describing the same failures as one
    counted are alternatives (the one in use wins). Only when the row in use is itself a plain
    life model; an RBD, a parts count or a model with covariates left open stays one block."""
    from backend.maintenance import covariate_positions

    if in_use.get("model_type") != "model" or in_use.get("role") == "prediction" \
            or getattr(in_use_doc, "kind", None) not in COMBINED_KINDS \
            or covariate_positions.block_model(in_use) is not None:
        return [(in_use, in_use_doc)], []
    every = m.position_models(position_id)
    rows = [x for x in every if x.get("model_type") == "model"
            and x.get("role") != "prediction" and x["id"] != in_use["id"]]
    counted, left = [(in_use, in_use_doc)], []
    for x in every:  # other kinds of life model on the position: never left out without a word
        if x.get("model_type") in OTHER_LIFE_TYPES:
            left.append(f"{x.get('name') or 'a model'} ({OTHER_LIFE_TYPES[x['model_type']]}: make it the model "
                        "in use to fly it)")
    for x in reversed(rows):
        name = x.get("name") or "a model"
        d = fetch("model", x["model_id"])
        if d is None:
            left.append(f"{name} (its saved model is gone or not shared)")
            continue
        if d.kind not in COMBINED_KINDS or covariate_positions.block_model(x) is not None:
            left.append(f"{name} (a {d.kind} model, not one life a block can take)")
            continue
        clash = next(((c, why) for c, cd in counted if (why := _alternative(x, d, c, cd))), None)
        if clash:
            left.append(f"{name} (an alternative to {clash[0].get('name') or 'the model in use'}: {clash[1]})")
            continue
        counted.append((x, d))
    return counted, left


def combined_words(position: str, counted: list, left: list) -> str:
    """What a mission says about a position's life models: which were combined, and which weren't."""
    def one(x, d):
        return f"{x.get('name') or d.name} ({((d.results or {}).get('unit') or 'hours').lower()})"

    out = ""
    if len(counted) > 1:
        out = (f"{position} has {len(counted)} life models, combined in series (either way of failing ends it), "
               f"each on its own measure: {', '.join(one(x, d) for x, d in counted)}.")
    else:
        out = f"{position}'s model in use, {one(*counted[0])}, is counted."
    if left:
        out += (f" Not counted: {'; '.join(left)}. Give each model its failure mode on the Models tab to "
                "combine them.")
    return out


#: How deep Build from what's inside goes for a position inside with no model of its own.
MAX_NEST = 6


def _descendant_units(m, docs_of, position_id: str, depth: int = 0) -> list[str]:
    """The units of the models in use at and below the positions inside ``position_id``."""
    from backend.units import canonical_unit

    out = []
    if depth > MAX_NEST:
        return out
    for c in m.s.inn(m.org, position_id, "PART_OF"):
        if c["label"] != "Position" or c.get("retired"):
            continue
        x = m.in_use_link(c["id"])
        d = docs_of(x) if x else None
        if d is not None and x["model_type"] == "model" and (d.results or {}).get("unit"):
            out.append(canonical_unit(d.results["unit"]))
        elif d is None:
            out += _descendant_units(m, docs_of, c["id"], depth + 1)
    return out


def _open_covariates_below(m, position_id: str, depth: int = 0) -> bool:
    """Whether a position inside ``position_id`` (any depth) has a model in use with covariates
    left open at the position (a bound block, covariate_positions.py)."""
    from backend.maintenance import covariate_positions

    if depth > MAX_NEST:
        return False
    for c in m.s.inn(m.org, position_id, "PART_OF"):
        if c["label"] != "Position" or c.get("retired"):
            continue
        x = m.in_use_link(c["id"])
        if x is not None and covariate_positions.block_model(x) is not None:
            return True
        if _open_covariates_below(m, c["id"], depth + 1):
            return True
    return False


def _tree_parts(m, db, owners, hidden, position_id: str, with_self: bool = False, owner_id: str | None = None,
                unit: str | None = None, depth: int = 0, use_link: dict | None = None, inline: dict | None = None,
                for_mission: bool = False):
    """What Build from what's inside works from: (position, fetch, the live positions inside, the
    diagram's unit, block(child) -> (block data, note), nested placeholders).

    Each block is the child's life model in use; with none, its class's fitted model; with none
    and positions inside it (a sub-assembly whose lives are its parts': Propulsion's motors and
    propellers), its own RBD built from what's inside it (``owner_id`` given: saved, linked there,
    reused when it has one), as a sub-system block. Only a child with none of these is a placeholder
    (flagged, never invented). Each block says where its model came from (``data.model_source``).
    ``with_self``: block() also takes the position itself (a leaf's one-block diagram). ``unit``:
    the diagram's (a nested one takes its parent's); else the commonest of the models below."""
    from collections import Counter

    from backend.units import canonical_unit

    p = m._get(position_id, "Position")
    fetch = fetcher(db, owners, hidden)
    children = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    in_use = {c["id"]: m.in_use_link(c["id"]) for c in [*children, *([p] if with_self else [])]}
    if with_self and (in_use.get(p["id"]) or {}).get("model_type") not in (None, "model", "alt_model"):
        # The position's own block takes its life model (the latest), never one of its own RBDs.
        own = [x for x in m.position_models(p["id"]) if x.get("model_type") == "model" and x.get("role") != "prediction"]
        in_use[p["id"]] = own[-1] if own else None
    if with_self and use_link is not None:
        in_use[p["id"]] = use_link  # Add a mission on one of its model rows: that model, in use or not
    docs = {cid: fetch(x["model_type"], x["model_id"]) if x else None for cid, x in in_use.items()}
    if unit is None:
        units = Counter(canonical_unit((d.results or {}).get("unit") or "") for cid, d in docs.items()
                        if d is not None and in_use[cid]["model_type"] == "model" and (d.results or {}).get("unit"))
        if not units and (owner_id is not None or inline is not None):
            units = Counter(_descendant_units(m, lambda x: fetch(x["model_type"], x["model_id"]), position_id))
        # A time unit wherever any model is in time: the lives in counts (landings, cycles) then run on
        # their usage rate or the phases' counts, each on its own measure. A majority of counts never
        # puts the hours lives out of the diagram.
        timed = Counter({u: k for u, k in units.items() if _measure(u) == "time"})
        unit = (timed or units).most_common(1)[0][0] if units else "Hours"
    nested_placeholders: list[str] = []

    def life(child, d, source: str, link: dict | None = None):
        r = d.results or {}
        f = _factor(r.get("unit") or unit, unit)
        if f == 1.0:
            return {"model": {"saved_model_id": d.id}, "data": {"model_source": source}}, None
        if f is None and d.kind == "distribution" and _count_measure(r.get("unit")):
            # A life in a count (landings, cycles): the block keeps it in its own measure. Its row's
            # usage rate (per running hour) puts it on the diagram's clock; without one a mission whose
            # phases count that measure runs it on their counts, and anything else refuses it in words.
            rate = _rate_per(link, unit)
            what = (r.get("unit") or "").lower()
            if rate is not None:
                return ({"model": {"saved_model_id": d.id, "usage_rate": rate},
                         "data": {"model_source": f"{source}, in {what} at {rate:.4g} per {_one(unit)}"}}, None)
            return ({"model": {"saved_model_id": d.id}, "data": {"model_source": f"{source}, in {what}"}},
                    f"{child['name']}'s model ({d.name}) is in {what}: give each phase its {what}, or set the "
                    f"block's {what} per {_one(unit)}, before it's worked out.")
        conv = _convert(r.get("distribution_id") or d.distribution_id, r.get("params") or [], f) if f and \
            d.kind == "distribution" else None
        if conv is None:
            return None, f"{child['name']}'s model is in {r.get('unit')}, which can't be put in {unit}: it has no model in this diagram yet."
        return ({"model": {"distribution_id": r.get("distribution_id") or d.distribution_id, "params": conv,
                           **({"extras": r["extras"]} if r.get("extras") else {})},
                 "data": {"model_source": f"{source}, put in {unit}"}},
                f"{child['name']}'s model ({d.name}) is in {r.get('unit')}: its numbers were put in {unit}.")

    def block(child):
        x, d = in_use.get(child["id"]), docs.get(child["id"])
        if x is not None and d is not None and not (use_link is not None and child["id"] == p["id"]):
            counted, left = combined_rows(m, fetch, child["id"], x, d)
            if len(counted) > 1 or left:
                return _combined_block(child, counted, left)
        return single(child, x, d)

    def _combined_block(child, counted, left):
        """A position with more than one life model: one block per model, in series (each way of
        failing competes, each on its own measure), or a refusal in words, never one left out quietly."""
        if len(counted) == 1:
            fields, note = single(child, *counted[0])
            if fields is not None:
                fields.setdefault("data", {})["models_combined"] = combined_words(child["name"], counted, left)
            return fields, note
        standby = [g for g in m.groups_of(child["id"]) if g.get("mode") == "standby"]
        if standby:
            return None, (f"{child['name']} has {len(counted)} life models, and a standby unit runs on one: "
                          "it has no model in this diagram yet. Take the set off standby, or keep one model "
                          "on the position.")
        parts, notes = [], []
        for x, d in counted:
            fields, note = single(child, x, d)
            if note:
                notes.append(note)
            if fields is None or (fields.get("data") or {}).get("rbd"):
                return None, (f"{child['name']} has {len(counted)} life models, and {x.get('name') or d.name} "
                              f"can't be a block: {note or 'not a life distribution'}. Nothing is left out quietly, "
                              "so it has no model in this diagram yet.")
            fields = {**fields, "label": f"{child['name']}: {x.get('name') or d.name}"}
            parts.append(fields)
        words = combined_words(child["name"], counted, left)
        first = {**parts[0], "data": {**(parts[0].get("data") or {}), "models_combined": words}}
        first["chain"] = parts[1:]
        return first, " ".join([words, *notes])

    def single(child, x, d):
        if x is None or d is None:
            cm = m.class_model_of(child["id"])
            cd = fetch("model", cm["model_id"]) if cm else None
            if cd is not None and cd.kind in ("distribution", "regression"):
                return life(child, cd, f"Its class's fitted model ({cm['position_class']}: {cd.name})")
            inside = [c for c in m.s.inn(m.org, child["id"], "PART_OF") if c["label"] == "Position"
                      and not c.get("retired")]
            if not inside:
                # A leaf with no model but a parts-count rate: an exponential block at that rate,
                # marked as from the parts count (W3), never a placeholder life.
                from backend.maintenance import position_rates

                rate = position_rates.parts_count_rate(m, db, owners, child["id"])
                if rate is not None:
                    conv = _convert("exponential", [{"name": "failure_rate", "value": rate["per_hour"]}],
                                    _factor("Hours", unit) or 1.0)
                    if conv is not None:
                        return ({"model": {"distribution_id": "exponential", "params": conv},
                                 "data": {"model_source": rate["text"], "rate_source": "parts count"}}, None)
            if inside and inline is not None and depth < MAX_NEST and child["id"] != position_id:
                # A mission's own diagram: the sub-assembly's blocks are drawn in it, wired as inside
                # (its votes, standby and each block a phase can set), never one embedded block.
                _, _, _, _, sub_block, sub_nested = _tree_parts(m, db, owners, hidden, child["id"], unit=unit,
                                                                depth=depth + 1, inline=inline)
                sub = rbd_derive_build(m, child["id"], sub_block, unit)
                key = f"inline:{child['id']}"
                inline[key] = sub["graph"]
                inline.setdefault("_notes", []).extend(f"{child['name']}: {n}" for n in sub["notes"]
                                                       if not n.startswith("No life model yet"))
                nested_placeholders.extend(f"{child['name']} › {ph}" for ph in [*sub["placeholders"], *sub_nested])
                return ({"data": {"rbd": {"id": key, "name": child["name"]},
                                  "model_source": f"The {len(inside)} position{'s' if len(inside) != 1 else ''} "
                                                  "inside it, drawn block by block"}}, None)
            if inside and owner_id is not None and depth < MAX_NEST and child["id"] != position_id:
                if _open_covariates_below(m, child["id"]):
                    return None, (f"{child['name']}'s parts have models with covariates left open, which a "
                                  "sub-system's blocks can't take from this diagram yet: it has no model in this diagram yet.")
                sub = build_rbd(m, db, owners, hidden, child["id"], owner_id, _unit=unit, _depth=depth + 1)
                nested_placeholders.extend(f"{child['name']} › {ph}" for ph in sub.get("placeholders") or [])
                if sub.get("existing"):
                    nested_placeholders.extend(f"{child['name']} › {ph}" for ph in
                                               _placeholders((fetch("rbd", sub["model_id"]).graph or {})))
                # sub_diagram: built for this diagram, so the RBD list shows it under this one.
                return ({"data": {"rbd": {"id": sub["model_id"], "name": sub["name"]}, "sub_diagram": True,
                                  "model_source": f"Its own RBD, built from the {len(inside)} position"
                                                  f"{'s' if len(inside) != 1 else ''} inside it ({sub['name']})"}},
                        None)
            return None, None
        from backend.maintenance import covariate_positions

        bound = covariate_positions.block_model(x)
        if bound is not None:  # covariates left open at the position: set on the block or the diagram
            return bound, None
        if x["model_type"] == "rbd":
            return {"data": {"rbd": {"id": d.id, "name": d.name}, "model_source": f"Its RBD in use ({d.name})"}}, None
        if x["model_type"] == "alt_model":
            # An accelerated-life model linked as it is: every stress left open, so the block takes each
            # phase's stress (or the block's or diagram's value), and the mission says which it needs.
            return ({"model": {"kind": "bound", "binding": {"source": "alt", "ref": d.id, "fixed": {}, "roles": {}},
                               "name": x.get("name") or d.name},
                     "data": {"model_source": f"Its accelerated-life model ({d.name}), at each phase's stress"}},
                    None)
        if x["model_type"] == "model" and d.kind == "two_clock":
            # Two clocks: the block runs at the position's usage rate (its own, else its plan's or the fleet's).
            rate = usage_rate_for(m, x, d) or {}
            per = (rate.get("clocks") or {}).get("rate_unit") or "usage rate"
            mission = inline is not None or for_mission
            if mission and rate.get("rate") is None and _factor((d.results or {}).get("unit") or unit, unit) == 1.0:
                # A mission's diagram: its phases count the second clock (Derryn, 1 Dec 2026: usage counts
                # are phase behaviour), so no rate is needed on the block.
                second = ((rate.get("clocks") or {}).get("second_word")) or "starts"
                return ({"model": {"saved_model_id": d.id},
                         "data": {"model_source": f"Its model in use ({d.name}), on two clocks: each phase counts "
                                                  f"its {second}"}}, None)
            if rate.get("rate") is None or _factor((d.results or {}).get("unit") or unit, unit) != 1.0:
                return None, (f"{child['name']}'s model in use ({d.name}) is on two clocks and "
                              + (f"needs its {per}" if rate.get("rate") is None
                                 else f"is in {(d.results or {}).get('unit')}, not {unit}") + ": it has no model in this diagram yet.")
            return ({"model": {"saved_model_id": d.id, "usage_rate": rate["rate"],
                               "usage_rate_source": rate.get("source")},
                     "data": {"model_source": f"Its model in use ({d.name}), at {rate['rate']:.4g} {per}: "
                                              f"{rate.get('text') or ''}"}}, None)
        if x["model_type"] != "model" or d.kind not in ("distribution", "regression"):
            return None, (f"{child['name']}'s model in use ({d.name}) isn't a life distribution an RBD block can take: "
                          "a placeholder stands in.")
        if x.get("role") == "prediction":
            return life(child, d, f"From the parts count ({d.name})", x)
        return life(child, d, f"Its model in use ({d.name})" if (in_use.get(child["id"]) or {}).get("id") == x.get("id")
                    else f"Its model {x.get('name') or d.name}", x)

    return p, fetch, children, unit, block, nested_placeholders


def rbd_derive_build(m, position_id: str, block, unit: str) -> dict:
    from backend.maintenance import rbd_derive

    return rbd_derive.build(m, position_id, block_model=block, unit=unit)


def _tree_graph(m, db, owners, hidden, position_id: str, inline: bool = False):
    """A new diagram from the positions inside (normalised and laid out): (graph, built, position,
    children, fetch). ``inline`` (a mission's own diagram): a sub-assembly's positions are drawn in it
    block by block, wired as inside (rbd_flatten), not as an embedded sub-system. Raises Invalid
    where it can't be made."""
    from backend.services import rbd_flatten
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    subs: dict | None = {} if inline else None
    p, fetch, children, unit, block, nested = _tree_parts(m, db, owners, hidden, position_id, inline=subs)
    built = rbd_derive_build(m, position_id, block, unit)
    if subs:
        try:
            built["graph"], _ = rbd_flatten.expand(built["graph"], subs.get)
        except rbd_flatten.FlattenError as err:
            raise _sv().Invalid(f"The diagram couldn't be made: {err}") from None
        built["notes"] = [*built["notes"], *subs.get("_notes", [])]
        if nested:
            built["placeholders"] = [*built["placeholders"], *nested]
            built["notes"].append(f"No life model yet inside: {', '.join(nested[:8])}{' …' if len(nested) > 8 else ''}. "
                                  "Give each a model on its Models tab, or mark it Working under Status.")
    try:
        graph = normalize_graph(built["graph"], resolve_saved_model=lambda mid: fetch("model", mid))
    except GraphError as err:
        raise _sv().Invalid(f"The diagram couldn't be made: {err}") from None
    graph["nodes"] = wrap_layout(graph["nodes"])
    return graph, built, p, children, fetch


def build_rbd(m, db, owners, hidden, position_id: str, owner_id: str | None = None,
              replace_link_id: str | None = None, note: str = "", _unit: str | None = None,
              _depth: int = 0, name: str | None = None, arrangements=None, check: bool = False) -> dict:
    """"Build an RBD from what's inside": a new diagram whose blocks are the positions one level
    inside (each block the child's model in use: a saved model, or its own RBD as a sub-system;
    else a placeholder, flagged, never invented), wired by their connections and redundancy
    groups (in series with none), saved under Design › Systems and linked here (role rbd).
    ``replace_link_id`` (the position's built RBD row): rebuild into the same diagram, adding the
    positions inside that aren't blocks yet and keeping every edit made to it.

    One built diagram per position: asked to build where there is one already (no
    ``replace_link_id``), nothing is made or saved and that row comes back with ``existing``
    true, so building twice never leaves two diagrams. Where its diagram has since been deleted,
    the row is built again in place.

    ``name``: the new diagram's (asked once, in the app); else "<position> (from the tree)". A
    sub-assembly's own diagram (made only where it has no model of its own, so its life is its
    parts') is named after its position and marked on its block as a sub-diagram, so the RBD list
    shows it under this one.

    ``check``: only what to ask first ({ask}: positions inside that look alike and are in no
    redundancy set), nothing saved. ``arrangements``: the answers (rbd_derive.apply_arrangements:
    parallel or standby become redundancy sets on the tree; series is left as it is)."""
    from backend.maintenance import rbd_derive
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    sv = _sv()
    if check:
        return {"ask": rbd_derive.ask(m, position_id)}
    said = rbd_derive.apply_arrangements(m, position_id, arrangements) if arrangements else []
    p, fetch, children, unit, block, nested = _tree_parts(m, db, owners, hidden, position_id,
                                                          owner_id=owner_id or m.org, unit=_unit, depth=_depth)
    old_link = None
    if not replace_link_id:
        had = built_rbd_link(m.position_models(position_id))
        if had is not None and fetch("rbd", had["model_id"]) is not None:
            return {**had, "existing": True, "notes": [], "placeholders": []}
        if had is not None:  # its diagram is gone: built again into the same row
            replace_link_id = had["id"]
    if replace_link_id:
        old_link = next((x for x in m.position_models(position_id) if x["id"] == replace_link_id), None)
        if old_link is None or old_link["model_type"] != "rbd":
            raise sv.Invalid("Rebuild names this position's RBD row (replace_link_id).")
    built = rbd_derive.build(m, position_id, block_model=block, unit=unit, said_series=said)
    kept_gone: list = []
    resolve = lambda mid: fetch("model", mid)  # noqa: E731
    try:
        graph = normalize_graph(built["graph"], resolve_saved_model=resolve)
        graph["nodes"] = wrap_layout(graph["nodes"])  # a long chain folds to fit the pane it opens in
        existing = None
        if old_link is not None:
            existing = fetch("rbd", old_link["model_id"])
            if existing is not None and built.get("redundancy") and _unrewired(existing.graph or {}):
                # Still in series as first built, and the tree now says which positions back each
                # other up: wired as the tree says, each block keeping what was set on it.
                graph = _rewired(existing.graph or {}, graph, resolve)
                built["notes"].insert(0, "Rewired from the redundancy sets marked in the tree ("
                                      + ", ".join(g["name"] for g in built["redundancy"]) + ").")
            elif existing is not None:
                graph = _add_new_blocks(existing.graph or {}, built["graph"], resolve)
            if existing is not None:
                # Blocks for positions deleted or moved out since: kept (every edit is), but said.
                from backend.maintenance import rbd_tree_plan

                had_ids = (old_link.get("source") or {}).get("position_ids") or []
                gone = rbd_tree_plan.gone_blocks(m, position_id, graph, had_ids)
                kept_gone = [g["position"]["id"] for g in gone]
                said = rbd_tree_plan.gone_note(gone, p["name"])
                if said:
                    built["notes"].append(said)
        if existing is not None:
            name = existing.name
        elif _depth > 0:
            name = p["name"]  # a sub-diagram: named after its position, listed under its parent
        else:
            name = (str(name or "").strip() or f"{p['name']} (from the tree)")[:200]
        rbd = rbds_service.save_rbd(db, name, graph, owner_id or m.org, rbd_id=existing.id if existing else None)
    except GraphError as err:
        raise sv.Invalid(f"The diagram couldn't be made: {err}") from None
    # Positions gone since but whose blocks the diagram still has stay listed, so the plan keeps naming them.
    source = {"built_from": len(children), "position_ids": [c["id"] for c in children] + kept_gone,
              "notes": built["notes"][:20]}
    # A rebuilt row stays the one in use if it was set to be.
    was_in_use = bool(replace_link_id and (m.s.node(m.org, replace_link_id) or {}).get("in_use"))
    link = m.link_position_model(position_id, "rbd", rbd.id, "rbd", None, rbd.name, note, source, replace_link_id)
    if was_in_use:
        m.use_position_model(position_id, link["id"])
    if nested:
        built["notes"].append(f"No life model yet inside sub-systems: {', '.join(nested[:8])}"
                              f"{' …' if len(nested) > 8 else ''}. Give each a model on its Models tab and rebuild.")
    return {**link, "notes": built["notes"], "placeholders": built["placeholders"] + nested, "ask": built["ask"]}


def new_rbd(m, db, owners, hidden, position_id: str, owner_id: str, repairable: bool = False,
            start: str = "blank", note: str = "") -> dict:
    """New blank RBD: a diagram of the position's own (any position, a leaf included), saved under
    Design › Systems and linked here as its RBD, as a built one is. ``start``: "blank" (just In and
    Out) or "self" (one block for the position itself, its life model in use; with none, a
    placeholder, flagged). ``repairable``: a repairable diagram (availability), else non-repairable.
    {link..., notes, placeholders}."""
    from backend.maintenance import rbd_derive
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    sv = _sv()
    if start not in ("blank", "self"):
        raise sv.Invalid("start is blank (an empty diagram) or self (one block for the position itself).")
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
    fetch = fetcher(db, owners, hidden)
    nodes = [{"id": "in", "type": "input"}, {"id": "out", "type": "output"}]
    edges, notes, placeholders, unit = [], [], [], "Hours"
    if start == "self":
        _, _, _, unit, block, _ = _tree_parts(m, db, owners, hidden, position_id, with_self=True)
        fields, said = block(p)
        if said:
            notes.append(said)
        if fields is None:
            fields = {"data": {"model_source": rbd_derive.NO_MODEL_SOURCE}}
            placeholders.append(p["name"])
            notes.append(f"{p['name']} has no life model in use, so the diagram can't be worked out yet. Give it one "
                         "on its Models tab, or set the block's model in the builder.")
        bid = rbd_derive._bid(p["id"])
        nodes.append({"id": bid, "type": "component", "label": p["name"], **fields})
        edges = [{"source": "in", "target": bid}, {"source": bid, "target": "out"}]
    graph = {"unit": unit, "nodes": nodes, "edges": edges, **({"repairable": True} if repairable else {})}
    try:
        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetch("model", mid))
        graph["nodes"] = wrap_layout(graph["nodes"])
        rbd = rbds_service.save_rbd(db, f"{p['name']} RBD"[:200], graph, owner_id or m.org)
    except GraphError as err:
        raise sv.Invalid(f"The diagram couldn't be made: {err}") from None
    source = {"new": start, "repairable": bool(repairable)}
    link = m.link_position_model(position_id, "rbd", rbd.id, "rbd", None, rbd.name, note, source, None)
    return {**link, "notes": notes, "placeholders": placeholders}


def built_rbd_link(links: list) -> dict | None:
    """Of a position's model rows, its own RBD: built from what's inside, or started there (New blank
    RBD); the one in use first; or None."""
    built = [x for x in links or [] if x.get("model_type") == "rbd" and ((x.get("source") or {}).get("built_from") is not None
                                                                     or (x.get("source") or {}).get("new"))]
    return next((x for x in built if x.get("in_use")), built[0] if built else None)


#: Keys of a position's diagram a mission's copy of it leaves behind (its missions and links).
_NOT_COPIED = ("phases", "missions", "mission_name", "mission_of")
#: What a repairable diagram has that a mission (non-repairable, phased) doesn't use: the diagram's
#: crews, groups and costs, and each block's repair, planned work and costs.
_REPAIR_DIAGRAM_KEYS = ("repairable", "repair_crews", "maintenance_groups", "costs")
_REPAIR_BLOCK_KEYS = ("repair", "instant_repair", "preventive", "inspection", "duty", "crew_priority",
                      "maintenance_group", "tree_settings", "tree_plan", "costs", "spares")


def _model_measure(doc) -> str | None:
    """What a saved model's phases would count besides time, as written: a life on two clocks its
    second clock (starts), a life in landings or cycles that unit; None for a life in time."""
    if doc is None:
        return None
    r = doc.results or {}
    if doc.kind == "two_clock":
        from backend import two_clocks

        word = two_clocks.results_words(r)["second_word"]
        return word[:1].upper() + word[1:] if word else None
    unit = r.get("unit")
    if doc.kind in ("distribution", "regression") and _count_measure(unit):
        return str(unit).strip()
    return None


def mission_measures(m, db, owners, hidden, position_id: str, link_id: str | None = None,
                     tree: bool = False) -> dict:
    """The measures besides time (landings, starts) a new mission's phases would count, before it is
    made, so the New mission form can ask for them with its length (usage counts are phase behaviour,
    Derryn 1 Dec 2026): from the RBD it would copy (``link_id`` an RBD), the one model it would fly
    (``link_id`` a model row, or a position with nothing inside), else the models in use at the
    positions inside. {measures: [as written]}."""
    from backend.services import rbd_missions
    from backend.units import normalize_unit

    p = m._get(position_id, "Position")
    fetch = fetcher(db, owners, hidden)
    seen: dict[str, str] = {}

    def add(word):
        if word and normalize_unit(word) not in seen:
            seen[normalize_unit(word)] = word

    on = None
    if link_id:
        on = next((x for x in m.all_position_models() if x.get("id") == link_id), None)
    if on is not None and on.get("model_type") == "rbd":
        doc = fetch("rbd", on.get("model_id"))
        for word in rbd_missions.counted_measures((doc.graph if doc is not None else None) or {}):
            add(word)
        return {"measures": list(seen.values())}
    if on is not None:
        add(_model_measure(fetch(on["model_type"], on["model_id"]) if on.get("model_type") == "model" else None))
        return {"measures": list(seen.values())}
    kids = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    if not kids:
        x = m.in_use_link(p["id"])
        add(_model_measure(fetch("model", x["model_id"]) if x and x.get("model_type") == "model" else None))
        return {"measures": list(seen.values())}
    if not tree:
        src = _mission_source_rbd(m, fetch, position_id)
        if src is not None:
            for word in rbd_missions.counted_measures(src.graph or {}):
                add(word)
            return {"measures": list(seen.values())}

    def walk(pid: str, depth: int = 0):
        if depth > MAX_NEST:
            return
        for c in m.s.inn(m.org, pid, "PART_OF"):
            if c["label"] != "Position" or c.get("retired"):
                continue
            x = m.in_use_link(c["id"])
            if x and x.get("model_type") == "model":
                add(_model_measure(fetch("model", x["model_id"])))
            elif not x:
                walk(c["id"], depth + 1)

    walk(position_id)
    return {"measures": list(seen.values())}


def _mission_source_rbd(m, fetch, position_id: str):
    """The position's own RBD a mission starts from: the one in use, else the one built there, else
    the first linked; never a network (a mission isn't flown on one). None where it has none."""
    links = [x for x in m.position_models(position_id) if x.get("model_type") == "rbd"]
    built = built_rbd_link(links)
    links.sort(key=lambda x: (not x.get("in_use"), x is not built))
    for x in links:
        doc = fetch("rbd", x["model_id"])
        if doc is not None and not (doc.graph or {}).get("network"):
            return doc
    return None


def _mission_copy(graph: dict) -> tuple[dict, bool]:
    """A copy of a position's diagram for a mission, wired as it is (redundancy stays redundancy):
    its missions left behind and, from a repairable diagram, its repairs and planned work (a phased
    mission is non-repairable). (graph, was repairable)."""
    repairable = bool((graph or {}).get("repairable"))
    drop = _NOT_COPIED + (_REPAIR_DIAGRAM_KEYS if repairable else ())
    out = {k: v for k, v in (graph or {}).items() if k not in drop}
    if repairable:
        out["nodes"] = [{**n, "data": {k: v for k, v in (n.get("data") or {}).items() if k not in _REPAIR_BLOCK_KEYS}}
                        if isinstance(n, dict) else n for n in out.get("nodes") or []]
    return out, repairable


def _mission_blocks(db, owners, hidden, graph: dict) -> tuple[dict, list[str]]:
    """A mission's own diagram with every sub-system block expanded into its own blocks, wired as they
    are inside it (rbd_flatten), so each phase can set the votes, standby and not-needed of the
    blocks inside a sub-assembly; and with no made-up life left on any block (an old diagram's
    placeholder rate is taken off, so the block says it needs a model). (graph, notes)."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_flatten
    from backend.services.rbd_analysis import _invented

    fetch = fetcher(db, owners, hidden)
    notes: list[str] = []
    try:
        graph, expanded = rbd_flatten.expand(graph, lambda sid: getattr(fetch("rbd", sid), "graph", None))
        if expanded:
            notes.append(f"{', '.join(expanded)} {'is' if len(expanded) == 1 else 'are'} drawn block by block, "
                         "wired as inside, so each phase can set the blocks inside "
                         f"{'it' if len(expanded) == 1 else 'them'}.")
    except rbd_flatten.FlattenError as exc:
        notes.append(f"A sub-system stays one block, so a phase can't set the blocks inside it: {exc}")
    gone = []
    nodes = []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model") if isinstance(data.get("model"), dict) else n.get("model")
        if n.get("type") == "component" and isinstance(model, dict) and _invented(model, data):
            data = {k: v for k, v in data.items() if k != "model"}
            data["model_source"] = rbd_derive.NO_MODEL_SOURCE
            n = {k: v for k, v in n.items() if k != "model"} | {"data": data}
            gone.append(data.get("label") or n.get("id"))
        nodes.append(n)
    if gone:
        notes.append(f"No made-up life is used: {', '.join(gone[:8])} had a placeholder rate from an older "
                     "diagram, taken off, so each needs a life model (or Working under Status).")
    return {**graph, "nodes": nodes}, notes


def build_mission_rbd(m, db, owners, hidden, position_id: str, owner_id: str, name: str | None = None,
                      link_id: str | None = None, tree: bool = False, setup: dict | None = None,
                      length: dict | None = None, ref: str | None = None, counts: dict | None = None) -> dict:
    """A new mission on a position, with an RBD of its own (one RBD per mission). It starts from a
    copy of the position's own RBD where it has one (wired as drawn there: parallel trains, standby
    and k-of-n stay as they are; a repairable one loses only its repairs and planned work), else is
    built from what's inside the position as Build from what's inside builds (placeholders flagged,
    never a made-up figure; blocks with no connections or redundancy groups go in series, and the
    mission then says so until its RBD is rewired), else is one block, its own model in use
    (``built_from``: copy, tree or model).
    Saved once as "<position> — <mission>", marked ``mission_of`` the position (not linked as one
    of its models). ``link_id``: one of the position's model rows to fly it on (Add a mission on a
    model's row): an RBD is copied, the model in use is the one block. The mission remembers it
    (``mission_of.on_link``), so it shows under that model. ``link_id`` may also be an RBD on a
    position inside this one (the Missions tab's "Runs on": a saved RBD at or below). ``tree``: built
    from the positions inside, in series where nothing says what's redundant, even where the
    position has an RBD of its own. ``setup`` (rbd_missions.parse_setup: start, calendar, starting
    state) and ``length`` ({value, unit}: hours of running, or days, months or years through the
    calendar): the mission starts with one phase of that length, in the RBD's unit; ``counts``
    ({"Landings": 50}): what that phase counts besides time (its usage).
    {rbd: {id, name}, mission: summary, notes, placeholders}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph

    sv = _sv()
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise sv.Invalid(f"{p['name']} has been retired: restore it first.")
    taken = {x["name"].casefold() for x in rbd_missions.own_missions(m, db, owners, position_id)}
    if name is not None and str(name).strip():
        try:
            name = rbd_missions._name(name)
        except rbd_missions.MissionError as exc:
            raise sv.Invalid(str(exc)) from None
        if name.casefold() in taken:
            raise sv.Invalid(f"{p['name']} already has a mission named “{name}”: give this one its own name.")
    else:
        k = len(taken) + 1
        while f"mission {k}" in taken:
            k += 1
        name = f"Mission {k}"
    kids = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    notes, placeholders, source = [], [], "tree"
    owner = {"position_id": position_id, **({"ref": str(ref)} if ref else {})}
    on = None
    if link_id:
        on = next((x for x in m.position_models(position_id) if x.get("id") == link_id), None)
        if on is None:
            # An RBD on a position inside this one (Runs on: a saved RBD at or below).
            on = next((x for x in m.all_position_models() if x.get("id") == link_id and x.get("model_type") == "rbd"
                       and _inside(m, x.get("position_id"), position_id)), None)
        if on is None:
            raise sv.Invalid("That model isn't on this position or inside it any more: read the models again.")
        if on.get("model_type") == "rbd":
            src = fetcher(db, owners, hidden)("rbd", on.get("model_id"))
            if src is None:
                raise sv.Invalid("That RBD has gone or isn't shared with you, so a mission can't start from it.")
            if (src.graph or {}).get("network"):
                raise sv.Invalid(f"{src.name} is a network, which a mission isn't flown on.")
        else:
            # Any of its life or covariate models (in use or not), however it was fitted: one block.
            src = None
            kids = []  # flown on the position's own model: one block, whatever is inside it
        owner["on_link"] = on["id"]
    elif tree:
        src = None
        if not kids:
            raise sv.Invalid(f"{p['name']} has no positions inside to build the mission from: run it on its model "
                             "or an RBD instead.")
    else:
        src = _mission_source_rbd(m, fetcher(db, owners, hidden), position_id)
    try:
        clean_setup = rbd_missions.parse_setup({**(setup or {}), **({"length": length} if length else {})}) \
            if (setup or length) else None
    except rbd_missions.MissionError as exc:
        raise sv.Invalid(str(exc)) from None
    if src is not None:
        graph, was_repairable = _mission_copy(src.graph or {})
        notes = [f"Started from a copy of {src.name}, wired as it is there"
                 + (" (its repairs and planned work aren't part of a mission)." if was_repairable else ".")]
        source = "copy"
        owner["from_rbd"] = src.id  # listed under that diagram on Systems › RBDs
    elif kids:
        graph, built, _, _, _ = _tree_graph(m, db, owners, hidden, position_id, inline=True)
        notes, placeholders = built["notes"], built["placeholders"]
        if rbd_missions.all_in_series(graph) and not built.get("redundancy") \
                and not (rbd_missions.said_all_needed(graph) and not built.get("ask")):
            # The tree doesn't say which positions are redundant: said on the mission until it's rewired.
            # An all-needed set (k = n) is an answer, so with one and no look-alikes left unasked, it isn't.
            owner["built_in_series"] = True
    else:
        source = "model"
        graph, note = _one_block_graph(m, db, owners, hidden, p, link=on)
        notes = [note] if note else []
    graph, more = _mission_blocks(db, owners, hidden, graph)
    notes = [*notes, *more]
    placeholders = [*placeholders, *(x for x in _placeholders(graph) if x not in placeholders)]
    owner["built_from"] = source
    graph = {**graph, "mission_of": owner, "mission_name": name}
    if clean_setup:
        graph[rbd_missions.SETUP_KEY] = clean_setup
    if clean_setup and clean_setup.get("length") and counts:
        graph = _counted_on_hours(graph, counts)
    if clean_setup and clean_setup.get("length"):
        # One phase covering its whole length, in the RBD's running time (through its calendar).
        from backend.services import mission_answers
        from backend.services.rbd_analysis import AnalysisError

        try:
            run = mission_answers.running_length(clean_setup["length"], graph.get("unit") or "",
                                                 mission_answers.clock_for(m, position_id, clean_setup),
                                                 mission_answers.mission_start(clean_setup, m.today()))
        except AnalysisError as exc:
            raise sv.Invalid(str(exc)) from None
        graph["phases"] = [{"name": "Whole mission", "duration": round(run, 6)}]
    if counts:
        # What the mission counts besides time (landings, starts), on its first phase: usage counts are
        # phase behaviour, so no block needs a usage rate for them.
        from backend.services import rbd_phases

        if not graph.get("phases"):
            raise sv.Invalid("Give the mission its length to count landings or starts in it.")
        try:
            usage = rbd_phases._usage(counts, "The mission")
        except rbd_phases.PhaseError as exc:
            raise sv.Invalid(str(exc)) from None
        if usage:
            graph["phases"][0]["usage"] = usage
    if rbd_missions.simple_block(graph) is not None:
        # A plain life model's mission (its own model, or a tree of one part) is a length from a starting
        # age: its age now (read each time it's worked out, as the Calculator's "As of now") when it's
        # flown "As today", or on its own model with an item fitted; else new. FLT-J08: a truck of one
        # part flown "As today" kept no starting age, so it flew from new under an "ages today" footnote.
        wants_today = (clean_setup or {}).get("from") == "today"
        if wants_today or (source == "model" and m.current_fitment(position_id) is not None):
            graph[rbd_missions.START_KEY] = {"now": True}
    try:
        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
        rbd = rbds_service.save_rbd(db, f"{p['name']} — {name}"[:200], graph, owner_id)
    except GraphError as err:
        raise sv.Invalid(f"The mission's RBD couldn't be made: {err}") from None
    mission = rbd_missions.find(rbd.graph or graph, rbd_missions.LEGACY_ID)
    return {"rbd": {"id": rbd.id, "name": rbd.name, "updated_at": rbd.updated_at.isoformat() if rbd.updated_at else None},
            "mission": rbd_missions.summary(rbd.graph or graph, mission), "position_id": position_id,
            "notes": notes[:20], "placeholders": placeholders, "built_from": source,
            "series_warning": rbd_missions.series_warning(rbd.graph or graph)}


def _counted_on_hours(graph: dict, counts: dict) -> dict:
    """A diagram whose unit is a count the mission's phases carry (every life in cycles or landings,
    and the New mission form's Cycles box filled): on hours, so its length is given in hours and each
    block in that count wears by what the phases count (usage counts are phase behaviour, Derryn
    1 Dec 2026). Each block keeps its own unit."""
    from backend.services import running_clock
    from backend.units import normalize_unit

    unit = graph.get("unit") or ""
    counted = {normalize_unit(k) for k, v in (counts or {}).items() if v not in (None, "")}
    if not unit or normalize_unit(unit) not in counted or running_clock.is_running_hours(unit):
        return graph
    nodes = []
    for n in graph.get("nodes") or []:
        model = (n.get("data") or {}).get("model")
        if isinstance(model, dict) and not model.get("unit") and n.get("type") in ("component", "series", "parallel") \
                and model.get("kind") not in ("per_demand", "two_clock", "subsystem"):
            n = {**n, "data": {**n["data"], "model": {**model, "unit": unit}}}
        nodes.append(n)
    return {**graph, "unit": "Hours", "nodes": nodes}


def _block_model(node: dict):
    """A block's model as a mission compares it: the saved model it uses (by id), else its own
    distribution and parameters, else its sub-diagram; None for no model."""
    data = (node or {}).get("data") or {}
    model = data.get("model") if isinstance(data.get("model"), dict) else (node or {}).get("model")
    if isinstance(model, dict):
        saved = model.get("modelId") or model.get("saved_model_id")
        if saved:
            return ("saved", str(saved), model.get("usage_rate"))
        params = [(q.get("name"), q.get("value")) if isinstance(q, dict) else q for q in model.get("params") or []]
        return ("own", model.get("kind"), model.get("distribution_id"), repr(params), model.get("unit"))
    if isinstance(data.get("rbd"), dict):
        return ("rbd", str(data["rbd"].get("id")))
    return None


def _block_model_name(node: dict) -> str:
    data = (node or {}).get("data") or {}
    model = data.get("model") if isinstance(data.get("model"), dict) else (node or {}).get("model")
    if isinstance(model, dict):
        return str(model.get("name") or model.get("distribution") or model.get("distribution_id") or "its own model")
    if isinstance(data.get("rbd"), dict):
        return str(data["rbd"].get("name") or "a sub-diagram")
    return "no model"


def _fresh_mission_graph(m, db, owners, hidden, graph: dict) -> dict | None:
    """What a mission built from a position (from the tree, or one block from its model in use)
    would be built as now, before any edit; None for one copied from an RBD or flown on a chosen
    model row (those stay on what they were given), or where it can't be built."""
    from backend.services import rbd_missions

    owner = rbd_missions.mission_of(graph or {}) or {}
    pid, source = owner.get("position_id"), owner.get("built_from")
    if not pid or owner.get("on_link") or source not in ("tree", "model"):
        return None
    sv = _sv()
    try:
        p = m._get(pid, "Position")
        if source == "tree":
            fresh, _, _, _, _ = _tree_graph(m, db, owners, hidden, pid, inline=True)
        else:
            fresh, _ = _one_block_graph(m, db, owners, hidden, p)
        fresh, _ = _mission_blocks(db, owners, hidden, fresh)
    except (sv.Invalid, sv.NotFound):
        return None
    except Exception:  # noqa: BLE001 - a check that can't run never blocks the mission
        return None
    return fresh


def mission_out_of_date(m, db, owners, hidden, graph: dict, fresh: dict | None = None) -> dict | None:
    """Whether a mission built from a position's tree (or its model in use) still uses the models its
    positions use now: a position's model in use changed since it was built (the mission's RBD is
    a copy, made once). {blocks: [{id, label, was, now}], added: [labels], text} or None (up to
    date, or not built from a position). Its answers then aren't called exact until it's refreshed
    (:func:`refresh_mission_rbd`)."""
    fresh = fresh if fresh is not None else _fresh_mission_graph(m, db, owners, hidden, graph)
    if not fresh:
        return None
    now = {n.get("id"): n for n in fresh.get("nodes") or [] if n.get("type") in ("component", "subsystem")}
    blocks = []
    for n in (graph or {}).get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") not in ("component", "subsystem") or n.get("id") not in now:
            continue
        new = now[n["id"]]
        if _block_model(new) is not None and _block_model(new) != _block_model(n):
            label = (n.get("data") or {}).get("label") or n.get("label") or n["id"]
            blocks.append({"id": n["id"], "label": label, "was": _block_model_name(n), "now": _block_model_name(new)})
    have = {n.get("id") for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)}
    added = [(n.get("data") or {}).get("label") or n.get("label") or n.get("id") for nid, n in now.items() if nid not in have]
    if not blocks:
        return None
    names = "; ".join(f"{b['label']} now uses {b['now']}, this mission still uses {b['was']}" for b in blocks[:4])
    more = f" (and {len(blocks) - 4} more)" if len(blocks) > 4 else ""
    from backend.services import rbd_missions

    return {"position_id": (rbd_missions.mission_of(graph or {}) or {}).get("position_id"), "blocks": blocks,
            "added": added[:8],
            "text": f"Out of date: {names}{more}. Refresh to use the models in use now; until then its figures "
                    "are from the models it was built with."}


_PHASE_BLOCK_LISTS = ("not_needed", "standby", "guaranteed")
_PHASE_BLOCK_MAPS = ("dormancy", "start_probability", "models", "votes")


def _phase_block_ids(graph: dict) -> set:
    """Every block or vote id a diagram's phases (its own and its named missions') name."""
    out: set = set()
    for ph in [*((graph or {}).get("phases") or []),
               *(p for mm in (graph or {}).get("missions") or [] if isinstance(mm, dict) for p in mm.get("phases") or [])]:
        if not isinstance(ph, dict):
            continue
        for k in _PHASE_BLOCK_LISTS:
            out |= {str(x) for x in ph.get(k) or [] if isinstance(x, (str, int))}
        for k in _PHASE_BLOCK_MAPS:
            if isinstance(ph.get(k), dict):
                out |= {str(x) for x in ph[k]}
    return out


def follow_tree_redundancy(m, db, owners, hidden, graph: dict) -> tuple[dict, list[str]] | None:
    """A mission built from its tree before the tree said which positions are redundant (its blocks
    put in series, ``built_in_series``) and not rewired since, once the tree says (a redundancy set
    made on it, as Make an RBD from this structure does): its RBD wired as the tree is now, which is
    what "Built from its positions" promises. Its blocks keep their own settings, and its phases,
    setup and name stay. (graph, the sets in words), or None: nothing to follow (not built in
    series, rewired by hand, the tree still says nothing), or a phase names a block the tree's
    wiring takes away (a standby set's members become one block), where it stays as it is and says
    to rewire."""
    from backend.services import rbd_missions
    from backend.services.rbd_graph import GraphError, normalize_graph

    owner = rbd_missions.mission_of(graph or {}) or {}
    if not owner.get("built_in_series") or owner.get("built_from") != "tree" or owner.get("on_link") \
            or not rbd_missions.all_in_series(graph):
        return None
    sv = _sv()
    try:
        fresh, built, _, _, _ = _tree_graph(m, db, owners, hidden, owner["position_id"], inline=True)
    except (sv.Invalid, sv.NotFound):
        return None
    if not built.get("redundancy"):
        return None
    fresh, _ = _mission_blocks(db, owners, hidden, fresh)
    old = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    now_ids = {n.get("id") for n in fresh.get("nodes") or [] if isinstance(n, dict)}
    if not _phase_block_ids(graph) <= now_ids:
        return None
    # Each block the mission already had keeps its own settings (a model or status set on it), placed
    # where the tree's wiring draws it.
    nodes = [{**old[n["id"]], **({"position": n["position"]} if n.get("position") else {})}
             if n.get("id") in old and old[n["id"]].get("type") == n.get("type")
             and n.get("type") not in ("input", "output") else n for n in fresh.get("nodes") or []]
    sets = [f"{g['name']}, {g['k']} of {g['n']} needed" + (" (standby)" if g.get("mode") == "standby" else "")
            for g in built["redundancy"]][:8]
    mission_of = {k: v for k, v in (graph.get("mission_of") or {}).items() if k != "built_in_series"}
    mission_of["wired_from_tree"] = sets
    out = {**graph, "nodes": nodes, "edges": fresh.get("edges") or [], "mission_of": mission_of}
    try:
        out = normalize_graph(out, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
    except GraphError:
        return None
    return out, sets


NEVER_FAILS_SOURCE = "Doesn't fail (always works): marked on its position, so it needs no life model."


def follow_never_fails(m, graph: dict, root_id: str | None = None) -> tuple[dict, list[str]] | None:
    """A diagram built from a position's tree (a mission's own, or Make an RBD from this structure)
    once a position in it is marked as never failing after it was built: that position's block, while
    it still has no model, is Working (what the mark says, and what a diagram built now would draw);
    marked back as one that can fail, a block made Working this way needs a model again. Blocks
    with a model or a status set by hand are never touched. ``root_id``: the position it was built
    from (a mission's own by default). (graph, the labels changed) or None: nothing to change."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_missions
    from backend.services.rbd_analysis import blocks_needing_models

    root_id = root_id or (rbd_missions.mission_of(graph or {}) or {}).get("position_id")
    if not root_id or not isinstance(graph, dict):
        return None
    nodes = [n for n in graph.get("nodes") or [] if isinstance(n, dict)]
    by_bid = {}
    for pid in m._below_ids(root_id):
        by_bid.setdefault(rbd_derive._bid(pid), pid)
    if not any(n.get("id") in by_bid for n in nodes):
        return None
    missing = {b["id"] for b in blocks_needing_models(graph)}
    changed, out = [], []
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") != "component" or n.get("id") not in by_bid:
            out.append(n)
            continue
        data = n.get("data") or {}
        never = bool((m.s.node(m.org, by_bid[n["id"]]) or {}).get("never_fails"))
        label = data.get("label") or n.get("label") or n["id"]
        if never and n["id"] in missing:
            data = {**data, "state": "working", "model_source": NEVER_FAILS_SOURCE, "never_fails": True}
            changed.append(label)
        elif not never and data.get("never_fails") and data.get("state") == "working":
            data = {k: v for k, v in data.items() if k not in ("state", "never_fails")}
            data["model_source"] = rbd_derive.NO_MODEL_SOURCE
            changed.append(label)
        else:
            out.append(n)
            continue
        out.append({**n, "data": data})
    if not changed:
        return None
    return {**graph, "nodes": out}, changed


def set_never_fails(m, db, position_id: str, never_fails=True) -> dict:
    """Mark a position as never failing (or back), and the RBD made from its parent's structure
    follows (its block Working, or needing a model again) where that block has no model of its
    own. Missions follow when next opened (routers.rbd_missions.follow_tree). The position."""
    from backend.services import rbds as rbds_service

    out = m.set_never_fails(position_id, never_fails)
    parent = next((p for p in m.s.out(m.org, position_id, "PART_OF") if p.get("label") == "Position"), None)
    rid = (parent or {}).get("rbd_id")
    if db is None or not rid:
        return out
    try:
        rbd = rbds_service.get_rbd(db, rid, m.org)
        if rbd is None or rbd.owner_id != m.org:
            return out
        got = follow_never_fails(m, rbd.graph or {}, parent["id"])
        if got:
            rbds_service.save_rbd(db, rbd.name, got[0], rbd.owner_id, rbd_id=rbd.id)
    except Exception:  # noqa: BLE001 - the mark stands; the diagram says what it needs
        logging.getLogger(__name__).exception("Couldn't update a structure RBD for a never-fails mark")
    return out


def refresh_mission_rbd(m, db, owners, hidden, position_id: str, rbd_id: str, owner_id: str) -> dict:
    """Refresh a mission built from a position: each block whose position's model in use changed
    takes the model it has now, keeping the mission's wiring, phases, setup and every other edit.
    {rbd: {id, name}, mission: summary, refreshed: [{label, was, now}], added: [labels not drawn]}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import EditConflict
    from backend.services.rbd_graph import GraphError, normalize_graph

    sv = _sv()
    rbd = _mission_rbd_of(m, db, owners, hidden, position_id, rbd_id, None, None)
    graph = dict(rbd.graph or {})
    fresh = _fresh_mission_graph(m, db, owners, hidden, graph)
    if fresh is None:
        raise sv.Invalid("This mission wasn't built from its position's tree or model in use (it's a copy of an "
                         "RBD, or flown on a chosen model), so there's nothing to refresh it from.")
    stale = mission_out_of_date(m, db, owners, hidden, graph, fresh) or {"blocks": [], "added": []}
    by_id = {n.get("id"): n for n in fresh.get("nodes") or []}
    changed = {b["id"] for b in stale["blocks"]}
    nodes = []
    for n in graph.get("nodes") or []:
        if isinstance(n, dict) and n.get("id") in changed:
            new = by_id[n["id"]]
            data = {k: v for k, v in (n.get("data") or {}).items() if k not in ("model", "model_source", "models_combined", "rbd")}
            for k in ("model", "model_source", "models_combined", "rbd"):
                if k in (new.get("data") or {}):
                    data[k] = new["data"][k]
            n = {**{k: v for k, v in n.items() if k != "model"}, "type": new.get("type") or n.get("type"), "data": data}
        nodes.append(n)
    if changed:
        try:
            graph = normalize_graph({**graph, "nodes": nodes},
                                    resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
            rbd = rbds_service.save_rbd(db, rbd.name, graph, owner_id, rbd_id=rbd.id,
                                        expected_updated_at=rbd.updated_at.isoformat() if rbd.updated_at else None)
        except EditConflict:
            raise sv.Invalid("The mission was saved by someone else meanwhile. Nothing was changed: try again.") from None
        except GraphError as err:
            raise sv.Invalid(f"The mission couldn't be refreshed: {err}") from None
    graph = rbd.graph or graph
    mission = rbd_missions.find(graph, rbd_missions.LEGACY_ID)
    return {"rbd": {"id": rbd.id, "name": rbd.name}, "position_id": position_id,
            "mission": rbd_missions.summary(graph, mission),
            "refreshed": [{k: b[k] for k in ("label", "was", "now")} for b in stale["blocks"]],
            "added": stale["added"]}


def _mission_rbd_of(m, db, owners, hidden, position_id: str, rbd_id: str | None, ref: str | None,
                    name: str | None):
    """A mission's own RBD on ``position_id``: by its id, its ``ref`` or its mission's name (the
    first that's given), or None where there's none. A diagram that isn't one of this position's
    missions' own is refused."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import owner_in

    sv = _sv()
    if rbd_id:
        rbd = rbds_service.get_rbd(db, str(rbd_id), owners)
        owner = rbd_missions.mission_of((rbd.graph or {}) if rbd else {}) or {}
        if rbd is None or rbd.id in hidden or owner.get("position_id") != position_id:
            raise sv.Invalid("That RBD isn't one of this position's missions: list them with get.position (missions true).")
        return rbd
    if not ref and not (name and str(name).strip()):
        return None
    key = " ".join(str(ref or "").split())[:80]
    want = " ".join(str(name or "").split()).casefold()
    query = {"graph.mission_of.position_id": position_id, "owner_id": {"$in": owner_in(owners)}}
    by_name = None
    for doc in db.rbds.find(query, {"_id": 1, "graph.mission_of": 1, "graph.mission_name": 1}).sort("created_at", 1):
        if doc["_id"] in hidden:
            continue
        g = doc.get("graph") or {}
        got = rbd_missions.mission_of(g) or {}
        if key and got.get("ref") == key:
            return rbds_service.get_rbd(db, doc["_id"], owners)
        if want and by_name is None and " ".join(str(g.get("mission_name") or "").split()).casefold() == want:
            by_name = (doc["_id"], got.get("ref"))
    if by_name is None:
        return None
    # No mission has the ref: the one with the name is it (made in the app, say), unless it has a ref of its own.
    if key and by_name[1]:
        raise sv.Invalid(f"This position already has a mission named “{' '.join(str(name).split())}” (ref "
                         f"{by_name[1]}): give this one its own name, or send that ref.")
    return rbds_service.get_rbd(db, by_name[0], owners)


def _mission_phases(phases, length_unit: str, rbd_unit: str, clock, first=None) -> list[dict]:
    """Phases given in the mission's length unit, each duration turned into the RBD's unit as the
    length is (mission_answers.running_length): with ``first`` (the mission's first day) and a clock
    carrying its operating plan, calendar phases one after another, each the hours the plan really
    gives over its own days (mission_answers.phases_on_timeline)."""
    from backend.services import mission_answers
    from backend.services.rbd_analysis import AnalysisError

    sv = _sv()
    if not isinstance(phases, list) or not phases:
        raise sv.Invalid("Give the phases as a list: [{name, duration}, ...], in order.")
    try:
        factor = mission_answers.running_length({"value": 1.0, "unit": length_unit}, rbd_unit, clock)
    except AnalysisError as exc:
        raise sv.Invalid(str(exc)) from None
    out = []
    for p in phases:
        if not isinstance(p, dict):
            raise sv.Invalid("Each phase is {name, duration, ...}.")
        try:
            d = float(p.get("duration"))
        except (TypeError, ValueError):
            raise sv.Invalid(f"Phase “{p.get('name') or len(out) + 1}” needs a duration: a number of 0 or more.") from None
        out.append({**p, "duration": d})
    hours = mission_answers.phases_on_timeline(out, length_unit, rbd_unit, clock, first) if first else None
    if hours is not None:
        return [{**p, "duration": round(h, 9)} for p, h in zip(out, hours)]
    return [{**p, "duration": round(p["duration"] * factor, 9)} for p in out]


def _mission_changes(m, db, owners, hidden, position_id, owner_id, rbd, created, name, setup, length, phases,
                     ref=None):
    """save_position_mission's second half: the phases, setup and name on the mission's RBD.
    (rbd, graph)."""
    from backend.services import mission_answers, rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import EditConflict
    from backend.services.rbd_analysis import AnalysisError
    from backend.services.rbd_graph import GraphError, check_limits

    sv = _sv()
    graph = dict(rbd.graph or {})
    unit = graph.get("unit") or ""
    stored = rbd_missions.setup_of(graph) or {}
    # The setup after this call: what's stored, with what was given on top.
    after = {**stored, **(setup or {}), **({"length": length} if length else {})} if (setup or length) else None
    eff = rbd_missions.parse_setup(after) if after else (stored or None)
    clock = mission_answers.clock_for(m, position_id, eff)
    if phases is not None and isinstance(phases, list):
        # Phases that count the diagram's own count (cycles): the diagram goes on hours, as a new one does.
        counts = {k: v for p in phases if isinstance(p, dict) for k, v in (p.get("usage") or {}).items()}
        graph = _counted_on_hours(graph, counts)
        unit = graph.get("unit") or ""
    if phases is not None:
        # Durations in the length's unit (given, else stored, else the RBD's), turned into the RBD's.
        unit_of = (length or {}).get("unit") or (stored.get("length") or {}).get("unit") or unit or "hours"
        first = mission_answers.mission_start(eff, m.today() if m is not None else None)
        given = phases
        phases = _mission_phases(phases, unit_of, unit, clock, first)  # checked: each duration a number
        if not length and (eff or {}).get("length"):
            # The length as entered follows the phases (they always add up to it).
            total = sum(float(p["duration"]) for p in given)
            after = {**(after or stored), "length": {"value": round(total, 9), "unit": unit_of}}
    elif not created and length:
        # A new length with no phases: one phase of that length, as a new mission starts.
        try:
            run = mission_answers.running_length(eff["length"], unit, clock,
                                                 mission_answers.mission_start(eff, m.today() if m is not None else None))
        except AnalysisError as exc:
            raise sv.Invalid(str(exc)) from None
        phases = [{"name": "Whole mission", "duration": round(run, 6)}]
    owner = rbd_missions.mission_of(graph) or {}
    adopt = ref if (not created and ref and not owner.get("ref")) else None
    if adopt:
        graph["mission_of"] = {**owner, "ref": " ".join(str(ref).split())[:80]}
    rename = None
    if not created and name and " ".join(str(name).split()) != (graph.get("mission_name") or ""):
        rename = name
        others = {x["name"].casefold() for row in rbd_missions.position_missions(m, db, owners, hidden, [position_id])
                  if (row.get("rbd") or {}).get("id") != rbd.id for x in row["missions"]}
        if " ".join(str(name).split()).casefold() in others:
            raise sv.Invalid(f"This position already has a mission named “{' '.join(str(name).split())}”: give "
                             "this one its own name.")
    if phases is not None or (not created and after is not None) or rename or adopt:
        try:
            graph, _ = rbd_missions.save(graph, rbd_missions.LEGACY_ID, rename, phases,
                                         **({"setup": after} if after is not None else {}))
            check_limits(graph)
        except (rbd_missions.MissionError, GraphError) as exc:
            raise sv.Invalid(f"Nothing was saved — {exc}") from None
        try:
            rbd = rbds_service.save_rbd(db, rbd_missions.rbd_name_after(rbd.name, rbd.graph or {}, graph), graph,
                                        owner_id, rbd_id=rbd.id,
                                        expected_updated_at=rbd.updated_at.isoformat() if rbd.updated_at else None)
        except EditConflict:
            raise sv.Invalid("The mission was saved by someone else meanwhile. Nothing was saved: try again.") from None
    return rbd, rbd.graph or graph


def save_position_mission(m, db, owners, hidden, position_id: str, owner_id: str, *, name: str | None = None,
                          ref: str | None = None, rbd_id: str | None = None, link_id: str | None = None,
                          tree: bool = False, setup: dict | None = None, length: dict | None = None,
                          phases: list | None = None, cap_check=None) -> dict:
    """A mission on a position, made or changed in one call (the API's twin of the Missions tab's
    New mission… and its phase table). Made as :func:`build_mission_rbd` makes it, then its phases
    set; or, where the position already has a mission with this ``ref`` (the caller's own key) or,
    with no ref, this name (or ``rbd_id``: a mission's own RBD), that mission is changed instead,
    so a re-run doesn't make a second one. ``setup``: {clock, label, start, calendar, from}
    (rbd_missions.parse_setup); ``length``: {value, unit}; ``phases``: [{name, duration, ...}] with
    durations in the length's unit (default the RBD's), adding up to the length when both are
    given. ``cap_check()``: called before a new RBD is saved (the Free plan's cap).
    {created, rbd: {id, name}, mission_id, mission: summary, position_id, notes, ...}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service

    sv = _sv()
    m._get(position_id, "Position")
    try:
        clean = rbd_missions.parse_setup({**(setup or {}), **({"length": length} if length else {})}) \
            if (setup or length) else None
    except rbd_missions.MissionError as exc:
        raise sv.Invalid(str(exc)) from None
    if phases is not None and clean and clean.get("length"):
        given = clean["length"]["value"]
        try:
            total = sum(float(p.get("duration")) for p in phases)
        except (TypeError, ValueError, AttributeError):
            total = None  # a phase with no duration: said below, phase by phase
        if total is not None and abs(total - given) > 1e-6 * max(1.0, given):
            raise sv.Invalid(f"The phases add up to {total:g} {clean['length']['unit']}, not the length "
                             f"{given:g}: change one so they agree, or leave the length out.")
    existing = _mission_rbd_of(m, db, owners, hidden, position_id, rbd_id, ref, name)
    created = existing is None
    if created:
        if cap_check is not None:
            cap_check()
        # What the phases count (cycles), so a diagram in that count is made on hours for its length.
        counted = {k: v for p in (phases if isinstance(phases, list) else []) if isinstance(p, dict)
                   for k, v in (p.get("usage") if isinstance(p.get("usage"), dict) else {}).items()} or None
        made = build_mission_rbd(m, db, owners, hidden, position_id, owner_id, name, link_id, tree, setup, length, ref,
                                 counted)
        rbd = rbds_service.get_rbd(db, made["rbd"]["id"], owners)
        extra = {k: made[k] for k in ("notes", "placeholders", "built_from", "series_warning")}
    else:
        rbd, extra = existing, {}
    try:
        rbd, graph = _mission_changes(m, db, owners, hidden, position_id, owner_id, rbd, created, name, setup, length,
                                      phases, ref)
    except Exception:
        if created:
            db.rbds.delete_one({"_id": rbd.id})  # nothing half-made
        raise
    graph = rbd.graph or graph
    mission = rbd_missions.find(graph, rbd_missions.LEGACY_ID)
    return {"created": created, "rbd": {"id": rbd.id, "name": rbd.name}, "mission_id": rbd_missions.LEGACY_ID,
            "mission": rbd_missions.summary(graph, mission), "position_id": position_id,
            **({"ref": (rbd_missions.mission_of(graph) or {}).get("ref")}
               if (rbd_missions.mission_of(graph) or {}).get("ref") else {}), **extra}


def _inside(m, position_id: str | None, top_id: str) -> bool:
    """Is ``position_id`` the position ``top_id`` or one inside it (up its PART_OF chain)?"""
    seen, at = set(), position_id
    while at and at not in seen:
        if at == top_id:
            return True
        seen.add(at)
        up = [x for x in m.s.out(m.org, at, "PART_OF") if x.get("label") == "Position"]
        at = up[0]["id"] if up else None
    return False


def _one_block_graph(m, db, owners, hidden, p: dict, link: dict | None = None) -> tuple[dict, str | None]:
    """A leaf position's mission diagram: one block, the position's own model in use (as a block
    built from it would take it), or ``link``, one of its model rows (Add a mission on that row),
    In → block → Out. Raises Invalid when it has no model an RBD block can take (never a
    placeholder: there would be nothing to fly)."""
    from backend.maintenance import rbd_derive
    from backend.services.rbd_graph import wrap_layout

    sv = _sv()
    _, _, _, unit, block, _ = _tree_parts(m, db, owners, hidden, p["id"], with_self=True, use_link=link,
                                          for_mission=True)
    fields, note = block(p)
    if link is not None and fields is None:
        raise sv.Invalid(note or f"{link.get('name') or 'That model'} can't fly a mission: a mission's block takes a "
                                 "life model or a covariate model.")
    if fields is not None and ("subsystem_rbd_id" in fields or (fields.get("data") or {}).get("rbd")):
        raise sv.Invalid(f"{p['name']}'s RBD is repairable or a network, which a mission isn't flown on. Make it "
                         "non-repairable, or give the position a life model.")
    if fields is None:
        raise sv.Invalid(note or f"{p['name']} has nothing inside and no model in use to build the mission's RBD "
                                 "from. Give it a life model on its Models tab, or add the positions inside it.")
    bid = rbd_derive._bid(p["id"])
    fields = dict(fields)
    chain = fields.pop("chain", None) or []
    # A position with several life models: one block each, in series (each way of failing competes).
    blocks = [{"id": bid, "type": "component", "label": fields.pop("label", None) or p["name"], **fields}]
    blocks += [{"id": f"{bid}-{i + 2}", "type": "component", **f} for i, f in enumerate(chain)]
    ids = ["in", *(b["id"] for b in blocks), "out"]
    graph = {"unit": unit, "nodes": [{"id": "in", "type": "input"}, {"id": "out", "type": "output"}, *blocks],
             "edges": [{"source": a, "target": b} for a, b in zip(ids, ids[1:])]}
    try:
        from backend.services.rbd_graph import normalize_graph

        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
    except Exception as err:  # noqa: BLE001 - shown in words
        raise sv.Invalid(f"The mission's RBD couldn't be made: {err}") from None
    graph["nodes"] = wrap_layout(graph["nodes"])
    return graph, (note or f"One block: {p['name']}'s own model in use (it has no positions inside).")


#: Model kinds a mission can't be flown on yet: a condition-and-life (joint) model needs its unit's
#: readings, and a mission on one would be the chance of lasting the length given the readings so
#: far and how they're expected to go (not built yet); competing risks and the rest aren't one life.
def flyable_links(m, db, owners, hidden, links: list) -> list[str]:
    """Of the model rows in ``links`` (as all_position_models gives them), the ids of those a
    mission can be flown on as its one block: every life model (a distribution or a mixture) and
    every covariate model, however it was fitted (proportional hazards, accelerated life, NSWC-11,
    from readings that change over time), in use or not. RBDs are offered on their own rows."""
    from backend.maintenance import covariate_positions

    fetch = fetcher(db, owners, hidden)
    out = []
    for x in links:
        if x.get("model_type") == "rbd":
            continue
        if covariate_positions.block_model(x) is not None:
            out.append(x["id"])
            continue
        if x.get("model_type") != "model":
            continue
        d = fetch("model", x["model_id"])
        if d is not None and d.kind in ("distribution", "regression", "two_clock"):
            out.append(x["id"])
    return out


def blockable_positions(m, db, owners, hidden, links: list) -> list[str]:
    """Of the positions in ``links`` (model rows, as all_position_models gives them), those whose
    model in use a mission's one-block RBD can take (a life distribution or a covariate model): the
    Models tab offers Add a mission on such a leaf."""
    from backend.maintenance import covariate_positions

    fetch = fetcher(db, owners, hidden)
    out = []
    for x in links:
        if not x.get("in_use"):
            continue
        if covariate_positions.block_model(x) is not None:
            out.append(x["position_id"])
            continue
        d = fetch(x["model_type"], x["model_id"])
        if d is None:
            continue
        if x["model_type"] == "model" and d.kind in ("distribution", "regression", "two_clock"):
            out.append(x["position_id"])
    return sorted(set(out))


def _unrewired(graph: dict) -> bool:
    """A diagram still wired as a first build with nothing redundant: every block in series."""
    from backend.services import rbd_missions

    return rbd_missions.all_in_series(graph) and not any(
        n.get("type") in ("knode", "standby", "parallel") for n in graph.get("nodes") or [])


def _rewired(old: dict, fresh: dict, resolve) -> dict:
    """``fresh`` (the tree's wiring, normalised) with each block's settings from ``old`` where it
    was there (its model, repair, costs, planned work, Runs share), the diagram's own settings
    (repairable, crews, costs) kept."""
    from backend.services.rbd_graph import normalize_graph, wrap_layout

    had = {n.get("id"): n for n in old.get("nodes") or [] if isinstance(n, dict)}
    nodes = []
    for n in fresh.get("nodes") or []:
        before = had.get(n.get("id"))
        if before is not None and before.get("type") == n.get("type") == "component":
            data = {**(n.get("data") or {}), **(before.get("data") or {})}
            if (n.get("data") or {}).get("duty") and not (before.get("data") or {}).get("duty"):
                data["duty"] = n["data"]["duty"]
            n = {**n, "data": data}
        nodes.append({k: v for k, v in n.items() if k != "position"})
    keep = {k: v for k, v in old.items() if k not in ("nodes", "edges")}
    out = normalize_graph({**keep, "nodes": nodes, "edges": fresh.get("edges") or []}, resolve_saved_model=resolve)
    out["nodes"] = wrap_layout(out["nodes"])
    return out


def _add_new_blocks(old: dict, fresh: dict, resolve) -> dict:
    """The diagram as it was, with the positions inside that aren't blocks yet added in series
    before the output (their models as built); every edit to the rest is kept."""
    from backend.services.rbd_graph import normalize_graph, wrap_layout

    have = {n.get("id") for n in old.get("nodes") or []}
    new = [n for n in fresh.get("nodes") or [] if n.get("type") == "component" and n["id"] not in have]
    # A block still with no model (or on a placeholder) takes the model its position has now
    # (nothing else about it changes); a block given a model by hand, or marked as never failing
    # (Status › Working), is left as it is.
    found = {n["id"]: n for n in fresh.get("nodes") or [] if n.get("type") in ("component", "subsystem")
             and ((n.get("model") and not n["model"].get("placeholder")) or (n.get("data") or {}).get("rbd"))}
    filled = []
    for n in old.get("nodes") or []:
        d = n.get("data") or {}
        f = found.get(n.get("id"))
        bare = not d.get("model") and not d.get("rbd") and d.get("state") not in ("working", "failed")
        if f is None or not (bare or (d.get("model") or {}).get("placeholder")):
            filled.append(n)
            continue
        d = {k: v for k, v in d.items() if k not in ("model", "rbd")}
        if f.get("model") is not None:
            d["model"] = f["model"]
        d.update((f.get("data") or {}))
        filled.append({**n, "type": f.get("type") or n.get("type"), "data": d})
    if not new and filled == list(old.get("nodes") or []):
        return old
    nodes = [{k: v for k, v in n.items() if k != "position"} for n in filled] + new
    edges = [{"source": e.get("source"), "target": e.get("target")} for e in old.get("edges") or []]
    for b in new:
        into_out = [e for e in edges if e["target"] == "out"]
        edges = [e for e in edges if e["target"] != "out"] + [{"source": e["source"], "target": b["id"]} for e in into_out]
        edges.append({"source": b["id"], "target": "out"})
    out = normalize_graph({**{k: v for k, v in old.items() if k not in ("nodes", "edges")}, "nodes": nodes,
                           "edges": edges}, resolve_saved_model=resolve)
    out["nodes"] = wrap_layout(out["nodes"])
    return out


def link_rbd(m, db, owners, hidden, position_id: str, rbd_id: str, note: str = "",
             replace_link_id: str | None = None) -> dict:
    """Link an existing RBD (the reader's, or a sample) to a position, as it is."""
    sv = _sv()
    doc = fetcher(db, owners, hidden)("rbd", str(rbd_id or ""))
    if doc is None:
        raise sv.NotFound(f"RBD {rbd_id}")
    return m.link_position_model(position_id, "rbd", doc.id, "rbd", None, doc.name, note, None, replace_link_id)
