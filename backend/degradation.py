"""Degradation analysis: fit population degradation models and predict when
tracked items cross a failure threshold (remaining useful life).

Wraps :mod:`surpyval.degradation`. A *degradation model* is fitted from
long-format measurement histories — many items, each measured over time — plus
a failure threshold. The fit yields per-item degradation paths, pseudo failure
times (and a life distribution fitted to them), and population parameters that
act as the Bayesian prior when predicting for new items.

Like the life-model fits in :mod:`backend.fitting`, fitted SurPyval objects
can't be pickled, so live models are kept in a bounded in-memory store and
re-fitted on demand from the stored dataset + spec by the service layer.
"""

from __future__ import annotations

import re
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backend import log_facts
from backend import levels
from backend.fitting import DISTRIBUTIONS, FitError, _json_safe, surpyval_unit
from backend.method_labels import hides_solver_names, note_fit
from backend.units import canonical_unit
from surpyval.degradation import PATH_MODELS as _SURPYVAL_PATHS
from surpyval.degradation import DegradationAnalysis
from backend.errors import client_message
from backend.optional import left_out
from backend.warn_capture import collect_warnings

# Path-model registry for the API/UI (display names from surpyval instances).
PATH_MODELS = {name: {"id": name, "name": pm.name} for name, pm in _SURPYVAL_PATHS.items()}
# Wear processes (backend/wear_process.py): the whole population shares two
# parameters read off the increments, instead of a path per item.
PROCESS_PATHS = {"gamma_process": "gamma", "wiener_process": "wiener"}
PATH_CHOICES = ["best", *PATH_MODELS.keys(), *PROCESS_PATHS]


def is_process(spec_or_results: dict) -> bool:
    """Whether a spec (``path``) or results (``model_type``) is a wear process."""
    d = spec_or_results or {}
    return d.get("model_type") == "process" or d.get("path") in PROCESS_PATHS

POPULATION_METHODS = ["moments", "reml"]

# In-memory store of live (fitted) degradation models, so tracked-item
# predictions don't re-fit on every call. Bounded; rebuilt on a miss.
_DEG_STORE: "OrderedDict[str, object]" = OrderedDict()
_DEG_STORE_MAX = 64

# Monte-Carlo samples for Bayesian RUL prediction. Fixed seed so recomputing a
# prediction for identical inputs yields identical output (stable caching).
_RUL_SAMPLES = 4000
_RUL_SEED = 0


def store_live(model) -> str:
    cache_id = uuid.uuid4().hex
    _DEG_STORE[cache_id] = model
    while len(_DEG_STORE) > _DEG_STORE_MAX:
        _DEG_STORE.popitem(last=False)
    return cache_id


def get_live(cache_id: str):
    return _DEG_STORE.get(cache_id)


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored live degradation model for persistence (rehydrated
    without re-fitting). ``None`` if there's nothing to serialise."""
    m = _DEG_STORE.get(cache_id)
    if m is None or not hasattr(m, "to_dict"):
        return None
    try:
        return {"model": m.to_dict()}
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        left_out("degradation.serialize_live")
        return None


def restore_live(serialized: dict) -> str:
    """Rehydrate a serialised degradation model into the store; returns a cache id."""
    import surpyval

    return store_live(surpyval.from_dict(serialized["model"]))


def build_inputs(df: pd.DataFrame, mapping: dict) -> tuple:
    """Extract (x, y, i) long-format arrays from a DataFrame via the column
    mapping ``{"i": <item col>, "x": <time col>, "y": <measurement col>}``."""
    for key in ("i", "x", "y"):
        col = mapping.get(key)
        if not col:
            raise FitError(f"Column mapping is missing '{key}'.")
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
    if len({mapping["i"], mapping["x"], mapping["y"]}) != 3:
        raise FitError("Item, time, and measurement must be three different columns.")

    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    y = pd.to_numeric(df[mapping["y"]], errors="coerce")
    i = df[mapping["i"]].astype(str)
    keep = x.notna() & y.notna() & i.notna()
    if not keep.any():
        raise FitError("No usable rows: time and measurement must be numeric.")
    return (
        x[keep].to_numpy(dtype=float),
        y[keep].to_numpy(dtype=float),
        i[keep].to_numpy(),
    )


def without(df: pd.DataFrame, mapping: dict, left_out: list | None) -> pd.DataFrame:
    """The readings less those left out of the fit: ``[{item, time, value}]``, each matched on all three.
    The dataset keeps them; a model says which it was fitted without."""
    if not left_out:
        return df
    x, y, i = (df[mapping[k]] if mapping.get(k) in df.columns else None for k in ("x", "y", "i"))
    if x is None or y is None or i is None:
        return df  # build_inputs says what's missing
    x, y, i = pd.to_numeric(x, errors="coerce"), pd.to_numeric(y, errors="coerce"), i.astype(str)
    keep = np.ones(len(df), dtype=bool)
    for row in left_out:
        hit = ((i == str(row["item"])) & np.isclose(x, float(row["time"]), rtol=1e-12, atol=0.0)
               & np.isclose(y, float(row["value"]), rtol=1e-12, atol=0.0)).to_numpy()
        if not hit.any():
            raise FitError(f"The reading to leave out isn't in the data: {row['item']} at {row['time']}, "
                           f"{row['value']}.")
        keep &= ~hit
    return df[keep]


@log_facts.logged("fit", log_facts.degradation_facts)
@hides_solver_names
def fit(
    df: pd.DataFrame,
    mapping: dict,
    threshold: float,
    path: str = "best",
    distribution_id: str = "weibull",
    population_method: str = "moments",
    unit: str = "",
    measurement_unit: str = "",
    y0=None,
    leave_out: list | None = None,
) -> tuple[dict, str]:
    """Fit a degradation model and build the JSON-safe results payload.

    Returns ``(payload, cache_id)`` where ``cache_id`` addresses the live model
    in the in-memory store (for tracked-item predictions).

    ``path`` "gamma_process" or "wiener_process" fits a wear process instead
    (:mod:`backend.wear_process`; ``y0`` a new part's wear, where every item
    starts at time 0); the distribution and population method don't apply.
    ``leave_out`` ``[{item, time, value}]``: readings the fit is made without (``without``), listed on
    the payload as ``left_out``.
    """
    if leave_out:
        payload, cache_id = fit(without(df, mapping, leave_out), mapping, threshold, path, distribution_id,
                                population_method, unit, measurement_unit, y0)
        return {**payload, "left_out": list(leave_out)}, cache_id
    if path not in PATH_CHOICES:
        raise FitError(f"Unknown path model '{path}'. Choose one of: {', '.join(PATH_CHOICES)}.")
    if path in PROCESS_PATHS:
        from backend import wear_process

        payload, model = wear_process.fit(df, mapping, threshold, PROCESS_PATHS[path], y0=y0, unit=unit,
                                          measurement_unit=measurement_unit)
        return payload, store_live(model)
    if distribution_id not in DISTRIBUTIONS:
        raise FitError(f"Unknown life distribution '{distribution_id}'.")
    if population_method not in POPULATION_METHODS:
        raise FitError(f"population_method must be one of: {', '.join(POPULATION_METHODS)}.")
    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        raise FitError("Threshold must be a number.")
    if not np.isfinite(threshold):
        raise FitError("Threshold must be finite.")

    x, y, i = build_inputs(df, mapping)

    def run(shape):
        try:
            with collect_warnings() as caught:
                model = note_fit(DegradationAnalysis.fit(
                    x,
                    y,
                    i,
                    threshold=threshold,
                    path=shape,
                    distribution=DISTRIBUTIONS[distribution_id]["dist"],
                    population_method=population_method,
                    unit=surpyval_unit(unit),  # the time unit; the measurement's is the payload's own
                ))
        except FitError:
            raise
        except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
            raise FitError(str(exc)) from exc
        # Each fitted model keeps whether its own population estimate warned (a shape
        # tried and left out by the heading rule doesn't mark the one kept).
        model._app_cov_boundary = any(_COV_BOUNDARY.search(str(w.message)) for w in caught)
        return model

    choice = None
    try:
        model = run(path)
    except FitError:
        # Two or three readings an item leave no shape with anything to be scored on: a straight line,
        # the one shape two readings can give, rather than a failure of the default choice.
        times = {str(u): len(np.unique(x[i == u])) for u in np.unique(i)}
        fewest = min(times.values())
        if fewest < 2:
            alone = [u for u, n in times.items() if n < 2]
            more = f" and {len(alone) - 6} more" if len(alone) > 6 else ""
            raise FitError(f"A path needs an item's readings at two times or more. With only one: "
                           f"{', '.join(alone[:6])}{more}.") from None
        if path != "best" or not 2 <= fewest <= _FEW_READINGS:
            raise
        model = run("linear")
        choice = {"rule": "too few readings an item to compare shapes", "left_out": [], "flagged": [],
                  "too_few": int(fewest)}
    if path == "best" and choice is None:
        model, choice = _heading_choice(model, run)

    payload = _build_payload(model, distribution_id, unit, measurement_unit)
    if path == "best":
        payload["path_choice"] = choice
    return payload, store_live(model)


#: At this many readings an item or fewer, "best" falls back to a straight line when no shape can be scored.
_FEW_READINGS = 3
#: How far past the data a path is followed to see whether it turns back (times the latest reading).
_TURN_WINDOW = 2.0


def _turns_back(model) -> list[str]:
    """The items whose fitted path turns back before it reaches the threshold (CMA-J01): a quadratic
    wall-loss path that curves up again, so the item would "never" reach the limit. Followed from the
    item's first reading to twice the latest reading of any item; an item that crosses first is fine.
    The heading is from the readings: towards the threshold from where the items start."""
    x = np.asarray(model.x, dtype=float)
    y = np.asarray(model.y, dtype=float)
    thr = float(model.threshold)
    t_end = _TURN_WINDOW * float(np.max(x)) if x.size else 0.0
    out = []
    for u in model.units:
        mask = model.i == u
        ux, uy = x[mask], y[mask]
        if not ux.size:
            continue
        down = float(uy[np.argmin(ux)]) > thr  # falling to the threshold
        grid = np.linspace(float(ux.min()), max(t_end, float(ux.max())), 400)
        try:
            path = np.asarray(model.path(grid, u), dtype=float)
        except Exception:  # noqa: BLE001 - no path to judge
            left_out("degradation._turns_back")
            continue
        if not np.isfinite(path).all():
            continue
        gap = (path - thr) if down else (thr - path)  # > 0 while short of the threshold
        crossed = np.nonzero(gap <= 0)[0]
        stop = int(crossed[0]) if crossed.size else grid.size
        if stop < 3:
            continue
        g = gap[:stop]
        k = int(np.argmin(g))
        # It turns back when the closest approach is inside the stretch and it then moves away again.
        if not crossed.size and 0 < k < stop - 1 and g[-1] - g[k] > 1e-9 * max(1.0, abs(thr)):
            out.append(str(u))
    return out


def _heading_choice(model, run):
    """The best path by AICc whose paths keep heading to the threshold: a shape with a lower AICc whose
    path turns back for some item before it reaches the threshold is left out, and named, and the next
    is fitted. When every scored shape turns back, the lowest AICc stays and the items are flagged.
    Returns (model, {rule, left_out: [{id, name, items}], flagged: [items]})."""
    choice = {"rule": "lowest AICc of the shapes whose paths keep heading to the threshold",
              "left_out": [], "flagged": []}
    scores = getattr(model, "path_selection", None) or {}
    ranked = sorted((n for n, v in scores.items() if v is not None and np.isfinite(v)), key=lambda n: scores[n])
    by_name = {pm.name: key for key, pm in _SURPYVAL_PATHS.items()}
    current = model
    for idx, name in enumerate(ranked):
        if idx:
            try:
                current = run(by_name.get(name, name))
            except FitError:
                continue
            current.path_selection = scores  # the ranking stays the whole comparison
        back = _turns_back(current)
        if not back:
            return current, choice
        choice["left_out"].append({"id": by_name.get(name, name.lower()), "name": name, "items": back[:6]})
    # Every shape turns back somewhere: the lowest AICc, flagged.
    first = choice["left_out"][0] if choice["left_out"] else None
    choice["left_out"] = []
    choice["flagged"] = first["items"] if first else []
    return model, choice


#: SurPyval's warnings that the between-unit covariance of the path parameters is on the boundary of
#: the positive semi-definite cone (moments: clipped; REML: singular). The standard errors and the
#: life bounds drawn from it are then unreliable (CMA-J08).
_COV_BOUNDARY = re.compile(
    r"between-unit covariance of the path parameters (was not positive semi-definite|\(.*\) is singular)"
    r"|REML estimate of the between-unit covariance",
    re.IGNORECASE,
)

#: What the results say when ``_COV_BOUNDARY`` warned: what it means and what to do about it.
BOUNDS_CAVEAT = (
    "How much the items really differ can't be told apart from the scatter of the readings, so the lower "
    "bounds on life are unreliable. Check any readings that move away from the threshold first: one bad "
    "reading can do this. More items, more readings on each, or a path with fewer parameters also help."
)


def against_wear(model) -> list[str]:
    """The items with a reading that moves away from the threshold, against the wear direction (a
    wall that reads thicker at a later survey): gauge scatter or a mistaken reading the analyst
    may want to set aside. The direction is from where the items start, as in ``_turns_back``."""
    x = np.asarray(model.x, dtype=float)
    y = np.asarray(model.y, dtype=float)
    thr = float(model.threshold)
    out = []
    for u in model.units:
        mask = model.i == u
        order = np.argsort(x[mask], kind="stable")
        uy = y[mask][order]
        if uy.size < 2:
            continue
        down = float(uy[0]) > thr
        step = np.diff(uy)
        if np.any(step > 0) if down else np.any(step < 0):
            out.append(str(u))
    return out


#: More readings than this moving away is the scatter of a gauge, not mistakes to pick out by hand; an
#: item with more readings than the second is only counted.
_LISTED_AWAY = 60
_PICKED_FROM = 500


def readings_check(df: pd.DataFrame, mapping: dict, direction: str | None = None) -> dict:
    """What the fit form needs to know of the readings before a fit: ``direction``, the way they go to
    failure ("falls" or "rises": how most items' last reading compares with their first; None when it
    can't be told), and the ones that move away from it. ``moving_away`` are the fewest readings to take
    out of each item for the rest to keep heading one way, each with the kept one before it (or after, for
    an item's first): ``[{item, time, value, near_time, near_value}]``, with ``n_moving_away`` their count
    (the list is empty above ``_LISTED_AWAY``). One marked ``needed: True`` can't be left out: the item would
    have readings at one time left, and no path."""
    x, y, i = build_inputs(df, mapping)
    items = [(u, np.argsort(x[i == u], kind="stable")) for u in np.unique(i)]
    ends = [np.sign(y[i == u][o][-1] - y[i == u][o][0]) for u, o in items]
    if direction not in ("falls", "rises"):
        falls, rises = ends.count(-1.0), ends.count(1.0)
        direction = "falls" if falls > rises else "rises" if rises > falls else None
    away: list[dict] = []
    count = 0
    for u, order in items if direction else []:
        ux, uy = x[i == u][order], y[i == u][order]
        level = -uy if direction == "falls" else uy  # rising to failure either way
        if level.size > _PICKED_FROM:
            count += int(np.sum(np.diff(level) < 0))
            continue
        kept = _heading_run(level)
        needed = {"needed": True} if len(np.unique(ux[kept])) < 2 else {}
        for k in sorted(set(range(level.size)) - set(kept)):
            near = max((j for j in kept if j < k), default=min(kept))
            away.append({"item": str(u), "time": float(ux[k]), "value": float(uy[k]),
                         "near_time": float(ux[near]), "near_value": float(uy[near]), **needed})
            count += 1
    return {"direction": direction, "n_items": len(items), "n_readings": int(x.size), "n_moving_away": count,
            "moving_away": away if count <= _LISTED_AWAY else []}


def _heading_run(level: np.ndarray) -> list[int]:
    """The longest run of readings that never goes back (its positions), the earliest where several tie."""
    best = np.ones(level.size, dtype=int)
    before = np.full(level.size, -1)
    for k in range(1, level.size):
        reach = np.where(level[:k] <= level[k], best[:k], 0)
        if reach.max(initial=0) > 0:
            before[k] = int(np.argmax(reach))
            best[k] = int(reach.max()) + 1
    run, k = [], int(np.argmax(best))
    while k >= 0:
        run.append(k)
        k = int(before[k])
    return run[::-1]


_DEFAULT_ALPHA = 0.10  # 90% two-stage confidence band by default
LIFE_LEVEL_ALPHA = 0.10  # the B-lives' lower bounds: 90% one-sided (backend.levels)


def _col(a) -> list:
    return [None if not np.isfinite(v) else float(v) for v in np.asarray(a, dtype=float)]


# Where the reliability is this close to 1 its bounds are rounding noise: the
# delta method's link (log(-log R) and the like) of 1 - 1e-15 swings wildly,
# and a lognormal life's far left tail once read "90% band 6,000-41,900 km"
# off one such grid point.
_SF_NOISE = 1e-9


def _steady_bound(sf, bound, *, lower: bool) -> np.ndarray:
    """A reliability bound with its rounding noise taken out: equal to the
    reliability where that is within ``_SF_NOISE`` of 1, and never rising
    with time (a lower bound takes the largest value at any later time, an
    upper bound the smallest at any earlier one), as the true bound can't."""
    b = np.asarray(bound, dtype=float).copy()
    s = np.asarray(sf, dtype=float)
    flat = np.isfinite(s) & (1.0 - s < _SF_NOISE)
    b[flat] = s[flat]
    if lower:
        return np.fmax.accumulate(b[::-1])[::-1]
    return np.fmin.accumulate(b)


def reliability_curves(model, alpha_ci: float = _DEFAULT_ALPHA) -> dict | None:
    """Population reliability curve (sf) with SurPyval's two-stage confidence
    bounds. Returns ``{x, sf, lower, upper, alpha_ci}`` or ``None``; plus
    ``life_lower``, the reliability's one-sided 90% lower bound (``life_level``),
    whatever ``alpha_ci``: the B-lives' and the design life's lower bounds are
    read off it, by the rule for life bounds (90% one-sided, backend.levels)."""
    if not hasattr(model, "life_model"):
        return None  # a wear process: its curve is in its results (wear_process.life_numbers)
    try:
        life = model.life_model
        t_hi = float(life.qf(0.99))
        if not (np.isfinite(t_hi) and t_hi > 0):
            return None
        grid = np.linspace(0.0, t_hi, 200)
        sf = np.asarray(model.sf(grid), dtype=float)
        out = {"x": grid.tolist(), "sf": _col(sf), "alpha_ci": float(alpha_ci)}
        try:
            cb = np.asarray(model.cb(grid, on="sf", alpha_ci=float(alpha_ci), bound="two-sided"), dtype=float)
            if cb.ndim == 2 and cb.shape[1] == 2:
                out["lower"] = _col(_steady_bound(sf, cb[:, 0], lower=True))
                out["upper"] = _col(_steady_bound(sf, cb[:, 1], lower=False))
        except Exception:  # pragma: no cover - bounds are optional
            left_out("degradation.reliability_curves")
            pass
        try:
            lo = np.asarray(model.cb(grid, on="sf", alpha_ci=LIFE_LEVEL_ALPHA, bound="lower"), dtype=float).ravel()
            if lo.size == grid.size:
                out["life_lower"] = _col(_steady_bound(sf, lo, lower=True))
                out["life_level"] = 1.0 - LIFE_LEVEL_ALPHA
        except Exception:  # pragma: no cover - bounds are optional
            left_out("degradation.reliability_curves#2")
            pass
        return out
    except Exception:  # pragma: no cover - defensive; curves are optional
        left_out("degradation.reliability_curves#3")
        return None


def _build_payload(model, distribution_id: str, unit: str, measurement_unit: str) -> dict:
    units_payload = []
    ahead = crossings(model)
    for idx, u in enumerate(model.units):
        mask = model.i == u
        ux = np.asarray(model.x[mask], dtype=float)
        uy = np.asarray(model.y[mask], dtype=float)
        pft = float(model.pseudo_failure_times[idx])
        censored = bool(model.c[idx])
        # Fitted path drawn from first measurement out to the (pseudo) failure
        # time so the crossing is visible; censored paths extend 20% past data.
        hi = pft if np.isfinite(pft) else float(ux.max()) * 1.2
        grid = np.linspace(float(ux.min()), max(hi, float(ux.max())), 100)
        line = np.asarray(model.path(grid, u), dtype=float)
        # Each reading less the item's fitted path at its time (the
        # Diagnostics tab's "do the readings scatter evenly about each path?").
        resid = uy - np.asarray(model.path(ux, u), dtype=float)
        units_payload.append({
            "id": str(u),
            "scatter": {"x": ux.tolist(), "y": uy.tolist()},
            "line": {"x": grid.tolist(), "y": line.tolist()},
            "residuals": _col(resid),
            "pseudo_failure_time": pft,
            "censored": censored,
            "ahead": ahead.get(str(u)),
        })

    selection = None
    if getattr(model, "path_selection", None):
        def _path_id(display_name: str) -> str:
            return next(
                (k for k, v in _SURPYVAL_PATHS.items() if v.name == display_name),
                display_name.lower(),
            )

        early = bool(np.any(np.asarray(model.x, dtype=float) <= 0))

        def _why(name: str):
            """Why a shape has no AICc: not defined at t <= 0 where there are readings there, or not
            fitted to every item."""
            pm = _SURPYVAL_PATHS.get(_path_id(name))
            if early and pm is not None:
                try:
                    pm.check_data(np.asarray(model.x, dtype=float), np.ones(len(model.x)))
                except ValueError:
                    return "not defined at time 0, and there are readings there"
            return "couldn't be fitted to every item's readings"

        selection = sorted(
            (
                {"id": _path_id(name), "name": name, "aicc": float(score),
                 **({} if np.isfinite(score) else {"not_fitted": _why(name)})}
                for name, score in model.path_selection.items()
            ),
            key=lambda r: (not np.isfinite(r["aicc"]), r["aicc"]),
        )

    life = model.life_model
    life_params = [
        {"name": n, "value": float(v)}
        for n, v in zip(life.dist.parameter_names, np.atleast_1d(life.params))
    ]
    # Population reliability curve with two-stage confidence bounds.
    curves = reliability_curves(model)
    try:
        mean_life = float(life.mean())
    except Exception:  # pragma: no cover - defensive
        left_out("degradation._build_payload")
        mean_life = None

    payload = {
        "kind": "degradation",
        "threshold": float(model.threshold),
        "unit": canonical_unit(unit),
        "measurement_unit": (measurement_unit or "").strip(),
        "n_units": int(len(model.units)),
        "n_measurements": int(len(model.x)),
        "path_model": {
            "id": next(
                (k for k, v in _SURPYVAL_PATHS.items() if v.name == model.path_model.name),
                model.path_model.name.lower(),
            ),
            "name": model.path_model.name,
            "n_params": int(model.path_params.shape[1]),
            "param_names": [str(n) for n in getattr(model.path_model, "parameter_names", [])],
        },
        "path_selection": selection,
        "population_method": model.population_method,
        "measurement_var": float(model.measurement_var),
        "path_param_mean": np.asarray(model.path_param_mean, dtype=float).tolist(),
        "units": units_payload,
        "life_model": {
            "distribution": DISTRIBUTIONS[distribution_id]["name"],
            "distribution_id": distribution_id,
            "params": life_params,
            "mean": mean_life,
            "curves": curves,
        },
    }
    if getattr(model, "_app_cov_boundary", False):
        payload["bounds_caveat"] = BOUNDS_CAVEAT
    backwards = against_wear(model)
    if backwards:
        payload["against_wear"] = backwards
    return _json_safe(payload)


def crossings(model) -> dict:
    """When each fitted item reaches the threshold, from its own readings and the spread of all the items'
    paths, as a tracked item's prediction is worked out (``predict_item``):
    ``{item: {time, lower, level}}``, ``lower`` the 90% one-sided lower bound; None where the readings
    leave no scatter to work a range from (two each) or most of its possible paths never get there."""
    out: dict = {}
    if not hasattr(model, "predict_rul"):
        return out
    for u in model.units:
        mask = model.i == u
        p = predict_item(model, model.x[mask], model.y[mask])
        gets_there = p.get("method") == "bayesian" and (p.get("prob_never_fails") or 0) <= 0.5
        lower = (p.get("failure_time_interval") or [None])[0]
        out[str(u)] = ({"time": p["failure_time"], "lower": lower, "level": 1.0 - LIFE_ALPHA_CI / 2}
                       if gets_there and p.get("failure_time") is not None and lower is not None else None)
    return out


#: Draws behind a chance of having got there: enough for a tenth of a percent to be steady.
_CHANCE_SAMPLES = 20_000


def reached_by(model, by: float) -> dict:
    """The chance each fitted item has reached the threshold by the time ``by``, from the same spread of
    possible paths as ``crossings`` gives its time from: ``{by, items: [{id, chance}], any}``. ``chance`` is
    None where the readings leave no scatter to work one from; ``any`` is the chance at least one of the
    others has, taking them as independent (None with none)."""
    by = float(by)
    if not np.isfinite(by):
        raise FitError("The time must be a number.")
    items = []
    for u in model.units if hasattr(model, "predict_rul") else []:
        mask = model.i == u
        try:
            pred = model.predict_rul(np.asarray(model.x[mask], dtype=float), np.asarray(model.y[mask], dtype=float),
                                     n_samples=_CHANCE_SAMPLES, random_state=_RUL_SEED)
            chance = float(np.mean(np.asarray(pred.samples, dtype=float) <= by))
        except Exception:  # noqa: BLE001 - no scatter, or a path that can't be drawn from: no chance to give
            left_out("degradation.reached_by")
            chance = None
        items.append({"id": str(u), "chance": chance})
    known = [x["chance"] for x in items if x["chance"] is not None]
    # Never less than the likeliest one's own, which a product of (1 - p) is by a rounding error when one stands alone.
    any_of = max(*known, 1.0 - float(np.prod([1.0 - p for p in known]))) if known else None
    return {"by": by, "items": items, "any": any_of}


# A tracked item's stored prediction: a two-sided 80% interval, whose lower end is the 90%
# one-sided lower bound on its crossing time and life left (the rule for life bounds: 90%,
# one-sided, a lower bound on life).
LIFE_ALPHA_CI = 0.20


def predict_item(model, t, y, alpha_ci: float = LIFE_ALPHA_CI) -> dict:
    """Predict threshold crossing for one tracked item's measurements.

    ``alpha_ci`` sets the two-sided credible-interval width (0.20 → 80%, so
    its lower end is a one-sided 90% lower bound). Returns a
    JSON-safe blob for caching on the item document. Never raises for
    prediction problems — degraded results carry ``method: "point"`` (no
    measurement noise → no Bayesian posterior) or ``"error"`` (e.g. too few
    measurements for the path form) so a measurement is never lost.
    """
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    alpha_ci = float(alpha_ci)
    base = {
        "predicted_at": datetime.now(timezone.utc).isoformat(),
        "n_measurements": int(len(t)),
        "last_t": float(t.max()) if len(t) else None,
    }

    try:
        pred = model.predict_rul(
            t, y, alpha_ci=alpha_ci, n_samples=_RUL_SAMPLES, random_state=_RUL_SEED
        )
        lo, hi = pred.failure_time_interval
        rlo, rhi = pred.rul_interval
        return _json_safe({
            **base,
            "method": "bayesian",
            "alpha_ci": alpha_ci,
            "failure_time": float(pred.failure_time),
            "failure_time_interval": [float(lo), float(hi)],
            "rul": float(pred.rul),
            "rul_interval": [float(rlo), float(rhi)],
            "prob_failed": float(pred.prob_failed),
            "prob_never_fails": float(pred.prob_never_fails),
            "projection": _projection(model, pred.posterior_mean, t, pred),
        })
    except Exception:  # noqa: BLE001 - fall back to the point estimate
        left_out("degradation.predict_item")
        pass

    try:
        ft = float(model.predict_failure_time(t, y))
        rul = float(model.predict_remaining_life(t, y))
        return _json_safe({
            **base,
            "method": "point",
            "failure_time": ft,
            "failure_time_interval": None,
            "rul": rul,
            "rul_interval": None,
            "prob_failed": None,
            "prob_never_fails": None,
            "projection": None,
        })
    except Exception as exc:  # noqa: BLE001
        left_out("degradation.predict_item#2")
        return _json_safe({
            **base,
            "method": "error",
            "detail": client_message(exc),
        })


def _projection(model, theta, t, pred) -> dict | None:
    """Projected degradation path for the item chart: the path model at the
    posterior-mean parameters, out past the credible interval, with a 90%
    credible band from the posterior parameter covariance (delta method via
    the path jacobian)."""
    try:
        lo, hi = pred.failure_time_interval
        end = hi if np.isfinite(hi) else (pred.failure_time if np.isfinite(pred.failure_time) else None)
        if end is None or not np.isfinite(end):
            end = float(np.max(t)) * 1.5
        end = max(float(end) * 1.1, float(np.max(t)) * 1.05)
        grid = np.linspace(0.0, end, 120)
        theta = np.asarray(theta, dtype=float)
        vals = np.asarray(model.path_model.path(grid, *theta), dtype=float)
        out = {"x": grid.tolist(), "y": vals.tolist()}
        try:
            J = np.asarray(model.path_model.jacobian(grid, *theta), dtype=float)
            cov = np.asarray(pred.posterior_cov, dtype=float)
            se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", J, cov, J), 0.0))
            z = levels.Z  # 90% two-sided (the rule for bounds other than life's)
            out["lo"] = (vals - z * se).tolist()
            out["hi"] = (vals + z * se).tolist()
        except Exception:  # pragma: no cover - band is optional
            left_out("degradation._projection")
            pass
        return out
    except Exception:  # pragma: no cover - projection is cosmetic
        left_out("degradation._projection#2")
        return None
