"""Download as Python for Strategy's optimal replacement and failure-finding results (gap 3.4).

Like the test plans' download (test_plan_export.py), it takes the inputs the calculator was given: they are
checked by running the calculator (a bad input is refused in its own words), then the script rebuilds the
model with SurPyval and works the answer out with the same calls the app makes (RePyability's
``NonRepairable`` for the best age; the share of each interval the device sits failed for the test
interval), and prints the page's numbers as ``label: value`` lines. With the fit's covariance (a saved
model), the 90% two-sided interval on the answer is worked out the same way as the app's
(strategy_uncertainty.py), with the same seed, so the numbers match.
"""

from __future__ import annotations

import json
from typing import Optional

from backend.fitting import DISTRIBUTIONS, param_values, surpyval_extras
from backend.services import python_export as px
from backend.services import strategy as strategy_service
from backend.services import strategy_uncertainty as su
from backend.services.strategy import StrategyError

KINDS = ("optimal-replacement", "failure-finding")
_TITLES = {"optimal-replacement": "Optimal replacement", "failure-finding": "Failure-finding interval"}

#: The fields each calculator takes (its endpoint body); ``model_id`` and ``model_name`` name the saved model.
FIELDS = {
    "optimal-replacement": {"distribution_id", "params", "planned_cost", "unplanned_cost", "unit", "extras",
                            "use_per_year", "units", "current_interval", "covariance", "model_id", "model_name",
                            "position_id"},
    "failure-finding": {"distribution_id", "params", "target_availability", "unit", "extras", "test_duration",
                        "test_cost", "renewed_at_test", "covariance", "model_id", "model_name", "position_id"},
}

_LEAD = ("Exported from Reliafy. It works out the answer from the inputs you gave the",
         "calculator, with the same SurPyval and RePyability calls the app uses, and",
         "prints the numbers the page shows.")


def _model_lines(distribution_id: str, params: list, extras: Optional[dict], name: str) -> list[str]:
    entry = DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise StrategyError(f"'{distribution_id}' isn't a supported parametric distribution.")
    values = param_values(distribution_id, params)
    names = list(entry["dist"].parameter_names)
    import surpyval

    cls = getattr(entry["dist"], "name", None)
    if not cls or getattr(surpyval, cls, None) is not entry["dist"]:
        raise StrategyError(f"This model's distribution ({entry['name']}) can't be exported.")
    kw = surpyval_extras(extras)
    return [
        *px.comment(f"The life model: {name or entry['name']}, its parameters in SurPyval's order "
                    f"({', '.join(names)})."),
        f"DIST = surv.{cls}",
        f"PARAMS = {px.array(values)}",
        f"EXTRAS = {json.dumps(kw)}  # an offset, limited failure population or zero inflation, as fitted",
        "model = DIST.from_params(PARAMS, **EXTRAS)",
        "",
    ]


def _draw_lines(distribution_id: str, params: list, cov) -> list[str]:
    """The parameter draws behind the 90% interval (several parameters), exactly as the app makes them."""
    flags = su._positive(distribution_id)
    return [
        *px.comment(f"The fit's covariance: {su.DRAWS} parameter sets drawn from it, normal on the log scale for a "
                    "positive parameter (seed fixed, as the app's)."),
        f"COVARIANCE = np.array({json.dumps([[float(x) for x in row] for row in cov])})",
        f"POSITIVE = np.array({repr([bool(f) for f in flags[:len(cov)]])}) & (np.array(PARAMS) > 0)",
        "theta = np.where(POSITIVE, np.log(np.where(POSITIVE, PARAMS, 1.0)), PARAMS)",
        "jac = np.where(POSITIVE, 1.0 / np.where(POSITIVE, PARAMS, 1.0), 1.0)",
        f"rng = np.random.default_rng({su.SEED})",
        f"raw = rng.multivariate_normal(theta, COVARIANCE * np.outer(jac, jac), size={su.DRAWS}, method='cholesky')",
        "draws = np.where(POSITIVE, np.exp(raw), raw)",
        "",
    ]


def _one_ci(params: list) -> Optional[tuple[float, float]]:
    return su._one_param_ci(params)


def _replacement(body: dict, result: dict) -> list[str]:
    cp, cu = float(body["planned_cost"]), float(body["unplanned_cost"])
    lfp = surpyval_extras(body.get("extras")).get("lfp_p", 1.0) < 1.0
    unit = px.literal(result.get("unit") or "")
    lines = _model_lines(body["distribution_id"], body.get("params") or [], body.get("extras"),
                         body.get("model_name") or "")
    lines += [
        *px.comment("The costs: a planned replacement and one at a failure."),
        f"PLANNED_COST = {px.num(cp)}",
        f"UNPLANNED_COST = {px.num(cu)}",
        f"UNIT = {unit}",
        f"MIN_SAVING = {strategy_service._MIN_SAVING}  # below this share of run to failure's cost, no age pays",
        f"LIMITED_FAILURE_POPULATION = {lfp}  # some units never fail: run to failure costs nothing in the long run",
        "",
        "",
        "def best_age(m):",
        '    """The best replacement age (inf: run to failure is the minimum-cost policy) and its cost rate."""',
        "    nr = NonRepairable(m)",
        "    nr.set_costs_planned_and_unplanned(PLANNED_COST, UNPLANNED_COST)",
        "    t = float(np.ravel(nr.find_optimal_replacement())[0])",
        "    if not np.isfinite(t) or t <= 0 or LIMITED_FAILURE_POPULATION:",
        "        return math.inf, None",
        "    rate = float(np.ravel(nr.cost_rate(t))[0])",
        "    rtf = UNPLANNED_COST / float(np.ravel(m.mean())[0])",
        "    return (t, rate) if (rtf - rate) / rtf > MIN_SAVING else (math.inf, None)",
        "",
        "",
        "age, rate = best_age(model)",
        "rtf = 0.0 if LIMITED_FAILURE_POPULATION else UNPLANNED_COST / float(np.ravel(model.mean())[0])",
        'print_value("Optimal replacement age", age if np.isfinite(age) else None, UNIT)',
        'print_value("Cost rate at the optimum", rate)',
        'print_value("Run-to-failure cost rate", rtf)',
        'print_value("Cost rate vs run to failure", None if rate is None else (rate - rtf) / rtf)',
        "",
    ]
    if result.get("current"):
        lines += [
            *px.comment("The replacement age in use now: its cost rate, and the share above the lowest (the "
                        "optimum's, or run to failure's where no age pays)."),
            f"INTERVAL_NOW = {px.num(float(result['current']['interval']))}",
            "part = NonRepairable(model)",
            "part.set_costs_planned_and_unplanned(PLANNED_COST, UNPLANNED_COST)",
            "now = float(np.ravel(part.cost_rate(INTERVAL_NOW))[0])",
            "lowest = rtf if rate is None else rate",
            'print_value("Interval now", INTERVAL_NOW, UNIT)',
            'print_value("Cost rate now", now)',
            'print_value("Cost rate now, share above the lowest", (now - lowest) / lowest if lowest else None)',
            "",
        ]
    ci = result.get("optimal_time_interval")
    if ci and _one_ci(body.get("params") or []):
        lo, hi = _one_ci(body["params"])
        lines += [
            *px.comment("One parameter: the best age at each end of its 90% two-sided interval is the best age's "
                        "90% two-sided interval."),
            f"ends = sorted(best_age(DIST.from_params([v]))[0] for v in ({px.num(lo)}, {px.num(hi)}))",
            'print_interval("Best age, 90% two-sided", age, *[e if np.isfinite(e) else None for e in ends], UNIT)',
        ]
    elif ci and body.get("covariance"):
        lines += _draw_lines(body["distribution_id"], body["params"], body["covariance"])
        lines += [
            *px.comment("The best age for each set (inf where run to failure is the minimum), 5th to 95th percentile."),
            "ages = []",
            "for d in draws:",
            "    try:",
            "        ages.append(best_age(DIST.from_params(list(d)))[0])",
            "    except Exception:  # outside the distribution's support: no age",
            "        ages.append(math.inf)",
            "low, high = np.quantile(np.array(ages), [0.05, 0.95], method='inverted_cdf')",
            'print_interval("Best age, 90% two-sided", age, low if np.isfinite(low) else None, '
            "high if np.isfinite(high) else None, UNIT)",
            'print_value("Share of sets where run to failure is the minimum", np.mean(~np.isfinite(ages)))',
        ]
    return lines


def _ffi(body: dict, result: dict) -> list[str]:
    target = float(result["target_availability"])
    renewed = bool(result["renewed_at_test"])
    duration = float(result.get("test_duration") or 0.0)
    unit = px.literal(result.get("unit") or "")
    lines = _model_lines(body["distribution_id"], body.get("params") or [], body.get("extras"),
                         body.get("model_name") or "")
    lines += [
        *px.comment("The target: the share of the time the protective function must be available."),
        f"TARGET_AVAILABILITY = {px.num(target)}",
        f"RENEWED_AT_TEST = {renewed}  # True: each test renews the device; False: a working one is left as it was",
        f"TEST_DURATION = {px.num(duration)}  # off-line per test, counted as unavailable",
        f"UNIT = {unit}",
        "",
        "",
        "def unavailability(m, T):",
        '    """The share of an interval T the device sits failed and unnoticed (plus the test time)."""',
        "    if RENEWED_AT_TEST:",
        "        down, _ = quad(lambda t: float(np.ravel(m.ff(t))[0]), 0.0, T, limit=200, epsabs=0.0, epsrel=1e-10)",
        "        share = min(max(down / T, 0.0), 1.0)",
        "    else:",
        "        share = float(failure_finding(NonRepairable(m), T, test_cost=0.0, repair_cost=0.0, demand_rate=None,",
        "                                      consequence_cost=0.0).mean_unavailability)",
        "    return share + (TEST_DURATION / T if TEST_DURATION else 0.0)",
        "",
        "",
        "def test_interval(m):",
        '    """The longest interval that keeps the unavailability within the target."""',
        "    target = 1.0 - TARGET_AVAILABILITY",
        "    scale = float(np.ravel(m.mean())[0])",
        "    low = scale * (1e-12 if RENEWED_AT_TEST else 1e-3)",
        "    if TEST_DURATION:",
        "        best = minimize_scalar(lambda lt: unavailability(m, math.exp(lt)), method='bounded',",
        "                               bounds=(math.log(max(low, TEST_DURATION * 1.0001)), math.log(scale * 50)),",
        "                               options={'xatol': 1e-9})",
        "        low = math.exp(best.x)",
        "    high = scale",
        "    while unavailability(m, high) <= target:",
        "        high *= 2.0",
        "    return brentq(lambda t: unavailability(m, t) - target, low, high, xtol=1e-12 * max(high, 1.0), rtol=1e-12)",
        "",
        "",
        "interval = test_interval(model)",
        'print_value("Test interval", interval, UNIT)',
        'print_value("MTTF", float(np.ravel(model.mean())[0]), UNIT)',
        "",
    ]
    ci = result.get("interval_ci")
    if ci and _one_ci(body.get("params") or []):
        lo, hi = _one_ci(body["params"])
        lines += [
            *px.comment("One parameter: the interval at each end of its 90% two-sided interval is the test "
                        "interval's 90% two-sided interval."),
            f"ends = sorted(test_interval(DIST.from_params([v])) for v in ({px.num(lo)}, {px.num(hi)}))",
            'print_interval("Test interval, 90% two-sided", interval, ends[0], ends[1], UNIT)',
        ]
    elif ci and body.get("covariance"):
        flags = su._positive(body["distribution_id"])
        positive = repr([bool(f) for f in flags[:len(body["covariance"])]])
        lines += [
            *px.comment("The 90% two-sided interval by the Fisher-matrix (delta) method on log(interval): its "
                        "gradient in the log-parameters by central differences, through the fit's covariance."),
            f"COVARIANCE = np.array({json.dumps([[float(x) for x in row] for row in body['covariance']])})",
            f"POSITIVE = np.array({positive}) & "
            "(np.array(PARAMS) > 0)",
            "theta = np.where(POSITIVE, np.log(np.where(POSITIVE, PARAMS, 1.0)), PARAMS)",
            "jac = np.where(POSITIVE, 1.0 / np.where(POSITIVE, PARAMS, 1.0), 1.0)",
            "back = lambda t: np.where(POSITIVE, np.exp(t), t)  # noqa: E731",
            "grad = np.zeros(theta.size)",
            "for i in range(theta.size):",
            "    h = 1e-4 * max(1.0, abs(theta[i]))",
            "    up, down = theta.copy(), theta.copy()",
            "    up[i] += h",
            "    down[i] -= h",
            "    grad[i] = (math.log(test_interval(DIST.from_params(list(back(up)))))",
            "               - math.log(test_interval(DIST.from_params(list(back(down)))))) / (2 * h)",
            "sd = math.sqrt(grad @ (COVARIANCE * np.outer(jac, jac)) @ grad)",
            "log_tau = math.log(test_interval(DIST.from_params(list(back(theta)))))",
            f"z = {su._Z!r}  # 90% two-sided",
            'print_interval("Test interval, 90% two-sided", interval, math.exp(log_tau - z * sd), '
            "math.exp(log_tau + z * sd), UNIT)",
        ]
    return lines


def export_python(kind: str, body: dict) -> tuple[str, str]:
    """``(filename, source)``: the script for ``body`` (the calculator's inputs, with ``covariance`` when the
    model is a saved fit). Raises :class:`StrategyError` as the calculator does."""
    if kind not in KINDS:
        raise StrategyError(f"kind must be one of: {', '.join(KINDS)}.")
    body = dict(body or {})
    inputs = {k: v for k, v in body.items() if k not in ("model_id", "model_name", "position_id")}
    from backend.services import strategy_store

    store_kind = "optimal_replacement" if kind == "optimal-replacement" else "failure_finding"
    result = strategy_store.compute(store_kind, inputs)
    code = _replacement(body, result) if kind == "optimal-replacement" else _ffi(body, result)
    imports = ["import math", "", "import numpy as np", "import surpyval as surv",
               "from repyability.non_repairable import NonRepairable"]
    if kind == "failure-finding":
        imports += ["from repyability.maintenance import failure_finding",
                    "from scipy.integrate import quad", "from scipy.optimize import brentq, minimize_scalar"]
    head = px.header(_TITLES[kind], "a Strategy answer worked out with SurPyval and RePyability.",
                     unit=(result.get("unit") or "").strip(), needs_repyability=True, lead=_LEAD,
                     notes=[str(result.get("optimal_time_interval_note") or result.get("interval_ci_note") or "")])
    source = px.assemble(head, imports, [""], px.PRINT_HELPERS, ["", ""], code)
    name = body.get("model_name") or _TITLES[kind]
    return px.filename(f"{name} {_TITLES[kind].lower()}", kind.replace("-", "_")), source
