"""Diagnostics of an accelerated-life model: SurPyval's checks of the life-stress relationship, the
common shape and the extrapolation to the use stress."""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.fitting import FitError, _json_safe
from backend.numbers import finite_or_none as _finite_or_none
from backend.warn_capture import ignore_warnings
from backend.stats.alt.bounds import _use_row, common_shape
from backend.stats.alt.stress import stress_display_label
from backend.stats.alt.wording import _PLAIN_LIFE_MODELS, _plain_text


#: Rows the checks take in one request: they refit the model several times.
MAX_ROWS_DIAGNOSE = 5_000


def _test_row(row: Optional[dict]) -> Optional[dict]:
    if row is None:
        return None
    detail = str(row.get("detail") or "")
    computed = _finite_or_none(row.get("p")) is not None
    return {
        "verdict": row.get("verdict"),
        "computed": computed,
        "p": _finite_or_none(row.get("p")),
        "statistic": _finite_or_none(row.get("statistic")),
        "df": _finite_or_none(row.get("df")),
        # "not computed: <why>" → the why.
        "detail": _plain_text(detail.split("not computed: ", 1)[1] if detail.startswith("not computed: ")
                              else detail),
    }


def diagnose(model, life_model_id: str, stresses: list, use_stress: Optional[list] = None) -> dict:
    """SurPyval's checks of an accelerated life model (``diagnose()``), as
    the Diagnostics tab reads them: whether the shape is the same at every
    tested level (a likelihood-ratio test), whether the levels follow the
    life model (its lack-of-fit test), every other life model for the same
    number of stresses refitted with its AIC (and its life at the use
    stress), and how many levels each stress was tested at and how far the
    use stress lies from them. Nothing resamples. ``model`` must carry its
    data (a fitted model, not one restored from a dict)."""
    if getattr(model, "data", None) is None:
        raise FitError("The checks need the data the model was fitted to.")
    n_rows = int(np.asarray(model.data.x).shape[0])
    if n_rows > MAX_ROWS_DIAGNOSE:
        raise FitError(f"The checks refit the model several times, so they take up to "
                       f"{MAX_ROWS_DIAGNOSE:,} rows; this model has {n_rows:,}.")
    use = None
    if use_stress is not None:
        use = _use_row(use_stress, life_model_id).ravel()
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            d = model.diagnose(**({"use_stress": use.tolist() if use.size > 1 else float(use[0])}
                                  if use is not None else {}))
    except ValueError as exc:
        raise FitError(_plain_text(str(exc))) from exc
    table = d.table
    rows = table.to_dict("records") if hasattr(table, "to_dict") else list(table)
    columns = list(getattr(d, "columns", []) or [])

    def of(check):
        return [r for r in rows if r.get("check") == check]

    def stress_index(row) -> Optional[int]:
        cov = tuple(row.get("covariates") or ())
        if cov and cov[0] in columns:
            return columns.index(cov[0])
        return None

    shape = of("common_shape")
    life = of("life_stress")
    # The comparison: the fitted model first, then the others by AIC.
    comparison = []
    own_aic = None
    own_name = None
    for r in of("life_model_comparison"):
        aic = _finite_or_none(r.get("statistic"))
        name = str(r.get("life_model") or "")
        if own_aic is None:
            own_aic, own_name = aic, name
        detail = str(r.get("detail") or "")
        at_use = None
        marker = "life at the use stress "
        if marker in detail:
            at_use = _finite_or_none(detail.split(marker, 1)[1].split(";")[0].strip())
        plain, app_id = _PLAIN_LIFE_MODELS.get(name, (name, None))
        comparison.append({
            "name": plain,
            "life_model_id": app_id,
            "current": name == own_name,
            "aic": aic,
            "delta": None if aic is None or own_aic is None else aic - own_aic,
            "verdict": r.get("verdict"),
            "life_at_use": at_use,
        })
    extrapolation = []
    for j, stress in enumerate(stresses):
        label = stress_display_label(stress.get("label") or stress.get("column") or f"Stress {j + 1}",
                                     stress.get("unit") or "")
        entry: dict = {"stress": j, "label": label}
        for r in of("extrapolation"):
            if stress_index(r) != j:
                continue
            if str(r.get("test") or "").startswith("stress levels"):
                entry["levels"] = int(_finite_or_none(r.get("statistic")) or 0)
                entry["levels_verdict"] = r.get("verdict")
            else:
                entry["distance"] = _finite_or_none(r.get("statistic"))
                entry["use_verdict"] = r.get("verdict")
                entry["use"] = float(use[j]) if use is not None else None
        Z = np.asarray(model.data.Z, dtype=float)[:, j]
        entry["low"], entry["high"] = float(np.nanmin(Z)), float(np.nanmax(Z))
        extrapolation.append(entry)
    generic = ("Common shape: the likelihood", "Life-model comparison:", "Extrapolation")
    notes = [_plain_text(n) for n in (d.notes or []) if not str(n).startswith(generic)]
    return _json_safe({
        "alpha": float(getattr(d, "alpha", 0.05)),
        "use_stress": None if use is None else [float(v) for v in use],
        "shape": _test_row(shape[0]) if shape else None,
        # The same test from SurPyval's own common_shape_test(), with each
        # level's shape and the levels left out (fewer than two failures).
        "common_shape": common_shape(model),
        "life_stress": _test_row(life[0]) if life else None,
        "comparison": comparison,
        "extrapolation": extrapolation,
        "notes": notes,
    })
