"""Download as Python for a saved degradation model.

The script embeds the readings the model was fitted to (item, time, reading:
the rows the app kept, after reading the columns as numbers), makes the same
``DegradationAnalysis.fit`` call the app made (path shape, threshold, life
distribution, population method), then prints the page's numbers: the
path's population means, the life distribution's parameters, the mean life,
and B1/B5/B10/B50 with the 90% one-sided lower bound and the 90% two-sided
band, read off the reliability curve on the same 200-point grid the page
reads them from.
"""

from __future__ import annotations

import pandas as pd

from backend import degradation as degradation_fit
from backend.fitting import DISTRIBUTIONS, FitError, surpyval_unit
from backend.services import datasets as datasets_service
from backend.services import python_export as px
from backend.units import unit_in_text


def _dist_name(distribution_id: str) -> str:
    entry = DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise FitError(f"This model's life distribution ('{distribution_id}') can't be exported.")
    name = getattr(entry["dist"], "name", None)
    import surpyval

    if not name or getattr(surpyval, name, None) is not entry["dist"]:
        raise FitError(f"This model's life distribution ({entry['name']}) can't be exported.")
    return name


def readings(db, doc) -> pd.DataFrame:
    """The rows the model was fitted to: ``item`` (text), ``time``, ``reading``."""
    dataset = datasets_service.get_dataset(db, doc.dataset_id, owner_id=doc.owner_id)
    if dataset is None:
        raise FitError("The data this model was fitted to has been deleted, so it can't be exported.")
    df = datasets_service.load_measurements(dataset)
    spec = doc.spec or {}
    mapping = spec.get("mapping") or {}
    x, y, i = degradation_fit.build_inputs(degradation_fit.without(df, mapping, spec.get("leave_out")), mapping)
    return pd.DataFrame({"item": i, "time": x, "reading": y})


def process_script(name: str, spec: dict, frame: pd.DataFrame) -> str:
    """The standalone script for a wear-process model (backend/wear_process.py): the same
    readings (with each item's start at (0, y0) when y0 is given, sign-flipped for a falling
    signal), the same ``GammaProcess`` / ``WienerProcess`` fit, then the page's numbers."""
    from backend import wear_process

    process = degradation_fit.PROCESS_PATHS[spec.get("path")]
    cls = "GammaProcess" if process == "gamma" else "WienerProcess"
    threshold = float(spec.get("threshold"))
    y0 = spec.get("y0")
    unit = unit_in_text(spec.get("unit") or "") or ""
    m_unit = (spec.get("measurement_unit") or "").strip()
    shown_unit = unit or "the model's time unit"
    sign = wear_process.direction(frame["time"].to_numpy(float), frame["reading"].to_numpy(float),
                                  frame["item"].to_numpy(), threshold)
    head = px.header(
        name or "Wear process model",
        f"a {wear_process.PROCESS_NAMES[process].split(' (')[0].lower()} wear model (wear that builds up in "
        "random steps until it reaches a limit).",
        unit=shown_unit,
        notes=[
            "The whole population shares two parameters, read off the steps between each item's readings. "
            "An item's life is the time its wear first reaches the limit from where it starts.",
            "Parameter intervals are 90% two-sided; the B-lives' bounds are 90% one-sided lower bounds "
            "(where the 90% upper bound on the chance of having reached the limit crosses the share).",
        ],
    )
    body = [
        "import io",
        "",
        "import numpy as np",
        "import pandas as pd",
        f"from surpyval.degradation import {cls}",
        "",
        *px.PRINT_HELPERS,
        "",
        "",
        *px.comment("The readings the model was fitted to: one row per reading, with the item it belongs "
                    f"to, the time it was taken (in {shown_unit}) and the value read"
                    + (f" (in {m_unit})." if m_unit else ".")),
        *px.csv_block("READINGS", frame),
        "",
        'data = pd.read_csv(io.StringIO(READINGS), dtype={"item": str})',
        "x = data['time'].to_numpy(dtype=float)",
        "y = data['reading'].to_numpy(dtype=float)",
        "i = data['item'].to_numpy()",
        f"THRESHOLD = {px.num(threshold)}  # the reading at which an item has failed" + (f", in {m_unit}" if m_unit else ""),
        f"Y0 = {px.num(float(y0)) if y0 is not None else None}  # a new part's reading (None: estimated)",
        f"SIGN = {sign}  # -1: the reading falls to the limit, so it is fitted as wear lost",
    ]
    if y0 is not None:
        body += [
            "# Every item starts new at Y0 at time 0: that first step counts too (unless it was read at 0).",
            "starts = [u for u in np.unique(i) if not np.any((i == u) & (x <= 0))]",
            "x = np.concatenate([x, np.zeros(len(starts))])",
            "y = np.concatenate([y, np.full(len(starts), Y0)])",
            "i = np.concatenate([i, np.array(starts, dtype=i.dtype)])",
        ]
    body += [
        "",
        f"model = {cls}.fit(x, SIGN * y, i, threshold=SIGN * THRESHOLD,",
        "                  y0=None if Y0 is None else SIGN * Y0)",
        f"UNIT = {unit!r}",
        "for name in model.parameter_names:",
        '    low, high = np.ravel(model.param_cb(name, alpha_ci=0.10, bound="two-sided"))',
        "    print_interval(name, getattr(model, name), low, high)",
        ("rate = model.alpha / model.beta  # mean wear per unit of time" if process == "gamma"
         else "rate = model.mu  # mean wear per unit of time"),
        'print_value("Mean wear rate", rate)',
        'print_value("Mean life", model.mean(), UNIT)',
        "",
        "# B-lives: when 50%, 10% and 1% have reached the limit, with the 90% one-sided lower bound:",
        "# where the 90% upper bound on F (the chance of having reached it) first crosses that share.",
        "hi = float(np.ravel(model.qf(np.array([0.995])))[0])",
        "fine = np.linspace(0.0, hi, 2000)",
        'f_up = np.ravel(model.cb(fine, on="ff", alpha_ci=0.10, bound="upper"))',
        "f_pt = np.ravel(model.ff(fine))",
        "# Where F is below 1e-9 the band is rounding noise: take the curve itself there.",
        "f_up = np.fmax.accumulate(np.where(np.isfinite(f_up) & (f_pt >= 1e-9), f_up, np.nan_to_num(f_pt)))",
        "",
        "",
        "def crossing(target):",
        "    for k in range(1, len(fine)):",
        "        a, b = f_up[k - 1], f_up[k]",
        "        if a < target <= b:",
        "            return fine[k - 1] + (target - a) / (b - a) * (fine[k] - fine[k - 1])",
        "    return None",
        "",
        "",
        "b50, b10, b1 = np.ravel(model.qf(np.array([0.5, 0.1, 0.01])))",
        'print_value("B50", b50, UNIT)',
        'print_bound("B10", b10, crossing(0.1), "lower", UNIT)',
        'print_bound("B1", b1, crossing(0.01), "lower", UNIT)',
    ]
    return px.assemble(head, body)


def python_script(name: str, spec: dict, frame: pd.DataFrame) -> str:
    """The standalone script for a degradation model fitted with ``spec`` to ``frame``."""
    spec = spec or {}
    if degradation_fit.is_process(spec):
        return process_script(name, spec, frame)
    dist = _dist_name(spec.get("distribution_id", "weibull"))
    path = spec.get("path", "best") or "best"
    population = spec.get("population_method", "moments") or "moments"
    threshold = float(spec.get("threshold"))
    unit = unit_in_text(spec.get("unit") or "") or ""
    m_unit = (spec.get("measurement_unit") or "").strip()
    shown_unit = unit or "the model's time unit"
    head = px.header(
        name or "Degradation model",
        "a degradation model (readings that wear towards a failure threshold).",
        unit=shown_unit,
        notes=[
            "Each item's readings are fitted with the same path shape; where an item's "
            "path crosses the threshold is its failure time (a 'pseudo' failure time). A "
            f"{dist} life distribution is then fitted to those times, and the B-lives are "
            "read off its reliability curve.",
        ],
    )
    body = [
        "import io",
        "",
        "import numpy as np",
        "import pandas as pd",
        "import surpyval",
        "from surpyval.degradation import DegradationAnalysis",
        "",
        *px.PRINT_HELPERS,
        "",
        "",
        *px.comment("The readings the model was fitted to: one row per reading, with the item it "
                    f"belongs to, the time it was taken (in {shown_unit}) and the value read"
                    + (f" (in {m_unit})." if m_unit else ".")),
        *px.csv_block("READINGS", frame),
        "",
        'data = pd.read_csv(io.StringIO(READINGS), dtype={"item": str})',
        "",
        "# The same fit the app made.",
        "model = DegradationAnalysis.fit(",
        '    data["time"].to_numpy(dtype=float),',
        '    data["reading"].to_numpy(dtype=float),',
        '    data["item"].to_numpy(),',
        f"    threshold={px.num(threshold)},  # the reading at which an item has failed"
        + (f", in {m_unit}" if m_unit else ""),
        f"    path={path!r},  # the shape of each item's path" + ("; 'best' picks it by AICc" if path == "best" else ""),
        f"    distribution=surpyval.{dist},  # the life distribution fitted to the crossing times",
        f"    population_method={population!r},",
        *([f"    unit={surpyval_unit(spec.get('unit'))!r},  # the time unit, as the app's model has"]
          if surpyval_unit(spec.get("unit")) else []),
        ")",
        "",
        f'UNIT = {unit!r}',
        'print(f"Path shape: {model.path_model.name}")',
        "",
        "# The population's path: the mean of each path parameter over the items.",
        'names = list(getattr(model.path_model, "parameter_names", [])) or [f"p{k + 1}" for k in range('
        "len(model.path_param_mean))]",
        "for pname, value in zip(names, np.asarray(model.path_param_mean, dtype=float)):",
        '    print_value(f"Path {pname}", value)',
        'print_value("Measurement variance", model.measurement_var)',
        "",
        "# The life distribution fitted to the times each item reaches the threshold.",
        "life = model.life_model",
        "for pname, value in zip(life.dist.parameter_names, np.atleast_1d(life.params)):",
        '    print_value(f"Life {pname}", value)',
        'print_value("Mean life", life.mean(), UNIT)',
        "",
        "# The population's reliability on the page's grid (0 to the time 99% have failed),",
        "# with its 90% two-sided band and its 90% one-sided lower bound.",
        "grid = np.linspace(0.0, float(life.qf(0.99)), 200)",
        "sf = np.asarray(model.sf(grid), dtype=float)",
        'band = np.asarray(model.cb(grid, on="sf", alpha_ci=0.10, bound="two-sided"), dtype=float)',
        'one_sided = np.asarray(model.cb(grid, on="sf", alpha_ci=0.10, bound="lower"), dtype=float).ravel()',
        "",
        "",
        "def steady(bound, lower):",
        '    """A bound with its rounding noise near R = 1 taken out, never rising with time."""',
        "    b = np.asarray(bound, dtype=float).copy()",
        "    flat = np.isfinite(sf) & (1.0 - sf < 1e-9)",
        "    b[flat] = sf[flat]",
        "    return np.fmax.accumulate(b[::-1])[::-1] if lower else np.fmin.accumulate(b)",
        "",
        "",
        "def time_at(curve, target):",
        '    """When ``curve`` first falls to ``target``, by straight lines between grid points."""',
        "    for k in range(1, len(grid)):",
        "        a, b = curve[k - 1], curve[k]",
        "        if not (np.isfinite(a) and np.isfinite(b)):",
        "            continue",
        "        if a >= target >= b:",
        "            f = 0.0 if a == b else (a - target) / (a - b)",
        "            return grid[k - 1] + f * (grid[k] - grid[k - 1])",
        "    return None",
        "",
        "",
        "band_lower, band_upper = steady(band[:, 0], True), steady(band[:, 1], False)",
        "life_lower = steady(one_sided, True)",
        "# A B-life: the time by which that share has reached the threshold.",
        "# Its lower bound is the cautious figure to plan with (90% one-sided).",
        'for label, share in (("B1", 0.01), ("B5", 0.05), ("B10", 0.10), ("B50", 0.50)):',
        "    value = time_at(sf, 1 - share)",
        '    print_bound(label, value, time_at(life_lower, 1 - share), "lower", UNIT)',
        '    print_interval(f"{label} band", value, time_at(band_lower, 1 - share), time_at(band_upper, 1 - share),'
        " UNIT)",
    ]
    return px.assemble(head, body)


def export_python(db, model, owners) -> tuple[str, str]:
    """``(filename, source)`` for a saved degradation model. ``owners`` is
    kept for the shared export signature (the data is read in the model's
    own scope, as its refit does)."""
    spec = model.spec or {}
    if spec.get("params_only"):
        return px.filename(model.name, "degradation_model"), params_script(model.name, spec)
    frame = readings(db, model)
    results = getattr(model, "results", None) or {}
    left = ((results.get("path_choice") or {}).get("left_out")) or []
    if spec.get("path", "best") in (None, "", "best") and left and (results.get("path_model") or {}).get("id"):
        # Best left out a shape whose path turned back before the threshold: the script fits the shape used.
        spec = {**spec, "path": results["path_model"]["id"]}
    return px.filename(model.name, "degradation_model"), python_script(model.name, spec, frame)


def params_script(name: str, spec: dict) -> str:
    """The script for a wear process typed in from its parameters: the same SurPyval model built
    from them (a falling signal counted as wear lost), then its time to the limit."""
    process = degradation_fit.PROCESS_PATHS[spec.get("path")]
    cls = "GammaProcessModel" if process == "gamma" else "WienerProcessModel"
    p = {q["name"]: float(q["value"]) for q in spec.get("params") or []}
    a, b = (p["alpha"], p["beta"]) if process == "gamma" else (p["mu"], p["sigma"])
    limit, start = float(spec.get("threshold")), float(spec.get("y0") or 0.0)
    sign = 1 if limit > start else -1
    unit = unit_in_text(spec.get("unit")) or "time"
    lines = [
        f'"""{name or "Wear process model"}: a {process} wear process typed in from its parameters.',
        "",
        "Needs: pip install surpyval",
        '"""',
        f"from surpyval.degradation import {cls}",
        "",
        f"SIGN = {sign}  # -1: a falling signal, counted as wear lost",
        f"model = {cls}({a!r}, {b!r}, SIGN * {limit!r}, y0=SIGN * {start!r})",
        "",
        f'print("Mean time to the limit ({unit}):", model.mean())',
        "for p in (0.5, 0.1, 0.01):",
        f'    print(f"B{{p * 100:g}} ({unit}):", float(model.qf([p])[0]))',
    ]
    return "\n".join(lines) + "\n"
