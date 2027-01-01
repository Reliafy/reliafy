"""Software reliability growth: the faults found and the faults left.

Holds the note for an S-shaped model fitted to failures that haven't started to slow, the
expected total faults, faults remaining and testing still needed for the models with a finite
number of faults, and the same figures from the other growth models fitted to the same data.
"""

from __future__ import annotations

import numpy as np

from backend import fit_state
from backend.optional import left_out
from backend.stats.recurrent.models import CI_LEVEL, FAULT_SHARE, FINITE_FAULTS, MODELS, SOFTWARE_GROWTH
from backend.units import canonical_unit
from backend.warn_capture import ignore_warnings

#: The finite-faults models that fit data whose failures aren't yet slowing:
#: an S-shaped curve rises before it levels off, so SurPyval fits it where
#: Goel-Okumoto (whose limit is a constant rate) refuses the same data.
S_SHAPED = ("yamada_delayed_s", "inflection_s")


def no_slowing_note(model_id: str, para, unit: str = "") -> dict | None:
    """A warning on an S-shaped fit to failures that don't come slower as
    time goes on: the same mean-time rule Goel-Okumoto's refusal uses (the
    failures' mean time is not earlier than a constant rate would put it over
    the same observation). The total and the faults left then come only
    from where the S-shape is assumed to level off. None when the failures
    do slow, or the rule can't be worked out (gaps in the records)."""
    if model_id not in S_SHAPED:
        return None
    try:
        from surpyval.recurrent.parametric.software_growth import limit_centroids
        from surpyval.utils.model_data import event_data

        # The histories the fit kept (a recurrent model's ``data`` is rows from SurPyval 0.31).
        split = event_data(para).split_for_nhpp_likelihood()
        if np.size(split.get("sel_to", [])) or np.size(split.get("gap_to", [])):
            return None
        seen, limit = (float(v) for v in limit_centroids(split, 1))
    except Exception:  # noqa: BLE001 - no data on the model (restored), or a shape the rule doesn't cover
        left_out("recurrent.no_slowing_note")
        return None
    if not (np.isfinite(seen) and np.isfinite(limit)) or seen < limit:
        return None
    u = f" {canonical_unit(unit).lower()}" if canonical_unit(unit) else ""
    name = MODELS[model_id]["name"]
    return {"id": "no_slowing", "text": (
        f"The failures don't come slower as time goes on: their mean time, {seen:.4g}{u}, is not earlier than "
        f"the {limit:.4g}{u} a constant rate would give over the same test (Goel-Okumoto refuses this data). "
        f"{name}'s expected total and faults left come from where its curve is assumed to level off, beyond "
        "the data. Compare it with Crow-AMSAA and a constant rate (HPP), or test for longer, until the "
        "failures slow.")}


def _cb_pair(values) -> list | None:
    a = np.asarray(values, dtype=float).ravel()
    return [float(a[0]), float(a[1])] if a.size >= 2 and np.all(np.isfinite(a[:2])) else None


def _left_and_share_time(para, t_end: float) -> tuple[float, float, float]:
    """The faults expected by ``t_end``, those left after it, and when 95% of them all are found."""
    t = np.array([float(t_end)])
    found = float(np.asarray(para.cif(t), dtype=float).ravel()[0])
    left = float(np.asarray(para.remaining_faults(t), dtype=float).ravel()[0])
    at = float(np.asarray(para.inv_cif(np.array([FAULT_SHARE * (found + left)])), dtype=float).ravel()[0])
    return found, left, at


def other_growth(model_id: str, para, t_end: float, refit) -> list[dict]:
    """The other software growth models on the same data, closest AIC first: each one's AIC less this
    model's (``delta``), its parameters, the faults it leaves at ``t_end`` and when it has 95% of them
    found. Two of them an AIC point apart can leave very different numbers of faults, so the page gives
    them beside the model's own. ``refit(id)`` fits one of them to the same data; one that can't be
    fitted, or has no best fit, is listed with ``reason``."""
    own = float(para.aic())
    rows, failed = [], []
    for other in SOFTWARE_GROWTH:
        if other == model_id:
            continue
        row = {"id": other, "name": MODELS[other]["name"]}
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                model = refit(other)
                aic = float(model.aic())
                if not np.isfinite(aic) or not fit_state.passed(model):
                    # A curve can fit better and better without end (an inflection S on failures that only slow, as
                    # its detection rate falls to 0): there's no best one, so no number of faults to give for it.
                    failed.append({**row, "reason": "no best fit on this data"})
                    continue
                row.update(aic=aic, delta=aic - own, params=[float(v) for v in np.asarray(model.params, dtype=float)])
                if other in FINITE_FAULTS:
                    _, row["remaining"], row["found_by"] = _left_and_share_time(model, t_end)
            rows.append(row)
        except Exception:  # noqa: BLE001 - one model failing never stops the fit it's shown beside
            left_out("recurrent.other_growth")
            failed.append({"id": other, "name": row["name"], "reason": "couldn't be fitted to this data"})
    return sorted(rows, key=lambda r: r["aic"]) + failed


#: The shares of all faults a page can ask the testing for: the usual one, and one either side of it.
SHARES = (0.90, FAULT_SHARE, 0.99)


def _testing_to_find(model_id: str, para, total: float, t_end: float) -> list[dict]:
    """For each of SHARES, when that share of all the faults is found: the time (``at``), how much more
    testing than ``t_end`` (``more``), and each one's 90% two-sided range from the fit's parameter draws."""
    from backend import recurrent_forecast as rf
    from backend.levels import Q_HIGH, Q_LOW

    shares = np.array(SHARES)
    out = []
    with ignore_warnings(), np.errstate(all="ignore"):
        times = np.asarray(para.inv_cif(shares * total), dtype=float).ravel()
        P = rf.param_draws(para)
        drawn = np.full((0 if P is None else P.shape[0], shares.size), np.nan)
        for d in range(drawn.shape[0]):
            try:
                m = MODELS[model_id]["fitter"].from_params(list(P[d]))
                drawn[d] = np.asarray(m.inv_cif(shares * P[d][0]), dtype=float).ravel()
            except Exception:  # noqa: BLE001 - a draw outside the support
                left_out("recurrent.growth_faults#2")
    for k, share in enumerate(SHARES):
        to = {"share": share, "at": float(times[k]) if np.isfinite(times[k]) else None, "ci": None}
        if to["at"] is not None:
            to["more"] = max(0.0, to["at"] - float(t_end))
            to["reached"] = to["at"] <= float(t_end)
            ok = drawn[np.isfinite(drawn[:, k]), k]
            if ok.size and ok.size >= 0.9 * drawn.shape[0]:
                lo, hi = np.quantile(ok, [Q_LOW, Q_HIGH])
                to["ci"] = [float(lo), float(hi)]
                # The same range as testing still to do: 0 where that share may already have been found.
                to["more_ci"] = [max(0.0, float(lo) - float(t_end)), max(0.0, float(hi) - float(t_end))]
                to["method"] = "parameter draws"
        out.append(to)
    return out


def growth_faults(model_id: str, para, n_events: int, n_systems: int, t_end: float, cis: dict) -> dict:
    """What a software reliability growth model says about the faults: the
    expected number in all (``total``, the model's ``a``) and how many of them
    are left after testing to ``t_end`` (``remaining``), each with its 90%
    two-sided interval; the share of the total found by then; and the testing
    that would find 95% of all faults (``to_share``: the time, how much more
    than ``t_end``, and the time's 90% two-sided range from the fit's
    parameter draws; ``shares``: the same for 90%, 95% and 99%). With several systems, every count is per system.

    Musa-Okumoto expects failures without limit (only ever slower), so it has
    no total or faults left: ``finite`` is False and ``reason`` says why. Its
    failure rate now and the failures expected over a stretch (Calculator)
    still apply. The bounds are Wald (delta method on the log), from
    SurPyval's ``remaining_faults_cb``; with few faults found, or little of
    the levelling off seen, the upper one is too low, as the note says."""
    out: dict = {"model": model_id, "finite": model_id in FINITE_FAULTS, "at": float(t_end),
                 "found": float(n_events) / max(n_systems, 1), "per_system": n_systems > 1,
                 "share": FAULT_SHARE, "level": CI_LEVEL}
    if not out["finite"]:
        out["reason"] = ("Musa-Okumoto expects failures to go on without limit, only ever slower, so it has no "
                         "total number of faults and none “left”. Read the failure rate now, and the "
                         "failures to expect over more testing in the Calculator. For faults left, fit "
                         "Goel-Okumoto or an S-shaped model.")
        return out
    t = np.array([float(t_end)])
    with ignore_warnings(), np.errstate(all="ignore"):
        expected_found, remaining, _ = _left_and_share_time(para, t_end)
        total = expected_found + remaining
        try:
            remaining_ci = _cb_pair(para.remaining_faults_cb(t, alpha_ci=1 - CI_LEVEL))
        except Exception:  # noqa: BLE001 - no likelihood (restored without data): no interval
            left_out("recurrent.growth_faults")
            remaining_ci = None
    # The expected total can't be fewer than the faults already found: a Wald
    # interval on ``a`` (symmetric on the log) can reach below them, so its
    # lower end is raised to the number found (SWR-J08: 39.8 with 40 found).
    total_ci = cis.get("a")
    if total_ci is not None:
        found = out["found"]
        total_ci = [max(float(total_ci[0]), found), max(float(total_ci[1]), found)]
        out["total_floor"] = found
    out.update({
        "total": total, "total_ci": total_ci,
        "remaining": remaining, "remaining_ci": remaining_ci,
        "expected_found": expected_found,
        "share_found": expected_found / total if total > 0 else None,
    })
    out["shares"] = _testing_to_find(model_id, para, total, t_end)
    out["to_share"] = next(to for to in out["shares"] if to["share"] == FAULT_SHARE)
    out["note"] = ("Wald bounds (delta method on the log, from the fit). With few faults found, or little of the "
                   "levelling off seen yet, the upper bound on the faults left is too low.")
    return out
