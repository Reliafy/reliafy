"""What each change to a maintenance workspace is, for deciding what an approval rule can hold back.

Two tables, each complete (``tests/test_maintenance_write_classes.py`` fails on one that's missing or
gone):

* :data:`ACTIONS`: every write action of the ``maintenance`` tool, which are also the API's and the
  CLI's;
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

PLAN, RECORD, WORK, SETUP, FREE, EACH = "plan", "record", "work", "setup", "free", "each"
CLASSES = (PLAN, RECORD, WORK, SETUP, FREE, EACH)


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
    "tasks": {PLAN: "create update link unlink move retire restore set_last_done set_resources"},
    "proposals": {PLAN: "accept", RECORD: "reject"},
    # Issuing a draft makes the changes it holds; until then the plan is what it was.
    "plans": {EACH: "issue_draft", RECORD: "create update retire mark_version",
              FREE: "open_draft edit_draft preview_draft withdraw_draft"},
    # The days a place works, and how early a job is raised, decide when each visit is held.
    "visits": {PLAN: "set_working_days set_non_working set_notice spread", WORK: "defer skip put_back"},
    "approvals": {FREE: "answer withdraw"},
    "work_orders": {WORK: "open update status close cancel generate labour part_used cost remove_entry check mark "
                          "raise_follow_up"},
    "failure_reports": {RECORD: "file update set_status investigate add_action update_action verify give add_note "
                                "attach detach plan_check"},
    "products": {PLAN: "build apply undo follow_design clear", RECORD: "create declare revise", FREE: "changes"},
    "packages": {PLAN: "create update add_task remove_task pause resume retire restore set_overlap", FREE: "propose"},
    # A task by use counts a point, and an alarm limit on one raises an inspection.
    "measurements": {PLAN: "update_point retire_point move_point restore_point",
                     RECORD: "add_point record void correct"},
    "signals": {PLAN: "add_band update_band add_level remove_band", RECORD: "add_snapshot",
                SETUP: "add_channel update_channel retire_channel storage_cap"},
    "locations": {PLAN: "retire restore", RECORD: "create update"},
    "parts": {RECORD: "create stock count reorder link unlink retire restore add_to_position update "
                      "update_on_position remove_listing add_component update_component remove_component set_level "
                      "set_levels import_bom build_positions"},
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
    "workspace": {SETUP: "time_zone", RECORD: "import_history"},
})

EVENTS: dict[str, str] = _by_name({
    "action": {RECORD: "recorded"},
    "approval": {FREE: "answered finished moved_on reminded requested withdrawn"},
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
    "failure_mode": {PLAN: "added assigned merged moved outcomes_set placed restored retired updated",
                     RECORD: "analysed costs_set decision_notes_merged scored"},
    "failure_report": {RECORD: "action_added action_updated check_planned checked_again confirmed filed given imported "
                               "investigated linked moved no_fault_found noted noticed status to_look_at unlinked "
                               "updated verified"},
    "fitment": {RECORD: "added corrected found_failed reinstated voided"},
    "function": {PLAN: "moved removed restored", RECORD: "added notes_set updated working_merged"},
    "functional_failure": {PLAN: "added moved removed restored updated", RECORD: "linked notes_set unlinked"},
    "group": {RECORD: "created member_added member_removed restored retired standby_set updated"},
    "interface": {RECORD: "added removed restored updated"},
    "item": {RECORD: "created fitted part_set placed removed updated", PLAN: "restored retired"},
    "item_class": {RECORD: "assigned", SETUP: "created restored retired updated"},
    "location": {RECORD: "carried created design_declared updated", PLAN: "restored retired"},
    "manufacturer": {SETUP: "created linked merged restored retired updated"},
    "meter": {RECORD: "added read"},
    "note": {RECORD: "appended"},
    "op": {EACH: "applied"},
    "operating_plan": {PLAN: "ended set"},
    "package": {PLAN: "created non_working_set notice_set overlap_set paused restored resumed retired shutdown_set "
                      "task_added task_removed updated", RECORD: "visit_cost_set"},
    "part": {RECORD: "component_added component_removed component_updated created restored retired superseded "
                     "supersession_cleared updated"},
    "part_levels": {RECORD: "set"},
    "parts": {RECORD: "interchangeable not_interchangeable"},
    "photo": {RECORD: "added linked removed unlinked updated"},
    "placement": {RECORD: "ended reinstated"},
    "plan": {RECORD: "created issued retired updated"},
    "plan_draft": {EACH: "issued", FREE: "edited opened previewed returned sent withdrawn"},
    "point": {RECORD: "added", PLAN: "moved restored retired updated"},
    "position": {PLAN: "restored retired", RECORD: "created event_logged implements model_in_use_set model_linked "
                 "model_rate_set model_relinked model_unlinked never_fails_set rbd_linked sample_cleared updated"},
    "position_part": {RECORD: "listed removed updated"},
    "proposal": {RECORD: "decided made"},
    "rcm": {PLAN: "deleted restored"},
    "reading": {RECORD: "added corrected voided"},
    "service": {WORK: "dates_set resumed stopped"},
    "signal_band": {PLAN: "limits"},
    "signal_channel": {SETUP: "added restored retired updated"},
    "signal_settings": {SETUP: "set"},
    "standard": {RECORD: "added moved notes_set removed restored updated"},
    "stock": {RECORD: "adjusted counted reorder_set"},
    "task": {PLAN: "added basis_set linked moved non_working_set notice_set on_replace_set rescheduled resources_set "
                   "restoration_set restored retired rule_set season_set shutdown_age_set support_set trigger_set "
                   "unlinked updated",
             RECORD: "cost_set visit_cost_set", WORK: "counts_from_set done_before_fit overdue_carried"},
    "trade": {SETUP: "rate_set"},
    "tree": {PLAN: "deleted restored"},
    "visit": {WORK: "deferred put_back skipped"},
    "work_order": {WORK: "cancelled check closed cost entry_removed follow_up_raised labour line_marked moved "
                         "needs_copied opened package_lines_added package_opened part_issued part_returned part_used "
                         "plan_changed status task_released uncancelled updated visit_set"},
    "workspace": {PLAN: "working_days_cleared working_days_set"},
})


def class_of(event: dict) -> set[str]:
    """What a change is, from the event that records it: one class, or, for one that carries others
    (a device's changes sent together), each of theirs."""
    cls = EVENTS[event["type"]]
    if cls != EACH:
        return {cls}
    return {c for e in event["payload"].get("events") or [] for c in class_of(e)}
