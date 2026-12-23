"""A mission's answers as the app's routes (``backend/routers/rbd_missions.py``)
and the MCP actions (``backend/mcp/actions/rbd_runs.py``) both work them out:
the caller's Maintenance for a mission's position, its ages now, "as today"
starting states, the two answers and a design's mission across its built items.
Each takes plain arguments and an ``AccessCtx`` and returns ``(status, payload)``
or plain values; the route and the action only translate them.
"""

from __future__ import annotations

import logging

from backend.errors import client_message
from backend.services import rbd_phases
from backend.services.access import AccessCtx
from backend.services.rbd_analysis import AnalysisError
from backend.services.rbd_requests import standby_pro_payload, standby_simulation

logger = logging.getLogger(__name__)


def readable_rbd(session, rbd_id: str, ctx: AccessCtx):
    """The saved diagram if the caller may read it (and it isn't hidden from them), else None."""
    from backend.schema import Rbd
    from backend.services import access as access_service

    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    return None if rbd is None or rbd.id in ctx.hidden else rbd


def mission_simulation(session, ctx: AccessCtx):
    """Leave to simulate a mission that can only be simulated (blocks on standby without constant
    rates, standby blocks set to be simulated): Pro, like every simulation."""
    return standby_simulation(session, ctx)


def mission_pro_payload(exc: Exception) -> dict:
    """The 402 for a mission only a simulation can work out: what stops it, then what Pro adds."""
    if client_message(exc) == rbd_phases.MISSION_PRO_MESSAGE:
        return {"detail": rbd_phases.MISSION_PRO_MESSAGE, "code": "pro_required", "upgrade": True}
    return standby_pro_payload(exc)


def follow_tree(session, ctx: AccessCtx, rbd):
    """``rbd`` with its mission wired as its tree's redundancy sets say, where it was built from the
    tree in series before the tree said which positions are redundant and hasn't been rewired since
    (position_models.follow_tree_redundancy): saved where the caller may edit it, else only used for
    this answer. Unchanged otherwise, or when the check can't run."""
    graph = rbd.graph or {}
    owner = graph.get("mission_of")
    if not isinstance(owner, dict) or not owner.get("position_id"):
        return rbd
    from backend.maintenance import position_models as pm
    from backend.services import access as access_service
    from backend.services import rbds as rbds_service

    m = maintenance_for(ctx.user, ctx.write_owner, ctx.uid, getattr(ctx, "time_zone", None))
    if m is None:
        return rbd
    wired = None
    try:
        if owner.get("built_in_series") is True:
            got = pm.follow_tree_redundancy(m, session, ctx.read_owners, getattr(ctx, "hidden", set()) or set(), graph)
            wired = got[0] if got else None
        # A position marked as never failing after the mission was built: its placeholder block is Working.
        got = pm.follow_never_fails(m, wired or graph)
        wired = got[0] if got else wired
    except Exception:  # noqa: BLE001 - the mission still opens as it is
        logger.exception("Couldn't wire a mission as its tree says")
        return rbd
    if not wired:
        return rbd
    if access_service.can_write(ctx, rbd.owner_id):
        try:
            return rbds_service.save_rbd(session, rbd.name, wired, rbd.owner_id, rbd_id=rbd.id,
                                         expected_updated_at=rbd.updated_at.isoformat() if rbd.updated_at else None)
        except Exception:  # noqa: BLE001 - saved by someone else meanwhile: used for this answer only
            logger.info("A mission's tree wiring wasn't saved (changed meanwhile)")
    return rbd.model_copy(update={"graph": wired})


def age_now_of(ctx: AccessCtx, graph: dict) -> dict | None:
    """The fitted item's age now at a plain mission's position (block_age), for a mission started
    "now"; None for any other mission, or where Maintenance isn't on for the caller."""
    return age_now_for(ctx.user, ctx.write_owner, ctx.uid, getattr(ctx, "time_zone", None), graph)


def age_now_for(user, org: str, actor: str, time_zone, graph: dict, any_start: bool = False) -> dict | None:
    """As :func:`age_now_of`, for any caller (the MCP tools too). ``any_start``: whatever the mission
    starts at (the editor offers "Its age now" where an item is fitted)."""
    from backend import config
    from backend.services import rbd_missions

    start = rbd_missions.start_of(graph) or {}
    owner = rbd_missions.mission_of(graph)
    if not ((any_start or start.get("now")) and owner and rbd_missions.simple_block(graph) is not None):
        return None
    try:
        from backend.maintenance.access import allowed
        from backend.maintenance import rbd_tree_plan
        from backend.maintenance.service import Maintenance
        from backend.maintenance.runtime import get_store

        if not (config.MAINTENANCE_ENABLED and allowed(user)):
            return {"reason": "Reliafy Maintenance isn't on for this account, so the item's age can't be read"}
        m = Maintenance(get_store(), org, actor, time_zone=time_zone)
        p = m.s.node(m.org, owner["position_id"])
        if p is None:
            return {"reason": "its position isn't there any more"}
        if owner.get("built_from") != "model":
            # Its one block stands for a position inside (a truck of one part, FLT-J08): that part's age,
            # not the truck's.
            node = rbd_missions.simple_block(graph)
            p = rbd_tree_plan.block_positions(m, p["id"], [node]).get(node["id"]) or p
        # As a mission flown as today reads it: with nothing fitted, the position's counter (or the
        # nearest above) from its 0, said (mission_answers.today_state does the same per block).
        return rbd_tree_plan.block_age(m, p, graph.get("unit") or "", unfitted_counter=True) | {
            "at": {"id": p["id"], "name": p.get("name") or ""}}
    except Exception:  # noqa: BLE001 - said in words, worked out from new
        logger.exception("Couldn't read a mission's age now")
        return {"reason": "the item's age couldn't be read"}


def as_today_state(user, org: str, actor: str, time_zone, graph: dict, phases) -> tuple[dict | None, list, list]:
    """(current_state, notes, start_ages) for a mission flown "as today": each block's
    item at its age now, read as the answers read it (mission_answers.today_state), for Calculate, its
    MCP twin and anything else that shows a phase or the curve. A plain life model's mission (no
    phases' blocks) goes by its own age now instead: (None, [], [])."""
    from backend.services import mission_answers, rbd_missions

    owner = rbd_missions.mission_of(graph) or {}
    position_id = owner.get("position_id")
    if not position_id:
        return None, ["As today needs a mission built from a position, so every block starts new."], []
    m = maintenance_for(user, org, actor, time_zone)
    ages: list = []
    state, notes = mission_answers.today_state(m, position_id, graph, phases, ages=ages)
    # The starting state's what-ifs (parts renewed before it, stress so far), as the answers take them.
    state, more = rbd_missions.starting_state(state, rbd_missions.setup_of(graph), graph, ages)
    return state, [*notes, *more], ages


def maintenance_for(user, org: str, actor: str, time_zone):
    """The caller's Maintenance (for a mission's position: its duty, today's ages, its plan), or
    None where Maintenance isn't on for them."""
    from backend import config

    try:
        from backend.maintenance.access import allowed
        from backend.maintenance.service import Maintenance
        from backend.maintenance.runtime import get_store

        if not (config.MAINTENANCE_ENABLED and allowed(user)):
            return None
        return Maintenance(get_store(), org, actor, time_zone=time_zone)
    except Exception:  # noqa: BLE001 - the answers say what they couldn't read
        logger.exception("Couldn't open Maintenance for a mission's answers")
        return None


def mission_answers_for(session, ctx: AccessCtx, rbd, mission_id: str, from_state: str | None = None,
                        what_if: dict | None = None) -> tuple[int, dict]:
    """(status, payload) of a mission's two answers: the REST route's and the MCP action's. ``what_if``:
    the Starting state's what-ifs, unsaved (rbd_missions.with_what_ifs)."""
    from backend.services import billing as billing_service
    from backend.services import mission_answers, rbd_missions, rbd_standby

    rbd = follow_tree(session, ctx, rbd)
    graph = rbd.graph or {}
    mission = rbd_missions.find(graph, mission_id)
    if mission is None:
        return 404, {"detail": "That mission isn't on this RBD (deleted?)."}
    try:
        graph = rbd_missions.with_what_ifs(graph, what_if)
    except rbd_missions.MissionError as exc:
        return 422, {"detail": client_message(exc)}
    owner = rbd_missions.mission_of(graph) or {}
    m = maintenance_for(ctx.user, ctx.write_owner, ctx.uid, getattr(ctx, "time_zone", None)) if owner else None
    simulate = billing_service.premium_compute_allowed(session, ctx.user)
    try:
        with mission_simulation(session, ctx):
            out = mission_answers.answers(session, ctx.read_owners, graph, mission, m=m,
                                          position_id=owner.get("position_id"),
                                          today=m.today() if m is not None else None, simulate=simulate,
                                          age_now=age_now_of(ctx, graph), from_state=from_state)
    except rbd_standby.SimulationNeedsPro as exc:
        return 402, mission_pro_payload(exc)
    except AnalysisError as exc:
        needs = {"needs_model": exc.blocks} if getattr(exc, "blocks", None) else {}
        return 422, {"detail": client_message(exc), **needs}
    stale = out_of_date(session, ctx, m, graph)
    if stale:
        # A position's model in use changed since the mission was built: said first, never "exact".
        rbd_missions.mark_out_of_date(out, stale, "chance")
        out["assumed"] = [stale["text"], *(out.get("assumed") or [])]
    return 200, out


def out_of_date(session, ctx: AccessCtx, m, graph: dict) -> dict | None:
    """position_models.mission_out_of_date for a mission's own RBD, or None (no Maintenance, not
    built from a position, up to date)."""
    from backend.maintenance import position_models as pm

    if m is None or not (graph or {}).get("mission_of"):
        return None
    try:
        return pm.mission_out_of_date(m, session, ctx.read_owners, getattr(ctx, "hidden", set()) or set(), graph)
    except Exception:  # noqa: BLE001 - the check never stops the answer
        logger.exception("Couldn't check whether a mission is out of date")
        return None


#: How the "all together" figure is worked out, said beside it.
ALL_TOGETHER_NOTE = ("All together: the product of the items' chances, taking the items to fail independently of "
                     "each other.")


#: The most blocks times items the Built items table works out the weakest part for (one solve each).
MAX_ROLLUP_SOLVES = 400


def _weakest(got: dict) -> dict:
    """{weakest: {label, share}, drivers: [the top few, the weakest first]} of a one-phase answer, or {}."""
    rows = got.get("phases") or []
    top = rows[0].get("weakest") if len(rows) == 1 else None
    if not top:
        return {}
    return {"weakest": {"label": top["label"], "share": top["share"]},
            "drivers": [{"label": d["label"], "share": d["share"]} for d in rows[0].get("drivers") or [top]]}


def sync_built_copies(m, session, ctx: AccessCtx, owner: dict) -> None:
    """Every item built from a design gets its copy of the design's missions (built_missions.sync): one
    built before the mission was added (with a build date or not) has none yet, and would be left out
    of the Built items table without a word (FLT-J02)."""
    from backend.maintenance import built_missions

    pid = (owner or {}).get("position_id")
    if m is None or not pid or (owner or {}).get("from_design"):
        return
    built_here = [p["id"] for p in m.s.nodes(m.org, "Position")
                  if p.get("design_position_id") == pid and not p.get("retired")]
    if not built_here:
        return
    try:
        built_missions.sync(m, session, ctx.read_owners, ctx.hidden, built_here)
    except Exception:  # noqa: BLE001 - shown with the copies as they are
        logger.exception("Couldn't bring built items' missions up to date")


def built_rollup(session, ctx: AccessCtx, rbd, mission_id: str) -> tuple[int, dict]:
    """(status, payload) of one design mission flown on each item built from the design, each from its
    own starting state (as today, with its own what-ifs): {mission, design: {chance, method}, items:
    [{rbd_id, position_id, top_position_id, serial, name, chance, method, start, no_ages, renewed, message}]
    (no_ages: as today, but no block had an age to read, so the figure is from new; taken_as_new: the parts
    with no age to read, of ``parts``; weakest: {label, share} of its failures and drivers, the top few with it,
    for a mission of one phase),
    all_together: {chance, note, taken_as_new: the items with such a part} | None, notes}. 404 where it isn't a design's mission or Maintenance
    isn't on for the caller."""
    from backend.maintenance import built_missions
    from backend.services import rbd_missions, rbd_standby

    graph = rbd.graph or {}
    owner = rbd_missions.mission_of(graph)
    m = maintenance_for(ctx.user, ctx.write_owner, ctx.uid, getattr(ctx, "time_zone", None)) if owner else None
    mission = rbd_missions.find(graph, mission_id)
    if m is None or mission is None or (owner or {}).get("from_design"):
        return 404, {"detail": "Built items are shown on a product design's mission, with Reliafy Maintenance on."}
    # Every item built from the design gets its copy first: one built before the mission was added (with
    # a build date or not) has none yet and would be left out of the table without a word (FLT-J02).
    sync_built_copies(m, session, ctx, owner)
    try:
        links = built_missions.links(m, session, ctx.read_owners, graph, rbd.id)
    except Exception:  # noqa: BLE001 - said, never a 500
        logger.exception("Couldn't read a design mission's built items")
        links = {}
    copies = links.get("built_copies") or []

    def fly(g, mis, state=None, age_now=None, weakest=False) -> dict:
        try:
            with mission_simulation(session, ctx):
                got = rbd_missions.analyze(session, ctx.read_owners, g, mis["phases"], current_state=state,
                                           age_now=age_now, weakest=weakest)
        except rbd_standby.SimulationNeedsPro as exc:
            return {"chance": None, "method": None, "message": mission_pro_payload(exc)["detail"], "pro": True}
        except AnalysisError as exc:
            return {"chance": None, "method": None, "message": client_message(exc)}
        if got.get("needs"):
            return {"chance": None, "method": None, "message": rbd_missions.needs_message(got["needs"])}
        return {"chance": got.get("reliability"), "method": got.get("method"),
                **({"interval": got["interval"]} if got.get("interval") else {}),
                **_weakest(got)}

    # Each item's weakest part, for a mission of one phase (several each have their own, on its page).
    size = sum(1 for n in graph.get("nodes") or [] if isinstance(n, dict) and n.get("type") == "component")
    rank = len(mission.get("phases") or []) == 1 and size > 1 and size * len(copies) <= MAX_ROLLUP_SOLVES
    design = fly(graph, mission, weakest=rank)
    items = []
    tz = getattr(ctx, "time_zone", None)
    for c in copies:
        row = {k: c.get(k) for k in ("rbd_id", "position_id", "top_position_id", "serial", "name")}
        doc = readable_rbd(session, c["rbd_id"], ctx)
        if doc is None:
            items.append({**row, "chance": None, "message": "Its mission can't be opened."})
            continue
        g = doc.graph or {}
        mis = rbd_missions.find(g, mission_id) or next(iter(rbd_missions.missions_of(g)), None)
        if mis is None:
            items.append({**row, "chance": None, "message": "Its copy of the mission has no phases."})
            continue
        setup = rbd_missions.setup_of(g) or {}
        state, renewed, no_ages, ages = None, [], False, []
        simple = rbd_missions.is_simple(g, mis)
        if setup.get("from") == "today" and not simple:
            state, _, ages = as_today_state(ctx.user, ctx.write_owner, ctx.uid, tz, g, mis["phases"])
            renewed = [a["label"] for a in ages if a.get("renewed")]
            # As today with no block's age to read (no counter readings, nothing fitted): a from-new
            # figure, labelled as one rather than "As today" (FLT-J02).
            no_ages = not any(a.get("age") is not None for a in ages if not a.get("renewed"))
        age_now = None if state else age_now_for(ctx.user, ctx.write_owner, ctx.uid, tz, g)
        start = setup.get("from") or "new"
        if simple:
            start = "today" if (rbd_missions.start_of(g) or {}).get("now") else "new"
            no_ages = start == "today" and (age_now or {}).get("age") is None
            ages = [{"label": ((age_now or {}).get("at") or {}).get("name") or c.get("name")}] if no_ages else []
        # The parts with no age to read, each taken as new (a constant rate has none to miss).
        missing = [a["label"] for a in ages if a.get("age") is None and not a.get("renewed")
                   and not a.get("constant_rate")]
        items.append({**row, "mission_id": mis["id"], "start": start, **({"no_ages": True} if no_ages else {}),
                      **({"taken_as_new": missing, "parts": len(ages)} if missing else {}),
                      "renewed": renewed, **fly(g, mis, state, age_now, rank)})
    chances = [r.get("chance") for r in items]
    together = None
    if len(items) > 1 and all(isinstance(x, (int, float)) for x in chances):
        prod = 1.0
        for x in chances:
            prod *= float(x)
        together = {"chance": prod, "note": ALL_TOGETHER_NOTE}
        as_new = [r.get("serial") or r.get("name") for r in items if r.get("taken_as_new")]
        if as_new:
            together["taken_as_new"] = as_new
    notes = ["Each item flies its own copy of the mission from its own starting state (as today: each block at "
             "its item's age now, with that copy's what-ifs)."]
    if len(copies) >= 50:
        notes.append("The first 50 built items are shown.")
    return 200, {"mission": {"id": mission["id"], "name": mission["name"]}, "unit": graph.get("unit") or "",
                 "design": design, "items": items, "all_together": together, "notes": notes}

