"""What a calculation was like, for the logs, without saying what was in it.

"A Weibull fit of 100-999 rows, some still running, 3 covariates, refused
after 12 s" is enough to chase most problems, and none of it is anyone's data.

    with log_facts.step("fit", model="weibull", rows=len(df)):
        ...

writes one line when the block ends: the step, its facts, how long it took and
how it ended (``done``, or ``failed`` with the exception's type). A step inside
another writes nothing of its own (a comparison makes hundreds of fits).

Only the keys in :data:`FACTS` are ever written, each only in its own shape:

* a **size** is written as a range (``100-999``), never the number;
* a **yes/no** is written only when it's yes;
* a **word** is written only when it's on that key's list (a distribution we
  ship, a file type we read); anything else becomes ``other``.

So nothing typed or uploaded by a person can get through, whatever a caller
passes. :func:`clean` is applied again by the log's last step
(``structured_log.redact``). ``LOG_FACTS=false`` turns these lines off.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import logging
import os
import re
import time
from typing import Any, Callable, Iterator

logger = logging.getLogger("reliafy.step")

_SIZE, _FLAG = "size", "flag"

_BLOCKS = frozenset({"component", "input", "output", "knode", "junction", "series", "parallel", "standby",
                     "loadshare", "subsystem"})
_CALCULATIONS = frozenset({"availability", "sensitivity", "intervals", "alt_bounds", "measures", "calendar",
                           "test_plan", "joint_fit",
                           # fits beyond the life distributions
                           "repairable", "degradation", "wear", "accelerated_life",
                           # diagrams and trees
                           "mission", "fault_tree", "repair_availability",
                           # decisions
                           "replacement", "replacement_options", "failure_finding", "demonstration_test",
                           "compare", "prediction", "maintainability", "task_interval",
                           # forecasts
                           "quick_forecast", "fleet_forecast", "class_forecast", "position_forecast",
                           "asset_forecast"})
_SHEETS = frozenset({"history", "hierarchy", "parts", "item_classes", "conditions", "failure_reports", "rcm"})
_FILES = frozenset({"csv", "tsv", "txt", "xlsx", "xlsm", "xls", "json", "xml", "mdb", "accdb"})

#: Every fact that may be written, and its shape: a size, a yes/no, or the
#: words it may be.
FACTS: dict[str, Any] = {
    "model": None, "life_model": None,  # a model's id: see _models()
    "sheet": _SHEETS,
    "calculation": _CALCULATIONS, "blocks_used": _BLOCKS, "file": _FILES,
    "rows": _SIZE, "columns": _SIZE, "covariates": _SIZE, "blocks": _SIZE, "links": _SIZE,
    "simulations": _SIZE, "kilobytes": _SIZE, "phases": _SIZE, "units": _SIZE, "periods": _SIZE,
    "preview": _FLAG,
    "censored": _FLAG, "intervals": _FLAG, "truncated": _FLAG, "counts": _FLAG, "formula": _FLAG,
    "offset": _FLAG, "zero_inflated": _FLAG, "limited_failure": _FLAG, "fixed_parameters": _FLAG,
}
_BAND = re.compile(r"^(0|1|2-9|10{1,8}-9{2,9}|1000000000\+)$")
_RESULTS = frozenset({"done", "failed"})


def enabled() -> bool:
    return (os.environ.get("LOG_FACTS") or "true").strip().lower() not in ("false", "0", "no", "off")


def band(n: Any) -> str | None:
    """A count as a range: 0, 1, 2-9, 10-99, 100-999..."""
    try:
        n = int(n)
    except (TypeError, ValueError, OverflowError):
        return None
    if n < 0:
        return None
    if n < 2:
        return str(n)
    if n < 10:
        return "2-9"
    digits = len(str(n))
    return "1000000000+" if digits > 9 else f"1{'0' * (digits - 1)}-{'9' * digits}"


@functools.lru_cache(maxsize=1)
def _models() -> frozenset[str]:
    """The ids of the models the app ships (never a name a person gave one)."""
    from backend import (competing_risks, correlated_lives, degradation, joint, recurrent_models,
                         two_clocks, wear_process)
    from backend.fitting import BEST_ID, DISCRETE, DISTRIBUTIONS
    from backend.fitting.distributions import NONPARAMETRIC, REGRESSION_MODELS
    from backend.stats.alt.models import LIFE_MODELS
    from backend.stats.recurrent.models import MODELS as RECURRENT

    return frozenset({BEST_ID, competing_risks.NONPARAMETRIC_ID}).union(
        DISTRIBUTIONS, DISCRETE, NONPARAMETRIC, REGRESSION_MODELS, competing_risks.CR_MODELS,
        correlated_lives.FAMILIES, two_clocks.MODELS, RECURRENT, recurrent_models.EXTRA_MODELS, LIFE_MODELS,
        degradation.PATH_MODELS, degradation.PROCESS_PATHS, wear_process.PROCESSES, joint.PATHS)


def _word(key: str, value: Any) -> str:
    words = _models() if FACTS[key] is None else FACTS[key]
    return value if isinstance(value, str) and value in words else "other"


def clean(facts: Any) -> dict[str, Any]:
    """``facts`` with only known keys, each in its own shape. Safe to apply to
    its own output (a range stays that range)."""
    out: dict[str, Any] = {}
    for key, value in (facts.items() if isinstance(facts, dict) else ()):
        if key not in FACTS or value is None:
            continue
        shape = FACTS[key]
        if shape == _SIZE:
            size = value if isinstance(value, str) and _BAND.match(value) else \
                band(value) if not isinstance(value, str) else None
            if size is not None:
                out[key] = size
        elif shape == _FLAG:
            if value:  # a no isn't worth its space: a fact left out means no
                out[key] = True
        elif isinstance(value, (list, tuple, set, frozenset)):
            out[key] = sorted({_word(key, v) for v in value})
        else:
            out[key] = _word(key, value)
    return out


_inside: contextvars.ContextVar[bool] = contextvars.ContextVar("log_step", default=False)


@contextlib.contextmanager
def step(name: str, **facts: Any) -> Iterator[None]:
    """Log how a calculation went, once it has: see the module docstring."""
    if _inside.get() or not enabled():
        yield
        return
    token = _inside.set(True)
    started = time.perf_counter()
    failure: BaseException | None = None
    try:
        yield
    except BaseException as exc:
        failure = exc
        raise
    finally:
        _inside.reset(token)
        _write(name, facts, time.perf_counter() - started, failure)


def _write(name: str, facts: dict, seconds: float, failure: BaseException | None) -> None:
    try:
        extra = {"step": name, "facts": clean(facts), "duration_ms": round(seconds * 1000, 1),
                 "result": "failed" if failure is not None else "done"}
        if failure is None:
            logger.info("Step finished", extra=extra)
        else:
            # Type and place only, never the message (structured_log).
            logger.info("Step failed: %s", type(failure).__name__, extra={**extra, "failure": failure})
    except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
        pass


def logged(name: str, describe: Callable[..., dict]) -> Callable:
    """Decorator: :func:`step` round a function. ``describe`` gets the same
    arguments and gives the facts; if it can't, the line goes without them."""
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def run(*args: Any, **kwargs: Any) -> Any:
            if _inside.get() or not enabled():
                return fn(*args, **kwargs)
            try:
                facts = describe(*args, **kwargs)
            except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
                facts = {}
            with step(name, **facts):
                return fn(*args, **kwargs)
        return run
    return wrap


def fit_facts(distribution: str, df: Any, mapping: dict, covariates: Any = None, formula: Any = None,
              unit: Any = None, options: Any = None, covariate_units: Any = None) -> dict:
    """What a fit was asked to do (the arguments of ``fitting.fit``)."""
    m, opts = mapping or {}, options or {}
    return {"model": distribution, "rows": len(df), "columns": len(df.columns),
            "covariates": len(covariates or ()), "formula": bool(formula),
            "censored": bool(m.get("c")), "intervals": bool(m.get("xl") or m.get("xr")),
            "truncated": bool(m.get("tl") or m.get("tr")), "counts": bool(m.get("n")),
            "offset": bool(opts.get("offset")), "zero_inflated": bool(opts.get("zi")),
            "limited_failure": bool(opts.get("lfp")), "fixed_parameters": bool(opts.get("fixed"))}


def graph_facts(graph: Any, *_: Any, n_simulations: Any = None, **__: Any) -> dict:
    """A reliability block diagram's size and the kinds of block in it."""
    nodes = (graph or {}).get("nodes") or []
    return {"blocks": len(nodes), "links": len(graph.get("edges") or []),
            "blocks_used": [n.get("type") for n in nodes if isinstance(n, dict)], "simulations": n_simulations}


def _table_fit(calculation: str, df: Any, mapping: Any, model: Any = None, life_model: Any = None) -> dict:
    """Any other fit of a table: which kind, which model and how big."""
    return {"calculation": calculation, **fit_facts(model, df, mapping), "life_model": life_model}


# What each of these fits was asked to do: the first arguments are the fit's own.

def repairable_facts(df: Any, mapping: dict, model_id: str = "crow_amsaa", *_: Any, **__: Any) -> dict:
    return _table_fit("repairable", df, mapping, model_id)


def degradation_facts(df: Any, mapping: dict, threshold: Any = None, path: str = "best", *_: Any, **__: Any) -> dict:
    return _table_fit("degradation", df, mapping, path)


def wear_facts(df: Any, mapping: dict, threshold: Any, process: str, *_: Any, **__: Any) -> dict:
    return _table_fit("wear", df, mapping, process)


def accelerated_facts(df: Any, mapping: dict, stress_cols: list, distribution_id: str = "weibull",
                      life_model_id: str = "arrhenius", *_: Any, **__: Any) -> dict:
    return {**_table_fit("accelerated_life", df, mapping, distribution_id, life_model_id),
            "covariates": len(stress_cols or ())}


def mission_facts(db: Any, owner_id: Any, graph: Any, phases: Any = None, *_: Any, **__: Any) -> dict:
    return {"calculation": "mission", **graph_facts(graph), "phases": len(phases or ())}


def intervals_facts(graph: Any, *_: Any, **__: Any) -> dict:
    return {"calculation": "intervals", **graph_facts(graph)}


def repair_availability_facts(graph: Any, *_: Any, **__: Any) -> dict:
    return {"calculation": "repair_availability", **graph_facts(graph)}


def only(calculation: str) -> Callable[..., dict]:
    """``describe`` for a calculation whose arguments say nothing worth logging."""
    return lambda *_, **__: {"calculation": calculation}


def sheet(kind: str, at: int = 1, preview: bool = True) -> Callable[..., dict]:
    """``describe`` for an import: which kind of sheet, how many rows (argument
    number ``at``) and whether it was only checked (``dry_run``, ``preview``
    when the caller doesn't say)."""
    def describe(*args: Any, **kwargs: Any) -> dict:
        rows: Any = args[at] if len(args) > at else kwargs.get("rows")
        if isinstance(rows, dict):  # a workbook: every sheet's rows
            rows = [r for part in rows.values() if isinstance(part, list) for r in part]
        dry = args[at + 1] if len(args) > at + 1 and isinstance(args[at + 1], bool) else kwargs.get("dry_run", preview)
        return {"sheet": kind, "rows": len(rows) if hasattr(rows, "__len__") else None, "preview": dry}
    return describe


def calculation_facts(kind: str, request: dict) -> dict:
    """A background calculation's kind and, for a diagram, its size."""
    request = request or {}
    graph = request.get("graph")
    sims = (request.get("options") or {}).get("n_simulations")
    return {"calculation": kind, **(graph_facts(graph, n_simulations=sims) if isinstance(graph, dict) else {})}
