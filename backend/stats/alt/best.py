"""Best fit: every distribution and life-stress relationship on offer fitted to the same data, scored and
ranked."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import AcceleratedLife

from backend.errors import client_message
from backend.fitting import DISTRIBUTIONS, FitError, _json_safe, no_maximum_notice, reissue_deprecations
from backend.optional import left_out
from backend.units import unit_in_text
from backend.warn_capture import collect_warnings
from backend.stats.alt.bounds import _quantiles
from backend.stats.alt.fit_model import fit
from backend.stats.alt.inputs import build_inputs
from backend.stats.alt.models import ALT_DISTRIBUTIONS, LIFE_MODELS, LIFE_MODEL_CHOICES
from backend.stats.alt.stress import _kelvin_spec, _thermal_refusal, is_thermal, to_kelvin


# The pseudo-id ("best") for either choice: fit every candidate and keep the
# lowest score, with the same table and rules as non-repairable Best fit
# (AIC unless asked, under 2 apart a tie, a flexible winner on few failures).
BEST_ID = "best"


# A thermal relationship per stress count: whether a temperature can be
# converted to kelvin for every candidate is decided as for that one.
_THERMAL_FOR = {1: "arrhenius", 2: "dual_exponential"}


def is_best(spec: dict) -> bool:
    """Whether a spec asks for Best fit (either choice "best")."""
    return BEST_ID in ((spec or {}).get("distribution_id"), (spec or {}).get("life_model_id"))


def best_candidates(distribution_id: str, life_model_id: str, n_stress: int) -> list:
    """``[(distribution_id, life_model_id)]`` Best fit tries: every offered
    distribution where it is "best" (else the one chosen) with every
    relationship taking ``n_stress`` stresses where that is "best"."""
    if distribution_id != BEST_ID and distribution_id not in ALT_DISTRIBUTIONS:
        raise FitError(f"Unknown ALT distribution '{distribution_id}'. Choose one of: "
                       f"{', '.join(ALT_DISTRIBUTIONS)}, or {BEST_ID}.")
    if life_model_id != BEST_ID and life_model_id not in LIFE_MODELS:
        raise FitError(f"Unknown life-stress model '{life_model_id}'. Choose one of: "
                       f"{', '.join(LIFE_MODEL_CHOICES)}, or {BEST_ID}.")
    dists = list(ALT_DISTRIBUTIONS) if distribution_id == BEST_ID else [distribution_id]
    if life_model_id == BEST_ID:
        lms = [k for k, v in LIFE_MODELS.items() if v["n_stress"] == n_stress]
        if not lms:
            raise FitError(f"No life-stress relationship takes {n_stress} stresses: map one or two.")
    else:
        lms = [life_model_id]
    return [(d, lm) for lm in lms for d in dists]


def best_kelvin(spec: dict, df: pd.DataFrame) -> tuple[dict, bool]:
    """Best fit's spec, ready to fit, and whether the thermal relationships
    can take part. Every candidate sees the same stresses, converted as a
    single fit converts them (:func:`with_kelvin`): a temperature in °C or
    °F is fitted in kelvin for all of them, and a temperature-named stress
    with no unit is refused with a request for it. One whose unit isn't a
    temperature (a voltage, or blank below 200) leaves the thermal
    relationships out, as their own fit would refuse it."""
    out = _kelvin_spec(spec, df)
    n = len(out.get("stress_cols") or [])
    lm = out.get("life_model_id")
    probe = _THERMAL_FOR.get(n) if lm == BEST_ID else lm
    if probe is None or not is_thermal(probe):
        return out, True
    refusal = _thermal_refusal({**out, "life_model_id": probe}, df)
    if refusal and lm != BEST_ID:
        raise FitError(refusal)
    return out, refusal is None


def _sig4(v: float) -> str:
    """A life to four significant figures, in full: "74,450", "12.35"."""
    r = float(f"{float(v):.4g}")
    return f"{r:,.0f}" if abs(r) >= 1000 else f"{r:.4g}"


def _best_scores(model) -> dict:
    out = {}
    for key, attr in (("aic", "aic"), ("aic_c", "aic_c"), ("bic", "bic"), ("neg_ll", "neg_ll")):
        try:
            v = float(getattr(model, attr)())
        except Exception:  # noqa: BLE001 - a score it can't give is left out
            left_out("alt._best_scores")
            continue
        if math.isfinite(v):
            out[key] = v
    return out


def fit_best(
    df: pd.DataFrame,
    spec: dict,
    criterion: Optional[str] = None,
    use_stress: Optional[list] = None,
) -> tuple[dict, str, dict]:
    """Best fit for accelerated life: fit every candidate
    (:func:`best_candidates`), rank them by ``criterion`` (AIC unless asked)
    and return the winner's full payload (as :func:`fit` gives it) with the
    ranking attached as ``selection``, its cache id, and the spec resolved to
    the winner (its distribution, relationship and ``kelvin_from``), which
    is what a saved model keeps and refits from.

    ``use_stress`` (optional, in the stresses' units as typed): each
    candidate's B10 life there, so the table shows how far the choice moves
    the answer at use. The scoring pass is fits only; the winner is refit
    through :func:`fit`, so its payload is the same as a direct fit's."""
    from backend.fitting import CRITERIA, DEFAULT_CRITERION, TIE_DELTA, _failure_count, best_fit_guidance

    criterion = criterion or DEFAULT_CRITERION
    if criterion not in CRITERIA:
        raise FitError(f"criterion must be one of: {', '.join(CRITERIA)}.")
    stress_cols = list(spec.get("stress_cols") or [])
    candidates = best_candidates(spec.get("distribution_id") or BEST_ID, spec.get("life_model_id") or BEST_ID,
                                 len(stress_cols))
    spec, thermal_ok = best_kelvin(spec, df)
    kelvin_from = spec.get("kelvin_from")
    inputs = build_inputs(df, spec.get("mapping", {}), stress_cols, kelvin_from)

    zuse = None
    if use_stress is not None:
        vals = [float(v) for v in use_stress]
        if len(vals) != len(stress_cols) or not all(math.isfinite(v) for v in vals):
            raise FitError(f"Give one finite use stress per stress ({len(stress_cols)}).")
        conv = list(kelvin_from or []) + [""] * len(vals)
        zuse = np.array([[float(to_kelvin(v, conv[j])) if conv[j] else v for j, v in enumerate(vals)]])

    ranking, failed = [], []
    for dist_id, lm_id in candidates:
        entry = LIFE_MODELS[lm_id]
        name = f"{entry['name']} · {DISTRIBUTIONS[dist_id]['name']}"
        row_id = f"{lm_id}-{dist_id}"
        if is_thermal(lm_id) and not thermal_ok:
            failed.append({"id": row_id, "name": name,
                           "reason": "needs the first stress as a temperature: give its unit (°C, K or °F)"})
            continue
        try:
            with collect_warnings() as caught:
                model = AcceleratedLife(DISTRIBUTIONS[dist_id]["dist"], entry["model"]).fit(**inputs)
            reissue_deprecations(caught)
        except Exception as exc:  # noqa: BLE001 - a candidate that won't fit is skipped, and listed
            left_out("alt.fit_best")
            failed.append({"id": row_id, "name": name,
                           "reason": (client_message(exc).splitlines() or [type(exc).__name__])[0][:160]})
            continue
        pm = getattr(entry["model"], "phi_param_map", {}) or {}
        names = [n for n, _ in sorted(pm.items(), key=lambda kv: kv[1])]
        if no_maximum_notice(model, caught, names, kind="alt"):
            # Its numbers aren't estimates, so its AIC ranks nothing (#230).
            failed.append({"id": row_id, "name": name,
                           "reason": "no finite maximum: the failures sit at too few stress levels for it"})
            continue
        scores = _best_scores(model)
        if criterion not in scores:
            failed.append({"id": row_id, "name": name, "reason": f"no finite {CRITERIA[criterion].split(' (')[0]}"})
            continue
        try:
            k = int(model.k)
        except (AttributeError, TypeError, ValueError):  # a model without k: count its parameters
            k = int(np.size(model.params))
        row = {"id": row_id, "name": name, "distribution_id": dist_id, "life_model_id": lm_id, "k": k, **scores}
        if zuse is not None:
            b10 = _quantiles(model, zuse, [0.1])[0]
            row["b10_use"] = b10
        ranking.append(row)

    if not ranking:
        reasons = "; ".join(f"{f['name']} ({f['reason']})" for f in failed[:4])
        raise FitError(f"None of the candidates could be fitted to these data: {reasons}.")
    ranking.sort(key=lambda r: r[criterion])
    top = ranking[0][criterion]
    for row in ranking:
        row["delta"] = float(row[criterion]) - float(top)
    win = ranking[0]
    payload, cache_id = fit(
        df, spec.get("mapping", {}), stress_cols,
        distribution_id=win["distribution_id"], life_model_id=win["life_model_id"],
        unit=spec.get("unit", ""), stress_labels=spec.get("stress_labels"),
        stress_units=spec.get("stress_units"), kelvin_from=kelvin_from,
    )
    over = []
    if spec.get("distribution_id") == BEST_ID:
        over.append("distributions")
    if spec.get("life_model_id") == BEST_ID:
        over.append("life-stress relationships")
    guidance = best_fit_guidance(ranking, criterion, _failure_count(inputs))
    if zuse is not None and criterion != "neg_ll":
        # How far the choice moves the answer at use, among those the data
        # can't separate: the table's reason to look past the winner.
        tied = [r for r in ranking if r["delta"] < TIE_DELTA and r.get("b10_use") is not None]
        if len(tied) > 1:
            lo, hi = min(r["b10_use"] for r in tied), max(r["b10_use"] for r in tied)
            u = unit_in_text(spec.get("unit") or "") or ""
            guidance.append(
                f"At the use stress, the B10 life of the {len(tied)} candidates within {TIE_DELTA:g} of the best "
                f"runs from {_sig4(lo)} to {_sig4(hi)}{' ' + u if u else ''}: the choice moves the answer, so it "
                "should rest on the failure mechanism, not on the score.")
    summary = None
    if kelvin_from and any(kelvin_from) and spec.get("life_model_id") == BEST_ID:
        summary = (f"The temperature was typed in {kelvin_from[0]} and is fitted in kelvin for every candidate, "
                   "so the relationships are compared on the same stresses.")
    payload["selection"] = {
        "criterion": criterion,
        "criterion_label": CRITERIA[criterion],
        "candidates": ranking,
        "over": over,
        "guidance": guidance,
        **({"summary": summary} if summary else {}),
        **({"use_stress": [float(v) for v in use_stress]} if zuse is not None else {}),
        **({"failed": failed} if failed else {}),
    }
    if failed:
        payload["fit_warnings"] = [
            *(payload.get("fit_warnings") or []),
            f"Only {len(ranking)} of the {len(candidates)} candidates could be fitted "
            f"(not: {', '.join(f['name'] for f in failed)}), so the choice is among those only.",
        ]
    resolved = {**spec, "distribution_id": win["distribution_id"], "life_model_id": win["life_model_id"],
                "chosen_by": {"method": BEST_ID, "criterion": criterion,
                              "distribution": spec.get("distribution_id"),
                              "life_model": spec.get("life_model_id"),
                              # What was tried (Download as Python ranks the same set).
                              "candidates": [[d, lm] for d, lm in candidates
                                             if thermal_ok or not is_thermal(lm)]}}
    if kelvin_from and any(kelvin_from):
        resolved["kelvin_from"] = kelvin_from
    else:
        resolved.pop("kelvin_from", None)
    return _json_safe(payload), cache_id, resolved
