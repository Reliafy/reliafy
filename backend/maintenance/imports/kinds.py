"""The kinds of sheet that can come in: what one row is, and its fields (fields.py says what a
field is). Each has a module that checks its rows and puts them through the app's methods:
history.py, orders.py (with open_orders.py for the ones still open), parts.py, plan.py.
"""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid
from backend.maintenance.imports.fields import Field, Kind

_YES = ("yes", "y", "true", "1", "x")
_NO = ("no", "n", "false", "0")

POSITION_ID = Field(
    "position_id", "Position ID", "The position's own id in the other system (its functional location code). Kept "
    "on the position, and how a later import finds it again.",
    aliases=("position external id", "external position id"),
    hints=("functional location id", "floc id", "position id", "location id", "functional location code", "floc code",
           "location code"))

HISTORY = Kind(
    "history", "History", "one item fitted at one position, from the day it went in to the day it came out", (
        Field("position", "Position", "Where it was fitted, as a path from the top: Plant 1 > Unit 2 > Feed pump. "
              "Levels that don't exist are made.",
              aliases=("position", "position path", "path", "functional location", "floc", "asset",
                       "equipment position"),
              hints=("functional loc", "functional location description", "location description", "location path",
                     "technical object", "installed at", "location", "hierarchy")),
        POSITION_ID,
        Field("class", "Position class", "What kind of position it is, to compare like with like (Centrifugal pump).",
              aliases=("class", "position class", "type", "equipment class"),
              hints=("object type", "objecttype", "equipment type", "equipment category", "asset type", "classification")),
        Field("item", "Item", "What was fitted: its name or description.",
              aliases=("item", "equipment", "component", "unit", "item name"),
              hints=("equipment description", "asset description", "description of technical object",
                     "item description", "description", "asset name")),
        Field("external_id", "Item ID", "The item's own id in the other system (its equipment or asset number). Kept "
              "on the item, and how a later import finds it again.",
              aliases=("external id", "item external id", "external item id"),
              hints=("equipment number", "equipment no", "equipment id", "equipment", "asset number", "assetnum", "asset no",
                     "asset id", "item id", "id")),
        Field("serial", "Serial number", "The item's serial number.",
              aliases=("serial", "serial number", "serial no", "sn"),
              hints=("serialnum", "manufacturer serial number", "manufacturers serial number", "manufserialno",
                     "serial nr")),
        Field("manufacturer", "Manufacturer", "Who made it.", aliases=("manufacturer", "make", "brand", "oem"),
              hints=("manufacturer of asset", "vendor", "mfr")),
        Field("model", "Model", "Its model.", aliases=("model", "model number"),
              hints=("model no", "model type", "manufacturer model number")),
        Field("part_number", "Part number", "The item's part number.",
              aliases=("part number", "part no", "part", "pn"),
              hints=("material", "material number", "itemnum", "stock code", "manufacturer part number")),
        Field("fitted", "Fitted", "The day it went in (a month or a year if that's all that's known).", "date",
              aliases=("fitted", "installed", "install date", "fitted on", "in service", "start"),
              hints=("installation date", "installdate", "date installed", "start up date", "start date", "valid from",
                     "commissioned", "commissioning date", "in service date")),
        Field("removed", "Removed", "The day it came out. Blank: it's still fitted.", "date",
              aliases=("removed", "removal date", "removed on", "out of service", "end"),
              hints=("date removed", "dismantled", "dismantling date", "valid to", "end date", "date out",
                     "out of service date", "removed date")),
        Field("failed", "Failed", "Whether it came out because it failed. A column of codes works too: say which "
              "codes mean it failed.", "choice",
              aliases=("failed", "failure", "failed?", "removed because it failed", "reason"),
              hints=("reason for removal", "removal reason", "reason code", "failure code", "failurecode", "damage code",
                     "problem code", "problemcode", "activity code", "activity type", "breakdown", "movement type",
                     "status"),
              words={"yes": ("yes", "y", "true", "1", "failed", "failure", "fail"),
                     "no": ("no", "n", "false", "0", "planned", "preventive", "pm", "upgrade")}, blank="no",
              answers={"yes": "It failed", "no": "It didn't fail"}),
        Field("failure_mode", "Failure mode", "How it failed. Added to the position's failure modes.",
              aliases=("failure mode", "mode", "cause", "failure cause"),
              hints=("damage", "damage text", "damage description", "failure description", "problem", "cause text",
                     "cause code", "failure code description")),
    ), needs=("position", "position_id"),
    needs_text="There's no position column (a path like 'House > Pool > Pump').",
    counts=(("positions_created", "position", "positions"), ("items_created", "item", "items"),
            ("fitments", "fitment", "fitments"), ("removals", "removal since", "removals since"),
            ("failures", "failure", "failures"), ("ids_added", "ID to what was here", "IDs to what was here")))

_WHERE = "Its path (Plant 1 > Unit 2 > Feed pump), its own ID in the other system, or its tag. It must be here already."

OPEN_ONES, CLOSED_ONES = "For the ones still open", "For the closed ones"

#: What the usual systems call how far along a work order is. An approved or released one is ready to do,
#: and not started; what it was called there is kept on it (open_orders.py).
STATUS_WORDS = {
    "open": ("open", "new", "raised", "created", "reported", "requested", "logged", "backlog", "to do", "not started",
             "wappr", "waiting for approval", "waiting on approval", "awaiting approval", "pending approval", "crtd",
             "outstanding"),
    "planned": ("planned", "scheduled", "approved", "released", "ready", "ready to schedule", "assigned", "issued", "appr",
                "wsch", "waiting to be scheduled", "rel", "schd", "dispatched"),
    "in_progress": ("in progress", "inprg", "in process", "started", "under way", "underway", "work in progress", "wip",
                    "partially complete", "partially completed", "pcnf"),
    "waiting": ("waiting", "on hold", "hold", "wmatl", "waiting on material", "waiting for material", "waiting for materials",
                "waiting for parts", "waiting on parts", "awaiting parts", "parts on order", "wpcond",
                "waiting on plant condition", "waiting for plant condition", "waiting for access", "awaiting access", "paused",
                "suspended"),
    "closed": ("closed", "close", "complete", "completed", "comp", "finished", "done", "teco", "technically completed",
               "clsd", "cnf", "confirmed", "resolved"),
    "cancelled": ("cancelled", "canceled", "can", "cancel", "rejected", "void", "voided", "deleted", "abandoned"),
}


def _orders_said(report: dict, done: bool) -> str:
    """How many closed work orders and how many open ones come in, and what else the sheet came to."""
    closed, still = report["closed_orders"], report["open_orders"]
    parts = [*([f"{closed:,} closed {'work order' if closed == 1 else 'work orders'}"] if closed else []),
             *([f"{still:,} open {'one' if closed and still == 1 else 'ones' if closed else 'work order' if still == 1 else 'work orders'}"]
               if still else [])]
    said = [f"{'Brought' if done else 'Brings'} in {' and '.join(parts)}." if parts else "No new work orders."]
    if n := report["already_there"]:
        said.append(f"{n:,} {'is' if n == 1 else 'are'} here already.")
    if n := report["matched"]:
        took = f"it {'took' if done else 'takes'} the old number" if n == 1 else f"they {'took' if done else 'take'} their old numbers"
        said.append(f"{n:,} {'is' if n == 1 else 'are'} open here already, raised from the plan: {took}.")
    if n := report["closed_here"]:
        said.append(f"{'Closed' if done else 'Closes'} {n:,} that {'was' if done and n == 1 else 'were' if done else 'is' if n == 1 else 'are'}"
                    " open here.")
    if n := report["left_out"]:
        said.append(f"{n:,} cancelled {'one is' if n == 1 else 'ones are'} left out.")
    return " ".join(said)


WORK_ORDERS = Kind(
    "work_orders", "Work orders", "one work order, closed or still open", (
        Field("external_id", "Work order number", "Its number in the other system. Kept on it, and how a later import "
              "finds it again. It gets one of the app's own numbers too.",
              aliases=("work order", "work order number", "work order no", "wo", "wo number", "wo no", "external id",
                       "order number"),
              hints=("wonum", "order", "order no", "job number", "job no", "id", "number")),
        Field("position", "Position", f"Where the work is, or was done. {_WHERE}",
              aliases=("position", "position path", "path", "functional location", "floc", "position id"),
              hints=("functional loc", "location", "asset", "assetnum", "asset number", "technical object",
                     "location code", "functional location code")),
        Field("item", "Item", "The item worked on: its ID or its serial number. Needed only without a position.",
              aliases=("item", "item id", "serial", "serial number", "equipment"),
              hints=("equipment number", "equipment no", "asset number", "assetnum", "serial no")),
        Field("place", "Place", "The location it's on, for work on a place and not on one thing there: its name, or its path "
              "(Site > Building). Read only for a row with no position and no item. It must be here already.",
              aliases=("place", "work location"), hints=("site", "area", "building", "room", "location name")),
        Field("status", "Status", "Closed, or still open and how far along. A row with a closing date is closed; one with no "
              "closing date and no status comes in as open.", "choice",
              aliases=("status", "work order status", "wo status", "order status", "job status"),
              hints=("system status", "user status", "state", "stage", "progress"),
              words=STATUS_WORDS,
              answers={"open": "Open: nothing done yet", "planned": "Planned: ready to do, not started",
                       "in_progress": "In progress", "waiting": "Waiting (parts or access)", "closed": "Closed",
                       "cancelled": "Cancelled: leave it out"}),
        Field("type", "Type", "What kind of work it was. A column of codes works: say what each means.", "choice",
              aliases=("type", "work order type", "work type", "order type"),
              hints=("worktype", "activity type", "maintactivtype", "maintenance activity type", "activity code",
                     "category", "wo type"),
              words={"preventive": ("preventive", "preventative", "planned", "scheduled", "pm", "routine",
                                    "preventive maintenance", "planned maintenance"),
                     "corrective": ("corrective", "reactive", "breakdown", "unplanned", "repair", "emergency", "cm",
                                    "corrective maintenance", "breakdown maintenance"),
                     "inspection": ("inspection", "inspect", "check", "condition monitoring"),
                     "other": ("other", "modification", "improvement", "project")},
              answers={"preventive": "Preventive", "corrective": "Corrective", "inspection": "Inspection",
                       "other": "Other work"}),
        Field("title", "Title", "The work order's title or short description.",
              aliases=("title", "description", "short text", "summary", "work order description", "work order title"),
              hints=("order description", "wo description", "job description", "order short text")),
        Field("notes", "Notes", "What the job asks for: its long description. On a closed one it goes above what was done.",
              aliases=("job notes", "instructions", "work instructions", "details"),
              hints=("job details", "scope", "scope of work", "work description", "problem description")),
        Field("opened", "Opened", "The day it was raised.", "date",
              aliases=("opened", "opened on", "raised", "raised on", "date opened", "date raised"),
              hints=("created on", "created", "reported date", "reportdate", "report date", "basic start date",
                     "start date", "actual start", "actstart", "bas start date", "notification date")),
        Field("closed", "Closed", "The day the work was finished. A row without one is still open. It isn't the day it should "
              "be finished: that's Due.",
              "date",
              aliases=("closed", "closed on", "completed", "completed on", "date closed", "date completed", "finished"),
              hints=("completion date", "actual finish", "actfinish", "actual finish date", "actual release date",
                     "finish date", "technical completion", "close date", "end date")),
        Field("due", "Due", "The day it should be finished by.", "date",
              aliases=("due", "due date", "due on", "due by", "required by", "target date"),
              hints=("target finish", "targcompdate", "target completion date", "required end", "required end date",
                     "basic finish date", "basic fin date", "bas fin date", "latest finish", "deadline", "needed by",
                     "scheduled finish", "schedfinish"), group=OPEN_ONES),
        Field("planned", "Planned date", "The day it's planned to be done.", "date",
              aliases=("planned date", "planned for", "planned on", "scheduled for", "scheduled date", "planned start"),
              hints=("scheduled start", "schedstart", "sched start", "scheduled start date", "basic start date",
                     "bas start date", "target start", "targstartdate"), group=OPEN_ONES),
        Field("priority", "Priority", "How urgent it is.", "choice",
              aliases=("priority", "work order priority", "wo priority"),
              hints=("wopriority", "urgency", "priority text", "priority code", "importance"),
              words={"urgent": ("urgent", "emergency", "critical", "very high", "immediate", "1 very high", "1 emergency",
                                "1 urgent", "1 critical"),
                     "high": ("high", "2 high"),
                     "normal": ("normal", "medium", "moderate", "standard", "routine", "3 medium", "3 normal"),
                     "low": ("low", "very low", "minor", "4 low")},
              answers={"urgent": "Urgent", "high": "High", "normal": "Normal", "low": "Low"}, group=OPEN_ONES),
        Field("assignee", "Assigned to", "Who has it: the name or email of somebody in the team, or the name of one of its "
              "groups. Any other name is kept as typed.",
              aliases=("assigned to", "assignee", "assigned", "who has it"),
              hints=("lead", "person responsible", "pers responsible", "responsible person", "responsible", "technician",
                     "assigned technician", "craftsperson", "crew", "persongroup", "person group", "owner group", "owner"),
              group=OPEN_ONES),
        Field("trade", "Trade", "Who may do the work: electrician, fitter.",
              aliases=("trade", "craft"),
              hints=("main work center", "main work centre", "main workctr", "main work ctr", "work center", "work centre",
                     "discipline", "skill"), group=OPEN_ONES),
        Field("task", "Planned task", "The planned task it's for, or the package it's a visit of: its ID in the other "
              "system, or its name here. The app then doesn't raise a second work order for the same visit.",
              aliases=("planned task", "task", "task id", "task name", "package", "work package"),
              hints=("pmnum", "pm number", "pm no", "maintenance plan", "maintenance item", "maintitem",
                     "maint item", "job plan"), group=OPEN_ONES),
        Field("done", "What was done", "The closing notes. On one still open, they go in its notes.",
              aliases=("what was done", "work done", "closing notes", "completion notes", "done", "notes"),
              hints=("long text", "confirmation text", "comments", "remarks", "action taken", "resolution", "remedy",
                     "long description", "failure remarks"), group=CLOSED_ONES),
        Field("failed", "Failed", "Whether the thing had failed. Without this column, corrective work that names a "
              "failure mode is read as a failure.", "choice",
              aliases=("failed", "failure", "failed?", "breakdown"),
              hints=("breakdown indicator", "functional failure", "failure indicator", "equipment failure"),
              words={"yes": (*_YES, "failed", "failure", "breakdown"), "no": (*_NO, "ok")},
              answers={"yes": "It had failed", "no": "It hadn't failed"}, group=CLOSED_ONES),
        Field("failure_mode", "Failure mode", "How it failed. Added to the position's failure modes.",
              aliases=("failure mode", "failure cause"),
              hints=("damage text", "damage", "problem", "cause", "damage code text", "failure description",
                     "problem code", "damage code", "cause text", "failure code", "failurecode", "cause code"),
              group=CLOSED_ONES),
        Field("replaced", "Replaced", "Whether the item was replaced. When it had failed too, its life ends there, as a "
              "failure; without this, a failure is read as repaired where it was.", "choice",
              aliases=("replaced", "replaced?", "item replaced"),
              hints=("action code", "remedy code", "activity", "activity code", "action", "repair or replace"),
              words={"yes": (*_YES, "replaced", "replace", "replacement", "changed out", "exchanged", "renewed"),
                     "no": (*_NO, "repaired", "repair", "adjusted", "cleaned", "inspected", "none")},
              answers={"yes": "The item was replaced", "no": "It wasn't replaced"}, group=CLOSED_ONES),
        Field("new_serial", "New serial number", "The serial number of the item that went in, when one was replaced.",
              aliases=("new serial", "new serial number", "serial fitted", "serial number fitted"),
              hints=("replacement serial number", "installed serial number", "serial in"), group=CLOSED_ONES),
        Field("hours", "Labour hours", "Hours worked, all people together.", "number",
              aliases=("labour hours", "labor hours", "hours", "hours worked", "man hours"),
              hints=("actual work", "actual hours", "actual labour hours", "actual labor hours", "actlabhrs",
                     "total hours", "work"), group=CLOSED_ONES),
        Field("cost", "Cost", "What it cost in all, in the currency the workspace's costs are in.", "number",
              aliases=("cost", "total cost"),
              hints=("actual cost", "actual costs", "total actual costs", "total act costs", "acttotalcost",
                     "actual total cost"), group=CLOSED_ONES),
    ), needs=("position", "item", "place"),
    needs_text="There's no column that says where the work was done (a position, an item or a place).",
    one_of=("closed", "status"),
    counts=(("failures", "failure", "failures"), ("replacements", "replacement", "replacements"),
            ("items_created", "item", "items")),
    said=_orders_said)

PARTS = Kind(
    "parts", "Parts and stock", "one part, or one part in one store", (
        Field("external_id", "Part ID", "The part's own ID in the other system, when that isn't its part number. Kept on "
              "the part, and how a later import finds it again.",
              aliases=("external id", "part id", "external part id"),
              hints=("material", "material number", "itemnum", "item number", "stock code", "item code", "item id",
                     "id", "inventory number")),
        Field("part_number", "Part number", "The maker's or your own number for it.",
              aliases=("part number", "part no", "part", "pn"),
              hints=("manufacturer part number", "manufacturer part no", "mfr part number", "modelnum", "model number",
                     "material", "material number", "itemnum", "item number", "stock code")),
        Field("name", "Description", "What it is.",
              aliases=("description", "name", "part name", "part description"),
              hints=("material description", "item description", "short text", "text")),
        Field("manufacturer", "Manufacturer", "Who makes it. The part number and the maker together find a part again.",
              aliases=("manufacturer", "maker", "make", "brand", "oem"), hints=("vendor", "mfr", "supplier")),
        Field("unit", "Unit", "What it's counted in: each, m, litres.", aliases=("unit", "uom", "unit of measure"),
              hints=("base unit of measure", "base unit", "issue unit", "issueunit", "bun")),
        Field("cost", "Unit cost", "What one costs.", "number", aliases=("unit cost", "cost", "price", "unit price"),
              hints=("standard price", "moving average price", "moving price", "average cost", "avgcost", "stdcost", "standard cost",
                     "map", "last cost")),
        Field("currency", "Currency", "The cost's currency, as three letters (AUD). One for the whole sheet.",
              aliases=("currency", "currency code"), hints=("crcy", "curr")),
        Field("store", "Store", "Where it's kept: a location's name, or its path. One that isn't here is made.",
              aliases=("store", "storeroom", "stock location", "store location"),
              hints=("storage location", "warehouse", "stores", "location", "plant", "storage loc", "sloc")),
        Field("on_hand", "On hand", "How many are in that store now.", "number",
              aliases=("on hand", "quantity on hand", "qty on hand", "stock", "stock on hand", "quantity"),
              hints=("unrestricted", "unrestricted stock", "current balance", "curbal", "balance", "qty", "soh",
                     "available")),
        Field("reorder_point", "Reorder point", "Order more at this many.", "number",
              aliases=("reorder point", "reorder level", "minimum stock", "min stock"),
              hints=("minlevel", "minimum", "min", "min level", "minimum quantity", "rop")),
        Field("keep_up_to", "Keep up to", "When ordering more, order enough to have this many. 0 is read as not set.",
              "number", aliases=("keep up to", "maximum stock", "max stock"),
              hints=("maxlevel", "maximum", "max", "max level", "maximum stock level", "maximum quantity",
                     "order up to")),
        Field("shelf", "Shelf", "Where in the store it is: a rack, a bin.",
              aliases=("shelf", "bin", "bin location", "storage bin"), hints=("binnum", "bin number", "rack", "aisle")),
        Field("critical", "Critical", "Whether it's a critical spare. With the position it's for, it goes on that "
              "position's parts list as one.", "choice", aliases=("critical", "critical spare", "critical?"),
              hints=("criticality", "abc indicator", "abc", "insurance spare", "critical part"),
              words={"yes": (*_YES, "critical", "insurance"), "no": (*_NO, "not critical", "non critical")},
              answers={"yes": "Critical", "no": "Not critical"}, blank="no"),
        Field("position", "Used at", f"The position it's a spare for. {_WHERE}",
              aliases=("used at", "position", "used on", "functional location"),
              hints=("where used", "functional loc", "asset", "equipment", "installed at")),
    ), needs=("part_number", "external_id"), needs_text="There's no column with the part's number.",
    counts=(("parts_created", "part", "parts"), ("stores_created", "store", "stores"),
            ("stocked", "stock quantity", "stock quantities"), ("reorder_points", "reorder point", "reorder points"),
            ("levels", "shelf or level", "shelves and levels"),
            ("listed", "parts list entry", "parts list entries"), ("ids_added", "ID to what was here",
                                                                   "IDs to what was here")))

PLAN = Kind(
    "plan", "Maintenance plan", "one task: what's done, where and how often", (
        Field("external_id", "Task ID", "The task's own ID in the other system. Kept on it, and how a later import finds "
              "it again.", aliases=("external id", "task id", "external task id"),
              hints=("pmnum", "pm number", "maintenance item", "maintenance plan", "maintitem", "maintplan", "plan",
                     "pm id", "id", "item")),
        Field("position", "Position", f"Where it's done. {_WHERE}",
              aliases=("position", "position path", "path", "functional location", "floc", "position id"),
              hints=("functional loc", "location", "asset", "assetnum", "asset number", "technical object",
                     "location code")),
        Field("item", "Item", "For a task that goes with one item wherever it's fitted (a calibration): the item's ID or "
              "serial number, with no position.", aliases=("item", "item id", "serial", "serial number"),
              hints=("equipment", "equipment number", "equipment no"), words_to="position"),
        Field("name", "Task", "What's done.",
              aliases=("task", "task name", "description", "task description", "name"),
              hints=("maintenance item text", "maintenance item description", "item text", "short text",
                     "job plan description",
                     "pm description", "task list description", "operation short text")),
        Field("interval", "How often", "The number (3), or the number and its unit (3 months, 500 h), or a rule: monthly, "
              "first Monday of every month, 1 March every year.",
              aliases=("interval", "frequency", "how often", "every"),
              hints=("cycle", "maintenance cycle", "cycle length", "period", "freq", "cycle text")),
        Field("unit", "Unit", "The interval's unit, when it has a column of its own: days, weeks, months, years, hours.",
              aliases=("unit", "interval unit", "frequency unit"),
              hints=("frequnit", "cycle unit", "unit of cycle", "uom", "period unit")),
        Field("also_interval", "Or every", "A second limit, whichever comes first: 500 h or 6 months.",
              aliases=("or every", "second interval", "also every", "also interval"),
              hints=("meter interval", "meter frequency", "second cycle", "counter interval")),
        Field("also_unit", "Or every: unit", "The second limit's unit, when it has a column of its own.",
              aliases=("or every unit", "second interval unit", "second unit", "also unit"),
              hints=("meter unit", "meter interval unit", "counter unit")),
        Field("source", "Source", "Where the task comes from. A column of codes works: say what each means.", "choice",
              aliases=("source", "task source"), hints=("reason", "basis", "origin", "regulatory", "category"),
              words={"manual": ("manual", "own", "own practice", "in house", "site", "experience"),
                     "oem": ("oem", "manufacturer", "maker", "vendor", "manufacturers manual", "maker s manual"),
                     "statutory": ("statutory", "legal", "law", "regulatory", "regulation", "compliance", "standard"),
                     "other": ("other",)},
              answers={"manual": "Your own practice", "oem": "The maker's manual", "statutory": "A law or standard",
                       "other": "Somewhere else"}, blank="manual"),
        Field("last_done", "Last done", "The day it was last done. The next is counted from it.", "date",
              aliases=("last done", "last completed", "last done on", "last completion"),
              hints=("last completion date", "laststartdate", "lastcompdate", "last date", "last performed",
                     "completion date")),
        Field("next_due", "Next due", "The day it's next due, when the sheet has that and not when it was last done.", "date",
              aliases=("next due", "next due date", "due date", "due"),
              hints=("next date", "nextdate", "next planned date", "planned date", "next call date", "start date")),
        Field("counts_from", "The next one counts from", "The day it was done, or the plan's dates: each the interval on "
              "from the one before, however early or late it's done. Blank: the day it was done.", "choice",
              aliases=("the next one counts from", "next one counts from", "counts from"),
              hints=("fixed or floating", "schedule type", "scheduling type", "scheduling indicator", "usetargetdate"),
              words={"done": ("done", "the day it was done", "day it was done", "floating", "last done", "actual date"),
                     "plan": ("plan", "the plan s dates", "plan s dates", "the plans dates", "plan dates", "fixed",
                              "fixed dates", "planned date")},
              answers={"done": "The day it was done", "plan": "The plan's dates"}),
        Field("package", "Package", "Tasks with the same package are done together on one visit.",
              aliases=("package", "work package", "service package"),
              hints=("route", "group", "maintenance package", "bundle")),
        Field("trade", "Trade", "Who does it.", aliases=("trade", "craft", "labour type"),
              hints=("work centre", "work center", "main work center", "main work centre", "main workctr", "crew", "assigned to")),
        Field("instructions", "Instructions", "What its work orders say to do.",
              aliases=("instructions", "work instructions"), hints=("long text", "long description", "details",
                                                                    "task list text", "procedure")),
        Field("reference", "Reference", "The manual, law or standard it comes from.",
              aliases=("reference", "document", "clause"), hints=("procedure number", "standard", "job plan", "jpnum",
                                                                  "task list")),
    ), needs=("position", "item"), needs_text="There's no column that says what each task is on (a position, or an item).",
    also_needs=("name", "interval"),
    counts=(("tasks_created", "task", "tasks"), ("packages_created", "package", "packages"),
            ("packaged", "task to a package", "tasks to packages"),
            ("ids_added", "ID to what was here", "IDs to what was here")))

KINDS: dict[str, Kind] = {k.name: k for k in (HISTORY, WORK_ORDERS, PARTS, PLAN)}


def kind_of(name) -> Kind:
    found = KINDS.get(str(name or "history"))
    if found is None:
        raise Invalid(f"The sheet is one of {', '.join(KINDS)}; got '{name}'.")
    return found
