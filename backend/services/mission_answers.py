"""A mission's two first answers (the Explorer's Missions tab, 23 Nov 2026).

A mission is its phases (rbd_missions.py: each phase's length, the blocks it needs, its
covariates, constant or following a schedule). Over the whole phased mission this gives:

* **the chance of completing it**: the chance the system gets through every phase without a
  system failure, from the state its blocks start in (new, or as today: each block's item at its
  age now). It is the mission's own calculation (``rbd_missions.analyze``, RePyability's phased
  mission), the same figure the phases show. Its bound is 90% one-sided (a lower bound on a
  chance of success, the rule for lives): from the fitted blocks' uncertainty, drawn as the RBD's
  band draws it (``rbd_uncertainty``) for a mission of one phase; a plain life model's mission
  keeps its own (``rbd_missions.simple_bound``); a mission of several phases has none yet (said);
* **the failures to expect during it**: the part (block) failures over the mission's length when
  each failed block is replaced at once with a like new one, and how many of them take the system
  down, worked out exactly by RePyability (``RepairableRBD.expected_events``) where it can be, with a 90% two-sided range of outcomes
  (the 5th to 95th percentile of simulated missions, RePyability's ``simulate_timelines``: a
  simulation, so Pro). Covariates that change over the mission (by phase, or on a schedule) take
  the simulation for the figure too. Phases that switch blocks off, stand them by, guarantee
  them or change a vote count each block over the share of the mission it spends its life in (its
  duty to RePyability); a phase's own life model, or a guaranteed block whose rate changes with
  age, has no figure yet (said).

Blocks with no model (or a placeholder for one) stop both answers, and are named: nothing is
worked out on a guess. Planned maintenance isn't counted yet; the answers say so.

RePyability computes every number; this module gathers the mission and labels the answers.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta
from typing import Optional

import numpy as np
from dateutil.relativedelta import relativedelta

from backend.optional import noted
from backend.services import rbd_missions
from backend.services.rbd_analysis import AnalysisError

#: The one-sided level of the chance's bound, and the two-sided level of the failures' range.
BOUND_LEVEL = 0.90
RANGE_LEVEL = 0.90
#: Simulated missions for the failures' range (seeded, so the same mission gives the same range).
SIM_RUNS = 2000
SIM_SEED = 20261123
#: What a phase can set that changes the diagram itself (not only the blocks' covariates).
_STRUCTURAL = ("not_needed", "standby", "guaranteed", "dormancy", "start_probability", "models", "votes")
PAST_FAILURES_NOTE = ("The failures to expect take each aged block's past at the first phase's values; its stress so "
                      "far is used in the chance of completing.")
PLAN_NOTE = ("Planned maintenance isn't counted yet: the blocks run from the state they start in, and a failed "
             "one is replaced with a like new one.")


def _fmt(v: float) -> str:
    from backend.services.strategy import fmt_num

    return fmt_num(v)


def clock_for(m, position_id: Optional[str], setup: Optional[dict]):
    """The calendar a mission's running time meets the dates through: its own duty, or the
    position's (Operations: its own or from above; all the time with none)."""
    from backend.services import running_clock

    cal = (setup or {}).get("calendar") or {"linked": True}
    if not cal.get("linked"):
        h, d = float(cal["hours_per_day"]), int(cal["days_per_week"])
        return running_clock.Clock(h * d / 7.0, "duty", d == 7, f"its own duty: {_fmt(h)} h a day, {d} days a week")
    if m is None:
        return running_clock.CONTINUOUS
    return running_clock.for_position(m, position_id)


def _calendar_end(first: date, value: float, unit: str) -> datetime:
    """The end of a calendar span from ``first``: whole months and years by the calendar (12 months
    from 1 Dec 2026 is 1 Dec 2027), anything else by its days."""
    start = datetime.combine(first, datetime.min.time())
    months = {"months": 1, "years": 12}.get(unit)
    if months and abs(value * months - round(value * months)) < 1e-9:
        return start + relativedelta(months=int(round(value * months)))
    days = value * {"days": 1.0, "weeks": 7.0, "months": 365.25 / 12, "years": 365.25}[unit]
    return start + timedelta(days=days)


def mission_start(setup: Optional[dict], today: Optional[str] = None) -> date:
    """The day a mission starts: its setup's date, else today."""
    start = (setup or {}).get("start") or "now"
    return date.fromisoformat(today or date.today().isoformat()) if start == "now" else date.fromisoformat(start)


def running_length(length: dict, unit: str, clock, first: Optional[date] = None) -> float:
    """A length as entered (hours of running; days, months or years on the calendar) in the RBD's
    unit, through ``clock``. With ``first`` (the day the span starts) and a clock carrying its
    operating plan, a calendar length in operating hours is the hours the plan really gives over
    those days (RePyability; a campaign counts as it runs), not the year's average. Raises
    AnalysisError where they don't meet (a diagram in cycles)."""
    from backend.services import running_clock
    from backend.units import canonical_unit, unit_in_text

    v, u = float(length["value"]), length["unit"]
    if running_clock._key(u) == running_clock._key(unit or "hours") or (
            u == "hours" and running_clock.is_running_hours(unit or "hours")):
        return v
    calendar = u in ("days", "weeks", "months", "years")
    if calendar and first is not None and running_clock.is_running_hours(unit or "hours") \
            and running_clock.has_timeline(clock):
        got = running_clock.hours_between(clock, first, _calendar_end(first, v, u))
        if got is not None:
            return got
    src = u[:-1] if calendar else u
    conv = running_clock.conversion(src, unit or "hours", clock if (calendar or u != "hours") else None)
    if conv is None:
        why = running_clock.refusal(src, unit or "hours", clock, "RBD") if calendar else None
        counted = bool(unit) and not running_clock.is_running_hours(unit) and not running_clock.is_calendar(unit)
        raise AnalysisError(why or (f"A length in {u} doesn't convert to this RBD's unit ({unit or 'none'}): its models "
                                    f"count in {unit or 'no unit'}. " + (
                                        f"Count the {unit_in_text(unit)} in the mission (the {canonical_unit(unit)} box "
                                        f"beside its length, or each phase's), or give the length in "
                                        f"{unit_in_text(unit)}." if counted else
                                        f"Give the length in {unit or 'its unit'}, or give the models a rate per "
                                        "operating hour.")))
    return v * float(conv["factor"])


def per_day(unit: str, clock) -> Optional[float]:
    """The RBD's units in one calendar day at ``clock`` (operating hours a day, for a diagram in
    hours), or None where its unit doesn't meet the calendar (cycles with no rate)."""
    from backend.services import running_clock

    days = running_clock.days_in(unit or "hours", clock)
    return (1.0 / days) if days else None


def phases_on_timeline(phases: list, length_unit: str, rbd_unit: str, clock, first: date) -> Optional[list]:
    """Phases given in a calendar unit (each ``duration`` so many days, weeks, months or years, one
    after another from ``first``), each in operating hours as the plan really runs over its own
    days; None when the clock has no plan or the units don't meet that way."""
    from backend.services import running_clock

    if length_unit not in ("days", "weeks", "months", "years") or not running_clock.is_running_hours(rbd_unit or "hours") \
            or not running_clock.has_timeline(clock):
        return None
    out, at, used = [], datetime.combine(first, datetime.min.time()), 0.0
    for p in phases:
        used += float(p["duration"])
        end = _calendar_end(first, used, length_unit)
        out.append(running_clock.hours_between(clock, at, end))
        at = end
    return out if all(h is not None for h in out) else None


def clock_words(kind: str, total: float, unit: str, label: Optional[str], setup: dict, clock,
                first: Optional[date] = None) -> dict:
    """The mission's clock for the answers: {kind, label, length, unit, words, per_day}. Calendar time
    states its conversion ("12 months ≈ 2,087 operating hours at its own duty: 8 h a day, 5 days a
    week"); operating time its length ("10 flight hours")."""
    from backend.units import unit_in_text

    word = label or ("operating hours" if (unit or "hours").lower().startswith("hour") else unit_in_text(unit) or unit)
    ops = f"{_fmt(total)} {word}"
    pd = per_day(unit, clock)
    out = {"kind": kind, "label": word, "length": total, "unit": unit, "per_day": pd, "words": ops}
    from backend.services import running_clock

    entered_len = setup.get("length") or {}
    if kind == "calendar" and pd and first is not None and running_clock.has_timeline(clock) \
            and entered_len.get("unit") in ("days", "weeks", "months", "years"):
        # The plan as it runs over those days (Dec 2026), not its yearly average.
        v, u = float(entered_len["value"]), entered_len["unit"]
        out["calendar_length"] = {"value": v, "unit": u}
        out["timeline"] = True
        out["words"] = (f"{_fmt(v)} {u} from {first.day} {first:%b %Y} ≈ {ops}{running_clock.timeline_words(clock)}")
        return out
    if kind == "calendar" and pd:
        days = total / pd
        entered = (setup.get("length") or {}).get("unit")
        size = {"days": 1.0, "weeks": 7.0, "months": 365.25 / 12, "years": 365.25}
        u = entered if entered in size else "days"
        own = clock.plan.startswith("its own duty: ")
        how = f" at {clock.plan[len('its own duty: '):]}" if own else clock.where()
        out["calendar_length"] = {"value": days / size[u], "unit": u}
        out["words"] = f"{_fmt(days / size[u])} {u} ≈ {ops}{how}"
    return out


def calendar_span(total: float, unit: str, clock, start: str, today: str) -> dict:
    """When the mission ends on the calendar: {start, end, days, words} (None end where its running
    time can't be put on the calendar)."""
    from backend.services import running_clock

    first = date.fromisoformat(today if start == "now" else start)
    per = running_clock.days_in(unit or "hours", clock)
    out = {"start": first.isoformat(), "end": None, "days": None, "clock": clock.to_dict()}
    if per is None:
        return out
    if running_clock.is_running_hours(unit or "hours") and running_clock.has_timeline(clock):
        # When the plan as it runs has given the mission's hours (Dec 2026), not the yearly average.
        end = running_clock.reached(clock, total, first)
        if end is not None:
            out["days"] = (end - datetime.combine(first, datetime.min.time())).total_seconds() / 86_400
            out["end"] = end.date().isoformat()
            out["end_at"] = end.strftime("%Y-%m-%dT%H:%M")
            out["timeline"] = True
            return out
    days = total * per
    out["days"] = days
    out["end"] = (first + timedelta(days=days)).isoformat()
    return out


def _age_measure(model, unit: str, counted: dict) -> tuple[str, Optional[float]]:
    """The measure a block's age is read in, and what to divide it by: a block whose life is in a
    count (landings, cycles) has its age read on that count's counter. Run on the phases' counts it
    keeps it as it is; put on the diagram's clock by its usage rate (that count per diagram unit), the
    age is divided by the rate. Every other block: the diagram's unit."""
    from backend.services import model_units, rbd_mission_clock

    if not isinstance(model, dict) or not model.get("unit") or not model_units.other_kind(model.get("unit"), unit):
        return unit, None
    if rbd_mission_clock.is_counted(model, counted):
        return model["unit"], None
    rate = model_units.usage_rate(model)
    return (model["unit"], rate) if rate else (unit, None)


def _read_at(position: Optional[dict], got: dict) -> dict:
    """Where a block's age is read, for a Starting ages row: its position, and the counter that counts it."""
    counter = got.get("counter") or {}
    return {**({"position": {"id": position["id"], "name": position.get("name") or ""}} if position else {}),
            **({"counter": {k: counter.get(k) for k in ("id", "name", "reading", "read_on")}} if counter.get("id")
               else {})}


def _constant_rate(model) -> bool:
    model = model if isinstance(model, dict) else {}
    dist = str(model.get("distribution_id") or model.get("distribution") or "").lower()
    return dist == "exponential"


def today_state(m, position_id: str, graph: dict, phases: Optional[list] = None,
                ages: Optional[list] = None) -> tuple[Optional[dict], list[str]]:
    """Each block's item at its age now ({block id: {"age": t}}), for a mission started "as today",
    and the notes. A block whose life is in landings or cycles has its age read on that counter
    (:func:`_age_measure`). Every block's age says where it came from: a block with no
    age to read starts new and says why; one aged at 24 h a day (no hours counter, no duty) or from a
    counter with no reading at fitting says so. ``ages``, when given, is filled with a row per block
    ({block, label, age, unit, source, note | reason, starts_new, position {id, name}, counter {id, name,
    reading, read_on}, constant_rate}) for the mission's Starting ages: ``position`` and ``counter`` are where
    a reading of its use goes, and ``constant_rate`` a life whose age changes nothing."""
    from backend.maintenance import rbd_tree_plan
    from backend.services import rbd_mission_clock

    unit = graph.get("unit") or ""
    blocks = [n for n in graph.get("nodes") or [] if isinstance(n, dict) and n.get("type") == "component"
              and not (n.get("data") or {}).get("repeat_of")]
    if m is None:
        return None, ["Today's ages can't be read here, so every block starts new."]
    mapped = rbd_tree_plan.block_positions(m, position_id, blocks)
    try:
        from backend.services.rbd_phases import parse_phases

        counted = rbd_mission_clock.counted_units(parse_phases(phases or []))
    except Exception:  # noqa: BLE001 - phases that can't be read are refused where they're worked out
        noted("services.mission_answers.today_state")
        counted = {}
    state, new, zeroed, clocked, uncounted = {}, [], [], [], []
    rows = ages if ages is not None else []
    for b in blocks:
        label = (b.get("data") or {}).get("label") or b.get("id")
        pos = mapped.get(b["id"])
        measure, rate = _age_measure((b.get("data") or {}).get("model"), unit, counted)
        word = str(measure or "").lower()
        got = rbd_tree_plan.block_age(m, pos, measure, unfitted_counter=True) if pos \
            else {"reason": "it stands for no position"}
        age = got.get("age")
        row = {"block": b["id"], "label": label, "unit": word, **_read_at(pos, got),
               **({"constant_rate": True} if _constant_rate((b.get("data") or {}).get("model")) else {})}
        if age is None:
            reason = got.get("reason") or "no age to read"
            new.append(f"{label} ({reason})")
            rows.append({**row, "age": None, "starts_new": True, "reason": reason})
            continue
        age = float(age)
        basis = got.get("basis") or ""
        if age > 0:
            state[b["id"]] = {"age": age / rate if rate else age}
        two = _second_clock((b.get("data") or {}).get("model"))
        if two:
            # A life on two clocks (hours and starts): its starts now from the counter in its second
            # clock's unit, beside its hours; none to read is said in the assumed list.
            more = rbd_tree_plan.block_age(m, pos, two, unfitted_counter=True) if pos \
                else {"reason": "it stands for no position"}
            if more.get("age") is not None:
                state[b["id"]] = {**state.get(b["id"], {"age": age}), "count": float(more["age"])}
                row["count"] = {"value": float(more["age"]), "unit": two, "note": more.get("note") or ""}
            else:
                uncounted.append(f"{label} ({more.get('reason') or f'no {two} counter to read'})")
        if basis == "continuous":
            # A constant-rate block's age doesn't change its chance: listed after the ones it does.
            flat = _constant_rate((b.get("data") or {}).get("model"))
            clocked.append((flat, f"{label} ({_fmt(age)} {word})"))
        elif got.get("zero") == "fitted_new":
            zeroed.append(f"{label} ({_fmt(age)} {word})")
        rows.append({**row, "age": age, "starts_new": age <= 0, "source": basis, "note": got.get("note") or "",
                     **({"zero": got["zero"]} if got.get("zero") else {}), **({"per": rate} if rate else {})})
    notes = []
    if new:
        notes.append(f"Starts new, with no age to read: {'; '.join(new[:6])}{'…' if len(new) > 6 else ''}.")
    if zeroed:
        notes.append("Counted from 0 when fitted new (their counters have no reading at fitting, so each reading is "
                     f"the item's use since it went in): {', '.join(zeroed[:8])}{'…' if len(zeroed) > 8 else ''}.")
    if clocked:
        clocked = [text for _, text in sorted(clocked, key=lambda x: x[0])]
        notes.append(f"Aged at 24 h a day since fitted (no counter in their unit, no duty set): "
                     f"{', '.join(clocked[:8])}{'…' if len(clocked) > 8 else ''}. Add a counter or the position's duty "
                     "for their real hours.")
    if uncounted:
        notes.append(f"No count now to read in their second clock, so their {_second_word(blocks)} now come from their "
                     f"hours at the block's usage rate, where it has one: {'; '.join(uncounted[:6])}"
                     f"{'…' if len(uncounted) > 6 else ''}. Add the counter to the position for its real count.")
    return (state or None), notes


def _second_clock(model) -> Optional[str]:
    """A life on two clocks' second clock, as its counter's unit ("starts"); None for any other life."""
    if not isinstance(model, dict) or model.get("kind") != "two_clock":
        return None
    word = str(((model.get("clocks") or {}).get("second_word")) or "starts").strip().lower()
    return word or "starts"


def _second_word(blocks: list) -> str:
    words = sorted({w for w in (_second_clock((b.get("data") or {}).get("model")) for b in blocks) if w})
    return " or ".join(words) or "starts"


def plan_of(m, position_id: str, graph: dict) -> list[dict]:
    """The current maintenance plan on the mission's blocks, read only: [{block, task, every}]."""
    from backend.maintenance import rbd_tree_plan

    if m is None:
        return []
    blocks = [n for n in graph.get("nodes") or [] if isinstance(n, dict) and n.get("type") == "component"]
    out = []
    for bid, pos in rbd_tree_plan.block_positions(m, position_id, blocks).items():
        for t in m._tasks_on(pos["id"]):
            view = m._task_view(t)
            every = view.get("interval")
            out.append({"position": pos.get("name"), "task": view.get("name") or t.get("name"),
                        "every": f"every {_fmt(float(every))} {view.get('unit') or ''}".strip() if every else None})
    return out[:50]


def _structural(phases: list) -> bool:
    return any(p.get(k) for p in phases for k in _STRUCTURAL)


COUNTED_NOTE = ("Failures to expect spread the {words} the phases count evenly over the mission's {length} "
                "(the chance of completing takes them phase by phase).")
ONE_SHOT_LEFT_OUT = ("Failures to expect leave out one-shot blocks' misses ({names}): the chance of completing "
                     "counts them.")


def _counted_twin(g: dict, phases: list, total: float) -> tuple[dict, list[str], dict]:
    """``g`` (the mission's diagram, its phases dropped) for failures to expect when its phases count a
    measure besides time (starts, landings): each block whose life is in that measure, or on two
    clocks, at the phases' total count over the mission's total time as its usage rate; one-shot
    blocks held working (their misses are in the chance of completing). Usage counts are phase
    behaviour (Derryn, 1 Dec 2026), so a block's own rate is replaced here. (graph, notes, {block id:
    rate}) — an age now in the block's own measure is divided by its rate to go on the twin's clock."""
    from backend.services import rbd_mission_clock, rbd_one_shot
    from backend.units import normalize_unit

    counted = rbd_mission_clock.counted_units(phases)
    totals = {k: sum(float(v) for p in phases for u, v in (p.get("usage") or {}).items() if normalize_unit(u) == k)
              for k in counted}
    notes, shots, used, rates = [], [], set(), {}
    for n in g.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model")
        if n.get("type") != "component" and n.get("type") not in ("series", "parallel"):
            continue
        if rbd_one_shot.is_one_shot(model):
            data.pop("model", None)  # pinned working: a pinned block needs no life
            data["state"] = "working"
            shots.append(data.get("label") or n.get("id"))
            continue
        if not isinstance(model, dict) or total <= 0:
            continue
        if model.get("kind") == "two_clock":
            key = normalize_unit(str((model.get("clocks") or {}).get("second_word") or "starts"))
        elif rbd_mission_clock.is_counted(model, counted):
            key = normalize_unit(model.get("unit"))
        else:
            continue
        if key in totals and totals[key] > 0:
            model["usage_rate"] = rates[n.get("id")] = totals[key] / total
            used.add(counted[key])
    if used:
        from backend.units import unit_in_text

        words = " and ".join(sorted(unit_in_text(u).lower() for u in used))
        notes.append(COUNTED_NOTE.format(words=words, length=unit_in_text(g.get("unit") or "time").lower()))
    if shots:
        notes.append(ONE_SHOT_LEFT_OUT.format(names=", ".join(shots[:6])))
    return g, notes, rates


PHASE_MODELS_REFUSAL = ("Not worked out yet for a mission whose phases give a block a life model of the phase's "
                        "own: only the chance of completing it is.")
GUARANTEED_REFUSAL = ("Not worked out yet: {names} {verb} guaranteed working in some phases with a life whose "
                      "failure rate changes with age, which ages without failing there; only the chance of "
                      "completing it is.")
PHASE_SHARE_NOTE = ("Failures to expect count each block over the share of the mission it runs: {parts}. A block "
                    "not needed in a phase still runs; one on standby runs only at its dormancy while idle (a "
                    "failed block is replaced at once, so a spare isn't called on).")
PHASE_SYSTEM_NOTE = ("How many of the part failures take the system down isn't worked out when phases change which "
                     "blocks are needed or a vote.")


def _phase_shares(g: dict, phases: list, total: float) -> tuple[Optional[str], dict, list[str]]:
    """How much of the mission each block spends its life in, for failures to expect when phases switch
    blocks off, stand them by, guarantee them or change a vote: (refusal | None, {block id: share in
    [0, 1)}, notes). Working and not-needed blocks run (spend their life); a guaranteed one spends none;
    one on standby spends its dormancy (0 when cold): with each failed block replaced at once no spare is
    called on. Each block's part failures depend only on how much life it spends, so its share goes to
    RePyability as the block's duty (exact); phase behaviour sets it, the block's own duty is replaced."""
    if any(p.get("models") for p in phases):
        return PHASE_MODELS_REFUSAL, {}, []
    nodes = {n.get("id"): n for n in g.get("nodes") or [] if n.get("type") == "component"}
    spent: dict = {nid: 0.0 for nid in nodes}
    for p in phases:
        d = float(p.get("duration") or 0.0)
        guaranteed = set(p.get("guaranteed") or [])
        standby = set(p.get("standby") or [])
        dormancy = p.get("dormancy") or {}
        for nid in spent:
            if nid in guaranteed:
                continue
            spent[nid] += d * (float(dormancy.get(nid) or 0.0) if nid in standby else 1.0)
    held = {b for p in phases for b in p.get("guaranteed") or []}
    aged = [(nodes[b].get("data") or {}).get("label") or b for b in sorted(held)
            if b in nodes and not _constant_rate((nodes[b].get("data") or {}).get("model"))]
    if aged:
        return GUARANTEED_REFUSAL.format(names=", ".join(aged[:6]), verb="is" if len(aged) == 1 else "are"), {}, []
    shares = {nid: min(1.0, s / total) for nid, s in spent.items() if total > 0 and s < total - 1e-12}
    notes = []
    if shares:
        def pct(x: float) -> str:
            return f"{_fmt(100.0 * x)}%"

        parts = ", ".join(f"{(nodes[nid].get('data') or {}).get('label') or nid} {pct(x)}"
                          for nid, x in list(shares.items())[:6])
        notes.append(PHASE_SHARE_NOTE.format(parts=parts))
    if any(p.get("not_needed") or p.get("votes") for p in phases):
        notes.append(PHASE_SYSTEM_NOTE)
    return None, shares, notes


def _on_shares(g: dict, shares: dict) -> tuple[dict, list[str]]:
    """``g`` with each block run at its share of the mission (its duty); a block that never runs is
    pinned working (it can't fail). (graph, labels of the blocks that never run)."""
    idle = []
    for n in g.get("nodes") or []:
        nid = n.get("id")
        if nid not in shares:
            continue
        data = n.setdefault("data", {})
        if shares[nid] <= 0:
            data.pop("model", None)
            data["state"] = "working"
            idle.append(data.get("label") or nid)
        else:
            data["duty"] = float(f"{shares[nid]:.12g}")
    return g, idle


STANDBY_UNITS_NOTE = ("Failures to expect count each running unit of a standby block over the whole mission and each "
                      "spare at its dormancy while it waits (none when cold): a failed unit is replaced at once, so a "
                      "spare isn't called on. Standby blocks counted this way: {names}.")


def _standby_as_units(g: dict) -> tuple[dict, list[str]]:
    """``g`` with each standby block drawn as its units side by side, for failures to expect: with
    a failed unit replaced at once (like new) no spare is ever switched in, so each running unit runs
    the whole mission and each spare ages only at its dormancy while it waits (RePyability's duty;
    a cold spare never ages, so it's held working). A repairable standby group would need a repair
    time, which a non-repairable mission has none of. The first running unit keeps the block's id, so
    its age now and covariates still apply. (graph, labels of the blocks drawn so)."""
    from backend.services import rbd_standby
    from backend.services.rbd_analysis import _standby_dormancy

    nodes, edges, done = [], list(g.get("edges") or []), []
    for n in g.get("nodes") or []:
        if n.get("type") != "standby":
            nodes.append(n)
            continue
        data = n.get("data") or {}
        nid = n.get("id")
        label = data.get("label") or nid
        specs = rbd_standby.unit_specs(data, label)
        names = rbd_standby.unit_names(data, label)
        k = rbd_standby.operating(data, label)
        dormancy = _standby_dormancy(data, label)
        keep = {key: data[key] for key in ("covariate_schedules", "state") if key in data}
        ids = []
        for i, (spec, name) in enumerate(zip(specs, names)):
            uid = nid if i == 0 else f"{nid}__unit{i + 1}"
            unit = {"label": name, "model": copy.deepcopy(spec), **copy.deepcopy(keep)}
            if i >= k:  # a spare, waiting the whole mission
                if dormancy <= 0.0:
                    unit.pop("model", None)
                    unit["state"] = "working"
                elif dormancy < 1.0:
                    unit["duty"] = float(f"{dormancy:.12g}")
            nodes.append({**{key: v for key, v in n.items() if key != "data"}, "id": uid, "type": "component",
                          "data": unit})
            ids.append(uid)
        for e in list(edges):
            for uid in ids[1:]:
                if e.get("source") == nid:
                    edges.append({**e, "source": uid, "id": f"{e.get('id') or nid}__{uid}"})
                if e.get("target") == nid:
                    edges.append({**e, "target": uid, "id": f"{e.get('id') or nid}__{uid}"})
        done.append(label)
    if done:
        g = {**g, "nodes": nodes, "edges": edges}
    return g, done


def _twin(merged: dict, covs: dict) -> dict:
    """The mission's diagram as a repairable one whose failed blocks are replaced at once, like new:
    each block's covariates (constant ones too) on the mission's clock; a standby block drawn as its
    units (:func:`_standby_as_units`)."""
    g = copy.deepcopy(merged)
    g["repairable"] = True
    for k in ("phases", "missions", "mission_name", rbd_missions.START_KEY, rbd_missions.SETUP_KEY):
        g.pop(k, None)
    g, _ = _standby_as_units(g)
    for n in g.get("nodes") or []:
        if n.get("type") != "component":
            continue
        data = n.setdefault("data", {})
        data["instant_repair"] = True
        nid = str(n.get("id"))
        values = (covs or {}).get(n.get("id")) or (covs or {}).get(nid.split("__unit")[0])
        if values and (data.get("model") or {}).get("kind") == "regression":
            sched = dict(data.get("covariate_schedules") or {})
            for key, v in values.items():
                sched.setdefault(key, {"table": [{"t": 0.0, "value": v}]})
            data["covariate_schedules"] = sched
    return g


def twin_two_clock_ages(twin: dict, state: Optional[dict], resolve_model) -> tuple[Optional[dict], set]:
    """``(state, the blocks moved)``: each two-clock block's age now (``{age: hours, count: starts}``) on
    the twin's clock, where its life is its model at a usage rate r, SurPyval's ``at_usage(r)``: t hours
    there wear it t x (1 + k r) on the combined clock (hours + k x starts). So its age there is
    (hours + k x count) / (1 + k r), the count kept (#1128: the count was dropped and the hours alone
    taken, 2,985 combined hours where 3,688 was right). Blocks without a count are left as they are."""
    from backend import two_clocks

    if not state:
        return state, set()
    nodes = {n.get("id"): n for n in twin.get("nodes") or [] if isinstance(n, dict)}
    out, moved = dict(state), set()
    for nid, st in state.items():
        if not isinstance(st, dict) or st.get("count") is None or st.get("age") is None:
            continue
        model = ((nodes.get(nid) or {}).get("data") or {}).get("model")
        if not (isinstance(model, dict) and model.get("kind") == two_clocks.KIND):
            continue
        model_id = model.get("modelId") or model.get("model_id")
        live = ((resolve_model(model_id) if resolve_model and model_id else None) or {}).get("model")
        try:
            k, rate = float(live.k), float(model.get("usage_rate") or 0.0)
        except (AttributeError, TypeError, ValueError):
            continue
        combined = float(st["age"]) + k * float(st["count"])
        out[nid] = {key: v for key, v in st.items() if key != "count"} | {"age": combined / (1.0 + k * rate)}
        moved.add(nid)
    return out, moved


def expected_failures(twin: dict, resolve_model, length: float, state: Optional[dict], simulate: bool) -> dict:
    """{expected, system, method, range: {lower, upper, level, side} | None, note}: the part failures
    over ``length`` with each failed block replaced at once with a like new one (``system``: how
    many of them take the system down). Exact where RePyability is (``expected_events``); the range
    (and the figure where it isn't exact) from ``SIM_RUNS`` seeded simulations, when ``simulate``."""
    from backend.errors import client_message
    from backend.services import rbd_analysis as ra

    out = {"expected": None, "system": None, "method": None, "range": None, "note": None}
    try:
        rbd, labels, _, working, broken = ra._build_repairable_rbd(twin, resolve_model, state=state)
    except (AnalysisError, NotImplementedError, ValueError) as exc:
        out["note"] = f"Not worked out: {client_message(exc)}"
        return out
    node_states = ra._node_states(state, labels, resolve_model)
    kw = {"state": node_states} if node_states else {}
    held = {"working_nodes": working or None, "broken_nodes": broken or None}
    scheduled = any((n.get("data") or {}).get("covariate_schedules") for n in twin.get("nodes") or [])
    if not scheduled:
        try:
            with np.errstate(all="ignore"):
                ev = rbd.expected_events(float(length), **held, **kw)
            out.update(expected=float(sum(float(np.sum(v)) for v in ev.node_failures.values())),
                       system=float(np.sum(ev.system_failures)), method="exact")
        except (AnalysisError, NotImplementedError, ValueError, TypeError):
            pass
    if not simulate:
        out["pro"] = True
        out["note"] = ("The 90% range comes from a simulation, which is Pro." if out["expected"] is not None else
                       "This mission's figure comes from a simulation (its covariates change over it, or there's no "
                       "exact route), which is Pro.")
        return out
    try:
        runs = rbd.simulate_timelines(float(length), mc_samples=SIM_RUNS, seed=SIM_SEED, **held, **kw)
        counts = sum(np.asarray(tl.failures, dtype=float) for tl in runs.components.values())
        system = np.asarray(runs.system.failures, dtype=float)
    except (AnalysisError, NotImplementedError, ValueError) as exc:
        out["note"] = f"The range couldn't be simulated: {client_message(exc)}"
        return out
    tail = 50.0 * (1.0 - RANGE_LEVEL)
    lo, hi = np.percentile(counts, [tail, 100.0 - tail], method="inverted_cdf")
    # p_any: the share of simulated missions with one failure or more, so a range of 0 to 0 can be
    # said plainly ("about 1 in 43 has a failure").
    out["range"] = {"lower": float(lo), "upper": float(hi), "level": RANGE_LEVEL, "side": "two-sided",
                    "runs": int(np.size(counts)), "p_any": float(np.mean(counts > 0))}
    if out["expected"] is None:
        out.update(expected=float(np.mean(counts)), system=float(np.mean(system)), method="simulated")
    return out


def _share_from_chance(fails: dict, chance: Optional[float]) -> None:
    """The share of missions with a failure, exact where it is the chance's complement (FLT-J08).

    When every part failure takes the system down (the exact counts agree: ``system == expected``),
    the first part failure is the mission's failure, so the share of missions with one is 1 minus
    the chance of completing. The simulation's 2,000 runs gave it with noise (1.7% beside a 97.79%
    chance), so it's replaced by the exact figure. Otherwise (redundancy: a part can fail and the
    mission still complete) it stays the simulated share of missions with a part failure, marked
    ``p_any_simulated`` so the card never reads it as the complement."""
    rng = fails.get("range")
    if not rng or rng.get("p_any") is None:
        return
    exp, sysf = fails.get("expected"), fails.get("system")
    if (chance is not None and fails.get("method") == "exact" and exp is not None and sysf is not None
            and abs(float(sysf) - float(exp)) <= 1e-9 * max(1.0, abs(float(exp)))):
        rng["p_any"] = float(min(1.0, max(0.0, 1.0 - float(chance))))
        rng["p_any_simulated"] = False
    else:
        rng["p_any_simulated"] = True


def _single_phase_bound(db, owner_id, got: dict, length: float, state: Optional[dict]) -> Optional[dict]:
    """The 90% one-sided lower bound on a one-phase mission's chance, from the fitted blocks'
    uncertainty (the RBD's band: its 10th percentile over the draws), or None."""
    from backend.services import rbd_analysis as ra
    from backend.services import rbds as rbds_service

    if len(got["bound"]) != 1:
        return None
    resolve_subsystem, resolve_model = rbds_service.resolvers(db, owner_id)
    level = 1.0 - 2.0 * (1.0 - BOUND_LEVEL)  # the two-sided band whose lower end is the one-sided bound
    res = ra.analyze(got["bound"][0], resolve_subsystem, covariates=got["covs"][0] or None,
                     resolve_model=resolve_model, at_times=[length], band={"level": level, "times": [length]},
                     current_state=state)
    rows = (((res.get("band") or {}).get("targets") or {}).get("reliability") or [])
    if not rows or rows[0].get("lower") is None:
        return None
    if not (res.get("band") or {}).get("uncertain"):
        return None  # nothing fitted to draw: no bound to give
    return {"lower": float(rows[0]["lower"]), "confidence": BOUND_LEVEL, "side": "lower"}


def blocked_by(graph: dict, phases: list) -> list[dict]:
    """The blocks some phase needs that have no model, or only a placeholder for one: [{id, label,
    why}]. Both answers wait for them (nothing is worked out on a guess)."""
    from backend.services import rbd_analysis as ra
    from backend.services import rbd_phases

    try:
        parsed = rbd_phases.parse_phases(phases or [])
    except rbd_phases.PhaseError:
        parsed = []
    never = set.intersection(*(set(p.get("not_needed", [])) for p in parsed)) if parsed else set()
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
    out = [{"id": b["id"], "label": b.get("label") or labels.get(b["id"]), "why": "no model"}
           for b in ra.blocks_needing_models(graph) if b["id"] not in never]
    seen = {b["id"] for b in out}
    out += [{"id": i, "label": labels.get(i, i), "why": "a placeholder"}
            for i in rbd_phases.placeholder_ids(graph) if i not in never and i not in seen]
    return out


def _chance_notes(chance: dict) -> list[str]:
    """The chance's own notes for the assumed list: its first four, and always the standby start
    chances it counted (never cut off, so a 100% start is never silent)."""
    notes = list(chance.get("notes") or [])
    kept = notes[:4]
    kept += [n for n in notes[4:] if n.startswith("Standby start chance used:")]
    return kept


def _simple_start(graph: dict, setup: dict, start: dict, age_now: Optional[dict]) -> tuple[dict, list[dict]]:
    """(setup, start_ages) for a plain mission: the setup's starting state is the mission's own ("today"
    for Its age now, else "new"), and its one block's row says the age it flew from, or why it was taken
    as new."""
    wanted = (rbd_missions.start_of(graph) or {}).get("now") or start.get("wanted") == "now"
    setup = {**setup, "from": "today" if wanted else "new"}
    if not wanted:
        return setup, []
    node = rbd_missions.simple_block(graph) or {}
    row = {"block": node.get("id"), "label": (node.get("data") or {}).get("label") or node.get("id"),
           "unit": str(graph.get("unit") or "").lower(), **_read_at((age_now or {}).get("at"), age_now or {})}
    got = age_now or {}
    if start.get("basis") == "now":
        age = float(start.get("age") or 0.0)
        return setup, [{**row, "age": age, "starts_new": age <= 0, "source": got.get("basis") or "",
                        "note": got.get("note") or start.get("note") or "",
                        **({"zero": got["zero"]} if got.get("zero") else {})}]
    reason = got.get("reason") or "its age now couldn't be read here"
    return setup, [{**row, "age": None, "starts_new": True, "reason": reason}]


def answers(db, owner_id, graph: dict, mission: dict, *, m=None, position_id: Optional[str] = None,
            today: Optional[str] = None, simulate: bool = False, age_now: Optional[dict] = None,
            from_state: Optional[str] = None) -> dict:
    """The mission's two answers, what it assumed, its calendar and its plan. Raises AnalysisError
    (``blocks`` set for blocks with no model). ``from_state`` ("new" | "today"): the starting state
    to work it out from in place of the saved one (the Missions tab's unsaved choice; nothing saved)."""
    from backend.services import rbd_mission_clock
    from backend.services import rbds as rbds_service

    setup = rbd_missions.setup_of(graph) or {"start": "now", "calendar": {"linked": True}, "from": "new"}
    if from_state in ("new", "today"):
        setup = {**setup, "from": from_state}
    phases = mission.get("phases") or []
    unit = graph.get("unit") or ""
    blocked = blocked_by(graph, phases)
    if blocked:
        length = rbd_missions.duration(phases)
        kind = rbd_missions.clock_of(setup)
        return {"mission": {"id": mission["id"], "name": mission["name"]}, "unit": unit, "setup": {**setup, "clock": kind},
                "blocked": blocked, "length": length, "phases": len(phases),
                "clock": clock_words(kind, length, unit, setup.get("label"), setup, clock_for(m, position_id, setup),
                             mission_start(setup, today))}
    # Which of a position's life models the mission combined (and any it didn't count): said every time.
    notes: list[str] = [str(n["data"]["models_combined"]) for n in graph.get("nodes") or []
                        if isinstance(n, dict) and (n.get("data") or {}).get("models_combined")]
    state = None
    start_ages: list[dict] = []
    simple = rbd_missions.is_simple(graph, mission)
    no_ages = False
    if setup["from"] == "today" and not simple and position_id:
        state, more = today_state(m, position_id, graph, phases, ages=start_ages)
        notes += more
        # As today with no age to read anywhere (a product's design has no items): the from-new
        # figure, said beside it rather than only in a truncated note. An age of 0 has been read.
        no_ages = not any(a.get("age") is not None for a in start_ages)
        # The starting state's what-ifs: parts renewed before the mission, each aged block's stress so far.
        state, more = rbd_missions.starting_state(state, setup, graph, start_ages)
        notes += more
    chance = rbd_missions.analyze(db, owner_id, graph, phases, current_state=state, age_now=age_now, weakest=False)
    if simple:
        # A plain mission flies from its own starting age (New, An age, Its age now): the setup and the
        # Starting ages say that one, so "As today" is never shown over a from-new figure (FLT-J08).
        setup, start_ages = _simple_start(graph, setup, chance.get("start") or {}, age_now)
        no_ages = bool(start_ages) and start_ages[0]["age"] is None
    # The failures and the bound take each block's age; a stress so far is used in the chance only (said).
    state, past = rbd_missions.split_past(state)
    total = float(chance.get("duration") or rbd_missions.duration(phases))
    bound = chance.get("lower_bound")
    got = rbd_missions.bind(db, owner_id, graph, phases)
    if not bound and chance.get("reliability") is not None and chance.get("method") == "exact" and not simple \
            and len(got["phases"]) == 1 and not _structural(got["phases"]) and not past:
        try:
            bound = _single_phase_bound(db, owner_id, got, total, state)
        except (AnalysisError, ValueError):
            bound = None
    if bound:
        bound_note = (f"The bound is {round(BOUND_LEVEL * 100)}% one-sided: at least this chance, from the fitted "
                      "models' uncertainty.")
    elif past:
        bound_note = "No bound yet with a stress so far: the figure is the fitted models' own."
    elif len(got["phases"]) > 1:
        bound_note = "No bound yet for a mission of several phases: the figure is the fitted models' own."
    else:
        bound_note = chance.get("bound_note") or "No bound: no block has a fitted model's uncertainty to draw from."
    # The failures to expect: the whole mission on one clock, when its phases don't change the diagram.
    if chance.get("reliability") is None:
        fails = {"expected": None, "method": None, "range": None,
                 "note": "Waiting for the values the phases need (above)."}
    else:
        refusal, shares, share_notes = _phase_shares(
            graph, got["phases"], total) if _structural(got["phases"]) else (None, {}, [])
        if refusal:
            fails = {"expected": None, "method": None, "range": None, "note": refusal}
        else:
            merged, merged_covs, _ = rbd_missions.combine(got["bound"], got["covs"], got["step_starts"])
            _, resolve_model = rbds_service.resolvers(db, owner_id)
            start_state = state
            if simple and chance.get("start", {}).get("age"):
                node = rbd_missions.simple_block(graph)
                start_state = {node["id"]: {"age": float(chance["start"]["age"])}}
            twin, counted_notes, rates = _counted_twin(_twin(merged, merged_covs), got["phases"], total) \
                if rbd_mission_clock.wanted(got["phases"]) else (_twin(merged, merged_covs), [], {})
            # Phase behaviour sets a block's share; a counted block keeps the rate its phases' counts give.
            twin, _idle = _on_shares(twin, {k: v for k, v in shares.items() if k not in rates})
            duties = {k: v for k, v in shares.items() if k not in rates and v > 0}
            # A two-clock block's age now is its hours with its count beside it: on the twin's clock (its life
            # at a usage rate) it's its combined age over the rate's hours (#1128).
            start_state, combined = twin_two_clock_ages(twin, start_state, resolve_model)
            if start_state and (rates or duties):
                # A counted block's age now is in its own measure (900 starts): on the twin's clock at its rate.
                # A block run part of the mission has its age in running time: on the mission's clock over its
                # share.
                by = {**{k: v for k, v in duties.items()}, **rates}
                start_state = {nid: ({**st, "age": float(st["age"]) / by[nid]}
                                     if nid in by and nid not in combined and st.get("age") is not None else st)
                               for nid, st in start_state.items()}
            fails = expected_failures(twin, resolve_model, total, start_state, simulate)
            _share_from_chance(fails, chance.get("reliability"))
            if fails.get("expected") is not None:
                notes += counted_notes + share_notes
                standby_names = [(n.get("data") or {}).get("label") or n.get("id")
                                 for n in merged.get("nodes") or [] if n.get("type") == "standby"]
                if standby_names:
                    notes.append(STANDBY_UNITS_NOTE.format(names=", ".join(standby_names[:6])))
                if past:
                    notes.append(PAST_FAILURES_NOTE)
                if share_notes and PHASE_SYSTEM_NOTE in share_notes:
                    fails["system"] = None  # the twin's structure isn't each phase's
    clock = clock_for(m, position_id, setup)
    kind = rbd_missions.clock_of(setup)
    # Operating time needs no calendar: its dates are given only where it has a start date.
    span = calendar_span(total, unit, clock, setup["start"], today or date.today().isoformat()) \
        if kind == "calendar" or setup.get("start", "now") != "now" else None
    if span is not None and not (setup.get("calendar") or {}).get("linked"):
        span["clock"]["text"] = clock.plan  # "its own duty: 8 h a day, 5 days a week"
    words = clock_words(kind, total, unit, setup.get("label"), setup, clock, mission_start(setup, today))
    return {
        "mission": {"id": mission["id"], "name": mission["name"]},
        "unit": unit, "length": total, "phases": len(got["phases"]),
        "setup": {**setup, "clock": kind, **({"no_ages": True} if no_ages else {})}, "calendar": span,
        "clock": words,
        # The one number, with its clock and length, for anything that later counts missions (a year of
        # sorties' expected aborts): the chance of completing a mission this long on this clock.
        "summary": {"chance": chance.get("reliability"), "clock": kind, "length": total, "unit": unit,
                    "label": words["label"], "calendar_length": words.get("calendar_length")},
        "chance": {"value": chance.get("reliability"), "lower_bound": bound, "bound_note": bound_note,
                   "method": chance.get("method"), "start": chance.get("start"),
                   # Each standby block's start chance as counted (100% where none is set).
                   "standby_starts": chance.get("standby_starts") or []},
        "failures": fails,
        "plan": plan_of(m, position_id, graph) if position_id else [],
        "assumed": [*notes, *_chance_notes(chance), PLAN_NOTE],
        # Each block's age as today and where it came from, or why it starts new.
        "start_ages": start_ages,
        "series_warning": chance.get("series_warning"),
        # How each block's changing covariate is applied, and what is held: said on the cards (#939).
        "covariate_schedules": chance.get("covariate_schedules") or [],
    }
