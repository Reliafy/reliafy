"""``fit``: one fit by id, sent to the distribution, mixture, discrete, non-parametric,
regression or two-clock fit, and Best fit, which compares several.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from surpyval.univariate.information_criteria import ic_sample_size

from backend import correlated_lives, exact_exponential, fit_state, gof_test, levels, life_bounds, param_intervals
from backend import log_facts
from backend import two_clocks
from backend.units import canonical_unit, unit_in_text
from backend import regression_diagnostics
from backend.method_labels import hides_solver_names, note_fit
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings
from backend import more_models

from backend.fitting.common import FitError
from backend.fitting.distributions import (
    DISCRETE, DISTRIBUTIONS, FLEXIBLE, NONPARAMETRIC, REGRESSION_MODELS, best_candidates, bounded_candidates,
)
from backend.fitting.store import _MODEL_STORE, _store_model, model_unit, stamp_unit
from backend.fitting.files import missing_times_message, time_row_problems
from backend.fitting.censoring import (
    CENSOR_INVERT_KEY, CENSOR_MAP_KEY, check_fittable, invert_censor_column, map_censor_column, status_words_map,
)
from backend.fitting.messages import (
    LOCAL_MAXIMUM, NO_FINITE_MAXIMUM, _short_reason, no_maximum_notice, no_maximum_reason, outside_support_message,
    reissue_deprecations,
)
from backend.fitting.inputs import (
    ITEM_LIVES_KEY, STRICT_INTERVALS_KEY, _check_interval_flags, build_fit_inputs, combine_exact_and_ranges,
    item_lives, x_and_range_rows,
)
from backend.fitting.metrics import _goodness_of_fit
from backend.fitting.mixtures import (
    BEST_MIXTURE_BASES, BEST_MIXTURE_COMPONENTS, MIXTURE_CRITERION, MIXTURE_DEFAULT_COMPONENTS, MIXTURE_ID,
    _MixtureFit, _fit_mixture, _fit_raw_mixture, _mixture_log_likelihood, mixture_base, mixture_decision,
    mixture_summary,
)
from backend.fitting.options import (
    BEST_ID, CRITERIA, CRITERION_KEY, DEFAULT_CRITERION, DISCRETE_BEST_ID, normalize_options,
)
from backend.fitting.results import _json_safe
from backend.fitting.best import _criteria, _failure_count, _param_count, best_fit_guidance
from backend.fitting.univariate import _fit_discrete, _fit_discrete_best, _fit_distribution, _fit_nonparametric
from backend.fitting.regression import _fit_regression
from backend.optional import left_out as part_left_out


@hides_solver_names
@log_facts.logged("fit", log_facts.fit_facts)
def fit(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list] = None,
    formula: Optional[str] = None,
    unit: Optional[str] = None,
    options: Optional[dict] = None,
    covariate_units: Optional[dict] = None,
) -> dict:
    """Fit ``distribution`` (plain or proportional hazards) and build the payload.

    If ``distribution`` is a regression model it is fit with covariate columns
    (``covariates``) or a ``formula``; otherwise the plain distribution path is
    used. ``unit`` is the (optional) unit of ``x`` carried through for display;
    ``covariate_units`` (optional, regression only) the unit of each covariate,
    ``{"temp_C": "°C"}``, shown with its calculator input and coefficient.
    ``options`` (plain distributions only) may hold ``offset``/``zi``/``lfp``
    booleans and a ``fixed`` mapping. ``options["c_invert"]`` applies to every
    model kind: it flips a 1 = failed censor column into the convention before
    anything (including the all-censored guard) looks at it, and
    ``options["c_map"]`` (``{"Failed": 0, "Running": 1}``) reads a status column
    of words the same way, in place of ``c_invert``. Any SurPyval
    error is wrapped in :class:`FitError`.
    """
    from backend import competing_risks  # local: it imports services that import this module

    # Failure modes (#177) don't combine with covariates that change over time
    # (#60) or with Cox PH's own options (#61): refuse rather than drop one.
    by_mode = competing_risks.is_competing_risks(distribution) or any(
        (mapping or {}).get(k) for k in competing_risks.EXTRA_KEYS)
    if by_mode and (mapping or {}).get("i"):
        raise FitError("Failure modes (competing risks) can't be fitted with covariates that change over time. "
                       "Drop the item column to fit by failure mode, or drop the failure-mode and group "
                       "columns to fit the covariates over time.")
    if by_mode and (options or {}).get(regression_diagnostics.COX_KEY):
        raise FitError("Tie methods, strata and clusters apply to a single Cox PH fit, not to failure modes. "
                       "Drop them to fit by failure mode, or drop the failure-mode and group columns.")
    if not competing_risks.is_competing_risks(distribution):
        # The failure-mode and group columns (#177) are read by competing risks only.
        mapping = competing_risks.plain_mapping(mapping)
    options = dict(options or {})
    # The text of cells read as no number ("n/a"), before the frame is copied (DSC-J06).
    na_text = df.attrs.get("na_text") or {}
    # A column giving each row's time unit (hrs / days): every time to ``unit`` first.
    from backend import unit_column  # local: it imports services that import this module

    u_col = options.pop(unit_column.UNIT_COLUMN_KEY, None)
    unit_conversion = None
    if u_col:
        try:
            df, unit_conversion = unit_column.convert(df, mapping, str(u_col), unit)
        except ValueError as exc:
            raise FitError(str(exc)) from exc
    c_invert = bool(options.pop(CENSOR_INVERT_KEY, False)) and bool(mapping.get("c"))
    c_map = options.pop(CENSOR_MAP_KEY, None) if mapping.get("c") else None
    options.pop(CENSOR_MAP_KEY, None)
    if not c_map and mapping.get("c") and not c_invert:
        # Status words with no map ("failed", "in service"): read as the dataset page reads them,
        # and kept with the fit's options so the result says how each was read (ANA-API-01).
        c_map = status_words_map(df, mapping["c"])
    if c_map:
        # The map already says which way round each value is.
        df = map_censor_column(df, mapping["c"], c_map)
        c_invert = False
    if c_invert:
        df = invert_censor_column(df, mapping["c"])
    # Rows that follow an item over time, read as one life per item.
    per_item = bool(options.pop(ITEM_LIVES_KEY, False))
    if per_item:
        df, mapping = item_lives(df, mapping)
    # An exact value on some rows and only a range on others: one xl/xr pair.
    x_and_range = x_and_range_rows(df, mapping)
    df, mapping = combine_exact_and_ranges(df, mapping)
    if mapping.get("x") and not (mapping.get("xl") or mapping.get("xr") or mapping.get("i") or per_item):
        # Every row with no number in the time column named, not the library's bare "Variable 'x'
        # cannot contain NaN values" (DSC-J06).
        refused = missing_times_message(time_row_problems(df, mapping["x"], na_text))
        if refused:
            raise FitError(refused)
    # Callers that send censor codes themselves (the API and MCP tools) keep
    # the strict reading: a row with two different times must be flagged 2.
    # The pages read "failed" beside two times as failed between them.
    if options.pop(STRICT_INTERVALS_KEY, False):
        _check_interval_flags(df, mapping)
    # Cox PH's tie method, strata and cluster columns (#61): regression only.
    cox_opts = options.pop(regression_diagnostics.COX_KEY, None)
    # #179: the Group by column is a frailty model's alone.
    mapping = more_models.check_group(distribution, mapping, covariates)
    # The second clock's unit ("cycles"): read by a fit on two clocks only.
    second_unit = options.pop(two_clocks.UNIT_KEY, None)
    if two_clocks.is_two_clock(distribution) or mapping.get(two_clocks.X2):
        # Two clocks (hours and starts, cycles, landings...): its own fit, and none of the options below.
        return _json_safe(_fit_two_clock(distribution, df, mapping, unit, options, covariates, formula,
                                         c_invert, c_map, second_unit))
    # Correlated lives (a copula): its own options (the other lives, their distributions, the copula).
    correlated = options.pop(correlated_lives.KEY, None)
    if correlated is not None and not correlated_lives.is_correlated(distribution):
        raise FitError("The other lives, their distributions and the copula apply to correlated_lives only.")
    if correlated_lives.is_correlated(distribution):
        leftover = [k for k, v in options.items() if v]
        if leftover or covariates or formula or cox_opts:
            raise FitError("Correlated lives take the lives' columns, their distributions and the copula only: "
                           "no covariates or other fit options.")
        try:
            result = correlated_lives.fit(df, mapping, correlated, unit, c_invert=c_invert, c_map=c_map)
        except correlated_lives.CorrelatedLivesError as exc:
            raise FitError(str(exc)) from exc
        result["unit"] = canonical_unit(unit)
        if c_invert:
            result["options"] = {**result["options"], CENSOR_INVERT_KEY: True}
        if c_map:
            result["options"] = {**result["options"], CENSOR_MAP_KEY: c_map}
        return _json_safe(result)
    options = normalize_options(distribution, options)
    if mapping.get("i"):
        # #60: an item column means covariates that change over time.
        from backend import tvc

        if cox_opts:
            raise FitError("Tie methods, strata and clusters aren't available with covariates that change over "
                           "time. Drop them, or fit without the item column.")
        result = tvc.fit(distribution, df, mapping, covariates, formula, covariate_units)
    elif distribution in REGRESSION_MODELS:
        result = _fit_regression(distribution, df, mapping, covariates, formula, covariate_units, cox_opts,
                                 frailty_family=options.get(more_models.FAMILY_KEY), unit=unit)
    elif cox_opts:
        raise FitError("Tie methods, strata and clusters apply to Cox PH only. Choose Cox PH, or drop them.")
    elif distribution == BEST_ID:
        result = _fit_best(df, mapping, options, unit=unit)
    elif distribution in NONPARAMETRIC:
        result = _fit_nonparametric(distribution, df, mapping, unit=unit)
    elif distribution in DISCRETE:
        result = _fit_discrete(distribution, df, mapping, unit=unit)
    elif distribution == DISCRETE_BEST_ID:
        result = _fit_discrete_best(df, mapping, options, unit=unit)
    elif distribution == MIXTURE_ID:
        result = _fit_mixture(mixture_base(options), df, mapping,
                              options.get("mixture") or MIXTURE_DEFAULT_COMPONENTS, unit=unit)
    elif distribution in DISTRIBUTIONS:
        result = _fit_distribution(distribution, df, mapping, options, unit=unit)
    elif competing_risks.is_competing_risks(distribution):
        # Life data by failure mode (#177).
        if formula:
            raise FitError("A regression by failure mode takes covariate columns, not a formula.")
        if options:
            raise FitError("Fit options apply to a single distribution, not to failure modes.")
        try:
            result = competing_risks.fit(distribution, df, mapping, covariates, unit)
        except competing_risks.CompetingRisksError as exc:
            raise FitError(str(exc)) from exc
    elif distribution in FLEXIBLE:
        result = more_models.fit_flexible(distribution, df, mapping)
    else:
        available = ", ".join([BEST_ID, *DISTRIBUTIONS, MIXTURE_ID, *DISCRETE, *NONPARAMETRIC, *REGRESSION_MODELS,
                               *FLEXIBLE, *competing_risks.CR_MODELS, correlated_lives.ID])
        raise FitError(f"Unknown model '{distribution}'. Available: {available}.")
    # The unit is the model's own (SurPyval's ``model.unit``), in the app's
    # spelling (#265: "hours", "hrs" → "Hours"). A path that made its model
    # without ``unit=`` gets it here, so every live (and saved) model has it.
    live = (_MODEL_STORE.get((result.get("functions") or {}).get("model_id")) or {}).get("model")
    stamp_unit(live, unit)
    result["unit"] = model_unit(live, unit)
    if result.get("kind") in ("distribution", "discrete", "regression") and param_intervals.note_for(
            result.get("params")):
        result["ci_note"] = param_intervals.CI_NOTE
    if result.get("kind") in ("distribution", "discrete", "regression"):
        result["ci_level"] = levels.LEVEL  # every interval 90% two-sided (param_intervals.at_level)
    if result.get("kind") == "distribution" and not result.get("no_finite_maximum"):
        # A constant rate: the exact chi-square interval on λ, not Wald (optimistic with few failures).
        exact = exact_exponential.life_data(live)
        if exact:
            said = exact_exponential.rate_fields(exact, levels.LEVEL)
            for p in (result.get("params") or [])[:1]:  # its one parameter, the failure rate λ
                p["ci"] = said["ci"]
            result.update(ci_note=said["ci_note"], bounds_method=said["bounds_method"])
    if result.get("mixture_summary") and result["unit"]:
        result["mixture_summary"] = (mixture_summary(result, unit_in_text(result["unit"]))
                                     or result["mixture_summary"])
    if result.get("kind") in ("distribution", "nonparametric", "discrete"):
        # B-lives and MTTF with their 90% lower bounds (#288); a
        # non-parametric estimate's mean life is restricted (#85). A count model's
        # B-lives are its own discrete quantiles, never read off the drawn curve (#1152).
        entry = _MODEL_STORE.get((result.get("functions") or {}).get("model_id"))
        life = life_bounds.life_for(entry and entry.get("model"), bool(result.get("no_finite_maximum")))
        if life:
            result["life"] = life
    if c_invert:
        # Persist alongside the other fit options so a saved model's spec
        # re-fits the data the same way round (see models_service._refit).
        result["options"] = {**(result.get("options") or {}), CENSOR_INVERT_KEY: True}
    if c_map:
        result["options"] = {**(result.get("options") or {}), CENSOR_MAP_KEY: c_map}
    if per_item:
        result["options"] = {**(result.get("options") or {}), ITEM_LIVES_KEY: True}
        result["item_lives"] = int(len(df))
    if unit_conversion:
        result["options"] = {**(result.get("options") or {}), unit_column.UNIT_COLUMN_KEY: unit_conversion["column"]}
        result["unit_conversion"] = unit_conversion
        if unit_conversion["note"]:
            result["warnings"] = [*(result.get("warnings") or []), unit_conversion["note"]]
    else:
        # A column says the rows are in different units, and nothing read it.
        ignored = unit_column.ignored_warning(df, mapping, unit)
        if ignored:
            result["warnings"] = [*(result.get("warnings") or []), ignored]
    if x_and_range:
        # Rows that gave x and a range both were left out (never reconciled).
        result["warnings"] = [*(result.get("warnings") or []), x_and_range["warning"]]
        result["x_and_range_rows"] = x_and_range
    # The data in words, "5 failed, 7 running" (#303), kept with a saved model.
    from backend.services import model_split  # local: services import this module

    if not mapping.get("i") and result.get("kind") in model_split.SPLIT_KINDS and "split" not in result:
        split = model_split.data_split(df, mapping)
        if split is not None:
            result["split"] = split
    if not mapping.get("i") and result.get("kind") in (*model_split.SPLIT_KINDS, "regression"):
        # Where the data sit in time: an answer before the first failure or past the
        # oldest unit says it is an extrapolation (the Calculator's note).
        span = model_split.data_range(df, mapping)
        if span is not None:
            result["data_range"] = span
    if result.get("kind") in model_split.SPLIT_KINDS:
        if (mapping.get("xl") or mapping.get("xr")) and "interval_censored" not in result:
            result["interval_censored"] = True
        late = late_entry(df, mapping)
        if late:
            # Said on the result: "20 units entered late (observed from ...): accounted for".
            result["late_entry"] = late
    # Confidence bounds and probability-paper transforms can produce non-finite
    # values at the extremes (e.g. a Weibull bound that maps to ±inf/NaN). These
    # are not valid JSON, so coerce them to null — Plotly renders them as gaps.
    return _json_safe(result)


def _fit_two_clock(distribution, df, mapping, unit, options, covariates, formula, c_invert, c_map,
                   second_unit=None) -> dict:
    """A life on two clocks (:mod:`backend.two_clocks`): SurPyval's equivalent-time-scale
    fit, kept live like any other fit so a saved model rehydrates from its ``to_dict``.
    ``second_unit``: the second clock's unit ("cycles"; from its column's name if blank)."""
    if not two_clocks.is_two_clock(distribution):
        raise FitError("A second clock column needs a model on two clocks: pick "
                       f"{', '.join(e['name'] for e in two_clocks.MODELS.values())}, or clear the second clock.")
    if not mapping.get(two_clocks.X2):
        raise FitError("A model on two clocks needs the second clock's column: give each unit's second measure "
                       "of use (starts, cycles, landings...) beside its first.")
    if covariates or formula:
        raise FitError("A model on two clocks takes no covariates.")
    stray = sorted(k for k, v in (options or {}).items() if v)
    if stray:
        raise FitError(f"A model on two clocks takes no fit options ({', '.join(stray)}).")
    try:
        model, result = two_clocks.fit(distribution, df, mapping, canonical_unit(unit), second_unit or "")
    except two_clocks.TwoClockError as exc:
        raise FitError(str(exc)) from None
    cache_id = _store_model(model, np.asarray(result["at_rate"]["curves"]["x"]
                                              if result.get("at_rate") else [0.0, 1.0], dtype=float), [])
    result["functions"] = {"model_id": cache_id}
    stamp_unit(model, unit)
    result["unit"] = model_unit(model, unit)
    # The second clock's unit rides in the options, so a saved model's refit keeps it.
    result["options"] = {two_clocks.UNIT_KEY: result["second_unit"]}
    if c_invert:
        result["options"][CENSOR_INVERT_KEY] = True
    if c_map:
        result["options"][CENSOR_MAP_KEY] = c_map
    return result


def late_entry(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Units that entered observation late (left truncation, the ``tl``
    column): ``{"column", "units"}`` (rows entering after 0, weighted by the
    count column), or None without a ``tl`` column."""
    col = (mapping or {}).get("tl")
    if not col or col not in df.columns:
        return None
    tl = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    n = np.ones_like(tl)
    if mapping.get("n") and mapping["n"] in df.columns:
        n = pd.to_numeric(df[mapping["n"]], errors="coerce").fillna(1).to_numpy(dtype=float)
    late = np.isfinite(tl) & (tl > 0)
    return {"column": str(col), "units": int(round(float(n[late].sum())))}


def _fit_best(df: pd.DataFrame, mapping: dict, options: Optional[dict] = None, *,
              unit: Optional[str] = None) -> dict:
    """Fit every plain distribution and return the full result for the
    lowest-AIC winner, with the ranking attached as ``selection``.

    The scoring pass is fits-only (no plots); the winner is then refit through
    the normal path so its payload is identical to a direct fit. Options apply
    per candidate where valid (offset only on offsetable distributions).

    With ``include_mixtures`` (#236), two-component Weibull and LogNormal
    mixtures compete too. The single distributions are ranked exactly as
    without them (by AIC); BIC decides only whether the best mixture beats
    the best single distribution — a mixture has more than twice the
    parameters, and AIC's penalty is too light to stop one fitting noise.
    A mixture that wins is listed first; otherwise the singles' ranking
    stands and the mixtures follow it. ``selection.decision`` says which
    criterion decided, in plain words too. A winning mixture's payload is
    the Mixture model's, built from the candidate fit itself.
    """
    options = dict(options or {})
    with_mixtures = bool(options.pop("include_mixtures", False))
    # The single distributions' ranking, mixtures or not (AIC unless asked).
    criterion = options.pop(CRITERION_KEY, None) or DEFAULT_CRITERION
    try:
        base_kwargs = build_fit_inputs(df, mapping)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    ranking = []
    local = []  # fitted, with a better fit that they only approach: ranked where nothing else fits
    failed = []
    support_msg = None  # rows every candidate refused (SurPyval 0.23)
    # The bounded distributions compete too when the data sit inside what they can describe (#926).
    extra, left_out = bounded_candidates(base_kwargs, options)
    candidates = {**best_candidates(), **extra}
    for dist_id, entry in candidates.items():
        kwargs = dict(base_kwargs)
        for key in ("zi", "lfp"):
            if options.get(key):
                kwargs[key] = True
        if options.get("offset") and entry.get("offsetable"):
            kwargs["offset"] = True
        if options.get("how"):
            # Every candidate by the one method chosen: an AIC ranks fits by the same method only, so
            # an MPS winner is never chosen from maximum-likelihood scores (or the other way round).
            if options["how"] == "MPP" and not getattr(entry["dist"], "supports_mpp", True):
                failed.append({"id": dist_id, "name": entry["name"],
                               "reason": f"can't be fitted by {options['how']}"})
                continue
            kwargs["how"] = options["how"]
        try:
            with collect_warnings() as caught:
                model = note_fit(entry["dist"].fit(**kwargs), kwargs.get("how"))
            reissue_deprecations(caught)
            scores = _criteria(_goodness_of_fit(model))
        except Exception as exc:
            # A distribution that won't fit this data is skipped — and listed.
            part_left_out("fitting.dispatch._fit_best")
            refused = outside_support_message(
                exc, kwargs.get("x"), kwargs.get("c"), entry["name"],
                getattr(entry["dist"], "support", (0.0, np.inf)), bool(kwargs.get("offset")))
            if refused and not support_msg:
                # The refusal shown when every candidate refuses: with the pointer to zero-inflation.
                support = getattr(entry["dist"], "support", (0.0, np.inf))
                support_msg = outside_support_message(
                    exc, kwargs.get("x"), kwargs.get("c"), entry["name"], support, bool(kwargs.get("offset")),
                    zero_inflated=bool(kwargs.get("zi")) if float(support[0]) == 0 else None)
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": refused or _short_reason(
                               client_message(exc).splitlines() or [type(exc).__name__])})
            continue
        no_max = no_maximum_notice(model, caught)
        if no_max:
            # Its numbers aren't estimates, so its AIC ranks nothing (#230).
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": no_maximum_reason(no_max)})
            continue
        if criterion not in scores:
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": f"no finite {criterion.upper()}"})
            continue
        # The Anderson-Darling statistic beside the AIC: how far the data sit from this candidate's curve
        # (the statistic only: its p-value is asked for separately, never inside a fit).
        ad = gof_test.statistic(model)
        row = {"id": dist_id, "name": entry["name"], "k": _param_count(model, kwargs), **scores,
               **({"ad": ad} if ad is not None else {})}
        (local if fit_state.state(model) == LOCAL_MAXIMUM else ranking).append(row)

    mixtures = {}  # candidate id -> (base id, fitted SurPyval mixture)
    mixture_ranking = []
    bases = BEST_MIXTURE_BASES if with_mixtures else ()
    for base in bases:
        entry = DISTRIBUTIONS[base]
        cid = f"{MIXTURE_ID}:{base}"
        label = f"{entry['name']} mixture ({BEST_MIXTURE_COMPONENTS} components)"
        try:
            check_fittable(dict(base_kwargs), f"a {entry['name']} mixture")
            with ignore_warnings():
                raw = _fit_raw_mixture(entry["dist"], BEST_MIXTURE_COMPONENTS, dict(base_kwargs), unit=unit)
        except Exception as exc:  # noqa: BLE001 - skipped, and listed
            part_left_out("fitting.dispatch._fit_best#2")
            failed.append({"id": cid, "name": label, "reason": _short_reason(
                client_message(exc).splitlines() or [type(exc).__name__])})
            continue
        if not fit_state.passed(raw):
            # As SurPyval's fit_best sets it aside: a likelihood with no
            # maximum, or a search that stopped short, ranks nothing.
            failed.append({"id": cid, "name": label,
                           "reason": "no finite maximum: a component collapsed onto a point"
                           if raw.maximum == NO_FINITE_MAXIMUM else
                           "its fit is not a verified maximum"})
            continue
        c = np.asarray(raw.data.c, dtype=float)
        nn = np.asarray(raw.data.n, dtype=float)
        fit = _MixtureFit(raw, n_obs=int(nn.sum()), log_likelihood=_mixture_log_likelihood(raw),
                          ic_n=ic_sample_size(c, nn))
        scores = _criteria(_goodness_of_fit(fit))
        if MIXTURE_CRITERION not in scores:
            failed.append({"id": cid, "name": label, "reason": f"no finite {MIXTURE_CRITERION.upper()}"})
            continue
        mixtures[cid] = (base, raw)
        mixture_ranking.append({"id": cid, "name": label, "mixture": BEST_MIXTURE_COMPONENTS,
                                "base_distribution_id": base, "k": _param_count(fit, {}), **scores})

    if ranking or mixture_ranking:
        # As SurPyval's fit_best sets them aside.
        left_out = [*left_out, *({"id": r["id"], "name": r["name"],
                                  "reason": "a curve that it only approaches fits these data better"} for r in local)]
    else:
        ranking = local
    if not ranking and not mixture_ranking:
        if support_msg:
            raise FitError(support_msg)
        if base_kwargs.get("tr") is not None and failed and all(
                f["reason"].startswith(NO_FINITE_MAXIMUM) for f in failed):
            raise FitError(
                "These rows can't say how long the lives are. A unit was only seen if it had ended by its "
                "Observed until time (right truncation), and every distribution fits best with lives that run on without end "
                "past it. Add the units that hadn't ended by then as still running, if you know them, and take "
                "the Observed until column out.")
        raise FitError("None of the distributions could be fit to this data.")
    ranking.sort(key=lambda r: r[criterion])
    mixture_ranking.sort(key=lambda r: r[MIXTURE_CRITERION])
    decision = mixture_decision(ranking, mixture_ranking) if with_mixtures else None
    if decision and decision["mixture_wins"]:
        ranking = [mixture_ranking[0], *ranking, *mixture_ranking[1:]]
    else:
        ranking = [*ranking, *mixture_ranking]

    winner = ranking[0]["id"]
    if winner in mixtures:
        base, raw = mixtures[winner]
        result = _fit_mixture(base, df, mapping, BEST_MIXTURE_COMPONENTS, raw=raw, unit=unit)
        summary = mixture_summary(result)
        if summary:
            result["mixture_summary"] = summary
    else:
        win_options = dict(options)
        if win_options.get("offset") and not DISTRIBUTIONS[winner].get("offsetable"):
            win_options.pop("offset")
        result = _fit_distribution(winner, df, mapping, win_options, unit=unit)
    # Each candidate's distance from the best on the chosen score (mixtures
    # are scored by BIC, but their rows carry every score).
    scored = [float(r[criterion]) for r in ranking if r.get(criterion) is not None]
    top = min(scored) if scored else None
    for row in ranking:
        row["delta"] = (float(row[criterion]) - float(top)
                        if top is not None and row.get(criterion) is not None else None)
    result["selection"] = {"criterion": criterion, "criterion_label": CRITERIA[criterion],
                           "candidates": ranking,
                           "guidance": best_fit_guidance(ranking, criterion, _failure_count(base_kwargs))}
    if with_mixtures:
        result["selection"].update({"include_mixtures": True, "mixture_criterion": MIXTURE_CRITERION,
                                    "decision": decision, "summary": decision["summary"]})
    if left_out:
        # Not ranked, by rule (their support or ends can't describe these data, or a limit of theirs fits
        # better): said, not hidden.
        result["selection"]["left_out"] = left_out
    if failed:
        result["selection"]["failed"] = failed
        result["warnings"] = [
            *(result.get("warnings") or []),
            f"Only {len(ranking)} of the {len(candidates) + len(bases)} candidates could be fitted "
            f"(failed: {', '.join(f['name'] for f in failed)}), so the choice is among those only.",
        ]
    return result
