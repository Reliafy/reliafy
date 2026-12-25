"""The maintenance MCP tool's tables: what each action takes and says it does, the
argument types several actions share, and the calls that are Pro-only or heavy.

Data only. The area functions (backend/maintenance/mcp_tools/actions/) take their action
tables from here and ``register`` builds the tool from them; ``backend.maintenance.mcp_tools``
exposes every name here too.
"""

from typing import Annotated, Any

from pydantic import Field

from backend.maintenance.calendar_tables import CALENDAR, GUIDE_ONLY as CALENDAR_ACTIONS, TRADE_HOURS
from backend.maintenance import job_tables, people_tables, request_tables, store_tables
from backend.maintenance.plan_tables import PLAN_DATA, PLANS
from backend.maintenance.store_tables import STORE_DATA, STORES
from backend.maintenance.progression import PROGRESSION
from backend.mcp_actions import Table

# Calls (tool.action) that fit a non-repairable model on the server: Pro only, like the MCP
# server's other fitting tools (added to its plan gating when registered).
PRO_FIT_CALLS = ("maintenance_reliability.fit_class_model", "maintenance_get.support_fit")
# Calls that can take a while: they share the MCP server's heavy-call slots.
HEAVY_CALLS = ("maintenance_reliability.fit_class_model", "maintenance_models.link", "maintenance_workspace.import_history",
               "maintenance_list.tree",
               "maintenance_parts.import_bom", "maintenance_parts.build_positions",
               "maintenance_get.plan_economics", "maintenance_get.class_forecast", "maintenance_get.spares_plan",
               "maintenance_get.spares_year", "maintenance_get.package_parts",
               "maintenance_store_data.run_out", "maintenance_store_data.to_buy", "maintenance_store_data.visits_short",
               "maintenance_get.forecast", "maintenance_get.support_fit",
               "maintenance_topology.generate_rbd", "maintenance_graph_query", "maintenance_graph_schema",
               "maintenance_apply")


# A move's answer to "what do its tasks by use count there?" (Maintenance._measurement_moves).
Measurement = Annotated[dict[str, Any] | str | None, Field(description=(
    "Moves: what tasks by use count at the new position when theirs doesn't fit: {task_id: choice} or one "
    "choice for all: {choice: keep}, {choice: switch, point_id, last_done_reading?} or {choice: calendar, "
    "interval, unit}."))]


# A task's trigger: what raises its work order besides (or instead of) its interval.
Trigger = Annotated[dict[str, Any] | None, Field(description=(
    "Raise it when an event happens: {kind: 'reading', point_id (a condition point), above | below} or "
    "{kind: 'event', event_type (e.g. 'Lightning strike'), note?}; with_interval true keeps the interval running "
    "too (otherwise it waits for the event, never overdue). A failure mode's response: {kind: 'failure', "
    "failure_mode_id} (what's done if it fails anyway: its labour, spares and cost feed the forecast's failure "
    "lines and its cost of a failure) or {kind: 'found', failure_mode_id} (what's done when an inspection finds "
    "it); make it on the mode's position."))]


# How often, as a pattern an interval can't say (how_often.py).
Rule = Annotated[dict[str, Any] | None, Field(description=(
    "create/update: a calendar pattern, e.g. {kind: 'monthly', every: 1, weekday: 'Saturday', nth: 1} (the "
    "first Saturday), {kind: 'yearly', month: 11, weekday: 'Tuesday', nth: 1}, {kind: 'weekly', weekdays: "
    "['Monday']}; monthly/yearly take day in place of weekday+nth (day 31: the last day); monthly every 3 with "
    "anchor 2027-03-01: March, June, September, December. {kind: 'shutdowns', every: 12, unit: 'months'}: at "
    "the first planned shutdown that long after it was last done. The interval follows it. update: {} clears."))]


# A task's LSA record: what doing it needs (Maintenance.set_task_resources).
Restoration = Annotated[dict[str, Any] | None, Field(description=(
    "update: what a fixed-interval task leaves the item as: {kind: as_new | kijima1 (takes away a share of "
    "the age since the last task) | kijima2 (of its whole age), q (0 as good as new to 1 as bad as old) or "
    "restores (the %), replace_every? (every Nth task a full replacement), replacement_cost?, "
    "failure_mode_id? (that mode's decision only)}; {} clears it."))]
Support = Annotated[dict[str, Any] | None, Field(description=(
    "update: keeps the item on its life (a supporting task: greasing, an oil change): {failure_mode_ids? "
    "([] its whole life), reference? (the interval its life assumes; default its own), impact? ({form: "
    "'hazard_ratio', k}: failure rate × k if not done; null: none), grace? (% overdue first), source? "
    "(assumed|maker|fitted), note?}; {} clears it."))]
OlderThan = Annotated[dict[str, Any] | None, Field(description=(
    "update: at a shutdown, do it only on an item older than {value, unit (days/weeks/months/years)}; "
    "{} clears it."))]
Shutdown = Annotated[dict[str, Any] | None, Field(description=(
    "create/update: the package is a shutdown, its visits planned outages: {duration_hours, cost?, scope? "
    "(position ids inside it; default the whole position), idle_ageing? (default true), dates? (in place of "
    "the cadence)}; {} makes it an ordinary package."))]

Resources = Annotated[dict[str, Any] | None, Field(description=(
    "Sections, each optional: labour [{trade, people, hours}] (hours per person), tools [{name, qty?, note?, "
    "point_id? (the measuring point or channel it reads)}], spares [{part_id? | name, qty}], consumables [{name, "
    "qty, unit, cost?}], access {downtime_hours?, permits: [..], isolation?, access_equipment?}, method (how), "
    "duration_hours (elapsed). null clears a section."))]


# ---- actions: what each takes -------------------------------------------------------
#
# action: (required arguments, optional arguments, what it does). "Required"
# means not null; everything else a call gives must be one of the optional ones
# (backend/mcp_actions.py checks every call and writes the descriptions).


GET_KINDS: Table = {
    "operating_plan": ("id", "root", """How a position (or the item fitted to one) runs: its own plan, or
        the nearest above it inside root (the asset opened), with inherited_from; hours a week and the next 14
        days."""),
    "operations": ("", "id root", """Each position's duty (own or from the one above), other use, shutdown and
        outage windows and time zone, inside root; id = one position. Set with positions.update."""),
    "support_fit": ("id", "", """id = a supporting task. Its impact (failure rate × k while overdue) fitted from the
        history where it holds the life up: k with its 90% two-sided range, "not shown to matter" when the range
        includes 1, or why it can't be estimated; use: what to send as tasks.update support."""),
    "forecast": ("id", "root period periods months window start working_at_start whatif plan_whatif", """id = a position (it and everything inside it), a task
        or a work package. Tasks on dates, work, failures and cost per period with a 90% range, and lines by owner
        (each task; each failure mode's corrective and follow-on) with what's not counted; months (12, 24, 36,
        60): whole months from today, or window {value, unit: days|weeks|months|hours} (hours by the position's
        duty or hours rate, said; refused with neither), from start (a later date: what falls in it of the forecast from today); whatif {task_id: {drop: true} | {interval: N}} on supporting tasks: the same
        with them changed, beside it, and each supporting task's worth; plan_whatif {plan, from?}: an unsaved
        operating plan, beside (guide topic forecast)."""),
    "position": ("id", "missions", """Its path, positions inside it, the item fitted now, every past fitment (with
        from_precision / to_precision for rough dates), failure modes (from RCM, by hand or ad hoc),
        class_failure_modes (seen at other positions of its class), tasks with last-done / next-due, trade and
        resources (its LSA record: labour, tools, spares, consumables, with labour_hours and materials_cost),
        work orders, item_tasks (the fitted item's own), documents, parts_list (replacement part first, with
        stock, supersession, alternatives, critical minimums, notes), connections, life_data (one row per item
        fitted: days in service, c = 0 failed / 1 censored / 2 within xl..xr), ages (each life's item age now in
        the life's unit, from its counter: its own, above it or on its asset; unit_check: no counter there counts it) and location (display, inherited,
        inherited_from; null when none is set on it or above it), models (the life models attached: maintenance
        models.link). missions true: its missions instead."""),
    "item": ("id", "", """A serial-numbered thing: details, nameplate, notes with note_history, purchase /
        in-service / manufacture dates (precision, source), replacement cost, warranty (with a summary),
        documents, where it's fitted and where it is (location: how = fitted or placed; or last_at), every
        position it was fitted to, placements, its own positions (an engine's turbos), photos, its own tasks
        (they follow it; while_stored), work orders, measurements (its own meters), item_class (via its own or
        its part's, with attributes), part and manufacturer_entry."""),
    "work_order": ("id", "", """Subject (position, item or location), task, status, dates, trade, notes
        with note_history, close actions / close_notes or cancel_reason; for an open one the item fitted now
        and the position's failure modes (close actions name them), suggested_parts (the parts list,
        replacement first, with stock by location: pick parts from it), warranty (check coverage before paying),
        checklist (a round's: a line per position there), can_replace, and its labour / part / cost entries.
        needs: each task's permits, isolation, tools, spares, labour and why, as copied when it was raised."""),
    "location": ("id", "", """A place in the physical tree: path, locations inside it (with counts), the
        positions there (set or inherited, here or deeper) grouped by system, each with its fitted item, direct
        or inherited_from and open work orders; items placed there (spares, repairs); counts; its own tasks and
        work orders (rounds). At most 500 positions listed (positions_truncated). For all the work there:
        maintenance list.work_orders with location_id."""),
    "part": ("id", "", """A catalogue part: stock by location, what supersedes it, what it's interchangeable
        with, and used_at (each position whose parts list names it: role, quantity per job, critical
        minimum); its indenture level and components (one level down)."""),
    "part_structure": ("id", "", "A part's structure as a tree, and every part below it with its total quantity "
                                 "in one (rollup)."),
    "where_used": ("id", "", "The parts a part is in (with the quantity in one), and the positions and items "
                             "using it."),
    "rcm": ("id", "scope", """A position's RCM: functions, performance standards › functional failures
        (causes, effects, covered) › modes with decision, tasks and evidence check; unassigned. scope below
        (default: inside too) or this."""),
    "failure_mode": ("id", "", """One mode's RCM: decision, evidence check, tasks, where it sits, and
        available (tasks above it could share)."""),
    "measurement_point": ("id", "", """Kind, source and tag, latest reading, rate (counter) or trend and the
        date it should reach an alarm limit (condition), status, recent readings (each with status ok,
        correction, voided or replaced; reading ids for maintenance measurements.void / correct)."""),
    "item_class": ("id", "fleet position_id", """Path, code, level, description, the classes inside it,
        attributes (inherited first, each with the class it's from), and the items and parts in it or a class
        inside it. fleet=true: its fleet instead, the positions whose fitted item is of the class or a class
        inside it, each with its duty, item, age, last condition reading and, where its position has a condition
        and life model, its risk now from its own age, readings and covariates, highest first (why, where one
        can't be scored); with position_id, that one alone with its curves."""),
    "manufacturer": ("id", "", "Its aliases and the items and parts linked to it."),
    "conditions": ("id", "", """id = a location, position, item or connection: the conditions that apply, each
        with value, note and source (own or where it's inherited from), and those excluded."""),
    "task": ("id", "", """Why a task is what it is: where it came from (RCM), every change, and the proposals
        behind them."""),
    "task_measurement": ("id", "position_id", "What a task by use counts and could count (position_id: if "
                         "moved there)."),
    "package": ("id", "layers light_task_id deep_task_id", """A work package: cadence, tolerance, layers, its tasks
        (visit rule, what each covers, last done, next due), next visits, open work order with lateness, recent
        work orders. layers true: its layered visits instead: a task every visit (light_task_id) and one every
        k-th (deep_task_id), the cost a year now, the best interval and k, and running both to failure."""),
    "package_strategy": ("id", "", """id = a position. Every live top package on its asset, longest interval
        first: cadence, window, links (packages.set_overlap) and next visits, held, covered or moved, with flags."""),
    "task_impact": ("", "id change changes months", """What changing a task's timing, or retiring it, touches: how
        often and when next, its package (and whether its visits still suit it, with fixes), the open work
        orders it's on, the other failure modes it's done for, and the planned times, hours and cost over
        months (default 12), before and after. id = the task, change = its new timing ({interval, unit,
        rule, ...} or {retire: true}); or changes = a list, each with its task_id, or {failure_mode_id,
        consequence, decision}, or {proposal_id}. Saves nothing; tasks.settle does the follow-up."""),
    "approval": ("id", "", """id = a request for approval (list.approvals): what it asks, its steps, who has
        answered and who hasn't, and whether the change was made."""),
    "visit": ("id", "", """id = a task, a work package or an open work order. Its next visit: due, its original
        date, every time it was deferred, the next after a skip, what a law requires on it, notice and non-working
        days. can false, with why, when there's nothing to move."""),
    "visit_history": ("id", "", """id = a task or a work package. Its visits, newest first: done, skipped or
        open, each with its original date, deferrals and whether it was done inside its original window."""),
    "downtime": ("id", "start end", """id = a position. The hours it was stopped from start to end (days; default the
        last year): planned, unplanned, each stop, and each position inside it that stopped, not added in. Time out
        of service isn't downtime."""),
    "service_return": ("id", "", """id = a position or an item out of service. Each task on it or inside it, with
        its date kept, carried on (the time out doesn't count) or started again (positions.in_service)."""),
    "working_days": ("", "id", """The working days, holidays and what a visit on a non-working day does; id = a
        place's own (left out: the workspace's)."""),
    "class_life_data": ("id", "unit", """id = a position class's name. Every fitment at every position of the
        class, pooled: x = days in service, c = 0 failed or 1 censored; rough dates add xl / xr (a failure is
        then c = 2, interval censored). unit = a counter's unit (hours, km) for lives by use; excluded lists
        lives the readings can't bound."""),
    "plan_economics": ("id", "interval unit horizon_years discount_rate", """id = a position class's name.
        What its replacement plan costs a year: the current plan, the best interval, running to failure and
        (with interval) a what-if, each with its net present cost over horizon_years (default 10) at
        discount_rate (default 0.07). Needs the class's fitted model and costs. unit: days, weeks, months
        (default), years; or the model's unit of use (its default for a model by use)."""),
    "class_forecast": ("id", "period periods service_level lead_time_days review_days", """id = a position
        class's name. Its failure forecast from the register, with each spare's stock levels (guide topic
        decide)."""),
    "spares_plan": ("id", "period periods service_level lead_time_days review_days", """id = a position class's
        name. Each spare's stock levels per period, and the risk at any stock."""),
    "spares_year": ("", "id root months service_level lead_time_days review_days fleet_size hours_per_day "
                    "leave_out", """Spares for the year: every part a failure or a task uses, one row each:
        demand over months (default 12) as mean, P10-P90, failures + planned; hold for its lead time at its
        service level; usable now and when counted; order now, order_by dates, buy_for_year. id = a position
        (it and everything inside it; root = the asset opened), a location, a position class's name or a
        product (its built items; none built: fleet_size new units, hours_per_day for lives by use); no id:
        the whole workspace. leave_out: task ids off their next visit (a what-if). rule says how."""),
    "package_parts": ("id", "leave_out service_level", """id = a work package. Its next visit's parts against
        usable stock (every store; draws_on: what the visit's own store holds): each part's jobs, how many are
        needed, when an order placed today arrives and whether that's before the visit, and the chance what's
        wanted before it lands (the visit and failures wherever the part is used) is more than the stock usable
        now. leave_out: task ids taken off the visit."""),
    "impact": ("id", "", """id = a position. If it fails, what loses its supply downstream (through
        connections), and whether redundancy covers it."""),
    "photo_link": ("id", "", """id = a link_id from maintenance attachments.photo_link. The photos added
        through it so far, and any location a photo carried with the user's answer (saved / declined / null =
        not answered). Unanswered: ask the user before set_coords; never save it unasked."""),
    "function": ("id", "", "A function in full: its notes (with the working behind its standard) and documents."),
    "document": ("id", "", """A document on an item, position, work order, function or class. A stored PDF has open_url and
        download_url: no sign-in, for 15 minutes; read it again for new ones."""),
    "manufacturer_match": ("text", "", """Which register entry a maker as written ('K.S.B.', 'KSB AG') is:
        by name or alias, case, accents, punctuation and company form (AG, Ltd) aside. match is null when none
        is certain; candidates are near misses to ask the user about. Use before maintenance manufacturers.create
        ."""),
    "failure_report": ("id", "", """A failure report in full: what happened, when, who found it, consequence,
        position (with path), the item as it was (a snapshot: name, serial, part, item class), failure mode,
        investigation, corrective actions, verification, repeat_check (failures at the position since the fix),
        closure or rejection, history (who, when, what), photos, open_actions and can.close (with reasons)."""),
    "product": ("id", "", "A product (a design tree): part, rev, positions, items_built, open_reports."),
    "design_rollup": ("id", "", """id = a position in a product's design (or its top). Across the items built
        from it: each item's serial, rev, hours, what's fitted there; pooled life data (as class_life_data); failure
        reports there and below, with the item."""),
}

LIST_KINDS: Table = {
    "work_orders": ("", "status location_id", """Newest first, each with subject, position (where the work
        is), location and overdue. status 'open' (every one not done: open, planned, in_progress, waiting;
        listed by due date, most overdue first) or one status exactly (closed, cancelled...). location_id: only work in that area (positions there, set or
        inherited, items there now, the location itself)."""),
    "items": ("", "item_class_id manufacturer_id", """Every item with the position it's fitted to and where
        it is (location: fitted or placed; or last_at), item_class and manufacturer_entry. item_class_id (that
        class or one inside it) and manufacturer_id filter; 'none' for items with none."""),
    "parts": ("", "item_class_id manufacturer_id", """The catalogue: stock by location, reorder points (low =
        at or below), a year's use and months of cover, used_at, critical_short, item_class and
        manufacturer_entry. Filters as items."""),
    "locations": ("", "product_id", """The physical tree, each with positions (located there, set or inherited) and
        items (placed there), and all_positions / all_items counting the locations inside it. product_id: that
        product's design locations instead (or a built item's top position: the locations it carries)."""),
    "places": ("", "", """The assets: each top-level location with the positions, items, open work orders
        and tasks due in 30 days inside it; not_placed: the same for positions with no location."""),
    "position_classes": ("", "", """Each position class with its positions, fitments and failures, costs,
        default replacement cost and document links."""),
    "item_classes": ("", "format", """format tree (default): the item class tree with code, level,
        attributes and item / part counts (empty = not used). format json or csv: the taxonomy as
        maintenance item_classes.import reads it."""),
    "manufacturers": ("", "", "The manufacturer register: each maker, its aliases and how many items and parts."),
    "conditions": ("", "format", """The condition register as a tree, with where each is applied (format json or
        csv: for import)."""),
    "performance": ("", "since until position_id location_id figure part month asset_id key person limit offset", """How
        maintenance went from since to until (days; default the last 12 months), for everything or a position (and
        what's inside it) or a place: figures visits (done on time), overdue, work (planned, unplanned), repair,
        downtime, availability (each asset's share of the time not stopped, failures and the mean time between them), cost, deferred (and skipped), parts, people (who did it), each with its answer, its parts and how it's counted; months; assets
        (limit, default 50). figure: the rows behind that one, which add up to it; part (one of its parts, or availability's
        unnamed: what named no failure mode, so isn't counted as a failure), month
        ('2026-11'), asset_id (a row of assets), key (a reason, a part used, or an asset of availability's listed) and person (the key of a row of
        people's listed) narrow them."""),
    "approvals": ("", "status limit", """A team's requests for approval, newest first, or those with one status:
        waiting, approved, rejected, sent_back, withdrawn."""),
    "photos": ("target_id", "", "The photos of a position, location, item or work order (ids, captions, dates)."),
    "proposals": ("", "status", """Changes the non-repairable models propose (a task's interval, or retiring a task),
        each with its reason; status pending (default), accepted, rejected, superseded or all. Show them to the
        user and let them decide (maintenance proposals.…)."""),
    "spares_cover": ("", "include_unlisted", """Where the spares don't cover the plant: short (critical spares
        below their position's minimum, counting supersessions and alternatives in every store), no_spare
        (positions whose critical replacement part has none usable); include_unlisted adds
        without_parts_list."""),
    "rcm_gaps": ("", "target_id", """What the RCM lacks: modes undecided, with no task, hidden without a
        failure-finding task, evidence to check; empty functions, standards, functional failures. target_id: a
        branch (default: all)."""),
    "packages": ("", "status", """Work packages with next visit and open work order, or owed_visit when its
        day passed with none raised (late, days_late, visits_missed), and rollup (what a visit needs: labour by trade, tools, spares, consumables), visit_cost when set; counts open
        and late. status active, paused, retired or all (default: not retired)."""),
    "events": ("", "limit since type", """What changed, newest first: each event's seq, type, at, actor and
        payload (the ids it touched: what to restore or undo). limit up to 500 (default 100); since: a seq to
        read forward from; type: one event type."""),
    "failure_reports": ("", "position_id below location_id item_id status consequence failure_mode_id part_id since "
                        "until q sort limit offset format", """Failure reports in a scope: position_id (below true, the
        default: every position inside it too; each row's level names the way down), location_id (the positions
        there), item_id (reports involving it) or none (the whole workspace). status open (the four open stages),
        one status, or all (default); consequence, failure_mode_id and part_id (the item's part number) filter;
        since / until bound when it occurred; q searches title, description, finder, failure mode and position.
        sort newest (default), oldest, status, consequence or position; limit up to 500 and offset page it.
        counts is by status over the scope and the other filters. format sheet: the reports as rows of
        workspace.import_history's failure_reports sheet (oldest first), to edit and send back."""),
    "fracas": ("position_id", "group_by rank_by window since until", """Failures below a position ranked
        (FRACAS): group_by position (default), part or failure_mode; rank_by failures (default), rate, downtime or
        cost; window 12m (default), all or range (since / until). Each row: count, hours, rate per 1,000 h with
        90% range, expected at the pooled rate, p-value."""),
    "rcm_evidence": ("position_id", "failure_mode_id q type", """What an RCM decision there could link as evidence,
        best first (this mode, the position, its class, the library): life models, saved analyses, failure
        history, condition readings, failure reports; q searches; type keeps one kind. Links nothing."""),
    "products": ("", "", "Products (design trees): part, rev, items_built, open_reports."),
    "product_items": ("product_id", "", "The items built from a product: serial, rev, built_on, hours, location, open "
                                        "reports, top_position_id."),
    "tree": ("", "position_id format", """The asset tree as the Explorer's Excel export has it: hierarchy (one
        row per position with the item fitted there), locations and classes. position_id: that branch; format csv:
        the hierarchy as CSV text. Edit and send back with maintenance workspace.import_history, sheet 'tree'."""),
    "webhooks": ("", "", """The addresses told when work orders, alarms and proposals happen: each one's host, events
        and state (on, paused, off with the reason). Set up in the app only, under Settings, Webhooks."""),
    "items_overview": ("", "product_id item_class_id q limit offset", """Every item with its product, item class,
        position path, status (fitted, spare, not placed) and open reports. product_id ('none': no product),
        item_class_id and q filter; limit up to 500 and offset page it."""),
    "import_profiles": ("", "", """The mappings saved for workspace.import_history: name, kind of sheet, columns
        ({field: heading}), values (what its codes mean) and date_format; kinds: each kind's fields."""),
}

POSITIONS: Table = {
    "create": ("name", "parent_id tag position_class description operating_context location_id", """A position:
        the job something does ('Hot water system', 'MCC-3', 'Pump A'). parent_id: inside another position, or
        inside an item (a position that travels with it, like an engine's turbo). position_class: like positions
        to compare and pool. operating_context: how it's used (load, environment, hours). location_id: where it
        physically is; leave it out to inherit its parent's. Returns the position."""),
    "update": ("position_id", "name tag position_class description operating_context parent_id move_to_top_level "
               "location_id clear_location operating_plan end_operating_plan until never_fails", """Rename, change tag / class
        / description / operating_context, move it (parent_id, or move_to_top_level true), set where it is
        (location_id: positions inside without their own follow) or clear_location true to inherit its parent's
        again. never_fails true: it always works (a frame), so it wants no life model; false undoes it. operating_plan: how it runs (guide topic operating_plan); end_operating_plan true stops its own
        plan from until (default today)."""),
    "add_many": ("parent_id pattern count", "start position_class tag_pattern dry_run", """Several like
        positions at once inside a position, an item or a product's design: pattern 'Motor {n}' x count 8 makes
        Motor 1 to Motor 8 (start: the first number). A name already there is skipped. dry_run (default true)
        lists the names; undo in the answer takes them back."""),
    "copy": ("position_id name", "parent_id move_to_top_level", """Copy a position and everything inside it
        (positions, failure modes, tasks, parts lists, locations set on them; not items, stock or work orders)
        under a new name. It goes beside the original (same parent) unless parent_id says where, or
        move_to_top_level true. Repeat it to build many like structures; then update the copy's location_id if
        it's elsewhere."""),
    "retire": ("position_id", "reason cascade dry_run", """Take it out of the plant (kept in the history). Nothing
        fitted, no work order open. cascade true deletes it with everything inside: items fitted there are taken
        out and retired (undo restores them), open work orders cancelled, tasks retired; dry_run true only counts."""),
    "restore": ("position_id", "cascade", """Bring a retired position back (its parent must be in use); cascade
        true undoes its latest delete with everything that took."""),
    "out_of_service": ("position_id reason", "until start", "Out of service (being rebuilt, drained) from start (today) until a date, or open-ended: its tasks aren't due or late meanwhile."),
    "in_service": ("position_id", "dates task_dates", "Back in service now. get.service_return first: what its tasks' dates do."),
    "log_event": ("position_id event_type", "note on", """Log something that happened there (a storm, a
        lightning strike, an overflow; on: the day, default today): each task on it or inside it whose trigger
        names that event raises its work order, unless one is open. Returns work_orders_raised."""),
    "adopt_placements": ("", "dry_run", """One-off tidy-up for a workspace that placed fitted items at
        locations: each such placement becomes its position's location where it has none. dry_run (default
        true) lists the changes: show them, then run with dry_run false."""),
}

FITMENTS: Table = {
    "fit": ("position_id", "item_id item_name serial part_number manufacturer model part_id on from_precision date_unknown",
            """Fit
        an item to an empty position: an existing one (item_id) or a new one (item_name with serial, part
        number, manufacturer, model; or part_id, the catalogue make and model, which fills in what isn't given). on: the
        date it went in, rough if need be ('2022', or a day with from_precision 'estimated'); required, or
        date_unknown true when nobody knows (never left to default to today). A new item renews
        the position's tasks. To replace an item, close a work order with a replace action instead."""),
    "fit_empty": ("root_id on", "from_precision leaves_only name_from dry_run", """A new item fitted
        on one date to every empty position inside root_id (a built item's top position, a position or a
        place): fit, once per position. Items are named after the position (name_from class: its class).
        leaves_only true leaves positions with positions inside them empty. dry_run (default true) lists
        them; undo in the answer takes them back."""),
    "remove": ("position_id", "on reason failure_mode_id failure_mode_text to_precision", """Take the fitted
        item out with no work order (a correction). If it failed, name how: failure_mode_id, or
        failure_mode_text in words (a new ad-hoc mode if the position has none of that name); a mode with no
        reason is a failure, no mode a planned removal. reason: planned, failure or other."""),
    "move": ("item_id position_id", "on", """Move an item from wherever it's fitted to an empty position,
        keeping its one history: a rotable going round, a pump swapped to standby."""),
    "add_past": ("position_id start end", "reason item_id item_name serial part_number manufacturer model "
                 "failure_mode_id failure_mode_text from_precision to_precision note", """Put an earlier item
        into a position's history (migrating records): in on start, out on end. reason failure (name the mode),
        planned or other. Must not overlap another fitment at the position or of the item. Returns the
        position."""),
    "void": ("fitment_id", "reason", """Strike out a fitment recorded by mistake (wrong item or position): it
        leaves the history and life data (the event log keeps it). reason: why. Fitment ids are on the
        position (fitments, life_data)."""),
    "correct": ("fitment_id", "start end from_precision to_precision", """Correct the date an item went in
        (start) or came out (end), and how well each is known. A precision alone re-reads the date there
        (from_precision year turns 2022-07-01 into 2022)."""),
}

ITEMS: Table = {
    "create": ("name", "serial part_number manufacturer model notes nameplate part_id purchase_date in_service_date "
               "manufacture_date replacement_cost warranty location_id on", """An item that isn't fitted
        anywhere: a spare in a store (location_id places it there, on = since when), one on order. part_id (the
        make and model) fills in what isn't given. To fit one as you make it: maintenance fitments.fit."""),
    "retire": ("item_id", "reason", """Dispose of it (scrapped, sold): kept in the history and every fitment it
        had. Not while fitted or with open work orders; its own tasks are retired with it."""),
    "restore": ("item_id", "", "Bring a retired item back (with the tasks retired with it)."),
    "out_of_service": ("item_id reason", "until start", "Out of service (being rebuilt, drained) from start (today) until a date, or open-ended: its tasks aren't due or late meanwhile."),
    "in_service": ("item_id", "dates task_dates", "Back in service now. get.service_return first: what its tasks' dates do."),
    "update": ("item_id", "name serial part_number manufacturer model notes append_note nameplate purchase_date "
               "in_service_date manufacture_date replacement_cost warranty clear", """Change an item's details.
        After reading a nameplate: make in manufacturer, the model, the serial, everything else on the plate in
        nameplate. append_note adds a dated line (notes replaces the whole note). Dates, replacement cost and
        warranty go in their own fields; clear removes them."""),
    "place": ("item_id location_id", "on", """Where an item that ISN'T fitted is: a spare in a store, one away at
        a repairer. A fitted item is refused: it is where its position is (set the position's location)."""),
    "set_part": ("item_id part_id", "", """Link an item to its catalogue part (make and model): it then takes
        the part's item class and manufacturer unless it has its own. part_id 'none' unlinks it."""),
    "set_attributes": ("item_id values", "", """Fill in its structured attributes, checked against its item
        class (its own, else its part's; maintenance get.item lists them). Anything else from the
        nameplate goes in update's nameplate."""),
}

FAILURE_MODES: Table = {
    "add": ("position_id text", "functional_failure_id function_id function failure consequence", """A failure
        mode on a position: how it fails ('Bearing worn'); functional_failure_id puts it under one of the
        position's functional failures, function_id directly under a function (no functional failure yet).
        Failures and tasks then name it by id."""),
    "update": ("failure_mode_id", "text effects notes function failure consequence failure_cost downtime_hours "
               "downtime_rate clear", """Edit one (editing an ad-hoc mode confirms it). effects and notes are its
        RCM analysis. failure_cost (one failure, all repairs), downtime_hours (out of use per failure) and
        downtime_rate (an hour out of use): what the forecast and Optimise charge a failure; a figure not set takes
        the position class's. clear: those figures to unset."""),
    "score": ("failure_mode_id", "severity occurrence detection cause effect_local effect_next effects "
              "detection_method recommended_action action_owner action_due action_status failure_rate time_unit "
              "rate_source mode_ratio loss_probability operating_time severity_class clear", """Its FME(C)A:
        S/O/D 1-10 (rpn and action priority are worked out), cause, effects, detection method, the recommended
        action (owner, due, status open/in_progress/done), and criticality (failure_rate λ per time_unit,
        rate_source entered/model/data, mode_ratio α, loss_probability β, operating_time t, severity_class
        I-IV: cm = βαλt). clear: fields to unset. Guide topic plan."""),
    "decide": ("failure_mode_id", "hidden consequence decision task_id", """hidden (evident or not), consequence
        and the whole decision
        {outcome, rtf_basis, task, interval, interval_unit, on_found, evidence: {type, id}: a model or analysis,
        checked; or report / working (a function's id: its notes and rationale) / history / point / failure_report:
        linked, not checked; list kind rcm_evidence finds them} ({} clears it; values:
        guide topic plan); adds, changes or retires its task (task_id: an existing one is the decision's).
        A combination of tasks (an inspection plus a fixed-time replacement): decision.outcomes [{outcome, task,
        interval, interval_unit, task_id?, evidence?, on_found?}, ...], each scheduled one with a task of its own and
        checked against its own evidence, else the decision's. on_found: what's done when an on_condition or
        failure_finding check finds it (left out: kept). The decision (or a member) holds any timing its task can:
        rule, also_interval + also_unit, season, excluding, start, point_id, trigger, as tasks.update takes them; left
        out, kept. notes: deprecated, added to the mode's notes (update notes). A decision the RCM decision diagram forbids for the mode is
        refused (guide topic plan). Returns it with the evidence check and any advice to relay."""),
    "add_task": ("failure_mode_id name", "interval unit outcome instructions start counts_from rule also_interval "
                 "also_unit season excluding point_id trigger", """Another task for the mode
        (an inspection plus a hard-time replacement): it joins the decision, checked and refused as decide is; its
        decision's stays first. interval is required unless rule or trigger gives its timing. start: the date it
        first falls due."""),
    "assign": ("failure_mode_id", "functional_failure_id function_id", "Put it under one of its position's "
               "functional failures, or (function_id) directly under a function (both left out: under none)."),
    "retire": ("failure_mode_id", "cascade dry_run", "Delete it, with its tasks (a shared one is unlinked; "
               "recorded failures keep it). cascade: undo_delete can bring it all back; dry_run: only count."),
    "restore": ("failure_mode_id", "", "Put a deleted mode back, with its decision and the task retired with it."),
    "add_function": ("position_id text", "standard standard_basis notes", "A function the position performs (its "
                     "performance standards: add_standard); notes: its rationale and the working behind them."),
    "update_function": ("function_id", "text standard standard_basis notes", "Change its text, single standard text "
                        "(before add_standard) or notes ('' clears it)."),
    "add_standard": ("function_id text", "parameter comparator value unit when source notes", """One of the function's
        performance standards, one parameter and one limit ('pH 7.2-7.8'); the structured limit, when it
        applies and its source are optional. A function may hold several."""),
    "update_standard": ("standard_id", "text parameter comparator value unit when source notes", "Change one ('' clears "
                        "a field)."),
    "remove_standard": ("standard_id", "cascade dry_run", "Take one off its function (functional failures "
                        "breaching it then breach none; cascade: they go too, with their modes and tasks)."),
    "reorder_standards": ("function_id standard_ids", "", "The function's performance standards in that order."),
    "move_standard": ("standard_id function_id", "ids", "To another function, alone (functional failures "
                      "breaching it stay, under none); ids: that function's ones that breach it."),
    "split_standard": ("function_id", "standards dry_run", """A function's single performance standard text as
        a list: proposed from its ';' and line breaks (dry_run true, default), then sent back edited as
        standards [{text, parameter?, comparator?, value?, unit?, when?, source?}] with dry_run false."""),
    "remove_function": ("function_id", "cascade dry_run", "Delete a function, its functional failures and "
                        "documents; their modes stay, unassigned (cascade: everything under it goes)."),
    "add_functional_failure": ("function_id text", "standard_id notes", "A way the function fails ('No flow'); "
                               "standard_id: the performance standard it breaches (none: the whole function)."),
    "update_functional_failure": ("functional_failure_id", "text standard_id notes", "Change its text, or the performance "
                                  "standard it breaches (standard_id 'none': the whole function)."),
    "remove_functional_failure": ("functional_failure_id", "cascade dry_run", "Delete a functional failure; its "
                                  "modes stay, unassigned (cascade: they and their tasks go too)."),
    "undo_delete": ("deleted_id", "", """Undo the latest cascade delete of that function, standard, functional
        failure or mode: everything it took comes back (what changed since is listed in skipped)."""),
    "link_cause": ("functional_failure_id cause_id", "", "functional_failure_id (the effect) results from "
                   "cause_id, another functional failure on the same tree."),
    "unlink_cause": ("functional_failure_id cause_id", "", "Take that cause off it."),
    "move": ("failure_mode_id position_id", "functional_failure_id function_id measurement", "To another position, "
             "with its decision and tasks; functional_failure_id (or function_id): one there (or none)."),
    "move_function": ("function_id position_id", "measurement", "To another position, with its functional "
                      "failures, modes and tasks."),
    "move_functional_failure": ("functional_failure_id function_id", "standard_id measurement", "Under another function "
                                "(same position or another), with its modes and tasks; standard_id: one it "
                                "breaches there."),
    "reorder": ("parent_id ids", "", "parent_id's children in that order, each named once: a position's "
                "functions, a function's functional failures or a functional failure's modes."),
    "merge": ("failure_mode_id into_failure_mode_id", "", """Fold a mode into another on the same position (a
        duplicate, an ad-hoc one): its failures, findings and tasks move across. Returns the position."""),
}

FAILURE_REPORTS: Table = {
    "file": ("position_id title", "description occurred_on found_by consequence failure_mode_id failure_mode_text "
             "item_id to_look_at by", """A failure report at a position (FR-n): title = what happened, occurred_on (default
        today), found_by, consequence (safety, environmental, operational, non_operational, hidden; none = not
        sure), the failure mode by id or in words (a new ad-hoc mode when the position has none of that name),
        item_id (default: the item fitted there that day; kept as a snapshot). to_look_at true: something noticed
        that may not be a failure, counted as none until confirmed. by: who files it (default: you)."""),
    "update": ("report_id", "title description occurred_on found_by consequence failure_mode_id failure_mode_text "
               "item_id position_id to_look_at", """Change a report's own fields while it's open ('' clears the failure mode or
        item). position_id moves it to the position it's really about, with the item fitted there that day;
        to_look_at false says something reported to look at was a failure: from here it counts as one."""),
    "set_status": ("report_id status", "note duplicate_of tested_with without_check", """Move it along: reported,
        investigating, corrective_action, verifying (any direction), closed (needs a verification that worked, or
        without_check: why it's closed without one; note = the sign-off), rejected (note = the reason; duplicate_of = the other report's id) or
        no_fault_found (tested, nothing wrong: note = the finding, tested_with = how; kept as a removal, never a
        failure). From closed, rejected or no_fault_found the only move is back to an open status."""),
    "investigate": ("report_id", "notes root_cause_category root_cause whys", """The investigation, saved whole (a
        field left out keeps its value): notes, root_cause_category (design, material, installation, operation,
        maintenance, wear, environment, unknown, other), root_cause in words, whys (up to 7 lines)."""),
    "add_action": ("report_id what", "owner due work_order_id work_order_ref", """A corrective action: what, owner,
        due. work_order_id links a work order here; work_order_ref is a number or link kept elsewhere."""),
    "update_action": ("report_id action_id", "what owner due status done_on note work_order_id work_order_ref",
                      "Change one: status open, done (done_on, default today) or dropped; note = what was done and how "
                      "it was checked."),
    "propose_change": ("report_id change", "action_id what owner due", """A corrective action that changes the plan,
        kept as a proposal: change = {task_id, interval, unit, rule, ...} (a new timing), {failure_mode_id,
        add_task: {name, outcome, interval, unit, ...}} (a new task) or {failure_mode_id, consequence?, decision}
        (a new decision). On an open action (action_id), else a new one (what; default the change in words).
        Refused now if the plan would refuse it; nothing in the plan changes until make_change."""),
    "make_change": ("report_id action_id", "change", """Make the change an action proposes. Read get.task_impact with
        changes [the action's plan.change] first; tasks.settle after for its package and open work orders. The
        action's plan then says when, by whom, and how its tasks stand."""),
    "withdraw_change": ("report_id action_id", "", "Take a proposed change off its action (the action stays)."),
    "verify": ("report_id result", "notes verified_on", """Did it work? result worked, not_worked or unclear, with
        notes and the date checked. The answer's repeat_check counts failures at the position since the fix."""),
    "give": ("report_id", "to note due", """Hand it to a person: to = a team member's name or email (or anyone's name;
        none = nobody has it), note = what they're asked, due. It shows on their Home; no email is sent."""),
    "add_note": ("report_id note", "", "A dated note, kept as written with who and when, whatever the status."),
    "attach": ("report_id url", "title", """The analysis behind it: url = a page in Reliafy as its path ('/models/m/…',
        '/data/…?compare=…') or a web address; title defaults to the record's name."""),
    "detach": ("report_id link_id", "", "Take an attached analysis off (the analysis isn't touched)."),
    "plan_check": ("report_id", "what due since", """How anyone will know the fix worked, said before it's checked: what
        (e.g. '3,500 hours without a leak'), due (the day to look), since (the day it counts from). None clears it."""),
}

PRODUCTS: Table = {
    "create": ("name", "part_number part_id rev description", """A product: its design's top position and the part it
        is (part_number: a new part; part_id: one in the catalogue), declared together. Build its design tree
        under it with positions.create, then build items from it (guide topic products)."""),
    "declare": ("position_id", "part_id rev", """Make a top-level tree a product's design, or change its revision label
        or part. Refused inside another position, with items fitted, or built from a design."""),
    "clear": ("product_id", "",
              "The tree isn't a product's design any more (refused while items built from it are in use)."),
    "build": ("product_id serial", "rev name on date_unknown dry_run", """Build an item from a product: a copy of
        its design tree named by the serial, the item (its part, this serial) fitted at the top, every position
        linked to its design position. on: the day it was built (rough if need be, '2025-06'): its positions start
        and the item is fitted new then; required to build, or date_unknown true. dry_run (default true) lists
        the paths it would make."""),
    "changes": ("product_id", "", """What differs between the design and each item built from it: the changes
        (key, kind, where, items), each item's counts (behind), what's skipped and why, revisions, recent applies."""),
    "apply": ("product_id", "items changes rev spread_from dry_run", """Apply the design's changes to built items: items (their
        top position ids), changes (keys from products.changes; default the ticked ones), rev (default the design's).
        dry_run (default true) writes nothing: show the user. The answer's apply_id undoes it (products.undo)."""),
    "undo": ("apply_id", "", "Undo an apply, until something is recorded on a position it added."),
    "revise": ("product_id rev", "note", "Name a change to the design: a new revision label (nothing else moves)."),
    "follow_design": ("kind copy_id", "dry_run", """A built item's copy edited there (kind group, model, task or
        mission) set back to its design's; dry_run (default true) shows both."""),
}

TASKS: Table = {
    "create": ("name", "interval position_id item_id location_id unit outcome also_interval also_unit point_id "
               "instructions checklist source reference failure_mode_id failure_mode_ids last_done trade while_stored "
               "include_positions trigger start rule counts_from", """A scheduled task added directly (not from an RCM decision), on exactly one subject:
        position_id (the job: lubricate the pump), item_id (follows the serial number: calibration,
        certification, a rotable's overhaul, preserving a stored spare) or location_id (a round; calendar units
        only). unit (default months): days, weeks, months, years, or hours / cycles / km from a counter
        (point_id). also_interval + also_unit: whichever comes first. outcome: fixed_interval, failure_finding,
        on_condition or none. source: manual (default), oem, statutory, other, with reference.
        failure_mode_id (or failure_mode_ids, several): modes it prevents, on the position or inside it.
        last_done if known. start: the date it first falls due (default one interval from today), then
        every interval (a summer task made in November, first due in October). trade: who may do it. while_stored (item): run or pause. include_positions
        (location): list the positions there. interval is required unless trigger raises it instead (an event
        or a reading past a limit). maintenance guide topic plan has examples."""),
    "update": ("task_id", "name interval unit also_interval also_unit point_id last_done_reading instructions "
               "checklist failure_mode_id unlink_failure_mode source reference outcome clear_outcome trade "
               "while_stored include_positions trigger clear_trigger start cost clear_cost restoration basis older_than "
               "rule visit_cost support on_replace season excluding counts_from", """Rename it or change its interval, second limit (also_interval 0
        removes it), measurement (point_id, last_done_reading), instructions, checklist, trade ('' clears), failure mode link (unlink_failure_mode
        true removes it), source / reference / outcome (clear_outcome true) of a hand-made task, while_stored
        or include_positions, or its trigger (clear_trigger true: the interval alone again), or when it next
        falls due (start, a date; then every interval; '' goes back to one interval from last done). cost: what it costs
        each time, typed (in place of its LSA's labour at trade rates, spares and consumables; clear_cost true
        goes back to that); the RCM's calculators read it. visit_cost: a task in no package, its call-out and setup each
        time (-1 clears it). on_replace: when the item is replaced, restart the schedule or keep it ('' the
        default: restart on its own, keep for a calendar pattern, the plan's dates or in a package). counts_from: what
        the next one counts from, the day it was done (done) or the plan's dates (plan). Its subject can't change: move it, or retire it and
        create another."""),
    "link": ("task_id failure_mode_id", "", "The task also prevents that mode (on its position or one inside it); "
             "its other links stay."),
    "unlink": ("task_id failure_mode_id", "", "Take that one mode off it."),
    "move": ("task_id position_id", "measurement", "A position's task to another position (by use: guide topic "
             "plan)."),
    "retire": ("task_id", "reason", "Stop scheduling it (it stays in the history)."),
    "restore": ("task_id", "", "Put a retired task back on the schedule as it was."),
    "set_last_done": ("task_id on", "last_done_reading", """When it was last done: a plan input the forecasts
        and simulations count from (no work is recorded). on 'none' clears it (then they count from when the
        task was added or a new item fitted since). last_done_reading: a task by use's counter then."""),
    "settle": ("task_id", "package take_off reason legal_ok", """The follow-up to a change (get.task_impact offers it): how
        the task sits in its package, package {do: every_nth, every_nth: 2} (every 2nd visit), {do: move,
        package_id, every_nth?} or {do: own} (out of it); take_off: ids of open work orders to take its line
        off (one that's only for it is cancelled; refused once the work has started; off a visit it's still
        due on, that visit is skipped for it: legal_ok when a law requires it). All or nothing."""),
    "set_resources": ("task_id resources", "trade_rates", """What doing it needs (its LSA record): labour, tools, spares,
        consumables, access, method, duration_hours. Each section given replaces that one (null clears it).
        Read it back with get position (each of its tasks has resources);
        guide topic plan has an example. trade_rates: hourly rates by trade for the whole workspace
        ({'Fitter': 95}; null clears one), which price every task's labour (its cost)."""),
    "set_restarts": ("task_id", "restarts everything on_problem on_not_done", """What finishing this task restarts: each
        listed task or package counts again from that day (restarts: [{kind: 'task' | 'package', id}]; [] clears), or
        everything on its asset. One step only. on_problem / on_not_done: also when it found a problem, or was
        marked not done."""),
    "restart": ("reason", "task_id package_id position_id on reading step choices cancel dry_run", """Restart one task, one
        top package or everything on a position and inside it, from a day (default today) or a reading; nothing is
        recorded as done. step: which of a package's steps comes next (get.package steps). dry_run true first: what
        moves, what needs a choice (choices), and the open jobs it could cancel (cancel). Guide topic plan."""),
}

PROPOSALS: Table = {
    "accept": ("proposal_id", "note", """Apply a change the non-repairable models proposed (maintenance list.proposals
        ). Only when the user says so."""),
    "reject": ("proposal_id", "note", "Turn a proposed change down, optionally saying why."),
}

APPROVALS: Table = {
    "send": ("changes", "reason now", """Send a change that was held (“This needs approval”), so those its rules name
        are asked: changes, the same action and arguments again (several: as apply's operations), and reason, why it's
        wanted. Nothing changes until the last of them approves it in the app; then it's made as sent. now true: make
        it at once and have it approved after, only where the held answer's now said so."""),
    "answer": ("request_id answer", "text", """Approve, reject or send back a request. Always refused here: only a
        person signed in to the app can answer (guide topic approvals)."""),
    "withdraw": ("request_id", "reason", "Take back a request of yours that's still waiting."),
}

WORK_ORDERS: Table = {
    "open": ("title", "position_id item_id location_id type task_id due notes trade include_positions reason legal_ok", """A
        work order on exactly one of position_id (the job and whatever's fitted), item_id (follows the serial
        number) or location_id (a round); with task_id alone, on the task's subject. type: corrective (default),
        preventive, inspection, other. trade: the licence or competency it needs (a task's by default).
        include_positions: a location's checklist lists the positions there. Flags warranty. A task's, due later
        than its next visit, puts that visit off: reason (and legal_ok) as visits.defer."""),
    "update": ("work_order_id", "title due notes type assignee planned_for append_note trade readings", """Change an
        open one's title, due ('' clears; a planned visit's goes later only by visits.defer), notes (replaces the whole
        note), type, assignee, planned_for or trade ('' clears). append_note adds a dated line, also on closed and
        cancelled ones. readings records readings and settings taken at it now, linked to it (get.work_order
        reading_points lists what it asks for)."""),
    "status": ("work_order_id status", "note", "Move an open one along: planned, in_progress, waiting, or open."),
    "close": ("work_order_id", "actions on notes readings not_done restarts count_from_done legal", """Close it with what was done (actions, in order).
        A replace ends the fitted item's time at the position (reason failure, planned or other; not given: a
        failure if a failure mode is named, else planned) and fits the new one: that builds the life data. Get the failure-mode ids from maintenance get.work_order
         first; if none fits, use failure_mode_text, never a failure as planned. An item's work
        order acts at the position it's fitted to now; a location's (a round) takes repair, inspect and other
        only. A work package's: not_done for lines not ticked. An action's position_id: a line's position, or a
        position inside the work order's (get.work_order inside_positions: the seal in the pump's check).
        readings: values read or set during the work (a new chlorinator setting), linked to it. restarts: planned tasks
        this job did as well, and how what it restarts is settled (work_orders.close_preview). legal: for a task
        required by law, who inspected it, the result and the certificate: guide topic run. Nothing is saved
        if any action or reading is invalid."""),
    "close_preview": ("work_order_id", "actions on not_done restarts count_from_done", """What closing it with these would restart, saving
        nothing: each with its date before and after, what needs a choice, open jobs that could be cancelled, and the
        planned tasks here it may have done as well (also_did). Guide topic run."""),
    "cancel": ("work_order_id", "reason", """Cancel one that won't be done (a duplicate, raised by mistake);
        reason kept as cancel_reason. Work that was done: close. A planned visit's is still due, so the next daily
        run raises it again: visits.skip instead when it won't be held."""),
    "generate": ("", "horizon_days package_id location_id", """Open a preventive work order for every task due within horizon_days
        (default 30, at most 366) that has none open, on the task's subject; one per work package visit (lines
        added to its open one instead); skipped: any it couldn't, and why. package_id: only that package's next
        visit, raised now whenever it is (nothing else). location_id: only the work in that area."""),
    "labour": ("work_order_id hours", "who uid rate on note", """Hours worked, by whom (who: a name; or uid: a member of
        the team, whose usual rate prices them), at an hourly rate if known."""),
    "part_used": ("work_order_id", "part quantity unit_cost part_number note part_id from_location_id on", """A part
        or consumable used: free text (part) or a catalogue part (part_id, from the work order's
        suggested_parts first; its cost fills in), taken from stock at from_location_id if given, on the
        day it was used (on: today). quantity default 1."""),
    "cost": ("work_order_id description amount", "", "Any other cost (a contractor, hire, call-out)."),
    "remove_entry": ("entry_id", "", """Remove a labour, part or cost entry made by mistake (ids on the work order).
        Parts taken from stock go back to the store they came from (removed.stock says)."""),
    "raise_follow_up": ("work_order_id key", "", """The corrective work order a closed one's finding still needs, or a
        checklist line that failed on an open one (key: from get.work_order's follow_ups), linked both ways. Raised once: asked again, it gives the job already raised
        (already_raised, message)."""),
    "check": ("work_order_id index", "done value note on", """Tick (done true, default) or untick a checklist line, numbered
        from 0. One with an ask on get.work_order takes value instead: pass or fail, a number in its unit, or one of
        its choices, and a note (ask for one when it fails or is outside its limits). A number that names a
        measurement is recorded as a reading of it. A line that fails is in follow_ups: offer raise_follow_up. on: the day it
        was answered (default today)."""),
    "mark": ("work_order_id task_id state", "reason finding", """A work package's line, saved at once: done,
        not_done (reason), problem (finding, recorded at close) or todo."""),
} | job_tables.WORK_ORDERS

PACKAGES: Table = {
    "propose": ("", "position_id location_id weekday", """Drafts grouping the tasks in no package by cadence, area
        and trade, each with a ready create and warnings; weekday: longer cadences as layers on the shortest.
        Saves nothing: show the user."""),
    "create": ("name", "position_id location_id parent_id timing every unit weekday nth day month anchor anchor_reading "
               "tolerance tolerance_unit trade notes tasks season shutdown", """A package on exactly one of position_id or
        location_id, or a layer on parent_id; unit hours: by operating hours. Timing, cadence and visit rules: maintenance
        guide topic plan."""),
    "update": ("package_id", "name timing every unit weekday nth day month clear_pattern anchor anchor_reading tolerance "
               "tolerance_unit trade notes tasks season shutdown visit_cost", "Change it; tasks: members' visit rules; season {} "
               "clears it; shutdown: its visits are planned outages ({} clears it); visit_cost: each visit's call-out and "
               "setup, besides its tasks (-1 clears it)."),
    "add_task": ("package_id task_id", "visit_rule every_nth suppresses", "A task into it (one package each; any on "
                 "its asset: it lives where its tasks meet)."),
    "remove_task": ("package_id task_id", "", "Take a task out: it's raised on its own again."),
    "accept_limit": ("package_id task_id", "reason accept", """Accept, with a reason, that the package visits a
        task later than its own interval or second limit allows (own_limit on get.package); accept false takes it
        back. No date moves. Guide topic plan."""),
    "pause": ("package_id reason", "until full_visit", """Pause it until a date (back by itself then; none:
        open-ended, flagged). Its tasks are held and its open work order frozen."""),
    "resume": ("package_id", "full_visit", "Resume it now, or acknowledge one back by itself."),
    "retire": ("package_id", "reason", "Retire it, with its layers. Not while its work order is open."),
    "restore": ("package_id", "", "Bring a retired one back."),
    "set_overlap": ("package_id", "covers joins needs early_days when_covered dry_run", """How a top package's
        visits meet others' on its asset: the packages it covers, joins and needs, early_days and when_covered. Their
        next visits follow it. dry_run true: just those, nothing saved. Guide topic plan."""),
}

VISITS: Table = {
    "defer": ("target_id reason", "to to_reading legal_ok", """Put the next visit of a task, a work package or an
        open job off to a later date (or reading). Its original date and every deferral are kept."""),
    "skip": ("target_id reason", "legal_ok passed_too", """Don't hold the next visit: the next one is the next in its
        pattern, and an open job for it is cancelled. A package's others that have passed stay due, unless passed_too."""),
    "put_back": ("target_id", "", "Undo the last deferral or skip of the next visit."),
    "set_notice": ("target_id", "days", "How many days before it's due a task's or package's job is raised."),
    "set_non_working": ("target_id", "moves", """What a task's or package's visit on a non-working day
        does. One required by law never moves later."""),
    "set_working_days": ("", "weekdays holidays moves location_id clear", """The workspace's working days and
        holidays, or a place's own, and what a visit on a non-working day does (one required by law never
        moves later)."""),
    "spread": ("ids", "start dry_run", """The same tasks or packages on several assets, begun evenly across their
        interval. dry_run (default true) only gives the dates."""),
}

STOPS: Table = {
    "add": ("", "work_order_id report_id position_id started ended hours on planned note", """Record when an asset
        was stopped: started and ended (none: still stopped), or hours and on. One stop is recorded once: a failure
        report and the jobs of its corrective actions show each other's, so read get.work_order or
        get.failure_report (stops) first."""),
    "update": ("stop_id", "started ended hours on planned note position_id", "Change one: ended says when it ran again."),
    "remove": ("stop_id", "", "Take one off, recorded by mistake."),
}

MEASUREMENTS: Table = {
    "add_point": ("", "position_id item_id location_id name kind unit source tag alarm_above alarm_below range_min "
                  "range_max", """Something measured on a position (position_id), an item (item_id: a meter it
        carries; its tasks by use go by it) or a location (location_id: a counter only, for every position there). kind counter (default condition): use, only goes up (run hours, cycles, km);
        condition: vibration, temperature, wear, with alarm limits (a reading past one opens an inspection);
        setting: a value someone sets (output %, hours a day, a setpoint), held until the next change, never
        alarmed or due; range_min / range_max refuse values outside them (a sanity check). source manual (default:
        someone reads it) or automated (a feed sends readings under tag to POST /api/ingest/maintenance/readings
        with an ingest-scope token)."""),
    "update_point": ("point_id", "name alarm_above alarm_below clear_alarm_above clear_alarm_below tag kind "
                     "range_min range_max clear_range", """Rename a point, set or clear its alarm limits or allowed
        range, change an automated point's tag, or its kind (a condition point, or a counter no task goes by, to
        setting; a setting to condition)."""),
    "retire_point": ("point_id", "reason", """Stop measuring there (readings kept, its tag freed). Not while a
        task goes by it or an alarm work order is open."""),
    "move_point": ("point_id position_id", "", "To another position, with its readings."),
    "restore_point": ("point_id", "", "Bring a retired point back."),
    "record": ("value", "point_id at on note precision work_order_id task_id position_id part_id name unit cost",
               """A manual reading (point_id: the hour meter says 12,340), or a setting's new value. Counters only
        go up (its meter replaced: measurements.meter_replaced first). at is when it was read, to the minute or finer (or on, a day); a time of day orders readings taken
        the same day. work_order_id (task_id): the work order it was taken or set at. Returns the point: latest,
        rate or trend (a setting: its changes), status, any alarm work order. A consumable used (salt added to
        the pool) instead: position_id, value = the quantity, part_id (a catalogue part, out of stock where
        held) or name and unit, cost (default qty × unit cost), on or at, note, work_order_id."""),
    "void": ("reading_id reason", "", """Strike out a reading entered by mistake (a duplicate, the wrong meter),
        saying why; rates, due dates and alarms leave it out. Returns the point."""),
    "correct": ("reading_id reason", "value at on precision note", """Correct a reading's value (a typo),
        time (at, or on for a day) or note: the original is struck out and the correction recorded in its place.
        Returns the point."""),
    "meter_replaced": ("point_id", "first_reading last_reading on started_at note replacement_id undo reason", """A
        counter's meter was replaced: the old one's last_reading (default the last recorded) and the new one's
        first_reading; the use goes on (9,000 h, then a new one reading 3: 9,003 h of life). started_at: what a
        second-hand meter read when fitted. replacement_id with reason corrects one; undo true with reason takes
        back the latest."""),
}

SIGNALS: Table = {
    "add_channel": ("name unit", "position_id item_id quantity sample_rate axes rpm tag mount", """A signal channel on
        a position (position_id) or an item (item_id): a sensor that sends snapshots (a burst of samples per axis,
        a spectrum the device made, or a single value). unit: what it measures in (g, mm/s, kPa); axes: names, e.g.
        [X, Y, Z]; rpm: running speed, for bands in multiples of it; tag: how a device addresses it (POST
        /api/ingest/maintenance/snapshots)."""),
    "update_channel": ("channel_id", "name rpm clear_rpm tag mount sample_rate speed_channel_id", """Rename a channel
        or change its running speed (new snapshots take it), tag, mount text or sample rate. speed_channel_id: a
        channel of rpm values to take speed from (nearest reading in time; '' clears)."""),
    "retire_channel": ("channel_id", "reason", "Stop a channel taking snapshots (what it holds stays)."),
    "add_snapshot": ("time", "channel_id tag axes samples sample_rate unit spectrum value values running rpm note",
                     """Store one snapshot: time (ISO 8601 with a time zone) and samples (axes {name: [numbers]},
        sample_rate in Hz, or samples for one axis), or a device spectrum, or a value (values {axis: number}). The
        server works out the spectrum and overall levels, and adds a value to each of the channel's bands and levels.
        Sending the same channel and time again changes nothing. At most 5 MB."""),
    "add_band": ("channel_id name low high", "axis unit alarm_above alarm_below warn_above warn_below", """A watch band: the RMS level
        in low..high (Hz, or unit orders for multiples of the running speed) of each snapshot, as a measurement
        point (history worked out from the snapshots already stored). axis is needed when there are several.
        Alarm limits open an inspection like any condition point's; warn limits only draw lines."""),
    "update_band": ("point_id", "name low high axis unit alarm_above alarm_below warn_above warn_below clear_limits",
                    """Change a band: name and limits in place; a new range starts a new version from now (the old
        values stay as measured, the trend shows the change). clear_limits: list of limit names to remove."""),
    "storage_cap": ("", "cap_mb", "Warn on channel pages above cap_mb of snapshots (none clears; deletes nothing)."),
    "add_level": ("channel_id name stat", "axis alarm_above alarm_below warn_above warn_below", """An overall level of each snapshot as a
        measurement point: stat rms, peak, crest, kurtosis, mean or value (a scalar channel, e.g. pressure)."""),
    "remove_band": ("point_id", "reason", """Stop a band or level adding values (its recorded values stay)."""),
}

SIGNAL_DATA: Table = {
    "channels": ("", "position_id item_id", "Signal channels (of one position or item, or all), each with its snapshot count and size."),
    "channel": ("channel_id", "snapshots", """One channel: settings, bands and levels with their series, size, and
        its latest snapshot headings (snapshots: how many, default 100)."""),
    "storage": ("", "", "MB and number of snapshots stored, per channel, and the warning level if set."),
    "snapshot": ("snapshot_id", "axis f_min f_max max_points raw", """One snapshot: levels and spectrum (peaks kept
        when thinned to max_points; f_min / f_max give full detail in a range). raw true adds the samples."""),
}

LOCATIONS: Table = {
    "create": ("name", "parent_id description design_of", """A physical place (site, area, building, room, substation,
        store), optionally inside another. Don't mirror the positions here: make the places, then give positions
        a location_id. design_of: a product's id: one of its design locations (its physical layout: Forward left
        arm), where only its design's positions go; items built from it carry a copy."""),
    "update": ("location_id", "name description parent_id move_to_top_level", """Rename it, change its
        description, or move it inside another (parent_id) or to the top level."""),
    "retire": ("location_id", "reason cascade dry_run", """Take a place out of use (kept in the history): nothing
        located, placed or stocked there, no open work. cascade true deletes it with the locations inside and
        the positions located there (and all inside them); items there are kept; dry_run true only counts."""),
    "restore": ("location_id", "cascade", """Bring a retired location back (with the rounds retired with it);
        cascade true undoes its latest delete."""),
}

PARTS: Table = {
    "create": ("part_number name", "manufacturer unit unit_cost notes item_class_id manufacturer_id", """A part in
        the catalogue, by part number (unique): a spare (a bearing, a seal kit) or a make and model of equipment
        (part_number = the model number). item_class_id: what kind of thing it is; manufacturer_id: its maker in
        the register (manufacturer_match first). unit default 'each'."""),
    "stock": ("part_id location_id quantity", "reason on",
              "Receive (positive quantity) or issue / write off (negative) at a location."),
    "count": ("", "part_id location_id counted on by reason counts dry_run", """A stock count: counted on the shelf
        at location_id on the day on (default today). Stock becomes the count plus what was booked after that
        day; the part says when it was last counted. counts: a count sheet, rows {part_number or part_id,
        location (name) or location_id, counted, on, by}, all checked first (dry_run true previews)."""),
    "reorder": ("part_id location_id", "reorder_point clear_reorder_point",
                "Stock at or below reorder_point at the location counts as low (clear_reorder_point true: none)."),
    "link": ("part_id other_part_id", "relation", """part_id is superseded_by other_part_id, or the two are
        interchangeable (default)."""),
    "unlink": ("part_id other_part_id", "relation", "Take off a wrong supersession or interchangeability."),
    "retire": ("part_id", "reason", """Take a part out of the catalogue (kept in the history and on its items). No
        stock on hand, no parts list or structure naming it."""),
    "restore": ("part_id", "", "Bring a retired part back into the catalogue."),
    "add_to_position": ("position_id part_id", "role quantity critical min_on_hand notes", """Put a catalogue part
        on a position's parts list (its bill of materials). role: replacement (replaces what's fitted, one per
        position), component (default: used in its maintenance) or consumable. quantity: per job (default 1).
        critical true: a critical spare, min_on_hand the least to keep (default one job's worth). notes:
        compatibility ('fits from serial 4000 on'). Returns the parts list."""),
    "update": ("part_id", "name manufacturer unit unit_cost notes lead_time_days service_level repairable "
               "turnaround_days clear", """Change a catalogue part. For its stock levels: lead_time_days to replenish,
        service_level (chance of no stock-out to plan for, e.g. 0.95), repairable with turnaround_days (repaired
        and sent back). clear: a list of the numbers to take off (unit_cost, lead_time_days, service_level,
        turnaround_days)."""),
    "update_on_position": ("listing_id", "role quantity critical min_on_hand notes", """Change a parts-list entry
        (ids in the position's parts_list); critical false drops the minimum. For a different part, remove it and
        add the other."""),
    "remove_listing": ("listing_id", "",
                             "Take an entry off a position's parts list (the part stays in the catalogue)."),
    # Product structure (#435): how-to in the guide's structure topic.
    "add_component": ("part_id component_id", "quantity ref",
                      "Put component_id in part_id's structure (quantity in one, default 1); loops are refused."),
    "update_component": ("part_id component_id", "quantity ref", "Change a structure line's quantity or ref."),
    "remove_component": ("part_id component_id", "", "Take component_id out of part_id's structure."),
    "set_level": ("part_id", "level", "Set a part's indenture level from the workspace's list ('' clears it)."),
    "set_levels": ("levels", "renamed", "Replace the workspace's indenture level list, top first."),
    "import_bom": ("rows", "dry_run", "Import a BOM, one row per parent-child line (dry_run default true)."),
    "build_positions": ("part_id", "position_id levels dry_run",
                                 "Make positions from a part's structure under position_id (dry_run default true)."),
}

STRUCTURE_ACTIONS = ("add_component", "update_component", "remove_component", "set_level", "set_levels",
                     "import_bom", "build_positions")

RELIABILITY: Table = {
    "class_costs": ("position_class", "planned_cost failure_cost availability_target replacement_cost "
                        "clear_replacement_cost downtime_hours downtime_rate", """What a planned replacement and a
        failure cost for a position class (same currency), and the availability a hidden function must reach
        (e.g. 0.99): proposed intervals are optimised against them. replacement_cost: the default for items with
        none of their own. downtime_hours (out of use per failure) and downtime_rate (an hour out of use): the
        default for its positions' failure modes (a mode's own figure wins). Returns the class."""),
    "fit_class_model": ("position_class", "distribution unit", """Pro. Fit a life distribution (weibull default, best,
        lognormal, exponential, gamma) to every fitment of the class's positions, save it as a model and
        propose task intervals from it and the costs. Needs at least 2 failures (exponential: 1, a constant
        failure rate while there's little history). unit: days (default) or a counter's unit (hours, km) for
        lives by use (a refit keeps the class's unit). Then generate_rbd uses it for the class's blocks."""),
}

# Life models on positions (the Explorer's Modelling tab, position_models.py). Read them with get.position (models).
POSITION_MODELS: Table = {
    "link": ("position_id", "model_id model_type from_class fit distribution scope failure_mode_ids note "
                            "replace_link_id baseline trust exclude prediction rbd_id build_rbd use_link_id data method prior library_record_id covariates hazard_ratio bind window mission", """Attach a life model to a position (a link: the model isn't
        copied). One of: model_id (a saved model; model_type model default, recurrent_model, degradation_model,
        alt_model), from_class true (its position class's fitted model) or fit true (Pro: fit distribution, weibull
        default, to its own failure history, or its class's pooled history when its own is thin: scope auto,
        position or class; saved to Models; window {since?, until?}: only lives fitted then). failure_mode_ids: the modes it's for (none: every failure there);
        replace_link_id: the model on it this replaces. library_record_id: a data library record (list kind library)
        as an exponential model, cited, with every one of its covariates given (pipe length, clock, demands a year...);
        hazard_ratio adjusts it for the conditions here. fit true with data (position, class, both: the class's history
        as the prior) and method (mle: plain, 90% confidence; bayes: with a prior {kind: class | model | params | b10,
        ...}, 90% credible); trust weighs a prior (close, guide, start). fit true with baseline: a Bayesian update of a
        baseline (the class's model by default) with its history, for one or two failures (guide topic modelling).
        prediction {environment?, mission_time?, assign?: {part number: {record_id, quality_factor?} or
        {rate_per_million_hours} or {excluded: true}}}: a parts-count
        prediction from its parts list (and inside it), saved as an exponential model. rbd_id: link an RBD; build_rbd true:
        a new RBD from the positions inside (each block its model in use, else a flagged placeholder; with
        replace_link_id, rebuilt). use_link_id: make that row its model in use. bind {source nswc|library|component|alt|ph, ref,
        fixed?, roles?}: a covariate model or library record with some, all or none of its covariates fixed here (guide topic modelling).
        mission {name, phases, length, ...}: make or change a mission on the position instead, with an RBD of its own
        (the Missions tab; re-runs with the same ref or name change it; guide topic modelling). The RCM offers these first."""),
    "unlink": ("link_id", "", "Take a model off its position (the model stays in Models)."),
}

TOPOLOGY: Table = {
    "connect": ("from_id to_id", "kind medium name rating realised_by", """Something passes from one position to
        another (water tank -> pump, 240 V switchboard -> motor). kind: flow (default), electrical, mechanical,
        signal, data, other. realised_by: a position for the connection itself when it's maintainable (a hose, a
        cable)."""),
    "update": ("interface_id", "kind medium name rating realised_by clear_realised_by", """Change a connection's
        kind, medium, name, rating ('' clears) or the position that realises it (clear_realised_by true: none).
        Its ends don't change: disconnect and connect again."""),
    "disconnect": ("interface_id", "", "Remove a connection (its id is in the position's connections)."),
    "reconnect": ("interface_id", "", "Put a removed connection back as it was."),
    "create_group": ("member_ids", "name k mode standby start_probability dormancy", """Positions doing the same
        job where k of them are enough (two pumps, either will do: k = 1, the default; duty and standby: mode
        standby). Record it while building the register: generate_rbd, build_rbd and impact depend on it. mode
        active (default) or standby (the others wait; standby cold, warm or hot; start_probability: the chance a
        waiting one starts, cold; dormancy: how fast a warm one ages waiting, 0-1). One set per position."""),
    "update_group": ("group_id", "name k mode standby add remove start_probability dormancy",
                     "Rename it, change k, mode or standby, add / remove members, or its start_probability / "
                     "dormancy (-1 clears one)."),
    "set_duty": ("group_id position_id", "", "Which member of a standby group runs now (a duty / standby swap)."),
    "retire_group": ("group_id", "reason", "Take a redundancy group out of use (kept in the history)."),
    "restore_group": ("group_id", "", "Bring a retired group back with its members."),
    "generate_rbd": ("position_id", "existing", """Generate an RBD for a system position from the
        positions inside it: connections wire the blocks, groups become k of n (or one standby block), blocks
        take each position's model in use (placeholders otherwise, in notes); look-alikes with no group come back
        in ask (create_group, then regenerate). One made before is returned unchanged (existing: true) unless
        existing is copy (a new one) or rebuild (replaces its edits: ask the user). Saved as a normal RBD."""),
}

ITEM_CLASSES: Table = {
    "create": ("name", "parent_id code level description attributes", """Add a kind of thing to the item class
        tree, inside parent_id or at the top. code: the user's own (never invent one). level: their name for
        it (class, type, subunit). Reuse a class that's there rather than make a near duplicate."""),
    "update": ("item_class_id", "name code level description parent_id move_to_top_level", """Rename it or
        change code, level or description, or move it (never inside itself); its items, parts and classes go
        with it."""),
    "set_attributes": ("item_class_id attributes", "", """Replace the class's OWN attributes (the whole list).
        Values items have for one taken off stay on them."""),
    "retire": ("item_class_id", "reason", "Take an empty class out of use (kept in the history)."),
    "restore": ("item_class_id", "", "Bring a retired class back into the tree."),
    "assign": ("target_id item_class_id", "", """Give an item or a catalogue part a class; item_class_id 'none'
        takes it away. Prefer the part: its items follow."""),
    "import": ("", "classes csv dry_run source", """Load a taxonomy the user has (their company's, or a standard
        they hold a licence for; never type one from memory: ISO 14224 and OREDA are copyrighted) as classes
        (JSON) or csv, one of them. Matched by path, so it can run again; conflicts are listed and left alone.
        dry_run (default true) reports what would change; nothing is written if any row is wrong."""),
    "load_starter": ("", "dry_run", """Reliafy's own starter taxonomy (pumps, motors, valves, instruments, HVAC
        and more, with typical attributes). Only when the user asks. dry_run default true."""),
    "create_condition": ("name", "parent_id kind unit code description",
                         "Add a condition to the register (maintenance guide topic conditions)."),
    "update_condition": ("condition_id", "name kind unit code description parent_id move_to_top_level",
                         "Rename, change or move a condition."),
    "retire_condition": ("condition_id", "reason", "Retire a condition: it stops applying anywhere."),
    "restore_condition": ("condition_id", "", "Bring a retired condition back: it applies again where it was."),
    "apply_condition": ("target_id condition_id", "value note",
                        "Record that a location, position, item or connection is exposed to it."),
    "exclude_condition": ("target_id condition_id", "note", "Stop an inherited condition there and below."),
    "remove_condition": ("target_id condition_id", "", "Take a condition or exclusion off the target."),
    "import_conditions": ("", "conditions csv dry_run source", "Load a register by path, like import."),
}

MANUFACTURERS: Table = {
    "create": ("name", "aliases", """Add a maker with the other names it goes by. Refused if a name is already
        another entry's: add an alias there instead."""),
    "update": ("manufacturer_id", "name add_aliases remove_aliases", "Rename it, or add or take off aliases."),
    "merge": ("manufacturer_id into_manufacturer_id", "", """Fold a duplicate into another: its items and parts
        move, its names become aliases. Confirm with the user first."""),
    "retire": ("manufacturer_id", "reason", "Take an entry nothing links to out of the register (kept in the history)."),
    "restore": ("manufacturer_id", "", "Bring a retired entry back."),
    "link": ("target_id manufacturer_id", "", """Link an item or (preferably) a part to its maker; manufacturer_id
        'none' unlinks. Its typed manufacturer text stays (or takes the register's name if it had none)."""),
    "link_names": ("", "dry_run", """Link every item and part whose typed manufacturer matches an entry and has
        no link yet; unmatched lists the texts that matched nothing, most used first. dry_run default true."""),
}

ATTACHMENTS: Table = {
    "photo_link": ("target_id", "caption", """A link for the user to add up to 20 photos of a position, location,
        item or work order from a phone in the next 30 minutes, with no sign-in. Give them the url (you can't
        send a photo file yourself). Then maintenance get.photo_link, and maintenance view_photo."""),
    "set_coords": ("target_id lat lon", "source", """Save a position's, item's or location's latitude and
        longitude (a work order's go on its position). source manual (default) or photo: use a photo's location
        only when the user has said to."""),
    "remove_photo": ("photo_id", "", "Remove a photo (the history keeps that it was there; the image is deleted)."),
    "link_photo": ("photo_id target_id", "", """Show a photo on another position, location, item or work order too
        (a nameplate from a work order, on its position)."""),
    "unlink_photo": ("photo_id target_id", "", "Take a photo off one place it shows (not its last: move or remove it)."),
    "move_photo": ("photo_id target_id", "from_id", "Move a photo to target_id: off from_id, or else off everywhere else."),
    "add_document": ("", "url upload_id target_id position_class title kind", """Add a document (a manual,
        datasheet, invoice, drawing, certificate) to an item, position, work order (open or closed) or function (target_id), or to a position class
        (one datasheet every pump of that model shares): a link (url, http(s)) or a PDF to keep here (upload_id
        from change upload_create, purpose document). Use this rather than links in notes. kind: manual, datasheet,
        invoice, drawing, certificate, other (default)."""),
    "remove_document": ("document_id", "",
                        "Remove a document (ids in the documents on the item, position, work order or class); a kept PDF is "
                        "deleted."),
    "update_doc": ("document_id", "title kind", "Change a document's title or kind."),
    "restore_doc": ("document_id", "", "Put a removed link back (a deleted PDF can't come back: add it again)."),
    "update_photo": ("photo_id", "caption", "Change a photo's caption ('' clears it)."),
    "clear_coords": ("target_id", "", "Take a position's, item's or location's coordinates off."),
}

# How often to do an RCM task: exact calculators, free on every plan. The fixed-interval
# one is the analyse tool's optimal_replacement.
RCM: Table = {
    "pf_interval": ("pf_interval pf_unit", "act_time onset_rate inspection_cost found_cost failure_cost "
                              "detection_probability unit current_interval current_unit failure_mode_id task_id "
                              "save_evidence", """How often to check for a
        warning sign that comes pf_interval (in pf_unit: hours, days, weeks, months or years) before the failure. The
        P-F interval alone gives it: half the P-F interval, or the net P-F interval (less act_time, the time needed to
        act, in pf_unit) when tighter. Costs never change that: with all three (inspection_cost, found_cost: fixing a
        warning in time, failure_cost) and onset_rate (failures a year if nothing is done), cost_optimal adds the
        cheapest interval and whether the check pays for itself. On a safety or environmental failure leave costs
        out: the task must make the risk tolerable whatever it costs. detection_probability: the chance a check finds
        a warning that's there (default 1). recommended is rounded down; current_interval + current_unit give the
        task's numbers now. pf_unit may be a unit of use (cycles, flight hours): the answer is then in it, without
        costs. save_evidence true, with failure_mode_id (task_id: which task, else its first on-condition one): also
        sets the task's interval to recommended, adds a line to the mode's notes and saves the calculation as its
        evidence (saved). With task_id, found_cost and failure_cost but no inspection_cost, the task's own cost
        is used (task_cost_used)."""),
    "ff_interval": ("", "failure_rate model_id distribution_id params model_unit target_unavailability "
                                 "test_cost repair_cost demand_rate consequence_cost unit current_interval current_unit "
                                 "failure_mode_id task_id save_evidence",
                                 """How often to test a protective device whose failure is hidden. The device:
        failure_rate (a year), a saved non-repairable model_id, or distribution_id + params with model_unit (a time).
        With target_unavailability (the chance it's failed when needed, e.g. 0.01), the longest interval that meets
        it; costs are optional: test_cost, repair_cost, demand_rate (demands a year) and consequence_cost (a demand
        met by a failed device) add cost_optimal, the cheapest interval (alone, without a target, they give it). Returns the interval, recommended (rounded down), the mean unavailability and
        cost a year there and, with current_interval + current_unit, the task's numbers now and whether they meet
        the target. A model in a unit of use (cycles, flight hours) answers in it, with a target and no costs.
        save_evidence true, with failure_mode_id (task_id optional): as pf_interval's. With task_id and demand_rate
        but no test_cost, the task's own cost is used (task_cost_used)."""),
    "optimise": ("task_id", "failure_mode_id model_type model_id planned_cost unplanned_cost pf_interval pf_unit "
                                 "act_time target_unavailability use as_rule value months", """The app's Optimise… on a task: how
        often to do it, for each failure mode it prevents, from that mode's life model (the one an earlier
        Optimise used, the decision's evidence or the position's model; model_type model or degradation_model
        + model_id to choose). Replace or restore: the cost-optimal age with its range across the model's 90%
        parameter bounds (planned_cost defaults to the task's cost, unplanned_cost to the one saved before or
        its class's); condition check: half the P-F interval (pf_interval, pf_unit, act_time); hidden
        function: the test interval for target_unavailability (default 0.01). Each mode's use is the interval
        in the task's unit. use true (with failure_mode_id when it prevents several): sets the task's
        interval, saves the calculation as the mode's evidence and adds a line to its notes. value true: instead,
        what a replace task is worth against not doing it over months from today (default 12): expected failures
        with and without it, their cost, the task's cost and the difference, not discounted; range across the 90%
        parameter bounds, one at a time."""),
}


WORKSPACE: Table = {
    "time_zone": ("time_zone", "", """Where the workspace is, so today, due dates and overdue follow its
        local calendar: an IANA name ('Australia/Brisbane', 'Europe/London'); '' clears it (UTC). Ask the user
        rather than guessing."""),
    "work_orders": ("work_orders", "", """Whether this workspace uses work orders: false hides work orders,
        visits and the to-do list and raises none; plans, schedules, forecasts and the record of work done stay, and
        nothing is deleted (true shows them again as they were). Ask the user first."""),
    "import_history": ("", "rows upload_id profile dry_run sheet", """Bring another system's records in, from rows or
        a CSV / Excel file (upload_id: guide topic import). sheet history (default): positions (made from their
        paths), items, when they were fitted and removed and whether they failed. Sheet 'work_orders': closed work
        orders, past work that moves no task. 'parts': the catalogue, stock and reorder points. 'plan': tasks, how
        often and when last done, and their packages. profile: a saved mapping's name
        (list.import_profiles) or one in full, for headings, codes and dates of its own. Every row is checked
        first; with any error nothing is written, and the problems come by row and column. What's already here is
        left alone, so a sheet can be sent again. dry_run (default true) reports what would be made: show it, then
        run with dry_run false. At most 5000 rows.
        sheet 'tree': rows are the asset tree instead, list.tree's columns: matched by ID, else Path; new ones
        made, matches updated or moved, nothing deleted; problems listed by row (guide topic register).
        sheet 'failure_reports': past failure reports, one a row (columns: guide topic failures); a row whose
        reference is already here is skipped. list.failure_reports format sheet writes the same rows."""),
    "save_import_profile": ("name", "sheet columns values date_format", """Keep a mapping by name for import_history: how
        another system's sheet is read. columns {field: the sheet's heading; '' to leave the field unread; a field
        left out goes by its usual names}; values {field: {code: meaning}}, e.g. {failed: {B01: yes, '*': no}}
        ('*': every other code); date_format day_first, month_first, year_first or auto. The same name replaces it.
        Suggest it from the headings, show the user, then save. Guide topic import."""),
    "remove_import_profile": ("name", "", "Take a saved mapping off the list; what came in with it stays."),
}


# The maintenance tool's work-management actions (executing work): hidden from
# tools/list and refused while work management is turned off (WORK_MANAGEMENT).
# Every work_orders.* action is one too. FRACAS (failure reports, their corrective
# actions, verification and closing) is reliability work and stays.
WORK_MANAGEMENT_ACTIONS = frozenset({"get.work_order", "list.work_orders", "list.performance", *people_tables.GUIDE_ONLY,
                                     *store_tables.WORK_MANAGEMENT, *request_tables.WORK_MANAGEMENT}) | CALENDAR_ACTIONS | job_tables.WORK_MANAGEMENT

TABLES: dict[str, tuple[str, Table]] = {
    "maintenance_get": ("kind", GET_KINDS), "maintenance_list": ("kind", LIST_KINDS),
    "maintenance_positions": ("action", POSITIONS), "maintenance_fitments": ("action", FITMENTS),
    "maintenance_items": ("action", ITEMS), "maintenance_failure_modes": ("action", FAILURE_MODES),
    "maintenance_tasks": ("action", TASKS), "maintenance_proposals": ("action", PROPOSALS),
    "maintenance_approvals": ("action", APPROVALS),
    "maintenance_work_orders": ("action", WORK_ORDERS), "maintenance_packages": ("action", PACKAGES),
    "maintenance_visits": ("action", VISITS), "maintenance_stops": ("action", STOPS),
    "maintenance_failure_reports": ("action", FAILURE_REPORTS), "maintenance_products": ("action", PRODUCTS),
    "maintenance_measurements": ("action", MEASUREMENTS), "maintenance_signals": ("action", SIGNALS),
    "maintenance_signal_data": ("action", SIGNAL_DATA),
    "maintenance_locations": ("action", LOCATIONS), "maintenance_parts": ("action", PARTS),
    "maintenance_reliability": ("action", RELIABILITY), "maintenance_models": ("action", POSITION_MODELS),
    "maintenance_topology": ("action", TOPOLOGY),
    "maintenance_item_classes": ("action", ITEM_CLASSES), "maintenance_manufacturers": ("action", MANUFACTURERS),
    "maintenance_attachments": ("action", ATTACHMENTS), "maintenance_workspace": ("action", WORKSPACE),
    "maintenance_progression": ("action", PROGRESSION), "maintenance_rcm": ("action", RCM),
    "maintenance_plans": ("action", PLANS), "maintenance_plan_data": ("action", PLAN_DATA),
    "maintenance_calendar": ("action", CALENDAR),
    "maintenance_trade_hours": ("action", TRADE_HOURS),
    "maintenance_people": ("action", people_tables.PEOPLE),
    "maintenance_people_data": ("action", people_tables.PEOPLE_DATA),
    "maintenance_requests": ("action", request_tables.REQUESTS),
    "maintenance_request_data": ("action", request_tables.REQUEST_DATA),
    "maintenance_stores": ("action", STORES), "maintenance_store_data": ("action", STORE_DATA),
    "maintenance_order_views": ("action", job_tables.ORDER_VIEWS), "maintenance_job_data": ("action", job_tables.JOB_DATA),
}
