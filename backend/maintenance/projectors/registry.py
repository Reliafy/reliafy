"""The projector registry: event type -> the function that projects it, assembled once, and a
device's change applied whole (it runs the projector of each event inside it)."""

from __future__ import annotations

from backend.maintenance import (
    failure_costs as _failure_costs, purge as _purge, restart as _restart, restart_links as _restart_links, meter_swap as _meter_swap,
    restoration as _restoration,
    shutdowns as _shutdowns, supporting as _supporting, task_costs as _task_costs, task_season as _task_season,
    visit_costs as _visit_costs, package_overlap as _package_overlap, visit_moves as _visit_moves,
    plan_dates as _plan_dates, working_days as _working_days, service_return as _service_return, job_needs as _job_needs,
    part_returns as _part_returns, close_corrections as _close_corrections, follow_ups as _follow_ups, legal_results as _legal_results,
    checklist_answers as _checklist_answers,
    stops as _stops, action_causes as _action_causes, workspace_settings as _workspace_settings,
    job_lines as _job_lines, report_plan as _report_plan,
    assigned as _assigned, part_orders as _part_orders, stock_places as _stock_places,
    failure_said as _failure_said, package_limits as _package_limits, plan_drafts as _plan_drafts, plan_jobs as _plan_jobs, plans as _plans,
    visits_meet_work as _visits_meet_work, work_calendar as _work_calendar, job_copy as _job_copy, job_links as _job_links, order_views as _order_views,
)
from backend.maintenance.approvals import PROJECTORS as _APPROVAL_PROJECTORS
from backend.maintenance.captures import PROJECTORS as _CAPTURE_PROJECTORS
from backend.maintenance.work_requests import PROJECTORS as _REQUEST_PROJECTORS
from backend.maintenance.imports import events as _import_events, profiles as _import_profiles
from backend.maintenance.position_models import PROJECTORS as _POSITION_MODEL_PROJECTORS
from backend.maintenance.products import PROJECTORS as _PRODUCT_PROJECTORS
from backend.maintenance.rcm_delete import PROJECTORS as _RCM_DELETE_PROJECTORS
from backend.maintenance.signals import PROJECTORS as _SIGNAL_PROJECTORS
from backend.maintenance.store import GraphStore
from backend.maintenance.tree_delete import PROJECTORS as _TREE_DELETE_PROJECTORS
from backend.maintenance.design_apply import PROJECTORS as _DESIGN_APPLY_PROJECTORS
from backend.maintenance.projectors.report_handover import PROJECTORS as _REPORT_HANDOVER_PROJECTORS
from backend.maintenance.design_meters import PROJECTORS as _DESIGN_METER_PROJECTORS
from backend.maintenance.projectors.classes_conditions import (
    _condition_applied, _condition_created, _condition_removed, _item_class_created, _link,
    _manufacturer_created, _manufacturer_merged,
)
from backend.maintenance.projectors.failure_reports import (
    _failure_report_action_added, _failure_report_action_updated, _failure_report_filed, _failure_report_imported,
    _failure_report_closed_without_check, _failure_report_investigated, _failure_report_no_fault_found, _failure_report_status,
    _failure_report_updated, _failure_report_verified,
)
from backend.maintenance.projectors.notes import (
    _coordinates_cleared, _failure_mode_added, _failure_mode_merged, _fitment_added, _fitment_corrected,
    _fitment_found_failed, _flag, _interface_updated, _item_fitted, _item_placed, _item_removed, _note_appended,
    _part_supersession_cleared, _parts_not_interchangeable, _patch, _patch_noted, _task_overdue_carried, _unflag,
    _work_order_cancelled,
)
from backend.maintenance.projectors.packages import (
    _back_in_service, _out_of_service, _package_created, _package_paused, _package_resumed, _package_task_added,
    _package_task_removed, _package_updated, _work_order_line_marked, _work_order_package_lines_added, _work_order_package_opened,
    _work_order_task_released,
)
from backend.maintenance.projectors.positions import (
    _item_created, _location_created, _position_created, _position_never_fails_set, _position_updated,
)
from backend.maintenance.projectors.rcm import (
    _failure_mode_assigned, _failure_mode_decision_notes_merged, _failure_mode_placed, _function_added,
    _function_updated, _function_working_merged, _functional_failure_added, _functional_failure_linked,
    _functional_failure_unlinked, _functional_failure_updated, _notes_set, _standard_added, _standard_moved,
    _standard_removed,
)
from backend.maintenance.projectors.rcm_moves import (
    _failure_mode_moved, _function_moved, _functional_failure_moved, _point_moved, _task_moved,
    _work_order_moved,
)
from backend.maintenance.projectors.records import (
    _class_costs_set, _class_model_fitted, _class_updated, _consumable_used, _coordinates_set, _document_added,
    _document_uploaded, _duty_changed, _group_created, _group_member, _group_standby_set, _interface_added,
    _part_created, _part_superseded, _parts_interchangeable, _photo_added, _photo_linked, _photo_removed,
    _photo_unlinked, _position_part_listed, _proposal_decided, _proposal_made, _stock_adjusted, _stock_counted,
    _stock_reorder_set,
)
from backend.maintenance.projectors.structure import (
    _component_added, _component_removed, _component_updated, _part_levels_set,
)
from backend.maintenance.projectors.tasks import (
    _action_recorded, _failure_mode_outcomes_set, _operating_plan_ended, _operating_plan_set, _point_added,
    _position_event_logged, _reading_added, _reading_corrected, _reading_voided, _task_added, _task_linked,
    _task_rescheduled, _task_resources_set, _task_rule_set, _task_trigger_set, _task_unlinked, _task_updated,
    _work_order_check, _work_order_closed, _work_order_entry, _work_order_opened, _work_order_status,
)


def op_node_id(op_id: str) -> str:
    """The id of the node that remembers a device's change by the id the device gave it."""
    return f"op:{op_id}"


def _op_applied(s: GraphStore, org: str, p: dict) -> None:
    """op.applied: one change a device queued and sent later (sync.py), as the events
    it comes to, in order. One event in the log, so it is recorded whole or not at
    all; and its op_id is remembered on a SyncOp node, so the same change sent again
    (a lost answer, two sends that crossed) is recognised: the first one in the log
    counts and a later one changes nothing."""
    nid = op_node_id(p["op_id"])
    if s.node(org, nid) is not None:
        return
    for e in p["events"]:
        PROJECTORS[e["type"]](s, org, e["payload"])
    s.put_node(org, nid, "SyncOp", {
        "op_id": p["op_id"], "apply_id": p["apply_id"], "device_id": p.get("device_id"),
        "device_seq": p.get("device_seq"), "command": p["command"], "on": p["on"],
        "device_time": p.get("device_time"), "ref": p.get("ref") or {}, "events": len(p["events"]),
    })


PROJECTORS = {
    "position.created": _position_created,
    "position.updated": _position_updated,
    "position.never_fails_set": _position_never_fails_set,
    "location.created": _location_created,
    "item.created": _item_created,
    "item.placed": _item_placed,
    "item.fitted": _item_fitted,
    "item.removed": _item_removed,
    "fitment.added": _fitment_added,
    "failure_mode.added": _failure_mode_added,
    "failure_mode.updated": _patch,
    "failure_mode.merged": _failure_mode_merged,
    "task.added": _task_added,
    "task.updated": _task_updated,
    # When it next falls due, set by hand: then every interval after (Nov 2026).
    "task.rescheduled": _task_rescheduled,
    # One task may prevent several failure modes, and a mode may have several tasks.
    "task.linked": _task_linked,
    "task.unlinked": _task_unlinked,
    # Raised by an event as well as (or instead of) its interval, and the events logged.
    "task.trigger_set": _task_trigger_set,
    "task.rule_set": _task_rule_set,
    "operating_plan.set": _operating_plan_set,
    "operating_plan.ended": _operating_plan_ended,
    # What each task needs to be done (LSA): labour, tools, spares, consumables, access, method.
    "task.resources_set": _task_resources_set,
    "position.event_logged": _position_event_logged,
    "work_order.opened": _work_order_opened,
    "action.recorded": _action_recorded,
    "work_order.closed": _work_order_closed,
    "item.updated": _patch_noted,
    "task.retired": _flag("retired"),
    "position.retired": _flag("retired"),
    "fitment.voided": _flag("voided"),
    "fitment.corrected": _fitment_corrected,
    "work_order.updated": _patch_noted,
    "work_order.cancelled": _work_order_cancelled,
    "location.updated": _patch,
    "point.added": _point_added,
    "point.updated": _patch,
    "reading.added": _reading_added,
    "meter.added": _point_added,
    "meter.read": _reading_added,
    "reading.voided": _reading_voided,
    "reading.corrected": _reading_corrected,
    "note.appended": _note_appended,
    "class.costs_set": _class_costs_set,
    "class.model_fitted": _class_model_fitted,
    "class.updated": _class_updated,
    "document.added": _document_added,
    "document.removed": _flag("removed"),
    "document.uploaded": _document_uploaded,
    "proposal.made": _proposal_made,
    "proposal.decided": _proposal_decided,
    "interface.added": _interface_added,
    "interface.removed": _flag("retired"),
    "group.created": _group_created,
    "group.updated": _patch,
    "group.member_added": _group_member(True),
    "group.member_removed": _group_member(False),
    "group.retired": _flag("retired"),
    "duty.changed": _duty_changed,
    "group.standby_set": _group_standby_set,
    "position.rbd_linked": _patch,
    "condition_point.added": _point_added,
    "condition_point.updated": _patch,
    "condition.read": _reading_added,
    "part.created": _part_created,
    "part.updated": _patch,
    "part.superseded": _part_superseded,
    "parts.interchangeable": _parts_interchangeable,
    "stock.adjusted": _stock_adjusted,
    "stock.reorder_set": _stock_reorder_set,
    "stock.counted": _stock_counted,
    "position_part.listed": _position_part_listed,
    "position_part.updated": _patch,
    "position_part.removed": _flag("removed"),
    "work_order.status": _work_order_status,
    "work_order.labour": _work_order_entry("Labour"),
    "work_order.part_used": _work_order_entry("PartUse"),
    # A consumable added at a position (Nov 2026: the Measurements tab's consumable rows).
    "consumable.used": _consumable_used,
    "work_order.cost": _work_order_entry("Cost"),
    "work_order.entry_removed": _flag("removed"),
    "work_order.check": _work_order_check,
    "photo.added": _photo_added,
    "photo.removed": _photo_removed,
    "photo.linked": _photo_linked,
    "photo.unlinked": _photo_unlinked,
    "coordinates.set": _coordinates_set,
    "item_class.created": _item_class_created,
    "item_class.updated": _patch,
    "item_class.retired": _flag("retired"),
    "item_class.assigned": _link("CLASSED_AS", "item_class_id"),
    "item.part_set": _link("OF_PART", "part_id"),
    "manufacturer.created": _manufacturer_created,
    "manufacturer.updated": _patch,
    "manufacturer.merged": _manufacturer_merged,
    "manufacturer.linked": _link("MADE_BY", "manufacturer_id"),
    "condition.created": _condition_created,
    "condition.updated": _patch,
    "condition.retired": _flag("retired"),
    "condition.applied": _condition_applied,
    "condition.removed": _condition_removed,
    # Product structure (#435).
    "part_levels.set": _part_levels_set,
    "part.component_added": _component_added,
    "part.component_updated": _component_updated,
    "part.component_removed": _component_removed,
    # RCM on the positions: the functions a position performs, how each fails, and
    # the failure modes that cause it; a failure mode's analysis (effects, notes,
    # consequence and decision, with the evidence behind it); a mode taken out.
    "function.added": _function_added,
    "function.updated": _function_updated,
    "function.removed": _flag("removed"),
    "function.notes_set": _notes_set,
    "function.working_merged": _function_working_merged,
    "standard.notes_set": _notes_set,
    "functional_failure.notes_set": _notes_set,
    "functional_failure.added": _functional_failure_added,
    "functional_failure.updated": _functional_failure_updated,
    "functional_failure.removed": _flag("removed"),
    # A function's performance standards, as a list.
    "standard.added": _standard_added,
    "standard.updated": _patch,
    "standard.removed": _standard_removed,
    # A standard to another function, alone (its failures stay where they are).
    "standard.moved": _standard_moved,
    "failure_mode.assigned": _failure_mode_assigned,
    "failure_mode.analysed": _patch,
    "failure_mode.decision_notes_merged": _failure_mode_decision_notes_merged,
    # A combination of tasks: every outcome of the decision, each with its task
    # ([{outcome, task_id}], the first the decision's own; [] when it's one again).
    "failure_mode.outcomes_set": _failure_mode_outcomes_set,
    # FME(C)A: a mode's scores and criticality figures (fmea.FIELDS; None clears one).
    "failure_mode.scored": _patch,
    # A mode directly under a function, no functional failure between (or under none).
    "failure_mode.placed": _failure_mode_placed,
    "failure_mode.retired": _flag("retired"),
    # A functional failure caused by another on the same tree (or no longer).
    "functional_failure.linked": _functional_failure_linked,
    "functional_failure.unlinked": _functional_failure_unlinked,
    # Moved to another position (with what goes with each).
    "function.moved": _function_moved,
    "failure_mode.moved": _failure_mode_moved,
    "task.moved": _task_moved,
    "work_order.moved": _work_order_moved,
    "point.moved": _point_moved,
    # A functional failure under another function (same position or another).
    "functional_failure.moved": _functional_failure_moved,
    # Taking the rest of the tree out of use (history kept), and bringing anything
    # retired or removed back; the edits that had no event before.
    "location.retired": _flag("retired"),
    "item.retired": _flag("retired"),
    "part.retired": _flag("retired"),
    "manufacturer.retired": _flag("retired"),
    "point.retired": _flag("retired"),
    "position.restored": _unflag("retired"),
    "location.restored": _unflag("retired"),
    "item.restored": _unflag("retired"),
    "task.restored": _unflag("retired"),
    "failure_mode.restored": _unflag("retired"),
    "part.restored": _unflag("retired"),
    "manufacturer.restored": _unflag("retired"),
    "point.restored": _unflag("retired"),
    "item_class.restored": _unflag("retired"),
    "condition.restored": _unflag("retired"),
    "group.restored": _unflag("retired"),
    "interface.restored": _unflag("retired"),
    "document.restored": _unflag("removed"),
    "interface.updated": _interface_updated,
    "document.updated": _patch,
    "photo.updated": _patch,
    "coordinates.cleared": _coordinates_cleared,
    "part.supersession_cleared": _part_supersession_cleared,
    "parts.not_interchangeable": _parts_not_interchangeable,
    # Work packages (Nov 2026): tasks done on one visit, raising one work order.
    "package.created": _package_created,
    "package.updated": _package_updated,
    "package.task_added": _package_task_added,
    "package.task_removed": _package_task_removed,
    "package.paused": _package_paused,
    "package.resumed": _package_resumed,
    "package.retired": _flag("retired"),
    "package.restored": _unflag("retired"),
    "work_order.package_opened": _work_order_package_opened,
    "work_order.package_lines_added": _work_order_package_lines_added,
    "work_order.task_released": _work_order_task_released,
    "work_order.line_marked": _work_order_line_marked,
    # A position or an item out of service until a date (Nov 2026).
    "service.stopped": _out_of_service,
    "service.resumed": _back_in_service,
    # Failure reports (Nov 2026): the loop from a failure to its closure, on the report node.
    "failure_report.filed": _failure_report_filed,
    "failure_report.imported": _failure_report_imported,
    "failure_report.updated": _failure_report_updated,
    "failure_report.status": _failure_report_status,
    "failure_report.no_fault_found": _failure_report_no_fault_found,
    "failure_report.closed_without_check": _failure_report_closed_without_check,
    "failure_report.investigated": _failure_report_investigated,
    "failure_report.action_added": _failure_report_action_added,
    "failure_report.action_updated": _failure_report_action_updated,
    "failure_report.verified": _failure_report_verified,
    # One change sent by a device that works offline, whole or not at all (Nov 2026).
    "op.applied": _op_applied,
}


PROJECTORS.update(_SIGNAL_PROJECTORS)
# A failure report passed between people (Dec 2026): who has it, notes, attached analyses, the planned check.
PROJECTORS.update(_REPORT_HANDOVER_PROJECTORS)
# Products (Nov 2026): design trees and the items built from them (products.py).
PROJECTORS.update(_PRODUCT_PROJECTORS)
# Design changes reaching built items (Dec 2026, design_apply.py).
PROJECTORS.update(_DESIGN_APPLY_PROJECTORS)
# The counters a design gives each item built from it (Dec 2026, design_meters.py).
PROJECTORS.update(_DESIGN_METER_PROJECTORS)
# Deleting a branch of the tree and undoing it (Nov 2026, tree_delete.py).
PROJECTORS.update(_TREE_DELETE_PROJECTORS)
# Deleting an RCM row with everything under it and undoing it (Nov 2026, rcm_delete.py).
PROJECTORS.update(_RCM_DELETE_PROJECTORS)
# Life models attached to positions (Nov 2026, position_models.py).
PROJECTORS.update(_POSITION_MODEL_PROJECTORS)
# Field reports (Nov 2026, captures.py): notes, photos and sound from the field.
PROJECTORS.update(_CAPTURE_PROJECTORS)
# How urgent what they ask for is, and what became of it (Dec 2026, work_requests.py).
PROJECTORS.update(_REQUEST_PROJECTORS)
# What a task costs each time (typed, or from its LSA at trade rates; Nov 2026, task_costs.py).
PROJECTORS.update(_task_costs.PROJECTORS)
# What a fixed-interval task leaves the item as (Kijima restoration, every Nth a replacement), how
# its interval is counted, its age limit at a shutdown; and shutdown packages (Nov 2026,
# restoration.py, shutdowns.py).
PROJECTORS.update(_restoration.PROJECTORS)
# A supporting task: it keeps the item on its life (Nov 2026, supporting.py).
PROJECTORS.update(_supporting.PROJECTORS)
PROJECTORS.update(_failure_costs.PROJECTORS)
PROJECTORS.update(_restart.PROJECTORS)
# A task's season and excluded dates (Dec 2026, task_season.py).
PROJECTORS.update(_task_season.PROJECTORS)
# A task's line taken off a work order that hasn't started (Dec 2026, job_lines.py).
PROJECTORS.update(_job_lines.PROJECTORS)
# A change to the plan proposed on a failure report's action (Dec 2026, report_plan.py).
PROJECTORS.update(_report_plan.PROJECTORS)
PROJECTORS.update(_visit_costs.PROJECTORS)
PROJECTORS.update(_shutdowns.PROJECTORS)
# How a top package's visits relate to others on its asset (Dec 2026, package_overlap.py).
PROJECTORS.update(_package_overlap.PROJECTORS)
PROJECTORS.update(_package_limits.PROJECTORS)
# What the next one counts from (Dec 2026, plan_dates.py).
PROJECTORS.update(_plan_dates.PROJECTORS)
# Visits put off and skipped, and working days and notice (Dec 2026, visit_moves.py, working_days.py).
PROJECTORS.update(_visit_moves.PROJECTORS)
# Visits covered by a bigger package's, and done at one (Dec 2026, visits_meet_work.py).
PROJECTORS.update(_visits_meet_work.PROJECTORS)
PROJECTORS.update(_working_days.PROJECTORS)
# What tasks' dates do when something comes back into service (Dec 2026, service_return.py).
PROJECTORS.update(_service_return.PROJECTORS)
# What the work needs, copied onto a job when it's raised (Dec 2026, job_needs.py), and parts taken from
# stock on a job going back when their line is removed (part_returns.py).
PROJECTORS.update(_job_needs.PROJECTORS)
PROJECTORS.update(_part_returns.PROJECTORS)
# A closed job opened again, and its close put right (Dec 2026, close_corrections.py).
PROJECTORS.update(_close_corrections.PROJECTORS)
# Who inspected work required by law, with what result (Dec 2026, legal_results.py).
PROJECTORS.update(_legal_results.PROJECTORS)
# Where parts are kept and moved between, and parts on order (Dec 2026, stock_places.py, part_orders.py).
PROJECTORS.update(_stock_places.PROJECTORS | _part_orders.PROJECTORS)
# The repair job raised for a closed job's finding, once (Dec 2026, follow_ups.py).
PROJECTORS.update(_follow_ups.PROJECTORS)
# What a checklist's lines ask for, and the answers given on a job (Dec 2026, checklist_answers.py).
PROJECTORS.update(_checklist_answers.PROJECTORS)
# When an asset was stopped, on a job or a failure report (Dec 2026, stops.py).
PROJECTORS.update(_stops.PROJECTORS)
# Why something failed, said at the close of the job that fixed it (Dec 2026, action_causes.py).
PROJECTORS.update(_action_causes.PROJECTORS)
# What failed, said or put right on a job that's closed (Dec 2026, failure_said.py).
PROJECTORS.update(_failure_said.PROJECTORS)
# Whether the workspace uses work orders (Dec 2026, workspace_settings.py).
PROJECTORS.update(_workspace_settings.PROJECTORS)
# Restarts: links between tasks, restarts by a job or by hand, "This also did" (Dec 2026, restart_links.py).
PROJECTORS.update(_restart_links.PROJECTORS)
# A counter's meter replaced: its use goes on from the old one's (Dec 2026, meter_swap.py).
PROJECTORS.update(_meter_swap.PROJECTORS)
# A team's approval groups, rules and requests (Dec 2026, approvals/).
PROJECTORS.update(_APPROVAL_PROJECTORS)
# Plan records and their versions, drafts of changes written in one go, and what a change does to jobs
# already raised (Dec 2026, plans.py, plan_drafts.py, plan_jobs.py).
PROJECTORS.update(_plans.PROJECTORS | _plan_drafts.PROJECTORS | _plan_jobs.PROJECTORS)
# The hours a week each trade has (Dec 2026, work_calendar.py).
PROJECTORS.update(_work_calendar.PROJECTORS)
# Who does the work, who usually does it, how urgent it is, and hours by a member (Dec 2026, assigned.py).
PROJECTORS.update(_assigned.PROJECTORS)
# A job copied, jobs linked to each other, and the Orders page's saved views (Dec 2026, job_copy.py,
# job_links.py, order_views.py).
PROJECTORS.update(_job_copy.PROJECTORS | _job_links.PROJECTORS | _order_views.PROJECTORS)

# Records the walkthroughs found wrong (Nov 2026): an inspection's found-failed finding on
# the fitment it found (its life-data row is interval censored from the last good check),
# and a task overdue when it went into a package (it stays overdue until done).
PROJECTORS.update({
    "fitment.found_failed": _fitment_found_failed,
    "task.overdue_carried": _task_overdue_carried,
})

# Sheets from other systems (Dec 2026, imports/): a whole sheet as one event, the mappings kept
# by name, and another system's id on something already here.
PROJECTORS.update(_import_events.PROJECTORS)
PROJECTORS.update(_import_profiles.PROJECTORS)

# Events erased at a workspace owner's request (Nov 2026, purge.py): the number stays, the
# content goes, and the projector does nothing.
PROJECTORS.update(_purge.PROJECTORS)
