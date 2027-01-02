"""Closing the loop: ``reliability.<action>`` (a position class's costs and model) and
``models.<action>`` (life models, predictions and missions on positions).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.optional import noted
from backend.maintenance import loop
from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import POSITION_MODELS, RELIABILITY
from backend.maintenance.mcp_tools.shared import ReplacementCost, base_url, m_for, run
from backend.mcp.auth import _caller
from backend.mcp.context import _db, _reader
from backend.mcp_actions import choice as _choice


def maintenance_reliability(action: _choice(RELIABILITY), position_class: str, ctx: Context,
                            planned_cost: float | None = None, failure_cost: float | None = None,
                            availability_target: float | None = None, replacement_cost: ReplacementCost = None,
                            clear_replacement_cost: bool | None = None,
                            downtime_hours: Annotated[float | None, Field(ge=0, description=(
                                "class_costs: hours out of use per failure."))] = None,
                            downtime_rate: Annotated[float | None, Field(ge=0, description=(
                                "class_costs: what an hour out of use costs."))] = None,
                            distribution: Literal["weibull", "best", "lognormal", "exponential", "gamma"] | None
                            = None,
                            unit: Annotated[str | None, Field(description=(
                                "fit_class_model: days, or a counter's unit (hours, km) for lives by use."),
                                max_length=40)] = None) -> dict[str, Any]:
    """A position class's costs and its fitted non-repairable model: what turns the history into proposed task
    intervals (maintenance guide topic learn). Read the pooled data first with maintenance get.class_life_data
    ; plan_economics there costs the plan."""
    m = m_for(ctx)
    if action == "class_costs":
        def go():
            if (planned_cost, failure_cost, availability_target) != (None, None, None):
                m.set_class_costs(position_class, planned_cost, failure_cost, availability_target)
            if (downtime_hours, downtime_rate) != (None, None):
                m.set_class_downtime(position_class, ... if downtime_hours is None else downtime_hours,
                                     ... if downtime_rate is None else downtime_rate)
            if replacement_cost is not None or clear_replacement_cost:
                m.set_class_replacement_cost(position_class, None if clear_replacement_cost else replacement_cost)
            return m.position_class(position_class)
        return run(go)
    from backend import fitting

    try:
        return run(loop.fit_class_model, m, _db(), position_class, _d(distribution, "weibull"), unit or None)
    except fitting.FitError as err:
        raise ToolError(f"The fit didn't work: {err}") from None

MISSION_KEYS = ("name", "ref", "rbd_id", "link_id", "tree", "clock", "label", "length", "length_unit", "start",
                "calendar", "starting_state", "phases", "refresh")


def position_mission(ctx, m, reader, position_id, spec):
    """models.link with mission: the Missions tab's New mission… and phase table in one call."""
    from backend import mcp_server
    from backend.maintenance import position_models as pm

    if not isinstance(spec, dict) or not position_id:
        raise ToolError("A mission needs position_id and mission {name, phases, length, ...}: guide topic modelling.")
    extra = sorted(set(spec) - set(MISSION_KEYS))
    if extra:
        raise ToolError(f"mission doesn't take {', '.join(extra)}: it takes {', '.join(MISSION_KEYS)}.")
    name, ref, rbd_id, link_id = (spec.get(k) for k in ("name", "ref", "rbd_id", "link_id"))
    if spec.get("refresh") is True:
        # A mission built from the tree or a model, after a position's model in use changed.
        if not rbd_id or set(spec) - {"rbd_id", "refresh"}:
            raise ToolError("refresh takes the mission's rbd_id only: mission {rbd_id, refresh: true}.")
        return run(pm.refresh_mission_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, rbd_id, m.org)
    clock, label, start, calendar = (spec.get(k) for k in ("clock", "label", "start", "calendar"))
    length, length_unit, phases = spec.get("length"), spec.get("length_unit"), spec.get("phases")
    starting_state, tree = spec.get("starting_state"), spec.get("tree") is True
    for key, value in (("name", name), ("ref", ref), ("rbd_id", rbd_id), ("link_id", link_id), ("label", label),
                       ("start", start)):
        if value is not None and not isinstance(value, str):
            raise ToolError(f"mission.{key} is text.")
    if length is not None and (isinstance(length, bool) or not isinstance(length, (int, float))):
        raise ToolError("mission.length is a number more than 0.")
    user = _caller(ctx)
    setup = {k: v for k, v in (("clock", clock), ("label", label), ("start", start), ("calendar", calendar),
                               ("from", starting_state)) if v is not None}
    if length is None and length_unit is not None:
        raise ToolError("length_unit goes with a length: give both, e.g. length 10, length_unit hours.")
    size = ({"value": length, "unit": length_unit or ("months" if clock == "calendar" else "hours")}
            if length is not None else None)
    if setup or size:
        setup.setdefault("clock", "calendar" if size and size["unit"] in ("days", "weeks", "months", "years")
                         else "operating")

    def cap_check():
        # A new RBD counts toward the Free plan's cap, as one made in the app does.
        mcp_server._cap(_db(), user, "rbds", "RBD")

    out = run(pm.save_position_mission, m, _db(), reader.read_owners, reader.hidden, position_id, m.org,
              name=name, ref=ref, rbd_id=rbd_id, link_id=link_id, tree=tree, setup=setup or None, length=size,
              phases=phases, cap_check=cap_check)
    rid = out["rbd"]["id"]
    try:
        root = base_url(ctx)
    except Exception:  # noqa: BLE001 - no request (a batch, a test): the public address
        noted("maintenance.mcp_tools.actions.reliability.position_mission")
        root = mcp_server._url("")
    out["url"] = (f"{root}/asset-register/explorer?root={position_id}&sel={position_id}&arrange=positions"
                  f"&tab=missions&mission={rid}%3Amission&on={position_id}")
    return out


def maintenance_models(action: _choice(POSITION_MODELS), ctx: Context, position_id: str | None = None,
                       model_id: str | None = None,
                       model_type: Literal["model", "recurrent_model", "degradation_model", "alt_model"] | None
                       = None, from_class: bool | None = None, fit: bool | None = None,
                       distribution: Literal["weibull", "best", "lognormal", "exponential", "gamma"] | None = None,
                       scope: Literal["auto", "position", "class"] | None = None,
                       failure_mode_ids: list[str] | None = None, note: str | None = None,
                       replace_link_id: str | None = None, link_id: str | None = None,
                       baseline: Annotated[dict[str, Any] | None, Field(description=(
                           "With fit: the Bayesian update's baseline: {model_id}, {distribution, params, unit} or "
                           "{b10: {value, low, high}, shape: {low, high}, unit}; left out, the class's model."))] = None,
                       trust: Literal["close", "guide", "start"] | None = None,
                       exclude: list[str] | None = None,
                       prediction: Annotated[dict[str, Any] | None, Field(description=(
                           "A parts-count prediction: {environment? (handbook symbol, e.g. GF; default the "
                           "position's last, else the nearest above), mission_time? (hours), assign? {part number "
                           "or part id: {record_id (a handbook record: list kind library), quality_factor? (MIL-HDBK-217F), "
                           "conditions? and cycles_per_hour? (NSWC-11: the record's covariate inputs)}, {rate_per_million_hours} (the "
                           "user's own rate, e.g. a battery) or {excluded: true} (not electronic: left out)}, left_out? "
                           "[parts-list entry id] (kept on the list, left out of this prediction)}."))]
                       = None, rbd_id: str | None = None, build_rbd: bool | None = None,
                       use_link_id: str | None = None,
                       data: Literal["position", "class", "both"] | None = None,
                       method: Literal["mle", "bayes"] | None = None,
                       prior: Annotated[dict[str, Any] | None, Field(description=(
                           "With fit and method bayes: {kind: class} (the class's pooled history as a power prior, "
                           "weighed by trust), {kind: model, model_id}, {kind: params, distribution, params, unit} "
                           "or {kind: b10, b10: {value, low, high}, shape: {low, high}, unit}, or {kind: library, "
                           "record_id, covariates?, shape?: [low, high]} (a data library record and its covariates)."))] = None,
                       library_record_id: str | None = None,
                       hazard_ratio: Annotated[float | None, Field(gt=0, description=(
                           "With library_record_id, or bind with every covariate fixed: a known hazard ratio for the conditions here (1.5: 1.5 "
                           "times the hazard at every age); saved as a new model with it."))] = None,
                       window: Annotated[dict[str, Any] | None, Field(description=(
                           "With fit (no data/method): {since?, until?} ISO dates, the fitment starts kept."))] = None,
                       covariates: Annotated[dict[str, Any] | None, Field(description=(
                           "With library_record_id: its covariates by key (get kind library_record lists them), "
                           "every one it needs; to fix some and set the rest in an RBD, use bind."))] = None,
                       bind: Annotated[dict[str, Any] | None, Field(description=(
                           "{source: nswc (an NSWC-11 record), library (any other library record), component "
                           "(an NRC/INL component), alt or ph (a saved model), ref, fixed: {input: value} "
                           "(some, all or none), roles?: {input: design|use|environment}}. What isn't fixed is set "
                           "on an RBD block or the diagram's Use and Environment values."))] = None,
                       mission: Annotated[dict[str, Any] | None, Field(description=(
                           "A mission on the position: {name, ref? (your key; the same ref again changes it), "
                           "rbd_id? (a mission's own RBD, to change it), link_id? (a model row of the position or "
                           "an RBD at or below it to fly it on), tree?, clock? operating|calendar, label? ('flight "
                           "hours'), length?, length_unit? (hours, cycles, km, days, weeks, months, years), start? "
                           "('now' | date), calendar? ({linked: true} | {hours_per_day, days_per_week}), "
                           "starting_state? new|today, phases? [{name, duration (length_unit), not_needed?, "
                           "values?, ...}] as change rbd_mission's, adding up to the length}; {rbd_id, refresh: true} gives an "
                           "out-of-date mission's blocks the models in use now."))] = None,
                       ) -> dict[str, Any]:
    """The life models on a position (a functional location, or a position of a product's design): attach a
    saved model, the class's model or a new fit from its history; take one off. The guide's modelling topic
    says how they feed the RCM."""
    from backend import mcp_server
    from backend.maintenance import position_models as pm
    from backend import fitting

    m = m_for(ctx)
    if action == "unlink":
        return run(m.unlink_position_model, link_id)
    reader = _reader(_caller(ctx))
    if mission is not None:
        return position_mission(ctx, m, reader, position_id, mission)
    chosen = sum(bool(x) for x in (model_id, from_class, fit, prediction is not None, rbd_id, build_rbd, use_link_id,
                                   library_record_id, bind))
    if chosen != 1:
        raise ToolError("Give one of model_id (a saved model), from_class true, fit true, prediction, rbd_id, "
                        "build_rbd true, use_link_id or bind.")
    if bind:
        from backend.maintenance import covariate_positions

        return run(covariate_positions.bind, m, _db(), m.org, reader.read_owners, position_id, bind,
                   failure_mode_ids, note or "", replace_link_id, hazard_ratio)
    if use_link_id:
        return run(m.use_position_model, position_id, use_link_id)
    if library_record_id:
        from backend.maintenance import library_models

        return run(library_models.attach, m, _db(), m.org, position_id, library_record_id, failure_mode_ids,
                   note or "", replace_link_id, owners=reader.read_owners, covariates=covariates,
                   hazard_ratio=hazard_ratio)
    if build_rbd:
        return run(pm.build_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, None, replace_link_id,
                   note or "")
    if rbd_id:
        return run(pm.link_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, rbd_id, note or "",
                   replace_link_id)
    if prediction is not None:
        pr = prediction or {}
        return run(pm.predict_position, m, _db(), reader.read_owners, reader.hidden, position_id,
                   pr.get("environment"), pr.get("mission_time"), pr.get("assign"), True, note or "",
                   replace_link_id, None, pr.get("left_out"))
    if fit:
        if _caller(ctx).get("mcp_plan", "pro") != "pro":
            raise mcp_server.Refusal(mcp_server._pro_only_message("analyse.fit"), "pro_only")
        if data or method or prior:
            from backend.maintenance import fit_life

            try:
                return run(fit_life.fit, m, _db(), reader.read_owners, reader.hidden, position_id, data or "position",
                           method or "mle", prior, _d(distribution, "weibull"), failure_mode_ids, exclude or [],
                           _d(trust, "guide"), None, True, None, note or "", replace_link_id)
            except fitting.FitError as err:
                raise ToolError(f"The fit didn't work: {err}") from None
        if baseline or trust:
            return run(pm.bayes_position, m, _db(), reader.read_owners, reader.hidden, position_id, baseline,
                       _d(trust, "guide"), exclude or [], None, True, None, note or "", replace_link_id)
        try:
            return run(pm.fit_position_model, m, _db(), position_id, _d(distribution, "weibull"),
                       failure_mode_ids, _d(scope, "auto"), note or "", replace_link_id, window)
        except fitting.FitError as err:
            raise ToolError(f"The fit didn't work: {err}") from None
    if from_class:
        return run(pm.link_from_class, m, _db(), reader.read_owners, reader.hidden, position_id,
                   failure_mode_ids, note or "", replace_link_id)
    return run(pm.link_saved, m, _db(), reader.read_owners, reader.hidden, position_id,
               _d(model_type, "model"), model_id, failure_mode_ids, note or "", replace_link_id)
