"""Software reliability on the Repairable page, beyond the Poisson processes
of :mod:`backend.recurrent`:

- **fault-count models**: Jelinski-Moranda (a whole number of faults, each
  found at the same rate) and Littlewood-Verrall (each fix may leave the
  rate better or worse), fitted to one test campaign's failure times;
- **the best release time** given costs (Okumoto and Goel 1980), on a
  fitted software growth Poisson process, with its 90% two-sided bounds;
- **the prediction check** (Abdel-Ghaly, Chan and Littlewood 1986): how
  well each software model would have predicted each next failure, had it
  been used all along: the prequential likelihood, the u-plot and the
  y-plot, in numbers.

Every statistic comes from SurPyval; this module only prepares the inputs
and labels the numbers.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend.fitting import FitError, _json_safe, surpyval_unit
from backend.units import canonical_unit
from backend.warn_capture import ignore_warnings
from surpyval.recurrent import (
    CrowAMSAA,
    GoelOkumoto,
    HPP,
    InflectionS,
    JelinskiMoranda,
    LittlewoodVerrall,
    MusaOkumoto,
    NonParametricCounting,
    YamadaDelayedS,
    compare_predictions,
)
from backend.optional import left_out

CI_LEVEL = 0.90  # every interval two-sided (backend.levels)

# ---------------------------------------------------------------------------
# Fault-count models
# ---------------------------------------------------------------------------

FAULT_COUNT = {
    "jelinski_moranda": {"name": "Jelinski-Moranda (fault count)", "short": "Jelinski-Moranda",
                         "fitter": JelinskiMoranda},
    "littlewood_verrall": {"name": "Littlewood-Verrall", "short": "Littlewood-Verrall",
                           "fitter": LittlewoodVerrall},
}
#: The share of all faults the "testing to find most of them" answer is for (as backend.recurrent's).
FAULT_SHARE = 0.95


def _one_campaign(inputs: dict, model_id: str) -> tuple[np.ndarray, np.ndarray]:
    """``(x, c)`` for a fault-count fit: one system's failure times and, when
    its record runs on past the last failure, one end-of-test row (c = 1)."""
    from backend.recurrent_models import observed

    name = FAULT_COUNT[model_id]["short"]
    data = observed(inputs)[0]
    x = np.asarray(data["x"], dtype=float)
    if x.ndim != 1:
        raise FitError(f"{name} needs each failure's time, not counts at inspections: fit Goel-Okumoto or "
                       "another minimal-repair model to counts.")
    systems = list(dict.fromkeys(np.asarray(data["i"]).tolist()))
    if len(systems) > 1:
        raise FitError(f"{name} takes one test campaign: one stream of failures. This data has {len(systems)} "
                       "systems: pick one under Which systems › Only some, or fit Goel-Okumoto, which takes "
                       "several.")
    c = np.asarray(data.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    n = np.asarray(data.get("n", np.ones(x.size, dtype=int)), dtype=int)
    if np.any(n[c == 0] > 1):
        raise FitError(f"{name} takes each failure on its own row: this data has rows that count more than one "
                       "failure (n). Give each failure its own row, or fit Goel-Okumoto, which takes counts.")
    fails = np.sort(x[c == 0])
    if fails.size < 2:
        raise FitError(f"{name} needs at least two failures.")
    ends = x[c == 1]
    end = float(np.max(ends)) if ends.size else float(fails[-1])
    if end > fails[-1]:
        return np.r_[fails, end], np.r_[np.zeros(fails.size, dtype=int), 1]
    return fails, np.zeros(fails.size, dtype=int)


def _pair(values) -> list | None:
    """A two-sided interval as a list; an infinite upper end is kept as None
    (no upper limit), any other non-finite pair gives None."""
    a = np.asarray(values, dtype=float).ravel()
    if a.size < 2 or not np.isfinite(a[0]):
        return None
    return [float(a[0]), float(a[1]) if np.isfinite(a[1]) else None]


def fit_fault_count(df: pd.DataFrame, mapping: dict, model_id: str, unit: str = "") -> tuple[dict, object]:
    """Fit Jelinski-Moranda or Littlewood-Verrall to one stream of failures:
    ``(payload, live)``. The payload is a repairable result of the minimal-
    repair kind (``family`` nhpp, ``fault_count`` True): the parameters with
    their 90% two-sided intervals, the failure rate and the mean time to the
    next failure now, the faults (Jelinski-Moranda), the observed MCF and the
    fitted one (Jelinski-Moranda's expected failures)."""
    from backend import recurrent as rec
    from backend.recurrent_models import _observed, plain_error

    if model_id not in FAULT_COUNT:
        raise FitError(f"Unknown model '{model_id}'.")
    inputs = rec.build_inputs(df, mapping)
    x, c = _one_campaign(inputs, model_id)
    u = surpyval_unit(unit)
    fitter = FAULT_COUNT[model_id]["fitter"]
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            live = fitter.fit(x, c=c, unit=u)
            np_model = NonParametricCounting.fit(x, c=c, i=np.ones(x.size), unit=u)
    except ValueError as exc:
        text = str(exc)
        if model_id == "jelinski_moranda" and "growth" in text:
            raise FitError("The data show no reliability growth for Jelinski-Moranda to fit: the failures don't "
                           "come slower as testing goes on, so the number of faults has no estimate. Fit "
                           "Crow-AMSAA or a constant rate (HPP) instead, or test for longer.") from None
        if model_id == "littlewood_verrall" and "no more scattered" in text:
            raise FitError("Littlewood-Verrall can't be fitted to this data: the times between failures are no "
                           "more scattered than a steadily changing rate gives, so its uncertainty about each "
                           "rate (alpha) has no estimate. Fit Musa-Okumoto, Goel-Okumoto or Jelinski-Moranda "
                           "instead.") from None
        raise FitError(plain_error(exc)) from None
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(plain_error(exc)) from exc

    n_fail = int(np.sum(c == 0))
    t_end = float(np.max(x))
    names = list(live.parameter_names)
    params = [float(v) for v in np.asarray(live.params, dtype=float)]
    cis = {}
    for name in names:
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                ci = _pair(live.param_cb(name, alpha_ci=1 - CI_LEVEL))
        except Exception:  # noqa: BLE001 - no interval
            left_out("recurrent_software.fit_fault_count")
            ci = None
        if ci:
            cis[name] = ci
    with ignore_warnings(), np.errstate(all="ignore"):
        rate = float(live.current_rate())
        mtbf = float(live.mtbf())
    obs = _observed(np_model)
    grid = np.linspace(0.0, t_end, 200)
    fitted = {"x": [], "mcf": []}
    if model_id == "jelinski_moranda":
        with np.errstate(all="ignore"):
            fitted = {"x": grid.tolist(), "mcf": np.asarray(live.cif(grid), dtype=float).tolist()}

    payload = {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,
        "family": "nhpp",
        "fault_count": True,
        "unit": canonical_unit(unit),
        "n_systems": 1,
        "n_events": n_fail,
        "n_events_basis": "failures",
        "model": {"id": model_id, "name": FAULT_COUNT[model_id]["name"]},
        "fit_method": fault_count_method(model_id),
        "params": [{"name": n, "value": v, **({"ci": cis[n]} if n in cis else {})} for n, v in zip(names, params)],
        "beta": None, "beta_ci": None, "growth": None, "growth_basis": None,
        "end_of_observation": t_end,
        "rocof": rate,
        "mtbf": mtbf if np.isfinite(mtbf) else None,
        "rocof_ci": None, "mtbf_ci": None, "demonstrated_mtbf": None,
        "bounds_method": "lr" if model_id == "jelinski_moranda" else None,
        "mcf": {"observed": obs, "fitted": fitted},
        "trend": None, "trend_tests": _trend_tests(x, c, u),
        "gof": rec._gof(live),
        "gof_test": None,
        "system_residuals": None,
    }
    payload["trend"] = next((t for t in payload["trend_tests"] if t["id"] == "laplace"), None)
    if model_id == "jelinski_moranda":
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                payload["rocof_ci"] = _pair(live.current_rate_cb(alpha_ci=1 - CI_LEVEL))
                payload["mtbf_ci"] = _pair(live.mtbf_cb(alpha_ci=1 - CI_LEVEL))
        except Exception:  # noqa: BLE001 - no interval
            left_out("recurrent_software.fit_fault_count#2")
            pass
        payload["faults"] = jm_faults(live, n_fail, t_end, cis)
    else:
        payload["faults"] = {
            "model": model_id, "finite": False, "at": t_end, "found": float(n_fail), "per_system": False,
            "share": FAULT_SHARE, "level": CI_LEVEL,
            "reason": ("Littlewood-Verrall doesn't assume a fixed number of faults (a fix can leave the software "
                       "better or worse), so it has no total number of faults and none “left”. Read the failure "
                       "rate now and the mean time to the next failure."),
        }
        payload["next_failure_median"] = _lv_median(live)
    return _json_safe(payload), live


def fault_count_method(model_id: str) -> dict:
    if model_id == "jelinski_moranda":
        text = ("Jelinski-Moranda, fitted by maximum likelihood over the whole numbers of faults: each fault "
                "causes failures at the same rate until it is found and fixed. Intervals are likelihood-ratio "
                "bounds; an upper bound of no limit says the data don't rule out any number of faults.")
    else:
        text = ("Littlewood-Verrall (linear ψ), fitted by maximum likelihood to the times between failures: "
                "each time is exponential with a rate that is itself uncertain (gamma), falling on average. "
                "Intervals are Wald bounds from the fit.")
    return {"id": "mle", "label": "Maximum likelihood", "text": text}


def _trend_tests(x: np.ndarray, c: np.ndarray, unit) -> list:
    """The Laplace and MIL-HDBK-189C trend tests of the campaign (null: a
    constant rate), as on every other repairable fit."""
    from backend import recurrent as rec

    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            hpp = HPP.fit(x, c=c, i=np.ones(x.size), unit=unit)
    except Exception:  # noqa: BLE001 - too few failures
        left_out("recurrent_software._trend_tests")
        return []
    return rec.trend_tests(hpp)


def jm_faults(live, n_fail: int, t_end: float, cis: dict) -> dict:
    """Jelinski-Moranda's faults: the number in all (``N``) and left
    (``N - n``), each with its 90% likelihood-ratio interval (whole numbers;
    an upper end of None is no limit), and the testing that would find 95% of
    them, ``-log(0.05) / phi``, its interval from phi's (the time depends on
    phi alone, so phi's bounds give its bounds exactly)."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            remaining_ci = _pair(live.remaining_faults_cb(alpha_ci=1 - CI_LEVEL))
    except Exception:  # noqa: BLE001 - restored without the campaign's statistics
        left_out("recurrent_software.jm_faults")
        remaining_ci = None
    total = float(live.N)
    phi = float(live.phi)
    k = -np.log(1.0 - FAULT_SHARE)
    at = k / phi if phi > 0 else None
    to = {"share": FAULT_SHARE, "at": at, "ci": None}
    if at is not None:
        at = float(at)
        to["at"] = at
        to["more"] = float(max(0.0, at - t_end))
        to["reached"] = bool(at <= t_end)
        phi_ci = cis.get("phi")
        if phi_ci and phi_ci[1] is not None and phi_ci[1] > 0:
            to["ci"] = [float(k / phi_ci[1]), float(k / phi_ci[0]) if phi_ci[0] and phi_ci[0] > 0 else None]
            to["more_ci"] = [None if v is None else max(0.0, v - t_end) for v in to["ci"]]
            to["method"] = "likelihood ratio (from phi's interval)"
    return {
        "model": "jelinski_moranda", "finite": True, "at": t_end, "found": float(n_fail), "per_system": False,
        "share": FAULT_SHARE, "level": CI_LEVEL,
        "total": total, "total_ci": cis.get("N"),
        "remaining": total - n_fail, "remaining_ci": remaining_ci,
        "expected_found": float(n_fail), "share_found": n_fail / total if total > 0 else None,
        "to_share": to,
        "note": ("Likelihood-ratio bounds. The number of faults is a whole number; an upper bound of no limit "
                 "says the data don't rule out any number of faults."),
    }


def _lv_median(live) -> float | None:
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            v = float(np.asarray(live.next_failure_qf([0.5]), dtype=float).ravel()[0])
    except Exception:  # noqa: BLE001
        left_out("recurrent_software._lv_median")
        return None
    return v if np.isfinite(v) else None


# ---------------------------------------------------------------------------
# The best release time (Okumoto and Goel 1980)
# ---------------------------------------------------------------------------

def _number(value, label: str, *, positive: bool = False, required: bool = True) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise FitError(f"Enter {label}.")
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"{label[:1].upper()}{label[1:]} must be a number.") from None
    if not np.isfinite(v) or v < 0 or (positive and v == 0):
        raise FitError(f"{label[:1].upper()}{label[1:]} must be a number {'above' if positive else 'of at least'} 0.")
    return v


def _other_releases(others, costs: tuple, kw: dict, end: float | None) -> list[dict]:
    """The release time by each of the other growth models fitted to the same data (``faults.others`` of
    the model's results): its time, testing still to do, expected cost and faults left then."""
    from backend import recurrent as rec

    c3, c1, c2 = costs
    out = []
    for o in others or []:
        if not o.get("params") or (o["id"] == "musa_okumoto" and kw.get("life") is None):
            continue
        row = {"id": o["id"], "name": o["name"], "delta": o.get("delta")}
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                m = rec.MODELS[o["id"]]["fitter"].from_params(list(o["params"]))
                plan = m.release_time(c3, c1, c2, within=0.01, **kw)
                t = float(plan["time"])
                total = float(np.asarray(m.cif(np.array([kw["life"]])), dtype=float)[0]) if kw.get("life") else float(m.params[0])
                left = max(0.0, total - float(np.asarray(m.cif(np.array([t])), dtype=float)[0]))
            row.update(time=t, more=None if end is None else max(0.0, t - end), cost=float(plan["cost"]), left=left)
        except Exception:  # noqa: BLE001 - no best release time by that model: said, never in the way
            left_out("recurrent_software._other_releases")
            row["reason"] = "no best release time"
        out.append(row)
    return out


def release_plan(model, test_cost, fix_cost, field_cost, life=None, reliability=None, mission=None,
                 data_end=None, per_week=None, others=None) -> dict:
    """The testing time at which releasing costs least, on a fitted software
    growth Poisson process (SurPyval's ``release_time``): ``fix_cost`` per
    fault found in testing, ``field_cost`` per fault found in use, ``test_cost``
    per unit of testing time; ``life`` ends the use (needed for Musa-Okumoto,
    whose failures never stop); ``reliability`` and ``mission`` a target the
    release must meet too. Its 90% two-sided interval is Wald (the delta
    method on the log of the time) from the fit's covariance. ``data_end`` is
    where the test stopped: the testing still to do is the time less that,
    in weeks too given ``per_week`` (the testing done in a week). ``others``:
    the other growth models fitted to the same data, each with its own answer."""
    from backend import recurrent as rec
    from backend import recurrent_forecast as rf

    kind = rf.nhpp_id(model)
    if kind not in rec.SOFTWARE_GROWTH:
        raise FitError("The best release time needs a software growth model (Goel-Okumoto, Yamada delayed "
                       "S-shaped, inflection S-shaped or Musa-Okumoto): their failures slow as faults are fixed, "
                       "so there is a time past which more testing doesn't pay.")
    c3 = _number(test_cost, "the cost of a unit of testing time", positive=True)
    c1 = _number(fix_cost, "the cost of fixing a fault found in testing")
    c2 = _number(field_cost, "the cost of a fault found in use", positive=True)
    if c2 <= c1:
        raise FitError("A fault found in use must cost more than one found in testing: otherwise testing never "
                       "pays and there's no best release time.")
    life_v = _number(life, "the time the software stays in use", positive=True, required=False)
    rel = _number(reliability, "the reliability target", required=False)
    mis = _number(mission, "the mission", positive=True, required=False)
    if (rel is None) != (mis is None):
        raise FitError("Give the reliability target and its mission together (the chance of running the mission "
                       "without a failure), or neither.")
    if rel is not None and not 0 < rel < 1:
        raise FitError("The reliability target is a chance between 0 and 1 (e.g. 0.95).")
    if kind == "musa_okumoto" and life_v is None:
        raise FitError("Musa-Okumoto expects failures without limit, so the cost of faults found in use needs an "
                       "end: enter how long the software stays in use (on the test's clock).")
    week = _number(per_week, "the testing done in a week", positive=True, required=False)
    kw = {"life": life_v, "reliability": rel, "mission": mis}
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            plan = model.release_time(c3, c1, c2, within=0.01, **kw)
    except ValueError as exc:
        text = str(exc)
        if "no best release" in text:
            raise FitError("This model's failure rate never falls to the level at which more testing stops "
                           "paying (the cost of a unit of testing over the extra cost of a fault found in use), "
                           "so there is no best release time.") from None
        raise FitError(text) from None
    ci, ci_reason = None, None
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            pair = np.asarray(model.release_time_cb(c3, c1, c2, alpha_ci=1 - CI_LEVEL, **kw), dtype=float).ravel()
        ci = _pair(pair)
    except Exception:  # noqa: BLE001 - built from parameters: no fit uncertainty
        left_out("recurrent_software.release_plan")
        ci_reason = "No range: this model has no fit uncertainty to carry (it was built from parameters)."
    t = float(plan["time"])
    if ci is not None and not ci[1] > 0:  # the least cost is at the start of testing: no log to take
        ci, ci_reason = None, "No range: the least-cost time is 0, the start of testing."
    end = float(data_end) if data_end is not None and np.isfinite(float(data_end)) else None
    band = [float(v) for v in plan["band"]]
    t_hi = max(v for v in (2.0 * t, band[1] * 1.3, (end or 0.0) * 1.5, 1e-9) if np.isfinite(v))
    grid = np.linspace(0.0, t_hi, 200)
    total = float(np.asarray(model.cif(np.array([life_v])), dtype=float)[0]) if life_v else float(model.params[0])

    def costs(at):
        """The faults found by each time and the expected total cost of releasing then."""
        with np.errstate(all="ignore"):
            found = np.asarray(model.cif(at), dtype=float)
            if life_v:
                found = np.minimum(found, total)
            return found, c1 * found + c2 * (total - found) + c3 * np.minimum(at, life_v or np.inf)

    def releasing(at: float) -> dict:
        """What releasing at a time means: its cost, the faults left for use and the failure rate then."""
        found, total_cost = (float(v[0]) for v in costs(np.array([at])))
        return {"time": at, "cost": total_cost, "found": found, "left": max(0.0, total - found),
                "rate": float(np.asarray(model.iif(np.array([at])), dtype=float)[0]) if at > 0 else None}

    cost = costs(grid)[1]
    now = None if end is None or not end > 0 else releasing(end)
    # What is spent by the end of the data, whenever it's released: the faults expected by then and the testing.
    spent = None if now is None else c1 * now["found"] + c3 * end
    more = None if end is None else max(0.0, t - end)
    more_ci = None if end is None or ci is None else [max(0.0, v - end) for v in ci]
    out = {
        "model": kind,
        "time": t,
        "more": more, "more_ci": more_ci,
        "weeks": None if week is None or more is None else {
            "per_week": week, "more": more / week, "ci": None if more_ci is None else [v / week for v in more_ci]},
        "others": _other_releases(others, (c3, c1, c2), kw, end),
        "reached": None if end is None else t <= end,
        "data_end": end,
        "now": now, "at_release": releasing(t), "spent": spent,
        "cost": float(plan["cost"]),
        "binding": plan["binding"],
        "cost_time": float(plan["cost_time"]),
        "least_cost": float(plan["least_cost"]),
        "reliability_time": None if plan.get("reliability_time") is None else float(plan["reliability_time"]),
        "band": band, "band_within": 0.01,
        "ci": ci, "ci_level": CI_LEVEL, "ci_method": "Wald (delta method on the log of the time)" if ci else None,
        "ci_reason": ci_reason,
        "rate_at_release": float(np.asarray(model.iif(np.array([t])), dtype=float)[0]) if t > 0 else None,
        "break_even_rate": c3 / (c2 - c1),
        "inputs": {"test_cost": c3, "fix_cost": c1, "field_cost": c2, "life": life_v, "reliability": rel,
                   "mission": mis, "per_week": week},
        "curve": {"t": grid.tolist(), "cost": cost.tolist()},
        "method": ("Okumoto and Goel (1980): the expected cost of releasing after testing to T is the cost of the "
                   "faults found in testing, plus those left to be found in use, plus the testing. It is least "
                   "where the fitted failure rate falls to the cost of a unit of testing over the extra cost of a "
                   "fault found in use."),
        "assumptions": [
            "Faults found in testing are fixed at once, and the model's trend carries on past the end of the test.",
            "Use runs on the test's clock" + (f", to {life_v:g}." if life_v else ", for ever (every fault is found in "
                                              "the end)."),
            "The costs are expected values in one currency.",
        ],
    }
    return _json_safe(out)


# ---------------------------------------------------------------------------
# The prediction check (prequential comparison)
# ---------------------------------------------------------------------------

#: The models compared, in the table's order: the software growth models and
#: Crow-AMSAA, each by the id the app knows it by.
PREDICTION_MODELS = (
    ("goel_okumoto", "Goel-Okumoto", GoelOkumoto),
    ("yamada_delayed_s", "Yamada delayed S-shaped", YamadaDelayedS),
    ("inflection_s", "Inflection S-shaped", InflectionS),
    ("musa_okumoto", "Musa-Okumoto", MusaOkumoto),
    ("jelinski_moranda", "Jelinski-Moranda", JelinskiMoranda),
    ("littlewood_verrall", "Littlewood-Verrall", LittlewoodVerrall),
    ("crow_amsaa", "Crow-AMSAA", CrowAMSAA),
)
PREDICTION_START = 10
PREDICTION_MAX_FAILURES = 300
PREDICTION_ALPHA = 0.05
PREDICTION_LEAST = 10


def prediction_failures(inputs: dict) -> np.ndarray:
    """One stream's failure times, in order, for the prediction check; a
    :class:`FitError` saying why when the data can't take it."""
    from backend.recurrent_models import observed

    data = observed(inputs)[0]
    x = np.asarray(data["x"], dtype=float)
    if x.ndim != 1:
        raise FitError("The prediction check needs each failure's time, not counts at inspections.")
    if len(set(np.asarray(data["i"]).tolist())) > 1:
        raise FitError("The prediction check follows one stream of failures: fit one system (Which systems › "
                       "Only some), or a dataset whose rows are one stream.")
    c = np.asarray(data.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    n = np.asarray(data.get("n", np.ones(x.size, dtype=int)), dtype=int)
    times = np.repeat(x[c == 0], n[c == 0])
    times = np.sort(times)
    if times.size < PREDICTION_START + 3:
        raise FitError(f"The prediction check needs at least {PREDICTION_START + 3} failures: the first prediction "
                       f"is made from {PREDICTION_START}.")
    if times.size > PREDICTION_MAX_FAILURES:
        raise FitError(f"The prediction check refits every model at every failure, so it's limited to "
                       f"{PREDICTION_MAX_FAILURES} failures; this data has {times.size}.")
    if np.any(times <= 0):
        raise FitError("The prediction check needs every failure time above 0.")
    return times


def spec_inputs(df: pd.DataFrame, spec: dict) -> dict:
    """The fit's inputs for a saved spec's data, prepared as the fit prepares
    them (one stream, the chosen systems, the typed end of test)."""
    from backend import recurrent as rec
    from backend import recurrent_systems as per

    mapping = spec.get("mapping") or {}
    if rec.is_panel(mapping):
        raise FitError("The prediction check needs each failure's time, not counts at inspections.")
    df, mapping = rec.one_stream(df, mapping)
    df, _ = per.only_systems(df, mapping, spec.get("systems"))
    df, mapping = rec.with_record_end(df, mapping, spec.get("record_end"))
    return rec.build_inputs(df, mapping)


def _scored(made: dict) -> tuple[list[str], np.ndarray]:
    """The models to score against each other, and the steps they all predicted. The one that predicted least is
    left out until at least ``PREDICTION_LEAST`` steps are shared (or half of them, on a short run): a model
    whose fit was refused throughout left no step in common, and so no score for any of them."""
    size = len(next(iter(made.values())))
    least = min(PREDICTION_LEAST, max(1, size // 2))
    names = [n for n in made if made[n].any()]
    while names:
        shared = np.logical_and.reduce([made[n] for n in names])
        if len(names) == 1 or shared.sum() >= least:
            break
        names.remove(min(reversed(names), key=lambda n: int(made[n].sum())))
    if len(names) < 2:  # nothing to compare with
        return [], np.zeros(size, dtype=bool)
    return names, shared


def prediction_check(inputs: dict) -> dict:
    """How well each software model (and Crow-AMSAA) would have predicted
    each next failure, fitted to the failures before it: SurPyval's
    ``compare_predictions``, from failure 11 on. Per model: the steps it
    predicted and those its fit was refused at (with the first reason), its
    prequential log-likelihood over the steps every model scored predicted, the
    u-plot's Kolmogorov distance (and whether it is past the 5% critical
    value, and which way the times fell) and the y-plot's. Takes about half a
    minute for 50 failures."""
    from scipy.stats import kstwo

    times = prediction_failures(inputs)
    fitters = [f for _, _, f in PREDICTION_MODELS]
    with ignore_warnings(), np.errstate(all="ignore"):
        res = compare_predictions(times, fitters, start=PREDICTION_START, alpha_ci=PREDICTION_ALPHA)
    made = {name: res.predicted(name) for name in res.names}
    scored, shared = _scored(made)
    common = int(shared.sum())
    score = {n: float(np.asarray(res.log_density[n], dtype=float)[shared].sum()) for n in scored} if common else {}
    rows = []
    for (mid, label, _), name in zip(PREDICTION_MODELS, res.names):
        k = int(made[name].sum())
        u_dist, bias, u_beyond = res.u_plot(name)
        y_dist, y_beyond = res.y_plot(name)
        y_n = max(k - 1, 0)
        refused = [s for s in res.status[name] if s != "ok"]
        rows.append({
            "id": mid, "name": label, "predicted": k, "failed": int(res.steps.size - k),
            "failed_reason": refused[0] if refused else None,
            "log_likelihood": score.get(name), "scored": name in scored,
            "u_distance": u_dist if k else None,
            "u_critical": float(kstwo.ppf(1 - PREDICTION_ALPHA, k)) if k else None,
            "u_beyond": bool(u_beyond) if k else None,
            "u_side": ("sooner" if bias == "optimistic" else "later") if k else None,
            "y_distance": y_dist if np.isfinite(y_dist) else None,
            "y_critical": float(kstwo.ppf(1 - PREDICTION_ALPHA, y_n)) if y_n >= 2 and np.isfinite(y_dist) else None,
            "y_beyond": bool(y_beyond) if np.isfinite(y_dist) else None,
        })
    known = [r for r in rows if r["log_likelihood"] is not None and np.isfinite(r["log_likelihood"])]
    top = max((r["log_likelihood"] for r in known), default=None)
    for r in rows:
        r["delta"] = (top - r["log_likelihood"]) if (top is not None and r in known) else None
    rows.sort(key=lambda r: (r["delta"] is None, r["delta"] if r["delta"] is not None else 0.0))
    return _json_safe({
        "failures": int(times.size), "start": PREDICTION_START, "steps": int(res.steps.size), "common": common,
        "n_scored": len(scored), "alpha": PREDICTION_ALPHA, "rows": rows,
        "method": (f"Each model is fitted to the first k failures and its distribution of the time to failure "
                   f"k + 1 is scored at the time that came, for k from {PREDICTION_START} on (Abdel-Ghaly, Chan "
                   "and Littlewood 1986). Prequential log-likelihood: the sum of the log predictive densities "
                   "over the steps every model scored predicted (higher is better; a difference of 0.69 is a likelihood "
                   "ratio of 2). u-plot: the Kolmogorov distance of the predictive probabilities from uniform; "
                   "“sooner” means the failures mostly came sooner than predicted. y-plot: the same for a bias "
                   "that changes over the test. Critical values at 5%; the test takes the u as independent, "
                   "which they are only roughly."),
    })
