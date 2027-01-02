"""The guide topic on bringing another system's sheets in (``maintenance guide`` topic import;
mcp_guide.py lists the topics)."""

IMPORT_TOPIC = ("Bring another system's records in: mappings, codes, dates, ids, sending it again.", """\
Bringing another system's records in: maintenance workspace.import_history.
- Rows, or a file: rows for a small sheet; for a file, change upload_create (purpose dataset, a CSV or .xlsx), PUT \
it to the url, get upload to read its headings and first rows, then pass upload_id. At most 5000 rows at a time.
- sheet history (default), one row per item per position: position (a path, 'Plant 1 > Unit 2 > Feed pump'; levels \
that don't exist are made), position_id, class, item, external_id, serial, manufacturer, model, part_number, fitted, \
removed (blank: still fitted), failed, failure_mode. A row with only a position makes just that position.
- Other sheets, in this order (each finds its position by path, id or tag, and refuses one that isn't here: bring \
the history or the tree in first):
  - parts: part_number, name, manufacturer, unit, cost, currency, store, on_hand, reorder_point, keep_up_to, shelf, critical, position \
(where it's a spare: it goes on that parts list), external_id. A row per part, or per part per store. Stores are \
made; stock already recorded here is left.
  - plan: position or item, name, interval ("3 months", "500 h or 6 months", "first Monday of every month", "1 March \
every year") with unit, also_interval and also_unit when they have columns of their own, source (manual, oem, \
statutory, other), last_done, next_due, counts_from (done: the day it was done, the default; plan: \
the plan's dates), package, trade, instructions, reference, external_id. The next date follows \
from last_done, or is next_due. Tasks of one package share its visits; one whose dates don't fit stays on its own, \
and notes say so.
  - work_orders: closed and still open ones on one sheet. position, item or place (a location), title, type, status, \
opened, closed, done, notes, external_id. A row with a closing date is closed; status says how far along the others are \
(open, planned, in_progress, waiting; cancelled ones are left out), and one with neither comes in open.
    Closed: failed, failure_mode, replaced, new_serial, hours, cost. A failure that was replaced ends that item's life as a \
failure, and joins the removal already here if the history has it; one that wasn't is a repair. They link to no task and \
change no due date. Ask what the action codes mean, so replaced is right: it decides the life data.
    Open: due, planned, priority, assignee (a member by name or email, a group by name, else kept as typed: notes name them), \
trade, task (a planned task's id or name, or a package's name). One that names a task is linked to it, so generate raises no \
second one; if its work order is open already, that one takes the old number (matched). A due date after the task's own isn't \
taken: use visits.defer after. A package's becomes its next visit. Bring the plan in before the work orders.
    All get the app's own numbers.
- Headings in the app's own words need nothing. For others give a mapping (profile): columns {field: heading}, values \
{field: {code: meaning}} for a column of codes, date_format. Example: {"columns": {"position": "Functional Loc.", \
"fitted": "Start-up date", "failed": "Damage code"}, "values": {"failed": {"B01": "yes", "PM02": "no", "*": "no"}}, \
"date_format": "day_first"}. "*" is every code not listed; without it an unlisted code is refused, so ask the user \
what it means rather than guess. A field set to "" isn't read; one left out goes by its usual names.
- Keep it for next time: maintenance workspace.save_import_profile (name, columns, values, date_format), then \
profile = the name. maintenance list.import_profiles gives those saved and every field of each kind of sheet.
- Dates are days in the workspace's time zone; a time with an offset is the day it was there. 03/04/2021 can be two \
days, so it's refused unless date_format, or another date in the sheet, says which way round it is. A month or a \
year alone keeps that precision. A date to come is refused, but for due and planned.
- Ids: position_id and external_id are the other system's own ids. They're kept on the position and the item (get \
and search show them) and find them again after a rename. Map them whenever the sheet has them.
- Sending it again: a row whose id, or without one the same position, item and fitted date (work orders: position, \
title and closing day, or opening day while open; parts: number and maker; plan: position and name), is already here \
changes nothing (already_there). Two things are news. An item still fitted here whose row now has a removed date is \
taken out (removals), as a failure if the row says so. A work order open here that the sheet has closed is closed on \
that day (closed_here), unless work is recorded on it here, it's a package's visit, or closing needs approval: then \
it's left open. Nothing else here is written over: what the sheet says differently is in notes, to correct by hand if \
the sheet is right.
- Dry run first (the default): show the user new, already_there, read_as (which heading fed which field, and the \
ones not read) and notes. Any problem refuses the whole sheet, listed by row and column.""")
