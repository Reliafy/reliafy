"""Is a model fitted from maintenance records still fitted on today's records?

A fit (a class's pooled model, or a position's own) keeps what it was fitted on:
the failures and suspensions it counted and, from Dec 2026, ``records``, a short
fingerprint of the life records themselves. A model is out of date whenever those
differ from the records now: more failures, fewer (a record corrected or deleted),
a different number of suspensions, or the same counts with changed dates. It's
never refitted for the user (models are never changed behind their back): reads
say it's out of date and what it was fitted on, beside every number it feeds.

The fingerprint takes each record as the fit used it (a life above 0): its dates,
its censoring and, once it has ended, its life. An item still fitted counts by when
it was fitted only, since its age grows every day without its record changing.
Fits made before the fingerprint compare by their counts alone.
"""
from __future__ import annotations

import hashlib
import json


def lived(rows: list[dict]) -> list[dict]:
    """The rows a fit counts: a life above 0 (a range's longest end above 0)."""
    return [r for r in rows if ((r.get("xr") if r.get("c") == 2 else r.get("x")) or 0) > 0]


def _fact(r: dict) -> list:
    running = r.get("status") == "still fitted" and r.get("c") == 1
    if running:
        return [str(r.get("from") or ""), "", 1]
    return [str(r.get("from") or ""), str(r.get("to") or r.get("failed_on") or ""), r.get("c"),
            r.get("x"), r.get("xl"), r.get("xr")]


def records_key(rows: list[dict]) -> str:
    """A short fingerprint of the life records a fit counts (see the module docstring)."""
    facts = sorted(json.dumps(_fact(r), default=str) for r in lived(rows))
    return hashlib.sha1("\n".join(facts).encode()).hexdigest()[:16]


def counts(rows: list[dict]) -> tuple[int, int]:
    """(failures, suspensions) as a fit counts them."""
    use = lived(rows)
    failures = sum(1 for r in use if r.get("c") != 1)
    return failures, len(use) - failures


def _n(v: int, word: str) -> str:
    return f"{v} {word}{'' if v == 1 else 's'}"


def change(then: dict | None, rows: list[dict]) -> dict | None:
    """How today's records differ from those a model was fitted on (``then``: the fit's
    {failures, suspensions, records?}), or None when they're the same (or the fit didn't
    keep its counts). {failures: [then, now], suspensions: [then, now], dates_changed,
    text}: the text is labelled facts ("Fitted on 8 failures, 5 suspensions; records now
    5 failures, 4 suspensions")."""
    then = then or {}
    if then.get("failures") is None:
        return None
    f_then = int(then["failures"])
    s_then = None if then.get("suspensions") is None else int(then["suspensions"])
    f_now, s_now = counts(rows)
    differ = f_now != f_then or (s_then is not None and s_now != s_then)
    dates = not differ and bool(then.get("records")) and then["records"] != records_key(rows)
    if not differ and not dates:
        return None
    was = _n(f_then, "failure") + ("" if s_then is None else f", {_n(s_then, 'suspension')}")
    now = _n(f_now, "failure") + ("" if s_then is None else f", {_n(s_now, 'suspension')}")
    text = (f"Fitted on {was}; records now {now}" if differ
            else f"Fitted on {was}; the records' dates have changed since")
    return {"failures": [f_then, f_now], "suspensions": [s_then, s_now], "dates_changed": dates, "text": text}
