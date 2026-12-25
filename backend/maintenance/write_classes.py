"""What each change to a maintenance workspace is, for deciding what an approval rule can hold back.

Three tables, each complete (``tests/test_maintenance_write_classes.py`` fails on one that's missing or
gone):

* :data:`ACTIONS`: every write action of the ``maintenance`` tool, which are also the API's and the
  CLI's;
* :data:`ROUTES`: every route of the app that changes something, by its function's name;
* :data:`EVENTS`: every event type. Every change, whichever way it comes in (a screen, an import, a
  device sending later what it queued, an agent), is one or more of these, so this is the one that
  nothing gets past.

The classes:

* ``PLAN``: can change which maintenance is due, when, on what, or what it says to do. Taking an asset
  out of use is one: its tasks stop.
* ``RECORD``: says what's there or what happened: assets, parts, readings, failures, models, the RCM
  analysis behind a task. It can move a due date only as a fact does (a reading, work done).
* ``WORK``: carrying the work out: jobs, and time out of service.
* ``SETUP``: how the workspace is set up: names, lists, classes, approval rules.
* ``FREE``: changes no maintenance record, or is one no rule may hold back (an answer to a request).
* ``EACH``: carries others, each classed as itself.

When in doubt a change is PLAN: a rule then looks at what it touches, which costs a look; a change
classed too lightly would pass a rule unseen.
"""

from __future__ import annotations

from typing import Any, Callable, Iterator

PLAN, RECORD, WORK, SETUP, FREE, EACH = "plan", "record", "work", "setup", "free", "each"
CLASSES = (PLAN, RECORD, WORK, SETUP, FREE, EACH)
#: What a change made on a screen is kept under, as a tool's action is under its area: "app.update_task".
SCREEN_AREA = "app"


def _by_name(table: dict[str, dict[str, str]]) -> dict[str, str]:
    """``{area: {class: "names"}}`` as ``{"area.name": class}``; a name in two classes is a mistake."""
    out: dict[str, str] = {}
    for area, classes in table.items():
        for cls, names in classes.items():
            for name in names.split():
                key = f"{area}.{name}"
                if key in out:
                    raise ValueError(f"{key} is classed twice")
                out[key] = cls
    return out


ACTIONS: dict[str, str] = {"apply": EACH} | _by_name({
    "positions": {PLAN: "copy retire restore", WORK: "out_of_service in_service",
                  RECORD: "create update add_many log_event adopt_placements"},
    "fitments": {RECORD: "fit fit_empty remove move add_past void correct"},
    "items": {PLAN: "retire restore", WORK: "out_of_service in_service",
              RECORD: "create update place set_part set_attributes"},
    # A failure mode holds its tasks, and its consequence is what makes a task a safety one.
    "failure_modes": {PLAN: "add update decide add_task assign retire restore remove_function add_functional_failure "
                            "update_functional_failure remove_functional_failure undo_delete move move_function "
                            "move_functional_failure merge",
                      RECORD: "score add_function update_function add_standard update_standard remove_standard "
                              "reorder_standards move_standard split_standard link_cause unlink_cause reorder"},
    # Settling a task in its package changes the package; a restart moves a date with no work done.
    "tasks": {PLAN: "create update link unlink move retire restore set_last_done set_resources set_restarts restart "
                    "settle"},
    "proposals": {PLAN: "accept", RECORD: "reject"},
    # Issuing a draft makes the changes it holds; until then the plan is what it was.
    # Who usually does a task and how urgent it is move no date and change nothing it says to do, and each job
    # raised with them can be given to somebody else: not a plan change.
    "people": {WORK: "assign take set_priority plan hand_over", RECORD: "set_usual", SETUP: "set_rate"},
    "requests": {WORK: "raise_job link", FREE: "make decline reopen"},
    "plans": {EACH: "issue_draft", RECORD: "create update retire mark_version",
              FREE: "open_draft edit_draft preview_draft withdraw_draft"},
    # The days a place works, and how early a job is raised, decide when each visit is held.
    "trade_hours": {SETUP: "set"},
    "visits": {PLAN: "set_working_days set_non_working set_notice spread", WORK: "defer skip put_back"},
    "approvals": {FREE: "answer withdraw", EACH: "send"},
    "work_orders": {WORK: "open update status close cancel generate labour part_used cost remove_entry check mark "
                          "raise_follow_up copy link unlink correct_close reopen legal_result", RECORD: "what_failed", FREE: "close_preview"},
    # A page's address by name: nothing about the plant or the work.
    "order_views": {FREE: "save remove"},
    "stops": {WORK: "add update remove"},
    # A report proposes a change to the plan; making it is one.
    "failure_reports": {PLAN: "make_change",
                        RECORD: "file update set_status investigate add_action update_action verify give add_note "
                                "attach detach plan_check propose_change withdraw_change"},
    "products": {PLAN: "build apply undo follow_design clear", RECORD: "create declare revise", FREE: "changes"},
    "packages": {PLAN: "create update add_task remove_task pause resume retire restore set_overlap accept_limit",
                 FREE: "propose"},
    # A task by use counts a point, and an alarm limit on one raises an inspection.
    "measurements": {PLAN: "update_point retire_point move_point restore_point",
                     RECORD: "add_point record void correct meter_replaced"},
    "signals": {PLAN: "add_band update_band add_level remove_band", RECORD: "add_snapshot",
                SETUP: "add_channel update_channel retire_channel storage_cap"},
    "locations": {PLAN: "retire restore", RECORD: "create update"},
    "parts": {SETUP: "reorder",
              RECORD: "create stock count link unlink retire restore add_to_position update "
                      "update_on_position remove_listing add_component update_component remove_component set_level "
                      "set_levels import_bom build_positions"},
    # Where parts are kept and how many are set-up; what's there and what's coming are records.
    "stores": {SETUP: "set_levels set_place_store", WORK: "set_job_store plan_part",
               RECORD: "move order update_order receive undo_receipt cancel_order"},
    "reliability": {RECORD: "class_costs fit_class_model"},
    "models": {RECORD: "link unlink"},
    "topology": {PLAN: "set_duty", FREE: "generate_rbd",
                 RECORD: "connect update disconnect reconnect create_group update_group retire_group restore_group"},
    "item_classes": {RECORD: "assign apply_condition exclude_condition remove_condition",
                     SETUP: "create update set_attributes retire restore import load_starter create_condition "
                            "update_condition retire_condition restore_condition import_conditions"},
    "manufacturers": {SETUP: "create update merge retire restore link link_names"},
    "attachments": {RECORD: "set_coords remove_photo link_photo unlink_photo move_photo add_document "
                            "remove_document update_doc restore_doc update_photo clear_coords", FREE: "photo_link"},
    "workspace": {SETUP: "time_zone work_orders save_import_profile remove_import_profile", RECORD: "import_history"},
})

#: Actions of an area that only reads, and the argument that makes one write: a task then takes the
#: interval worked out, which is a plan change.
WRITES_WHEN: dict[str, str] = {"rcm.pf_interval": "save_evidence", "rcm.ff_interval": "save_evidence", "rcm.optimise": "use"}
#: What a sheet from another system holds, by its kind (imports/kinds.py, and the two with a reader of their
#: own): a plan's tasks, packages and dates, or records of what's there and what happened.
SHEETS: dict[str, str] = {"plan": PLAN, "history": RECORD, "work_orders": RECORD, "parts": RECORD, "tree": RECORD,
                          "failure_reports": RECORD}


def _of_a_plan(kind) -> bool:
    return bool(kind) and SHEETS.get(kind, PLAN) == PLAN


def _waits(restarts) -> bool:
    """Whether a close leaves a task it restarts, or did as well, past its own limit, for the visit after it.
    What the close restarts is what the plan says it does; that's somebody's choice."""
    choices = restarts.get("choices") if isinstance(restarts, dict) else None
    return isinstance(choices, dict) and WAIT in choices.values()


WAIT = "wait"  # restart_links.CHOICES
#: Arguments that make a plan change of an action that is otherwise only a record, and what of each does: the
#: hours a position runs decide when its work by use is due, a standard can be removed with the failures and
#: tasks under it, closing a job can change what the next one counts from or let a task go past its limit, and
#: a sheet can hold a plan.
PLAN_WHEN: dict[str, dict[str, Callable[[Any], bool]]] = {
    "positions.update": {"operating_plan": bool, "end_operating_plan": bool}, "failure_modes.remove_standard": {"cascade": bool},
    **dict.fromkeys(("work_orders.close", "work_orders.correct_close"), {"count_from_done": bool, "restarts": _waits}),
    "workspace.import_history": {"sheet": _of_a_plan}}
#: The same of the app's routes, by what they're given: in the address, a form or the body.
ROUTE_PLAN_WHEN: dict[str, dict[str, Callable[[Any], bool]]] = {
    **dict.fromkeys(("close_work_order", "correct_close"), PLAN_WHEN["work_orders.close"]), "import_sheet": {"kind": _of_a_plan}}


def class_of_action(do: str, args: dict) -> str | None:
    """What a tool action is; None for one that only reads."""
    if do in WRITES_WHEN:
        return PLAN if args.get(WRITES_WHEN[do]) else None
    if any(makes_one(args.get(name)) for name, makes_one in PLAN_WHEN.get(do, {}).items()):
        return PLAN
    return ACTIONS.get(do)


# By the module that declares them (routers/maintenance/), for finding one; the names are unique. A failure
# mode named in words is added as what happened is recorded, and that stays a record.
_ROUTES = _by_name({
    "positions": {PLAN: "undo_add_several add_backup undo_add_backup undo_fit_every_empty create_task create_item_task "
                        "create_location_task add_failure_mode update_failure_mode",
                  RECORD: "create_position update_position set_never_fails add_several fit fit_every_empty remove "
                          "replace add_past_fitment"},
    "failure_reports": {RECORD: "file_failure_report update_failure_report set_failure_report_status "
                                "investigate_failure_report add_corrective_action update_corrective_action "
                                "verify_failure_report", WORK: "raise_action_work_order"},
    "report_handover": {RECORD: "give_failure_report note_failure_report attach_to_failure_report "
                                "detach_from_failure_report plan_failure_report_check confirm_failure_report "
                                "move_failure_report"},
    "report_plan": {PLAN: "make_plan_change", RECORD: "propose_plan_change withdraw_plan_change"},
    "stops": {WORK: "add_stop update_stop remove_stop"},
    "restarts": {PLAN: "set_task_restarts restart_schedule", FREE: "close_preview",
                 RECORD: "replace_meter correct_meter_replacement undo_meter_replacement"},
    "task_impact": {PLAN: "settle_task", FREE: "task_change_impact plan_impact"},
    "rcm": {PLAN: "delete_function restore_rcm add_functional_failure update_functional_failure remove_standard "
                  "remove_functional_failure assign_failure_mode decide_failure_mode add_failure_mode_task "
                  "link_task_failure_mode unlink_task_failure_mode set_mode_response clear_mode_response "
                  "retire_failure_mode move_failure_mode move_function move_functional_failure merge_failure_mode "
                  "import_rcm_sheet",
            RECORD: "add_function update_function add_standard update_standard reorder_standards move_standard "
                    "split_standard link_functional_failure_cause unlink_functional_failure_cause reorder_rcm",
            EACH: "rcm_apply", FREE: "preview_rcm_sheet"},
    "intervals": {PLAN: "optimise_task_use", FREE: "optimise_task task_value schedule_dates "
                                                     "rcm_interval_on_condition rcm_interval_failure_finding"},
    "graph": {FREE: "graph_query"},
    "tasks": {PLAN: "update_task move_task retire_task retire_position",
              RECORD: "log_position_event void_fitment correct_fitment", SETUP: "set_trade_rate"},
    "documents": {RECORD: "set_class_costs set_class_replacement_cost add_document upload_document delete_document "
                          "fit_class_model"},
    "life_models": {RECORD: "add_position_mission refresh_position_mission link_position_model bayes_position_save "
                            "set_position_model_usage_rate unlink_position_model",
                    FREE: "rbd_tree_plan rbd_ages_now bayes_position preview_position_prediction preview_position_fit"},
    "imports": {PLAN: "decide_proposal", RECORD: "import_sheet import_hierarchy"},
    "sheet_imports": {SETUP: "save_import_profile remove_import_profile", FREE: "import_columns"},
    "measurements": {PLAN: "add_signal_band add_signal_level update_signal_band remove_signal_band update_point move_point",
                     RECORD: "add_point add_item_point add_location_point record_consumable_use void_reading "
                             "add_signal_snapshot record_reading correct_reading",
                     SETUP: "add_signal_channel update_signal_channel set_signal_storage_cap"},
    "interfaces": {PLAN: "set_duty", RECORD: "connect disconnect create_group update_group retire_group generate_rbd",
                   SETUP: "set_settings"},
    "products": {PLAN: "build_item apply_design undo_apply follow_design clear_design",
                 RECORD: "create_product add_design_meter remove_design_meter new_revision declare_design "
                         "save_item_readings"},
    "items": {RECORD: "create_item update_item set_item_attributes set_item_part place_item move_item adopt_placements "
                      "update_location create_location"},
    "work_orders": {WORK: "open_work_order generate_work_orders update_work_order record_work_order_readings "
                          "set_work_status log_labour add_part_used"},
    "work_order_lines": {WORK: "add_cost check_item remove_entry cancel_work_order close_work_order raise_follow_up "
                               "mark_line correct_close reopen_work_order add_legal_result"},
    "parts": {RECORD: "create_part set_part_levels import_bom add_component update_component remove_component "
                      "positions_from_structure set_part_level update_part adjust_stock count_stock count_stock_sheet "
                      "supersede_part mark_interchangeable", SETUP: "set_reorder_point"},
    "stores": {SETUP: "set_stock_levels set_place_store", WORK: "set_job_store plan_job_part",
               RECORD: "move_stock place_part_order update_part_order receive_part_order undo_part_receipt "
                       "cancel_part_order"},
    "classes": {SETUP: "create_item_class import_item_classes load_starter_item_classes update_item_class "
                       "retire_item_class", RECORD: "assign_item_class"},
    "conditions": {SETUP: "create_condition import_conditions update_condition retire_condition",
                   RECORD: "set_target_condition"},
    "manufacturers": {SETUP: "create_manufacturer link_manufacturers_by_name link_manufacturer update_manufacturer "
                             "merge_manufacturers"},
    "spares": {RECORD: "add_position_part update_position_part remove_position_part"},
    "packages": {PLAN: "create_packages create_package update_package set_package_overlap set_operating_plan "
                       "end_operating_plan add_package_task remove_package_task change_package accept_task_limit",
                 WORK: "out_of_service back_in_service"},
    "jobs": {WORK: "copy_work_order link_work_orders unlink_work_orders", RECORD: "say_what_failed",
             FREE: "add_order_view update_order_view remove_order_view"},
    "people": {WORK: "hand_over assign_work_orders take_work_order prioritise_work_orders plan_work_orders",
               RECORD: "set_usual", SETUP: "set_usual_rate"},
    "plans": {EACH: "issue_plan_draft", RECORD: "create_plan update_plan retire_plan mark_plan_version",
              FREE: "open_plan_draft edit_plan_draft preview_plan_draft withdraw_plan_draft"},
    "calendar": {SETUP: "set_trade_hours"},
    "visits": {PLAN: "set_visit_settings spread_first_dates set_working_days", WORK: "defer_visit skip_visit put_visit_back"},
    "photos": {RECORD: "add_photo delete_photo link_photo unlink_photo move_photo set_coordinates clear_coordinates"},
    "restore": {PLAN: "restore_position retire_location restore_location retire_item delete_item undelete_item "
                      "restore_item restore_task restore_failure_mode retire_point restore_point",
                RECORD: "retire_part restore_part unlink_parts update_interface reconnect restore_group "
                        "update_document restore_document update_photo",
                SETUP: "restore_item_class restore_condition retire_manufacturer restore_manufacturer"},
    "phone_upload": {FREE: "create_photo_link", RECORD: "upload_by_link answer_location"},
    "field_reports": {FREE: "report_status report_keep report_delete"},
    # Raising the job a request asks for is work, as any other job is; asking, and saying no, change nothing.
    "requests": {WORK: "raise_request_job link_request",
                 FREE: "make_request send_request_photo decline_request reopen_request"},
    "approvals": {SETUP: "add_approval_group save_approval_group remove_approval_group add_approval_rule "
                         "save_approval_rule remove_approval_rule set_stand_in remove_stand_in",
                  FREE: "try_approval answer_approval withdraw_approval ask_approval_again retry_approved"},
    # Beside the package: routers/maintenance_exports.py and routers/webhooks.py.
    "exports": {FREE: "ask"},
    "webhooks": {SETUP: "create_webhook update_webhook delete_webhook pause_webhook resume_webhook replace_webhook_secret "
                        "test_webhook"},
})
ROUTES: dict[str, str] = {name.split(".")[1]: cls for name, cls in _ROUTES.items()}
if len(ROUTES) != len(_ROUTES):
    raise ValueError("two routes share a name: a change kept until it's approved is found by it")

EVENTS: dict[str, str] = _by_name({
    "action": {RECORD: "cause_set failure_said recorded"},
    "approval": {FREE: "answered finished moved_on overtaken reminded requested withdrawn"},
    "approval_group": {SETUP: "removed saved"},
    "approval_rule": {SETUP: "removed saved"},
    "approval_stand_in": {SETUP: "removed set"},
    "capture": {RECORD: "created expired kept media_added status"},
    "class": {RECORD: "costs_set downtime_set model_fitted updated"},
    "condition": {RECORD: "applied read removed", SETUP: "created restored retired updated"},
    "condition_point": {RECORD: "added", PLAN: "updated"},
    "consumable": {RECORD: "used"},
    "coordinates": {RECORD: "cleared set"},
    "copy": {PLAN: "follow_reset"},
    "derived_point": {RECORD: "added"},
    "design": {PLAN: "applied apply_undone cleared",
               RECORD: "declared meter_added meter_removed revised template_marked"},
    "document": {RECORD: "added removed restored updated uploaded"},
    "duty": {PLAN: "changed"},
    "event": {FREE: "purged"},
    "external_id": {RECORD: "set"},
    "failure_mode": {PLAN: "added assigned merged moved outcomes_set placed restored retired updated",
                     RECORD: "analysed costs_set decision_notes_merged scored"},
    # plan_made says a report's change was made; the change is its own events.
    "failure_report": {RECORD: "action_added action_updated check_planned checked_again closed_without_check confirmed "
                               "filed given imported investigated linked moved no_fault_found noted noticed plan_made plan_proposed plan_withdrawn "
                               "status to_look_at unlinked updated verified"},
    "fitment": {RECORD: "added corrected found_failed reinstated voided"},
    "function": {PLAN: "moved removed restored", RECORD: "added notes_set updated working_merged"},
    "functional_failure": {PLAN: "added moved removed restored updated", RECORD: "linked notes_set unlinked"},
    "group": {RECORD: "created member_added member_removed restored retired standby_set updated"},
    "import": {EACH: "applied"},
    "import_profile": {SETUP: "removed saved"},
    "interface": {RECORD: "added removed restored updated"},
    "item": {RECORD: "created fitted part_set placed removed updated", PLAN: "restored retired"},
    "item_class": {RECORD: "assigned", SETUP: "created restored retired updated"},
    "location": {SETUP: "store_set", RECORD: "carried created design_declared updated", PLAN: "restored retired"},
    "manufacturer": {SETUP: "created linked merged restored retired updated"},
    "meter": {RECORD: "added read"},
    "note": {RECORD: "appended"},
    "op": {EACH: "applied"},
    "operating_plan": {PLAN: "ended set"},
    "order_view": {FREE: "removed saved"},
    "package": {PLAN: "created non_working_set notice_set overlap_set paused restored resumed retired shutdown_set "
                      "task_added task_limit_accepted task_limit_reopened task_removed updated", RECORD: "usual_set visit_cost_set"},
    "part": {RECORD: "component_added component_removed component_updated created restored retired superseded "
                     "supersession_cleared updated"},
    "part_levels": {RECORD: "set"},
    "part_order": {RECORD: "cancelled changed placed receipt_undone received"},
    "parts": {RECORD: "interchangeable not_interchangeable"},
    "photo": {RECORD: "added linked removed unlinked updated"},
    "placement": {RECORD: "ended reinstated"},
    "plan": {RECORD: "created issued retired updated"},
    "plan_draft": {EACH: "issued", FREE: "edited opened previewed returned sent withdrawn"},
    "point": {RECORD: "added meter_replaced meter_replacement_corrected meter_replacement_undone",
              PLAN: "moved restored retired updated"},
    "position": {PLAN: "restored retired", RECORD: "created event_logged implements model_in_use_set model_linked "
                 "model_rate_set model_relinked model_unlinked never_fails_set rbd_linked sample_cleared updated"},
    "position_part": {RECORD: "listed removed updated"},
    "proposal": {RECORD: "decided made"},
    "rcm": {PLAN: "deleted restored"},
    "reading": {RECORD: "added corrected voided"},
    "request": {WORK: "linked raised", FREE: "declined made reopened"},
    "restart": {PLAN: "links_set"},
    "schedule": {PLAN: "restarted"},
    "service": {WORK: "dates_set resumed stopped"},
    "signal_band": {PLAN: "limits"},
    "signal_channel": {SETUP: "added restored retired updated"},
    "signal_settings": {SETUP: "set"},
    "standard": {RECORD: "added moved notes_set removed restored updated"},
    "stock": {RECORD: "adjusted counted moved used_before_count", SETUP: "kept reorder_set"},
    "stop": {WORK: "added changed removed"},
    # What a checklist line asks for, and the limits an answer is judged by, are what the work says to do.
    "task": {PLAN: "added basis_set checklist_answers_set counts_from_set linked moved non_working_set notice_set on_replace_set rescheduled resources_set "
                   "restoration_set restored retired rule_set season_set shutdown_age_set support_set trigger_set "
                   "unlinked updated",
             RECORD: "cost_set usual_set visit_cost_set", WORK: "credited done_before_fit done_for overdue_carried"},
    "trade": {SETUP: "hours_set rate_set"},
    "tree": {PLAN: "deleted restored"},
    "visit": {WORK: "covered deferred joined put_back skipped"},
    "work_order": {RECORD: "imported",
                   WORK: "assigned cancelled check close_reworded closed copied cost entry_removed follow_up_raised labour "
                         "labour_by legal_answered line_answered line_marked linked line_taken_off moved needs_copied opened package_lines_added package_opened part_issued part_planned "
                         "part_returned part_used plan_changed priority_set reopened status store_set task_released "
                         "uncancelled unlinked updated visit_set"},
    "workspace": {PLAN: "working_days_cleared working_days_set"},
    "workspace_settings": {SETUP: "set"},
})


def class_of_route(name: str, given: dict) -> str:
    """What a route is, by its function's name and what it was given; one that isn't classed is taken for a
    plan change."""
    body = given.get("body")
    said = {**given, **body} if isinstance(body, dict) else given
    if any(makes_one(said.get(k)) for k, makes_one in ROUTE_PLAN_WHEN.get(name, {}).items()):
        return PLAN
    return ROUTES.get(name, PLAN)


#: What records something that happened, and the argument that says on which day: left out, it's today.
DAY_OF: dict[str, str] = {
    **dict.fromkeys(("work_orders.close", "work_orders.labour", "work_orders.part_used", "fitments.fit",
                     "fitments.remove", "fitments.move", "items.place", "measurements.record",
                     "measurements.meter_replaced", "parts.stock", "parts.count", "stores.move", "stores.order", "stores.receive",
                     "positions.log_event", "work_orders.check", "stops.add"), "on"),
    "positions.out_of_service": "start", "items.out_of_service": "start", "tasks.restart": "on"}
#: The app's own that say a day in their body.
_DAY_IN_BODY = frozenset({f"{SCREEN_AREA}.close_work_order", f"{SCREEN_AREA}.restart_schedule", f"{SCREEN_AREA}.replace_meter"})


def as_said(change: dict, today: str) -> dict:
    """A change as it's kept until somebody agrees to it, ``{do, args}``: what happened today still did then."""
    do, args = change["do"], change["args"]
    if do in _DAY_IN_BODY:
        body = args["body"]
        if body.get("reading"):  # a restart from a reading finds its day
            return change
        return {**change, "args": {**args, "body": {**body, "on": body.get("on") or today}}}
    day = DAY_OF.get(do)
    if day is None or args.get(day) or args.get("at") or args.get("reading"):
        return change
    return {**change, "args": {**args, day: today}}


#: What an event of a plan change can set and still be a record: the order things are listed in, and what a
#: failure does, in words.
RECORD_FIELDS: dict[str, frozenset] = {
    "failure_mode.updated": frozenset({"order", "effects"}), "functional_failure.updated": frozenset({"order"})}


def _as_the_plan_says(type: str, payload: dict) -> bool | None:
    """Of a restart, and of a job credited with a task it did as well: whether it does what the plan already
    says it does. None: another event."""
    if type not in ("schedule.restarted", "task.credited"):
        return None
    return (payload.get("cause") or {}).get("kind") in ("task", "replacement", "also_did", "covered", "joined") and payload.get("choice") != WAIT


def leaves(event: dict) -> Iterator[tuple[str, str]]:
    """``(type, class)`` of a change, from the event that records it; of each it carries, for one that carries
    others (a device's changes sent together)."""
    type, payload = event["type"], event["payload"]
    cls = EVENTS[type]
    if cls == EACH:
        for e in payload.get("events") or []:
            yield from leaves(e)
    else:
        aside = type in RECORD_FIELDS and set(payload.get("changes") or ["?"]) <= RECORD_FIELDS[type]
        planned = _as_the_plan_says(type, payload)
        yield type, RECORD if aside else cls if planned is None else WORK if planned else PLAN


def class_of(event: dict) -> set[str]:
    """The classes a change is, from the event that records it."""
    return {cls for _, cls in leaves(event)}
