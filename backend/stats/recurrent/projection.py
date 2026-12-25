"""Reliability growth projection (the AMSAA-Crow projection model).

From failures tagged with a failure mode and a fix category, holds the inputs, the settings
(fix effectiveness per mode), and the projected failure rate and MTBF after the delayed fixes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from surpyval.recurrent import CrowAMSAA

from backend.fitting import FitError, _json_safe
from backend.stats.recurrent.data import censor_flags, one_stream
from backend.stats.recurrent.intensity import _positive
from backend.stats.recurrent.models import MODELS
from backend.units import canonical_unit
from backend.warn_capture import ignore_warnings

# ---------------------------------------------------------------------------
# Reliability growth projection (AMSAA-Crow / Crow extended; #232)
# ---------------------------------------------------------------------------
#
# SurPyval 0.23's ``CrowAMSAA.projection``: the MTBF once the fixes found in
# a growth test are put in. Each failure carries a failure-mode label; BD
# modes (keys of ``fef``) are fixed after the test with a fix-effectiveness
# factor, BC modes (``bc``) were fixed during it, every other mode is an A
# mode (not fixed). Exact, closed form, fast: no simulation, no job.
DEFAULT_FEF = 0.7  # MIL-HDBK-189C's typical fix effectiveness
_MAX_MODES = 500


def _mode_label(value) -> str | None:
    """A failure-mode cell as a label: trimmed text, or None when blank."""
    if value is None:
        return None
    if isinstance(value, float):
        if not np.isfinite(value):
            return None
        if value.is_integer():
            value = int(value)  # a numeric mode column reads "3", not "3.0"
    label = str(value).strip()
    return label or None


def projection_inputs(df: pd.DataFrame, mapping: dict, test_end=None) -> dict:
    """``{x, i, c, modes}`` for :meth:`CrowAMSAA.projection` from the event
    data: one row per failure (``n`` expanded), plus each system's
    end-of-test row (``c = 1``). The end of the test comes from the data's
    own ``c = 1`` rows, else its observation window (``tr``), else
    ``test_end`` — the time every system's test stopped."""
    df, mapping = one_stream(df, mapping)
    for key in ("i", "x", "mode"):
        col = mapping.get(key)
        if not col:
            raise FitError("Map the failure-mode column to project growth." if key == "mode"
                           else f"Column mapping is missing '{key}'.")
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    keep = x.notna() & df[mapping["i"]].notna()
    if not keep.any():
        raise FitError("No usable rows: event time must be numeric.")
    x = x[keep].to_numpy(dtype=float)
    i = df[mapping["i"]][keep].astype(str).to_numpy()
    modes = [_mode_label(v) for v in df[mapping["mode"]][keep].tolist()]

    def _numeric(key, fill):
        col = mapping.get(key)
        if not col or col not in df.columns:
            return None
        return np.nan_to_num(pd.to_numeric(df[col], errors="coerce")[keep].to_numpy(dtype=float), nan=fill)

    c = None
    if mapping.get("c") and mapping["c"] in df.columns:
        c = np.nan_to_num(censor_flags(df, mapping["c"], mapping)[keep].to_numpy(dtype=float), nan=0.0)
    c = np.zeros(x.size, dtype=int) if c is None else c.astype(int)
    if np.any((c != 0) & (c != 1)):
        raise FitError("A growth projection takes failures (c = 0) and each system's end of test (c = 1) only; "
                       "left- or interval-censored rows can't be used.")
    tl = _numeric("tl", 0.0)
    if tl is not None and np.any(tl != 0):
        raise FitError("A growth projection needs every system tested from time 0 (no delayed entry).")
    n = _numeric("n", 1.0)
    if n is not None:
        reps = np.maximum(n, 1).astype(int)
        x, i, c = np.repeat(x, reps), np.repeat(i, reps), np.repeat(c, reps)
        modes = [m for m, k in zip(modes, reps) for _ in range(k)]

    # Each system's end of test: its own c = 1 row, else its window (tr),
    # else the test_end given.
    tr = _numeric("tr", np.nan)
    if tr is None:
        tr = _numeric("t", np.nan)
    ends: dict = {}
    if tr is not None and not np.all(np.isnan(tr)):
        tr_full = np.repeat(tr, reps) if n is not None else tr
        for sys_id, t in zip(i, tr_full):
            if np.isfinite(t):
                ends[sys_id] = max(ends.get(sys_id, 0.0), float(t))
    if test_end is not None:
        test_end = _positive(test_end, "The end of the test")
    # Each system's own end: its c = 1 row, else its window, else the test end.
    for sys_id, t in zip(i[c == 1], x[c == 1]):
        ends[sys_id] = max(ends.get(sys_id, 0.0), float(t))
    systems = list(dict.fromkeys(i.tolist()))
    for sys_id in systems:
        if sys_id not in ends and test_end is not None:
            ends[sys_id] = test_end
    cut = None
    known = [ends[s] for s in systems if s in ends]
    if len(known) == len(systems) and known and (len(set(known)) > 1 or (test_end is not None
                                                                          and set(known) != {test_end})):
        # Staggered ends (a field trial): a growth projection needs every
        # system on test over the same (0, T]. Cut each at a common T — the
        # one typed, else the earliest end — leaving out later failures and
        # any system whose record stops before T, and say so.
        T = test_end if test_end is not None else min(known)
        keep_sys = {s for s in systems if ends[s] >= T}
        if not keep_sys:
            raise FitError(f"No system's record reaches {T:g}: choose an end of test no later than "
                           f"{max(known):g}.")
        events = (c == 0) & np.isin(i, list(keep_sys))
        dropped = int(((c == 0) & np.isin(i, list(keep_sys)) & (x > T)).sum())
        events &= x <= T
        excluded = sorted(set(systems) - keep_sys)
        lost = int(((c == 0) & np.isin(i, excluded)).sum())
        x, i = x[events], i[events]
        modes = [m for m, e in zip(modes, events) if e]
        order = [s for s in systems if s in keep_sys]
        x = np.concatenate([x, np.full(len(order), T)])
        i = np.concatenate([i, np.asarray(order, dtype=i.dtype if i.size else object)])
        c = np.concatenate([np.zeros(int(events.sum()), dtype=int), np.ones(len(order), dtype=int)])
        modes = modes + [None] * len(order)
        cut = {"T": float(T), "chosen": test_end is not None, "dropped_failures": dropped,
               "excluded_systems": excluded, "excluded_failures": lost, "systems": len(order)}
    else:
        closed = set(i[c == 1].tolist())
        extra = []
        for sys_id in systems:
            if sys_id in closed:
                continue
            end = ends.get(sys_id, test_end)
            if end is not None:
                extra.append((end, sys_id))
        if extra:
            x = np.concatenate([x, [e for e, _ in extra]])
            i = np.concatenate([i, [s for _, s in extra]])
            c = np.concatenate([c, np.ones(len(extra), dtype=int)])
            modes = modes + [None] * len(extra)
    if len(set(m for m, cc in zip(modes, c) if cc == 0 and m is not None)) > _MAX_MODES:
        raise FitError(f"More than {_MAX_MODES} distinct failure modes; group them first.")
    return {"x": x, "i": i, "c": c, "modes": modes, "cut": cut}


def failure_modes(df: pd.DataFrame, mapping: dict) -> list[dict]:
    """``[{label, failures, first}]``: each failure mode in the data, its
    number of failures and its first occurrence, most failures first.
    Failures with no label are counted under ``label: None``."""
    ins = projection_inputs(df, mapping)
    events = ins["c"] == 0
    rows: dict = {}
    for t, m in zip(ins["x"][events], np.asarray(ins["modes"], dtype=object)[events]):
        row = rows.setdefault(m, {"label": m, "failures": 0, "first": float(t)})
        row["failures"] += 1
        row["first"] = min(row["first"], float(t))
    return _json_safe(sorted(rows.values(), key=lambda r: (-r["failures"], r["first"])))


def clean_projection_settings(fef, bc=None) -> tuple[dict, list]:
    """``(fef, bc)`` validated: ``fef`` a {mode: factor in [0, 1]} dict,
    ``bc`` a list of mode labels, no mode in both."""
    if fef is None:
        fef = {}
    if not isinstance(fef, dict):
        raise FitError("fef must map each BD mode to its fix-effectiveness factor, e.g. {\"seal\": 0.7}.")
    clean_fef = {}
    for label, value in fef.items():
        key = _mode_label(label)
        if key is None:
            raise FitError("A BD mode needs a label.")
        try:
            d = float(value)
        except (TypeError, ValueError):
            raise FitError(f"Mode “{key}”: the fix-effectiveness factor must be a number from 0 to 1.")
        if not (np.isfinite(d) and 0.0 <= d <= 1.0):
            raise FitError(f"Mode “{key}”: the fix-effectiveness factor must be from 0 to 1 (got {value}).")
        clean_fef[key] = d
    if bc is None:
        bc = []
    if isinstance(bc, str) or not isinstance(bc, (list, tuple)):
        raise FitError("bc must be a list of the modes fixed during the test.")
    clean_bc = list(dict.fromkeys(k for k in (_mode_label(b) for b in bc) if k is not None))
    both = sorted(set(clean_fef) & set(clean_bc))
    if both:
        raise FitError(f"A mode is either fixed during the test (BC) or after it (BD), not both: {', '.join(both)}.")
    return clean_fef, clean_bc


_SHORT_NAMES = {"crow_amsaa": "Crow-AMSAA", "duane": "Duane", "hpp": "HPP", "cox_lewis": "Cox-Lewis"}


def projection_basis(saved_model: str | None = None) -> dict:
    """What a growth projection was computed with (#232). The projection is
    always a Crow-AMSAA fit to the event data; when it comes from a saved
    model of another kind (Duane, HPP) it says so, plainly:
    ``{projected_with, saved_model, basis_note}``."""
    out = {"projected_with": "crow_amsaa", "saved_model": saved_model or None, "basis_note": None}
    if saved_model and saved_model != "crow_amsaa":
        name = _SHORT_NAMES.get(saved_model) or MODELS.get(saved_model, {}).get("name") or str(saved_model)
        out["basis_note"] = f"Projected with a Crow-AMSAA fit to the same data (your saved model is {name})."
    return out


def growth_projection(df: pd.DataFrame, mapping: dict, fef, bc=None, test_end=None, unit: str = "",
                      saved_model: str | None = None) -> dict:
    """The AMSAA-Crow growth projection of a test's event data: the
    demonstrated, projected and growth-potential intensity and MTBF (of one
    system), each failure mode's share, and h(T). ``saved_model`` is the
    kind of the saved model the data came from, if any: a projection from a
    Duane or HPP model is still a Crow-AMSAA fit, and says so."""
    fef, bc = clean_projection_settings(fef, bc)
    ins = projection_inputs(df, mapping, test_end=test_end)
    return {**projection_payload(ins, fef, bc, unit=unit, test_end=test_end), **projection_basis(saved_model)}


def projection_payload(ins: dict, fef: dict, bc: list, unit: str = "", test_end=None) -> dict:
    """:func:`growth_projection` from ready inputs ``{x, i, c, modes}``."""
    events = np.asarray(ins["c"]) == 0
    missing = int(sum(1 for m, e in zip(ins["modes"], events) if e and m is None))
    if missing:
        raise FitError(f"{missing} failure{'s have' if missing != 1 else ' has'} no failure mode. Every failure "
                       "needs one to project growth.")
    seen = set(m for m, e in zip(ins["modes"], events) if e)
    unknown = sorted((set(fef) | set(bc)) - seen)
    if unknown:
        raise FitError(f"No failures of {', '.join(map(repr, unknown))} in the data: only modes seen in the test "
                       "can be classified.")
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            gp = CrowAMSAA.projection(ins["x"], np.asarray(ins["modes"], dtype=object), fef,
                                      i=ins["i"], c=ins["c"], bc=bc or None)
    except ValueError as exc:
        msg = str(exc)
        if "time-terminated" in msg:
            msg = ("A growth projection needs a time-terminated test: every system run from 0 to an end of test. "
                   "Map each system's End of record column or type the end of the test.")
        raise FitError(msg) from exc

    total = gp.systems * gp.T
    kind_of = {m: ("BD" if m in fef else "BC" if m in bc else "A") for m in seen}
    counts: dict = {}
    first: dict = {}
    for t, m in zip(np.asarray(ins["x"])[events], np.asarray(ins["modes"], dtype=object)[events]):
        counts[m] = counts.get(m, 0) + 1
        first[m] = min(first.get(m, np.inf), float(t))
    table = gp.modes
    modes = []
    for m in seen:
        row = {"label": m, "kind": kind_of[m], "failures": counts[m], "first": first[m],
               "intensity": counts[m] / total}
        if m in fef:
            row["fef"] = float(table.loc[m, "fef"])
            row["projected"] = float(table.loc[m, "projected"])
            row["removed"] = row["intensity"] - row["projected"]
        modes.append(row)
    modes.sort(key=lambda r: (-r["failures"], r["first"], str(r["label"])))

    bd_total = float(table["intensity"].sum()) if len(table) else 0.0
    unseen = gp.projected_intensity - gp.growth_potential_intensity
    bd_residual = float(table["projected"].sum()) if len(table) else 0.0
    unfixed = gp.demonstrated_intensity - bd_total
    projected_i, potential_i, limit = gp.projected_intensity, gp.growth_potential_intensity, None
    if unfixed < 0:
        # TQE-J09: with strong growth during the test, Crow-AMSAA's intensity at T can be below
        # the BD modes' own average rate, and the A and BC term (their difference) comes out
        # negative: the extended model doesn't hold for this data, and subtracting it would
        # inflate the projected MTBF past what the BD fixes allow. Taken as 0, the projected
        # MTBF and the growth potential are the most the model allows: upper limits.
        limit = {"unfixed": unfixed, "demonstrated_intensity": gp.demonstrated_intensity, "bd_intensity": bd_total,
                 "text": (f"The A and BC term came out negative ({unfixed:.3g}): the Crow-AMSAA intensity at T "
                          f"({gp.demonstrated_intensity:.3g}) is below the BD modes' own average rate "
                          f"({bd_total:.3g}), so the extended model's assumptions don't hold for this data. "
                          "It is taken as 0, so the projected MTBF and the growth potential are upper limits.")}
        unfixed = 0.0
        potential_i = bd_residual
        projected_i = bd_residual + unseen

    def _mtbf(rate: float):
        return 1.0 / rate if rate > 0 else None

    return _json_safe({
        "T": gp.T,
        "systems": gp.systems,
        "total_time": total,
        "unit": canonical_unit(unit),
        "failures": dict(gp.failures),
        "n_bd_modes": int(len(table)),
        "demonstrated": {"intensity": gp.demonstrated_intensity, "mtbf": gp.demonstrated_mtbf},
        "projected": ({"intensity": gp.projected_intensity, "mtbf": gp.projected_mtbf} if limit is None
                      else {"intensity": projected_i, "mtbf": _mtbf(projected_i), "at_most": True}),
        "growth_potential": ({"intensity": gp.growth_potential_intensity, "mtbf": gp.growth_potential_mtbf}
                             if limit is None
                             else {"intensity": potential_i, "mtbf": _mtbf(potential_i), "at_most": True}),
        "limit": limit,
        "demonstrated_basis": "crow_amsaa" if gp.failures.get("BC") else "average",
        "mean_fef": gp.mean_fef,
        "beta_bd": gp.beta,
        "new_mode_intensity": gp.new_mode_intensity,
        # The projected intensity's parts: what isn't fixed (A and BC modes, as
        # demonstrated), what the BD fixes leave, and the new BD modes still
        # expected (mean FEF × h(T)).
        "components": {
            "unfixed": unfixed,
            "bd_residual": bd_residual,
            "unseen_bd": unseen,
        },
        "modes": modes,
        "fef": fef,
        "bc": bc,
        "test_end": float(test_end) if test_end is not None else None,
        "common_end": _cut_words(ins.get("cut"), unit),
        "model": {"alpha": float(gp.model.params[0]), "beta": float(gp.model.params[1])},
    })


def _cut_words(cut: dict | None, unit: str = "") -> dict | None:
    """The common end of test a staggered trial was cut to, in words."""
    if not cut:
        return None
    u = f" {canonical_unit(unit).lower()}" if unit else ""
    how = "the end of test you gave" if cut["chosen"] else "the earliest end of record"
    text = f"Every system is taken to {cut['T']:,.6g}{u}, {how}, so all were on test for the same time"
    parts = []
    if cut["dropped_failures"]:
        k = cut["dropped_failures"]
        parts.append(f"{k} later failure{'s' if k != 1 else ''} left out")
    if cut["excluded_systems"]:
        k = len(cut["excluded_systems"])
        parts.append(f"{k} system{'s' if k != 1 else ''} whose record stops earlier left out "
                     f"({cut['excluded_failures']} failures)")
    text += (": " + "; ".join(parts) + "." if parts else ".")
    if not cut["chosen"]:
        text += " Type an end of test to choose another."
    return {**cut, "text": text}
