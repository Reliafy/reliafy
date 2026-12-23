"""The guide topic on bringing another system's sheets in (``maintenance guide`` topic import;
mcp_guide.py lists the topics)."""

IMPORT_TOPIC = ("Bring another system's records in: mappings, codes, dates, ids, sending it again.", """\
Bringing another system's records in: maintenance workspace.import_history.
- Rows, or a file: rows for a small sheet; for a file, change upload_create (purpose dataset, a CSV or .xlsx), PUT \
it to the url, get upload to read its headings and first rows, then pass upload_id. At most 5000 rows at a time.
- sheet history (default), one row per item per position: position (a path, 'Plant 1 > Unit 2 > Feed pump'; levels \
that don't exist are made), position_id, class, item, external_id, serial, manufacturer, model, part_number, fitted, \
removed (blank: still fitted), failed, failure_mode. A row with only a position makes just that position.
- Headings in the app's own words need nothing. For others give a mapping (profile): columns {field: heading}, values \
{field: {code: meaning}} for a column of codes, date_format. Example: {"columns": {"position": "Functional Loc.", \
"fitted": "Start-up date", "failed": "Damage code"}, "values": {"failed": {"B01": "yes", "PM02": "no", "*": "no"}}, \
"date_format": "day_first"}. "*" is every code not listed; without it an unlisted code is refused, so ask the user \
what it means rather than guess. A field set to "" isn't read; one left out goes by its usual names.
- Keep it for next time: maintenance workspace.save_import_profile (name, columns, values, date_format), then \
profile = the name. maintenance list.import_profiles gives those saved and every field of each kind of sheet.
- Dates are days in the workspace's time zone; a time with an offset is the day it was there. 03/04/2021 can be two \
days, so it's refused unless date_format, or another date in the sheet, says which way round it is. A month or a \
year alone keeps that precision. A date to come is refused.
- Ids: position_id and external_id are the other system's own ids. They're kept on the position and the item (get \
and search show them) and find them again after a rename. Map them whenever the sheet has them.
- Sending it again: a row whose id, or without one the same position, item and fitted date, is already here changes \
nothing (already_there); nothing here is ever written over. What the sheet says differently is in notes: correct it \
by hand if the sheet is right.
- Dry run first (the default): show the user new, already_there, read_as (which heading fed which field, and the \
ones not read) and notes. Any problem refuses the whole sheet, listed by row and column.""")
