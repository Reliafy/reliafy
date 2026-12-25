"""Small helpers the whole maintenance domain shares: text, numbers, lists, days, tree rows."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, timezone

from backend.maintenance.products import is_sample as _is_sample_product
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.services import time_zones
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.limits import (
    BASIS_PREVIEW, BASIS_TEXT, DECISION_LINE, EARLIEST_DAY, LATEST_DAY, LONG_TEXT, MAX_CALENDAR_DAYS, MAX_LIST,
    MAX_USE_INTERVAL, SHORT_TEXT, WORKING_LINE, _DAYS_PER, _LONG_FIELDS,
)


# ---- helpers -------------------------------------------------------------------

def _server_today() -> str:
    return time_zones.today().isoformat()


def _utc_now() -> str:
    """The moment a change is made, for a payload that records who did what when
    (never a calendar day: those are the workspace's, from Maintenance.today())."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _day(value, what: str = "date", today: str | None = None) -> str:
    """A date as ISO text; ``today`` (the workspace's) when not given."""
    if value in (None, ""):
        return today or _server_today()
    try:
        day = date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        raise Invalid(f"The {what} must be a date like 2026-10-13; got {str(value)[:40]!r}.")
    if not EARLIEST_DAY <= day <= LATEST_DAY:
        raise Invalid(f"The {what} must be between {EARLIEST_DAY[:4]} and {LATEST_DAY[:4]}.")
    return day


def _a(word: str) -> str:
    """The word with its article, by its sound: "an hours", "a landings", "an engine starts"."""
    w = str(word or "").strip().lower()
    return f"{'an' if w.startswith(('a', 'e', 'i', 'o', 'hour', 'hrs')) else 'a'} {word}"


# What to do with text that's too long, by the field it's for: a name or a title
# is a short label, and the detail has a home of its own.
_SHORTEN = {
    "task's name": "Shorten it and put the detail in the task's instructions.",
    "title": "Shorten it and put the detail in the notes.",
    "report's title": "Shorten it and put the detail in the description.",
    "position's name": "Shorten it and put the detail in the description.",
    "copy's name": "Shorten it and put the detail in the description.",
    "location's name": "Shorten it and put the detail in the description.",
    "item's name": "Shorten it and put the detail in the item's notes.",
    "item class's name": "Shorten it and put the detail in the description.",
    "condition's name": "Shorten it and put the detail in the description.",
}


def _too_long(what: str, length: int, limit: int) -> str:
    """The message for text over its limit: the limit, how long it is, and what to do."""
    return f"The {what} is at most {limit} characters; this one is {length}. {_SHORTEN.get(what, 'Shorten it.')}"


def _text(value, what: str, required: bool = False, max_len: int | None = None) -> str:
    """Text from a request: trimmed, and at most ``max_len`` characters (by
    default SHORT_TEXT, or LONG_TEXT for descriptions, notes and the like).
    The one check every name, title and note goes through."""
    text = str(value or "").strip()
    if required and not text:
        raise Invalid(f"The {what} is required.")
    limit = max_len or (LONG_TEXT if what in _LONG_FIELDS else SHORT_TEXT)
    if len(text) > limit:
        raise Invalid(_too_long(what, len(text), limit))
    return text


def _notes_text(value, max_len: int = LONG_TEXT) -> str:
    """An RCM row's notes and rationale: plain text, line breaks kept (as
    \n), trimmed, at most ``max_len`` characters (LONG_TEXT; a function's
    FUNCTION_NOTES, as they hold the working behind its standard)."""
    return _text(str(value or "").replace("\r\n", "\n").replace("\r", "\n"), "notes", max_len=max_len)


def merged_notes(notes, working) -> str:
    """A function's notes and rationale as read: its notes, then the working
    behind its performance standard (``standard_basis``, written before the
    two were one section) under a short "Working" line; the working alone when
    there are no notes. The log keeps both as written: this is the read, and
    the text saved once the function's notes are next set (function.working_merged)."""
    notes, working = str(notes or "").strip(), str(working or "").strip()
    if not working or notes == working or notes.endswith(f"\n\n{WORKING_LINE}\n\n{working}"):
        return notes  # merged already
    if working.startswith(notes):  # none, or a reader sending back the merged text it read
        return working
    return f"{notes}\n\n{WORKING_LINE}\n\n{working}"


def mode_notes(notes, decision_notes) -> str:
    """A failure mode's notes and rationale as read: its notes, then the notes
    its decision kept apart before Nov 2026 (``decision_notes``) under a short
    "Decision" line; the decision notes alone when there are no notes. The log
    keeps both as written: this is the read, and the text saved once the mode's
    notes are next set (failure_mode.decision_notes_merged)."""
    notes, extra = str(notes or "").strip(), str(decision_notes or "").strip()
    if not extra or notes == extra or notes.endswith(f"\n\n{DECISION_LINE}\n\n{extra}"):
        return notes  # merged already
    if extra.startswith(notes):  # none, or a reader sending back the merged text it read
        return extra
    return f"{notes}\n\n{DECISION_LINE}\n\n{extra}"


def _joined(ch: str) -> bool:
    """A character that belongs with the one before it (an accent, a variation
    selector, a skin tone, an emoji tag or joiner): never cut just before it."""
    return bool(unicodedata.combining(ch)) or ch in "\u200d\ufe0e\ufe0f" \
        or 0x1F3FB <= ord(ch) <= 0x1F3FF or 0xE0020 <= ord(ch) <= 0xE007F


MAX_STANDARDS = 50  # performance standards on one function
# A structured limit's comparator (a standard's text is what people read).
STANDARD_COMPARATORS = ("<", "<=", "=", ">=", ">", "between", "not")
_SPLIT_STANDARD = re.compile(r"\s*(?:;|\r?\n)+\s*")


def propose_split(text) -> list[str]:
    """The lines a single standard text splits into, on ';' and line breaks:
    a proposal for the user to edit, never written on its own."""
    return [part.strip() for part in _SPLIT_STANDARD.split(str(text or "")) if part.strip()]


def _same_key(text) -> str:
    return " ".join(str(text or "").lower().split())


def shortened(text, limit: int = SHORT_TEXT) -> tuple[str, bool]:
    """Text made to fit ``limit`` characters where it's derived (a work order's title
    from its task's name, a task's name from an RCM decision), so it never fails
    for being too long. Text that fits comes back as it is. Longer text is cut at
    the last word boundary that leaves room for a trailing "…" (at a hard cut when
    a single word runs past half the limit), never inside a character with its
    accents, and on one line. Returns (text, whether it was cut)."""
    text = str(text or "").strip()
    if len(text) <= limit:
        return text, False
    room = limit - 1  # the "…"
    cut = room
    if not text[room].isspace():
        space = max((i for i in range(room - 1, -1, -1) if text[i].isspace()), default=-1)
        if space >= room // 2:
            cut = space
    while 0 < cut and (_joined(text[cut]) or text[cut - 1] == "\u200d"):
        cut -= 1
    head = " ".join(text[:cut].split()).rstrip(",;:-–—(/").rstrip()  # one line
    return (head or text[:cut]) + "…", True


def _basis_text(value) -> str:
    """The working behind a performance standard from a request: plain text
    (Markdown), LF line endings, each line's trailing spaces and the whole
    trimmed, at most BASIS_TEXT characters ("" clears it). Never rendered here."""
    lines = str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    text = "\n".join(line.rstrip() for line in lines).strip()
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):
        raise Invalid("The working behind the performance standard is plain text (Markdown is fine); it has a control "
                      "character in it. Paste it as text, or attach the file as a PDF.")
    if len(text) > BASIS_TEXT:
        raise Invalid(f"The working behind the performance standard is at most {BASIS_TEXT:,} characters; this one is "
                      f"{len(text):,}. Shorten it, or attach it as a PDF.")
    return text


_MD_RULE = re.compile(r"[-*_=|:\s]{3,}")
_MD_LEAD = re.compile(r"^(#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)+")
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_MARKS = re.compile(r"\*\*|__|~~|[*`]")


def basis_preview(text, limit: int = BASIS_PREVIEW) -> str:
    """A working's first words as one plain line (Markdown marks, rules and
    code fences dropped), at most ``limit`` characters: for lists and tooltips."""
    words = []
    for line in str(text or "").split("\n"):
        line = line.strip()
        if not line or line.startswith("```") or _MD_RULE.fullmatch(line):
            continue
        line = _MD_MARKS.sub("", _MD_LINK.sub(r"\1", _MD_LEAD.sub("", line)))
        words.append(" ".join(line.strip("| ").replace("|", "·").split()))
    return shortened(" ".join(w for w in words if w), limit)[0]


def derived_title(name, room: int = LONG_TEXT) -> tuple[str, str]:
    """A title made from a name, and the line for the top of its notes: the full
    name when the title had to be shortened (at most ``room`` characters), else ""."""
    title, cut = shortened(name)
    return title, shortened(name, room)[0] if cut else ""


def _with_first(line: str, text: str, limit: int = LONG_TEXT) -> str:
    """``line`` at the top of ``text`` (a blank line between), within ``limit``:
    the line is shortened to make room, never the text after it."""
    text = str(text or "").strip()
    if not line:
        return text
    if not text:
        return shortened(line, limit)[0]
    room = limit - len(text) - 2
    return text if room < 2 else f"{shortened(line, room)[0]}\n\n{text}"


def _number(value, what: str, low: float, high: float):
    """A finite number from a request, between ``low`` and ``high``."""
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        raise Invalid(f"The {what} must be a number.")
    if not math.isfinite(value):
        raise Invalid(f"The {what} must be a number.")
    if not low <= value <= high:
        raise Invalid(f"The {what} must be between {low:g} and {high:g}.")
    return value


def _interval(value, unit: str, what: str = "interval") -> float:
    """A task interval: positive, at most 100 years on the calendar, or
    MAX_USE_INTERVAL units of use."""
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        raise Invalid(f"The {what} must be a number.")
    if not math.isfinite(value) or value <= 0:
        raise Invalid(f"The {what} must be positive.")
    unit = _norm_unit(unit) or "days"
    if unit in _DAYS_PER:
        if value * _DAYS_PER[unit] > MAX_CALENDAR_DAYS:
            raise Invalid(f"The {what} is at most 100 years.")
    elif value > MAX_USE_INTERVAL:
        raise Invalid(f"The {what} is at most {MAX_USE_INTERVAL:g} {unit}.")
    return value


def _check_k(k: int, n: int, mode: str) -> None:
    """k (how many are needed) for a redundancy group of n: 1 to n - 1, or n for an active group
    (every one needed: look-alikes the user said aren't redundancy)."""
    top = n if mode == "active" else n - 1
    if not 1 <= k <= top:
        raise Invalid(f"k (how many are needed) is 1 to {top} for {n} positions"
                      + (" (n: every one is needed)." if mode == "active" else "."))


def _list(value, what: str, limit: int = MAX_LIST) -> list:
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise Invalid(f"The {what} must be a list.")
    if len(value) > limit:
        raise Invalid(f"At most {limit} {what} at a time.")
    return list(value)


def _dicts(value, what: str, limit: int = MAX_LIST) -> list[dict]:
    items = _list(value, what, limit)
    if not all(isinstance(x, dict) for x in items):
        raise Invalid(f"Each of the {what} must be an object.")
    return items


def _flat_events(events: list[dict]) -> list[dict]:
    """Events as recorded one by one: an op.applied (a device's change, one event in
    the log), an import.applied (a whole sheet) or a plan_draft.issued (a draft's changes) as
    the events inside it, each with its time and actor. One can be inside another: a sheet that
    waited for approval goes in as its draft is issued."""
    out = []
    for e in events:
        if e["type"] in ("op.applied", "import.applied", "plan_draft.issued"):
            inner = e["payload"].get("events") or []
            # Newest first, as the log is read: its own events in reverse too.
            out += _flat_events([{**e, "type": i["type"], "payload": i["payload"]} for i in reversed(inner)])
        else:
            out.append(e)
    return out


def _walk_down(top: str, kids: dict) -> set[str]:
    """``top`` and everything below it in a parent -> children map (no recursion
    limit on deep trees)."""
    out, stack = set(), [top]
    while stack:
        nid = stack.pop()
        if nid not in out:
            out.add(nid)
            stack.extend(kids.get(nid, []))
    return out


_PRODUCT_MARKS = ("design", "design_position_id", "design_gone", "built_from")


def _product_marks(p: dict, top: bool, every: dict) -> dict:
    """A tree row's product marks: a design's top (design: rev, part_id), a built
    position (design_position_id; design_gone when that design position is retired or
    missing) and a built tree's top (built_from: the product, the revision, the serial)."""
    out: dict = {}
    if p.get("design"):
        out["design"] = {"rev": p["design"].get("rev", ""), "part_id": p["design"].get("part_id")} \
            | ({"sample": True} if top and _is_sample_product(p) else {})
    dpid = p.get("design_position_id")
    if dpid:
        out["design_position_id"] = dpid
        if dpid not in every or every[dpid].get("retired"):
            out["design_gone"] = True
        if top:
            out["built_from"] = {"product_id": dpid, "rev": p.get("design_rev", ""),
                                 "serial": p.get("built_serial", "")}
    return out


def _blank_status() -> dict:
    # unscheduled: tasks that can't be put on a date yet (by use, with no counter to count from).
    return {"overdue": 0, "open_work": 0, "alarms": 0, "open_reports": 0, "unscheduled": 0, "next_due": None}


def _add_status(into: dict, *more: dict | None) -> dict:
    """Adds counts (overdue, open work, alarms, open failure reports, tasks that can't be
    scheduled) into ``into``; keeps the earliest next due."""
    for st in more:
        if not st:
            continue
        for k in ("overdue", "open_work", "alarms", "open_reports", "unscheduled"):
            into[k] += st.get(k, 0)
        if st["next_due"] and (into["next_due"] is None or st["next_due"] < into["next_due"]):
            into["next_due"] = st["next_due"]
    return into
