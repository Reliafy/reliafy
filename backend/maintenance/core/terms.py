"""The fixed word lists of the maintenance domain: statuses, kinds, units."""

from __future__ import annotations

from backend.maintenance import rcm_decisions


# A read scoped to a row that holds no tasks or packages (an item, a unit): an empty answer.
_NO_TASKS = object()

# Outcomes that schedule a task; the others (run to failure, redesign,
# accept) give a failure mode with no task.
SCHEDULED_OUTCOMES = {
    "fixed_interval": "Replace or restore",
    "failure_finding": "Failure-finding check",
    "on_condition": "Condition check",
}
CALENDAR_UNITS = ("days", "weeks", "months", "years")
ACTION_KINDS = ("replace", "repair", "inspect", "other")
FINDINGS = ("ok", "degraded", "found_failed")
WORK_ORDER_TYPES = ("preventive", "corrective", "inspection", "other")
OPEN_STATUSES = ("open", "planned", "in_progress", "waiting")
# A work order that is finished with: the history.
DONE_STATUSES = ("closed", "cancelled")
END_REASONS = ("failure", "planned", "other")
# Where a task added by hand comes from: the maker's manual, a law or standard,
# the organisation's own practice, or something else. (A task from an RCM
# decision shows as "rcm".)
TASK_SOURCES = ("manual", "oem", "statutory", "other")
# How well a historical date is known (passed through on past fitments).
DATE_PRECISIONS = ("exact", "month", "year", "estimated")
# Failure reports (Nov 2026): a report moves reported → investigating →
# corrective_action → verifying → closed, or is rejected (not a failure, or a
# duplicate), or ends as no fault found (a removal the test found nothing wrong
# with: kept as a removal, never counted as a failure). The first four are open. Its consequence uses the RCM vocabulary,
# so a report compares with its failure mode's decision.
REPORT_STATUSES = ("reported", "investigating", "corrective_action", "verifying", "closed", "rejected",
                   "no_fault_found")
OPEN_REPORT_STATUSES = REPORT_STATUSES[:4]
REPORT_STATUS_WORDS = {"reported": "Reported", "investigating": "Investigating",
                       "corrective_action": "Corrective action", "verifying": "Verifying", "closed": "Closed",
                       "rejected": "Rejected", "no_fault_found": "No fault found"}
# The statuses whose report never counts as a failure (life data, repeat checks).
NOT_FAILURE_STATUSES = ("rejected", "no_fault_found")


def counts_as_failure(report: dict) -> bool:
    """Whether a failure report counts as a failure: not rejected, not found without fault, and not just
    something to look at that nobody has confirmed as one."""
    return report.get("status") not in NOT_FAILURE_STATUSES and not report.get("to_look_at")


REPORT_CONSEQUENCES = rcm_decisions.CONSEQUENCES + (rcm_decisions.HIDDEN_ALIAS,)
ROOT_CAUSE_CATEGORIES = ("design", "material", "installation", "operation", "maintenance", "wear", "environment",
                         "unknown", "other")
VERIFICATION_RESULTS = ("worked", "not_worked", "unclear")
ACTION_STATUSES = ("open", "done", "dropped")
REPORT_SORTS = ("newest", "oldest", "status", "consequence", "position")
