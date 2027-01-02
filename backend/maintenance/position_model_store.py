"""Life models on positions, the model store side: reading the saved models behind a
position's rows, and what each row says (its summary, source, units, curves, whether
it is out of date). See position_models.py.
"""

from __future__ import annotations

import re

from backend.optional import noted
from backend.errors import client_message
from backend.maintenance import model_basis
from backend.maintenance.core import errors as _errors
from backend.maintenance.position_model_kinds import EVIDENCE_TYPE
from backend.numbers import finite_or_none as _num

# ---- the model store side ----------------------------------------------------------------

def fetcher(db, owners, hidden=frozenset()):
    """fetch(model_type, model_id): the saved model a reader can open, or None
    (each looked up once)."""
    from backend.services import alt as alt_service
    from backend.services import degradation as degradation_service
    from backend.services import models as models_service
    from backend.services import recurrent as recurrent_service

    from backend.services import rbds as rbds_service
    from backend.services import strategy_store

    from backend.maintenance import covariate_positions
    from backend.services import reliability_prediction as prediction_service

    getters = {"prediction": prediction_service.get_prediction, "model": models_service.get_model, "recurrent_model": recurrent_service.get_model,
               "degradation_model": degradation_service.get_model, "alt_model": alt_service.get_model,
               "rbd": rbds_service.get_rbd, "covariate_record": covariate_positions.record_doc,
               # A saved calculation an RCM decision links (a P-F interval the forecast counts a check by).
               "strategy_analysis": strategy_store.get_analysis}
    memo: dict = {}

    def fetch(model_type, model_id):
        key = (model_type, model_id)
        if key not in memo:
            get = getters.get(model_type)
            memo[key] = None if get is None or not model_id or model_id in hidden else get(db, model_id, owners)
        return memo[key]

    return fetch


def _ci(p: dict | None):
    ci = (p or {}).get("ci")
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        return _num(ci[0]), _num(ci[1])
    return _num((p or {}).get("lower")), _num((p or {}).get("upper"))


def _number(id_, label, value, lower=None, upper=None, unit="", bound=""):
    return {"id": id_, "label": label, "value": _num(value), "lower": _num(lower), "upper": _num(upper),
            "unit": unit or "", "bound": bound}


# Where a typed-in model's numbers come from, as Add a life model… offers them: the word its
# "Data behind it" shows in place of Assumed (Assumed stays for one typed in with no source).
ENTERED_SOURCE_WORDS = {"supplier's figure": "Supplier's figure", "handbook": "Handbook", "our estimate": "Our estimate"}


def entered_source_word(doc) -> str:
    """The source chosen for a typed-in model ("Supplier's figure", "Handbook", "Our estimate"),
    read from its notes' first line ("Supplier's figure: DS-200"), or "" for none of them."""
    said = entered_source(doc).split(":", 1)[0].strip().replace("\u2019", "'").lower()
    return ENTERED_SOURCE_WORDS.get(said, "")


def _quality(count, kind: str, *, assumed=False, warning=None, what="failures", source="") -> dict:
    """One word on how much to trust a fit, with why: Assumed (parameters typed in, no
    data), or the source they were typed in from (Supplier's figure, Handbook, Our
    estimate), Check (the fit came with a warning), Rough (under 5 failures), Fair (under
    15) or Good. The thresholds are the fitting's own (loop.FEW_FAILURES, fitting.FEW_FAILURES)."""
    if assumed and source:
        return {"word": source, "tone": "neutral",
                "why": f"Its parameters were typed in ({source.lower()}), not fitted to data."}
    if assumed:
        return {"word": "Assumed", "tone": "neutral", "why": "Its parameters were typed in, not fitted to data."}
    if warning:
        return {"word": "Check", "tone": "warning", "why": str(warning)[:300]}
    if count is None:
        return {"word": "", "tone": "neutral", "why": ""}
    few, enough = (3, 8) if kind == "degradation" else (5, 15)
    n = int(count)
    said = f"{n:,} {what if n != 1 else what.rstrip('s')}"
    if n < few:
        return {"word": "Rough", "tone": "warning", "why": f"{said}: treat the numbers as rough."}
    if n < enough:
        return {"word": "Fair", "tone": "neutral", "why": f"{said}: usable, with wide bounds."}
    return {"word": "Good", "tone": "success", "why": f"{said}."}


DIST_LABELS = {"weibull": "Weibull", "exponential": "Exponential", "lognormal": "Lognormal", "normal": "Normal",
               "gamma": "Gamma", "loglogistic": "Log-logistic", "gumbel": "Gumbel"}


def summary(model_type: str, doc) -> dict:
    """A saved model in a row: its kind in words, family, unit, the headline numbers
    (with bounds where it has them), the data behind it and a one-word quality."""
    if model_type == "covariate_record":
        from backend.maintenance import covariate_positions

        return covariate_positions.summary(doc)
    r = dict(getattr(doc, "results", None) or {})
    unit = r.get("unit") or ""
    out = {"name": doc.name, "unit": unit, "family": "life", "kind": "", "numbers": [], "counts": {},
           "quality": _quality(None, "life"), "path": None, "trend": None,
           # The two-sided bounds' level: 90%; a repairable fit saved before the rule kept 95%.
           "ci_level": float(r.get("ci_level") or (0.95 if model_type == "recurrent_model" else 0.9))}
    if model_type == "model":
        kind = getattr(doc, "kind", "distribution")
        dist = r.get("distribution_id") or getattr(doc, "distribution_id", "")
        out["path"] = f"/models/m/{doc.id}"
        # "Adjust for conditions…" on its row (model_adjust.py): a single-distribution life model.
        from backend.services import model_adjust

        try:
            out["adjustable"] = model_adjust.why_not(doc) is None
        except Exception:  # noqa: BLE001 - an odd old document: not offered
            noted("maintenance.position_model_store.summary")
            out["adjustable"] = False
        split = r.get("split") or {}
        failed = split.get("failed")
        if failed is None and isinstance((r.get("plot") or {}).get("scatter"), dict):
            failed = len(r["plot"]["scatter"].get("x") or [])
        out["counts"] = {"failures": failed, "suspensions": split.get("running"), "n": r.get("n")}
        assumed = not getattr(doc, "dataset_id", "") and kind == "distribution"
        if kind == "joint":
            out.update(family="condition", kind="Condition and life", path=f"/models/joint/{doc.id}")
            out["counts"] = {"failures": r.get("n_events"), "suspensions": r.get("n_running"), "n": r.get("n_items")}
            if r.get("marker"):
                out["numbers"].append({"id": "marker", "label": "Reading", "text": r["marker"]
                                       + (f" ({r['marker_unit']})" if r.get("marker_unit") else "")})
            out["quality"] = _quality(r.get("n_events"), "life")
            return out
        if kind == "competing_risks":
            out["kind"] = "Competing risks"
            out["counts"] = {"failures": r.get("failed"), "suspensions": r.get("running"), "n": r.get("n")}
            out["quality"] = _quality(r.get("failed"), "life")
            return out
        params = {str(p.get("name")): p for p in r.get("params") or []}
        label = DIST_LABELS.get(dist) or r.get("distribution") or dist or "Model"
        spec = getattr(doc, "spec", None) or {}
        if assumed and spec.get("params_only") and not spec.get("per_demand") and dist in DIST_LABELS:
            # Typed in: its numbers, so the row can offer Edit parameters… (no unlink and enter again).
            out["entered"] = {"distribution": dist, "unit": spec.get("unit") or unit,
                              "params": {k: _num(v.get("value")) for k, v in params.items()}}
        if spec.get("version") and int(spec["version"]) > 1:
            # Edited since it was saved (Edit parameters…): which version this is, when, and what it was.
            out["edited"] = edited_words(spec)
        if kind == "regression":
            # A covariate (e.g. proportional-hazards) model as fitted: its covariates, and the figures at the
            # training data's averages; the stress at a position is set where it's used (an RBD block, a calculation).
            names = [c.get("name") for c in (r.get("functions") or {}).get("covariates") or [] if c.get("name")]
            means = r.get("at_covariate_means") or {}
            out["kind"] = r.get("distribution") or "Covariate model"
            out["covariates"] = names
            out["covariate_words"] = f"covariate model, covariates: {', '.join(names)}" if names else "covariate model"
            if r.get("tvc"):
                # One kind, covariate models, however fitted (Derryn, 22 Nov 2026): the data is the note.
                out["covariate_words"] += ", fitted from readings that change over time"
            if means.get("mttf") is not None:
                out["numbers"].append(_number("mean", "Mean life", means.get("mttf"), None, None, unit))
            if means.get("b10") is not None:
                out["numbers"].append(_number("b10", "B10 life", means.get("b10"), None, None, unit))
            if means.get("covariates"):
                at = ", ".join(f"{c.get('name')} {_num(c.get('value')):g}" for c in means["covariates"]
                               if _num(c.get("value")) is not None)
                out["numbers"].append({"id": "reference", "label": "at", "text": f"the fit's average covariates ({at})"})
            out["quality"] = _quality(failed, "life", warning=r.get("fit_warning"))
            return out
        if kind == "two_clock":
            # Two clocks: what one unit of the second clock costs, and the life at the fleet's typical rate
            # (the row's own rate, from the position's operating plan or set by hand, is in the detail).
            from backend import two_clocks

            words = two_clocks.results_words(r)
            k = params.get("k") or {}
            out["kind"] = r.get("distribution") or "Two clocks"
            if k.get("value") is not None:
                lo, hi = _ci(k)
                label = f"{words['first_word'][:1].upper()}{words['first_word'][1:]} per {words['second_one']}"
                out["numbers"].append(_number("k", label, k.get("value"), lo, hi, unit))
            row = next((x for x in r.get("rate_table") or [] if x.get("label") == "Typical"), None)
            if row and row.get("b10") is not None:
                out["numbers"].append(_number("b10", f"B10 life at {row.get('rate_words')}", row["b10"],
                                              row.get("b10_lower"), None, unit, "lower"))
            out["quality"] = _quality(failed, "life")
            return out
        if r.get("method") == "bayesian_update":
            # Posterior medians with 90% credible intervals (bayes_life.py), never confidence bounds.
            bayes = r.get("bayes") or {}
            out["kind"] = f"{label} (Bayesian)"
            out["credible"] = True
            out["credible_level"] = float(r.get("credible_level") or 0.9)
            out["bayes_source"] = bayes_source(r)
            if dist == "weibull" and "alpha" in params and "beta" in params:
                lo, hi = _ci(params["alpha"])
                out["numbers"].append(_number("char_life", "Characteristic life", params["alpha"].get("value"), lo, hi,
                                              unit, "credible"))
                lo, hi = _ci(params["beta"])
                out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi, "", "credible"))
            for key, label_ in (("mean", "Mean life"), ("b10", "B10 life")):
                b = bayes.get(key) or {}
                if b.get("point") is not None:
                    out["numbers"].append(_number(key, label_, b.get("point"), b.get("lower"), b.get("upper"), unit,
                                                  "credible"))
            out["quality"] = {"word": "Bayesian", "tone": "neutral",
                              "why": bayes.get("label") or "A Bayesian update of a baseline with this history."}
            return out
        out["kind"] = label if kind == "distribution" else (r.get("distribution") or label)
        hr = _num((r.get("extras") or {}).get("hr"))
        if kind == "distribution" and hr is not None and hr != 1:
            # Adjusted for conditions (model_adjust.py): its scale isn't the parameter shown, so the
            # row gives the ratio (and a Weibull's shape, which it keeps); mean and B10 follow, with hr.
            out["adjusted"] = r.get("adjusted") or {"hazard_ratio": hr}
            if dist == "weibull" and "beta" in params:
                lo, hi = _ci(params["beta"])
                out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi))
            out["numbers"].append(_number("hr", "Hazard ratio", hr, None, None, ""))
        elif kind == "distribution" and dist == "weibull" and "alpha" in params and "beta" in params:
            lo, hi = _ci(params["alpha"])
            out["numbers"].append(_number("char_life", "Characteristic life", params["alpha"].get("value"), lo, hi, unit))
            lo, hi = _ci(params["beta"])
            out["numbers"].append(_number("shape", "Shape", params["beta"].get("value"), lo, hi))
        elif kind == "distribution" and dist == "exponential" and "failure_rate" in params:
            rate = _num(params["failure_rate"].get("value"))
            lo, hi = _ci(params["failure_rate"])
            out["numbers"].append(_number("mtbf", "MTBF", 1 / rate if rate else None, 1 / hi if hi else None,
                                          1 / lo if lo else None, unit))
        life = r.get("life") or {}
        mttf = life.get("mttf") or {}
        if mttf.get("value") is not None:
            out["numbers"].append(_number("mean", "Mean life", mttf.get("value"), mttf.get("lower"), None, unit,
                                          "lower"))
        b10 = next((b for b in life.get("b_lives") or [] if b.get("label") == "B10"), None)
        if b10 and b10.get("value") is not None:
            out["numbers"].append(_number("b10", "B10 life", b10.get("value"), b10.get("lower"), None, unit, "lower"))
        out["quality"] = _quality(failed, "life", assumed=assumed, warning=r.get("fit_warning"),
                                  source=entered_source_word(doc) if assumed else "")
        return out
    if model_type == "recurrent_model":
        out["path"] = f"/models/recurrent/{doc.id}"
        family = (r.get("family") or "").upper()
        model = r.get("model") or {}
        out["family"] = "repairable"
        out["kind"] = f"Repairable ({family})" if family else f"Repairable ({model.get('name') or 'model'})"
        rate_lo, rate_hi = (r.get("rocof_ci") or [None, None])[:2] if r.get("rocof_ci") else (None, None)
        if r.get("rocof") is not None:
            out["numbers"].append(_number("rate", "Failure rate now", r.get("rocof"), rate_lo, rate_hi,
                                          f"per {unit.lower().rstrip('s')}" if unit else ""))
        if r.get("mtbf") is not None:
            lo, hi = (r.get("mtbf_ci") or [None, None])[:2] if r.get("mtbf_ci") else (None, None)
            out["numbers"].append(_number("mtbf", "MTBF now", r.get("mtbf"), lo, hi, unit))
        growth = r.get("growth") or (r.get("trend") or {}).get("trend")
        words = {"deteriorating": "Getting worse", "increasing": "Getting worse", "improving": "Getting better",
                 "decreasing": "Getting better", "steady": "Steady", "none": "Steady", "constant": "Steady"}
        if growth:
            out["trend"] = words.get(str(growth).lower(), str(growth).capitalize())
        out["counts"] = {"failures": r.get("n_events"), "systems": r.get("n_systems")}
        out["quality"] = _quality(r.get("n_events"), "life", assumed=not getattr(doc, "dataset_id", ""),
                                  what="failures")
        return out
    if model_type == "degradation_model":
        out["path"] = f"/models/degradation/{doc.id}"
        out["family"] = "degradation"
        out["kind"] = "Degradation"
        path = (r.get("path_model") or {}).get("name")
        if r.get("threshold") is not None:
            mu = r.get("measurement_unit") or ""
            out["numbers"].append({"id": "threshold", "label": "Fails at",
                                   "text": f"{_num(r['threshold']):g}{(' ' + mu) if mu else ''}"
                                           + (f" · {path.lower()} path" if path else "")})
        life_model = r.get("life_model") or {}
        if life_model.get("mean") is not None:
            out["numbers"].append(_number("mean", "Mean life", life_model.get("mean"), None, None, unit))
        out["counts"] = {"units": r.get("n_units"), "readings": r.get("n_measurements")}
        out["quality"] = _quality(r.get("n_units"), "degradation", what="units measured")
        return out
    if model_type == "alt_model":
        out["path"] = f"/models/alt/{doc.id}"
        out["family"] = "accelerated"
        out["kind"] = f"Accelerated life ({r.get('distribution') or 'model'})"
        out["counts"] = {"failures": r.get("n_failures"), "n": r.get("n")}
        out["quality"] = _quality(r.get("n_failures"), "life")
        # The model as fitted: its stresses, and the life at its lowest tested level (the stress at a
        # position is set where the model is used: an RBD block, a calculation).
        labels = [st.get("label") or st.get("column") or "" for st in r.get("stresses") or []]
        out["covariates"] = labels
        plain = [re.sub(r"\s*\(.*?\)", "", x).strip().lower() or x for x in labels]  # "Temperature (°C)" → "temperature"
        out["covariate_words"] = f"accelerated life, stress: {', '.join(plain)}" if labels else "accelerated life"
        ref = _alt_reference(r)
        if ref:
            lo, hi = (ref["level"].get("own") or {}).get("life_ci") or (None, None)
            out["numbers"].append(_number("char_life", "Characteristic life", ref["level"].get("characteristic_life"),
                                          lo, hi, unit))
            out["numbers"].append({"id": "reference", "label": "at", "text": f"its lowest tested stress ({ref['words']})"})
        return out
    return out


def _alt_reference(results: dict) -> dict | None:
    """An ALT's lowest tested level, {level, stress, words}: the reference its row and plot show."""
    levels = sorted([lvl for lvl in results.get("levels") or [] if lvl.get("stress")], key=lambda lvl: lvl["stress"])
    if not levels:
        return None
    stresses = results.get("stresses") or []
    words = []
    for i, v in enumerate(levels[0]["stress"]):
        st = stresses[i] if i < len(stresses) else {}
        unit = st.get("unit") or ""
        words.append(f"{st.get('label') or st.get('column') or 'stress'} {_num(v):g}{(' ' + unit) if unit else ''}")
    return {"level": levels[0], "stress": levels[0]["stress"], "words": ", ".join(words)}


def alt_bound_stress(link: dict | None, results: dict) -> dict | None:
    """An ALT linked with every stress fixed at its position (covariate_positions.py), {stress, words}:
    the stresses in the model's units (kelvin for a temperature), in its stress order, and in words
    in the unit they were entered ("Temperature 50 °C, Load 0.6"). None when some stress is open."""
    b = ((link or {}).get("source") or {}).get("binding") or {}
    if b.get("source") != "alt" or not isinstance(b.get("fixed"), dict):
        return None
    stresses = results.get("stresses") or []
    if not stresses:
        return None
    values, words = [], []
    for i, st in enumerate(stresses):
        key = str(st.get("column") or st.get("label") or f"stress_{i + 1}")
        v = b["fixed"].get(key)
        if not isinstance(v, (int, float)):
            return None
        values.append(float(v))
        unit = st.get("unit") or ""
        shown = float(v)
        if unit == "K" and st.get("entered_unit") == "°C":
            unit, shown = "°C", shown - 273.15
        elif unit == "K" and st.get("entered_unit") == "°F":
            unit, shown = "°F", (shown - 273.15) * 9.0 / 5.0 + 32.0
        words.append(f"{st.get('label') or key} {_num(shown):g}{(' ' + unit) if unit else ''}")
    return {"stress": values, "words": ", ".join(words)}


def _alt_at_position(db, owners, doc, link: dict | None) -> tuple[dict, dict] | None:
    """The ALT evaluated at the stresses its position fixes: (evaluation, {stress, words}), or None."""
    at = alt_bound_stress(link, dict(doc.results or {}))
    if not at:
        return None
    from backend.services import alt as alt_service

    try:
        return alt_service.evaluate(db, doc.id, at["stress"], owners), at
    except Exception:  # noqa: BLE001 - the row falls back to the model as fitted
        noted("maintenance.position_model_store._alt_at_position")
        return None


def bayes_source(results: dict) -> str:
    """A Bayesian update's Source in words: its baseline and its data ("Bayesian update of an
    assumed seal-and-bearing baseline · 0 failures, 1 suspension")."""
    bayes = results.get("bayes") or {}
    split = results.get("split") or {}
    f, s = int(split.get("failed") or 0), int(split.get("running") or 0)
    base = (bayes.get("baseline") or {}).get("name") or "a baseline"
    return (f"Bayesian update of {base} · {f} failure{'' if f == 1 else 's'}, "
            f"{s} suspension{'' if s == 1 else 's'}")


def rbds_using(db, owners, hidden=frozenset()) -> dict:
    """{model id: [{id, name}]}: the reader's RBDs with a block on each saved model."""
    from backend.services import rbds as rbds_service

    keys = ("modelId", "model_id", "saved_model_id")
    out: dict = {}
    for rbd in rbds_service.list_rbds(db, owners, hidden):
        seen = set()
        for node in (rbd.graph or {}).get("nodes") or []:
            data = node.get("data") or {}
            for part in ("model", "repair"):
                m = data.get(part)
                if isinstance(m, dict):
                    for k in keys:
                        if isinstance(m.get(k), str) and m[k]:
                            seen.add(m[k])
        for mid in seen:
            out.setdefault(mid, []).append({"id": rbd.id, "name": rbd.name})
    return out


def _date_words(iso) -> str:
    try:
        from datetime import datetime as _dt

        d = _dt.fromisoformat(str(iso).replace("Z", "+00:00"))
        return f"{d.day} {d.strftime('%b %Y')}"
    except (TypeError, ValueError):
        return ""


_PARAM_WORDS = {"alpha": "α", "beta": "β", "failure_rate": "failure rate", "mu": "μ", "sigma": "σ"}


def edited_words(spec: dict) -> dict | None:
    """A model edited from parameters: {version, at, was, text} ("Version 2, edited 2 Dec 2026; was
    Weibull, alpha 3,000, beta 1.4, in hours"), or None for one never edited."""
    version = int((spec or {}).get("version") or 1)
    if version <= 1:
        return None
    prev = ((spec or {}).get("versions") or [{}])[-1] or {}
    nums = ", ".join(f"{_PARAM_WORDS.get(p.get('name'), p.get('name'))} {_num(p.get('value')):,g}" for p in prev.get("params") or []
                     if isinstance(p, dict) and isinstance(p.get("value"), (int, float)))
    dist = DIST_LABELS.get(prev.get("distribution_id")) or prev.get("distribution_id") or ""
    was = ", ".join(x for x in (dist, nums) if x) + (f", in {str(prev.get('unit')).lower()}" if prev.get("unit") else "")
    at = _date_words(spec.get("edited_at") or prev.get("to"))
    text = f"Version {version}, edited{' ' + at if at else ''}" + (f"; version {version - 1} was {was}" if was else "")
    return {"version": version, "at": spec.get("edited_at") or prev.get("to"), "was": was, "text": text}


def describe(m, db, owners, hidden, links: list[dict], age: float | None = None) -> list[dict]:
    """Each link with its model's summary (``model`` null when the reader can't open it
    any more: deleted, or not theirs) and what uses the model: the RCM decisions that
    link it as evidence and the RBDs with a block on it; ``unit_check``: a life in a unit no counter
    ageing its position counts (:func:`unit_check`), else None."""
    fetch = fetcher(db, owners, hidden)
    decisions = m.decisions_using() if links else {}
    rbds = rbds_using(db, owners, hidden) if links else {}
    # The tasks whose interval an Optimise rests on each model ("sets the interval of").
    from backend.maintenance.task_optimise import tasks_set_by

    sets = tasks_set_by(m, db, owners, hidden, [x["model_id"] for x in links if x["model_type"] in ("model", "degradation_model")])
    out = []
    checked: dict = {}  # (position, unit): its unit check, worked out once
    for link in links:
        doc = fetch(link["model_type"], link["model_id"])
        etype = EVIDENCE_TYPE.get(link["model_type"])
        used = decisions.get((etype, link["model_id"]), []) if etype else []
        if link["model_type"] == "rbd":
            model = rbd_summary(db, owners, doc, age) if doc is not None else None
        else:
            model = summary(link["model_type"], doc) if doc is not None else None
        if link["model_type"] == "recurrent_model" and model is not None:
            model = repairable_rate_now(m, link, doc, model)
        if link["model_type"] == "alt_model" and model is not None:
            # Every stress fixed at this position: the life there, not at the lowest tested stress.
            got = _alt_at_position(db, owners, doc, link)
            if got:
                ev, at = got
                life = (ev.get("bounds") or {}).get("characteristic_life") or {}
                value = life.get("value", (ev.get("metrics") or {}).get("characteristic_life"))
                lo, hi = life.get("ci") or (None, None)
                model = {**model, "numbers": [
                    _number("char_life", "Characteristic life", value, lo, hi, model.get("unit") or ""),
                    {"id": "reference", "label": "at", "text": f"the stress fixed here ({at['words']})"}]}
        text = (model or {}).get("bayes_source") or source_text(link)
        if link.get("role") == "assigned" and doc is not None and link["model_type"] == "model" \
                and not (link.get("source") or {}).get("adjusted"):
            # A model typed in with where its numbers come from (#1013): "Supplier's figure: DS-200".
            said = entered_source(doc)
            if said:
                text = said
        if (link.get("source") or {}).get("binding_words"):  # covariates fixed here (covariate_positions.py)
            text = f"{text} ({link['source']['binding_words']})"
        elif link.get("role") == "library" and doc is not None and link["model_type"] == "model":
            # A record with every covariate set here (a pipe's length...): its covariates, fixed, read
            # from the saved model (one saved before covariates kept only its length).
            from backend.maintenance.library_models import covariates_of

            fixed = covariates_of(getattr(doc, "results", None))
            if fixed["words"]:
                text = f"{text} (fixed here: {fixed['words']})"
        if link["model_type"] == "rbd":
            text = rbd_source(link, model)
        if model and model.get("covariate_words") and link.get("role") in ("assigned", "design"):
            text = f"{text} ({model['covariate_words']})"
        if model and is_prediction(link):
            # A parts count (or a built item's copy of its design's): said as one, with what it
            # covers in the headline and its figures rounded as the parts count rounds them (W4).
            pred = prediction_doc_of(db, owners, link, doc)
            model = {**model, "kind": "Prediction (parts count)", "family": "life",
                     "numbers": [_round_number(n) for n in model.get("numbers") or []],
                     "quality": {"word": "Predicted", "tone": "neutral",
                                 "why": "A handbook parts count: no failure data behind it, and no bounds."}}
            covers = prediction_covers((pred.results or {}) if pred is not None else {})
            if covers:
                model["covers"] = covers
        check = None
        if model and model.get("family") == "life" and link["model_type"] == "model":
            key = (link.get("position_id"), model.get("unit"))
            if key not in checked:
                checked[key] = unit_check(m, *key)
            check = checked[key]
        out.append({**link, "model": model,
                    "source_text": text, "stale": stale(m, link), "unit_check": check,
                    "used_by": {"decisions": used, "rbds": rbds.get(link["model_id"], []),
                                "tasks": sets.get(link["model_id"], [])}})
    return out


def _age_words(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.3g}"


def repairable_rate_now(m, link: dict, doc, model: dict) -> dict:
    """A repairable model's row: its failure rate and MTBF "now" at the position's age (its item's
    counter, else its duty since fitted: the age missions read, rbd_tree_plan.block_age), from the
    model's own intensity. Where no age can be read, or the model can't be evaluated at one, the
    stored figures stay, labelled with where they're taken (the end of its record, or the horizon of
    a model typed in), never "now"."""
    from backend import recurrent as recurrent_fit
    from backend.maintenance import rbd_tree_plan
    from backend.units import unit_in_text

    r = getattr(doc, "results", None) or {}
    unit = r.get("unit") or ""
    nums = model.get("numbers") or []
    if not any(n.get("id") in ("rate", "mtbf") for n in nums):
        return model
    age, rate = None, None
    position = m.s.node(m.org, link.get("position_id")) if link.get("position_id") else None
    if position is not None and unit:
        try:
            age = _num(rbd_tree_plan.block_age(m, position, unit).get("age"))
        except Exception:  # noqa: BLE001 - no age: the stored figures, said where they're from
            noted("maintenance.position_model_store.repairable_rate_now")
            age = None
    if age is not None and age > 0 and (r.get("model") or {}).get("id") and r.get("params"):
        try:
            live = recurrent_fit._as_cif_model({"model_id": r["model"]["id"], "params": r["params"]})
            rate, _ = recurrent_fit._rates_at(live, age)
        except Exception:  # noqa: BLE001 - a family with no closed-form intensity
            noted("maintenance.position_model_store.repairable_rate_now")
            rate = None
    words = unit_in_text(unit) or unit.lower()
    if rate is not None and rate > 0:
        at = f"at {_age_words(age)} {words} (its age now)"
        out = []
        for n in nums:
            if n.get("id") == "rate":
                n = {**_number("rate", "Failure rate now", rate, None, None, n.get("unit")), "at": at}
            elif n.get("id") == "mtbf":
                n = {**_number("mtbf", "MTBF now", 1.0 / rate, None, None, n.get("unit")), "at": at}
            out.append(n)
        return {**model, "numbers": out, "rate_age": age}
    ref = _num(r.get("horizon")) if r.get("from_params") else _num(r.get("end_of_observation"))
    where = "the model's horizon" if r.get("from_params") else "the end of its record"
    at = f"at {_age_words(ref)} {words} ({where})" if ref else f"at {where}"
    out = []
    for n in nums:
        if n.get("id") == "rate":
            n = {**n, "label": "Failure rate", "at": at}
        elif n.get("id") == "mtbf":
            n = {**n, "label": "MTBF", "at": at}
        out.append(n)
    return {**model, "numbers": out}


def _counter_row(m, counter: dict) -> dict:
    """The counter an age was read on, and where it is: {id, name, on {id, name, kind}, reading, read_on}."""
    held = m.s.out(m.org, counter["id"], "ON")
    return {"id": counter["id"], "name": counter.get("name") or "",
            "on": {"id": held[0]["id"], "name": held[0].get("name") or "",
                   "kind": held[0]["label"].lower()} if held else None,
            "reading": counter.get("reading"), "read_on": counter.get("read_on")}


def ages_now(m, fetch, position_id: str) -> list[dict]:
    """Each life attached to a position (not its RBD or a parts count), with the fitted item's age now
    in that life's own unit: the age its forecasts, missions and model panel read
    (rbd_tree_plan.block_age). A life in a measure of use reads the nearest counter in that unit: the
    item's own, the position's, one on a position above it, or one on the asset it's at (a set, an
    aircraft), so a counter on the asset ages every part in it. Each row: {link_id, model, unit, age,
    basis, note, fitted_on, counter {id, name, on {id, name, kind}}} or {link_id, model, unit, age None,
    reason, needs}, ``needs`` saying what would give it one where nothing is fitted: {reading: whether a counter's
    reading would do (a life in a measure of use), counter: the one there with no reading yet, design: a design's
    position, which never has an age}; with ``unit_check`` where no counter ageing it counts its life's unit (:func:`unit_check`), and
    ``mission_age`` {age, note, counter} where nothing is fitted but a counter counts its use: the age a
    mission started as today takes. ``life_data`` stays the calendar (days in service, for fitting)."""
    from backend.maintenance import rbd_tree_plan
    from backend.maintenance.service import _is_calendar, _norm_unit

    position = m.s.node(m.org, position_id)
    if position is None:
        return []
    out = []
    for link in m._model_links(position_id):
        if link.get("model_type") == "rbd" or is_prediction(link):
            continue
        doc = fetch(link["model_type"], link["model_id"])
        unit = str(((getattr(doc, "results", None) or {}).get("unit") or "") if doc is not None else "").strip()
        row = {"link_id": link["id"], "model": link.get("name") or "", "unit": unit}
        check = unit_check(m, position_id, unit) if link.get("model_type") == "model" else None
        if check:
            row["unit_check"] = check
        if not unit:
            out.append(row | {"age": None, "reason": "its life has no unit" if doc is not None
                              else "its model can't be opened"})
            continue
        got = rbd_tree_plan.block_age(m, position, unit)
        if got.get("age") is None:
            row |= {"age": None, "reason": got.get("reason") or "no age to read"}
            # Nothing fitted, but a counter counts its use: the age a mission started as today takes.
            taken = {} if m.current_fitment(position_id) else rbd_tree_plan.block_age(m, position, unit,
                                                                                      unfitted_counter=True)
            if taken.get("age") is not None:
                row["mission_age"] = {"age": round(float(taken["age"]), 2), "note": taken["note"],
                                      "counter": _counter_row(m, taken["counter"])}
            elif taken:
                unread = taken.get("counter")
                row["needs"] = {"reading": not _is_calendar(_norm_unit(unit)),
                                "design": bool(m._top_of(position_id).get("design")),
                                "counter": _counter_row(m, unread) if unread else None}
            out.append(row)
            continue
        row |= {"age": round(float(got["age"]), 2), "basis": got.get("basis") or "", "note": got.get("note") or "",
                "fitted_on": got.get("fitted_on")}
        counter = got.get("counter")
        if counter and counter.get("id"):
            row["counter"] = _counter_row(m, counter)
            # Read some days ago: the age is the reading plus what its plan (or rate) adds since.
            if got.get("projected"):
                row["projected"] = {"added": round(float(got["projected"]["added"]), 2), "by": got["projected"]["by"]}
        out.append(row)
    return out


def is_prediction(link: dict) -> bool:
    """A parts-count row: the position's own (role prediction), or a built item's copy of its
    design's (role design, from a prediction)."""
    return link.get("role") == "prediction" or (
        link.get("role") == "design" and (link.get("source") or {}).get("design_role") == "prediction")


def prediction_doc_of(db, owners, link: dict, model_doc=None):
    """The saved parts count behind a parts-count row (its own link names it; a built item's copy
    reads it from the model), or None."""
    from backend.services import reliability_prediction as rp

    pid = (link.get("source") or {}).get("prediction_id") or (
        (getattr(model_doc, "results", None) or {}).get("prediction_id") if model_doc is not None else None)
    return rp.get_prediction(db, pid, owners) if pid else None


def _sig3(x: float) -> float:
    import math

    if not x:
        return x
    return round(x, 2 - int(math.floor(math.log10(abs(x)))))


def _round_number(n: dict) -> dict:
    """A parts count's figure shown to three significant figures (``text``), as its own page
    writes it, so one page never shows 5,768 and 5,770 for the same MTBF."""
    if not isinstance(n, dict) or n.get("text") or not isinstance(n.get("value"), (int, float)):
        return n
    v = _sig3(float(n["value"]))
    unit = str(n.get("unit") or "").lower()
    shown = f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.3g}"
    return {**n, "text": f"{shown}{(' ' + unit) if unit else ''}"}  # the value itself stays exact


def prediction_covers(results: dict) -> dict | None:
    """What a parts count leaves out, for its headline: {short ("electronics only: 3 lines left
    out"), words (with the lines' names), left_out: [{name, quantity, why}]}, or None when it
    covers its whole parts list. Why: "MTBF 5,768 h · All failures of this position" over a
    count that left out the battery, propellers and airframe overstated what it covers."""
    def q(ln):
        n = ln.get("quantity") or 1
        return ln.get("name") or ln.get("reference") or "a line", n

    out = []
    for key, why in (("excluded", "not an electronic part"), ("unassigned", "no handbook part type"),
                     ("needs_conditions", "needs its conditions"), ("left_out", "left out by hand")):
        for ln in results.get(key) or []:
            name, n = q(ln)
            out.append({"name": name, "quantity": n, "why": why})
    if not out:
        return None
    k = len(out)
    electronic = any(x["why"] == "not an electronic part" for x in out)
    lead = "electronics only" if electronic else "part of the parts list"
    short = f"{lead}: {k} line{'s' if k != 1 else ''} left out"
    names = "; ".join(_qty_name(x) for x in out[:8])
    more = f" and {k - 8} more" if k > 8 else ""
    return {"short": short, "words": f"{short[0].upper()}{short[1:]} ({names}{more})", "left_out": out}


def _qty_name(x: dict) -> str:
    return x["name"] if x["quantity"] == 1 else f"{x['name']} ×{x['quantity']:g}"


def _placeholders(graph: dict) -> list[str]:
    """The blocks of a built diagram with no model (or, built before, a placeholder)."""
    out = []
    for n in (graph or {}).get("nodes") or []:
        d = n.get("data") or {}
        if (d.get("model") or {}).get("placeholder") or (
                n.get("type") == "component" and not d.get("model") and not d.get("rbd")
                and d.get("state") not in ("working", "failed")):
            out.append(d.get("label") or n.get("id"))
    return out


def rbd_summary(db, owners, doc, age: float | None = None) -> dict:
    """An RBD in a row: the system's mean life, B10 and (with ``age``) reliability there, from the exact
    analysis (no simulation: a repairable diagram's availability is simulated on its own page),
    and its placeholders."""
    from backend.services import rbds as rbds_service

    from backend.services import rbd_placeholders

    graph = doc.graph or {}
    unit = graph.get("unit") or ""
    blocks = [n for n in graph.get("nodes") or [] if n.get("type") not in ("input", "output")]
    # Placeholders counted through every sub-system (W2, 19 Nov 2026): a diagram of six
    # sub-systems whose 27 blocks are all placeholders says "27 of 27", never "1 placeholder".
    resolve_subsystem, _ = rbds_service.resolvers(db, owners)
    t = rbd_placeholders.tally(graph, resolve_subsystem)
    ph = list(t["names"])
    most = rbd_placeholders.mostly(t)
    out = {"name": doc.name, "unit": unit, "family": "rbd", "kind": "RBD", "numbers": [], "trend": None,
           # blocks: the diagram's own; placeholders: basic blocks that are placeholders, at any depth.
           "counts": {"blocks": len(blocks), "placeholders": t["placeholders"], "basic_blocks": t["basic"],
                      "basic_placeholders": t["placeholders"], "nested": rbd_placeholders.nested(t)},
           "placeholders": ph, "placeholder_blocks": rbd_placeholders.summary(t),
           "path": f"/systems/b/{doc.id}", "repairable": bool(graph.get("repairable")),
           "quality": ({"word": f"{t['placeholders']:,} of {t['basic']:,} need a model" if rbd_placeholders.nested(t)
                        else f"{t['placeholders']} need{'s' if t['placeholders'] == 1 else ''} a model",
                        "tone": "danger" if most else "warning",
                        "why": (f"{rbd_placeholders.words(t).capitalize()} ({rbd_placeholders.names_text(t)}): "
                                "the figures aren't real until each has one.")}
                       if ph else {"word": "", "tone": "neutral", "why": ""})}
    if graph.get("repairable"):
        out["numbers"].append({"id": "reference", "label": "", "text": "a repairable diagram: open it to simulate "
                                                                       "availability"})
        return out
    try:
        res = rbds_service.analyze_graph(db, graph, owners, at_times=[float(age)] if age else None)
    except Exception as err:  # noqa: BLE001 - a row says why rather than failing the read
        out["analysis_error"] = client_message(err, where="position RBD analysis")[:300]
        return out
    # A non-repairable diagram has no repair, so its mean is the mean life (time to the
    # system's first failure), never an MTBF; one that can be infinite (a cure fraction, a
    # block that never fails) isn't shown as a number. The system curve is exact from the
    # blocks' point models, so neither has bounds: the note says so.
    exact = "no bounds: the system curve is exact from the blocks' point models"
    mean = _number("mean", "Mean life", res.get("mttf"), None, None, unit) | {"note": exact}
    if mean["value"] is None:
        mean = {**mean, "text": "not finite (the system may never fail)", "note": ""}
    out["numbers"].append(mean)
    b10 = _number("b10", "B10 life", (res.get("blife") or {}).get("b10"), None, None, unit)
    out["numbers"].append(b10 | {"note": exact if b10["value"] is not None else ""})
    at = res.get("at") or {}
    if age and at.get("sf"):
        r = _num(at["sf"][0])
        u = unit.lower()
        out["numbers"].append({"id": "reference", "label": "", "text": f"reliability {r:.1%} at {_num(age):g}{(' ' + u) if u else ''}"
                               if r is not None else ""})
        out["at_age"] = {"age": float(age), "reliability": r}
    out["curves"] = {"x": res.get("time"), "sf": (res.get("system") or {}).get("sf"), "hf": None, "sf_lower": None,
                     "sf_upper": None, "band": None, "what": "System reliability"}
    return out


def rbd_source(link: dict, model: dict | None) -> str:
    """An RBD row's Source: "Built from 5 positions inside · 2 need a model" or "Linked: <name>"."""
    src = link.get("source") or {}
    counts = (model or {}).get("counts") or {}
    ph = counts.get("basic_placeholders", len((model or {}).get("placeholders") or []))
    basic = counts.get("basic_blocks") or 0
    if ph and basic > 1 and counts.get("nested"):
        tail = f" · {ph:,} of {basic:,} basic blocks {'needs' if ph == 1 else 'need'} a model"
    else:
        tail = f" · {ph} {'needs' if ph == 1 else 'need'} a model" if ph else ""
    if src.get("built_from") is not None:
        n = int(src["built_from"])
        return f"Built from {n} position{'s' if n != 1 else ''} inside{tail}"
    if src.get("new"):
        return f"New RBD{' (one block for the position itself)' if src['new'] == 'self' else ''}{tail}"
    return f"Linked: {(model or {}).get('name') or link.get('name') or 'an RBD'}{tail}"


_FLIGHT_HOURS = frozenset({"flight hour", "flight hours", "fh", "flight hrs", "flight hr"})
_USE_ALIASES = {"landing": "landings", "start": "starts", "cycle": "cycles", "kilometre": "km", "kilometres": "km",
                "kilometer": "km", "kilometers": "km"}


def _unit_key(unit) -> str:
    """A life's or counter's unit, as the two are compared for the unit check: flight hours apart from
    other running hours (an engine runs on the ground too), else one spelling per measure."""
    from backend.services import running_clock

    text = " ".join(str(unit or "").lower().split()).rstrip(".")
    if text in _FLIGHT_HOURS:
        return "flight hours"
    if running_clock.is_running_hours(text):
        return "hours"
    return _USE_ALIASES.get(text, text)


def _counter_key(counter: dict) -> str:
    """A counter's measure for the unit check. Counters keep running hours as "hours" however they
    were named (a flight hours counter ages a life in hours), so one named for flight hours
    ("Airframe flight hours") is read as flight hours."""
    key = _unit_key(counter.get("unit"))
    if key == "hours" and "flight" in str(counter.get("name") or "").lower():
        return "flight hours"
    return key


def _unit_words(unit) -> str:
    key = _unit_key(unit)
    return "running hours" if key == "hours" else str(unit or "").strip().lower()


def unit_check(m, position_id: str | None, unit) -> str | None:
    """A life whose unit no counter that ages its position counts (its own, or one above it, as ages
    read them): an engine's life in running hours on an aircraft whose counters count flight hours
    and landings. Worked out when read, so a counter added after the life is checked too. The
    words to show, or None: a calendar life, no counters at all (it runs at its duty), or a counter
    in its unit."""
    from backend.maintenance.service import _is_calendar, _use_chain

    if not position_id or not str(unit or "").strip() or _is_calendar(str(unit)):
        return None
    position = m.s.node(m.org, position_id)
    if not position:
        return None
    counters = []
    for nid in _use_chain(m.s, m.org, position_id):
        for mp in m.s.inn(m.org, nid, "ON"):
            if mp.get("label") == "MeasurementPoint" and mp.get("kind") == "counter" and not mp.get("retired") \
                    and not _is_calendar(mp.get("unit") or ""):
                counters.append(mp)
    if not counters or any(_counter_key(c) == _unit_key(unit) for c in counters):
        return None
    units = list(dict.fromkeys(_unit_words(_counter_key(c)) for c in counters))
    life = _unit_words(unit)
    said = f"Its life is in {life}, but the counters that age {position['name']} count {' and '.join(units)}"
    reader = m._use_counter(position_id, unit)
    if reader is not None:
        clock = _unit_words(_counter_key(reader))
        return (f"{said}: its age is read from {reader['name']} ({clock}). "
                f"Check the life's unit: {life} and {clock} aren't the same clock.")
    return f"{said}: none counts {life}, so its age can't be read from them. Check the life's unit, or add a {life} counter."


def stale(m, link: dict) -> str | None:
    """Why a model fitted from maintenance records is out of date, or None: the records it
    was fitted on (at the position, or pooled over its class) differ from today's, in
    either direction (a failure since, a record corrected or deleted, changed dates). A
    class model attached as it is (From the class…) is out of date when the class's is.
    Said as labelled facts and what to do: "Out of date: fitted on 8 failures, 5
    suspensions; records now 5 failures, 4 suspensions. Refit it"."""
    role = link.get("role")
    src = link.get("source") or {}
    if role == "class":
        got = m.class_model_out_of_date(src.get("class_key") or src.get("class_name") or "")
        return f"Out of date: the class model is {got['text'][0].lower()}{got['text'][1:]}. Refit the class's model" \
            if got else None
    if role not in ("fitted", "bayesian") or src.get("failures") is None:
        return None
    try:
        if src.get("scope") == "class":
            rows = m.class_life_data(src.get("class_key") or src.get("class_name") or "")["rows"]
        elif src.get("scope") == "position":
            rows = m.life_data(link["position_id"])
        else:
            return None
    except (_errors.NotFound, _errors.Invalid):
        return None
    from backend.maintenance import rcm_evidence

    texts = {(f.get("text") or "").strip().lower() for f in link.get("failure_modes") or []}
    rows = _rows_for(m, rcm_evidence.in_window(rows, src.get("window")), texts)
    if role == "bayesian":
        # An update keeps the failures it took, not its suspensions: out of date when there are more.
        more = model_basis.counts(rows)[0] - int(src["failures"])
        return f"{more} failure{'s' if more != 1 else ''} since it was updated: update it with them" if more > 0 \
            else None
    got = model_basis.change(src, rows)
    return f"Out of date: {got['text'][0].lower()}{got['text'][1:]}. Refit it" if got else None


def _curves(model_type: str, doc, db, owners, link: dict | None = None) -> dict | None:
    """The plot's lines: reliability and hazard over time, with the reliability's 90%
    two-sided bounds where the model has them (``band`` says the level)."""
    r = dict(doc.results or {})
    if model_type == "model" and doc.kind == "joint":
        s = r.get("survival_new") or {}
        if s.get("x") and s.get("sf"):
            return {"x": s["x"], "sf": s["sf"], "sf_lower": s.get("sf_lower"), "sf_upper": s.get("sf_upper"),
                    "hf": None, "what": "Reliability of a new unit",
                    "band": {"kind": "confidence", "level": float(r.get("confidence") or 0.95)}
                    if s.get("sf_lower") else None}
        return None
    if model_type == "alt_model":
        # At its lowest tested level, with the Wald band: the model as fitted (a position's stress is set
        # where the model is used).
        got = _alt_at_position(db, owners, doc, link)
        if got:
            ev, at = got
            what = f"Reliability at the stress fixed here ({at['words']})"
        else:
            ref = _alt_reference(r)
            if not ref:
                return None
            from backend.services import alt as alt_service

            try:
                ev = alt_service.evaluate(db, doc.id, list(ref["stress"]), owners)
            except Exception:  # noqa: BLE001 - no plot rather than a failed read
                noted("maintenance.position_model_store._curves")
                return None
            what = f"Reliability at its lowest tested stress ({ref['words']})"
        c = ev.get("curves") or {}
        band = (ev.get("bounds") or {}).get("band") or {}
        out = {"x": c.get("x"), "sf": c.get("sf"), "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
               "band": None, "what": what}
        if band.get("x") and band.get("lower") and len(band["x"]) == len(band["lower"]):
            import numpy as np

            x = np.asarray(c.get("x") or [], dtype=float)
            if len(x):
                out["sf_lower"] = np.interp(x, band["x"], band["lower"]).tolist()
                out["sf_upper"] = np.interp(x, band["x"], band["upper"]).tolist()
                out["band"] = {"kind": "confidence", "level": float((ev.get("bounds") or {}).get("confidence") or 0.9)}
        return out if out["x"] and out["sf"] else None
    if model_type == "model":
        c = (r.get("functions") or {}).get("curves") or {}
        if not c.get("x") or not c.get("sf"):
            return None
        out = {"x": c["x"], "sf": c["sf"], "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
               "what": "Reliability at the fit's average covariates" if doc.kind == "regression" else "Reliability",
               "band": None}
        if model_type == "model" and (doc.spec or {}).get("method") == "bayesian_update":
            # The posterior-predictive band: the credible interval on R(t) at each age (SurPyval's cri),
            # from the model rebuilt from its recipe; never confidence bounds.
            from backend.services import bayes_life

            level = float(r.get("credible_level") or bayes_life.LEVEL)
            try:
                band = bayes_life.rebuild(doc.spec).cri(c["x"], alpha_ci=1 - level)
                out["sf_lower"] = [bayes_life._f(v) for v in band[:, 0]]
                out["sf_upper"] = [bayes_life._f(v) for v in band[:, 1]]
                out["band"] = {"kind": "credible", "level": level}
            except Exception:  # noqa: BLE001 - the line stands without its band
                noted("maintenance.position_model_store._curves")
                pass
        elif model_type == "model" and doc.kind in ("distribution", "discrete") and doc.dataset_id:
            from backend.services import models as models_service

            try:
                cb = models_service.confidence(db, doc.id, {"on": "sf"}, owners)
                if cb.get("lower") and len(cb["lower"]) == len(c["x"]):
                    out["sf_lower"], out["sf_upper"] = cb.get("lower"), cb.get("upper")
                    out["band"] = {"kind": "confidence", "level": round(1.0 - float(cb.get("alpha_ci") or 0.1), 6)}
            except Exception:  # noqa: BLE001 - the line stands without its bounds
                noted("maintenance.position_model_store._curves")
                pass
        return out
    if model_type == "degradation_model":
        c = (r.get("life_model") or {}).get("curves") or {}
        if c.get("x") and c.get("sf"):
            return {"x": c["x"], "sf": c["sf"], "hf": c.get("hf"), "sf_lower": None, "sf_upper": None,
                    "what": "Reliability (from the wear reaching its limit)"}
        return None
    if model_type == "recurrent_model":
        mcf = r.get("mcf") or {}
        x, y = mcf.get("x") or mcf.get("t"), mcf.get("y") or mcf.get("mcf") or mcf.get("model")
        if isinstance(x, list) and isinstance(y, list) and len(x) == len(y) and x:
            return {"x": x, "mcf": y, "what": "Expected failures so far (mean cumulative function)"}
        return None
    return None


def _params(doc) -> list[dict]:
    rows = []
    for p in (doc.results or {}).get("params") or []:
        if not isinstance(p, dict) or "value" not in p:
            continue
        lo, hi = _ci(p)
        rows.append({"name": str(p.get("name")), "label": p.get("part_label") or "", "value": _num(p.get("value")),
                     "lower": lo, "upper": hi, "meaning": p.get("meaning") or ""})
    return rows


def origin_text(link: dict, doc) -> str:
    """Where the model's time starts, in words."""
    unit = ((doc.results or {}).get("unit") or "").lower() if doc is not None else ""
    if link.get("role") == "fitted":
        return "Days in service, from the day each item was fitted to the position."
    if link.get("model_type") == "recurrent_model":
        return f"The system's age{f' in {unit}' if unit else ''}: failures and repairs counted from the start of records."
    return f"Age since new{f', in {unit}' if unit else ''}, as in the saved model."


def entered_source(doc) -> str:
    """Where a typed-in model's numbers come from, as saved with it (its notes' first line), or ""
    for a fitted model or one saved without."""
    spec = getattr(doc, "spec", None) or {}
    if not spec.get("params_only"):
        return ""
    first = str(spec.get("notes") or "").strip().splitlines()
    return first[0][:160] if first else ""


def source_text(link: dict, position_name: str = "") -> str:
    """How the model came to the position, in words."""
    src = link.get("source") or {}
    role = link.get("role")
    if role == "fitted":
        f, s = src.get("failures") or 0, src.get("suspensions") or 0
        counts = f"{f} failure{'' if f == 1 else 's'}, {s} suspension{'' if s == 1 else 's'}"
        if src.get("window"):
            from backend.maintenance.rcm_decisions import window_words

            counts += f", only {window_words(src['window'])}"
        if src.get("scope") == "class":
            return f"Fitted from the class {src.get('class_name') or ''}'s pooled history: {counts}".replace("  ", " ")
        if src.get("scope") == "design":
            return f"Fitted from the built units' history: {counts}"
        return f"Fitted from this position's history: {counts}"
    if role == "class":
        return f"From the class {src.get('class_name') or ''}".strip()
    if role == "bayesian":
        return src.get("label") or f"Bayesian update of {src.get('baseline') or 'a baseline'}"
    if role == "design":
        if src.get("design_role") == "prediction":
            return "From the product's design: its parts count"
        return "From the product's design"
    if role == "library" and not src.get("adjusted"):
        from backend.maintenance.library_models import source_text as library_source

        return library_source(src)
    if role == "prediction":
        env = src.get("environment_name") or src.get("environment") or ""
        return f"Predicted from its parts list (parts count{', ' + env if env else ''})"
    if src.get("adjusted"):
        adj = src["adjusted"]
        base = src.get("library") and role == "library"
        if base:
            from backend.maintenance.library_models import source_text as library_source

            start = library_source(src)
        else:
            start = f"From {adj.get('from_name') or 'a saved model'}"
        how = (f"life ×{float(adj['life_scale']):.4g}" if adj.get("life_scale")
               else f"×{float(adj.get('hazard_ratio') or 1):.4g} hazard")
        return f"{start}, adjusted for conditions ({how})"
    return f"Assigned: {link.get('name') or 'a saved model'}"


def usage_rate_for(m, link: dict, doc) -> dict | None:
    """The usage rate (second clock per unit of the first) a row on a life on two clocks uses,
    and where it came from: the row's own (set by hand) first, then the position's operating plan
    (only when the second clock is starts or runs: a plan counts runs, not landings or cycles),
    then the fleet's typical rate in the data it was fitted to. {rate, source (set | plan | fleet),
    text, plan (the plan's rate, when it applies), clocks (the words), plan_refused (a plan that
    can't give this unit, in words)}; None for any other model."""
    from backend import two_clocks

    if doc is None or getattr(doc, "kind", "") != two_clocks.KIND:
        return None
    words = two_clocks.results_words(doc.results)
    runs = words["second_word"].lower() in two_clocks.RUN_UNITS
    plan = m.plan_usage_rate(link["position_id"]) if link.get("position_id") else None
    refused = None
    if plan is not None and not runs:
        # The plan counts runs (its starts), so it can't say how many landings or cycles the unit makes.
        refused = (f"The operating plan counts runs, not {words['second_word']}: set the {words['rate_unit']} "
                   "here.")
        plan = None
    own = link.get("usage_rate")
    base = {"clocks": words, "plan_refused": refused}
    if own is not None:
        return {**base, "rate": float(own), "source": "set", "plan": plan,
                "text": "Set here by hand" + (f" (the operating plan gives {two_clocks.rate_words(plan['rate'], words)})."
                                               if plan else ".")}
    if plan is not None:
        return {**base, "rate": plan["rate"], "source": "plan", "plan": plan, "text": plan["text"]}
    typical = (doc.results or {}).get("default_rate")
    lead = refused or (f"No operating plan here says how often it starts: set the {words['rate_unit']}." if runs
                       else f"Set the {words['rate_unit']} this position sees.")
    if typical is None:
        return {**base, "rate": None, "source": None, "plan": None, "text": lead}
    return {**base, "rate": float(typical), "source": "fleet", "plan": None,
            "text": f"{lead} Until then this is the typical rate in the data it was fitted to."}


def two_clock_detail(m, db, owners, link: dict, doc) -> dict | None:
    """A row on a life on two clocks: the rate it uses and where from, and the life at it."""
    from backend import two_clocks
    from backend.services import models as models_service

    rate = usage_rate_for(m, link, doc)
    if rate is None:
        return None
    out = {"usage_rate": rate, "at_rate": None, "clocks": rate.get("clocks")}
    if rate["rate"] is None:
        return out
    try:
        live = models_service.two_clock_live(db, doc, owners)
        out["at_rate"] = two_clocks.at_rate(live, rate["rate"], (doc.results or {}).get("unit") or "",
                                            {"kind": rate["source"], "text": rate["text"]})
    except Exception:  # noqa: BLE001 - the row still shows; the life waits for a working model
        noted("maintenance.position_model_store.two_clock_detail")
        out["at_rate"] = None
    return out


def _rows_for(m, rows: list[dict], texts: set[str]) -> list[dict]:
    """Life rows for the failure modes named (their words, lower case): a failure by
    another mode censors the row at the life it surely reached (it survived these modes
    that long). With none named every failure counts. The mode is the row's own, wherever it
    was named: on the replacement, in a failure report or at an inspection (``life_data``)."""
    if not texts:
        return rows
    out = []
    for r in rows:
        if r["c"] == 1:
            out.append(r)
            continue
        if (r.get("failure_mode") or "").strip().lower() in texts:
            out.append(r)
        else:
            out.append({k: v for k, v in r.items() if k not in ("xl", "xr")}
                       | {"c": 1, "x": r["xl"] if r["c"] == 2 else r["x"]})
    return out
