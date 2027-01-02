"""An FMEA / RCM worksheet (Excel or CSV) added to one position's RCM.

The sheet is read and mapped by :func:`backend.services.rcm_import.build_tree`
(one row per failure mode,
function and functional failure carried down, consequence and decision-type
cells mapped onto Reliafy's categories), then added to the position through
the service's own methods, so every change is an ordinary event:
``add_function`` › ``add_functional_failure`` › ``add_failure_mode`` (under
its functional failure, or directly under the function when the sheet names
no functional failure for it), ``update_failure_mode`` (effects, notes),
``score_failure_mode`` (the FME(C)A columns) and ``decide_failure_mode``
(consequence and decision; a scheduled decision with an interval gets its
task, as when it's decided by hand).

A **Position** column says which position each row is on, inside the one imported onto (the
export writes it), so one file covers a pump, its seal and its bearing; a like position's file
goes on the same places inside this one (:mod:`backend.maintenance.rcm_sheet_places`).

Only ever adds. Every function and functional failure in the sheet is on the
position afterwards: one already there with the same text (case and spacing
aside; a functional failure under the same function) is used as it is. A
failure mode already on the position is left as it is, wherever it is (a
position's failure modes are unique by text), except that one with no
decision yet takes the sheet's, and one under nothing yet (from the failure
history) goes under the functional failure, or function, its row names. Nothing decided or written on the position is
changed or removed, so importing the same sheet again adds nothing. The
one exception is notes: a function, performance standard or functional
failure already there with no notes takes the sheet's (Function notes,
Standard notes, Functional failure notes); one with notes of its own keeps
them.

A function may have several performance standards: every distinct standard
cell under it is one (a row with the function and a standard alone lists one;
an existing function's old single text becomes the first), and, when the
function has more than one, a functional failure's own row names the one it
breaches. The export writes them that way. A failure mode may have several tasks: a second row for the same failure mode
(the same text, under the same function and functional failure) whose task
differs is that mode's next task, so the export's one-row-per-task layout
reads back. A second row whose decision is a scheduled outcome with its own
task (of any kind, the first row's too) or a redesign, where the combination
rules allow it, joins the first row's decision as a combination of tasks, in
row order: the export writes a
combination one row per member, so it reads back as the same decision. A task named in the sheet that is on the position already (the
same name, case and spacing aside) is linked, not made again: one task then
serves several modes. A shared task keeps its own interval: a row that names
it with another interval is a row error.

As every maintenance import: every row is checked first (:func:`plan`), and
with any error nothing is written; ``dry_run`` only reports what would be
added.
"""

from __future__ import annotations

import re
from dataclasses import replace

from backend import log_facts
from backend.maintenance import fmea, plan_dates, rcm_decisions, rcm_sheet_places
from backend.maintenance.service import (
    BASIS_TEXT, LONG_TEXT, MAX_AMOUNT, MAX_CAUSES, MAX_EVENTS, MAX_TASKS, SCHEDULED_OUTCOMES, SHORT_TEXT, Invalid, LimitReached,
    Maintenance, _basis_text, _interval, _norm_unit, _same_text, merged_notes, mode_notes, shortened,
)
from backend.services import excel, rcm_import

MAX_MODES = 500  # failure modes one import adds (each is a few events; a big FMEA goes in by system)
MAX_LINKS = 500  # links between functional failures one import adds
MAX_ROWS = 5000  # rows read from the sheet
SHOWN = 50  # errors, functions in the preview, rows listed in a message


def read_table(data: bytes, filename: str = "", sheet: str | None = None, header_row: int | None = None):
    """The sheet (an Excel sheet, or a CSV file) as an ``excel.Table``. Raises
    ``excel.ExcelError`` (user-facing) when it can't be read, or is too long."""
    if excel.is_excel(data, filename):
        table = excel.read_table(data, sheet, header_row, filename, max_rows=MAX_ROWS + 1)
    else:
        table = excel.read_csv(data, filename, max_rows=MAX_ROWS + 1)
    if len(table.rows) > MAX_ROWS:
        raise excel.ExcelError(f"The sheet has more than {MAX_ROWS:,} rows. Split it into smaller sheets, or "
                               "import one system at a time.")
    return replace(table, rows=[[excel.entered_cell(v) for v in r] for r in table.rows])


def default_options(table) -> dict:
    """The column mapping guessed from the header (the FMEA scoring columns map
    to the mode's scores), with the item and risk-rating columns kept in each
    mode's notes (what the import modal starts from)."""
    guess = excel.guess_mapping(table.header, rcm_import.FIELDS)
    return {"mapping": guess, "extra_columns": rcm_import.default_extra_columns(table.header, guess)}


def counts_new(links: list[dict]) -> int:
    return sum(1 for k in links if not k["existing"])


def _rows(rows: list[int]) -> str:
    listed = ", ".join(str(n) for n in rows[:8])
    return f"row{'s' if len(rows) != 1 else ''} {listed}{' …' if len(rows) > 8 else ''}"


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


_SPLIT_CAUSES = re.compile(r"[;\n\r]+")
_SPLIT_PLACE = re.compile(r"\s*[›>|]\s*")


def _norm(text) -> str:
    return " ".join(str(text or "").lower().split())


class _Places:
    """The positions inside the one a sheet is imported onto, found by name or
    tag, for the "Caused by (below)" cells."""

    def __init__(self, m: Maintenance, target_id: str):
        self.m, self.target_id = m, target_id
        kids: dict[str, list[str]] = {}
        for src, dst in m.s.pairs(m.org, "PART_OF"):
            kids.setdefault(dst, []).append(src)
        self.nodes = {p["id"]: p for p in m.s.nodes(m.org, "Position") if not p.get("retired")}
        self.inside: set[str] = set()
        stack = list(kids.get(target_id, []))
        while stack:
            at = stack.pop()
            if at not in self.inside:
                self.inside.add(at)
                stack.extend(kids.get(at, []))

    def find(self, name: str) -> tuple[dict | None, str | None]:
        """The one position inside the target with that name or tag, or why not."""
        key = _norm(name)
        named = [p for p in self.nodes.values() if key in (_norm(p["name"]), _norm(p.get("tag")))]
        here = [p for p in named if p["id"] in self.inside]
        if len(here) == 1:
            return here[0], None
        if len(here) > 1:
            tags = " and ".join(f"{p['name']} ({p.get('tag') or 'no tag'})" for p in here[:3])
            return None, f"two positions inside the target are called “{name}”: {tags}. Put the tag in the cell"
        if any(p["id"] == self.target_id for p in named):
            return None, f"“{name}” is the position this sheet is imported onto: a cause is on a position inside it"
        if named:
            return None, f"“{name}” isn't inside {self.nodes[self.target_id]['name']}"
        return None, f"there is no position “{name}” inside {self.nodes[self.target_id]['name']}"


def _resolve_causes(m: Maintenance, places: _Places, ff_match: dict | None, causes: list[dict],
                    errors: list[str], coming: dict | None = None) -> list[dict]:
    """The links one functional failure's "Caused by (below)" cells name: each
    ``{row, cause_id, position, position_id, text, existing}``. A cell that can't be resolved
    is a row error (nothing is written); the lower failure must be there already, or among
    ``coming`` ({position id: its functional failures this sheet adds}: cause_id None, found
    by its text once it's written)."""
    out: list[dict] = []
    linked = {c["id"] for c in m.s.out(m.org, ff_match["id"], "RESULTS_FROM")} if ff_match else set()
    for cell in causes:
        for part in _SPLIT_CAUSES.split(cell["text"]):
            part = part.strip()
            if not part:
                continue
            row = cell["row"]
            bits = _SPLIT_PLACE.split(part, maxsplit=1)
            if len(bits) != 2 or not bits[0].strip() or not bits[1].strip():
                errors.append(f"Row {row}: “{shortened(part, 80)[0]}” should read Position › Functional failure.")
                continue
            place, text = bits[0].strip(), bits[1].strip()
            pos, why = places.find(place)
            if pos is None:
                errors.append(f"Row {row}: {why}.")
                continue
            found = next((f for fn in m._functions_of(pos["id"]) for f in m._failures_of(fn["id"])
                          if _same_text(f["text"], text)), None)
            if found is None:
                text = next((t for t in (coming or {}).get(pos["id"], ()) if _same_text(t, text)), text)
                if any(_same_text(t, text) for t in (coming or {}).get(pos["id"], ())):
                    if not any(o["position_id"] == pos["id"] and _same_text(o["text"], text) for o in out):
                        out.append({"row": row, "cause_id": None, "position": pos["name"], "position_id": pos["id"],
                                    "text": text, "existing": False})
                    continue
                errors.append(f"Row {row}: no functional failure ‘{shortened(text, 80)[0]}’ on {pos['name']} yet. "
                              "Import that position's rows first, or correct the cell.")
                continue
            if any(o["cause_id"] == found["id"] for o in out):
                continue
            out.append({"row": row, "cause_id": found["id"], "position": pos["name"], "position_id": pos["id"],
                        "text": found["text"], "existing": found["id"] in linked})
    return out


def plan(m: Maintenance, position_id: str, table, options: dict | None, coming: dict | None = None) -> dict:
    """What the sheet's rows for one position add to it (nothing is written). Raises
    NotFound for a position that isn't in this workspace, Invalid for a
    mapping or sheet that can't be imported at all; problems with single rows
    are in ``errors`` (any error: nothing may be written) and ``warnings``.
    ``coming``: one position's rows of a sheet that covers several ({position id: the functional
    failures its rows add}, filled in here), so none of its rows adding anything isn't an error."""
    position = m._get(position_id, "Position")
    if position.get("retired"):
        raise Invalid(f"{position['name']} has been retired: pick a position that's still in use.")
    try:
        built = rcm_import.build_tree(table.header, table.rows, options or {}, table.row_numbers, keep_rows=True,
                                      allow_empty=coming is not None)
    except rcm_import.RcmImportError as err:
        raise Invalid(str(err)) from None

    errors: list[str] = list(built.get("errors") or [])  # a score out of range: a row error
    warnings: list[str] = list(built["warnings"])
    here = {" ".join(fm["text"].lower().split()): fm for fm in m._modes_on(position_id)}
    existing_fns = m._functions_of(position_id)
    seen: dict[str, dict] = {}  # failure mode text -> the mode planned from its first row
    # Tasks by name: on the position already, and (as the sheet is read) the ones
    # it will make, so a name used on several rows is one task serving them all.
    live_tasks = {_norm(t["name"]): {"id": t["id"], "name": t["name"], "interval": t["interval"], "unit": t["unit"]}
                  for t in m._tasks_on(position_id)}
    sheet_tasks: dict[str, dict] = {}
    already: list[int] = []  # rows whose failure mode is on the position already
    fills: list[dict] = []  # ... with no decision yet: it takes the row's
    repeated: list[int] = []
    no_unit: list[int] = []
    shortened_rows: list[int] = []
    standards_kept: list[str] = []
    workings_kept: list[str] = []
    notes_kept: list[str] = []  # rows already there with other notes of their own

    def notes_for(node: dict | None, given: str, what: str) -> str:
        """The notes to write: the sheet's for a new row, or for one already
        there with none; "" when there's nothing to write."""
        if not given:
            return ""
        if node is not None and (node.get("notes") or ""):
            if not _same_text(node.get("notes"), given):
                notes_kept.append(what)
            return ""
        return given
    functions: list[dict] = []
    counts = {"functions": 0, "failures": 0, "modes": 0, "decisions": 0, "scored": 0, "tasks": 0, "tasks_linked": 0,
              "standards": 0, "functions_existing": 0, "failures_existing": 0, "modes_existing": 0, "links": 0,
              "links_existing": 0, "modes_direct": 0, "combinations": 0, "modes_decided": 0, "modes_placed": 0}
    places = _Places(m, position_id)
    parts = _Parts(m)

    def needs(mode: dict) -> dict | None:
        return _checked_needs(m, mode.get("task_lsa"), mode["row"], parts, errors)

    left: list[dict] = []  # what the rows say and an import leaves: the point a check reads, the evidence linked

    def leave(planned: dict, mode: dict, task: str | None, shared: bool) -> None:
        """Notes how a further row's interval was worked out on the mode it adds to, and lists what stays behind."""
        said = mode.get("left") or {}
        # (A failure mode here with notes of its own keeps them as they are.)
        worked = said.get("worked")
        if worked and not planned.get("own_notes") and not rcm_import.says_working(planned["notes"], worked):
            planned["notes"] = shortened(f"{planned['notes']}\n{worked}".strip(), LONG_TEXT)[0]
        kept = {k: said[k] for k in ("point", "evidence") if said.get(k) and (k != "point" or (task and not shared))}
        if kept:
            left.append({"position": {"id": position_id, "name": position["name"]}, "task": task, "row": mode["row"]} | kept)

    placing: dict[str, int] = {}  # modes here under nothing yet -> the row that says where they go

    def waiting(modes: list[dict]) -> list[str]:
        """The failure modes here already, under no functional failure or function (from the history,
        say), that these rows put under one: their ids. One that's under something stays there."""
        out = []
        for mode in modes:
            there = here.get(_norm(shortened(mode["text"], SHORT_TEXT)[0]))
            if there and there["id"] not in placing and not m._on_spine(there["id"]) and not m._direct_under(there["id"]):
                placing[there["id"]] = mode["row"]
                out.append(there["id"])
        return out

    def plan_mode(mode: dict) -> dict | None:
        """One sheet row's failure mode as the import adds it, or None when it's
        on the position already, or repeats an earlier row (whose task, if any,
        went onto that row's mode)."""
        row, text = mode["row"], mode["text"]
        full = ""
        if len(text) > SHORT_TEXT:
            text, _ = shortened(text, SHORT_TEXT)
            full = mode["text"]
            shortened_rows.append(row)
        key = " ".join(text.lower().split())
        decision, counted = mode.get("decision"), _counts_from(mode, errors)
        there = here.get(key)
        if there is not None and key not in seen and (there.get("outcome") or not decision):
            already.append(row)
            return None
        if key in seen:
            # The same failure mode again: another member of its decision (a
            # combination of tasks), another task for it (the export writes one
            # row per task), or a repeat to pass over.
            member = _member(decision, seen[key], live_tasks, sheet_tasks, row, errors)
            if member is not None and mode.get("task_lsa") and member.get("task"):
                member["task_lsa"] = needs(mode)
            if member is not None:
                leave(seen[key], mode, member.get("task"), member["shared"])
                member["counts_from"] = counted
                counts["combinations"] += not seen[key]["members"]
                seen[key]["members"].append(member)
                if member.get("task"):
                    counts["tasks_linked" if member["shared"] else "tasks"] += 1
                return None
            extra = _extra_task(decision, seen[key], live_tasks, sheet_tasks, row, errors)
            if extra is None:
                repeated.append(row)
            else:
                if mode.get("task_lsa"):
                    extra["task_lsa"] = needs(mode)
                extra["counts_from"] = counted
                leave(seen[key], mode, extra["name"], extra["shared"])
                seen[key]["extra_tasks"].append(extra)
                counts["tasks_linked" if extra["shared"] else "tasks"] += 1
            return None
        notes = mode.get("notes") or ""
        if full:
            notes = f"Failure mode in full: {full}" + (f"\n{notes}" if notes else "")
        notes, cut = shortened(notes, LONG_TEXT) if len(notes) > LONG_TEXT else (notes, False)
        task = False
        shared = False  # a task on the position already (or an earlier row's), linked instead of made
        if decision and decision["outcome"] in SCHEDULED_OUTCOMES and decision.get("interval"):
            unit = _norm_unit(decision.get("interval_unit")) or "days"
            if not decision.get("interval_unit"):
                no_unit.append(row)
            try:
                _interval(decision["interval"], unit, "interval")
            except Invalid as err:
                errors.append(f"Row {row}: {err} Change it in the sheet and try again.")
            task = True
            shared = _shared_task(decision, live_tasks, sheet_tasks, row, errors)
        # Its FME(C)A fields (checked by the parser), written after the mode.
        scores = {k: mode[k] for k in fmea.FIELDS if mode.get(k) is not None}
        planned = {
            "row": row, "text": text, "effects": mode.get("effects") or "", "notes": notes,
            "consequence": mode.get("consequence"), "hidden": mode.get("hidden"), "decision": decision, "task": task,
            "shared": shared, "extra_tasks": [], "scores": scores,
            "members": [],  # further outcomes of its decision, from repeated rows (a combination)
            # Its task's Task ID and what it takes (put on the task after it's made).
            "task_lsa": needs(mode) if task else None,
            "counts_from": counted,  # what its task's next one counts from (plan_dates.py)
        }
        leave(planned, mode, decision.get("task") if task else None, shared)
        seen[key] = planned
        if there is not None:
            # On the position with nothing decided: it takes the row's decision, where it is, and
            # only what it has none of (its own effects, notes, consequence and scores stay).
            own_notes = bool(mode_notes(there.get("notes"), there.get("decision_notes")))
            fills.append(planned | {"id": there["id"], "scores": {}, "effects": "" if there.get("effects") else planned["effects"],
                                    "notes": "" if own_notes else planned["notes"], "own_notes": own_notes,
                                    "consequence": there.get("consequence") or planned["consequence"],
                                    "hidden": planned["hidden"] if there.get("hidden") is None else there["hidden"]})
            seen[key] = fills[-1]
            counts["modes_decided"] += 1
            counts["tasks" if not shared else "tasks_linked"] += task
            return None
        counts["modes"] += 1
        counts["decisions"] += bool(decision)
        counts["scored"] += bool(scores)
        counts["tasks" if not shared else "tasks_linked"] += task
        return planned

    for fn in built["functions"]:
        match = next((f for f in existing_fns if _same_text(f["text"], fn["text"])), None)
        # Its standards: the sheet's list, less the ones the function has (its old
        # single text counts as one, and becomes the list's first when more join it).
        listed = fn.get("standards") or ([fn["standard"]] if fn.get("standard") else [])
        have = [st["text"] for st in m._standards_of(match["id"])] if match else []
        if match and not have and match.get("standard"):
            have = [match["standard"]]
        new_standards = [x for x in listed if not any(_same_text(x, h) for h in have)]
        if match and new_standards and have:
            standards_kept.append(match["text"])
        basis = fn.get("standard_basis") or ""
        if len(basis) > BASIS_TEXT:
            errors.append(f"“{fn['text'][:60]}”: the working behind the performance standard is {len(basis):,} characters; at most "
                          f"{BASIS_TEXT:,}. Shorten it in the sheet, or attach it as a PDF after the import.")
            basis = ""
        elif basis:
            try:
                basis = _basis_text(basis)
            except Invalid as err:
                errors.append(f"“{fn['text'][:60]}”: {err}")
                basis = ""
        # The working goes into a new function's notes and rationale (add_function); a function
        # already there keeps its notes as they are, unless they hold it already.
        if match and basis and basis not in merged_notes(match.get("notes"), match.get("standard_basis")):
            workings_kept.append(match["text"])
        # Each standard's notes (by its text): new standards take them; one already
        # there only when it has none (the function's old single text has none).
        std_nodes = {_norm(st["text"]): st for st in m._standards_of(match["id"])} if match else {}
        standard_notes = {}
        for text, given in (fn.get("standard_notes") or {}).items():
            listed_as = next((x for x in listed if _norm(x) == _norm(text)), None)
            if listed_as is None:
                continue
            value = notes_for(std_nodes.get(_norm(text)), given, f"“{shortened(listed_as, 60)[0]}”")
            if value:
                standard_notes[listed_as] = value
        # A new function with one standard keeps the one text (no list yet), unless
        # its standard has notes (a standard holds notes only in the list).
        counts["standards"] += len(new_standards) if (match or len(listed) > 1 or standard_notes) else 0
        fn_plan_notes = notes_for(match, fn.get("notes") or "", f"“{shortened(fn['text'], 60)[0]}”")
        fn_plan = {"text": fn["text"], "standard": fn.get("standard") or "", "standard_basis": basis,
                   "notes": fn_plan_notes, "standard_notes": standard_notes,
                   "id": match and match["id"], "failures": [], "standards": new_standards,
                   # Every standard the sheet lists (to name the one a failure breaches).
                   "standards_listed": listed,
                   # Modes with no functional failure in the sheet: directly under the function.
                   "modes": [],
                   "waiting": waiting(fn.get("modes") or []) if fn["text"] != rcm_import.IMPORTED else []}
        for mode in fn.get("modes") or []:
            planned = plan_mode(mode)
            if planned is not None:
                fn_plan["modes"].append(planned)
                counts["modes_direct"] += 1
        existing_ffs = m._failures_of(match["id"]) if match else []
        for ff in fn["failures"]:
            ff_match = next((f for f in existing_ffs if _same_text(f["text"], ff["text"])), None)
            ff_plan = {"text": ff["text"], "id": ff_match and ff_match["id"], "modes": [], "links": [],
                       "breaches": ff.get("breaches") or "",
                       "waiting": waiting(ff["modes"]) if ff["text"] != rcm_import.IMPORTED else [],
                       "notes": notes_for(ff_match, ff.get("notes") or "", f"“{shortened(ff['text'], 60)[0]}”")}
            if ff.get("causes"):
                ff_plan["links"] = _resolve_causes(m, places, ff_match, ff["causes"], errors, coming)
                counts["links_existing"] += sum(1 for k in ff_plan["links"] if k["existing"])
                counts["links"] += sum(1 for k in ff_plan["links"] if not k["existing"])
                have = len(m.s.out(m.org, ff_match["id"], "RESULTS_FROM")) if ff_match else 0
                if have + counts_new(ff_plan["links"]) > MAX_CAUSES:
                    errors.append(f"“{shortened(ff['text'], 80)[0]}” would have more than {MAX_CAUSES} causes below it.")
            for mode in ff["modes"]:
                planned = plan_mode(mode)
                if planned is not None:
                    ff_plan["modes"].append(planned)
            if not ff_match and not ff_plan["modes"] and not ff_plan["links"] and ff["text"] == rcm_import.IMPORTED:
                continue  # a stand-in name for modes with none above them, and they're all here already
            counts["failures_existing" if ff_match else "failures"] += 1
            fn_plan["failures"].append(ff_plan)
        if not match and not fn_plan["failures"] and not fn_plan["modes"] and fn["text"] == rcm_import.IMPORTED:
            continue
        counts["functions_existing" if match else "functions"] += 1
        functions.append(fn_plan)
    counts["modes_existing"] = len(already) + len(fills)  # modes_decided of them take the sheet's decision
    counts["modes_placed"] = len(placing)  # ... and these go under the functional failure (or function) it names
    if coming is not None:
        coming[position_id] = [ff["text"] for fn in functions for ff in fn["failures"]]
    plain = [t if t["existing"] else _checked_needs(m, t, t["row"], parts, errors)
             for t in _plan_plain_tasks(m, position_id, built.get("tasks") or [], live_tasks, sheet_tasks, errors, no_unit)]
    counts["plain_tasks"] = sum(1 for t in plain if not t["existing"])
    counts["plain_tasks_existing"] = sum(1 for t in plain if t["existing"])
    name = position["name"]
    # A row whose failure mode is here already goes under nothing the sheet makes.
    placed = {f"Row {n}: no function above this failure mode" for n in already + [x["row"] for x in fills]}
    warnings = [w for w in warnings if w.partition(" — ")[0] not in placed]
    already = [n for n in already if n not in placing.values()]
    if placing:
        one = len(placing) == 1
        warnings.append(f"{_plural(len(placing), 'failure mode', 'failure modes')} on {name} already "
                        f"{'is' if one else 'are'} under nothing yet, so {'it goes' if one else 'they go'} where the sheet "
                        f"puts {'it' if one else 'them'} ({_rows(sorted(placing.values()))}).")
    if already:
        warnings.append(f"{_plural(len(already), 'failure mode is', 'failure modes are')} on {name} already, so "
                        f"{'it was' if len(already) == 1 else 'they were'} left as {'it is' if len(already) == 1 else 'they are'} "
                        f"({_rows(already)}).")
    if fills:
        warnings.append(f"{_plural(len(fills), 'failure mode', 'failure modes')} on {name} already "
                        f"{'has' if len(fills) == 1 else 'have'} no decision, so {'it takes' if len(fills) == 1 else 'they take'} "
                        f"the sheet's ({_rows([x['row'] for x in fills])}).")
    if repeated:
        warnings.append(f"{_plural(len(repeated), 'row repeats', 'rows repeat')} a failure mode from earlier in the "
                        f"sheet; only the first is added ({_rows(repeated)}).")
    if shortened_rows:
        warnings.append(f"{_plural(len(shortened_rows), 'failure mode is', 'failure modes are')} over {SHORT_TEXT} "
                        f"characters, so the name was shortened and the full text kept in its notes "
                        f"({_rows(shortened_rows)}).")
    if no_unit:
        warnings.append(f"{_plural(len(no_unit), 'interval has', 'intervals have')} no unit, so "
                        f"{'its task is' if len(no_unit) == 1 else 'their tasks are'} in days ({_rows(no_unit)}). "
                        "Map an Interval unit column to say otherwise.")
    for text in standards_kept[:5]:
        warnings.append(f"“{text[:80]}” is on {name} already with a performance standard; the sheet's "
                        "went beside it, in its list of performance standards.")
    for what in notes_kept[:5]:
        warnings.append(f"{what} is on {name} already with notes of its own; they were left as they are.")
    for text in workings_kept[:5]:
        warnings.append(f"“{text[:80]}” is on {name} already with notes and rationale of its own; the sheet's working "
                        "wasn't added to them (add it there by hand if it belongs).")

    return {"position": {"id": position_id, "name": name}, "functions": functions, "counts": counts, "plain": plain,
            "fills": fills, "built": built, "errors": errors, "warnings": warnings, "left": left}


def _within_limits(m: Maintenance, counts: dict) -> None:
    """The most one import adds, over every position it's for (Invalid or LimitReached)."""
    if counts["modes"] > MAX_MODES:
        raise Invalid(f"The sheet would add {counts['modes']:,} failure modes; one import adds at most {MAX_MODES:,} "
                      "to a position. Split the sheet (by system or function) and import each part.")

    if counts["links"] > MAX_LINKS:
        raise Invalid(f"The sheet would add {counts['links']:,} links between functional failures; one import adds "
                      f"at most {MAX_LINKS:,}. Split the sheet and import each part.")
    if m.limited:
        events = counts["functions"] + counts["failures"] + 4 * counts["modes"] + counts["tasks"] + counts["links"] \
            + counts["standards"] + counts["scored"] + 3 * counts["plain_tasks"] + 3 * counts["modes_decided"] + counts["modes_placed"]
        if m.s.event_count(m.org) + events > MAX_EVENTS:
            raise LimitReached(f"This maintenance workspace can't take {events:,} more recorded changes "
                               f"(its limit is {MAX_EVENTS:,}).")
        m._quota("Task", MAX_TASKS, adding=counts["tasks"] + counts["plain_tasks"])


def _counts_from(row: dict, errors: list[str]) -> str | None:
    """A row's "Next one counts from" cell as done or plan (plan_dates.py), None when blank; anything else is a
    row error."""
    try:
        return plan_dates.choice(row["counts_from"]) if row.get("counts_from") else None
    except Invalid as err:
        errors.append(f"Row {row['row']}: {err} Change it in the sheet and try again.")
        return None


def _plan_plain_tasks(m: Maintenance, position_id: str, tasks: list[dict], live_tasks: dict, sheet_tasks: dict,
                      errors: list[str], no_unit: list[int]) -> list[dict]:
    """The sheet's plain tasks (rows with a task and no failure mode) as the import adds them:
    each ``{row, name, interval, unit, outcome, reference, trade, hours, …, existing}``. One already
    on the position (the same Task ID, else the same name), or made by an earlier row, is
    ``existing`` and left as it is, so importing the same plan again adds nothing."""
    refs = {_norm(t.get("reference")) for t in m._tasks_on(position_id) if t.get("reference")}
    out: list[dict] = []
    for t in tasks:
        row = t["row"]
        unit = _norm_unit(t.get("unit")) or "days"
        if not t.get("unit"):
            no_unit.append(row)
        try:
            interval = _interval(t["interval"], unit, "interval")
        except Invalid as err:
            errors.append(f"Row {row}: {err} Change it in the sheet and try again.")
            continue
        name = shortened(t["name"], SHORT_TEXT)[0]
        ref = _norm(t.get("reference"))
        key = _norm(name)
        existing = (ref and ref in refs) or key in live_tasks or key in sheet_tasks
        if not existing:
            sheet_tasks[key] = {"name": name, "interval": interval, "unit": unit, "row": row}
            if ref:
                refs.add(ref)
        out.append({**t, "name": name, "interval": interval, "unit": unit, "existing": bool(existing),
                    "counts_from": _counts_from(t, errors)})
    return out


def _shared_task(decision: dict, live_tasks: dict, sheet_tasks: dict, row: int, errors: list[str]) -> bool:
    """Whether a scheduled decision's task is one the position has already, or
    one an earlier row of the sheet makes (then it's linked, not made again).
    Such a task keeps its interval: a row asking for another is a row error."""
    name = str(decision.get("task") or "").strip()
    if not name:
        return False
    unit = _norm_unit(decision.get("interval_unit")) or "days"
    try:
        interval = _interval(decision["interval"], unit, "interval")
    except Invalid:
        return False  # said already
    key = _norm(name)
    task = live_tasks.get(key) or sheet_tasks.get(key)
    if task is None:
        sheet_tasks[key] = {"name": name, "interval": interval, "unit": unit, "row": row}
        return False
    if (interval, unit) != (task["interval"], task["unit"]):
        where = "a task on the position already" if key in live_tasks else f"the task row {task['row']} makes"
        errors.append(f"Row {row}: “{task['name']}” is {where}, every {task['interval']:g} {task['unit']}; this "
                      f"row says every {interval:g} {unit}. Use the task's interval (it is shared), or give this "
                      "task another name.")
    return True


def _member(decision, planned: dict, live_tasks: dict, sheet_tasks: dict, row: int,
            errors: list[str]) -> dict | None:
    """A repeat row's decision as the next member of the first row's (a
    combination of tasks: {outcome, task, interval, unit, shared}), or None
    when it can't be one: no decision, an outcome the combination rules don't
    allow beside the others (a second redesign, run to failure, accept), a
    task the decision has already, or a scheduled member without an interval
    (a combination's every task needs one, the first row's too). One kind may
    come on several rows (a weekly top-up and an annual deep clean), each its
    own member with its own task."""
    first = planned["decision"] or {}
    if not decision or not first:
        return None
    outcomes = [first["outcome"], *(x["outcome"] for x in planned["members"])]
    outcome = decision["outcome"]
    if not rcm_decisions.combination_ok([*outcomes, outcome]):
        return None
    if first["outcome"] in SCHEDULED_OUTCOMES and not first.get("interval"):
        return None
    if outcome == "redesign":
        return {"outcome": outcome, "task": None, "shared": False}
    found = {"on_found": decision["on_found"]} if decision.get("on_found") else {}
    if not decision.get("interval"):
        return None
    unit = _norm_unit(decision.get("interval_unit")) or "days"
    try:
        interval = _interval(decision["interval"], unit, "interval")
    except Invalid as err:
        errors.append(f"Row {row}: {err} Change it in the sheet and try again.")
        return None
    name = str(decision.get("task") or "").strip()
    if name and _norm(name) in [_norm(first.get("task"))] + [_norm(x.get("task")) for x in planned["members"]]:
        return None  # one task can't be two members of a combination
    shared = _shared_task(decision, live_tasks, sheet_tasks, row, errors)
    return {"outcome": outcome, "task": shortened(name, SHORT_TEXT)[0] if name else "", "interval": interval,
            "unit": unit, "shared": shared} | found


def _extra_task(decision, planned: dict, live_tasks: dict, sheet_tasks: dict, row: int,
                errors: list[str]) -> dict | None:
    """A repeat row's task for a failure mode planned already: its next task
    ({name, interval, unit, outcome, shared}), or None when the row brings no
    new task (the same task again, or none)."""
    if not decision or decision["outcome"] not in SCHEDULED_OUTCOMES or not decision.get("interval"):
        return None
    name = str(decision.get("task") or "").strip()
    first = planned["decision"] or {}
    have = [_norm(first.get("task"))] + [_norm(x["name"]) for x in planned["extra_tasks"]]
    if not name or _norm(name) in have:
        return None
    unit = _norm_unit(decision.get("interval_unit")) or "days"
    try:
        interval = _interval(decision["interval"], unit, "interval")
    except Invalid as err:
        errors.append(f"Row {row}: {err} Change it in the sheet and try again.")
        return None
    shared = _shared_task(decision, live_tasks, sheet_tasks, row, errors)
    return {"name": shortened(name, SHORT_TEXT)[0], "interval": interval, "unit": unit,
            "outcome": decision["outcome"], "shared": shared}


class _Parts:
    """The parts register by name and part number, read once, when a sheet's Spares cells first ask."""

    def __init__(self, m: Maintenance):
        self.m, self.by_key = m, None

    def find(self, text: str) -> str | None:
        """The id of the one live part with that name or part number; None with none, or several."""
        if self.by_key is None:
            self.by_key = {}
            for part in self.m.s.nodes(self.m.org, "Part"):
                if not part.get("retired"):
                    for key in {_norm(part.get("name")), _norm(part.get("part_number"))} - {""}:
                        self.by_key.setdefault(key, set()).add(part["id"])
        found = self.by_key.get(_norm(text), ())
        return next(iter(found)) if len(found) == 1 else None


def _checked_needs(m: Maintenance, lsa: dict | None, row: int, parts: _Parts, errors: list[str]) -> dict | None:
    """What a row says its task takes (backend.services.task_needs.read), checked before anything is
    written: its sections as the task's record holds them, in ``record``. What the record wouldn't take
    is a row error."""
    if not lsa:
        return lsa
    spares = [{**x} | ({"part_id": found} if (found := parts.find(x["name"])) else {}) for x in lsa.get("spares") or []]
    access = {k: lsa[k] for k in ("permits", "downtime_hours") if lsa.get(k) is not None}
    record = {}
    for key, value in (("labour", lsa.get("labour")), ("tools", lsa.get("tools")), ("spares", spares),
                       ("consumables", lsa.get("consumables")), ("access", access)):
        try:
            checked = m._checked_resource(key, value) if value else None
        except Invalid as err:
            errors.append(f"Row {row}: {err}")
            continue
        if checked is not None:
            record[key] = checked
    if lsa.get("cost") is not None and lsa["cost"] > MAX_AMOUNT:
        errors.append(f"Row {row}: what the task costs each time is at most {MAX_AMOUNT:,.0f}.")
    return {**lsa, "record": record}


def _put_task_lsa(m: Maintenance, task_id: str | None, lsa: dict | None) -> None:
    """A row's Task ID, trade, labour, tools, parts, permits and cost on the task it made or names: its
    reference, its trade, its LSA record (Labour hours alone are one labour line: one person, that
    trade) and its cost each time. Only adds, as the import does: what the task has of its own stays."""
    if not task_id or not lsa:
        return
    task = m._get(task_id, "Task")
    if task.get("retired"):
        return
    changes = {}
    if lsa.get("reference") and not task.get("reference"):
        changes["reference"] = shortened(lsa["reference"], SHORT_TEXT)[0]
    if lsa.get("trade") and not task.get("trade"):
        changes["trade"] = shortened(lsa["trade"], SHORT_TEXT)[0]
    if changes:
        m.update_task(task_id, **changes)
    has = task.get("resources") or {}
    record = {k: v for k, v in (lsa.get("record") or {}).items() if not has.get(k)}
    if lsa.get("hours") is not None and not has.get("labour"):
        trade = shortened(lsa.get("trade") or task.get("trade") or "", SHORT_TEXT)[0]
        record["labour"] = [{"trade": trade, "people": 1, "hours": lsa["hours"]}]
    if record:
        m.set_task_resources(task_id, record)
    if lsa.get("cost") is not None and task.get("cost") is None:
        m.set_task_cost(task_id, lsa["cost"])


def _task_on(m: Maintenance, position_id: str, name) -> str | None:
    """A live task on the position with that name (one the sheet made just now too)."""
    key = _norm(name)
    return next((t["id"] for t in m._tasks_on(position_id) if _norm(t["name"]) == key), None) if key else None


def _write(m: Maintenance, position_id: str, functions: list[dict], fills: list[dict]) -> None:
    there = {t["id"] for t in m._tasks_on(position_id)}

    def counts_from(task_id: str | None, row: dict) -> None:
        """What the next one of a task the sheet made counts from; one there already keeps its own."""
        if task_id and row.get("counts_from") and task_id not in there:
            m.set_task_counts_from(task_id, row["counts_from"])

    def task_named(name) -> str | None:
        return _task_on(m, position_id, name)

    def write_mode(mode: dict, mode_id: str) -> None:
        """What a planned mode carries beyond its text: effects and notes, its
        FME(C)A scores, its decision (with its task) and any further tasks."""
        if mode["effects"] or mode["notes"]:
            m.update_failure_mode(mode_id, effects=mode["effects"] or None, notes=mode["notes"] or None)
        if mode.get("scores"):
            m.score_failure_mode(mode_id, mode["scores"])
        if mode["consequence"] or mode["decision"] or mode.get("hidden") is not None:
            decision = mode["decision"]
            # A task the position has (or an earlier row made) is the decision's, linked.
            shared = task_named(decision.get("task")) if mode.get("shared") and decision else None
            if decision and mode.get("members"):
                # A combination of tasks: the first row's decision, then each repeated row's outcome.
                first = {k: decision[k] for k in ("outcome", "task", "interval", "interval_unit", "on_found")
                         if decision.get(k)}
                if shared:
                    first["task_id"] = shared
                decision = {k: v for k, v in decision.items() if k not in ("outcome", "task", "interval",
                                                                         "interval_unit", "rtf_basis", "on_found")}
                decision["outcomes"] = [first] + [
                    {"outcome": x["outcome"]} if x["outcome"] == "redesign" else
                    {"outcome": x["outcome"], "interval": x["interval"], "interval_unit": x["unit"]}
                    | ({"task": x["task"]} if x["task"] else {})
                    | ({"on_found": x["on_found"]} if x.get("on_found") else {})
                    | ({"task_id": task_named(x["task"])} if x["shared"] and task_named(x["task"]) else {})
                    for x in mode["members"]]
                shared = None
            # strict=False: a sheet's decision is kept as written, and its read flags any the RCM
            # decision diagram wouldn't make (rcm_decisions.advice).
            m.decide_failure_mode(mode_id, mode["consequence"] or None, decision if decision else ...,
                                  task_id=shared, hidden=True if mode.get("hidden") else ..., strict=False)
            fm = m._get(mode_id, "FailureMode")
            if fm.get("outcomes"):
                # A combination: its members in order, the first row's then each repeated row's.
                for member, row in zip(fm["outcomes"], [mode, *(mode.get("members") or [])]):
                    _put_task_lsa(m, member.get("task_id"), row.get("task_lsa"))
                    counts_from(member.get("task_id"), row)
            else:
                _put_task_lsa(m, fm.get("task_id"), mode.get("task_lsa"))
                counts_from(fm.get("task_id"), mode)
        for extra in mode.get("extra_tasks") or []:
            have = task_named(extra["name"])
            if have:
                m.link_task(have, mode_id)
            else:
                have = m.add_mode_task(mode_id, extra["name"], extra["interval"], extra["unit"], extra["outcome"],
                                       strict=False)["id"]
            _put_task_lsa(m, have, extra.get("task_lsa"))
            counts_from(have, extra)

    for fn in functions:
        # A new function with one standard keeps the one text; with several (or
        # notes on its standard, which only a standard of the list holds), the list.
        std_notes = fn.get("standard_notes") or {}
        as_list = len(fn.get("standards_listed") or []) > 1 or bool(std_notes)
        one = fn["standard"] if not as_list else ""
        if fn["id"]:
            fn_id = fn["id"]
            if fn.get("notes"):
                m.update_function(fn_id, notes=fn["notes"])
        else:
            fn_id = m.add_function(position_id, fn["text"], one, standard_basis=fn["standard_basis"],
                                   notes=fn.get("notes") or None)["id"]
        for text in fn.get("standards") or []:
            if fn["id"] or as_list:
                m.add_standard(fn_id, text, notes=std_notes.get(text) or None)
        # Notes for standards already there (with none of their own): add_standard
        # finds the one with that text (the old single text made the list's first).
        for text, value in std_notes.items():
            if text not in (fn.get("standards") or []):
                m.add_standard(fn_id, text, notes=value)
        by_text = {_norm(st["text"]): st["id"] for st in m._standards_of(fn_id)}
        for mode in fn.get("modes") or []:  # directly under the function: no functional failure in the sheet
            write_mode(mode, m.add_failure_mode(position_id, mode["text"], function_id=fn_id)["id"])
        for mode_id in fn.get("waiting") or []:
            m.assign_failure_mode(mode_id, None, function_id=fn_id)
        for ff in fn["failures"]:
            breach = by_text.get(_norm(ff.get("breaches")))
            if ff["id"]:
                ff_id = ff["id"]
                if breach and not [st for st in m.s.out(m.org, ff_id, "BREACHES") if not st.get("removed")]:
                    m.update_functional_failure(ff_id, standard_id=breach)
                if ff.get("notes"):
                    m.update_functional_failure(ff_id, notes=ff["notes"])
            else:
                ff_id = m.add_functional_failure(fn_id, ff["text"], standard_id=breach, notes=ff.get("notes") or None)["id"]
            for mode in ff["modes"]:
                write_mode(mode, m.add_failure_mode(position_id, mode["text"], functional_failure_id=ff_id)["id"])
            for mode_id in ff["waiting"]:
                m.assign_failure_mode(mode_id, ff_id)
            for link in ff["links"]:
                if link["existing"]:
                    continue
                # One this sheet adds too is on its position by now (positions below are written first).
                cause = link["cause_id"] or next(f["id"] for g in m._functions_of(link["position_id"])
                                                 for f in m._failures_of(g["id"]) if _same_text(f["text"], link["text"]))
                m.link_cause(ff_id, cause)
    for mode in fills:
        write_mode(mode, mode["id"])


def _plan_places(m: Maintenance, position_id: str, table, options: dict | None) -> tuple[list[dict], dict]:
    """The sheet planned position by position (its Position column, :mod:`rcm_sheet_places`; the one
    imported onto when there's none): the plans in the sheet's order, and what they come to
    together ({position, counts, errors, warnings, values, skipped_rows, outcome_source})."""
    top = m._get(position_id, "Position")
    if top.get("retired"):
        raise Invalid(f"{top['name']} has been retired: pick a position that's still in use.")
    groups, errors, warnings = rcm_sheet_places.split(m, position_id, table, options)
    coming: dict | None = {} if len(groups) > 1 else None
    plans: dict[str, dict] = {}
    # The lowest first: a failure's causes are on positions inside its own, and may be this sheet's too.
    for g in sorted(groups, key=lambda g: -g["depth"]):
        plans[g["position_id"]] = plan(m, g["position_id"], g["table"], options, coming) | {"depth": g["depth"]}
    ordered = [plans[g["position_id"]] for g in groups]
    counts: dict[str, int] = {}
    values: dict[str, dict] = {}
    for p in ordered:
        for k, n in p["counts"].items():
            counts[k] = counts.get(k, 0) + n
        for kind, seen in p["built"]["values"].items():
            merged = values.setdefault(kind, {})
            for v in seen:
                merged[v["value"]] = {**v, "count": v["count"] + merged.get(v["value"], {}).get("count", 0)}
        errors += p["errors"]
        warnings += p["warnings"]
    if coming is not None and not (counts["modes"] or counts["modes_existing"] or counts["links"] or counts["links_existing"]
                                   or counts["plain_tasks"] or counts["plain_tasks_existing"]):
        raise Invalid("No failure modes found in the sheet. Check the header row and the column mapped to Failure mode.")
    _within_limits(m, counts)
    return ordered, {
        "position": {"id": position_id, "name": top["name"]}, "counts": counts, "errors": errors, "warnings": warnings,
        "values": {k: list(v.values()) for k, v in values.items()},
        "left": [x for p in ordered for x in p["left"]],
        "skipped_rows": sum(p["built"]["counts"]["skipped_rows"] for p in ordered),
        "outcome_source": ordered[0]["built"]["outcome_source"] if ordered else None}


@log_facts.logged("import", log_facts.sheet("rcm", at=2))
def run(m: Maintenance, position_id: str, table, options: dict | None, dry_run: bool = True) -> dict:
    """Add the sheet to the position's RCM, each row on the position its Position cell names
    (see :func:`plan`). With any error, or ``dry_run``, nothing is written. The answer is the
    same either way: what is (or would be) added, what's there already, and why rows were
    skipped; ``positions``, when it covers more than one, says how much goes on each."""
    plans, total = _plan_places(m, position_id, table, options)
    write = not dry_run and not total["errors"]
    if write:
        for p in sorted(plans, key=lambda p: -p["depth"]):
            _write(m, p["position"]["id"], p["functions"], p["fills"])
            for t in p["plain"]:
                if t["existing"]:
                    continue
                made = m.create_task(p["position"]["id"], t["name"], t["interval"], t["unit"], outcome=t.get("outcome"),
                                     reference=shortened(t.get("reference") or "", SHORT_TEXT)[0],
                                     trade=shortened(t.get("trade") or "", SHORT_TEXT)[0],
                                     counts_from=t.get("counts_from"))
                _put_task_lsa(m, made["id"], {k: v for k, v in t.items() if k in ("hours", "trade", "record", "cost")})
    counts = {**total["counts"], "rows": len(table.rows), "skipped_rows": total["skipped_rows"],
              "errors": len(total["errors"])}
    several = len(plans) > 1
    preview = [{
        "text": fn["text"], "new": not fn["id"], "modes": len(fn.get("modes") or []),
        "failures": [{"text": ff["text"], "new": not ff["id"], "modes": len(ff["modes"])} for ff in fn["failures"]],
    } | ({"position": p["position"]} if several else {}) for p in plans for fn in p["functions"]][:SHOWN]
    out = {
        "dry_run": not write, "ok": not total["errors"], "position": total["position"],
        "sheet": table.sheet, "header_row": table.header_row,
        "counts": counts, "functions": preview,
        # The plain tasks (rows with a task and no failure mode): what each adds, or that it's there.
        "tasks": [{"row": t["row"], "name": t["name"], "interval": t["interval"], "unit": t["unit"],
                   "reference": t.get("reference") or "", "new": not t["existing"]}
                  for p in plans for t in p["plain"]][:SHOWN],
        "errors": total["errors"][:SHOWN], "warnings": total["warnings"], "notes": table.notes,
        "values": total["values"], "outcome_source": total["outcome_source"],
        # What the sheet says and an import leaves: each check's measuring point (task_id once it's added, so this
        # position's own can be made for it), and the evidence its decisions had.
        "left": {"points": [{**x["point"], "task": x["task"], "position": x["position"], "row": x["row"]}
                            | ({"task_id": _task_on(m, x["position"]["id"], x["task"])} if write else {})
                            for x in total["left"] if x.get("point")],
                 "evidence": list(dict.fromkeys(x["evidence"] for x in total["left"] if x.get("evidence")))},
    }
    if several:
        out["positions"] = [{**p["position"], "modes": p["counts"]["modes"], "decisions": p["counts"]["decisions"]
                             + p["counts"]["modes_decided"], "tasks": p["counts"]["tasks"] + p["counts"]["plain_tasks"]}
                            for p in plans]
    return out
