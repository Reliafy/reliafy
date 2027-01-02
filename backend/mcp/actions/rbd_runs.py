"""Background jobs (get kind job), RBD run history and runtime quotes, missions, and a diagram as
Python or JSON.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.services import access as access_service
from backend.services import joint as joint_service
from backend.services import availability_answer
from backend.services import billing as billing_service
from backend.services import rbd_missions, rbd_phases
from backend.services import rbd_graph
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbd_runs as rbd_runs_service
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.services import rbd_export
from backend.services.rbd_analysis import AnalysisError

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import _mission_pro

from backend.mcp.actions._shared import _job_pending
from backend.mcp.actions.alt import _alt_bounds_summary
from backend.mcp.actions.deletes import _sample_refusal
from backend.mcp.actions.joint import _joint_answer
from backend.mcp.actions.rbd_analysis import BlockState, _availability_summary
from backend.mcp.actions.rbd_sensitivity import _intervals_summary, _sensitivity_summary
from backend.mcp.actions.rbd_shapes import MissionPhase, _get_rbd, _rbd_brief
from backend.mcp.actions.strategy import _calendar_summary
from backend.mcp import auth as _auth


def get_job(
    ctx: Context,
    job_id: Annotated[str, Field(description=(
        "A job_id returned by analyse (rbd, rbd_sensitivity, rbd_optimise_intervals, alt_use_level, "
        "fit_joint) or change model_fit_joint."))],
) -> dict[str, Any]:
    """A queued calculation (an availability simulation, a what-to-improve or interval search, an ALT's
    bootstrap bounds): status queued (queue_position), running, done (the result, as the action that queued it
    returns it) or failed (message). Call every few seconds until done; kept for a week."""
    user, db = _auth._caller(ctx), _db()
    job = rbd_jobs_service.get(db, job_id)
    if job is None or job.get("uid") != user["uid"]:
        raise ToolError("Job not found.")
    out: dict[str, Any] = {"job_id": job["_id"], "status": job.get("status"), "kind": job.get("kind")}
    if job.get("kind") == rbd_jobs_service.KIND_JOINT_FIT:
        # analyse fit_joint / change model_fit_joint: the fit, and the saved model's id when it was kept.
        if job.get("status") == "done":
            done = joint_service.job_result(job)
            return {**out, "available": True, **_joint_answer(done.get("model_id"), done.get("results") or {})}
        if job.get("status") == "failed":
            return {**out, "available": False, "message": job.get("error") or rbd_jobs_service.FAILED_ERROR}
        return {**out, "available": False, **_job_pending(db, job)}
    if job.get("kind") == rbd_jobs_service.KIND_ALT_BOUNDS:
        # analyse alt_use_level's bootstrap bounds (#231); rbd_id holds the ALT model.
        out.update(model_id=job.get("rbd_id"), url=_url(f"/models/alt/{job.get('rbd_id')}"))
        if job.get("status") == "done":
            return {**out, "available": True, "bounds": _alt_bounds_summary(job.get("result") or {})}
        if job.get("status") == "failed":
            return {**out, "available": False, "message": job.get("error") or rbd_jobs_service.FAILED_ERROR}
        return {**out, "available": False, **_job_pending(db, job)}
    if job.get("kind") == rbd_jobs_service.KIND_CALENDAR:
        # analyse calendar_replacement's sampled run.
        if job.get("status") == "done":
            return {**out, "available": True, **_calendar_summary(job.get("result") or {}, False)}
        if job.get("status") == "failed":
            return {**out, "available": False, "message": job.get("error") or rbd_jobs_service.FAILED_ERROR}
        return {**out, "available": False, **_job_pending(db, job)}
    if job.get("rbd_id"):
        out["rbd_id"] = job["rbd_id"]
        out["url"] = _url(f"/systems/b/{job['rbd_id']}")
    if job.get("status") == "done" and job.get("kind") == rbd_jobs_service.KIND_SENSITIVITY:
        return {**out, **_sensitivity_summary(job.get("result") or {}, 15)}
    if job.get("status") == "done" and job.get("kind") == rbd_jobs_service.KIND_INTERVALS:
        return {**out, **_intervals_summary(job.get("result") or {})}
    if job.get("status") == "done":
        view = rbd_jobs_service.view(db, job, billing_service.premium_compute_allowed(db, user))
        payload = view["result"]
        done = {**out, "available": True, **_availability_summary(payload),
                "simulation": {"available": True, "state": "done"}}
        return availability_answer.finish(done, payload)
    if job.get("status") == "failed":
        return {**out, "available": False, "message": job.get("error") or rbd_jobs_service.FAILED_ERROR}
    return {**out, "available": False, **_job_pending(db, job)}


# ---- Run history and runtime quotes (#112, #286) -------------------------------------------

def _run_brief(row: dict) -> dict:
    """A runs-list row for an agent: plain fields, no UI labels."""
    out = {k: row.get(k) for k in ("run_id", "rbd_id", "rbd_name", "status", "created_at", "finished_at",
                                    "runtime_s", "replications", "window", "unit", "availability", "error")}
    out["ran_by"] = "you" if row["by"]["you"] else (row["by"].get("name") or "a teammate")
    out["via"] = row["via"].get("label") or "not recorded"
    out["method"] = row["method"]["label"]
    if row.get("quote"):
        out["quoted"] = row["quote"].get("text")
    return {k: v for k, v in out.items() if v is not None}


def list_rbd_runs(
    ctx: Context,
    rbd_id: Annotated[Optional[str], Field(description=(
        "Only this diagram's runs (an RBD id from list kind rbds)."))] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="How many runs, newest first.")] = 20,
) -> dict[str, Any]:
    """Availability simulations, newest first, from the app or any connector: who ran each and
    from where, status, method, runtime, replications, window and the simulated availability with its interval.
    Kept 7 days on Free, 90 on Pro (kept_days, retention)."""
    user, db = _auth._caller(ctx), _db()
    if rbd_id:
        _get_rbd(db, user["uid"], rbd_id)
    out = rbd_runs_service.list_runs(db, _reader(user), rbd_id, limit)
    return {"runs": [_run_brief(r) for r in out["runs"]], "more": out["more"], "kept_days": out["kept_days"],
            "retention": out["retention"]["text"]}


def get_rbd_run(
    ctx: Context,
    run_id: Annotated[str, Field(description=(
        "A run_id from list kind rbd_runs (or a job_id from analyse rbd)."))],
    include_curve: Annotated[bool, Field(description=(
        "Also return the simulated availability over time A(t) with its confidence band (t, availability, "
        "lower, upper)."))] = False,
) -> dict[str, Any]:
    """One availability simulation in full: its results with intervals, the inputs it ran on
    (and whether the diagram changed since), engine versions, the precision reached and what was quoted before it
    ran. To run it again: analyse rbd with recompute=true."""
    user, db = _auth._caller(ctx), _db()
    reader = _reader(user)
    job = rbd_runs_service.get_visible(db, reader, run_id)
    if job is None:
        raise ToolError("Run not found.")
    entitled = billing_service.premium_compute_allowed(db, user)
    view = rbd_runs_service.detail(db, reader, job, entitled)
    out = _run_brief(view)
    out.update(inputs=view["inputs"], engines=view["engines"])
    if view.get("rbd_id"):
        out["url"] = _url(f"/systems/runs/{run_id}")
    if job.get("status") == "done":
        payload = view["result"]
        out["result"] = _availability_summary(payload)
        if include_curve and payload.get("curve"):
            out["curve"] = {k: payload["curve"].get(k) for k in ("t", "availability", "lower", "upper", "confidence")}
    elif job.get("status") in rbd_jobs_service.ACTIVE:
        out.update({k: view.get(k) for k in ("queue_position", "wait_text") if view.get(k) is not None})
    return out


def quote_rbd_simulation(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="A repairable RBD id from list kind rbds.")],
    t_max: Annotated[Optional[float], Field(gt=0, description=(
        "The window, as analyse rbd's t_max (default: the automatic one)."))] = None,
    current_state: Annotated[Optional[dict[str, BlockState]], Field(description=(
        "Blocks' states now, as analyse rbd's current_state."))] = None,
) -> dict[str, Any]:
    """How long a repairable diagram's availability simulation should take, before
    anything runs (estimate, median_s, p90_s), and how many jobs are queued ahead. Nothing is run or charged."""
    from backend.services.rbd_requests import quote_for

    user, db = _auth._caller(ctx), _db()
    rbd = _get_rbd(db, user["uid"], rbd_id)
    graph = rbd.graph or {}
    if not graph.get("repairable"):
        raise ToolError("Only repairable diagrams are simulated; this one is analysed exactly (analyse rbd).")
    state = ({nid: v.model_dump(exclude_none=True) for nid, v in current_state.items()}
             if current_state else None)
    quick = not billing_service.premium_compute_allowed(db, user)
    quote = quote_for(db, graph, t_max, quick, state)
    out: dict[str, Any] = {"rbd_id": rbd.id, "name": rbd.name, "available": bool(quote.get("available"))}
    if not quote.get("available"):
        return {**out, "message": quote.get("reason")}
    out.update(estimate=quote["text"], median_s=round(quote["median_s"], 2), p90_s=round(quote["p90_s"], 2),
               replications=quote["replications"], window=quote["window"], unit=graph.get("unit") or "")
    if quote.get("capped"):
        out["note"] = "The run stops at its time limit, so it takes about that long."
    from backend.services import compute_queue as _queue

    if _queue.configured():
        ahead = db.rbd_jobs.count_documents({"status": {"$in": list(rbd_jobs_service.ACTIVE)},
                                             "created_at": {"$gte": rbd_jobs_service._stale_before()}})
        out["jobs_in_queue"] = ahead
    return out


def analyse_rbd_mission(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
    mission_id: Annotated[Optional[str], Field(description=(
        "A mission of the diagram (get kind rbd lists them; 'mission' is the diagram's own phases). Omit for "
        "every mission's chance of completing."))] = None,
    current_state: Annotated[Optional[dict[str, BlockState]], Field(description=(
        "Blocks' states now, keyed by node id, as analyse rbd's non-repairable current_state ({failed: true} "
        "or {age: <time it has run>}); blocks left out are new. The mission then flies from now: each aged "
        "block starts it at its age, and a failed block stays failed. "
        "Omit to fly it from new."))] = None,
    answers: Annotated[bool, Field(description=(
        "With mission_id: add the Missions tab's two answers and summary {chance, clock, length} (chance of completing with its 90% one-sided "
        "lower bound; part failures to expect, failed blocks replaced like new, with a 90% two-sided range: "
        "simulated, Pro), its calendar, starting state and plan, from its saved setup; on a product design's mission, "
        "built_items: each built item's chance."))] = False,
    from_state: Annotated[Optional[Literal["new", "today"]], Field(description=(
        "With mission_id: 'today' flies it from each block's item's age now (the Missions tab's As today), "
        "with start_ages saying where each age came from."))] = None,
) -> dict[str, Any]:
    """A mission's chance of completing: each phase's failure probability, reliability at its end and
    weakest block, plus the Use / Environment covariates its phases can set (the blocks each feeds). A
    phase missing a value waits: needs says which blocks need what. current_state flies it from the
    blocks' states now (the notes say "As of now"). Exact answers are free; a mission with blocks on
    standby whose lives have no constant failure rate is simulated (seeded), which needs Pro."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    rbd = _get_rbd(db, user["uid"], rbd_id)
    if isinstance((rbd.graph or {}).get("mission_of"), dict):
        # Built in series before its tree said what's redundant: wired as the tree says now, as the app does.
        from backend.services.mission_requests import follow_tree
        from backend.services import time_zones
        from backend.services.access import AccessCtx

        rbd = follow_tree(db, AccessCtx(user=user, uid=user["uid"], workspace="personal", write_owner=user["uid"],
                                        read_owners=owners, list_owners=user["uid"], share_fallback=False,
                                        time_zone=time_zones.of_owner(db, user["uid"])), rbd)
    graph = rbd.graph or {}
    every = rbd_missions.missions_of(graph)
    state = ({nid: v.model_dump(exclude_none=True) for nid, v in current_state.items()}
             if current_state else None)
    from backend.services import rbd_standby

    # A mission only a simulation can work out (standby without constant rates): Pro.
    entitled = billing_service.premium_compute_allowed(db, user)
    if mission_id is None:
        rows = []
        for m in every:
            try:
                with rbd_standby.simulation("run" if entitled else None):
                    got = rbd_missions.analyze(db, owners, graph, m["phases"], weakest=False, current_state=state)
                rows.append({**rbd_missions.summary(graph, m), "mission_reliability": got["reliability"],
                             **({"needs": got["needs"]} if got.get("needs") else {}),
                             **({"placeholders": [p["label"] for p in got["placeholders"]],
                                 "note": rbd_phases.placeholder_note(got)} if got.get("placeholders") else {})})
            except rbd_standby.SimulationNeedsPro as exc:
                rows.append({**rbd_missions.summary(graph, m), **_mission_pro(exc)})
            except AnalysisError as exc:
                rows.append({**rbd_missions.summary(graph, m), "message": str(exc)})
        out = {"rbd_id": rbd.id, "name": rbd.name, "unit": graph.get("unit") or "", "missions": rows,
               "url": _url(f"/systems/b/{rbd.id}")}
        if state:
            out["note"] = rbd_phases.AS_OF_NOW_NOTE
        return out
    mission = rbd_missions.find(graph, mission_id)
    if mission is None:
        raise ToolError(f"“{rbd.name}” has no mission '{mission_id}': it has "
                        f"{', '.join(repr(m['id']) for m in every) or 'none'}.")
    detail = rbd_missions.detail(db, owners, graph, mission)
    from backend.services.mission_requests import age_now_for
    from backend.services import time_zones

    # A mission on a life model with no covariates, started "now": the fitted item's age now.
    start_ages = None
    if from_state == "today" and not state and not rbd_missions.is_simple(graph, mission):
        from backend.services.mission_requests import as_today_state

        state, today_notes, start_ages = as_today_state(user, user["uid"], user["uid"],
                                                        time_zones.of_owner(db, user["uid"]), graph, mission["phases"])
    age_now = None if state else age_now_for(user, user["uid"], user["uid"], time_zones.of_owner(db, user["uid"]), graph)
    try:
        with rbd_standby.simulation("run" if entitled else None):
            result = rbd_phases.agent_summary(rbd_missions.analyze(db, owners, graph, mission["phases"],
                                                                   current_state=state, age_now=age_now))
    except rbd_standby.SimulationNeedsPro as exc:
        result = _mission_pro(exc)
    except AnalysisError as exc:
        result = {"available": False, "message": str(exc)}
    covariates = [{"name": r["name"], "role": r["role"], "unit": r["unit"],
                   "blocks": [b["label"] for b in r["blocks"]],
                   "by_phase": {p["name"]: next((x["value"] for x in p["covariates"] if x["name"] == r["name"]), None)
                                for p in detail["phases"]}} for r in detail["covariates"]]
    out = {"rbd_id": rbd.id, "mission_id": mission["id"], "name": mission["name"], "unit": graph.get("unit") or "",
           "phases": mission["phases"], "covariates": covariates, "result": result}
    if start_ages is not None:
        out["start_ages"], out["start_notes"] = start_ages, today_notes
    if answers:
        from backend.services.mission_requests import mission_answers_for
        from backend.services.access import AccessCtx

        actx = AccessCtx(user=user, uid=user["uid"], workspace="personal", write_owner=user["uid"],
                         read_owners=owners, list_owners=user["uid"], share_fallback=False,
                         time_zone=time_zones.of_owner(db, user["uid"]))
        status, got = mission_answers_for(db, actx, rbd, mission["id"], from_state=from_state)
        out["answers"] = got if status == 200 else {"available": False, "message": got.get("detail")}
        if isinstance(graph.get("mission_of"), dict) and not graph["mission_of"].get("from_design"):
            # A product design's mission: each built item's chance from its own ages (operators only).
            from backend.services.mission_requests import built_rollup

            status, rolled = built_rollup(db, actx, rbd, mission["id"])
            if status == 200 and rolled.get("items"):
                out["built_items"] = rolled
    return out


def save_rbd_mission(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's own RBD ids (list kind rbds).")],
    mission_id: Annotated[Optional[str], Field(description="The mission to change; omit to add a new one.")] = None,
    name: Annotated[Optional[str], Field(description="Its name, e.g. 'Corridor inspection' (distinct).")] = None,
    phases: Annotated[Optional[list[MissionPhase]], Field(max_length=50, description=(
        "Replaces its phases, in order ([] on the diagram's own mission removes it)."))] = None,
    delete: Annotated[bool, Field(description="Delete the mission (only when the user asks).")] = False,
    setup: Annotated[Optional[dict[str, Any]], Field(description=(
        "A mission with an RBD of its own: {clock: 'operating' (phases in operating units, no calendar needed) | "
        "'calendar', label?: e.g. 'flight hours', start: 'now' | 'YYYY-MM-DD', calendar: {linked: true} (its "
        "position's duty) | {hours_per_day, days_per_week}, from: 'new' | 'today' (blocks at today's ages), renew?: [block ids "
        "that start new, a what-if], stress_so_far?: {block id: {covariate: value}}}."))] = None,
) -> dict[str, Any]:
    """Add, change or delete a named phased mission (on a repairable diagram: its next one): phases, blocks
    not needed, vote counts and Use / Environment values per phase (values once per phase, block_values per
    block). Missions belong to the positions the RBD is linked to."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    if samples_service.is_sample(rbd.owner_id) or rbd.owner_id != uid:
        raise _sample_refusal("diagram", rbd.name)
    graph = dict(rbd.graph or {})
    try:
        if delete:
            if not mission_id:
                raise ToolError("Give the mission_id to delete.")
            graph, mission = rbd_missions.remove(graph, mission_id), None
        else:
            raw = [p.model_dump(exclude_none=True) for p in phases] if phases is not None else None
            graph, mission = rbd_missions.save(graph, mission_id, name, raw,
                                               **({"setup": setup} if setup is not None else {}))
        rbd_graph.check_limits(graph)
    except (rbd_missions.MissionError, rbd_graph.GraphError) as exc:
        raise ToolError(f"Nothing was saved — {exc}") from None
    try:
        saved = rbds_service.save_rbd(db, rbd_missions.rbd_name_after(rbd.name, rbd.graph or {}, graph), graph, uid,
                                      rbd_id=rbd.id, expected_updated_at=rbd.updated_at.isoformat())
    except access_service.EditConflict:
        raise ToolError(f"“{rbd.name}” was saved by someone else meanwhile. Nothing was saved: retry.") from None
    out = {**_rbd_brief(saved), "missions": [rbd_missions.summary(graph, m) for m in rbd_missions.missions_of(graph)]}
    if mission is not None:
        out["mission_id"] = mission["id"]
    else:
        out["deleted"] = mission_id
    return out


def export_rbd_python(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
) -> dict[str, Any]:
    """A standalone Python script (SurPyval + RePyability) that rebuilds and analyses the
    diagram offline, with the command to run it: also how to run its simulation for free."""
    user, db = _auth._caller(ctx), _db()
    rbd = _get_rbd(db, user["uid"], rbd_id)
    filename, source = rbds_service.export_python(db, rbd.name, rbd.graph or {}, [*_auth._owners(user["uid"]), rbd.owner_id])
    # The same pinned installs the script's own header lists (git tags, and
    # RePyability with --no-deps) — PyPI's releases lag behind.
    return {"filename": filename, "script": source, "run": rbd_export.run_command(filename)}


def export_rbd_json(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
) -> dict[str, Any]:
    """The diagram in RePyability's JSON (rbd_from_json loads it; change import_rbd takes it
    back without loss), with notes on what only the file's reliafy part holds. Blocks on a fitted
    proportional-hazards, non-parametric or load-sharing model can't be exported: use export_python."""
    from backend.services import rbd_json

    user, db = _auth._caller(ctx), _db()
    rbd = _get_rbd(db, user["uid"], rbd_id)
    try:
        filename, text = rbds_service.export_json(db, rbd.name, rbd.graph or {},
                                                  [*_auth._owners(user["uid"]), rbd.owner_id])
    except rbd_json.ExportError as exc:
        raise ToolError(str(exc)) from None
    return {"filename": filename, "json": text, "notes": list(rbd_json.EXPORT_NOTES),
            "load": ("from repyability.rbd.serialisation import rbd_from_json; "
                     f"rbd = rbd_from_json(open({filename!r}).read())")}
