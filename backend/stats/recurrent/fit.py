"""The fits: an event table and a model choice become a result payload and a live model.

Holds the fit of one model, the best-of-several fit, the fit of panel counts, the model built
from typed parameters, and the payload they share (parameters, rates, tests, notes).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
from surpyval.recurrent import NonParametricCounting

from backend import log_facts
from backend import fit_state
from backend.errors import client_message
from backend.fitting import FitError, _json_safe, surpyval_unit
from backend.optional import left_out
from backend.method_labels import hides_solver_names, note_fit
from backend.stats.recurrent.bounds import (
    _exact_hpp, _power_law, _rates_at, _shape_ci, end_of_observation, failure_count, growth_verdict,
    param_intervals, rate_bounds,
)
from backend.stats.recurrent.data import (
    blank_modes_not_failures, blank_modes_note, build_inputs, censor_flags, data_notes, event_free_count, one_stream,
    with_event_free, with_record_end, EVENT_FREE_PREFIX,
)
from backend.stats.recurrent.diagnostics import _gof, cramer_von_mises, system_residuals, trend_tests
from backend.stats.recurrent.duane import _attach_crow_twin, duane_needs_twin
from backend.stats.recurrent.live import store_live
from backend.stats.recurrent.models import (
    CI_LEVEL, FINITE_FAULTS, FROM_PARAMS_MODELS, MODELS, MODEL_CHOICES, SOFTWARE_GROWTH, _param_names, fit_method,
)
from backend.stats.recurrent.panel import is_panel, panel_boots, panel_inputs, panel_observed
from backend.stats.recurrent.projection import failure_modes
from backend.stats.recurrent.software_growth import growth_faults, no_slowing_note, other_growth
from backend.stats.recurrent.trials import block_names, by_block
from backend.units import canonical_unit
from backend.warn_capture import ignore_warnings


def fit_spec(df: pd.DataFrame, spec: dict, gof_test: bool = True) -> tuple[dict, str]:
    """:func:`fit` from a saved model's spec (mapping, model, unit, options,
    observation windows and the end of test, ``record_end``)."""
    return fit(df, spec.get("mapping", {}), model_id=spec.get("model_id", "crow_amsaa"),
               unit=spec.get("unit", ""), gof_test=gof_test, options=spec.get("options"),
               windows=spec.get("windows"), record_end=spec.get("record_end"), systems=spec.get("systems"))


def _fit_panel(df: pd.DataFrame, mapping: dict, model_id: str, unit: str, gof_test: bool, windows,
               chosen, others=True) -> tuple[dict, str]:
    """A minimal-repair model fitted to counts at inspections: the Poisson
    process's likelihood of each count over its interval."""
    from backend import recurrent_models as extra
    from backend import recurrent_software as software

    if model_id not in MODELS:
        name = (software.FAULT_COUNT.get(model_id) or extra.EXTRA_MODELS.get(model_id) or {}).get("name")
        if name:
            raise FitError(f"{name} needs each failure's time; counts at inspections don't say when each failure "
                           "happened. Fit a minimal-repair model (Crow-AMSAA, HPP, Cox-Lewis or a software growth "
                           "model) to counts.")
        raise FitError(f"Unknown model '{model_id}'.")
    if windows or mapping.get("ws") or mapping.get("we"):
        raise FitError("Counts at inspections take no gaps in the records: each count covers the time since the "
                       "inspection before. Clear the gaps.")
    inputs = panel_inputs(df, mapping)
    fit_in = {k: v for k, v in inputs.items() if k != "times"}
    try:
        with np.errstate(all="ignore"):
            para = note_fit(_fit_nhpp(model_id, fit_in, unit))
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(extra.plain_error(exc)) from exc
    payload = _build_payload(None, para, fit_in, model_id, unit, gof_test=False, obs=panel_observed(inputs, band=gof_test))
    _add_other_growth(payload, para, model_id, fit_in, unit, others)
    trials = by_block(para, model_id, fit_in, unit, block_names(df, mapping),
                      (lambda m: note_fit(_fit_nhpp(m, fit_in, unit))) if others else None)
    if trials:
        payload["trials"] = trials
    payload["data_layout"] = "panel"
    payload["panel"] = {
        "inspections": int(len(inputs["times"])),
        "method": ("Counts at inspections: each count is the failures in the interval since the system's previous "
                   "inspection, and the model is fitted to the counts by maximum likelihood (a Poisson count for "
                   "each interval). The observed MCF is the panel-count maximum likelihood estimate (Wellner and "
                   "Zhang 2000)" + (f", its 90% two-sided band from {panel_boots(len(inputs['times']))} resamples of "
                                    "the systems." if panel_boots(len(inputs["times"])) else
                                    "; no band past 500 inspections (each resample refits the estimate).")),
    }
    # Cramér-von Mises and the residuals need each failure's time.
    payload["gof_test"] = None
    payload["termination"] = {"kind": "time", "end": payload.get("end_of_observation"), "source": "inspections"}
    if chosen:
        payload["subset"] = chosen
    return _json_safe(payload), store_live(para)


@log_facts.logged("fit", log_facts.repairable_facts)
@hides_solver_names
def fit(df: pd.DataFrame, mapping: dict, model_id: str = "crow_amsaa", unit: str = "",
        gof_test: bool = True, options: dict | None = None, windows=None,
        record_end=None, systems=None, others=True) -> tuple[dict, str]:
    """Fit the recurrent model and build the JSON-safe results payload.

    Returns ``(payload, cache_id)`` addressing the live parametric model.
    ``gof_test=False`` skips the (bootstrapped) Cramér-von Mises test, for a
    re-fit that only wants the live model. ``options`` are the model's own
    settings (a baseline, a memory) and ``windows`` each system's observation
    windows, entered by hand ({system: [[start, end], ...]} or text); window
    columns come in the mapping (``ws`` / ``we``). A cause column (``mode``)
    adds the MCF of each cause (#65). ``record_end`` is one end of test for
    every system with no end of record of its own (:func:`with_record_end`).
    ``systems`` fits only those systems (one, or a chosen set) by themselves
    (:func:`backend.recurrent_systems.only_systems`); empty fits every system.
    ``others=False`` leaves out what the other software growth models say.
    """
    from backend import recurrent_models as extra
    from backend import recurrent_systems as per

    if model_id == BEST:
        return fit_best(df, mapping, unit, gof_test=gof_test, windows=windows, record_end=record_end,
                        systems=systems)
    from backend import recurrent_software as software

    df, mapping = one_stream(df, mapping)
    given = mapping
    df, chosen = per.only_systems(df, mapping, systems)
    if is_panel(mapping):
        return _fit_panel(df, mapping, model_id, unit, gof_test=gof_test, windows=windows, chosen=chosen,
                          others=others)
    df, mapping = with_record_end(df, mapping, record_end)
    # Rows with a blank failure mode aren't failures, as the dataset reads them (SUP-J15); the
    # data notes keep the dataset's own rows and their numbers.
    notes_df, notes_map = df, mapping
    df, mapping, n_blank = blank_modes_not_failures(df, mapping)
    df, mapping, _ = with_event_free(df, mapping, windows)

    if model_id in software.FAULT_COUNT:
        if windows or mapping.get("ws"):
            raise FitError(f"{software.FAULT_COUNT[model_id]['short']} takes one unbroken test: clear the gaps "
                           "in the records, or fit Goel-Okumoto.")
        payload, live = software.fit_fault_count(df, mapping, model_id, unit)
        _record_end_note(payload, df, mapping, windows)
        _add_data_notes(payload, notes_df, notes_map, n_blank)
        _termination(payload, given, record_end)
        _per_system(payload, df, mapping, windows, chosen)
        return payload, store_live(live)

    if model_id in extra.EXTRA_MODELS:
        windows = extra.windows_from(df, mapping, windows) if (windows or mapping.get("ws")) else None
        payload, live = extra.fit(df, mapping, model_id, unit, gof_test=gof_test, options=options,
                                  windows=windows)
        _add_marks(payload, df, mapping)
        _record_end_note(payload, df, mapping, windows)
        _add_data_notes(payload, notes_df, notes_map, n_blank)
        _termination(payload, given, record_end)
        _per_system(payload, df, mapping, windows, chosen)
        return payload, store_live(live)
    if model_id not in MODELS:
        choices = MODEL_CHOICES + list(software.FAULT_COUNT) + list(extra.EXTRA_MODELS)
        raise FitError(f"Unknown model '{model_id}'. Choose one of: {', '.join(choices)}.")
    inputs = build_inputs(df, mapping)
    gaps = None
    if windows or mapping.get("ws"):
        spans = extra.windows_from(df, mapping, windows)
        if spans:
            inputs, gaps = extra.apply_windows(inputs, spans)
    # Each system's end of record (tr) goes to the nonparametric MCF as an
    # end-of-observation (c = 1) row, as it does to the parametric fit. Dropping
    # it ended every system at its last failure, so the risk set shrank too
    # early and the observed MCF curved upwards at the end.
    np_inputs = extra.observed(inputs)[0]

    try:
        with np.errstate(all="ignore"):
            np_model = note_fit(NonParametricCounting.fit(**np_inputs, unit=surpyval_unit(unit)))
            para = note_fit(_fit_nhpp(model_id, inputs, unit))
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(extra.plain_error(exc)) from exc

    payload = _build_payload(np_model, para, inputs, model_id, unit, gof_test=gof_test)
    _add_other_growth(payload, para, model_id, inputs, unit, others)
    if gaps:
        payload["windows"] = gaps
    _add_marks(payload, df, mapping, inputs=None if gaps else inputs)
    _record_end_note(payload, df, mapping, windows)
    _add_data_notes(payload, notes_df, notes_map, n_blank)
    _termination(payload, given, record_end)
    _per_system(payload, df, mapping, windows, chosen)
    return payload, store_live(para)


# ---------------------------------------------------------------------------
# Fit best: every repairable model fitted to the same data, ranked by AIC
# ---------------------------------------------------------------------------

BEST = "best"
#: The candidates, in the order the table lists a tie: (model id, options).
BEST_CANDIDATES = (
    # Goel-Okumoto before Cox-Lewis: a Cox-Lewis fit with a falling rate is the
    # same process (exp(α + βt), β < 0, is a·b·e^(−bt)), so on such data they
    # tie, and Goel-Okumoto also says how many faults are left.
    ("crow_amsaa", {}), ("hpp", {}), ("goel_okumoto", {}), ("cox_lewis", {}),
    ("yamada_delayed_s", {}), ("inflection_s", {}), ("musa_okumoto", {}),
    ("grp_i", {}), ("grp_ii", {}), ("ara", {"m": 2}), ("ari", {"m": 1}), ("g1", {}),
    ("renewal", {"dist": "weibull"}), ("renewal", {"dist": "lognormal"}), ("renewal", {"dist": "gamma"}),
)
#: Models left out of the ranking, and why: each would only repeat another
#: candidate's likelihood, or needs inputs a plain event history doesn't have.
BEST_LEFT_OUT = (
    {"id": "duane", "name": "Duane",
     "reason": "the same power-law process and likelihood as Crow-AMSAA, written another way, so the same AIC"},
    {"id": "renewal:exponential", "name": "Renewal, exponential gaps",
     "reason": "the same process and likelihood as the constant rate (HPP)"},
    {"id": "pi_nhpp", "name": "Proportional intensity (covariates)",
     "reason": "needs covariates: fit it by itself under Covariates"},
)
# Jelinski-Moranda and Littlewood-Verrall take one test campaign, not a fleet: compared by their predictions.
BEST_LEFT_OUT += (
    {"id": "jelinski_moranda", "name": "Jelinski-Moranda",
     "reason": "takes one test campaign's failures: compare it under Diagnostics › Which software model predicts best?"},
    {"id": "littlewood_verrall", "name": "Littlewood-Verrall",
     "reason": "takes one test campaign's failures: compare it under Diagnostics › Which software model predicts best?"},
)
#: Counts at inspections: the models that need each failure's time are left out.
PANEL_LEFT_OUT = (
    {"id": "imperfect_repair", "name": "Imperfect repair and renewal",
     "reason": "need each failure's time; counts at inspections don't say when each failure happened"},
)
BEST_CRITERION = "aic"


def _candidate_id(model_id: str, opts: dict) -> str:
    return f"renewal:{opts['dist']}" if model_id == "renewal" else model_id


def _candidate_name(model_id: str, opts: dict) -> str:
    from backend import recurrent_models as extra

    if model_id in MODELS:
        return MODELS[model_id]["name"]
    return extra.model_name(model_id, extra.clean_options(model_id, opts))


def fit_best(df: pd.DataFrame, mapping: dict, unit: str = "", gof_test: bool = True, windows=None,
             record_end=None, systems=None) -> tuple[dict, str]:
    """Fit every repairable model to the same data and keep the one with the
    lowest AIC (``2k - 2 log L``, k the number of parameters): the minimal-
    repair Poisson processes, the imperfect-repair models and the renewal
    process with three distributions. Every likelihood is of the same event
    times, so their AICs compare (a renewal with exponential gaps and the
    HPP give the same one, as they should). Returns the winner's full result
    with ``selection``: each candidate's parameter count, AIC, BIC and log-
    likelihood and its distance from the best; the ones that couldn't be
    fitted, each with why; and the ones left out, each with why."""
    ranking, failed = [], []
    panel = is_panel(mapping)
    candidates = [(m, o) for m, o in BEST_CANDIDATES if not panel or m in MODELS]
    for model_id, opts in candidates:
        cid, name = _candidate_id(model_id, opts), _candidate_name(model_id, opts)
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                payload, _ = fit(df, mapping, model_id, unit, gof_test=False, options=opts or None,
                                 windows=windows, record_end=record_end, systems=systems, others=False)
        except FitError as exc:
            failed.append({"id": cid, "name": name, "reason": plain_fit_reason(client_message(exc), df, mapping, unit)})
            continue
        except Exception as exc:  # noqa: BLE001 - one model failing never stops the rest
            left_out("recurrent.fit_best")
            failed.append({"id": cid, "name": name,
                           "reason": plain_fit_reason(client_message(exc) or "", df, mapping, unit)})
            continue
        gof = {g["id"]: g["value"] for g in payload.get("gof") or []}
        if payload.get("fit_warning"):
            failed.append({"id": cid, "name": name, "reason": "its fit didn't reach a verified best fit"})
            continue
        if not np.isfinite(gof.get(BEST_CRITERION, np.nan)):
            failed.append({"id": cid, "name": name, "reason": "no finite AIC (no likelihood to rank it by)"})
            continue
        row = {"id": cid, "name": name, "model_id": model_id, "options": opts,
               "k": len(payload.get("params") or []), "aic": gof["aic"], "bic": gof.get("bic"),
               "neg_ll": gof.get("neg_ll")}
        faults = payload.get("faults") or {}
        if faults.get("finite"):
            # Models an AIC point or two apart can leave very different numbers of faults: kept with each.
            row["faults_left"] = faults.get("remaining")
            row["faults_found_by"] = (faults.get("to_share") or {}).get("at")
        ranking.append(row)
    if not ranking:
        reasons = "; ".join(f"{f['name']}: {f['reason']}" for f in failed[:3])
        raise FitError(f"None of the repairable models could be fitted to this data ({reasons}).")
    order = {_candidate_id(m, o): j for j, (m, o) in enumerate(BEST_CANDIDATES)}
    # (AICs equal to a millionth are a tie: the same likelihood written two ways)
    ranking.sort(key=lambda r: (round(r[BEST_CRITERION], 6), order[r["id"]]))
    top = ranking[0][BEST_CRITERION]
    for row in ranking:
        row["delta"] = row[BEST_CRITERION] - top
    win = ranking[0]
    payload, cache_id = fit(df, mapping, win["model_id"], unit, gof_test=gof_test, options=win["options"] or None,
                            windows=windows, record_end=record_end, systems=systems)
    payload["selection"] = _json_safe({
        "criterion": BEST_CRITERION, "criterion_label": "AIC",
        "candidates": ranking, "failed": failed,
        "left_out": list(BEST_LEFT_OUT) + (list(PANEL_LEFT_OUT) if panel else []),
        "winner": {"id": win["id"], "model_id": win["model_id"], "options": win["options"]},
        "note": ("Every repairable model fitted to the same data and ranked by AIC (2k − 2 × log-likelihood, k "
                 "the number of parameters): lower is better, and under 2 apart the data can't tell two models "
                 "apart. BIC counts n as the number of failures."),
    })
    return payload, cache_id


#: Library wording that isn't for a results table: code (``zi=True``), class
#: names (GeneralizedOneRenewal) or a distribution's support.
_LIBRARY_WORDS = re.compile(r"`|\b[A-Z][a-z]+(?:[A-Z][a-z]+){2,}\b|outside the support|zi=True")
_TIE_WORDS = re.compile(r"tied event times|two failures at|time between failures above 0|outside the support")


def _first_tie(df: pd.DataFrame, mapping: dict) -> tuple | None:
    """The first system with two failures at the same time, and that time."""
    try:
        d, m = one_stream(df, mapping)
        ins = build_inputs(d, m)
        x, i = np.asarray(ins["x"], dtype=float), np.asarray(ins["i"])
        c = np.asarray(ins.get("c") if ins.get("c") is not None else np.zeros(x.size))
        n = np.asarray(ins.get("n") if ins.get("n") is not None else np.ones(x.size))
    except Exception:  # noqa: BLE001 - no tie to name
        left_out("recurrent._first_tie")
        return None
    seen: set = set()
    for xv, iv, cv, nv in zip(x, i, c, n):
        if cv != 0 or not np.isfinite(xv):
            continue
        if (iv, xv) in seen or nv > 1:
            return iv, xv
        seen.add((iv, xv))
    return None


def plain_fit_reason(reason: str, df: pd.DataFrame, mapping: dict, unit: str = "") -> str:
    """Why a Fit best candidate couldn't be fitted, in plain words with no
    closing full stop (the table adds it): a tie between two failures of
    one system (a renewal or imperfect-repair model needs a gap above 0) is
    named with its time; other library wording (code, class names) becomes
    one plain sentence (SWR-J01)."""
    text = (reason or "").strip().rstrip(".")
    if _TIE_WORDS.search(text):
        tie = _first_tie(df, mapping)
        if tie is not None:
            system, at = tie
            who = "" if mapping.get("one_stream") or not mapping.get("i") else f" of system {system}"
            u = f" {canonical_unit(unit).lower()}" if canonical_unit(unit) else ""
            return (f"two failures{who} at the same time (at {at:.6g}{u}): this model needs a time above 0 "
                    "between failures")
        return "this model needs a time above 0 between failures, and some are 0"
    if not text or _LIBRARY_WORDS.search(text):
        return "the fit's search found no best fit on this data"
    return text


def _per_system(payload: dict, df: pd.DataFrame, mapping: dict, windows, chosen: dict | None) -> None:
    """System by system: which systems the fit covers (``subset``, when only
    some), where each system's record ends (``termination.ends``, on a
    time-terminated fit without windows), each system's own rate and trend
    test (``system_rates``) and each system's downtime and cost
    (``system_costs``, when those columns are mapped)."""
    from backend import recurrent_systems as per

    if chosen:
        payload["subset"] = chosen
    term = payload.get("termination")
    if term and term.get("kind") == "time" and not (windows or mapping.get("ws")):
        try:
            ends = per.record_ends(build_inputs(df, mapping))
        except FitError:
            ends = None
        if ends:
            term["ends"] = _json_safe(ends)
    added = event_free_count(mapping.get("event_free"))
    if added:  # counted in the fit, and by number in the result: they have no names of their own
        _leave_out_added(payload, added)
    if not (windows or mapping.get("ws")):
        rows = [r for r in per.system_rates(build_inputs(df, mapping)) if not r["system"].startswith(EVENT_FREE_PREFIX)]
        if 1 < len(rows) + added and len(rows) <= per.MAX_RATES:
            payload["system_rates"] = _json_safe(rows)
            if mapping.get("i"):  # what its column calls a system: "part", "month"
                payload["system_name"] = str(mapping["i"])[:80]
    costs = per.system_costs(df, mapping, chosen)
    if costs:
        payload["system_costs"] = _json_safe(costs)


def _leave_out_added(payload: dict, n: int) -> None:
    """The systems added by number (:func:`with_event_free`) out of the lists that name each system, and how many
    there are, with what the model expects of each (``event_free``)."""
    def ours(row) -> bool:
        return str(row.get("system", "")).startswith(EVENT_FREE_PREFIX)

    rows = payload.get("system_residuals") or []
    expected = rows[0]["expected"] if rows else None  # every system ran to the one end, so it is the same for each
    if rows:
        payload["system_residuals"] = [r for r in rows if not ours(r)]
    nxt = payload.get("next_failure")
    if isinstance(nxt, dict) and nxt.get("units"):
        nxt["units"] = [r for r in nxt["units"] if not ours(r)]
    for group in (payload.get("termination") or {}).get("ends") or []:
        group["systems"] = [s for s in group["systems"] if not str(s).startswith(EVENT_FREE_PREFIX)]
    payload["event_free"] = _json_safe({"n": n, "expected": expected})


RECORD_END_NOTE = ("No end of record is given, so each system's record is taken to end at its last failure "
                   "(failure-terminated). That makes failures look closer together at the end than they were if "
                   "it ran on: enter when the record ended (for equipment still in service, its age today), or "
                   "pick the column that says how far each system's record goes, for a fair trend and MTBF.")


def _termination(payload: dict, mapping: dict, record_end) -> None:
    """How the record ends, said on every result: ``time`` (an end of test
    or end of record was given; ``end`` is the latest) or ``failure`` (each
    system ends at its last failure). ``source`` is what gave it: ``value``
    (a typed end of test), else ``data`` (a column, ``c = 1`` rows or
    observation windows)."""
    failure = any(w.get("id") == "no_record_end" for w in payload.get("warnings") or [])
    end = payload.get("end_of_observation")
    out = {"kind": "failure" if failure else "time", "end": end}
    if not failure:
        typed = record_end is not None and not (mapping.get("tr") or mapping.get("t"))
        out["source"] = "value" if typed else "data"
    payload["termination"] = _json_safe(out)


def _record_end_note(payload: dict, df: pd.DataFrame, mapping: dict, windows=None) -> None:
    """Warn when nothing says where each system's record ends: no window
    (``tr``), no window columns or typed windows, and no end-of-record row
    (``c = 1``). The fit then ends each system at its last failure."""
    if mapping.get("tr") or mapping.get("t") or mapping.get("ws") or mapping.get("we") or windows:
        return
    col = mapping.get("c")
    if col and col in df.columns:
        flags = censor_flags(df, col, mapping)
        if (flags == 1).any():
            return
    payload.setdefault("warnings", []).append({"id": "no_record_end", "text": RECORD_END_NOTE})


def _add_data_notes(payload: dict, df: pd.DataFrame, mapping: dict, n_blank: int = 0) -> None:
    notes = data_notes(df, mapping)
    if n_blank:
        notes.append(blank_modes_note(n_blank, mapping.get("mode") or "failure mode"))
    if notes:
        payload.setdefault("warnings", []).extend(notes)


def _fit_nhpp(model_id: str, inputs: dict, unit: str | None = None):
    """Fit a Poisson-process model. A Crow-AMSAA search that doesn't reach a
    verified maximum (it can wander off from its default start when systems
    are watched for different lengths) is started again from the same fit to
    the times rescaled to the unit interval, whose scale maps back exactly.
    Each system's window (``tr``) goes in as its end-of-observation row
    (:func:`backend.recurrent_models.observed`): SurPyval reads ``tr`` as
    right truncation since 0.25."""
    from backend.recurrent_models import observed

    fitter = MODELS[model_id]["fitter"]
    inputs = observed(inputs)[0]
    u = surpyval_unit(unit)  # the model's unit; the rescaled search below has none
    if model_id == "duane":
        para = fitter.fit(**inputs, unit=u)
        if duane_needs_twin():
            _attach_crow_twin(para, inputs)
        else:  # the rate and MTBF bounds: Crow's exact ones where they apply, as Crow-AMSAA gets
            _attach_crow_twin(para, inputs, attr="_reliafy_crow_bounds")
        return para
    if model_id in SOFTWARE_GROWTH:
        try:
            return fitter.fit(**inputs, unit=u)
        except ValueError as exc:
            if "no reliability growth" not in str(exc):
                raise
            what = "the expected total number of faults" if model_id in FINITE_FAULTS else "how fast the rate falls"
            raise FitError(f"The data show no reliability growth for {MODELS[model_id]['name']} to fit: the "
                           f"failures don't come slower as time goes on, so there's no estimate of {what}. Fit "
                           "Crow-AMSAA or a constant rate (HPP) instead, or test for longer, until the failures "
                           "slow.") from None
    if model_id != "crow_amsaa":
        return fitter.fit(**inputs, unit=u)
    with ignore_warnings(UserWarning):
        # an unverified maximum is retried below
        para = fitter.fit(**inputs, unit=u)
    if fit_state.passed(para):
        return para
    scale = float(np.max(inputs["x"])) if np.size(inputs["x"]) else 0.0
    if not np.isfinite(scale) or scale <= 0:
        return para
    scaled = dict(inputs, x=np.asarray(inputs["x"], dtype=float) / scale)
    if inputs.get("tl") is not None:
        scaled["tl"] = np.asarray(inputs["tl"], dtype=float) / scale
    if inputs.get("windows"):
        scaled["windows"] = {k: [(a / scale, b / scale) for a, b in v] for k, v in inputs["windows"].items()}
    try:
        with ignore_warnings():
            unit_fit = fitter.fit(**scaled)
        alpha, beta = (float(v) for v in np.asarray(unit_fit.params, dtype=float))
        if not (np.isfinite(alpha) and np.isfinite(beta)):
            return para
        retry = fitter.fit(**inputs, init=[alpha * scale, beta], unit=u)
    except Exception:  # noqa: BLE001 - keep the first fit
        left_out("recurrent._fit_nhpp")
        return para
    return retry if -retry.neg_ll() >= -para.neg_ll() or not np.all(np.isfinite(para.params)) else para


def _add_other_growth(payload: dict, para, model_id: str, inputs: dict, unit: str, wanted: bool) -> None:
    """On a software growth model: what the others say of the faults left, from the same data."""
    if wanted and model_id in SOFTWARE_GROWTH:
        payload["faults"]["others"] = _json_safe(other_growth(
            model_id, para, payload["end_of_observation"], lambda m: note_fit(_fit_nhpp(m, inputs, unit))))


def _add_marks(payload: dict, df: pd.DataFrame, mapping: dict, inputs: dict | None = None) -> None:
    """With a cause (failure-mode) column: the failure modes a growth
    projection classifies (#232), and the MCF of each cause (#65). Not for a
    gapped fit (the by-cause models take no windows)."""
    from backend import recurrent_models as extra

    if not mapping.get("mode"):
        return
    try:
        payload["failure_modes"] = failure_modes(df, mapping)
    except FitError:
        payload["failure_modes"] = None
    if payload.get("windows"):
        payload["by_cause"] = {"causes": [], "reason": "Failures by cause aren't available with observation "
                                                       "gaps (windows) yet."}
        return
    try:
        ins = build_inputs(df, mapping) if inputs is None else inputs
        keep = extra.keep_mask(df, mapping)
        payload["by_cause"] = _json_safe(extra.by_cause(ins, extra.cause_labels(df, mapping, keep),
                                                        payload.get("unit", "")))
    except FitError as exc:
        payload["by_cause"] = {"causes": [], "reason": client_message(exc)}


def _build_payload(np_model, para, inputs: dict, model_id: str, unit: str, gof_test: bool = True,
                   obs: dict | None = None) -> dict:
    x, i = inputs["x"], inputs["i"]
    n_systems = int(len(set(i.tolist())))
    n_events = failure_count(inputs)

    # Nonparametric MCF step (observed) with a 90% confidence band (``obs``:
    # counts at inspections bring their own, the panel-count MCF).
    from backend.recurrent_models import _observed
    if obs is None:
        obs = _observed(np_model, x if inputs.get("tr") is not None else None)
    nx, mcf_obs, lower, upper = obs["x"], obs["mcf"], obs["lower"], obs["upper"]

    # Parametric fit + fitted MCF over a smooth grid to the last observation.
    params_arr = np.asarray(para.params, dtype=float)
    # To the end of observation (a test that ran on past its last failure:
    # the curve reaches "now").
    t_hi = max(float(np.max(x)) if x.size else 1.0, end_of_observation(inputs))
    grid = np.linspace(0.0, t_hi, 200)
    with np.errstate(all="ignore"):
        fitted = np.asarray(para.mcf(grid), dtype=float)

    # The end of observation: the last event or end-of-test row, or the
    # latest observation window. The current ROCOF / MTBF and their bounds
    # are reported there — for a growth test, the demonstrated MTBF.
    t_end = end_of_observation(inputs)
    beta, _ = _power_law(model_id, params_arr)
    rocof, mtbf = _rates_at(para, t_end)

    param_names = _param_names(model_id, params_arr.size)
    cis = param_intervals(model_id, para)
    growth, growth_basis = growth_verdict(model_id, params_arr, cis)
    tests = trend_tests(para)
    payload = {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,  # every interval and band, two-sided; one saved before has none (95%)
        "family": "nhpp",
        "unit": canonical_unit(unit),
        "n_systems": n_systems,
        "n_events": n_events,
        "n_events_basis": "failures",  # end-of-record rows not counted (results saved before counted them)
        "model": {"id": model_id, "name": MODELS[model_id]["name"]},
        "fit_method": fit_method(model_id),
        "params": [{"name": n, "value": float(v), **({"ci": cis[n]} if n in cis else {})}
                   for n, v in zip(param_names, params_arr)],
        "beta": beta,
        "beta_ci": _shape_ci(model_id, cis),
        "growth": growth,
        "growth_basis": growth_basis,
        "end_of_observation": t_end,
        "rocof": rocof,
        "mtbf": mtbf,
        **rate_bounds(model_id, para, t_end),
        "mcf": {
            "observed": {"x": nx, "mcf": mcf_obs, "lower": lower, "upper": upper},
            "fitted": {"x": grid.tolist(), "mcf": fitted.tolist()},
        },
        # ``trend`` (Laplace) is kept for older readers; ``trend_tests`` has both.
        "trend": next((t for t in tests if t["id"] == "laplace"), None),
        "trend_tests": tests,
        "gof": _gof(para),
        "gof_test": cramer_von_mises(para, n_events) if gof_test else None,
        "system_residuals": (system_residuals(para, inputs.get("windows"), inputs)
                             if n_systems > 1 else None),
    }
    if model_id == "hpp":
        _exact_hpp(payload, inputs, params_arr, n_events, n_systems, t_end)
    if model_id in SOFTWARE_GROWTH:
        payload["faults"] = growth_faults(model_id, para, n_events, n_systems, t_end, cis)
        note = no_slowing_note(model_id, para, unit)
        if note:
            payload.setdefault("warnings", []).append(note)
    return _json_safe(payload)


def fit_from_params(model_id: str, params: list, horizon: float, unit: str = "") -> tuple:
    """Build a recurrent model from known parameters — no data. ``params`` is an
    ordered list of ``{name, value}`` (Crow-AMSAA / Duane: alpha, beta).
    ``horizon`` sets the time range for the fitted MCF curve and the point at
    which ROCOF/MTBF are reported. Returns ``(payload, cache_id)``. The observed
    MCF step, confidence band, and trend test need data, so are omitted."""
    if model_id not in MODELS:
        raise FitError(f"Unknown model '{model_id}'. Choose one of: {', '.join(MODEL_CHOICES)}.")
    fitter = MODELS[model_id]["fitter"]
    if model_id not in FROM_PARAMS_MODELS or not hasattr(fitter, "from_params"):
        raise FitError(f"“{MODELS[model_id]['name']}” can't be built from parameters: fit it to event data.")
    values = [float(p["value"]) for p in (params or []) if p.get("value") is not None]
    if len(values) < 2:
        raise FitError("Provide both parameters (alpha and beta).")
    try:
        horizon = float(horizon)
    except (TypeError, ValueError):
        raise FitError("Horizon must be a number.")
    if horizon <= 0:
        raise FitError("Horizon must be a positive time.")
    # The form always takes Crow-AMSAA-style (alpha = scale, beta = shape).
    # Duane's own parameters are (shape, b) with b = scale^(-shape).
    native = values
    if model_id == "duane":
        scale, shape = values[0], values[1]
        if scale <= 0 or shape <= 0:
            raise FitError("Both parameters must be positive.")
        native = [shape, scale ** (-shape)]
    try:
        para = fitter.from_params(native, unit=surpyval_unit(unit))
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(str(exc)) from exc
    return _params_payload(para, model_id, native, horizon, unit), store_live(para)


def _params_payload(para, model_id: str, values: list, horizon: float, unit: str) -> dict:
    grid = np.linspace(0.0, horizon, 200)
    with np.errstate(all="ignore"):
        fitted = np.asarray(para.mcf(grid), dtype=float)
    beta, _ = _power_law(model_id, values)
    # The ROCOF/MTBF at the horizon. Known parameters have no interval, so
    # the growth verdict is β against 1 itself.
    rocof, mtbf = _rates_at(para, horizon)
    growth, growth_basis = growth_verdict(model_id, values)
    payload = {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,  # every interval and band, two-sided; one saved before has none (95%)
        "unit": canonical_unit(unit),
        "n_systems": None,
        "n_events": None,
        "model": {"id": model_id, "name": MODELS[model_id]["name"]},
        "params": [{"name": n, "value": float(v)} for n, v in zip(_param_names(model_id, len(values)), values)],
        "beta": beta,
        "beta_ci": None,
        "growth": growth,
        "growth_basis": growth_basis,
        "rocof": rocof,
        "mtbf": mtbf,
        "mcf": {"observed": None, "fitted": {"x": grid.tolist(), "mcf": fitted.tolist()}},
        "trend": None,
        "trend_tests": [],  # trend tests, bounds and goodness of fit need event data
        "gof": [],  # no likelihood for a params-built model
        "from_params": True,
        "horizon": horizon,
    }
    return _json_safe(payload)
