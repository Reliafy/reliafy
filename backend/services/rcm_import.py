"""Turn an FMEA / RCM spreadsheet into an RCM worksheet tree.

Typical FMEA and RCM worksheets are one row per failure mode, with the
function and functional failure written once and left blank (or merged) on
the rows below. :func:`build_tree` reads such a table — from any source, via
:mod:`backend.services.excel` in practice — through a column mapping::

    {"function": "Function", "failure": "Functional failure",
     "mode": "Failure mode", "effects": "Effect", ...}

into the ``functions → failures → modes`` tree that
:func:`backend.maintenance.rcm_decisions.clean_tree` validates, and that
:mod:`backend.maintenance.rcm_sheet` then adds to a position:

* ``mode`` is the only required column; ``function`` / ``failure`` carry down
  from the row above when blank; with no function mapped at all every mode
  goes under one "Imported" function, and a mode with no functional failure
  above it (the column not mapped, or blank before any failure is named under
  its function) goes directly under its function, as an FMEA worksheet reads;
* consequence and decision-type cells are free text mapped onto Reliafy's
  categories — by an explicit per-value map from the user, else by
  :func:`guess_consequence` / :func:`guess_outcome` where the wording is
  unambiguous, else left unset (never guessed at random);
* a task / interval with no decision type can't be a decision (a decision
  needs its outcome), so it's kept in the mode's notes instead;
* the FME(C)A columns (severity / occurrence / detection, cause, the local
  and next higher effects, the detection method, the recommended action with
  its owner and due date, the criticality figures) land on the mode as its
  scores (:mod:`backend.maintenance.fmea`); a score outside 1 to 10 is a row
  error; an RPN column is only compared with severity × occurrence ×
  detection (a mismatch is a warning), never stored;
* columns with no home in the worksheet (item, tag, risk rating…) can be
  appended to the mode's notes as "Item 12 · Risk High".
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

from backend.errors import client_message
from backend.maintenance import fmea
from backend.maintenance import rcm_decisions as rcm
from backend.services import task_needs
from backend.services.excel import has_words as _has
from backend.services.excel import norm

MAX_MODES = 5000
MAX_TEXT = 2000
MAX_NOTES = 4000  # a row's notes and rationale (the service's LONG_TEXT)
MAX_LISTED_VALUES = 100

IMPORTED = "Imported"

# Column-mapping targets, with header synonyms for the auto-guess (see
# backend.services.excel.guess_mapping).
FIELDS = [
    {"id": "position", "label": "Position",
     "help": "Optional: which position each row is on, inside the one you import onto: its name, its tag, or its "
             "path (“Escalator 3 › Drive unit › Step chain”). Blank cells carry down.",
     "synonyms": ["position", "position path"]},
    {"id": "function", "label": "Function",
     "help": "What the asset must do. Blank cells carry down from the row above.",
     "synonyms": ["function", "function description", "primary function", "functions", "system function"]},
    {"id": "function_notes", "label": "Function notes",
     "help": "Optional: the function's notes and rationale. Written once per function (blank cells below it are fine).",
     "synonyms": ["function notes", "function rationale", "function note", "notes on function"]},
    {"id": "standard", "label": "Performance standard",
     "help": "Optional: how well it must do it.",
     "synonyms": ["performance standard", "standard", "performance", "performance requirement"]},
    {"id": "standard_notes", "label": "Standard notes",
     "help": "Optional: the notes and rationale of the performance standard on the same row.",
     "synonyms": ["standard notes", "performance standard notes", "standard rationale", "standard note"]},
    {"id": "standard_basis", "label": "Standard working",
     "help": "Optional: how the standard was worked out (Markdown is fine). It goes into the function's notes and "
             "rationale, under a Working line. Blank cells carry down.",
     "synonyms": ["standard working", "working", "basis", "standard basis", "performance standard basis",
                  "how the standard was calculated", "standard calculation", "calculation", "derivation"]},
    {"id": "failure", "label": "Functional failure",
     "help": "How it fails to do it. Blank cells carry down.",
     "synonyms": ["functional failure", "functional failures", "failure", "failure description", "function failure", "loss of function"]},
    {"id": "failure_notes", "label": "Functional failure notes",
     "help": "Optional: the functional failure's notes and rationale. Written once per functional failure.",
     "synonyms": ["functional failure notes", "functional failure rationale", "failure notes", "functional failure note"]},
    {"id": "causes", "label": "Caused by (below)",
     "help": "Optional: functional failures on positions inside this one that cause it, as “Position › Failure”, separated by “;”.",
     "synonyms": ["caused by (below)", "caused by below", "caused by", "causes below", "lower-level causes", "results from"]},
    {"id": "mode", "label": "Failure mode", "required": True,
     "help": "What causes the functional failure (one row per mode).",
     "synonyms": ["failure mode", "failure modes", "mode", "potential failure mode", "cause of failure"]},
    {"id": "effects", "label": "End effect",
     "help": "What happens when it fails (the RCM's failure effects; the FMEA's end effect).",
     "synonyms": ["failure effect", "failure effects", "effect", "effects", "effect of failure", "potential effect", "potential effects of failure", "end effect", "end effects", "consequence description"]},
    {"id": "cause", "label": "Cause(s)",
     "help": "FMEA: what brings the failure mode about (the mechanism).",
     "synonyms": ["cause", "causes", "failure cause", "mechanism", "failure mechanism", "root cause", "potential cause", "potential causes"]},
    {"id": "effect_local", "label": "Local effect",
     "help": "FMEA: the effect on the item itself.",
     "synonyms": ["local effect", "local effects"]},
    {"id": "effect_next", "label": "Next higher effect",
     "help": "FMEA: the effect one level up.",
     "synonyms": ["next higher effect", "next level effect", "next effect", "next higher level effect"]},
    {"id": "detection_method", "label": "Detection method",
     "help": "FMEA: how the failure is detected, or the current controls.",
     "synonyms": ["detection method", "current controls", "controls", "prevention controls", "detection controls", "detection methods",
                  "current design controls detection", "current process controls detection", "current controls detection"]},
    {"id": "severity", "label": "Severity",
     "help": "FMEA score, a whole number 1 (no effect) to 10 (hazardous, no warning).",
     "synonyms": ["severity", "sev", "s"]},
    {"id": "occurrence", "label": "Occurrence",
     "help": "FMEA score, a whole number 1 (almost never) to 10 (almost certain).",
     "synonyms": ["occurrence", "occ", "occur", "o", "probability", "likelihood"]},
    {"id": "detection", "label": "Detection",
     "help": "FMEA score, a whole number 1 (almost certain to detect) to 10 (cannot detect).",
     "synonyms": ["detection", "detectability", "det", "detec", "d"]},
    {"id": "rpn", "label": "RPN (checked, not stored)",
     "help": "The sheet's risk priority number is compared with severity × occurrence × detection; a mismatch is a warning. Reliafy works it out itself.",
     "synonyms": ["rpn", "r.p.n.", "risk priority number"]},
    {"id": "action", "label": "Recommended action",
     "help": "FMEA: what to do about it (the RCM task is the Task column).",
     "synonyms": ["recommended action", "recommended actions"]},
    {"id": "action_owner", "label": "Action owner",
     "help": "Who owns the recommended action.",
     "synonyms": ["action owner", "owner", "responsibility", "responsible", "responsible person",
                  # AIAG's one column for both: the name and the date stay together as the owner
                  "responsibility target completion date", "responsibility and target completion date"]},
    {"id": "action_due", "label": "Action due",
     "help": "When the action is due (a date).",
     "synonyms": ["action due", "target date", "due date", "target completion date", "due"]},
    {"id": "action_status", "label": "Action status",
     "help": "Open, in progress or done.",
     "synonyms": ["action status", "status"]},
    {"id": "failure_rate", "label": "Failure rate",
     "help": "Criticality: λ, failures per unit of the time unit.",
     "synonyms": ["failure rate", "lambda", "λ", "rate"]},
    {"id": "time_unit", "label": "Time unit",
     "help": "The unit the failure rate and operating time are in (hours by default).",
     "synonyms": ["time unit", "rate unit"]},
    {"id": "rate_source", "label": "Rate source",
     "help": "Where the failure rate comes from: entered, model or data.",
     "synonyms": ["rate source", "source of rate", "failure rate source"]},
    {"id": "mode_ratio", "label": "Mode ratio",
     "help": "Criticality: α, the share (0 to 1) of the item's failures that are this mode.",
     "synonyms": ["mode ratio", "alpha", "α", "failure mode ratio"]},
    {"id": "loss_probability", "label": "Loss probability",
     "help": "Criticality: β (0 to 1), the chance the effect is the loss the severity class names.",
     "synonyms": ["loss probability", "beta", "β", "failure effect probability", "conditional probability"]},
    {"id": "operating_time", "label": "Operating time",
     "help": "Criticality: t, in the time unit.",
     "synonyms": ["operating time", "mission time", "exposure time"]},
    {"id": "severity_class", "label": "Severity class",
     "help": "Criticality: I Catastrophic, II Critical, III Marginal or IV Minor.",
     "synonyms": ["severity class", "severity classification", "severity category", "hazard class"]},
    {"id": "consequence", "label": "Consequence",
     "help": "Safety / environmental / operational / non-operational / hidden — values are mapped below.",
     "synonyms": ["consequence", "consequences", "consequence category", "failure consequence", "consequence type", "consequence class", "category"]},
    {"id": "outcome", "label": "Decision / task type",
     "help": "On-condition, replace at age, run-to-failure… — values are mapped below.",
     "synonyms": ["task type", "decision", "maintenance strategy", "strategy", "task category", "maintenance type", "policy", "maintenance policy", "action type", "task class", "decision outcome"]},
    {"id": "rtf_basis", "label": "Run-to-failure basis",
     "help": "Optional: why a run-to-failure row runs to failure: random (failures come at random) or uneconomic "
             "(prevention costs more than the failure). The export writes it.",
     "synonyms": ["run-to-failure basis", "run to failure basis", "rtf basis"]},
    {"id": "task", "label": "Task",
     "help": "The proposed RCM task (the FMEA's recommended action is its own column).",
     "synonyms": ["task", "proposed task", "maintenance task", "recommended task", "action", "actions", "task description", "pm task", "mitigation"]},
    {"id": "interval", "label": "Interval",
     "help": "A number (with the unit column), or text like “6 months” / “weekly”.",
     "synonyms": ["interval", "task interval", "initial interval", "frequency", "task frequency", "period"]},
    {"id": "interval_unit", "label": "Interval unit",
     "help": "Hours, days, months, cycles…",
     "synonyms": ["interval unit", "unit", "units", "frequency unit", "interval units"]},
    {"id": "counts_from", "label": "Next one counts from",
     "help": "Optional: “The day it was done” (also when blank) or “The plan's dates”.",
     "synonyms": ["next one counts from", "the next one counts from", "counts from", "count from"]},
    {"id": "task_ref", "label": "Task ID",
     "help": "Optional: the task's number in your maintenance system (“PM-104”). It goes on the task as its reference.",
     "synonyms": ["task id", "task no", "task number", "task ref", "task reference", "task code", "pm id",
                  "pm number", "pm no", "job id", "job number", "maintenance task id"]},
    *task_needs.FIELDS,  # labour hours, trade, tools, spares, consumables, permits, downtime, cost each time
    *task_needs.CHECK_FIELDS,  # the measuring point a check reads, its P-F interval and time to act
    {"id": "on_found", "label": "On found",
     "help": "What's done when an on-condition or failure-finding check finds it (“Then, if found”).",
     "synonyms": ["on found", "then if found", "if found", "then if failed", "action if found", "when found",
                  "action on finding"]},
    {"id": "notes", "label": "Notes",
     "help": "The failure mode's notes and rationale (comments or remarks), kept on the failure mode.",
     "synonyms": ["notes", "note", "comments", "comment", "remarks", "remark", "rationale", "justification",
                  "failure mode notes", "mode notes"]},
]
FIELD_IDS = [f["id"] for f in FIELDS]
# The FME(C)A columns, landing on the mode as its scores (fmea.FIELDS, all mapped).
SCORE_FIELDS = [f for f in fmea.FIELDS if f in FIELD_IDS]
# A score with a text value that's clipped like other text (the rest are numbers, dates, choices).
_SCORE_TEXT = set(fmea.LONG_FIELDS) | set(fmea.SHORT_FIELDS)

# Unmapped columns ticked by default for "append to the mode's notes".
EXTRA_SYNONYMS = [
    "risk", "criticality", "risk rating", "risk level", "item", "component", "equipment", "part",
    "asset", "sub system", "subsystem", "assembly", "tag", "item number",
]
# Columns Reliafy works out itself (an export's): never kept as notes.
COMPUTED_COLUMNS = {"rpn", "risk priority number", "action priority", "ap", "mode criticality", "cm",
                    "item criticality", "cr"}

# The four categories, and "hidden" (the old fifth value, now the separate
# evident-or-hidden answer): a cell or a mapping saying only "hidden" sets that.
CONSEQUENCE_CHOICES = list(rcm.CONSEQUENCES) + [rcm.HIDDEN_ALIAS]
# Decision choices a value can map to: run-to-failure carries its basis.
OUTCOME_CHOICES = [
    "on_condition", "fixed_interval", "rtf:random", "rtf:uneconomic",
    "failure_finding", "redesign", "accept",
]


# ---------------------------------------------------------------------------
# Value guesses
# ---------------------------------------------------------------------------


_CONSEQUENCE_LETTERS = {"h": "hidden", "s": "safety", "e": "environmental",
                        "o": "operational", "n": "non_operational"}
_CONSEQUENCE_WORDS = {
    "hidden": ["hidden", "hidden failure", "not evident", "non evident"],
    "safety": ["safety", "safety hazard", "injury", "personnel", "health and safety", "life safety"],
    "environmental": ["environmental", "environment", "env", "pollution", "spill", "emissions"],
    "operational": ["operational", "operations", "operating", "production", "production loss", "output", "availability", "downtime"],
    "non_operational": ["non operational", "nonoperational", "non operating", "economic", "repair cost", "cost only", "maintenance cost"],
}


def guess_consequence(raw: Any) -> Optional[str]:
    """Reliafy's consequence category for a free-text cell, when unambiguous.

    RCM II letters (H / S / E / O / N) and category words are recognised; a
    cell naming two categories (other than "hidden", which decides the path on
    its own) or a criticality score ("High", "3") isn't guessed."""
    t = norm(raw)
    if not t:
        return None
    if t in _CONSEQUENCE_LETTERS:
        return _CONSEQUENCE_LETTERS[t]
    if "h" in t.split() and all(x in _CONSEQUENCE_LETTERS for x in t.split()):
        return "hidden"  # "H S": hidden, and its category (category_beside_hidden)
    if t.replace(" ", "_") in rcm.CONSEQUENCES:
        return t.replace(" ", "_")
    found = set()
    for cat, words in _CONSEQUENCE_WORDS.items():
        if any(_has(t, w) for w in words):
            found.add(cat)
    if "non_operational" in found:
        found.discard("operational")  # "non-operational" contains "operational"
    if "hidden" in found:
        return "hidden"
    return found.pop() if len(found) == 1 else None


def category_beside_hidden(raw: Any) -> Optional[str]:
    """The one category a "hidden" cell names as well ("Hidden · Safety", the
    export's words, or "H S"), else None: RCM II asks both questions, so a
    sheet may answer both in one cell."""
    t = norm(raw)
    letters = t.split()
    if len(letters) == 2 and "h" in letters and all(x in _CONSEQUENCE_LETTERS for x in letters):
        return next(_CONSEQUENCE_LETTERS[x] for x in letters if x != "h")
    found = {cat for cat, words in _CONSEQUENCE_WORDS.items() if cat != "hidden" and any(_has(t, w) for w in words)}
    if "non_operational" in found:
        found.discard("operational")
    return found.pop() if len(found) == 1 else None


_OUTCOME_WORDS = {
    "on_condition": ["on condition", "oncondition", "condition based", "condition based maintenance",
                     "condition monitoring", "cbm", "predictive", "predictive maintenance", "pdm"],
    "fixed_interval": ["fixed interval", "replace at age", "replacement at age", "age replacement", "fixed time", "time based", "time based maintenance", "tbm",
                       "scheduled restoration", "scheduled discard", "scheduled replacement",
                       "hard time", "hard life", "preventive replacement", "periodic replacement",
                       "age based replacement", "block replacement", "scheduled overhaul"],
    "failure_finding": ["failure finding", "failure finding task", "fft", "functional test",
                        "function test", "proof test", "functional check"],
    "rtf": ["run to failure", "run to fail", "rtf", "breakdown maintenance", "corrective maintenance",
            "reactive maintenance", "fix on failure"],
    "redesign": ["redesign", "re design", "design change", "design modification", "modification",
                 "one time change", "engineering change"],
    "accept": ["accept", "accept risk", "risk accepted", "no scheduled maintenance", "no task",
               "no pm", "none", "no action", "nsm", "no scheduled task", "no proactive task"],
}


def guess_outcome(raw: Any) -> Optional[str]:
    """Reliafy's decision outcome for a free-text cell, when unambiguous.

    Run-to-failure is never guessed: Reliafy needs its basis (random failures
    or prevention uneconomic), which the wording doesn't say — the user picks
    it (see :func:`needs_choice`)."""
    t = norm(raw)
    if not t:
        return None
    if t.replace(" ", "_") in rcm.OUTCOMES and t != "rtf":
        return t.replace(" ", "_")
    found = {cat for cat, words in _OUTCOME_WORDS.items() if any(_has(t, w) for w in words)}
    if len(found) != 1:
        return None
    cat = found.pop()
    return None if cat == "rtf" else cat


def needs_choice(raw: Any) -> Optional[str]:
    """A hint for values the user must map themselves (shown in the UI)."""
    t = norm(raw)
    if any(_has(t, w) for w in _OUTCOME_WORDS["rtf"]):
        return "Run-to-failure — choose the basis (random failures, or prevention isn't economic)."
    return None


# ---------------------------------------------------------------------------
# Intervals
# ---------------------------------------------------------------------------

_FREQUENCY_WORDS = {
    "daily": (1, "days"), "weekly": (1, "weeks"), "fortnightly": (2, "weeks"),
    "monthly": (1, "months"), "quarterly": (3, "months"), "half yearly": (6, "months"),
    "six monthly": (6, "months"), "semi annually": (6, "months"), "semi annual": (6, "months"),
    "annually": (1, "years"), "annual": (1, "years"), "yearly": (1, "years"),
}
_INTERVAL_RE = re.compile(r"^(?:every\s+)?(\d+(?:\.\d+)?)\s*([a-z][a-z .]*)?$")


def parse_interval(raw: Any) -> tuple[Optional[float], Optional[str]]:
    """``(interval, unit from the text)``; ``(None, None)`` when unreadable."""
    if raw is None or raw == "":
        return None, None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return (float(raw), None) if raw > 0 else (None, None)
    text = str(raw).strip().lower().replace(",", "")
    words = norm(text)
    if words in _FREQUENCY_WORDS:
        n, unit = _FREQUENCY_WORDS[words]
        return float(n), unit
    m = _INTERVAL_RE.match(text)
    if not m:
        return None, None
    value = float(m.group(1))
    unit = (m.group(2) or "").strip(" .") or None
    return (value, unit) if value > 0 else (None, None)


# ---------------------------------------------------------------------------
# Tree building
# ---------------------------------------------------------------------------


class RcmImportError(ValueError):
    """A mapping or sheet that can't be imported (user-facing text)."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split()) if "\n" not in str(value) else str(value).strip()


def _day_first(raw: Any) -> Any:
    """A date written 30/06/2024 (or 30-06-2024, 30.06.24) as 2024-06-30; anything else as it is."""
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})", str(raw).strip()) if isinstance(raw, str) else None
    if not m:
        return raw
    d, mo, y = (int(x) for x in m.groups())
    y += 2000 if y < 100 else 0
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return raw


def guess_rtf_basis(raw: Any) -> Optional[str]:
    """``random`` or ``uneconomic`` from a Run-to-failure basis cell."""
    t = norm(raw)
    if not t:
        return None
    if "random" in t:
        return "random"
    if "economic" in t or "cost" in t:
        return "uneconomic"
    return None


# Decisions that schedule a task (the service's SCHEDULED_OUTCOMES).
SCHEDULED = ("on_condition", "fixed_interval", "failure_finding")


def _needs(cell, mapping: dict, clip, rnum: int, errors: list[str]) -> dict:
    """A row's Task ID and what its task takes (task_needs.read): they go on the task the row makes
    (its reference, its trade, its LSA record and its cost). A cell that can't be read is a row error."""
    found, problems = task_needs.read(lambda f: cell(f) if f in mapping else "", mapping, clip)
    errors.extend(f"Row {rnum}, {why}" for why in problems)
    return ({"reference": clip(cell("task_ref"))} if cell("task_ref") else {}) | found


def _worked_words(cell, interval, unit: str) -> str:
    """How a check's interval was worked out, from the row's P-F interval and Time to act, as a calculation
    writes it in the notes (frontend/src/rcmIntervals.js rationale); "" when the row doesn't say."""
    pf, act = cell("pf_interval"), cell("act_time")
    return (f"Interval from the worksheet: P-F {pf}{f', time to act {act}' if act else ''} "
            f"→ {task_needs.amount_words(interval, unit or 'days')}.") if pf else ""


def says_working(notes: str, worked: str) -> bool:
    """Whether notes hold a check's working already: the same P-F interval and time to act, from a
    calculation or an earlier import."""
    given = worked.removeprefix("Interval from the worksheet: ").split(" → ")[0]
    return any(p.startswith("Interval from the ") and given in p for p in notes.splitlines())


def _needs_words(cell, mapping: dict) -> str:
    """Those cells as written, for the notes when there's no task to put them on."""
    named = ["task_ref", "trade", "labour_hours", *(f for f in task_needs.IDS if f not in ("trade", "labour_hours"))]
    return " · ".join(f"{mapping[f]}: {cell(f)}" for f in named if f in mapping and cell(f))


def _plain_task(r, rnum, cell, col, mapping, outcome_map, outcome_col, clip,
                errors: list[str], no_interval: list[int]) -> Optional[dict]:
    """A row with a task and no failure mode, as a plain task: ``{row, name, interval, unit,
    outcome, counts_from, ...}`` (outcome: its task type when the row says one, else None) with what it takes
    (:func:`_needs`).
    None (and the row listed in ``no_interval``) when it has no interval."""
    raw_interval = r[col["interval"]] if col["interval"] is not None else None
    interval, text_unit = parse_interval(raw_interval)
    if interval is None:
        no_interval.append(rnum)
        return None
    outcome = None
    if col["outcome"] is not None:  # a task type column (a Task column alone says nothing of the type)
        outcome = _choice(r[outcome_col], outcome_map, guess_outcome)
    task = {"row": rnum, "name": clip(cell(r, "task")), "interval": interval,
            "unit": cell(r, "interval_unit") or text_unit or "",
            "outcome": outcome if outcome in SCHEDULED else None}
    if cell(r, "counts_from"):
        task["counts_from"] = clip(cell(r, "counts_from"))
    task |= _needs(lambda f: cell(r, f), mapping, clip, rnum, errors)
    return task


def _choice(raw: Any, explicit: dict, guess) -> Optional[str]:
    key = _text(raw)
    if not key:
        return None
    if key in explicit:
        return explicit[key] or None
    return guess(key)


def _values(rows: list[list], col: Optional[int], guess, choices) -> list[dict]:
    """Distinct values of a column with counts and the automatic guess."""
    if col is None:
        return []
    seen: dict[str, int] = {}
    for r in rows:
        v = _text(r[col])
        if v:
            seen[v] = seen.get(v, 0) + 1
    out = []
    for v, n in list(seen.items())[:MAX_LISTED_VALUES]:
        g = guess(v)
        item = {"value": v, "count": n, "guess": g}
        hint = needs_choice(v) if choices is OUTCOME_CHOICES and g is None else None
        if hint:
            item["hint"] = hint
        out.append(item)
    return out


def build_tree(header: list[str], rows: list[list], options: dict,
               row_numbers: Optional[list[int]] = None, keep_rows: bool = False, allow_empty: bool = False) -> dict:
    """The worksheet tree a table maps to, plus what the UI shows about it::

        {"functions": [...],             # clean_tree-valid
         "counts": {"functions", "failures", "modes", "decisions", "skipped_rows"},
         "warnings": [str],
         "values": {"consequence": [{value, count, guess}], "outcome": [...]},
         "outcome_source": "outcome" | "task" | None}

    ``options``: ``mapping`` (field id -> column name), ``consequence_map`` /
    ``outcome_map`` (cell text -> category, ``""`` = leave unset; unlisted
    values use the guess), ``extra_columns`` (column names appended to the
    mode's notes). ``keep_rows``: each mode also says the sheet ``row`` it came
    from (for row-level messages, as the import onto a position gives). ``allow_empty``:
    a table with nothing to add answers with nothing instead of refusing (one position's
    rows of a sheet that covers several).
    """
    options = options or {}
    mapping = {k: v for k, v in (options.get("mapping") or {}).items() if v}
    consequence_map = {str(k): str(v or "") for k, v in (options.get("consequence_map") or {}).items()}
    outcome_map = {str(k): str(v or "") for k, v in (options.get("outcome_map") or {}).items()}
    for v in consequence_map.values():
        if v and v not in CONSEQUENCE_CHOICES:
            raise RcmImportError(f"Unknown consequence “{v}”.")
    for v in outcome_map.values():
        if v and v not in OUTCOME_CHOICES:
            raise RcmImportError(f"Unknown decision type “{v}”.")

    index = {name: i for i, name in enumerate(header)}
    unknown = [f for f in mapping if f not in FIELD_IDS]
    if unknown:
        raise RcmImportError(f"Unknown worksheet field “{unknown[0]}”.")
    for field_id, col in mapping.items():
        if col not in index:
            raise RcmImportError(f"The sheet has no column “{col}” (mapped to {field_id}).")
    # A sheet imported onto a position may have no failure modes at all, only
    # the lower failures that cause each functional failure (keep_rows).
    # ... or only tasks (a maintenance plan with no failure modes yet: each row a plain task).
    if "mode" not in mapping and not (keep_rows and ("causes" in mapping or "task" in mapping)):
        raise RcmImportError("Map a column to Failure mode — it's the one required column.")
    extra = [c for c in (options.get("extra_columns") or []) if c in index and c not in mapping.values()]

    col = {f: index[mapping[f]] if f in mapping else None for f in FIELD_IDS}
    outcome_source = "outcome" if col["outcome"] is not None else "task" if col["task"] is not None else None
    outcome_col = col["outcome"] if col["outcome"] is not None else col["task"]
    numbers = row_numbers or list(range(2, len(rows) + 2))
    # The export's Evidence column names what's linked; an import links nothing (it says what it left).
    evidence_col = next((i for i, h in enumerate(header) if norm(h) == "evidence" and h not in mapping.values()), None)

    def cell(r, f):
        c = col[f]
        return _text(r[c]) if c is not None else ""

    functions: list[dict] = []
    fn_by_key: dict[str, dict] = {}
    warnings: list[str] = []
    errors: list[str] = []  # row errors (a score outside its range): the import onto a position writes nothing
    skipped: list[int] = []
    truncated = 0
    rpn_mismatch: list[int] = []
    cur_fn = cur_standard = cur_fail = cur_basis = ""
    # A function's performance standards as a list: every distinct standard cell
    # under it (one row may list a standard on its own: a function with several).
    # A functional failure breaches the standard its first row names outright
    # (not one carried down), when the function has more than one.
    n_modes = n_decisions = n_links = 0
    stashed_tasks = 0
    # Rows with a task and no failure mode (keep_rows: the import onto a position): plain tasks
    # on that position, serving no failure mode yet (an existing plan, before its RCM).
    plain_tasks: list[dict] = []
    no_interval: list[int] = []

    def clip(text: str, limit: int = MAX_TEXT) -> str:
        nonlocal truncated
        if len(text) > limit:
            truncated += 1
            return text[:limit - 1] + "…"
        return text

    # Each row's notes and rationale: the first cell given for a function, a
    # standard (on its own row) or a functional failure; read on any row,
    # including a standard's own row (which adds no failure mode).
    notes_by_fn: dict[str, str] = {}
    notes_by_std: dict[tuple[str, str], str] = {}
    notes_by_fail: dict[tuple[str, str], str] = {}

    standards_by_fn: dict[str, list[str]] = {}
    breach_by_fail: dict[tuple[str, str], str] = {}

    def note_standard(fn_text: str, standard: str) -> None:
        if fn_text and standard:
            listed = standards_by_fn.setdefault(fn_text.lower(), [])
            if standard.lower() not in [x.lower() for x in listed]:
                listed.append(standard)

    for rnum, r in zip(numbers, rows):
        fn_text = cell(r, "function")
        explicit_standard = cell(r, "standard")
        if fn_text and fn_text != cur_fn:
            cur_fn, cur_standard, cur_fail, cur_basis = fn_text, explicit_standard, "", cell(r, "standard_basis")
        else:
            if explicit_standard:
                cur_standard = explicit_standard
            if cell(r, "standard_basis"):
                cur_basis = cell(r, "standard_basis")
        note_standard(cur_fn, explicit_standard)
        fail_text = cell(r, "failure")
        if fail_text:
            cur_fail = fail_text
            if explicit_standard and cur_fn:
                breach_by_fail.setdefault((cur_fn.lower(), fail_text.lower()), explicit_standard)
        if cur_fn and cell(r, "function_notes"):
            notes_by_fn.setdefault(cur_fn.lower(), clip(cell(r, "function_notes"), MAX_NOTES))
        if cur_fn and explicit_standard and cell(r, "standard_notes"):
            notes_by_std.setdefault((cur_fn.lower(), explicit_standard.lower()), clip(cell(r, "standard_notes"), MAX_NOTES))
        if cur_fail and cell(r, "failure_notes"):
            notes_by_fail.setdefault(((cur_fn or IMPORTED).lower(), cur_fail.lower()),
                                     clip(cell(r, "failure_notes"), MAX_NOTES))
        mode_text = cell(r, "mode")
        cause_text = cell(r, "causes") if keep_rows else ""
        if not mode_text and not cause_text and keep_rows and cell(r, "task"):
            plain_tasks.append(_plain_task(r, rnum, cell, col, mapping, outcome_map, outcome_col, clip,
                                           errors, no_interval))
            if plain_tasks[-1] is None:
                plain_tasks.pop()
            continue
        if not mode_text and not cause_text:
            structural = {"position", "function", "standard", "standard_basis", "failure", "causes", "function_notes",
                          "standard_notes", "failure_notes"}
            if any(cell(r, f) for f in FIELD_IDS if f not in structural) or any(_text(r[index[c]]) for c in extra):
                skipped.append(rnum)
            continue
        if mode_text and n_modes >= MAX_MODES:
            raise RcmImportError(
                f"The sheet has more than {MAX_MODES:,} failure modes — split it into several studies.")

        fn_name = clip(cur_fn or (IMPORTED if col["function"] is None else ""))
        if not fn_name:
            fn_name = IMPORTED
            warnings.append(f"Row {rnum}: no function above this failure mode — it went under “{IMPORTED}”.")
        fn_key = fn_name.lower()
        fn = fn_by_key.get(fn_key)
        if fn is None:
            fn = {"text": fn_name, "failures": [], "_by_key": {}}
            if cur_standard:
                fn["standard"] = clip(cur_standard)
            if cur_basis:
                fn["standard_basis"] = cur_basis  # never clipped: the position import refuses one that is too long
            fn_by_key[fn_key] = fn
            functions.append(fn)
        else:
            if cur_standard and not fn.get("standard"):
                fn["standard"] = clip(cur_standard)
            if cur_basis and not fn.get("standard_basis"):
                fn["standard_basis"] = cur_basis

        # A mode with no functional failure above it goes directly under its
        # function (an FMEA row); a "Caused by (below)" cell needs a failure to
        # hang the links on, so a row with one and no failure gets the stand-in.
        fail_name = clip(cur_fail)
        if not fail_name and cause_text:
            fail_name = IMPORTED
            warnings.append(f"Row {rnum}: no functional failure above this row's causes — they went under “{IMPORTED}”.")
        failure = None
        if fail_name:
            failure = fn["_by_key"].get(fail_name.lower())
            if failure is None:
                failure = {"text": fail_name, "modes": []}
                fn["_by_key"][fail_name.lower()] = failure
                fn["failures"].append(failure)

        if cause_text:
            failure.setdefault("causes", []).append({"row": rnum, "text": cause_text})
        if not mode_text:
            n_links += 1
            continue
        mode: dict = {"text": clip(mode_text), "consequence": None, "decision": None, "_row": rnum}
        effects = cell(r, "effects")
        if effects:
            mode["effects"] = clip(effects)
        if col["consequence"] is not None:
            mode["consequence"] = _choice(r[col["consequence"]], consequence_map, guess_consequence)
            if mode["consequence"] == rcm.HIDDEN_ALIAS:
                mode["hidden"], mode["consequence"] = True, category_beside_hidden(r[col["consequence"]])
        # Its FME(C)A columns, each checked as the service checks it: a value out
        # of range is a row error. The sheet's RPN is only compared.
        for f in SCORE_FIELDS:
            if col[f] is None:
                continue
            raw = clip(cell(r, f)) if f in _SCORE_TEXT else r[col[f]]
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                continue
            if f == "action_due":
                raw = _day_first(raw)
            try:
                mode[f] = fmea.clean_value(f, raw)
            except fmea.FmeaError as err:
                # The column and what's in it, so the cell can be found and fixed.
                errors.append(f"Row {rnum}, {mapping[f]} “{_text(raw)[:40]}”: {client_message(err)}")
        if col["rpn"] is not None and _text(r[col["rpn"]]):
            computed = fmea.rpn(mode.get("severity"), mode.get("occurrence"), mode.get("detection"))
            try:
                given = float(_text(r[col["rpn"]]))
            except ValueError:
                given = None
            if computed is not None and given is not None and given != computed:
                rpn_mismatch.append(rnum)

        notes: list[str] = []
        if cell(r, "notes"):
            notes.append(cell(r, "notes"))

        task = cell(r, "task")
        # An FMEA sheet with a recommended action and no task column: the action
        # names the decision's task too (a scheduled decision needs a name), as
        # well as landing on the mode as its recommended action.
        fallback = cell(r, "action") if col["task"] is None else ""
        raw_interval = r[col["interval"]] if col["interval"] is not None else None
        interval, text_unit = parse_interval(raw_interval)
        unit = cell(r, "interval_unit") or text_unit or ""
        outcome = _choice(r[outcome_col], outcome_map, guess_outcome) if outcome_col is not None else None
        if outcome is None and outcome_col is not None and _text(r[outcome_col]) not in outcome_map \
                and needs_choice(r[outcome_col]) and guess_rtf_basis(cell(r, "rtf_basis")):
            # Run to failure with its basis in its own column (as the export writes it).
            outcome = "rtf:" + guess_rtf_basis(cell(r, "rtf_basis"))
        # The task's Task ID, trade, labour, tools, parts, permits and cost: they go on the task the row makes.
        task_lsa = _needs(lambda f: cell(r, f), mapping, clip, rnum, errors)
        if outcome:
            decision: dict = {"outcome": outcome, "evidence": None}
            if outcome.startswith("rtf:"):
                decision["outcome"], decision["rtf_basis"] = "rtf", outcome.split(":", 1)[1]
            if task or fallback:
                decision["task"] = clip(task or fallback)
            if interval is not None:
                decision["interval"] = interval
                if unit:
                    decision["interval_unit"] = clip(unit)
            elif _text(raw_interval):
                notes.append(f"Interval: {_text(raw_interval)}")
            found = cell(r, "on_found")
            if found and decision["outcome"] in rcm.FINDS:
                decision["on_found"] = clip(found)
            elif found:  # only a check finds something: kept in the notes
                notes.append(f"On found: {found}")
            if cell(r, "counts_from") and decision["outcome"] in SCHEDULED and interval is not None:
                mode["counts_from"] = clip(cell(r, "counts_from"))
            mode["decision"] = decision
            n_decisions += 1
            check = decision["outcome"] == "on_condition" and interval is not None
            worked = _worked_words(lambda f: cell(r, f), interval, unit) if check else ""
            if worked and not says_working(cell(r, "notes"), worked):
                notes.append(worked)
            # What the row says and the import leaves: the point its check reads, and its evidence.
            mode["left"] = {k: v for k, v in (
                ("worked", worked), ("point", task_needs.read_point(lambda f: cell(r, f), clip)),
                ("evidence", _text(r[evidence_col]) if evidence_col is not None else "")) if v}
            if task_lsa and decision["outcome"] in SCHEDULED and decision.get("task"):
                mode["task_lsa"] = task_lsa
            elif task_lsa:  # no task to put them on: kept in the notes, as a task with no decision type is
                notes.append(_needs_words(lambda f: cell(r, f), mapping))
        else:
            kept = []
            if task:
                kept.append(f"Task: {task}")
            if _text(raw_interval):
                unit_cell = cell(r, "interval_unit")
                kept.append(f"Interval: {_text(raw_interval)}{' ' + unit_cell if unit_cell else ''}")
            if col["outcome"] is not None and _text(r[col["outcome"]]):
                kept.append(f"{mapping['outcome']}: {_text(r[col['outcome']])}")
            if task_lsa:
                kept.append(_needs_words(lambda f: cell(r, f), mapping))
            if kept:
                notes.append(" · ".join(kept))
                stashed_tasks += 1

        scores = []
        for c in extra:
            v = _text(r[index[c]])
            if v:
                scores.append(f"{c} {v}")
        if scores:
            notes.append(" · ".join(scores))
        if notes:
            mode["notes"] = clip("\n".join(notes), MAX_NOTES)
        (failure["modes"] if failure is not None else fn.setdefault("modes", [])).append(mode)
        n_modes += 1

    for fn in functions:
        fn.pop("_by_key", None)
        # Its standards as a list (clipped like the one), and which each failure breaches.
        listed = [clip(x) for x in standards_by_fn.get(fn["text"].lower(), [])]
        if listed:
            fn["standards"] = listed
            if len(listed) > 1:
                for failure in fn["failures"]:
                    named = breach_by_fail.get((fn["text"].lower(), failure["text"].lower()))
                    if named and named.lower() in [x.lower() for x in listed]:
                        failure["breaches"] = clip(named)

    if n_modes == 0 and not n_links and not plain_tasks and not no_interval and not allow_empty:
        if "mode" not in mapping and "causes" not in mapping and "task" in mapping:
            # A plain plan (the Maintenance tab's import: only a task's columns mapped).
            raise RcmImportError(
                f"No tasks found — the “{mapping['task']}” column is empty. Check the header row and the "
                "column mapped to Task.")
        raise RcmImportError(
            f"No failure modes found — the “{mapping.get('mode', 'Failure mode')}” column is empty. Check the "
            "header row and the column mapped to Failure mode.")
    if skipped:
        listed = ", ".join(str(n) for n in skipped[:8]) + (" …" if len(skipped) > 8 else "")
        lacking = "task" if "mode" not in mapping and "causes" not in mapping and "task" in mapping else "failure mode"
        warnings.append(
            f"{len(skipped)} row{'s' if len(skipped) != 1 else ''} with no {lacking} "
            f"{'were' if len(skipped) != 1 else 'was'} skipped (row{'s' if len(skipped) != 1 else ''} {listed}).")
    if no_interval:
        warnings.append(
            f"{len(no_interval)} task{'s have' if len(no_interval) != 1 else ' has'} no interval, so "
            f"{'they were' if len(no_interval) != 1 else 'it was'} left out ({'rows' if len(no_interval) != 1 else 'row'} "
            f"{', '.join(str(n) for n in no_interval[:8])}{' …' if len(no_interval) > 8 else ''}). "
            "Give each an interval in the sheet to import it.")
    if stashed_tasks:
        warnings.append(
            f"{stashed_tasks} failure mode{'s have' if stashed_tasks != 1 else ' has'} no decision type "
            "Reliafy can read (a task, interval or decision cell it couldn't map), so "
            f"{'they were' if stashed_tasks != 1 else 'it was'} kept in the mode's notes — map the decision "
            "type values to turn them into decisions.")
    if truncated:
        warnings.append(f"{truncated} very long cell{'s were' if truncated != 1 else ' was'} shortened to {MAX_TEXT:,} characters.")
    if rpn_mismatch:
        listed = ", ".join(str(n) for n in rpn_mismatch[:8]) + (" …" if len(rpn_mismatch) > 8 else "")
        warnings.append(
            f"The RPN column disagrees with severity × occurrence × detection on {len(rpn_mismatch)} "
            f"row{'s' if len(rpn_mismatch) != 1 else ''} (row{'s' if len(rpn_mismatch) != 1 else ''} {listed}); "
            "Reliafy works the RPN out from the three scores, so the sheet's isn't kept.")

    try:
        cleaned = rcm.clean_tree(functions)
    except rcm.RcmValidationError as exc:  # pragma: no cover - built to be valid
        raise RcmImportError(str(exc)) from None
    for fn, cfn in zip(functions, cleaned):  # clean_tree keeps the order; these ride along
        key = fn["text"].lower()
        if fn.get("standards"):
            cfn["standards"] = fn["standards"]
        if notes_by_fn.get(key):
            cfn["notes"] = notes_by_fn[key]
        # Notes on a standard, by its text as written (a single standard's too).
        std_notes = {std: n for (f, std), n in notes_by_std.items() if f == key and n}
        if std_notes:
            cfn["standard_notes"] = std_notes
        for failure, cfailure in zip(fn["failures"], cfn["failures"]):
            if failure.get("breaches"):
                cfailure["breaches"] = failure["breaches"]
            if notes_by_fail.get((key, failure["text"].lower())):
                cfailure["notes"] = notes_by_fail[(key, failure["text"].lower())]
    if keep_rows:  # clean_tree drops the row
        for fn, cfn in zip(functions, cleaned):
            if fn.get("standard_basis"):
                cfn["standard_basis"] = fn["standard_basis"]
            for mode, cmode in zip(fn.get("modes") or [], cfn.get("modes") or []):
                cmode["row"] = mode["_row"]
                # What its task takes, what its next one counts from, and what's left.
                cmode |= {k: mode[k] for k in ("task_lsa", "counts_from", "left") if mode.get(k)}
            for failure, cfailure in zip(fn["failures"], cfn["failures"]):
                if failure.get("causes"):  # the lower failures named in "Caused by (below)", by row
                    cfailure["causes"] = failure["causes"]
                for mode, cmode in zip(failure["modes"], cfailure["modes"]):
                    cmode["row"] = mode["_row"]
                    cmode |= {k: mode[k] for k in ("task_lsa", "counts_from", "left") if mode.get(k)}

    values = {
        "consequence": _values(rows, col["consequence"], guess_consequence, CONSEQUENCE_CHOICES),
        "outcome": _values(rows, outcome_col, guess_outcome, OUTCOME_CHOICES),
    }
    if outcome_col is not None and col["rtf_basis"] is not None:
        # A run-to-failure value whose rows all give one basis: that's the guess.
        for item in values["outcome"]:
            if item["guess"] is None and item.get("hint"):
                bases = {guess_rtf_basis(cell(r, "rtf_basis")) for r in rows if _text(r[outcome_col]) == item["value"]}
                if len(bases) == 1 and None not in bases:
                    item["guess"] = "rtf:" + bases.pop()
                    item.pop("hint")
    for key in ("consequence", "outcome"):
        c = col["consequence"] if key == "consequence" else outcome_col
        if c is not None and len({_text(r[c]) for r in rows} - {""}) > MAX_LISTED_VALUES:
            warnings.append(
                f"The {key} column has more than {MAX_LISTED_VALUES} different values; only the "
                f"first {MAX_LISTED_VALUES} are listed for mapping (the rest use the automatic guess).")
    return {
        "functions": cleaned,
        "counts": {
            "functions": len(cleaned),
            "failures": sum(len(f["failures"]) for f in cleaned),
            "modes": n_modes,
            "decisions": n_decisions,
            "skipped_rows": len(skipped),
            "plain_tasks": len(plain_tasks),
        },
        "tasks": plain_tasks,
        "warnings": warnings,
        "errors": errors,
        "values": values,
        "outcome_source": outcome_source,
    }


def default_extra_columns(header: list[str], mapping: dict) -> list[str]:
    """Unmapped columns that look like item / risk-rating columns worth keeping
    as notes (a mapped column, and one Reliafy works out itself, never)."""
    used = {c for c in (mapping or {}).values() if c}
    wanted = set(EXTRA_SYNONYMS)

    def looks_extra(h: str) -> bool:
        n = norm(h)
        if n in COMPUTED_COLUMNS:
            return False
        return n in wanted or any(len(w) > 2 and _has(n, w) for w in wanted)

    return [h for h in header if h not in used and looks_extra(h)]
