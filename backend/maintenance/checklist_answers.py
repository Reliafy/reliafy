"""What a checklist line takes for an answer: a tick, pass or fail, a number, or one of a few choices (Dec 2026).

A task's checklist is a list of lines in words, and a line is a tick unless it's set to take more: **pass or
fail**; a **number**, with its unit and the lowest and highest it should be; or a **choice** from a short list.
A number can name one of the asset's own measuring points: the answer is then a reading of that point too, typed
once.

New events (older logs replay unchanged, and every line in them stays a tick):

* ``task.checklist_answers_set {id, answers: [{text, kind, unit?, lowest?, highest?, choices?, point_id?}], on}``:
  the lines of the task that take more than a tick, by their words; every other line is a tick. The words
  themselves stay in ``task.added`` and ``task.updated``. An answer kept for words no longer on the list is
  ignored.
* ``work_order.line_answered {id, index, key, value, ok, note, on, reading_id}``: the answer to a job's line.
  ``ok`` false: a fail, or a number outside its limits, as they were on the job; null: nothing to judge it by.
  ``value`` null takes the answer back. ``reading_id``: the reading it was recorded as. ``key`` names the line for
  good, so a repair job raised for it stays with it (follow_ups.py) when lines before it come and go.

A job raised for the task copies what each line asks (``ask``) when it's raised, so changing the task later never
changes a job already out, nor what an old answer was judged by.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from backend.maintenance.core import meter_life
from backend.maintenance.core.dates_costs import _checklist
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _list, _number, _text, shortened
from backend.maintenance.core.limits import LONG_TEXT, MAX_AMOUNT
from backend.maintenance.core.measurements import _manual_readings, _subject
from backend.maintenance.core.signed import signature
from backend.maintenance.store import GraphStore, new_id

TICK, PASS_FAIL, NUMBER, CHOICE = "tick", "pass_fail", "number", "choice"
KINDS = (TICK, PASS_FAIL, NUMBER, CHOICE)
PASS, FAIL = "pass", "fail"
MAX_CHOICES = 12
MAX_CHOICE_TEXT = 60
MAX_UNIT_TEXT = 30
#: What a line may say beside its words, by kind.
_FIELDS: dict[str, tuple] = {TICK: (), PASS_FAIL: (), NUMBER: ("unit", "lowest", "highest", "point_id"), CHOICE: ("choices",)}


# ---- reading ------------------------------------------------------------------------------

def asks(task: dict | None) -> dict[str, dict]:
    """What each line of a task's checklist takes besides a tick: {words: {kind, …}}."""
    lines = set((task or {}).get("checklist") or [])
    return {a["text"]: {k: v for k, v in a.items() if k != "text"}
            for a in (task or {}).get("checklist_answers") or [] if a["text"] in lines}


def task_view(task: dict) -> dict:
    """For a task's read: ``checklist_answers``, a line in words and what it asks, for those that take more than
    a tick ({} when none does)."""
    rows = [{"text": t, **a} for t, a in asks(task).items()]
    return {"checklist_answers": rows} if rows else {}


def with_asks(task: dict | None, lines: list[dict]) -> list[dict]:
    """A job's new checklist lines for ``task``'s steps, each with what it asks."""
    what = asks(task)
    return [{**c, "ask": what[c["text"]]} if c["text"] in what else c for c in lines] if what else lines


def ask_steps(s: GraphStore, org: str, lines: list[dict]) -> list[dict]:
    """The same for a work package's lines: each step with what its own task asks of it."""
    known: dict[str, dict] = {}
    out = []
    for c in lines:
        if c.get("step"):
            tid = c["task_id"]
            if tid not in known:
                known[tid] = asks(s.node(org, tid))
            if c["text"] in known[tid]:
                c = {**c, "ask": known[tid][c["text"]]}
        out.append(c)
    return out


def limits_text(ask: dict) -> str:
    """The limits a number should be inside, in words ("" with none)."""
    lo, hi = ask.get("lowest"), ask.get("highest")
    unit = f" {ask['unit']}" if ask.get("unit") else ""
    if lo is not None and hi is not None:
        return f"{lo:g} to {hi:g}{unit}"
    return f"at least {lo:g}{unit}" if lo is not None else f"at most {hi:g}{unit}" if hi is not None else ""


def asks_for(ask: dict) -> str:
    """What a line asks for, in words: "pass or fail", "a number (at most 4.5 mm/s)", "one of Clean, Dirty"."""
    if ask["kind"] == PASS_FAIL:
        return "pass or fail"
    if ask["kind"] == CHOICE:
        return f"one of {', '.join(ask['choices'])}"
    inside = limits_text(ask)
    return "a number" + (f" ({inside})" if inside else f" in {ask['unit']}" if ask.get("unit") else "")


def steps_text(task: dict) -> list[str]:
    """A task's lines in words, with what each asks for where that's more than a tick."""
    asked = asks(task)
    return [f"{text}: {asks_for(asked[text])}" if text in asked else text for text in task.get("checklist") or []]


def value_text(ask: dict, value) -> str:
    """An answer in words: "Pass", "Fail", "7.2 mm/s", or the choice."""
    if ask.get("kind") == NUMBER:
        return f"{value:g}{' ' + ask['unit'] if ask.get('unit') else ''}"
    return str(value).capitalize() if ask.get("kind") == PASS_FAIL else str(value)


def problem_text(line: dict) -> str:
    """What was wrong at a line, in words ('' when nothing was): "7.2 mm/s (should be at most 4.5 mm/s)"."""
    answer = line.get("answer") or {}
    if answer.get("ok") is not False:
        return ""
    ask = line.get("ask") or {}
    if ask.get("kind") == PASS_FAIL:
        return "failed"
    return f"{value_text(ask, answer['value'])} (should be {limits_text(ask)})"


def judged(ask: dict, value) -> bool | None:
    """Whether an answer is all right: a pass, or a number inside its limits; None when nothing says."""
    if ask["kind"] == PASS_FAIL:
        return value == PASS
    lo, hi = ask.get("lowest"), ask.get("highest")
    if ask["kind"] != NUMBER or (lo is None and hi is None):
        return None
    return not ((lo is not None and value < lo) or (hi is not None and value > hi))


# ---- events -------------------------------------------------------------------------------

def _answers_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"checklist_answers": p["answers"] or None})


def _line_answered(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    checklist = [dict(c) for c in wo.get("checklist") or []]
    if not 0 <= p["index"] < len(checklist):
        return
    line = checklist[p["index"]]
    line["key"] = p["key"]
    line["done"] = p["value"] is not None
    line.pop("answer", None)
    if p["value"] is not None:
        line["answer"] = {k: p.get(k) for k in ("value", "ok", "note", "on", "reading_id")} | signature(p)
    s.patch_node(org, p["id"], {"checklist": checklist})


PROJECTORS = {"task.checklist_answers_set": _answers_set, "work_order.line_answered": _line_answered}


# ---- changing -----------------------------------------------------------------------------

class ChecklistAnswerOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what a task's checklist lines ask for, and
    the answers given on a job."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def _checklist_given(self, value, subject: dict | None, task: dict | None = None) -> tuple[list[str], list[dict]]:
        """A checklist as it's given, checked: its lines in words, and what those that take more than a tick
        ask for. Each is a string, or {text, kind, unit, lowest, highest, choices, point_id}. A line given in
        words alone keeps what the task's line of the same words asks for (kind tick makes it a tick)."""
        had = asks(task)
        words: list[str] = []
        ask: dict[str, dict | None] = {}
        for row in _list(value, "checklist items"):
            fields = dict(row) if isinstance(row, dict) else {"text": row}
            line = _checklist([fields.pop("text", None)])
            if not line:
                continue
            text = line[0]
            given = {k: v for k, v in fields.items() if v not in (None, "", [])}
            now = self._ask_given(text, given, subject) if given else had.get(text)
            if text in ask and ask[text] != now:
                raise Invalid(f"Two lines say “{shortened(text, 60)[0]}” and ask for different answers: give each its "
                              "own words.")
            words.append(text)
            ask[text] = now
        return _checklist(words), [{"text": t, **a} for t, a in ask.items() if a]

    def _ask_given(self, text: str, given: dict, subject: dict | None) -> dict | None:
        """What one line asks for, checked (None: a tick)."""
        what = f"“{shortened(text, 60)[0]}”"
        kind = given.pop("kind", None)
        if kind not in KINDS:
            raise Invalid(f"{what}: its answer is a tick, pass or fail, a number, or a choice.",
                          agent=f"{what}: kind is one of {', '.join(KINDS)}.")
        extra = sorted(set(given) - set(_FIELDS[kind]))
        if extra:
            raise Invalid(f"{what}: {', '.join(extra)} doesn't go with {kind.replace('_', ' or ')}.")
        if kind == TICK:
            return None
        if kind == CHOICE:
            choices = [_text(c, "choice") for c in _list(given.get("choices"), "choices")]
            choices = [c for c in choices if c]
            if not 2 <= len(choices) <= MAX_CHOICES or len({c.lower() for c in choices}) != len(choices):
                raise Invalid(f"{what}: give between 2 and {MAX_CHOICES} different choices.")
            if any(len(c) > MAX_CHOICE_TEXT for c in choices):
                raise Invalid(f"{what}: each choice is at most {MAX_CHOICE_TEXT} characters.")
            return {"kind": kind, "choices": choices}
        if kind == PASS_FAIL:
            return {"kind": kind}
        out: dict[str, Any] = {"kind": kind}
        unit = _text(given.get("unit"), "unit", max_len=MAX_UNIT_TEXT)
        if given.get("point_id"):
            point = self._line_point(str(given["point_id"]), subject, what)
            has = (point.get("unit") or "").strip()
            if unit and unit.lower() != has.lower():
                raise Invalid(f"{what}: {point['name']} is in {has or 'no unit'}, not {unit}.")
            unit, out["point_id"] = has, point["id"]
        if unit:
            out["unit"] = unit
        for k in ("lowest", "highest"):
            if given.get(k) is not None:
                out[k] = _number(given[k], k, -MAX_AMOUNT, MAX_AMOUNT)
        if out.get("lowest") is not None and out.get("highest") is not None and out["lowest"] > out["highest"]:
            raise Invalid(f"{what}: the lowest is above the highest.")
        return out

    def _line_point(self, point_id: str, subject: dict | None, what: str) -> dict:
        """A measuring point a line's number is a reading of: one read by hand, on what the task is on or on
        the same asset."""
        near = {p["id"] for p in self.checklist_points(subject)} if subject else set()
        if point_id not in near:
            raise Invalid(f"{what}: choose a measurement read by hand on what the task is on, or on the same asset.")
        return self._get(point_id, "MeasurementPoint")

    def checklist_points(self, subject: dict | None) -> list[dict]:
        """The measurements a checklist's number can be a reading of, nearest first: read by hand, on what the
        task is on, above it and inside its asset (a round's: on what's in the area)."""
        out: list[dict] = []
        for nid in self._nodes_around(subject):
            node = self.s.node(self.org, nid) or {}
            for mp in sorted(self.s.inn(self.org, nid, "ON"), key=lambda m: (m.get("name") or "").lower()):
                if mp["label"] == "MeasurementPoint" and self._read_by_hand(mp):
                    out.append({"id": mp["id"], "name": mp["name"], "unit": mp.get("unit", ""),
                                "kind": mp.get("kind", "counter"), "on": {"id": nid, "name": node.get("name", "")}})
        return out[:200]

    @staticmethod
    def _read_by_hand(point: dict) -> bool:
        return not point.get("retired") and not point.get("derived") and point.get("source") != "automated"

    def points_for_checklist(self, position_id=None, item_id=None, location_id=None, task_id=None) -> list[dict]:
        """:meth:`checklist_points` for a task, or for what a new one will be on."""
        if task_id:
            return self.checklist_points(_subject(self.s, self.org, self._get(task_id, "Task")))
        return self.checklist_points(self._subject_ref("task", position_id, item_id, location_id)[0])

    def _set_checklist_answers(self, task_id: str, answers: list[dict]) -> None:
        """Keep what a task's lines ask for, when that's changed."""
        held = self._get(task_id, "Task").get("checklist_answers") or []
        if answers != held:
            self._emit("task.checklist_answers_set", {"id": task_id, "answers": answers, "on": self.today()})

    def check_item(self, work_order_id: str, index: int, done: bool = True, value=None, note=None, on=None) -> dict:
        """Tick or untick a line of a job's checklist, or answer one that asks for more: ``value`` is pass or
        fail, a number, or one of its choices, with an optional ``note``; ``done`` false takes the answer back.
        A number that names a measurement is recorded as a reading of it. ``on``: the day it was answered
        (default today)."""
        self._need_work_management()
        day = _day(on, "day it was answered", self.today())
        if on not in (None, "") and day > self.latest_day():
            raise Invalid("The day it was answered can't be in the future.")
        wo = self._open_wo(work_order_id)
        checklist = wo.get("checklist") or []
        if not 0 <= int(index) < len(checklist):
            raise Invalid("There's no checklist item with that number.")
        line = checklist[int(index)]
        given = value not in (None, "")
        if not line.get("ask"):
            what = f"“{shortened(line['text'], 60)[0]}”"
            if given:
                raise Invalid(f"{what} is a tick: it takes no other answer.")
            if note not in (None, ""):
                raise Invalid(f"{what} is a tick, so it has no note of its own: put it in the work order's notes.")
            self._emit("work_order.check", {"id": work_order_id, "index": int(index), "done": bool(done), "on": day})
            return self.work_order(work_order_id)
        with self.s.exclusive():  # one at a time: two people answering a line at once would record two readings
            self._memo.clear()
            return self._answer_line(work_order_id, int(index), value if given else None, note, bool(done), day)

    def _answer_line(self, work_order_id: str, index: int, value, note, done: bool, day: str) -> dict:
        wo = self._open_wo(work_order_id)
        line = wo["checklist"][index]
        ask, held = line["ask"], line.get("answer")
        if not done:
            if value is not None:
                raise Invalid("Give an answer, or take it back: not both.")
            if held is None:
                return self.work_order(work_order_id)
            self._take_reading_back(held.get("reading_id"), wo)
            answer: dict[str, Any] = {"value": None, "ok": None, "note": "", "reading_id": None}
        else:
            if value is None and held is None:
                raise Invalid(f"“{shortened(line['text'], 60)[0]}” asks for {asks_for(ask)}.",
                              agent=f"“{shortened(line['text'], 60)[0]}” asks for {asks_for(ask)}: give it as value.")
            value = held["value"] if value is None else self._answer_value(line, value)
            note = (held or {}).get("note", "") if note is None else _text(note, "note", max_len=LONG_TEXT)
            if held and (value, note) == (held["value"], held.get("note") or ""):
                return self.work_order(work_order_id)
            answer = {"value": value, "ok": judged(ask, value), "note": note,
                      "reading_id": self._answer_reading(wo, line, value, note, day)}
        self._emit("work_order.line_answered", {
            "id": work_order_id, "index": index, "key": line.get("key") or new_id(), **answer, "on": day})
        return self.work_order(work_order_id)

    def _answer_value(self, line: dict, value):
        """An answer as its line takes it, checked."""
        ask = line["ask"]
        if ask["kind"] == NUMBER:
            if isinstance(value, bool):
                value = None
            return _number(value, f"answer to “{shortened(line['text'], 60)[0]}”", -MAX_AMOUNT, MAX_AMOUNT)
        options = (PASS, FAIL) if ask["kind"] == PASS_FAIL else tuple(ask["choices"])
        found = next((o for o in options if o.lower() == str(value).strip().lower()), None)
        if found is None:
            raise Invalid(f"“{shortened(line['text'], 60)[0]}” asks for {asks_for(ask)}.")
        return found

    # -- the reading an answer is --

    def _live_reading(self, reading_id) -> dict | None:
        """An answer's reading as it is now: the one that replaced it, if it was corrected since; None when
        it was struck out."""
        seen = 0
        while reading_id and seen < 100:
            r = self.s.node(self.org, reading_id, "Reading")
            if r is None or not r.get("voided"):
                return r
            reading_id, seen = r.get("replaced_by"), seen + 1
        return None

    def _answer_reading(self, wo: dict, line: dict, value, note: str, day: str) -> str | None:
        """Record a number as a reading of the measurement its line names (correcting the one it was before),
        and give that reading's id. None when it names none, or one that takes no readings by hand any more."""
        pid = line["ask"].get("point_id")
        point = self.s.node(self.org, pid, "MeasurementPoint") if pid else None
        if point is None or not self._read_by_hand(point):
            return None
        held = self._live_reading((line.get("answer") or {}).get("reading_id"))
        if held is not None:
            if float(meter_life.face(held)) == value:
                return held["id"]
            self.correct_reading(held["id"], value, note=note, reason=f"Answered again on work order #{wo['number']}")
            return (self.s.node(self.org, held["id"], "Reading") or {}).get("replaced_by") or held["id"]
        if any(r["on"] == day and not r.get("at") and float(meter_life.face(r)) == value
               for r in _manual_readings(self.s, self.org, point["id"])):
            return None  # the same reading is there already that day: it's recorded once
        task_id = line.get("task_id") or next((t["id"] for t in self.s.out(self.org, wo["id"], "FOR")), None)
        point, value, day, timed, links = self._reading_plan(point["id"], value, day, None, None, wo["id"], task_id)
        before = {r["id"] for r in self.s.inn(self.org, point["id"], "OF")}
        self._record_planned_readings([{"point": point, "value": value, "day": day, "timed": timed, "links": links,
                                        "note": note}])
        return next((r["id"] for r in self.s.inn(self.org, point["id"], "OF")
                     if r["id"] not in before and r["label"] == "Reading"), None)

    def _take_reading_back(self, reading_id, wo: dict) -> None:
        held = self._live_reading(reading_id)
        if held is not None:
            self.void_reading(held["id"], f"Its answer was taken back on work order #{wo['number']}")


def line_findings(wo: dict, fixed: set, source: str, own: dict | None) -> list[dict]:
    """A job's checklist lines that failed or were outside their limits, each with the repair job it may need
    (follow_ups.py): on what its task is on, unless that was replaced or repaired on this job (``fixed``)."""
    subjects = {line["task_id"]: line.get("subject") for line in wo.get("lines") or []}
    out = []
    for i, c in enumerate(wo.get("checklist") or []):
        wrong = problem_text(c)
        subject = subjects.get(c.get("task_id")) or own
        if not wrong or not c.get("key") or not subject or subject["id"] in fixed:
            continue
        note = c["answer"].get("note") or ""
        name = subject.get("name")
        text = c["text"]
        said = f"{source}: “{text}” {'was ' if (c.get('ask') or {}).get('kind') == NUMBER else ''}{wrong}. {note}".rstrip()
        out.append({"key": f"check:{c['key']}", "finding": "problem", "subject": subject, "line": text, "notes": note,
                    "index": i, "job": {"title": shortened(f"Fix {name}: {text}" if name else f"Fix {text}")[0],
                                        "notes": shortened(said, LONG_TEXT)[0]}})
    return out
