"""RBDs: list / get, and the shapes of a diagram's blocks, edges, costs and settings.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional, Union

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.services import rbd_missions
from backend.services import rbd_graph
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.units import canonical_unit

from backend.mcp.context import _db, _url

from backend.mcp.actions._shared import Param
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# RBDs
# ---------------------------------------------------------------------------

def _rbd_brief(rbd) -> dict:
    g = rbd.graph or {}
    return {
        "id": rbd.id,
        "name": rbd.name,
        "repairable": bool(g.get("repairable")),
        "unit": canonical_unit(g.get("unit")),  # one spelling per known unit (#265)
        "n_blocks": sum(1 for n in g.get("nodes") or [] if n.get("type") not in ("input", "output")),
        "is_sample": samples_service.is_sample(rbd.owner_id),
        "updated_at": rbd.updated_at.isoformat(),
        "url": _url(f"/systems/b/{rbd.id}"),
    }


def _get_rbd(db, uid: str, rbd_id: str):
    rbd = rbds_service.get_rbd(db, rbd_id, _auth._owners(uid))
    if rbd is None:
        raise ToolError("RBD not found.")
    # Its unit as shown (#265: "hours" reads "Hours"); the stored spelling is
    # kept on a save, so saved results stay matched.
    shown = rbds_service.display_graph(rbd.graph)
    return rbd if shown is rbd.graph else rbd.model_copy(update={"graph": shown})


def list_rbds(ctx: Context) -> dict[str, Any]:
    """Saved reliability block diagrams: id, name, repairable or not, unit and block count."""
    user, db = _auth._caller(ctx), _db()
    return {"rbds": [_rbd_brief(r) for r in rbds_service.list_rbds(db, _auth._owners(user["uid"]))]}


def get_rbd(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
) -> dict[str, Any]:
    """A diagram's structure in the compact node form change rbd_create takes (nodes with their models,
    edges, unit), with the blocks still on placeholder models."""
    user, db = _auth._caller(ctx), _db()
    rbd = _get_rbd(db, user["uid"], rbd_id)
    graph = rbd.graph or {}
    out = {**_rbd_brief(rbd), "graph": rbd_graph.compact_graph(graph),
           "placeholders": rbd_graph.placeholder_labels(graph)}
    missions = rbd_missions.missions_of(graph)
    if missions:
        out["missions"] = [{"id": m["id"], "name": m["name"], "phases": len(m["phases"])} for m in missions]
    return out


class OneShotBound(BaseModel):
    """A per-demand block's one-sided lower bound, as get kind rbd reads it back."""
    model_config = ConfigDict(extra="forbid")
    reliability_lower: float = Field(gt=0, le=1)
    confidence: Optional[float] = Field(None, gt=0, lt=1)
    demands: Optional[int] = Field(None, ge=0)
    failures: Optional[int] = Field(None, ge=0)


#: BlockModel's fields by the block shape they belong to (kind), for its check.
_PER_DEMAND_FIELDS = ("reliability", "demands", "demand_rate", "demand_rate_unit", "demands_per", "bound")
_WEAR_FIELDS = ("process", "alpha", "beta", "mu", "sigma", "threshold", "y0", "unit", "level_unit")
_LIFE_FIELDS = ("distribution_id", "base_distribution_id", "params", "mean", "given", "usage_rate", "extras",
                "joint_unit")
_REPAIRABLE_FIELDS = ("repairable_model_id", "repairable_form", "repairable_options")
#: The fields each kind takes (besides kind and placeholder).
_KIND_FIELDS = {
    "per_demand": {*_PER_DEMAND_FIELDS, "saved_model_id"},
    "wear": {*_WEAR_FIELDS, "wear_model_id", "saved_model_id"},
    "degrading": {"stages"},
    "repairable": {*_REPAIRABLE_FIELDS, "params"},
    "bound": {"binding"},
    "subsystem": {"subsystem_rbd_id"},
}
_KIND_WORDS = {"per_demand": "a one-shot (per-demand) block", "wear": "a wear block", "degrading": "a degrading block",
               "repairable": "a repairable-model block", "bound": "a bound covariate block",
               "subsystem": "a standby unit that is a saved RBD"}


class BlockModel(BaseModel):
    # Unknown fields are refused, never dropped: an agent's block is stored as given or not at all.
    model_config = ConfigDict(extra="forbid")
    kind: Optional[Literal["per_demand", "wear", "degrading", "repairable", "bound", "subsystem"]] = Field(None, description=(
        "Leave out for a life (distribution_id + params, mean or saved_model_id). per_demand: a one-shot block "
        "(reliability, demands | demand_rate + demand_rate_unit | demands_per). wear: wear to a limit (process, "
        "alpha + beta or mu + sigma, threshold, y0, unit, level_unit; or wear_model_id). degrading: stages. "
        "repairable: repairable_form + params or repairable_model_id. bound: binding, as get kind rbd reads it. "
        "subsystem (standby units only): subsystem_rbd_id, a saved RBD switched in whole. "
        "guide('rbds')."))
    distribution_id: Optional[str] = Field(None, description=(
        "Inline distribution: weibull, exponential, normal, lognormal, gamma, loglogistic, expo_weibull, "
        "gumbel, logistic. Pair with params. Give this OR saved_model_id. 'mixture' = two (or more) failure "
        "modes in one population, e.g. infant mortality plus wear-out: give base_distribution_id and params "
        "numbered by mode, each mode's weight its share (the weights add to 1), e.g. weibull [alpha1, beta1, "
        "weight1, alpha2, beta2, weight2]."))
    base_distribution_id: Optional[str] = Field(None, description=(
        "distribution_id 'mixture' only: the distribution every mode follows (weibull, lognormal, …)."))
    params: Optional[list[Param]] = Field(None, description=(
        "By SurPyval name: weibull [alpha (scale), beta (shape)], exponential [failure_rate], "
        "normal/lognormal [mu, sigma], gamma [alpha, beta]."))
    mean: Optional[float] = Field(None, gt=0, description=(
        "Instead of params: the model's mean in the diagram's unit — an MTBF for a life, an MTTR for a repair — "
        "with `given` for the shape or spread it leaves open. Turned into SurPyval params (stored as params) "
        "from SurPyval's own mean. exponential, weibull, lognormal, normal, gamma and loglogistic only."))
    given: Optional[dict[str, float]] = Field(None, description=(
        "With mean: weibull {beta}, lognormal {sigma} (the log-spread), normal {sigma}, gamma {alpha}, "
        "loglogistic {beta} (above 1); exponential needs none."))
    saved_model_id: Optional[str] = Field(None, description=(
        "A saved non-repairable model id (list kind models) instead of inline params: a parametric (or proportional-hazards) "
        "model — a saved mixture fit included — not a non-parametric one (Kaplan-Meier etc.), which RBD blocks "
        "don't take."))
    repairable_model_id: Optional[str] = Field(None, description=(
        "Repairable diagrams, component blocks: a saved repairable model id (list kind recurrent) as how the "
        "unit fails between replacements: Crow-AMSAA, Duane, Cox-Lewis, HPP, ARA, ARI, G1 or generalised "
        "renewal. Not a proportional-intensity model. Pair with the node's replacement rule; guide('rbds')."))
    repairable_form: Optional[Literal["crow_amsaa", "duane", "cox_lewis", "hpp", "ara", "ari", "g1", "grp_i",
                                      "grp_ii"]] = Field(None, description=(
        "Or a repairable model typed in: its form, with params by SurPyval name — crow_amsaa [alpha, beta], "
        "duane [alpha, b], cox_lewis [alpha, beta], hpp [lambda], ara [rho, alpha, beta], g1/grp_i/grp_ii "
        "[q, alpha, beta] (Weibull life), ari [rho, alpha, beta] (Crow-AMSAA baseline)."))
    repairable_options: Optional[dict[str, Union[int, str]]] = Field(None, description=(
        "repairable_form ara/ari: {m: repairs remembered (or 'all')}; ari: {baseline: crow_amsaa | duane | "
        "cox_lewis}."))
    usage_rate: Optional[float] = Field(None, ge=0, description=(
        "With a saved two_clock model: <second clock> per <first clock unit> (starts per hour, say)."))
    wear_model_id: Optional[str] = Field(None, description=(
        "A saved wear-process model id (list kind models, model_type degradation): the block wears to its limit; "
        "analyse rbd current_state {level} starts it from measured wear."))
    placeholder: bool = Field(False, description="True ONLY for a guessed starting-point value the user must replace.")
    joint_unit: Optional["JointUnit"] = Field(None, description=(
        "With a saved condition-based (joint) model: the unit this block is (non-repairable diagrams)."))
    stages: Optional[list["DegradingStage"]] = Field(None, min_length=1, max_length=6, description=(
        "Instead of one life, component blocks: a degrading block's stages in order, each {capacity, model} — its "
        "output in that stage and how long it stays there (a pump: 100 then 50). It fails when the last ends; the "
        "production availability counts each stage at its capacity. No other fields with it (kind degrading "
        "optional)."))
    extras: Optional[dict[str, float]] = Field(None, description=(
        "A fitted life's extras, as get kind rbd reads them back: gamma (offset), p (limited failure population), "
        "f0 (zero-inflated), hr."))
    # kind per_demand: a one-shot block.
    reliability: Optional[float] = Field(None, gt=0, le=1, description=(
        "kind per_demand: the chance it works on each demand (0.9995)."))
    demands: Optional[int] = Field(None, ge=0, description=(
        "kind per_demand (or a saved per-demand fit): demands over the mission (default 1)."))
    demand_rate: Optional[float] = Field(None, ge=0, description=(
        "kind per_demand: demands per demand_rate_unit through time (40 per Days), instead of demands."))
    demand_rate_unit: Optional[str] = Field(None, description="With demand_rate: its unit (default the diagram's).")
    demands_per: Optional[str] = Field(None, description=(
        "kind per_demand: called on once per what a mission phase counts (Landings, Starts, Cycles)."))
    bound: Optional[OneShotBound] = Field(None, description=(
        "kind per_demand: its 90% one-sided lower bound {reliability_lower, confidence, demands, failures}, as "
        "get kind rbd reads it back."))
    # kind wear: a wear process to a limit.
    process: Optional[Literal["gamma", "wiener"]] = Field(None, description=(
        "kind wear: gamma (alpha shape per time unit, beta rate per wear unit) or wiener (mu drift, sigma)."))
    alpha: Optional[float] = Field(None, gt=0, description="kind wear, process gamma: shape per unit of time.")
    beta: Optional[float] = Field(None, gt=0, description="kind wear, process gamma: rate per unit of wear.")
    mu: Optional[float] = Field(None, description="kind wear, process wiener: drift per unit of time.")
    sigma: Optional[float] = Field(None, gt=0, description="kind wear, process wiener: spread.")
    threshold: Optional[float] = Field(None, description="kind wear: the wear limit at which it fails.")
    y0: Optional[float] = Field(None, description="kind wear: the wear when new (default 0).")
    unit: Optional[str] = Field(None, description="kind wear: the unit of time (or use) its rates are per.")
    level_unit: Optional[str] = Field(None, description="kind wear: the unit wear is measured in (mm).")
    # kind bound: a covariate model with covariates left open at its position.
    binding: Optional[dict[str, Any]] = Field(None, description=(
        "kind bound: {source, ref, fixed, roles}, as get kind rbd reads it back."))
    subsystem_rbd_id: Optional[str] = Field(None, description="kind subsystem: the saved RBD that is the unit.")

    @model_validator(mode="after")
    def _one_shape(self):
        """One block shape, with the fields it needs and none of another's: refused in words
        (which fields, what to add), never stored half-read."""
        given = {k for k in self.model_fields_set if getattr(self, k) is not None and k not in ("kind", "placeholder")}
        kind = self.kind
        if kind is None:  # the shape some fields already say
            if self.stages is not None:
                kind = "degrading"
            elif given & set(_REPAIRABLE_FIELDS):
                kind = "repairable"
            elif self.wear_model_id:
                kind = "wear"
        if kind is None:
            stray = sorted(given & {*_WEAR_FIELDS, "binding", "reliability", "bound"})
            if not self.saved_model_id:
                stray = sorted(given & {*_WEAR_FIELDS, *_PER_DEMAND_FIELDS, "binding"})
            if stray:
                hint = ("kind: wear" if given & set(_WEAR_FIELDS)
                        else "kind: bound" if "binding" in given else "kind: per_demand")
                raise ValueError(f"{', '.join(stray)} belong to another block shape: add {hint} (guide('rbds')).")
            return self
        takes = _KIND_FIELDS[kind]
        stray = sorted(given - takes)
        if stray:
            raise ValueError(f"{_KIND_WORDS[kind]} doesn't take {', '.join(stray)} (it takes "
                             f"{', '.join(sorted(takes))}; guide('rbds')).")
        missing = None
        if kind == "per_demand" and self.reliability is None and not self.saved_model_id:
            missing = "reliability (the chance it works per demand) or saved_model_id (a per-demand fit)"
        elif kind == "wear" and not (self.wear_model_id or self.saved_model_id):
            need = ["alpha", "beta"] if (self.process or "gamma") == "gamma" else ["mu", "sigma"]
            lack = [k for k in (*need, "threshold") if getattr(self, k) is None]
            if lack:
                missing = f"{', '.join(lack)} (or wear_model_id, a saved wear-process model)"
        elif kind == "degrading" and not self.stages:
            missing = "stages, each {capacity, model}"
        elif kind == "repairable" and not self.repairable_model_id and not (self.repairable_form and self.params):
            missing = "repairable_form + params, or repairable_model_id"
        elif kind == "bound" and not self.binding:
            missing = "binding"
        elif kind == "subsystem" and not self.subsystem_rbd_id:
            missing = "subsystem_rbd_id"
        if missing:
            raise ValueError(f"{_KIND_WORDS[kind]} needs {missing} (guide('rbds')).")
        return self


class DegradingStage(BaseModel):
    """One stage of a degrading block: its capacity, and the life it spends in that stage."""
    capacity: float = Field(gt=0, description="Its output (capacity) while in this stage.")
    model: BlockModel = Field(description="How long it stays in this stage: params, mean or saved_model_id.")


class JointUnit(BaseModel):
    """One unit of a joint model: a running unit's id, or its values."""
    id: Optional[str] = Field(None, description="A running unit of the model (list kind models, model_type joint).")
    age: Optional[float] = Field(None, ge=0, description="Or: its age now, since new.")
    readings: Optional[list[list[float]]] = Field(None, max_length=2000, description="Its readings, [[age, value]].")
    covariates: Optional[dict[str, float]] = Field(None, description="Its covariates, {name: value}.")


BlockModel.model_rebuild()
DegradingStage.model_rebuild()


class SchedulePhase(BaseModel):
    t: float = Field(ge=0, description="When this phase starts (diagram time unit); the first is 0.")
    value: Union[float, str] = Field(description="The covariate's value (a categorical covariate's level) from t on.")


class CovariateSchedule(BaseModel):
    """One covariate's path over the diagram's time (#52)."""
    model_config = ConfigDict(extra="forbid")
    expression: Optional[str] = Field(None, max_length=400, description=(
        "Numeric covariate: its value as an expression in t (diagram time), changing in STEPS — t only through "
        "floor/ceil/'//' or a comparison. E.g. phases '60 if t < 1000 else (90 if t < 3000 else 75)', duty cycle "
        "'90 if t % 24 < 8 else 30', stepped ramp '60 + 5 * floor(t / 500)', geometric "
        "'60 * 1.1 ** floor(t / 1000)'. Names t, pi, e; functions sin cos tan exp log log2 sqrt floor ceil abs "
        "min max. Give this OR table."))
    table: Optional[list[SchedulePhase]] = Field(None, max_length=50, description=(
        "Phases instead: the value from each t on (first t = 0). Required for a categorical covariate."))
    period: Optional[float] = Field(None, gt=0, description="With table: repeat the phases every period.")


class CostRange(BaseModel):
    min: float = Field(ge=0)
    max: float = Field(ge=0)


Cost = Union[float, CostRange]


class BlockCosts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repair: Optional[Cost] = Field(None, description="Per failure (labour); a number or {min, max} drawn uniformly.")
    replace: Optional[Cost] = Field(None, description="Per failure (parts); a number or {min, max}.")
    downtime: Optional[float] = Field(None, ge=0, description="Per unit time THIS block is down.")
    acquisition: Optional[float] = Field(None, ge=0, description=(
        "Purchase price, once. analyse rbd_cheapest_design copies the blocks that have one."))


class PreventiveRestoration(BaseModel):
    """What a fixed-interval task leaves the unit as (Kijima virtual age)."""
    model_config = ConfigDict(extra="forbid")
    model: Literal["as_new", "kijima1", "kijima2"] = Field(description=(
        "as_new = renewed; kijima1 = each task removes part of the age gained since the last one; kijima2 = "
        "part of the whole age."))
    q: Optional[float] = Field(None, ge=0, le=1, description=(
        "kijima1/kijima2: the share of the age left after a task (0 = as new, 1 = as before)."))


#: A task's unit (#365), on Preventive and ProofTest.
_BASIS_DESCRIPTION = (
    "What the task's times (interval, opportunity, offset, full_test) count: calendar (default, the diagram's "
    "clock) or operating = the block's running hours, put onto the clock through its duty (blank duty = runs "
    "all the time). Interval answers come back in this unit.")


class Preventive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy: Literal["age", "block", "condition"] = Field("age", description=(
        "age = replaced at this age (a failure restarts the clock); block = at every multiple of the interval; "
        "condition = inspected every interval (in no time) and replaced when its chance of failing before the "
        "next inspection exceeds threshold."))
    interval: Optional[float] = Field(None, gt=0, description=(
        "Replacement interval (age/block) or inspection interval (condition), in basis's unit."))
    basis: Optional[Literal["calendar", "operating"]] = Field(None, description=_BASIS_DESCRIPTION)
    operating_interval: Optional[float] = Field(None, gt=0, description=(
        "Older form of interval with basis operating; prefer those."))
    duration: Optional[float] = Field(None, ge=0, description="Time off-line per replacement; 0/omit = instant.")
    cost: Optional[Cost] = Field(None, description="Per replacement.")
    threshold: Optional[float] = Field(None, ge=0, le=1, description=(
        "condition only (required): the probability of failing before the next inspection above which it's "
        "replaced, e.g. 0.05."))
    inspection_cost: Optional[Cost] = Field(None, description="condition only: per condition inspection.")
    opportunity: Optional[float] = Field(None, ge=0, description=(
        "age only, with maintenance_group: renewed early at a stop of its group once at least this old "
        "(0 to interval)."))
    restoration: Optional[PreventiveRestoration] = Field(None, description=(
        "age or block: what each task leaves the unit as when it isn't renewed; omit = as good as new."))
    replace_every: Optional[int] = Field(None, ge=1, description=(
        "With restoration: every this many tasks is a full replacement (as new) instead."))
    replacement_cost: Optional[float] = Field(None, ge=0, description=(
        "With replace_every: the cost of each full replacement; omit = 0."))


class ProofTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interval: float = Field(gt=0, description="Proof-test interval, in basis's unit.")
    basis: Optional[Literal["calendar", "operating"]] = Field(None, description=_BASIS_DESCRIPTION)
    duration: Optional[float] = Field(None, ge=0, description="Time off-line per test; 0/omit = instant (exact "
                                                              "values need instant tests and instant repair).")
    cost: Optional[Cost] = Field(None, description="Per test.")
    offset: Optional[float] = Field(None, ge=0, description=(
        "Time of the first test, 0 to < interval: stagger redundant channels' tests (e.g. interval/2)."))
    coverage: Optional[float] = Field(None, ge=0, le=1, description=(
        "Proof-test coverage: the fraction of failures a test finds (default 1). Below 1 needs full_test."))
    full_test: Optional[float] = Field(None, gt=0, description=(
        "With coverage < 1: the interval of the full test that finds every failure (a whole multiple of interval)."))


class CapacityLevel(BaseModel):
    """One level a block works at (#122)."""
    model_config = ConfigDict(extra="forbid")
    value: float = Field(gt=0, description="The throughput at this level, in the diagram's capacity unit.")
    probability: float = Field(gt=0, le=1, description="The share of its working time at this level.")


#: A block's capacity: one throughput, or levels with probabilities (#122).
_CAPACITY_DESCRIPTION = (
    "Component or standby block: its throughput while it works (e.g. 250 for a 250 kW inverter), for the "
    "production availability analyse rbd reports; or, for a block that works at several levels, a list of "
    "{value, probability} adding up to 1 (e.g. a pump at full rate 80% of its up time and half rate 20%). A "
    "series chain carries the least of its blocks' capacities, a parallel group their sum; a block without one "
    "limits nothing. Set the demand with change rbd_create production (or change rbd_edit set production).")


class Production(BaseModel):
    """The diagram's demand for the production availability (#122)."""
    model_config = ConfigDict(extra="forbid")
    demand: Optional[float] = Field(None, ge=0, description=(
        "What the system is asked to deliver, in the blocks' capacity unit; 0 clears it."))
    unit: Optional[str] = Field(None, max_length=20, description="The capacity unit, e.g. 'kW' or 'm3/h'.")
    period: Optional[float] = Field(None, ge=0, description=(
        "Repairable: the time (diagram unit) production is counted over from new, e.g. 8760 h for a year — "
        "analyse rbd then gives the output lost over it. Non-repairable: the time the capacity is read at. 0 "
        "clears it."))


class MaintenanceGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    setup_cost: Optional[float] = Field(None, ge=0, description="Charged once per group stop (shared mobilisation).")
    system_down: Optional[bool] = Field(None, description="Every system outage is also a stop of the group.")


class AvailabilityContractTerms(BaseModel):
    """An availability contract (gap 4.6): analyse rbd prices it on each simulated period."""
    model_config = ConfigDict(extra="forbid")
    target: Optional[float] = Field(None, ge=0, le=100, description="Contracted availability in % (e.g. 95); 0 "
                                    "clears the contract.")
    penalty_per_point: Optional[float] = Field(None, ge=0, description="Charged per percentage point short in a "
                                               "period.")
    bonus_per_point: Optional[float] = Field(None, ge=0, description="Paid per point over (optional).")
    cap: Optional[float] = Field(None, ge=0, description="Most one period can charge or pay (optional).")
    period: Optional[float] = Field(None, ge=0, description="Period length (diagram unit); default the simulated "
                                    "window.")


class DiagramCosts(BaseModel):
    """A repairable diagram's own costs (#99, #219); 0 clears a field."""
    model_config = ConfigDict(extra="forbid")
    downtime_rate: Optional[float] = Field(None, ge=0, description=(
        "Cost per unit time (diagram unit) the WHOLE system is down: lost production. analyse "
        "rbd_cheapest_design weighs extra copies against it (without it, copies only add cost)."))
    horizon: Optional[float] = Field(None, ge=0, description=(
        "How long the system is owned (diagram unit), for the total cost of ownership; e.g. 87600 h = 10 years. "
        "analyse rbd_cheapest_design prices over it (its own horizon argument overrides it)."))
    discount_rate: Optional[float] = Field(None, ge=0, le=100, description=(
        "Percent a year, e.g. 7 for 7% (not 0.07): the total cost of ownership is then a present value. Needs a "
        "calendar time unit (hours … years)."))
    downtime_threshold: Optional[float] = Field(None, ge=0, description=(
        "Downtime (diagram unit) per simulated window: analyse rbd's downtime_risk gives the chance it is "
        "exceeded."))
    contract: Optional[AvailabilityContractTerms] = Field(None, description=(
        "Availability contract terms; analyse rbd's contract gives the chance a period meets the target and the "
        "expected penalty, counting hours up, and with capacities the chance on output (contract.output)."))


class RepairQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["perfect", "kijima1", "kijima2"] = Field(description=(
        "perfect = every repair leaves it as good as new (the default); kijima1 / kijima2 = imperfect repair by "
        "Kijima's virtual age: a repair takes the age a unit gained since its last repair (I) or its whole age "
        "(II) down to q times it."))
    q: Optional[float] = Field(None, ge=0, le=1, description=(
        "kijima1/kijima2: the restoration factor, 0 as good as new to 1 as bad as old (minimal repair)."))
    replace_after: Optional[int] = Field(None, ge=1, le=1000, description=(
        "kijima1/kijima2 with q > 0: replace the unit, as new, at its N-th failure since it was renewed (its "
        "repair cost is charged at every failure, its replacement cost at the replacement)."))


class Replacement(BaseModel):
    """When a block on a repairable model is replaced with a new one (#367)."""
    model_config = ConfigDict(extra="forbid")
    rule: Literal["none", "age", "repairs"] = Field(description=(
        "age = replaced at an age; repairs = replaced at the next failure after this many repairs; none = never "
        "(allowed only when the model never wears out: HPP, or a non-rising shape or trend)."))
    age: Optional[float] = Field(None, gt=0, description="rule age: the age it's replaced at (diagram unit).")
    repairs: Optional[int] = Field(None, ge=0, le=999, description=(
        "rule repairs: repairs before it's replaced (0 = replaced at every failure)."))
    duration: Optional[float] = Field(None, ge=0, description="rule age: how long a planned replacement takes.")
    cost: Optional[float] = Field(None, ge=0, description=(
        "rule age: what a planned replacement costs (default: the block's replacement cost)."))


class RbdNode(BaseModel):
    id: str = Field(description="Unique node id. The diagram needs exactly one 'input' and one 'output' node.")
    type: Literal["input", "output", "component", "series", "parallel", "knode", "standby", "subsystem"] = Field(
        description="component = one block; series/parallel = n identical blocks sharing one model; knode = "
                    "k-of-n voting gate (n = required, k = branches feeding it); standby = spare(s) idle until "
                    "the running unit fails (repairable: identical units, each repaired after it fails); "
                    "subsystem = embed a saved RBD. Repairable diagrams take component, standby and knode (a vote "
                    "can sit anywhere, e.g. two 2-of-3 stages in series).")
    label: Optional[str] = None
    model: Optional[BlockModel] = Field(None, description="Non-repairable model (component, series, parallel, standby).")
    repair: Optional[BlockModel] = Field(None, description="Repairable diagrams only: time-to-repair distribution "
                                                           "(component, standby).")
    n: Optional[int] = Field(None, description="series/parallel: number of identical units; knode: number REQUIRED to work.")
    k: Optional[int] = Field(None, description=(
        "knode: number of branches feeding the gate. standby: number of units RUNNING (default 1), e.g. k=2 with "
        "spares=1 for a 2-of-3 duty/standby train. Any k with exponential lives; guide('rbds') for the rest."))
    spares: Optional[int] = Field(None, description="standby: number of spares.")
    cold: Optional[bool] = Field(None, description="standby: true = cold (spares don't age while idle).")
    dormancy: Optional[float] = Field(None, ge=0, le=1, description=(
        "standby: how fast an idle spare ages relative to a running one — 0 cold, 1 hot, "
        "in between warm (e.g. 0.2 for a spare kept warm and pressurised). Overrides `cold`."))
    startProb: Optional[float] = Field(None, ge=0, le=1, description="standby: chance a spare starts (default 1).")
    standbyModel: Optional[BlockModel] = Field(None, description="standby: every spare's own model.")
    runningModels: Optional[list[Optional[BlockModel]]] = Field(None, description=(
        "standby: running units' own models in order, null = the block's model."))
    spareModels: Optional[list[Optional[BlockModel]]] = Field(None, description=(
        "standby: spares' own models in switch-in order, null = standbyModel/model."))
    simulate: Optional[bool] = Field(None, description=(
        "standby with no exact reliability: simulate it (Pro) instead of refusing."))
    subsystem_rbd_id: Optional[str] = Field(None, description="subsystem: the saved RBD id to embed.")
    # Repairable diagrams: a block's costs and maintenance (#99, #100, #156, #157).
    instant_repair: Optional[bool] = Field(None, description="Repairable component: repaired in zero time (still "
                                                             "fails and costs, never down); no repair model needed.")
    costs: Optional[BlockCosts] = Field(None, description="Repairable component or standby group: its costs.")
    preventive: Optional[Preventive] = Field(None, description=(
        "Repairable component: scheduled (age/block) or condition-based replacement. Not with inspection."))
    inspection: Optional[ProofTest] = Field(None, description=(
        "Repairable component: its failures are HIDDEN until a proof test finds them (any non-repairable model). "
        "Not with preventive."))
    maintenance_group: Optional[str] = Field(None, description=(
        "Repairable component: a maintenance group name — members share the group's set-up cost (change rbd_create/"
        "set maintenance_groups) and, with preventive.opportunity, are renewed early at its stops."))
    crew_priority: Optional[float] = Field(None, description=(
        "Repairable component or standby group: place in the repair-crew queue, higher first (default 0)."))
    repair_one_at_a_time: Optional[bool] = Field(None, description=(
        "Repairable standby group: one repairer of its own, so its failed units are repaired one at a time "
        "(otherwise each failed unit is a job for the diagram's repair crews). No costs on such a group."))
    duty: Optional[float] = Field(None, gt=0, le=1, description=(
        "Repairable component: the share of the time it runs; its model is then a life in operating time."))
    start_chance: Optional[float] = Field(None, ge=0, le=1, description=(
        "Repairable component: chance it starts when the window starts (e.g. 0.98); counted once, at t=0."))
    repair_quality: Optional[RepairQuality] = Field(None, description=(
        "Repairable component: how good each repair is — imperfect repair (Kijima I/II with q) and replacement "
        "at the N-th failure. Such a block has no exact long-run figures: analyse rbd simulates them (and "
        "says why). Not on standby groups, blocks replaced on condition or common-cause members' exact figures. Not "
        "yet with a mixture (two-failure-mode) life: that can't be simulated quickly, so it's refused."))
    replacement: Optional[Replacement] = Field(None, description=(
        "Repairable component on a repairable model (model.repairable_model_id or repairable_form): when it's "
        "replaced with a new one. Required unless the model never wears out; guide('rbds')."))
    capacity: Optional[Union[float, list[CapacityLevel]]] = Field(None, description=_CAPACITY_DESCRIPTION)
    state: Optional[Literal["working", "failed"]] = Field(None, description=(
        "Pin the block: working = never fails (structure such as a frame or base; needs no model), failed."))
    covariate_schedules: Optional[dict[str, CovariateSchedule]] = Field(None, description=(
        "Non-repairable component/series/parallel block on a saved covariate (regression) model: covariates "
        "that change over time, by name, e.g. {\"load_pct\": {\"expression\": \"90 if t % 24 < 8 else 30\"}}. "
        "The block's reliability follows the model along that path (values clipped to the model's fitted "
        "range, with a warning); covariates left out stay at their defaults."))


class RbdEdge(BaseModel):
    source: str
    target: str


class MissionPhase(BaseModel):
    """One phase of a phased mission (#160), in order."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, description="The phase's name, e.g. 'Take-off' (distinct).")
    duration: float = Field(ge=0, description="How long it lasts (diagram unit).")
    not_needed: Optional[list[str]] = Field(None, description=(
        "Block ids this phase doesn't need (they still age and can fail, and stay failed for later phases)."))
    standby: Optional[list[str]] = Field(None, description=(
        "Block ids on standby in this phase, in the order they're called on: idle until the phase needs "
        "them (a block they back up fails), then running to the phase's end."))
    guaranteed: Optional[list[str]] = Field(None, description=(
        "Block ids guaranteed working in this phase: they run and age but can't fail in it (a block that never "
        "fails at all: its node's state working)."))
    dormancy: Optional[dict[str, float]] = Field(None, description=(
        "standby block id -> how fast it ages while idle, 0 (cold, default) to 1 (hot)."))
    start_probability: Optional[dict[str, float]] = Field(None, description=(
        "standby block id -> the chance it starts when called on, 0 to 1 (default 1); one that fails "
        "to start has failed for the rest of the mission."))
    models: Optional[dict[str, dict[str, Any]]] = Field(None, description=(
        "block id -> its life model in this phase, {distribution_id, params: [{name, value}]} as a "
        "block's model; it runs on it through the phase, its age carried in and out."))
    votes: Optional[dict[str, int]] = Field(None, description=(
        "knode id -> working inputs it needs in this phase (instead of its n), e.g. both engines at take-off."))
    usage: Optional[dict[str, float]] = Field(None, description=(
        "unit -> amount this phase uses besides its time, e.g. {'Landings': 50} or {'Starts': 84} (duration may "
        "be 0): blocks whose model is in that unit wear by it here, a two-clock block by its hours plus k x its "
        "second clock's count here, other blocks by the duration. No block needs a usage_rate when the phases "
        "count its measure."))
    demands: Optional[dict[str, int]] = Field(None, description=(
        "one-shot block id -> how many times it is called on in this phase (instead of its own count)."))
    usage_rates: Optional[dict[str, float]] = Field(None, description=(
        "Older form; prefer usage. two-clock block id -> its second clock per diagram unit in this phase. A "
        "phase's usage count of the second clock ({'Starts': 84}) wins over it."))
    values: Optional[dict[str, Union[float, str, dict[str, Any]]]] = Field(None, description=(
        "Use / Environment covariate name -> its value in this phase, set once for every block it feeds "
        "(analyse rbd_mission lists them); or a schedule over the phase, t from the phase's start: "
        "{expression: '100 if t % 24 < 16 else 40'} or {table: [{t, value}], period?}."))
    block_values: Optional[dict[str, dict[str, Union[float, str, dict[str, Any]]]]] = Field(None, description=(
        "block id -> {input key: value or schedule}: one block's own values in this phase, over values."))


class NetworkTerminals(BaseModel):
    """An undirected network's terminals (#160): two, several or all."""
    model_config = ConfigDict(extra="forbid")
    source: str = Field("input", description="First terminal: a node id (default the input node).")
    target: str = Field("output", description="Second terminal: a node id (default the output node).")
    terminals: Optional[Union[Literal["all"], list[str]]] = Field(None, description=(
        "More than two points that must ALL stay connected, in place of source and target: node ids, or 'all' for "
        "every junction (a knode with n 1: a point that never fails) and the input and output where wired in."))


class StageComponent(BaseModel):
    label: str
    distribution: Optional[str] = Field(None, description="Inline distribution id (see params). Give this OR model_id.")
    params: Optional[list[Param]] = None
    model_id: Optional[str] = Field(None, description="A saved plain non-repairable model id instead of inline params.")
    repair_distribution: Optional[str] = Field(None, description="Repairable RBDs only: time-to-repair distribution id.")
    repair_params: Optional[list[Param]] = None
    placeholder: bool = Field(False, description="True ONLY for guessed starting-point values.")
    # As a graph-form node (and change rbd_edit update_node) takes them (#265).
    costs: Optional[BlockCosts] = Field(None, description="Repairable RBDs only: the block's costs.")
    preventive: Optional[Preventive] = Field(None, description=(
        "Repairable RBDs only: scheduled (age/block) or condition-based replacement. Not with inspection."))
    inspection: Optional[ProofTest] = Field(None, description=(
        "Repairable RBDs only: failures HIDDEN until a proof test finds them (e.g. a safety function's "
        "channels). Not with preventive."))


#: A stage component's block settings, copied onto its node as given.
_STAGE_BLOCK_KEYS = ("costs", "preventive", "inspection")


class Stage(BaseModel):
    label: Optional[str] = None
    components: list[StageComponent] = Field(min_length=1, description="Components in PARALLEL within this stage.")
    k_of_n: Optional[int] = Field(None, description="Components required (k of n), 1 to the stage's component "
                                                     "count. Omit or 1 = any one suffices; = component count = all "
                                                     "required.")
    common_cause_beta: Optional[float] = Field(None, description="Stages with 2+ components: beta-factor "
                                                                  "common-cause coupling for this stage's redundant "
                                                                  "components, 0 ≤ beta < 1 (typically 0.01–0.2). "
                                                                  "Repairable diagrams follow it over time where "
                                                                  "the members' lives are exponential.")
    common_cause_basis: Optional[Literal["rate", "probability"]] = Field(None, description=(
        "With common_cause_beta: what beta is a fraction of. 'rate' (default) splits each member's failure rate "
        "and holds over the whole life; 'probability' is the PRA basic-event split, only for small failure "
        "probabilities (a short mission or proof-test interval) — over a lifetime it overstates the group's "
        "reliability and analyse rbd gives no MTTF."))
