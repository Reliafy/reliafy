"""Life models on positions (the Explorer's Modelling tab), missions, and the
forecasts for a position class.
"""

from __future__ import annotations

from fastapi import Body, Depends, Request
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- life models on positions (the Explorer's Modelling tab, position_models.py) ----------

def _fit_failed(err) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": f"The fit didn't work: {client_message(err)}"})


def _within_ids(m: Maintenance, within: str, ids: list[str] | None) -> list[str]:
    """The positions of one asset (a position, or a place), cut to ``ids`` when given. Never
    empty: a list naming no position keeps every reader's "only these" meaning nothing."""
    inside = m.positions_inside(within)
    out = sorted(inside if ids is None else inside.intersection(ids))
    return out or ["-"]


@router.get("/position-models")
def position_models(position_ids: str | None = None, within: str | None = None, model_id: str | None = None,
                    session=Depends(get_session),
                    ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every model attached to a position in use (position_ids: only these, comma-separated; within: only
    one asset's positions, a position or a place; model_id: only the links to this saved model, which is
    all a model's own page asks, and quick where describing every link takes seconds), each with its
    model's kind, headline numbers with bounds, data counts and a one-word quality, and what uses it (RCM
    decisions linking it as evidence, RBD blocks)."""
    from backend.maintenance import position_models as pm

    ids = [x for x in (position_ids or "").split(",") if x] or None
    if within:
        try:
            ids = _within_ids(m, within, ids)
        except NotFound:
            return JSONResponse(status_code=404, content={"detail": "That asset wasn't found."})
    # class_models: the classes with a fitted model, so a position of one with no model of its own
    # can say so (From the class…), and whether the class has failed again since its fit.
    def links():
        out = m.all_position_models(ids)
        return [x for x in out if x.get("model_id") == model_id] if model_id else out

    return _run(lambda: {"links": pm.describe(m, session, ctx.read_owners, ctx.hidden, links()),
                         "class_models": m.class_models()})


@router.get("/positions/{position_id}/model-uses")
def position_model_uses(position_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Where the saved models sit on positions, seen from this one: the top of its tree (a product or an
    asset) and each link's model, position and tree, ``here`` when in the same tree. The Assign list
    shows this tree's models first and says where each other one is used."""
    from backend.maintenance import position_models as pm

    return _run(pm.model_uses, m, position_id)


@router.get("/position-missions")
def position_missions(position_ids: str | None = None, within: str | None = None, session=Depends(get_session),
                      ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The missions on each position: for every RBD linked to a position (position_ids: only these,
    comma-separated), its missions with their phases, length and last result (rbd_missions.py);
    has_model: the positions whose model in use can be a mission's one block.
    A position has its own RBDs' missions; nothing comes from the position above it."""
    from backend.services import rbd_missions

    from backend.maintenance import position_models as pm

    ids = [x for x in (position_ids or "").split(",") if x] or None
    if within:
        try:
            ids = _within_ids(m, within, ids)
        except NotFound:
            return JSONResponse(status_code=404, content={"detail": "That asset wasn't found."})

    def read():
        rows = m.all_position_models(ids)
        has = pm.blockable_positions(m, session, ctx.read_owners, ctx.hidden, rows)
        # other_model: positions with a model in use that can't be a block (a condition-and-life
        # model, say), so the tab can say why there's no Add a mission there.
        other = sorted({x["position_id"] for x in rows if x.get("in_use") and x.get("model_type") != "rbd"} - set(has))
        return {"links": rbd_missions.position_missions(m, session, ctx.read_owners, ctx.hidden, ids),
                "has_model": has, "other_model": other,
                "flyable": pm.flyable_links(m, session, ctx.read_owners, ctx.hidden, rows)}

    # has_model: positions whose model in use a mission's one-block RBD can take (a leaf's Add a mission);
    # flyable: the model rows a mission can be flown on (every life and covariate model, in use or not).
    return _run(read)


@router.get("/positions/{position_id}/mission-measures")
def position_mission_measures(position_id: str, link_id: str | None = None, tree: bool = False,
                              session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                              m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The measures besides time (landings, starts) a new mission's phases would count, for the New
    mission form to ask for with its length: link_id and tree as the create call takes them.
    {measures: [as written], as_today, built}. ``as_today``: a design whose built items count their use, so the
    form starts it as today; ``built``: the serials of the items built from it, which each get the mission. Agents give the counts on the phases themselves (models.link's mission phases, each
    phase's usage)."""
    from backend.maintenance import item_readings
    from backend.maintenance import position_models as pm

    return _run(lambda: {**pm.mission_measures(m, session, ctx.read_owners, ctx.hidden, position_id, link_id, tree),
                         "as_today": item_readings.counted(m, position_id),
                         "built": item_readings.built_serials(m, position_id)})


@router.post("/positions/{position_id}/missions")
def add_position_mission(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                         ctx: AccessCtx = Depends(get_access),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A new mission on a position with an RBD of its own (one RBD per mission): built from the
    positions inside (placeholders flagged), or a copy of the position's non-repairable RBD where
    it has nothing inside; saved as "<position> — <mission>". name: the mission's (default
    "Mission N"); link_id: one of its model rows to fly it on (Add a mission on a model's row: an RBD,
    or any life or covariate model, in use or not). Its phases (or, on a life model with no
    covariates, its length and starting age) are then set through /api/rbds/{rbd id}/missions/mission.
    The Missions tab's form: link_id may be an RBD on a position inside this one; tree: true builds
    it from the positions inside (in series where nothing says what's redundant); setup: {start,
    calendar, from} (rbd_missions.parse_setup); length: {value, unit (hours, days, months, years)},
    its one first phase, through the calendar; counts: {measure: amount} ({"Landings": 50}), what that
    phase counts besides time."""
    from backend.maintenance import position_models as pm
    from backend.services import billing as billing_service

    # A new RBD counts toward the Free plan's cap, as one saved in the builder does.
    if ctx.is_personal and not billing_service.is_admin_user(ctx.user) \
            and billing_service.would_exceed_cap(session, ctx.uid, "rbds"):
        return JSONResponse(status_code=402, content={
            "detail": billing_service.cap_message(session, ctx.uid, "rbds"), "code": "cap", "upgrade": True})
    name = body.get("name") if isinstance(body, dict) else None
    # link_id: the position's model row to fly it on (an RBD copied, or its model in use as one block).
    link_id = body.get("link_id") if isinstance(body, dict) and isinstance(body.get("link_id"), str) else None
    body = body if isinstance(body, dict) else {}
    setup = body.get("setup") if isinstance(body.get("setup"), dict) else None
    length = body.get("length") if isinstance(body.get("length"), dict) else None
    counts = body.get("counts") if isinstance(body.get("counts"), dict) else None
    return _run(pm.build_mission_rbd, m, session, ctx.read_owners, ctx.hidden, position_id, ctx.write_owner, name,
                link_id, body.get("tree") is True, setup, length, None, counts)


@router.post("/positions/{position_id}/missions/{rbd_id}/refresh")
def refresh_position_mission(position_id: str, rbd_id: str, session=Depends(get_session),
                             ctx: AccessCtx = Depends(get_access),
                             m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Refresh a mission built from a position's tree or model in use after a position's model in use
    changed: each such block takes the model in use now, keeping the mission's wiring, phases and
    setup (position_models.refresh_mission_rbd). The MCP twin: models.link with mission {rbd_id,
    refresh: true}."""
    from backend.maintenance import position_models as pm

    return _run(pm.refresh_mission_rbd, m, session, ctx.read_owners, ctx.hidden, position_id, rbd_id, ctx.write_owner)


@router.post("/rbd-tree-plan")
def rbd_tree_plan(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A saved RBD's maintenance plan as its position's tasks give it (rbd_tree_plan.py): rbd_id, and
    graph (the diagram as it stands in the builder; default the saved one). For each block standing
    for a position inside the one the RBD is linked to: the position's tasks, the one modelled (its
    kind, interval in the diagram's unit, time off-line, cost, package), what's blank and why, and a
    missing repair time. Reads only: the tasks are edited on the Explorer's Maintenance tab."""
    from backend.maintenance import rbd_tree_plan as tp
    from backend.maintenance.position_models import fetcher

    def run():
        doc = fetcher(session, ctx.read_owners, ctx.hidden)("rbd", str(body.get("rbd_id") or ""))
        if doc is None:
            raise NotFound("RBD")
        graph = body.get("graph") if isinstance(body.get("graph"), dict) else doc.graph or {}
        return {"rbd_id": doc.id, **tp.plans_for_graph(m, doc.id, graph)}

    return _run(run)


@router.post("/rbd-ages-now")
def rbd_ages_now(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Each block's age now, from the item fitted at the position it stands for (the Calculator's
    "As of now"): rbd_id, and graph (the diagram as it stands; default the saved one). Per block:
    {age, basis (counter, plan, duty, continuous or calendar), note, item, fitted_on} or {reason};
    ``unlinked`` lists the blocks that stand for no position. Reads only."""
    from backend.maintenance import rbd_tree_plan as tp
    from backend.maintenance.position_models import fetcher

    def run():
        doc = fetcher(session, ctx.read_owners, ctx.hidden)("rbd", str(body.get("rbd_id") or ""))
        if doc is None:
            raise NotFound("RBD")
        graph = body.get("graph") if isinstance(body.get("graph"), dict) else doc.graph or {}
        return {"rbd_id": doc.id, **tp.ages_for_graph(m, doc.id, graph)}

    return _run(run)


@router.get("/rbd-plan-uses")
def rbd_plan_uses(task_ids: str = "", session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The repairable RBDs whose plans read these tasks (task_ids, comma-separated): each RBD, the
    block, whether the task is the one modelled there, and the RBD's last saved availability
    calculation (and whether it used an older version of the task)."""
    from backend.maintenance import rbd_tree_plan as tp

    ids = [x for x in task_ids.split(",") if x]
    return _run(lambda: {"uses": tp.rbds_using_tasks(m, session, ctx.read_owners, ctx.hidden, ids)})


@router.get("/position-models/{link_id}")
def position_model(link_id: str, age: float | None = None, session=Depends(get_session),
                   ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One attached model in full: its summary, parameters with bounds, plot lines, the data behind it and
    what uses it."""
    from backend.maintenance import position_models as pm

    return _run(pm.detail, m, session, ctx.read_owners, ctx.hidden, link_id, age if age and age > 0 else None)


@router.post("/positions/{position_id}/models")
def link_position_model(position_id: str, body: dict = Body(...), session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Attach a model to a position: a saved one (model_id, model_type: model default, recurrent_model,
    degradation_model, alt_model), the position class's (from_class true) or a new fit from its failure
    history (fit true; distribution, scope auto | position | class). failure_mode_ids: the failure modes it's
    for; replace_link_id: the model on the position it takes the place of; note. With library_record_id,
    hazard_ratio adjusts it for the conditions here (a new model with that hazard ratio). An RBD: rbd_id (an existing diagram, linked as
    it is), new_rbd {repairable, start: blank | self (one block, the position's own model in use)}, or
    build_rbd true (a new one from the positions inside, named ``name`` when given; with
    replace_link_id, rebuilt into the same diagram). use_link_id: make that row the position's model in use.
    """
    from backend import fitting
    from backend.maintenance import position_models as pm

    modes, note, replace = body.get("failure_mode_ids"), str(body.get("note") or ""), body.get("replace_link_id")
    if body.get("library_record_id"):
        # A record of the reliability data library as the position's model (library_models.py).
        from backend.maintenance import library_models

        return _run(library_models.attach, m, session, ctx.write_owner, position_id, body["library_record_id"], modes, note,
                    replace, owners=ctx.read_owners, length_ft=body.get("length_ft"),
                    covariates=body.get("covariates") if isinstance(body.get("covariates"), dict) else None,
                    hazard_ratio=body.get("hazard_ratio"))
    if isinstance(body.get("bind"), dict):
        # A covariate model (NSWC-11, ALT or PH) with some, all or none of its covariates fixed here.
        from backend.maintenance import covariate_positions

        return _run(covariate_positions.bind, m, session, ctx.write_owner, ctx.read_owners, position_id, body["bind"],
                    modes, note, replace, body.get("hazard_ratio"))
    if body.get("use_link_id"):
        # Which of the position's rows is the model in use.
        return _run(m.use_position_model, position_id, str(body["use_link_id"]))
    if isinstance(body.get("new_rbd"), dict):
        # New blank RBD: any position, a leaf included ({repairable, start: blank | self}).
        from backend.services import billing as billing_service

        if ctx.is_personal and not billing_service.is_admin_user(ctx.user) \
                and billing_service.would_exceed_cap(session, ctx.uid, "rbds"):
            return JSONResponse(status_code=402, content={
                "detail": billing_service.cap_message(session, ctx.uid, "rbds"), "code": "cap", "upgrade": True})
        spec = body["new_rbd"]
        return _run(pm.new_rbd, m, session, ctx.read_owners, ctx.hidden, position_id, ctx.write_owner,
                    bool(spec.get("repairable")), str(spec.get("start") or "blank"), note)
    if body.get("build_rbd"):
        return _run(pm.build_rbd, m, session, ctx.read_owners, ctx.hidden, position_id, ctx.write_owner, replace, note,
                    name=str(body.get("name") or "").strip() or None, arrangements=body.get("arrangements"),
                    check=bool(body.get("check")))
    if body.get("rbd_id"):
        return _run(pm.link_rbd, m, session, ctx.read_owners, ctx.hidden, position_id, body["rbd_id"], note, replace)
    if isinstance(body.get("prediction"), dict):
        # A parts-count prediction from the position's parts list (position_models.predict_position).
        pr = body["prediction"]
        return _run(pm.predict_position, m, session, ctx.read_owners, ctx.hidden, position_id, pr.get("environment"),
                    pr.get("mission_time"), pr.get("assign"), True, note, replace, ctx.write_owner, pr.get("left_out"))
    if body.get("fit") and any(k in body for k in ("data", "method", "prior")):
        # "Fit a life model…": which data (position, class, both) and which method (mle, bayes), fit_life.py.
        from backend.maintenance import fit_life

        try:
            return _run(fit_life.fit, m, session, ctx.read_owners, ctx.hidden, position_id, body.get("data") or "position",
                        body.get("method") or "mle", body.get("prior"), body.get("distribution") or "weibull", modes,
                        body.get("exclude") or [], body.get("trust") or "guide", None, True, body.get("name"), note,
                        replace, ctx.write_owner)
        except fitting.FitError as err:
            return _fit_failed(err)
    try:
        if body.get("fit"):
            return _run(pm.fit_position_model, m, session, position_id, body.get("distribution") or "weibull",
                        modes, body.get("scope") or "auto", note, replace, body.get("window"))
    except fitting.FitError as err:
        return _fit_failed(err)
    if body.get("from_class"):
        return _run(pm.link_from_class, m, session, ctx.read_owners, ctx.hidden, position_id, modes, note, replace)
    return _run(pm.link_saved, m, session, ctx.read_owners, ctx.hidden, position_id,
                body.get("model_type") or "model", body.get("model_id"), modes, note, replace)


@router.post("/positions/{position_id}/bayes")
def bayes_position(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                   ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A Bayesian update of a baseline with this position's history, previewed (nothing saved): baseline
    ({model_id}, {distribution, params, unit} or {b10: {value, low, high}, shape: {low, high}, unit}; left
    out, the position class's model), trust (close, guide, start), exclude (fitment ids to leave out), age
    (adds the reliability there). Returns what the prior says, the history used, the posterior medians with
    90% credible intervals, B10 and mean life, the plot's curves and the result in words."""
    from backend.maintenance import position_models as pm

    return _run(pm.bayes_position, m, session, ctx.read_owners, ctx.hidden, position_id, body.get("baseline"),
                body.get("trust") or "guide", body.get("exclude") or [], body.get("age"))


@router.post("/positions/{position_id}/bayes/save")
def bayes_position_save(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The update saved to Models as a non-repairable model and attached to the position (role bayesian);
    name (default "Bayesian update of <baseline> with n failures, m suspensions"), note, replace_link_id."""
    from backend.maintenance import position_models as pm

    return _run(pm.bayes_position, m, session, ctx.read_owners, ctx.hidden, position_id, body.get("baseline"),
                body.get("trust") or "guide", body.get("exclude") or [], body.get("age"), True, body.get("name"),
                str(body.get("note") or ""), body.get("replace_link_id"))


@router.post("/positions/{position_id}/prediction")
def preview_position_prediction(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                                ctx: AccessCtx = Depends(get_access),
                                m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A parts-count prediction of this position from its parts list (and those of the positions inside
    it; on a product design, plus the bill-of-materials parts they don't list), previewed: environment (a handbook
    symbol; default this position's last, else the nearest above, else GF), mission_time (hours), assign
    ({part id or part number: {record_id, quality_factor} (an NSWC-11 record: {record_id, conditions,
    cycles_per_hour}) or {rate_per_million_hours} or {excluded: true}}), left_out ([parts-list entry id]: lines kept on the parts list but left out of this prediction; omitted,
    the last prediction's). Saves nothing; save with POST
    /positions/{id}/models {prediction: {...}}."""
    from backend.maintenance import position_models as pm

    return _run(pm.predict_position, m, session, ctx.read_owners, ctx.hidden, position_id, body.get("environment"),
                body.get("mission_time"), body.get("assign"), left_out=body.get("left_out"))


@router.post("/positions/{position_id}/fit-preview")
def preview_position_fit(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                         ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """"Fit a life model…", previewed (nothing saved; a refusal comes back as {refused: words}): data (position, class, both), method (mle: a plain fit
    with 90% confidence bounds; bayes: with a prior, 90% credible intervals), prior ({kind: class | model |
    params | b10, ...}), distribution (weibull, exponential, lognormal; best for a plain fit), failure_mode_ids,
    exclude (fitment ids to leave out), trust (close, guide, start), age. Save with POST /positions/{id}/models
    {fit: true, data, method, prior, ...}."""
    from backend import fitting
    from backend.maintenance import fit_life

    # A refusal is part of a preview ("one failure isn't enough for a plain fit"): said in words, not an error.
    try:
        return JSONResponse(content=fit_life.fit(
            m, session, ctx.read_owners, ctx.hidden, position_id, body.get("data") or "position",
            body.get("method") or "mle", body.get("prior"), body.get("distribution") or "weibull",
            body.get("failure_mode_ids"), body.get("exclude") or [], body.get("trust") or "guide", body.get("age")))
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except (Invalid, fitting.FitError) as err:
        return JSONResponse(content={"refused": client_message(err), **(getattr(err, "context", None) or {})})


@router.put("/position-models/{link_id}/usage-rate")
def set_position_model_usage_rate(link_id: str, body: dict = Body(default={}),
                                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A row on a life on two clocks given its own usage rate (usage_rate: its second clock per unit
    of the first), or put back on the position's operating plan or the fleet's rate (usage_rate null)."""
    return _run(m.set_link_usage_rate, link_id, body.get("usage_rate"))


@router.delete("/position-models/{link_id}")
def unlink_position_model(link_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take a model off its position (the model stays in Models)."""
    return _run(m.unlink_position_model, link_id)


@router.get("/classes/economics")
def class_economics(position_class: str, interval: float | None = None, unit: str | None = None,
                    horizon_years: float = 10, discount_rate: float = 0.07,
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    from backend.maintenance import loop

    return _run(loop.economics, m, position_class, interval, unit, horizon_years, discount_rate)


@router.get("/classes/forecast")
def class_forecast(position_class: str, period: str = "month", periods: int = 12,
                   service_level: float | None = None, lead_time_days: float | None = None,
                   review_days: float | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The class's failure forecast from the register (#407): expected failures per
    period with a 90% range (P5–P95), positions at risk, spares demand against stock and each
    spare's stock levels (#31: service_level and lead_time_days override every
    part's own), budget."""
    from backend.maintenance import forecast

    return _run(forecast.class_forecast, m, position_class, period, periods, service_level, lead_time_days,
                review_days)


# The most classes one batched forecast read takes (the Forecasts page asks for every
# class with a fitted model at once).
MAX_CLASS_FORECASTS = 200


@router.get("/classes/forecasts")
def class_forecasts(request: Request, period: str = "month", periods: int = 12,
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Several classes' forecasts in one read (position_class repeated): {forecasts: {class:
    the same answer GET /classes/forecast gives, or {error, detail} when that one can't be
    worked out}}. One read of the register serves them all, so the Forecasts page asks once
    rather than once per class."""
    from backend.maintenance import forecast

    names = list(dict.fromkeys(v for v in request.query_params.getlist("position_class") if v))
    if len(names) > MAX_CLASS_FORECASTS:
        return JSONResponse(status_code=422,
                            content={"detail": f"Ask for at most {MAX_CLASS_FORECASTS} classes at a time."})

    def read():
        out = {}
        for name in names:
            try:
                out[name] = forecast.class_forecast(m, name, period, periods, None, None, None)
            except NotFound:
                out[name] = {"error": True, "detail": "Not found."}
            except Invalid as err:
                out[name] = {"error": True, "detail": client_message(err)}
        return {"forecasts": out}
    return _run(read)
