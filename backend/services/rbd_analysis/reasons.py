"""RePyability's reasons in the user's words: without the Python calls, and with block labels
in place of node ids.
"""

from __future__ import annotations

import re

from backend.method_labels import generic_engine_fields, hide_engine_names


# RePyability's reasons end with the Python call that would simulate the
# system ("… Simulate the system with availability() or cost().") — calls a
# Reliafy user can't make (#186) — and count a crew's jobs as "components"
# (each unit of a standby group is one). Relayed without the call, and
# naming what the count is.
# Matched from the literal "with", then widened by hand over the whitespace
# (and one comma) before it, so the time taken grows only with the text's length.
_PY_CALL = re.compile(r"with\s+availability\((?:demand=\.\.\.)?\)(?:\s+or\s+cost\(\))?")
# What followed the call, still agreeing with it ("by simulation, with
# availability() or cost(), which take any"): one simulation takes it.
_WHICH_TAKE = re.compile(r"\bsimulation, which take\b")
# Matched from the literal text; the crew count before it is read by hand.
_CREW_JOBS = re.compile(r" repair crew\(s\) for (\d+) components\b")
# The size of the crews' chain, written out: up to sixty figures. That there are too many is what matters.
_STATES = re.compile(r"here it has [\d,]+ states, more than the ([\d,]+) it is solved for")


def plain_reason(text):
    """A RePyability reason in Reliafy's words (see ``_PY_CALL``), naming no
    simulation engine (:func:`hide_engine_names`); anything but a string is
    returned as is. Idempotent, so saved results can be cleaned again."""
    if not isinstance(text, str):
        return text
    text = hide_engine_names(_WHICH_TAKE.sub("simulation, which takes", _drop_py_calls(text)))
    return _STATES.sub(r"here it has more than the \1 states it can be solved for", _crew_jobs(text))


def _drop_py_calls(text: str) -> str:
    """``text`` without RePyability's ", with availability() or cost()" (the
    whitespace before "with" is required; a comma before that goes too)."""
    out, pos = [], 0
    for m in _PY_CALL.finditer(text):
        start = m.start()
        while start > pos and text[start - 1].isspace():
            start -= 1
        if start == m.start():
            continue
        if start > pos and text[start - 1] == ",":
            start -= 1
        out.append(text[pos:start])
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _crew_jobs(text: str) -> str:
    """"N repair crew(s) for M components" as "N repair crews for M repair jobs
    (each unit of a standby group is one)"."""
    out, pos = [], 0
    for m in _CREW_JOBS.finditer(text):
        start = m.start()
        while start > pos and text[start - 1].isdecimal():
            start -= 1
        if start == m.start():
            continue
        crews = text[start:m.start()]
        out.append(text[pos:start])
        out.append(f"{crews} repair crew{'s' if crews != '1' else ''} for "
                   f"{m.group(1)} repair jobs (each unit of a standby group is one)")
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def plain_reasons(payload: dict) -> dict:
    """An availability payload with RePyability's reasons in Reliafy's words
    (:func:`plain_reason`) and no simulation engine named
    (:func:`generic_engine_fields`), also those of a result saved before
    (#186)."""
    if not isinstance(payload, dict):
        return payload
    out = generic_engine_fields(payload)
    for key in ("long_run_method", "safety"):
        if isinstance(out.get(key), dict):
            out[key] = {k: plain_reason(v) if k in ("reason", "note") else v for k, v in out[key].items()}
    exact = out.get("exact")
    if isinstance(exact, dict):
        exact = {**exact, "message": plain_reason(exact.get("message")),
                 **({"cost_note": plain_reason(exact["cost_note"])} if "cost_note" in exact else {})}
        if isinstance(exact.get("routes"), dict):
            exact["routes"] = {k: ({**r, "reason": plain_reason(r.get("reason"))} if isinstance(r, dict) else r)
                               for k, r in exact["routes"].items()}
        out["exact"] = exact
    return out


def _with_labels(text: str, labels: dict) -> str:
    """RePyability's message with the node ids it quotes replaced by the
    blocks' labels (and its Python calls left out: :func:`plain_reason`)."""
    for nid, label in sorted(labels.items(), key=lambda kv: -len(str(kv[0]))):
        text = text.replace(repr(nid), f"“{label}”")
    return plain_reason(text)
