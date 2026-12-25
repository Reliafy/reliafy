"""The maintenance tool's actions on jobs beyond their own work (job_copy.py, job_links.py, job_sheets.py,
order_views.py, failure_said.py): what each takes, and its text. Kept beside the other areas' tables (mcp_tables.py), which reads
them from here."""

from __future__ import annotations

#: Added to the work orders' own table.
WORK_ORDERS: dict[str, tuple[str, str, str]] = {
    "copy": ("work_order_id", "title due planned_for notes", """A new job like this one, open or done: same asset, words,
        steps (none answered), permits, tools, parts, priority and people; title and notes left out: as they are there;
        due and planned_for left out: none. It's for none of its tasks: closing it renews nothing and it isn't a
        plan's visit."""),
    "link": ("work_order_id other_id how", "", """Link two jobs; each shows the other (get.work_order related). how:
        waits_for (this one waits for the other; starting it sooner is warned about, not stopped), same_cause, or
        repair_from (this one repairs what the other found; one a job)."""),
    "unlink": ("work_order_id other_id how", "", """Take a link off, how as related says it (waited_for_by and repair are the
        same links from the other job). One raised from a finding stays."""),
    "correct_close": ("work_order_id reason", "on actions notes readings not_done restarts count_from_done legal", """Put a wrong
        close right: the day it was done, what was done, the closing notes. Give only what was wrong, as close takes it
        (actions: the whole list as it should have been); the rest stays. What was fitted, last done, readings, restarts,
        visits, parts and lives all follow, and get.work_order corrections keeps the first version. reason: why, asked of
        the user. Refused, naming what stands in the way, when something recorded since rests on the close (the item it
        fitted came out again, the next visit is done); nothing rests on notes or legal (each task given is that task's
        whole answer, the others stay). What failed alone: what_failed."""),
    "legal_result": ("work_order_id legal", "", """On a closed job, say what its close left out about work required by law:
        who inspected it, the result, the certificate's number, the day it runs out (get.work_order legal: missing). Only
        what's blank; to change what was said, correct_close. The certificate itself: attachments.add_document with
        target_id the work order."""),
    "reopen": ("work_order_id reason", "", """Open a job again that was closed by mistake: all its close did is undone and
        it's open as it was before. Refused as correct_close is. Close it again with close."""),
    "what_failed": ("work_order_id", "action_id failure_mode_id failure_mode_text position_id reason", """Say what failed on a
        closed job, or put it right: it counts as if it had been said at the close (failure ranking, Performance, life
        data), and the job keeps what it said before. failure_mode_id or failure_mode_text ("" when it isn't known after
        all); get.work_order what_failed.can lists what it can be said of: action_id when there's more than one,
        position_id when its position_id is null. reason, a replacement's: failure or planned. Ask which it was; never
        guess from the notes. what_failed.out_of_date then names the models to refit: tell the user. The daily run refits
        a class's model once it counts a failure more, and no other."""),
}
ORDER_VIEWS: dict[str, tuple[str, str, str]] = {
    "save": ("", "name tab filters everyone view_id", """Keep a tab of the Orders page and its filters by name, for me or
        for everyone. tab: open (default), due or closed. filters: open: {location, kind: task|package|hand|law, q, person,
        priority}; due: {location, q, days, weeks}; closed: {q, person, priority}. person as people_data.work_orders
        takes it: 'me' is whoever opens the view. view_id: change that one, only what's given."""),
    "remove": ("view_id", "", "Take a saved view away. No job changes."),
}
JOB_DATA: dict[str, tuple[str, str, str]] = {
    "sheets": ("", "work_order_ids start end on trade person priority late", """What a printed job shows, for up to 50 in
        the order they'd be done: work_order_ids, or the open jobs planned (else due) from start to end, narrowed as
        calendar.show is, with those whose day has gone when late (left out: when today is one of the days). more: how
        many it left out; visits: visits on those days with no job yet. Each: get.work_order's instructions, checklist,
        needs and related, with parts by store and shelf. To print: the app's
        /maintenance/work-orders/<id>/print."""),
    "views": ("", "", "The Orders page's saved views: mine and everyone's."),
    "legal_work": ("", "location_id show q limit offset", """Every task required by law, overdue first: which law, what it's
        on, how often, last_done, last (the job: who inspected it, result, certificate number, the day it runs out, files),
        failed (the last result given was a fail), missing (who, result, proof), next_due, overdue. show: overdue, failed,
        missing or run_out (the certificate); counts has how many of each. limit: default 100, at most 500."""),
}
#: Not in the maintenance tool's listing (its action list is full): guide topic run names them.
GUIDE_ONLY = frozenset({*(f"work_orders.{name}" for name in WORK_ORDERS), *(f"order_views.{name}" for name in ORDER_VIEWS),
                        *(f"job_data.{name}" for name in JOB_DATA)})
#: Hidden and refused while a workspace uses no work orders (every work_orders action is already).
WORK_MANAGEMENT = frozenset(x for x in GUIDE_ONLY if not x.startswith("work_orders."))
#: These only read, or are done on their own: each reads what the log has of the job since.
NOT_IN_A_BATCH = frozenset({*(f"job_data.{name}" for name in JOB_DATA), "work_orders.correct_close", "work_orders.reopen"})
