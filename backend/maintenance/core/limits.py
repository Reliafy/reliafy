"""Ceilings per organisation."""

from __future__ import annotations

from backend import config


# ---- limits --------------------------------------------------------------------
# Generous ceilings, per organisation, so one workspace's use stays within what
# a shared process holds comfortably.

SHORT_TEXT = 200  # names, titles, tags, serials
LONG_TEXT = 4000  # descriptions, notes, instructions, reasons
MAX_NOTES = 5 * LONG_TEXT  # an item's or work order's notes, grown by appended lines
BASIS_TEXT = 5 * LONG_TEXT  # the working behind a function's performance standard (Markdown)
# A function's notes and rationale hold the working behind its performance
# standard too (they replaced the separate working, Nov 2026): room for both.
FUNCTION_NOTES = 25_000
WORKING_LINE = "Working"  # the line between a function's notes and the working read with them
DECISION_LINE = "Decision"  # the line between a failure mode's notes and its old decision notes read with them
BASIS_PREVIEW = 240  # characters of that working in the bulk RCM read
NOTE_HISTORY = 20  # earlier versions of a note kept on the node (the log keeps every one)
_LONG_FIELDS = {"description", "operating context", "notes", "note", "instructions", "reason"}

MAX_COPY_NODES = 500  # positions, failure modes and tasks made by one copy
MAX_LOCATION_POSITIONS = 500  # positions listed on one location (the counts are of all)
MAX_LIST = 100  # ids or entries given in one request
MAX_PEOPLE_PER_JOB = 10  # on one work order, the lead included
MAX_JOBS_AT_ONCE = 200  # work orders ticked and changed together
MAX_CAUSES = 50  # lower functional failures one functional failure results from
MAX_POSITIONS = 20_000
MAX_ITEMS = 50_000
MAX_LOCATIONS = 20_000
MAX_TASKS = 100_000
MAX_PHOTOS = 5_000
MAX_PART_LISTINGS = 100_000  # entries on positions' parts lists
MAX_PARTS_EACH = 200  # on one position's parts list
MAX_PART_ORDERS = 50_000  # orders for parts, open and done
MAX_EVENTS = 1_000_000
MAX_READINGS_PER_DAY = 500_000  # automated readings stored, per organisation per day (UTC)
WRITES_PER_MINUTE = config.MAINTENANCE_WRITES_PER_MINUTE  # changes started, per organisation per minute (600)
MAX_ITEM_CLASSES = 5_000
MAX_CLASS_DEPTH = 10  # levels in the item class tree
MAX_CLASS_ATTRIBUTES = 50  # a class's own (its subclasses add theirs)
MAX_CHOICE_OPTIONS = 50
MAX_MANUFACTURERS = 10_000
MAX_ALIASES = 50  # on one manufacturer
MAX_CONDITIONS = 2_000
MAX_CONDITION_DEPTH = 6  # levels in the condition register
MAX_CONDITIONS_EACH = 100  # applied to or excluded on one location, position, item or connection
MAX_REPORTS = 20_000  # failure reports
MAX_ACTIONS_PER_REPORT = 50  # corrective actions on one failure report
MAX_NOTES_PER_REPORT = 200  # dated notes on one failure report
MAX_LINKS_PER_REPORT = 50  # analyses attached to one failure report
MAX_WHYS = 7  # lines in a failure report's "five whys"
MAX_REPORT_LIST = 500  # failure reports in one list read

MAX_AMOUNT = 1e12  # readings, costs, quantities
MAX_CALENDAR_DAYS = 100 * 365.25  # a task interval of at most 100 years
MAX_USE_INTERVAL = 1e7  # hours, cycles, km...
_DAYS_PER = {"days": 1.0, "weeks": 7.0, "months": 30.4375, "years": 365.25}
EARLIEST_DAY, LATEST_DAY = "1900-01-01", "2199-12-31"
