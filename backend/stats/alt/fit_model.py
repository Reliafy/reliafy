"""Fitting an accelerated-life model: one distribution and life-stress relationship fitted to the data,
its result payload, and refitting a saved model."""

from __future__ import annotations

import re
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import AcceleratedLife, Exponential

from backend import log_facts
from backend import fit_state, levels as rule
from backend.fitting import (
    DISTRIBUTIONS,
    FitError,
    _json_safe,
    no_maximum_notice,
    outside_support_message,
    reissue_deprecations,
    surpyval_unit,
    without_intervals,
)
from backend.optional import left_out
from backend.method_labels import hides_solver_names, note_fit
from backend.units import canonical_unit
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.stats.alt.bounds import activation_energy
from backend.stats.alt.inputs import bounds_methods, build_inputs, is_interval
from backend.stats.alt.intervals import _bounded_coefficient, param_interval
from backend.stats.alt.models import (
    ALT_DISTRIBUTIONS,
    LIFE_MODELS,
    LIFE_MODEL_CHOICES,
    _characteristic_life,
    dist_of,
    shape_indices,
)
from backend.stats.alt.plots import (
    _gof,
    _level_failures,
    _life_stress_plot,
    _own_fits,
    _probability_plot,
    _unique_rows,
)
from backend.stats.alt.store import store_live
from backend.stats.alt.stress import clean_stress_units, stress_display_label, stress_unit_warnings
from backend.stats.alt.wording import _plain_warning


#: A Celsius or Fahrenheit unit in brackets, in a column's label.
_BRACKETED_UNIT = re.compile(r"[(\[]\s*(?:°\s*[CF]|deg\s*[CF]|[CF]|℃|℉)\s*[)\]]", re.I)


def _without_unit(label: str) -> str:
    """The label without its bracketed unit and the space before it: "Temperature (°C)" → "Temperature"."""
    *before, last = _BRACKETED_UNIT.split(label)
    return ("".join(part.rstrip() for part in before) + last).strip()


@hides_solver_names
def fit_surpyval(dist, life_model, **inputs):
    """SurPyval's accelerated-life fit. Where its own starting values give a unit no chance at all (0.36 does
    so for some Weibull and Gamma tests with one early failure at a stress), it refuses; the search then
    starts from the Exponential's life at each stress, which is this distribution with its parameters at 1."""
    try:
        return AcceleratedLife(dist, life_model).fit(**inputs)
    except ValueError as exc:
        if "not finite at the initial parameter values" not in str(exc) or dist is Exponential:
            raise
        try:
            plain = AcceleratedLife(Exponential, life_model).fit(**inputs)
            start = np.concatenate([np.ones(len(dist.parameter_names)), np.asarray(plain.params, dtype=float)[1:]])
            return AcceleratedLife(dist, life_model).fit(**inputs, init=start)
        except Exception:  # noqa: BLE001 - no start found: SurPyval's first refusal says why
            left_out("alt.fit_surpyval")
            raise exc from None


@log_facts.logged("fit", log_facts.accelerated_facts)
def fit(
    df: pd.DataFrame,
    mapping: dict,
    stress_cols: list,
    distribution_id: str = "weibull",
    life_model_id: str = "arrhenius",
    unit: str = "",
    stress_labels: Optional[list] = None,
    stress_units: Optional[list] = None,
    kelvin_from: Optional[list] = None,
) -> tuple[dict, str]:
    """Fit an ALT model and build the JSON-safe results payload.

    ``stress_units`` (optional, one per stress column: "K", "kV", "°C", or
    blank) label the stresses wherever they are shown (#265).
    ``kelvin_from`` (from :func:`with_kelvin`): the temperatures typed in °C
    or °F, fitted in kelvin; the stress then reads "K" everywhere, with the
    unit the user chose kept as its ``entered_unit``. A spec without it (a
    model saved before 12 Nov 2026) fits its numbers as they are.

    Returns ``(payload, cache_id)`` addressing the live model.
    """
    if distribution_id not in ALT_DISTRIBUTIONS:
        raise FitError(
            f"Unknown ALT distribution '{distribution_id}'. Choose one of: "
            f"{', '.join(ALT_DISTRIBUTIONS)}."
        )
    if life_model_id not in LIFE_MODELS:
        raise FitError(
            f"Unknown life-stress model '{life_model_id}'. Choose one of: "
            f"{', '.join(LIFE_MODEL_CHOICES)}."
        )
    entry = LIFE_MODELS[life_model_id]
    need = entry["n_stress"]
    if len(stress_cols) != need:
        raise FitError(
            f"“{entry['name']}” needs {need} stress column"
            f"{'' if need == 1 else 's'}, but {len(stress_cols)} were mapped."
        )
    units = clean_stress_units(stress_units, len(stress_cols))
    kelvin_from = (list(kelvin_from or []) + [""] * len(stress_cols))[: len(stress_cols)]
    labels = list(stress_labels or stress_cols)
    for j, src in enumerate(kelvin_from):
        if src:
            units[j] = "K"
            if labels[j] == stress_cols[j]:
                labels[j] = "Temperature"  # "temp_C (K)" would read as Celsius
            else:
                # "Temperature (°C)" beside a value in kelvin would read as Celsius too: drop the old unit.
                labels[j] = _without_unit(labels[j]) or "Temperature"

    from backend.fitting import x_and_range_rows  # the Data step's warning, on the result too

    both = x_and_range_rows(df, mapping)
    inputs = build_inputs(df, mapping, stress_cols, kelvin_from)
    dist = DISTRIBUTIONS[distribution_id]["dist"]
    try:
        with collect_warnings() as caught:
            model = note_fit(fit_surpyval(dist, entry["model"], **inputs, unit=surpyval_unit(unit)))
        reissue_deprecations(caught)
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        # Named by the dataset's own rows (build_inputs drops unusable ones).
        c_col = mapping.get("c")
        x_col = mapping.get("x") or mapping.get("xl")
        msg = outside_support_message(
            exc, pd.to_numeric(df[x_col], errors="coerce").to_numpy(float),
            pd.to_numeric(df[c_col], errors="coerce").fillna(0).to_numpy(float)
            if c_col in df.columns else None,
            DISTRIBUTIONS[distribution_id]["name"], getattr(dist, "support", (0.0, np.inf)))
        raise FitError(msg or fit_state.reason(exc) or f"{type(exc).__name__}") from exc

    payload = _build_payload(
        model, inputs, distribution_id, life_model_id, unit, stress_cols, labels,
        stress_units=units,
    )
    for j, src in enumerate(kelvin_from):
        if src:
            payload["stresses"][j]["entered_unit"] = src
    if any(units):
        warned = stress_unit_warnings(life_model_id, payload["stresses"])
        if warned:
            payload["unit_warnings"] = warned
    # No finite maximum (#230): an ALT fit with the failures at too few stress
    # levels; the use-level extrapolation of such a fit means nothing.
    pm = getattr(entry["model"], "phi_param_map", {}) or {}
    names = [n for n, _ in sorted(pm.items(), key=lambda kv: kv[1])]
    payload["maximum"] = fit_state.state(model)
    notice = no_maximum_notice(model, caught, names, kind="alt")
    if notice:
        payload["no_finite_maximum"] = notice
        payload["params"] = without_intervals(payload["params"])
        payload["coefficients"] = without_intervals(payload["coefficients"])
    else:
        # What SurPyval warned about the fit ("every stress is below 200 K…
        # did you pass degrees Celsius?"), in the app's words, on the result.
        said = fit_warnings(caught)
        if said:
            payload["fit_warnings"] = said
    if both:
        payload["fit_warnings"] = [*(payload.get("fit_warnings") or []), both["warning"]]
        payload["x_and_range_rows"] = both
    return payload, store_live(model)


def fit_warnings(caught) -> list:
    """The fit's own warnings worth showing, plainly worded and once each:
    not deprecations (reissued for the test suite) nor numerical noise."""
    out: list = []
    for w in caught or []:
        if issubclass(w.category, (DeprecationWarning, FutureWarning, RuntimeWarning)):
            continue
        text = _plain_warning(str(w.message).strip())
        if text and text not in out:
            out.append(text)
    return out


def refit(inputs: dict, distribution_id: str, life_model_id: str):
    """Fit the live model again from :func:`build_inputs`' arrays (the
    compute service's bootstrap job has no dataset, only these). The same
    data give the same model as :func:`fit`."""
    if distribution_id not in ALT_DISTRIBUTIONS or life_model_id not in LIFE_MODELS:
        raise FitError("Unknown ALT distribution or life-stress model.")
    dist = DISTRIBUTIONS[distribution_id]["dist"]
    try:
        with ignore_warnings():
            return note_fit(fit_surpyval(dist, LIFE_MODELS[life_model_id]["model"], **inputs))
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(fit_state.reason(exc) or type(exc).__name__) from exc


def _build_payload(
    model, inputs, distribution_id, life_model_id, unit, stress_cols, stress_labels, stress_units=None
) -> dict:
    entry = LIFE_MODELS[life_model_id]
    dist_name = DISTRIBUTIONS[distribution_id]["name"]
    x, Z = inputs["x"], inputs["Z"]
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    params = np.asarray(model.params, dtype=float)
    try:
        ses = np.asarray(model.standard_errors(), dtype=float).ravel()
        if ses.size != params.size:
            ses = None
    except Exception:  # noqa: BLE001
        left_out("alt._build_payload")
        ses = None

    model_names = list(getattr(model, "parameter_names", []) or [])

    def _ci(i):
        if ses is None or not np.isfinite(ses[i]):
            return None
        # SurPyval's own 90% Wald interval (#231): on the log scale for a
        # positive shape parameter, so it stays inside its support; a
        # positive life-stress coefficient (Arrhenius' b) on the log scale
        # too (#262); the unbounded coefficients' is symmetric.
        if i < len(model_names):
            ci = param_interval(model, model_names[i], rule.LEVEL, "wald")
            if ci is not None:
                return ci
            if _bounded_coefficient(model, model_names[i]) is not None:
                return None  # never a symmetric interval that leaves its support
        return [float(params[i] - rule.Z * ses[i]), float(params[i] + rule.Z * ses[i])]

    # Distribution shape parameters: every one but the life parameter (a
    # fixed placeholder the life-stress relationship replaces: index 0 for
    # most, the gamma's rate beta at index 1). Names come from the distribution.
    dist_param_names = list(getattr(dist_of(distribution_id), "parameter_names", []) or [])
    shape_params = []
    for i in shape_indices(distribution_id):
        name = dist_param_names[i] if i < len(dist_param_names) else f"p{i}"
        shape_params.append({"name": name, "value": float(params[i]), "ci": _ci(i)})

    # Life-stress coefficients: the phi parameters, in map order.
    pm = getattr(entry["model"], "phi_param_map", {}) or {}
    coeffs = []
    for name, off in sorted(pm.items(), key=lambda kv: kv[1]):
        idx = k_dist + off
        if idx < params.size:
            coeffs.append({"name": name, "value": float(params[idx]), "ci": _ci(idx)})

    labels = stress_labels or list(stress_cols)
    units = list(stress_units or []) + [""] * len(stress_cols)
    stresses = [{"key": f"s{j + 1}", "column": stress_cols[j], "label": labels[j],
                 **({"unit": units[j]} if units[j] else {})}
                for j in range(len(stress_cols))]
    # The plots' axis and legend labels carry the unit (#265), unless the
    # label already names it ("Voltage (kV)").
    labels = [stress_display_label(labels[j], units[j]) for j in range(len(stress_cols))]

    # Per test-stress level: the fitted characteristic life at each unique stress
    # combination present in the data, plus the observed count.
    uniq, counts = _unique_rows(Z)
    life_at_uniq = _characteristic_life(model, uniq)
    failed = _level_failures(inputs, uniq)
    own = _own_fits(dist_of(distribution_id), inputs, uniq, failed, distribution_id)
    levels = []
    for row, cnt, life, nf, mine in zip(uniq, counts, life_at_uniq, failed, own):
        levels.append({
            "stress": [float(v) for v in row],
            "n": int(cnt),
            "failures": int(round(nf)),
            "characteristic_life": float(life) if np.isfinite(life) else None,
            **({"own": mine} if mine else {}),
        })

    payload = {
        "kind": "alt",
        "unit": canonical_unit(unit),
        "distribution": dist_name,
        "distribution_id": distribution_id,
        "life_model": entry["name"],
        "life_model_id": life_model_id,
        "n": int(np.shape(x)[0]),
        **({"interval_censored": True} if is_interval(inputs) else {}),
        "bounds_methods": bounds_methods(inputs),
        "stresses": stresses,
        "params": shape_params,
        "coefficients": coeffs,
        "ci_level": rule.LEVEL,  # every interval here, two-sided (at_level moves a fit saved before)
        "levels": levels,
        "n_failures": int(round(float(np.sum(failed)))),
        "life_stress_plot": _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs),
        # Two stresses: the same relationship read along the second stress,
        # a line for each tested level of the first (the page shows the two
        # charts side by side).
        **({"life_stress_plot_2": _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs,
                                                    primary=1)}
           if Z.shape[1] > 1 else {}),
        "probability_plot": _probability_plot(
            model, dist_of(distribution_id), inputs, k_dist, uniq, life_at_uniq, labels, distribution_id
        ),
        "gof": _gof(model),
        **({"activation_energy": ea} if (ea := activation_energy(model)) else {}),
        "functions": {"evaluate_path": None},  # filled by the service with the model id
    }
    return _json_safe(payload)
