"""Confidence band on a non-repairable RBD's reliability from the uncertainty
in its fitted component models (RePyability 0.9's epistemic uncertainty).

A block that references a saved, maximum-likelihood fitted model carries that
fit's parameter uncertainty: each of ``n_draws`` draws gives it plausible
parameters from the fit's own covariance (surpyval's ``covariance()``), drawn by
RePyability's ``"fit"`` sampler on scales that keep every draw valid (log for
a positive parameter, logit for one in (0, 1)). An offset (3-parameter) fit's
draws are the library's refits to resampled data, each with its own offset, and
a limited-failure or zero-inflated fit's draws carry their own shares: every
draw is used as the library made it, never paired with the fitted offset. The system reliability is computed
exactly for every draw and the band is the equal-tailed percentile interval
over the draws, per time. The MTTF and B-lives get their intervals from the
same draws.

Why not ``NonRepairableRBD.sf_uncertainty`` directly: a Reliafy node is often
a *wrapper* around the fitted model — a series/parallel count block, a standby
arrangement, a nested sub-system — which that method can't redraw, and it
takes no what-if pins, conditional age or common-cause groups. So the draws
are made the same way (``repyability.rbd.uncertainty.draw_models``) and each
node is rebuilt per draw by the analysis' own builder, then the system is
evaluated with the same exact engine (``system_probability``), vectorised over
all draws at once. Everything that references the same saved model shares one
draw per iteration — RePyability's tuple semantics — whether those are two
blocks, the units of one parallel block, or a block inside a sub-system:
drawing them independently would understate the uncertainty, which is about
the one population's parameters.

A block on a saved life on hours and starts (``two_clock``, at the block's starts
per hour) draws its fit's own parameters, the scale, shape and starts weight ``k``
together from the fit's covariance (each on the log scale, a log-normal mean on its
own), and each draw is the plain distribution that draw's life at the block's rate
is in hours (``two_clocks.as_distribution``): the band carries the uncertainty in
``k`` as well as in the life.

A block on a saved constant rate (exponential) fit draws it from the exact chi-square bounds the
model's own page gives (``exact_exponential.RateSpread``), not from the covariance, whose bounds are
too narrow with few failures: four failures put the lower end 29% too high.

A saved model from a library rate record (NRC/INL) has no fit to draw from:
its source gives the failure rate as a gamma (or lognormal) across plants, and
each draw takes its rate from that (``rate_draws``); the block says so.

A block on a saved Bayesian update is its posterior predictive (see
``rbd_analysis.bayesian_life``); its draws are the posterior itself
(RePyability 0.17), each the plain distribution at a posterior point, so the
band over them is a *credible* band, and ``kind`` says "confidence",
"credible" or "mixed" as RePyability's ``band`` does.

A block on a saved regression (proportional-hazards / AFT ...) model, and a
load-sharing group (its units a saved AFT load-life model), draw the regression's
parameters from its covariance (RePyability's ``"fit"`` draws of a regression,
through ``repy_compat.regression_draws``, 0.17+), and each draw rebuilds the block
with the drawn regression in place of the fitted one: at the block's own
covariates, or the group's load. Every block on one saved regression shares each
draw, whatever its covariates. A load-sharing group is rebuilt per draw (each
~0.1 s for Weibull units: RePyability sets up its numerical reliability), so a
diagram with one uses fewer draws, as with standby blocks. A regression with no
covariance (a Cox model) stays fixed and says so.

A one-shot (per-demand) block on a saved per-demand fit draws its chance of working from its test
counts: ``n`` demands with ``f`` failures give draws from Beta(n - f, f + 1), the distribution whose
lower quantiles are the exact one-sided (Clopper-Pearson) lower bounds on that chance. So the band's
one-sided bound carries every block's evidence at once, and a block alone gets exactly its fit's own
bound. Every block on the same saved fit shares each draw. A zero-failure fit (point value 100%)
is drawn the same way. A chance typed by hand stays fixed and says so.

A condition-and-life (joint) block stays fixed at its unit's prediction, and
the result names each such block. SurPyval 0.32 can rebuild a joint model at
other parameters (so RePyability can draw one), but each drawn unit's
reliability is a numerical integral per time point, about a second a draw for
two blocks on this band's grids: far too slow at these draw counts.

Saved models persist their fitted surpyval model (with its covariance), so no
refit is needed; older saved models without it are refitted once from their
dataset by the existing refit-on-demand path and cached. Blocks with
hand-entered parameters, non-parametric models and condition-and-life blocks
stay fixed, and the result says which blocks carried uncertainty and why the
others didn't.
"""

from __future__ import annotations

import zlib
from typing import Any, Callable, Optional

import numpy as np

from backend import exact_exponential
from backend.fitting import DISTRIBUTIONS
from backend.levels import LIFE_BOUND
from backend.services import rbd_analysis as ra, rbd_one_shot
from repyability import UncertaintyResult
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.uncertainty import CONFIDENCE, CREDIBLE, GIVEN, band as band_kind, draw_models
from repyability.utils.wrappers import conditional_survival
from backend.optional import left_out

DEFAULT_LEVEL = 0.90  # two-sided, the app's rule (backend.levels); a request may ask for another
# Draws of every uncertain model. Cold/warm standby blocks are rebuilt per draw
# (each ~5-15 ms: RePyability prepares the switching integral), so diagrams with
# uncertain standby blocks use fewer draws to keep the band quick.
_MAX_DRAWS = 1000
_MIN_DRAWS = 200
_STANDBY_DRAW_BUDGET = 300  # draws x uncertain standby (and load-sharing) blocks
# Fixed seed: the same diagram gives the same band every time.
SEED = 20261
# Points on the long grid the per-draw MTTF / B-lives are integrated over.
_LIFE_POINTS = 1500
# Rough cap on the per-chunk array size (draws x times) handed to the engine.
_CHUNK_ELEMENTS = 2_000_000

# Why a block didn't carry uncertainty — shown to the user.
_HAND_ENTERED = "hand-entered parameters"
_DEGRADING = "a degrading block: its stages are held at their point values for now"
_REGRESSION = "regression (covariate) model — kept at its fitted curve"
_NONPARAMETRIC = "non-parametric model"
_JOINT = ("condition-and-life block — kept at its unit's prediction (drawing its joint model "
          "would take too long here)")
_LOADSHARE = "load-sharing group — kept at its fitted load-life model"
_STALE = ("its parameters differ from the saved model's current fit — "
          "re-pick the model to refresh them")
_UNREADABLE = "the saved model's fit couldn't be loaded"
_ONE_SHOT_HAND = "hand-entered chance per demand"
_ONE_SHOT_NO_COUNTS = "a chance per demand with no test counts to draw from"
# A one-shot block's spread: its chance per demand drawn from its test counts.
ONE_SHOT_COUNTS = ("chance per demand drawn from its test counts (its one-sided bound alone is the "
                   "exact Clopper-Pearson bound)")
# A library model's spread: the rate drawn from the source's distribution across plants.
SOURCE_SPREAD = ("failure rate drawn from the source's spread across plants (a library record's gamma), "
                 "not a fit's confidence")


class _SavedDraws:
    """The draws of one saved fitted model, shared by every block using it."""

    def __init__(self, model_id: str, live, params: list, from_source: bool = False,
                 extras: Optional[list] = None, kind: str = CONFIDENCE, two_clock: bool = False):
        self.model_id = model_id
        self.live = live
        self.params = params  # n_draws parameter vectors (dist param order)
        self.from_source = from_source  # drawn from a library record's spread, not a fit
        # What drawing it makes of the band (RePyability's words): "confidence" from a fit's
        # covariance, "credible" from a Bayesian update's posterior, "given" from a source's spread.
        self.kind = GIVEN if from_source else kind
        # Per draw, the offset / LFP / zero-inflation shares the draw itself carries
        # (Reliafy's names: gamma, p, f0); None where the model has none.
        self.extras = extras
        # A life on hours and starts: ``params`` are the whole fit's (the distribution's, then k),
        # turned into a block's life at its own rate per draw (``_drawn_two_clock``).
        self.two_clock = two_clock


class _RefitDraws:
    """The draws of one saved regression model (a regression block's, or a load-sharing group's
    load-life model), shared by every block using it: ``models`` holds one drawn regression per
    draw, put in place of the fitted one when each block is rebuilt (``_resolver_at``)."""

    kind = CONFIDENCE
    from_source = False

    def __init__(self, model_id: str, entry: dict, models: list):
        self.model_id = model_id
        self.entry = entry
        self.models = models


def _resolver_at(resolve_model, refits: dict, i: int):
    """``resolve_model`` with draw ``i`` of each regression in ``refits`` (model id ->
    ``_RefitDraws``) in place of its fitted model."""
    def resolve(model_id):
        got = refits.get(model_id)
        if got is not None:
            return {**got.entry, "model": got.models[i]}
        return resolve_model(model_id) if resolve_model else None

    return resolve


def _two_clock_draws(model_id: str, live, n: int, rng):
    """``n`` draws of a two-clock fit's parameters (the distribution's, then ``k``) from its
    covariance, each on the log scale (a log-normal's ``mu`` on its own, and a ``k`` fitted at
    0 on its own, kept at 0 or more), as ``_SavedDraws``; or a reason string."""
    from backend.fitting import _covariance_of

    if getattr(live.dist, "name", None) not in ("Weibull", "Exponential", "LogNormal"):
        return "a life on hours and starts of this family isn't drawn yet"
    cov = _covariance_of(live)
    centre = np.asarray(live.params, dtype=float)
    if cov is None or cov.shape != (len(centre), len(centre)) or not np.all(np.isfinite(cov)):
        return "no parameter covariance (not a maximum-likelihood fit)"
    names = list(live.parameter_names)
    logged = np.array([name != "mu" and value > 0 for name, value in zip(names, centre)])
    slope = np.where(logged, 1.0 / np.where(logged, centre, 1.0), 1.0)
    scaled = cov * np.outer(slope, slope)
    z = rng.multivariate_normal(np.where(logged, np.log(np.where(logged, centre, 1.0)), centre),
                                scaled, size=n, method="eigh")
    values = np.where(logged, np.exp(z), z)
    values[:, names.index("k")] = np.maximum(values[:, names.index("k")], 0.0)
    return _SavedDraws(model_id, live, [list(row) for row in values], two_clock=True)


def _drawn_two_clock(block: dict, live, params: list, where: str) -> dict:
    """A two-clock block as the plain model its drawn life is in hours at the block's rate."""
    from backend import two_clocks
    from backend.services import rbd_two_clocks

    names = list(live.parameter_names)
    rate = rbd_two_clocks.rate_of(block, where, two_clocks.words_of(live))
    k = float(params[names.index("k")])
    dist = two_clocks.distribution_in_hours(live.dist.name, names[:-1], params[:-1], 1.0 + k * rate)
    return {"source": "params", **dist}


def _draw_extras(live, drawn) -> Optional[dict]:
    """The extra fitted quantities of one draw, in Reliafy's stored names: an
    offset fit's draw is a refit with its own ``gamma`` (RePyability 0.17), and
    an LFP or zero-inflated fit's draw its own ``p`` / ``f0``. None when the
    fitted model has none of them."""
    out = {}
    if getattr(live, "offset", False) or getattr(drawn, "offset", False):
        out["gamma"] = float(getattr(drawn, "gamma"))
    if getattr(live, "lfp", False) or getattr(drawn, "lfp", False):
        out["p"] = float(getattr(drawn, "lfp_p"))
    if getattr(live, "zi", False) or getattr(drawn, "zi", False):
        out["f0"] = float(getattr(drawn, "f0"))
    return out or None


def rate_draws(rate: dict, n: int, rng) -> Optional[np.ndarray]:
    """``n`` failure rates drawn from a library model's rate distribution
    (``rate_uncertainty``: a gamma with shape and rate, or a lognormal with mu
    and sigma of the log rate), in the model's time unit; None for any other."""
    try:
        if rate.get("distribution") == "gamma":
            shape, beta = float(rate["shape"]), float(rate["rate"])
            if shape > 0 and beta > 0:
                return rng.gamma(shape, 1.0 / beta, n)
        if rate.get("distribution") == "lognormal":
            sigma = float(rate["sigma"])
            if sigma > 0:
                return np.exp(rng.normal(float(rate["mu"]), sigma, n))
    except (KeyError, TypeError, ValueError):
        return None
    return None


class _Collector:
    """Resolves saved models to their draws, once per model id, and records
    which blocks are uncertain and which stay fixed (and why)."""

    def __init__(self, resolve_model, n_draws: int, seed: int):
        self.resolve_model = resolve_model
        self.n_draws = n_draws
        self.seed = seed
        self._cache: dict[str, Any] = {}  # model id -> _SavedDraws | reason
        self.uncertain: list[dict] = []
        self.fixed: list[dict] = []

    def draws(self, model_id: str, label: str):
        """``_SavedDraws`` for a saved model, or a reason string."""
        if model_id not in self._cache:
            self._cache[model_id] = self._load(model_id, label)
        return self._cache[model_id]

    def one_shot(self, model: dict):
        """``n_draws`` chances of working per demand for a one-shot block on a saved per-demand fit,
        drawn from its test counts (Beta(n - f, f + 1)), shared by every block on the same fit; or
        a reason string."""
        bound = model.get("bound") or {}
        try:
            n, f = int(bound["demands"]), int(bound["failures"])
        except (KeyError, TypeError, ValueError):
            return _ONE_SHOT_NO_COUNTS if model.get("source") in ("saved", "library") else _ONE_SHOT_HAND
        if not (n > 0 and 0 <= f < n):
            return _ONE_SHOT_NO_COUNTS
        key = ("one_shot", model.get("modelId") or model.get("model_id") or f"{n}/{f}", n, f)
        if key not in self._cache:
            rng = np.random.default_rng([self.seed, zlib.crc32(f"{key[1]}:{n}:{f}".encode())])
            # Successes n - f, failures f + 1: its (1 - C) quantile is the Clopper-Pearson one-sided
            # lower bound at confidence C. A draw is never 0 (a chance of working must be above 0).
            draws = np.clip(rng.beta(n - f, f + 1, self.n_draws), np.finfo(float).tiny, 1.0)
            self._cache[key] = draws
        return self._cache[key]

    def refits(self, model_id: str, label: str):
        """``_RefitDraws`` for a saved regression model, or a reason string."""
        key = ("regression", model_id)
        if key not in self._cache:
            self._cache[key] = self._load_regression(model_id, label)
        return self._cache[key]

    def _load_regression(self, model_id: str, label: str):
        from backend.services import repy_compat

        if self.resolve_model is None:
            return _UNREADABLE
        try:
            entry = self.resolve_model(model_id)
        except Exception:  # noqa: BLE001 - a refit that fails leaves it fixed
            left_out("rbd_uncertainty._load_regression")
            entry = None
        live = (entry or {}).get("model")
        if live is None:
            return _UNREADABLE
        rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
        try:
            models = repy_compat.regression_draws(live, self.n_draws, rng, label)
        except ValueError as exc:
            return str(exc).split(": ", 1)[-1]
        except Exception:  # noqa: BLE001 - a model RePyability can't draw stays fixed
            left_out("rbd_uncertainty._load_regression#2")
            return "its regression model's parameters couldn't be drawn"
        return _RefitDraws(model_id, entry, models)

    def _load(self, model_id: str, label: str):
        if self.resolve_model is None:
            return _UNREADABLE
        try:
            entry = self.resolve_model(model_id)
        except Exception:  # noqa: BLE001 - a refit that fails leaves it fixed
            left_out("rbd_uncertainty._load")
            entry = None
        live = (entry or {}).get("model")
        from backend import two_clocks

        if two_clocks.is_model(live):
            # A life on hours and starts: its own draws, of k too (``_two_clock_draws``).
            rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
            return _two_clock_draws(model_id, live, self.n_draws, rng)
        from backend.services import bayes_life

        fit = bayes_life.bayesian_fit(live)
        if fit is not None:
            # A Bayesian update: its draws are its posterior itself (RePyability 0.17), each the plain
            # distribution at a posterior point, so the band is a credible band.
            from repyability import PosteriorPredictive

            rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
            try:
                models = draw_models(PosteriorPredictive(fit), "fit", self.n_draws, rng, label)
            except ValueError as exc:
                return str(exc).split(": ", 1)[-1]
            params = [list(np.atleast_1d(np.asarray(m.params, dtype=float))) for m in models]
            extras = [_draw_extras(m, m) for m in models]
            return _SavedDraws(model_id, live, params, kind=CREDIBLE,
                               extras=extras if any(e is not None for e in extras) else None)
        if live is None or not hasattr(getattr(live, "dist", None), "from_params"):
            return _UNREADABLE
        rate = (entry or {}).get("rate_uncertainty")
        if rate and getattr(live.dist, "name", None) == "Exponential":
            # A library model (NRC/INL): the source gives the failure rate as a distribution across
            # plants; each draw takes a rate from it, not from a fit's covariance.
            rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
            draws = rate_draws(rate, self.n_draws, rng)
            if draws is not None:
                return _SavedDraws(model_id, live, [[float(v)] for v in draws], from_source=True)
        exact = exact_exponential.life_data(live)
        if exact:
            # A constant rate: drawn so that a block alone gets its model's own exact (chi-square) bounds.
            rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
            return _SavedDraws(model_id, live,
                               [[float(v)] for v in exact_exponential.RateSpread(exact).draws(self.n_draws, rng)])
        from backend.fitting import _covariance_of

        if _covariance_of(live) is None:
            return "no parameter covariance (not a maximum-likelihood fit)"
        # Per-model seed: adding or removing another block never changes this
        # model's draws.
        rng = np.random.default_rng([self.seed, zlib.crc32(model_id.encode())])
        try:
            models = draw_models(live, "fit", self.n_draws, rng, label)
        except ValueError as exc:
            return str(exc).split(": ", 1)[-1]
        params = [list(np.atleast_1d(np.asarray(m.params, dtype=float))) for m in models]
        extras = [_draw_extras(live, m) for m in models]
        return _SavedDraws(model_id, live, params,
                           extras=extras if any(e is not None for e in extras) else None)


def _saved_id(model: Optional[dict]) -> Optional[str]:
    if not model or model.get("source") != "saved":
        return None
    return model.get("modelId") or model.get("model_id")


def _matches(model: dict, live) -> bool:
    """Whether a block's stored parameters are its saved model's current fit
    (a block keeps the parameters it was given when the model was picked)."""
    entry = DISTRIBUTIONS.get(model.get("distribution_id"))
    if entry is None:
        return False
    dist = entry["dist"]
    if live.dist is not dist and getattr(live.dist, "name", None) != getattr(dist, "name", ""):
        return False
    # A block converted to the diagram's unit is compared on the parameters it had in the fit's.
    own = (model.get("converted") or {}).get("params") if model.get("converted") else model.get("params")
    by_name = {p.get("name"): p.get("value") for p in (own or [])}
    names = list(getattr(dist, "parameter_names", []) or [])
    try:
        values = [float(by_name[n]) for n in names]
    except (KeyError, TypeError, ValueError):
        return False
    fitted = np.atleast_1d(np.asarray(live.params, dtype=float))
    return len(values) == len(fitted) and np.allclose(values, fitted, rtol=1e-6, atol=0.0)


def _drawn_model(model: dict, params: list, extras: Optional[dict] = None) -> dict:
    """The block's non-repairable model with draw ``params`` in place of its
    own, and the draw's own offset / shares (``extras``) where it has them. A
    draw is in the saved fit's unit: for a block converted to the diagram's
    unit it is converted the same way (``model_units``)."""
    from backend.services import model_units

    dist = DISTRIBUTIONS[model["distribution_id"]]["dist"]
    names = list(getattr(dist, "parameter_names", []) or [])
    conv = model.get("converted")
    wrap = bool(conv) and not model_units.scalable(model["distribution_id"])
    if conv and not wrap:
        params, extras = model_units.draw_in_unit(model, model["distribution_id"], params, extras)
    drawn = {
        "source": "params",
        "distribution_id": model["distribution_id"],
        "params": [{"name": n, "value": float(v)} for n, v in zip(names, params)],
        "extras": {**(model.get("extras") or {}), **extras} if extras else model.get("extras"),
    }
    if wrap:  # no parameter rule (the 0-to-1 beta): the draw is read on the diagram's clock
        drawn["converted"] = {**conv, "wrap": True}
    return drawn


def _model_slots(node: dict) -> list[tuple]:
    """Where in ``data`` the node's non-repairable models sit (paths: a key,
    or a standby unit's list and index, :func:`rbd_standby.model_paths`)."""
    ntype = node.get("type")
    if ntype in ("component", "series", "parallel"):
        return [("model",)]
    if ntype == "standby":
        from backend.services import rbd_standby

        return rbd_standby.model_paths(node.get("data") or {}) or [("model",)]
    return []


def _slot(data: dict, path: tuple):
    from backend.services import rbd_standby

    return rbd_standby.get_path(data, path)


def _is_slow_standby(node: dict) -> bool:
    if node.get("type") != "standby":
        return False
    try:
        return ra._standby_dormancy(node.get("data") or {}, "") < 1.0
    except ra.AnalysisError:
        return False


class _DrawnRbd:
    """A built RBD whose uncertain nodes have one model per draw.

    ``drawn`` maps node id -> a list of per-draw node reliabilities, or a
    nested ``_DrawnRbd`` for a sub-system containing uncertain blocks. Every
    other node keeps its own reliability.
    """

    def __init__(self, rbd, drawn: dict, working=frozenset(), broken=frozenset(), ages=None):
        self.rbd = rbd
        self.drawn = drawn
        self.working = set(working)
        self.broken = set(broken)
        # As of now (#173): blocks that have run some time, conditioned on it.
        self.ages = dict(ages or {})

    def _node_sf(self, node, model, times: np.ndarray) -> np.ndarray:
        age = self.ages.get(node)
        if age:
            out = np.asarray(conditional_survival(model, times, age), dtype=float)
            return np.clip(np.nan_to_num(out), 0.0, 1.0)
        return np.asarray(model.sf(times), dtype=float)

    def sf(self, times: np.ndarray, lo: int, hi: int) -> np.ndarray:
        """System reliability of draws ``lo:hi`` at ``times``: ``(hi-lo, T)``."""
        n, T = hi - lo, len(times)
        probs: dict = {}
        for node, model in self.rbd.reliabilities.items():
            if node in self.working:
                probs[node] = np.ones(n * T)
            elif node in self.broken:
                probs[node] = np.zeros(n * T)
            elif isinstance(model := self.drawn.get(node, model), _DrawnRbd):
                probs[node] = model.sf(times, lo, hi).reshape(-1)
            elif isinstance(model, list):
                probs[node] = np.concatenate([
                    np.broadcast_to(self._node_sf(node, m, times), (T,))
                    for m in model[lo:hi]
                ])
            else:
                probs[node] = np.tile(
                    np.broadcast_to(self._node_sf(node, model, times), (T,)), n
                )
        if self.rbd.ccf_groups:
            out = self.rbd._ccf_system_probability(probs, self.working, self.broken, "p")
        else:
            out = self.rbd.system_probability(probs)
        return np.asarray(out, dtype=float).reshape(n, T)


def _draw_graph(
    graph: dict,
    rbd,
    collector: _Collector,
    n: int,
    resolve_subsystem,
    resolve_model,
    covariates,
    prefix: str = "",
    working=frozenset(),
    broken=frozenset(),
    visited=frozenset(),
    ages=None,
) -> Optional[_DrawnRbd]:
    """Rebuild each uncertain node of ``graph`` once per draw. Returns None
    when no node in it (or its sub-systems) carries uncertainty."""
    by_id = {nd.get("id"): nd for nd in graph.get("nodes") or []}
    drawn: dict = {}
    for nid, base in rbd.reliabilities.items():
        node = by_id.get(nid)
        if node is None or nid in working or nid in broken:
            continue
        ntype = node.get("type")
        data = node.get("data") or {}
        label = prefix + (data.get("label") or str(nid))
        if ntype == "subsystem":
            ref = data.get("rbd") or {}
            sub_graph = resolve_subsystem(ref["id"]) if (resolve_subsystem and ref.get("id")) else None
            if sub_graph is None or ref["id"] in visited:
                continue
            sub = _draw_graph(
                sub_graph, base, collector, n, resolve_subsystem, resolve_model,
                covariates, prefix=f"{label} › ", visited=visited | {ref["id"]},
            )
            if sub is not None:
                drawn[nid] = sub
            continue
        refits: dict[str, _RefitDraws] = {}
        if ntype == "loadshare":
            ls_model = data.get("model") or {}
            ls_id = ls_model.get("modelId") or ls_model.get("model_id")
            got = collector.refits(ls_id, label) if ls_id else _HAND_ENTERED
            if not isinstance(got, _RefitDraws):
                collector.fixed.append({"id": nid, "label": label, "reason": f"{_LOADSHARE} ({got})"})
                continue
            refits[ls_id] = got
            with ra.in_unit(graph.get("unit")):
                drawn[nid] = [ra._node_reliability(node, None, set(), _resolver_at(resolve_model, refits, i),
                                                   covariates)[0] for i in range(n)]
            collector.uncertain.append({"id": nid, "label": label,
                                        "models": [ls_model.get("name") or "saved load-life model"],
                                        "model_ids": [ls_id], "kind": CONFIDENCE})
            continue
        if ntype in ("component", "series", "parallel") and rbd_one_shot.is_one_shot(data.get("model")):
            # Before the PerfectReliability skip: a zero-failure fit's point value is 100%, but its
            # test counts still bound it.
            model = data["model"]
            got = collector.one_shot(model)
            if isinstance(got, str):
                collector.fixed.append({"id": nid, "label": label, "reason": got})
                continue
            plain = {k: v for k, v in model.items() if k != "bound"}
            with ra.in_unit(graph.get("unit")):
                drawn[nid] = [ra._node_reliability({**node, "data": {**data, "model": {**plain, "reliability": float(r)}}},
                                                   None, set(), resolve_model, covariates)[0] for r in got]
            collector.uncertain.append({"id": nid, "label": label, "models": [model.get("name") or "saved per-demand fit"],
                                        "model_ids": [i for i in [model.get("modelId") or model.get("model_id")] if i],
                                        "kind": CONFIDENCE, "from_counts": ONE_SHOT_COUNTS})
            continue
        slots = _model_slots(node)
        if not slots or base is PerfectReliability:
            continue  # voting gates / placeholders: nothing to draw
        swaps: dict[tuple, _SavedDraws] = {}
        reasons: list[str] = []
        for slot in slots:
            model = _slot(data, slot)
            if not model:
                continue
            kind = model.get("kind")
            model_id = _saved_id(model)
            if kind == "regression" and model_id is not None:
                got = collector.refits(model_id, label)
                if isinstance(got, _RefitDraws):
                    refits[model_id] = got
                else:
                    reasons.append(f"{_REGRESSION} ({got})")
            elif kind == "regression":
                reasons.append(_REGRESSION)
            elif kind == "nonparametric":
                reasons.append(_NONPARAMETRIC)
            elif kind == "joint":
                reasons.append(_JOINT)
            elif kind == "degrading":
                reasons.append(_DEGRADING)
            elif model_id is None:
                reasons.append(_HAND_ENTERED)
            else:
                got = collector.draws(model_id, label)
                if not isinstance(got, _SavedDraws):
                    reasons.append(got)
                elif got.two_clock != (kind == "two_clock"):
                    reasons.append(_UNREADABLE)
                elif not got.two_clock and got.kind != CREDIBLE and not _matches(model, got.live):
                    reasons.append(_STALE)
                else:
                    swaps[slot] = got
        if not swaps and not refits:
            reason = reasons[0] if reasons else _HAND_ENTERED
            collector.fixed.append({"id": nid, "label": label, "reason": reason})
            continue
        models = []
        for i in range(n):
            new_data = dict(data)
            for slot, saved in swaps.items():
                from backend.services import rbd_standby

                if saved.two_clock:
                    rbd_standby.set_path(new_data, slot, _drawn_two_clock(
                        _slot(data, slot), saved.live, saved.params[i], label))
                    continue
                rbd_standby.set_path(new_data, slot, _drawn_model(
                    _slot(data, slot), saved.params[i], saved.extras[i] if saved.extras else None))
            node_i = {**node, "data": new_data}
            resolve_i = _resolver_at(resolve_model, refits, i) if refits else resolve_model
            rel, _ = ra._node_reliability(node_i, None, set(), resolve_i, covariates)
            models.append(rel)
        drawn[nid] = models
        used = [*swaps.values(), *refits.values()]
        named = [slot for slot in slots if (_slot(data, slot) or {}) and (
            slot in swaps or _saved_id(_slot(data, slot)) in refits)]
        entry = {"id": nid, "label": label,
                 "models": sorted({(_slot(data, slot).get("name") or "saved model") for slot in named}),
                 "model_ids": sorted({s.model_id for s in used}),
                 "kind": band_kind(s.kind for s in used)}
        if any(s.from_source for s in used):
            entry["from_source"] = SOURCE_SPREAD
        if reasons:  # e.g. a standby spare with hand-entered parameters
            entry["partly_fixed"] = reasons[0]
        collector.uncertain.append(entry)
    if not drawn:
        return None
    return _DrawnRbd(rbd, drawn, working, broken, ages)


def _count_slow_standby(graph: dict, resolve_subsystem, visited=frozenset()) -> int:
    """Uncertain-looking cold/warm standby blocks, sub-systems included."""
    count = 0
    for node in graph.get("nodes") or []:
        data = node.get("data") or {}
        if node.get("type") == "subsystem":
            ref = (data.get("rbd") or {}).get("id")
            if ref and resolve_subsystem and ref not in visited:
                sub = resolve_subsystem(ref)
                if sub:
                    count += _count_slow_standby(sub, resolve_subsystem, visited | {ref})
        elif _is_slow_standby(node) and any(
            _saved_id(_slot(data, s)) for s in _model_slots(node)
        ):
            count += 1
        elif node.get("type") == "loadshare":
            # Rebuilt per draw too, and slower (its numerical reliability set up each time, ~0.1 s):
            # it takes the fewest draws.
            count += 2
    return count


def n_draws_for(graph: dict, resolve_subsystem=None) -> int:
    """Draws for a diagram: the maximum, fewer with uncertain standby blocks."""
    slow = _count_slow_standby(graph, resolve_subsystem)
    if not slow:
        return _MAX_DRAWS
    return max(_MIN_DRAWS, min(_MAX_DRAWS, _STANDBY_DRAW_BUDGET // slow))


def _evaluate(drawn: _DrawnRbd, times: np.ndarray, n: int) -> np.ndarray:
    """Per-draw system reliability at ``times``, in chunks of draws."""
    per = max(1, _CHUNK_ELEMENTS // max(len(times), 1))
    parts = [drawn.sf(times, lo, min(n, lo + per)) for lo in range(0, n, per)]
    return np.vstack(parts)


def _conditional(drawn: _DrawnRbd, t: np.ndarray, s: float, n: int) -> np.ndarray:
    """Per-draw ``R(t | s) = R(s + t) / R(s)`` (just ``R(t)`` when s = 0)."""
    if s <= 0:
        return np.clip(_evaluate(drawn, t, n), 0.0, 1.0)
    sf = _evaluate(drawn, np.concatenate([[s], s + t]), n)
    at_s, later = sf[:, :1], sf[:, 1:]
    with np.errstate(all="ignore"):
        out = np.where(at_s > 0, later / at_s, 0.0)
    return np.clip(np.where(np.isfinite(out), out, 0.0), 0.0, 1.0)


def _life_grid(drawn: _DrawnRbd, base_hi: float, s: float, n: int) -> np.ndarray:
    """A grid long enough for (nearly) every draw's reliability to decay,
    like the point MTTF's extension of the horizon (up to 256x)."""
    probe = np.geomspace(base_hi * 1e-3, base_hi * 256.0, 64)
    sf = _conditional(drawn, probe, s, n)
    dead = sf < 1e-4
    ends = np.where(dead.any(axis=1), probe[np.argmax(dead, axis=1)], probe[-1])
    t_end = max(float(np.percentile(ends, 99.0)), base_hi)
    return np.linspace(0.0, t_end, _LIFE_POINTS)


def _b_lives(grid: np.ndarray, sf: np.ndarray, frac: float) -> np.ndarray:
    """Per-draw time by which ``frac`` of systems have failed (inf if the
    draw never gets there on the grid), interpolated like the point B-life."""
    target = 1.0 - frac
    below = sf <= target
    hit = below.any(axis=1)
    i = np.argmax(below, axis=1)
    out = np.full(sf.shape[0], np.inf)
    rows = np.nonzero(hit)[0]
    for r in rows:
        k = i[r]
        if k == 0:
            out[r] = grid[0]
            continue
        s0, s1 = sf[r, k - 1], sf[r, k]
        f = 0.0 if s1 == s0 else (s0 - target) / (s0 - s1)
        out[r] = grid[k - 1] + f * (grid[k] - grid[k - 1])
    return out


def _interval(values: np.ndarray, level: float, life: bool = False) -> dict:
    """Equal-tailed interval over draws; an end beyond the grid is None.

    A life (``life``: the MTTF, a B-life, the design life) also gets
    ``bound``: its one-sided lower bound at ``level`` — the draws' lower
    ``1 - level`` quantile, so "at least this long, 90% sure" — the rule
    every life in the app follows (:mod:`backend.levels`)."""
    tail = 50.0 * (1.0 - level)
    lo, hi = np.percentile(values, [tail, 100.0 - tail], method="inverted_cdf")

    def clean(v):
        return float(v) if np.isfinite(v) else None

    out = {"lower": clean(lo), "upper": clean(hi)}
    if life:
        out["bound"] = clean(np.percentile(values, 100.0 * (1.0 - level), method="inverted_cdf"))
        out["bound_side"] = LIFE_BOUND
    return out


def sf_bound(drawn, level: float) -> list:
    """The one-sided lower bound at ``level`` on the reliability at each time, from RePyability's
    summary of its draws (``drawn``, an ``UncertaintyResult``): the draws' ``1 - level`` percentile,
    read the same way as its two-sided ``interval``, so it is exactly the lower end of the two-sided
    interval at ``2 * level - 1`` (90% one-sided = the 80% band's lower end)."""
    with np.errstate(all="ignore"):
        return ra._clean(drawn.percentile(100.0 * (1.0 - level)))


def system_band(
    graph: dict,
    rbd,
    grid: np.ndarray,
    s: float = 0.0,
    working_nodes=frozenset(),
    broken_nodes=frozenset(),
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    level: Optional[float] = None,
    seed: int = SEED,
    target: Optional[float] = None,
    ages: Optional[dict] = None,
    fractions=None,
    times=None,
) -> dict:
    """The confidence band on a built RBD's reliability over ``grid`` (and
    intervals on its MTTF and B10/B50), from its fitted blocks' uncertainty.

    ``rbd`` is the analysis' own built RBD of ``graph``; ``s`` the conditional
    age (the band is then on ``R(t | s)`` and the MTTF interval on the mean
    residual life). ``ages`` (as of now, #173) conditions those blocks on the
    time they have run — the failed ones come in ``broken_nodes`` — so the
    band runs from now. ``target`` adds ``design_life``: the interval on the
    time the system reliability falls to it, found per draw as RePyability's
    ``time_to_reliability_uncertainty`` finds it.

    Several targets in one run (#325): ``fractions`` (e.g. ``[0.01, 0.1,
    0.5]``) adds ``targets.b_lives``, the interval on each B-life, and
    ``times`` adds ``targets.reliability``, the interval on the (mission)
    reliability at each time, all from the same draws.
    """
    try:
        level = float(level) if level is not None else DEFAULT_LEVEL
    except (TypeError, ValueError):
        level = DEFAULT_LEVEL
    if not 0.5 <= level < 1.0:
        raise ra.AnalysisError("The confidence level must be from 50% up to (not including) 100%.")
    n = n_draws_for(graph, resolve_subsystem)
    collector = _Collector(resolve_model, n, seed)
    drawn = _draw_graph(
        graph, rbd, collector, n, resolve_subsystem, resolve_model, covariates,
        working=working_nodes, broken=broken_nodes, ages=ages,
    )
    out: dict = {
        "level": level,
        # "confidence", "credible" (Bayesian updates' posteriors) or "mixed", as RePyability says.
        "kind": band_kind(b["kind"] for b in collector.uncertain) if collector.uncertain else CONFIDENCE,
        "n_draws": n,
        "seed": seed,
        "uncertain": collector.uncertain,
        "fixed": collector.fixed,
        "sf_lower": None,
        "sf_upper": None,
        "sf_bound": None,
        "sf_bound_side": LIFE_BOUND,
        "mttf": None,
        "blife": None,
        **({"design_life": None} if target is not None else {}),
    }
    if drawn is None:
        return out

    # The band over the displayed grid, via RePyability's own summary.
    band = UncertaintyResult(samples=_conditional(drawn, grid, s, n), nominal=None, n_draws=n)
    lower, upper = band.interval(level)
    out["sf_lower"] = ra._clean(lower)
    out["sf_upper"] = ra._clean(upper)
    # The stated answer's bound (the app's rule): a chance of surviving gets a one-sided lower bound at
    # ``level`` — "at least this likely to survive" — while the band drawn stays two-sided.
    out["sf_bound"] = sf_bound(band, level)

    # MTTF / B-lives per draw, over a grid long enough for the draws to decay.
    life = _life_grid(drawn, float(grid[-1]) if grid[-1] > 0 else 1.0, s, n)
    life_sf = _conditional(drawn, life, s, n)
    trapezoid = getattr(np, "trapezoid", None) or np.trapz
    mttf = trapezoid(life_sf, life, axis=1)
    out["mttf"] = _interval(mttf, level, life=True)
    out["blife"] = {
        "b10": _interval(_b_lives(life, life_sf, 0.10), level, life=True),
        "b50": _interval(_b_lives(life, life_sf, 0.50), level, life=True),
    }
    if target is not None:
        out["design_life"] = _interval(_b_lives(life, life_sf, 1.0 - target), level, life=True)
    if fractions or times:
        out["targets"] = {
            "b_lives": [{"fraction": float(f), **_interval(_b_lives(life, life_sf, float(f)), level, life=True)}
                        for f in fractions or []],
            "reliability": [],
        }
        if times:
            at = np.asarray([float(t) for t in times], dtype=float)
            samples_at = _conditional(drawn, at, s, n)
            drawn_at = UncertaintyResult(samples=samples_at, nominal=None, n_draws=n)
            lo, hi = drawn_at.interval(level)
            # A reliability's one-sided lower bound too (the app's rule): "at least this likely to survive".
            bound = np.percentile(samples_at, 100.0 * (1.0 - level), axis=0, method="inverted_cdf")
            out["targets"]["reliability"] = [
                {"t": float(t), "lower": ra._f(np.asarray(lo)[i]), "upper": ra._f(np.asarray(hi)[i]),
                 "bound": ra._f(np.asarray(bound)[i]), "bound_side": LIFE_BOUND}
                for i, t in enumerate(at)]
    return out


#: The most B-lives and times a band takes at once (#325).
MAX_TARGETS = 8


def parse_targets(band: Optional[dict]) -> tuple[Optional[list], Optional[list]]:
    """A band request's ``b_lives`` (percent failed, e.g. ``[1, 10, 50]``, or
    fractions below 1) and ``times`` (positive, in the diagram's unit), as
    fractions and times; None for each one not asked for. Raises
    :class:`AnalysisError`."""
    if not band:
        return None, None
    out = []
    for key in ("b_lives", "times"):
        raw = band.get(key)
        if raw in (None, []):
            out.append(None)
            continue
        if not isinstance(raw, (list, tuple)):
            raise ra.AnalysisError(f"band.{key} must be a list of numbers.")
        values = []
        for v in raw:
            if isinstance(v, bool):
                raise ra.AnalysisError(f"band.{key} must be numbers.")
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ra.AnalysisError(f"band.{key} must be numbers.") from None
            if not np.isfinite(x) or x <= 0:
                raise ra.AnalysisError(f"band.{key} must be positive.")
            if key == "b_lives":
                x = x / 100.0 if x >= 1.0 else x
                if not 0.0 < x < 1.0:
                    raise ra.AnalysisError("A B-life is a percent failed between 0 and 100 (e.g. 10 for B10).")
            values.append(x)
        values = sorted(set(values))
        if len(values) > MAX_TARGETS:
            raise ra.AnalysisError(f"Give at most {MAX_TARGETS} {'B-lives' if key == 'b_lives' else 'times'}.")
        out.append(values)
    return out[0], out[1]
