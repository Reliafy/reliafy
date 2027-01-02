"""Life models on positions: one row's detail, what uses a model, and linking,
fitting and updating a model on a position. See position_models.py.
"""

from __future__ import annotations

import io

from backend.optional import noted
from backend.maintenance import model_basis
from backend.maintenance.core import errors as _errors
from backend.maintenance.position_model_kinds import FIT_DISTRIBUTIONS, FIT_SCOPES, MODEL_TYPES
from backend.maintenance.position_model_store import (
    _curves, describe, fetcher, is_prediction, origin_text, _params, _rows_for, two_clock_detail,
)
from backend.maintenance.position_prediction_rows import prediction_detail
from backend.maintenance.position_rbd_rows import rbd_blocks, _rbd_resolver


def detail(m, db, owners, hidden, link_id: str, age: float | None = None) -> dict:
    """One link in full, for the panel: the model's summary, its parameters with bounds,
    the plot's lines, the data behind it (counts, unit, where time starts), what uses it
    and the notes. An RBD: its blocks (each block's model and the position it came from)
    and the system figures (``age``: the reliability there)."""
    link = m.model_link(link_id)
    [row] = describe(m, db, owners, hidden, [link], age)
    doc = fetcher(db, owners, hidden)(link["model_type"], link["model_id"])
    pos = m.s.node(m.org, link["position_id"], "Position") or {}
    if link["model_type"] == "rbd":
        return {**row, "position": {"id": pos.get("id"), "name": pos.get("name", "")}, "params": [],
                "curves": (row.get("model") or {}).get("curves"), "origin": "", "model_notes": "",
                "blocks": rbd_blocks(m, link, doc, _rbd_resolver(db, owners)) if doc is not None else [], "stress_note": None, "prediction": None}
    notes = ""
    if doc is not None:
        notes = str(((doc.spec or {}).get("notes")) or (doc.results or {}).get("notes") or "")
        if not isinstance(notes, str):
            notes = ""
    return {**row, "position": {"id": pos.get("id"), "name": pos.get("name", "")},
            "two_clock": two_clock_detail(m, db, owners, link, doc),
            "source_text": row["source_text"],
            "params": _params(doc) if doc is not None else [],
            "curves": _curves(link["model_type"], doc, db, owners, link) if doc is not None else None,
            "origin": origin_text(link, doc), "model_notes": notes[:2000],
            # A covariate model is shown as fitted: the stress is set where it's used.
            "stress_note": (f"Covariates: {(link.get('source') or {})['binding_words']}." if (
                link.get("source") or {}).get("binding_words") else
                "Shown as fitted. The stress (or covariates) at this position is set where the model is "
                "used: an RBD block or a calculation." if (row.get("model") or {}).get("covariate_words")
                else None),
            "prediction": prediction_detail(db, owners, link, doc) if is_prediction(link) else None}


def model_uses(m, position_id: str) -> dict:
    """Where the saved models sit on positions, seen from one position (the Assign list groups by it):
    {top: {id, name} (the top of the position's own tree, a product or an asset), uses: [{model_type,
    model_id, position_id, position_name, top_id, top_name, here}]}, ``here`` when the position is in the
    same tree."""
    top = m._top_of(position_id)
    tops: dict = {}
    uses = []
    for link in m.s.nodes(m.org, "ModelLink"):
        pid = link.get("position_id")
        if link.get("removed") or not link.get("model_id"):
            continue
        pos = m.s.node(m.org, pid, "Position")
        if pos is None or pos.get("retired"):
            continue
        if pid not in tops:
            try:
                tops[pid] = m._top_of(pid)
            except Exception:  # noqa: BLE001 - a position whose tree can't be read is left out
                noted("maintenance.position_model_links.model_uses")
                tops[pid] = None
        t = tops[pid]
        if t is None:
            continue
        uses.append({"model_type": link.get("model_type") or "model", "model_id": link["model_id"],
                     "position_id": pid, "position_name": pos.get("name") or "", "top_id": t["id"],
                     "top_name": t.get("name") or "", "here": t["id"] == top["id"]})
    uses.sort(key=lambda u: (not u["here"], u["top_name"].lower(), u["position_name"].lower()))
    return {"top": {"id": top["id"], "name": top.get("name") or ""}, "uses": uses}


def positions_using(m, model_id: str) -> list[dict]:
    """The positions a saved model is assigned to (the model page's "Used in"): [{model_id,
    position_id, position_name, top_id, top_name}], retired positions and removed links left out."""
    out = []
    for link in m.s.nodes(m.org, "ModelLink"):
        if link.get("removed") or link.get("model_id") != model_id:
            continue
        pid = link.get("position_id")
        pos = m.s.node(m.org, pid, "Position")
        if pos is None or pos.get("retired"):
            continue
        try:
            top = m._top_of(pid) or {}
        except Exception:  # noqa: BLE001 - a position whose tree can't be read is named alone
            noted("maintenance.position_model_links.positions_using")
            top = {}
        out.append({"model_id": model_id, "position_id": pid, "position_name": pos.get("name") or "",
                    "top_id": top.get("id"), "top_name": top.get("name") or ""})
    return out


def link_saved(m, db, owners, hidden, position_id: str, model_type: str, model_id: str, failure_mode_ids=None,
               note: str = "", replace_link_id: str | None = None) -> dict:
    """Attach a saved model the reader can open (theirs or a sample) to a position."""
    if model_type not in MODEL_TYPES:
        raise _errors.Invalid(f"The model type is one of {', '.join(MODEL_TYPES)}.")
    doc = fetcher(db, owners, hidden)(model_type, str(model_id or ""))
    if doc is None:
        raise _errors.NotFound(f"Model {model_id}")
    adjusted = (getattr(doc, "spec", None) or {}).get("adjusted") if model_type == "model" else None
    source = {"adjusted": {k: adjusted.get(k) for k in ("from_model_id", "from_name", "hazard_ratio")}} \
        if adjusted else None
    if adjusted and adjusted.get("total_life_scale") is not None and adjusted.get("life_scale") is not None:
        source["adjusted"]["life_scale"] = adjusted["life_scale"]  # its life was scaled, not its hazard
    return m.link_position_model(position_id, model_type, doc.id, "assigned", failure_mode_ids, doc.name, note,
                                 source, replace_link_id)


def cm_label(m, p: dict) -> str:
    """A position's class as shown (product › … › position for a design class)."""
    return m._class_label(m._class_key(p))


def link_from_class(m, db, owners, hidden, position_id: str, failure_mode_ids=None, note: str = "",
                    replace_link_id: str | None = None) -> dict:
    """Attach the position class's fitted model to the position."""
    p = m._get(position_id, "Position")
    cm = m.class_model_of(position_id)
    if cm is None:
        if not m._class_key(p):
            raise _errors.Invalid(f"{p['name']} has no position class: set one, or assign a saved model.")
        raise _errors.Invalid(f"The class {cm_label(m, p)} has no fitted life model yet. Fit one from its pooled history: "
                         "on the Models tab, choose Fit a life model.",
                         agent="Fit it with maintenance reliability.fit_class_model.")
    doc = fetcher(db, owners, hidden)("model", cm["model_id"])
    return m.link_position_model(position_id, "model", cm["model_id"], "class", failure_mode_ids,
                                 doc.name if doc is not None else f"{cm['position_class']} (class model)", note,
                                 {"class_name": cm["position_class"], "class_key": cm["class_key"]}, replace_link_id)


def fit_position_model(m, db, position_id: str, distribution: str = "weibull", failure_mode_ids=None,
                       scope: str = "auto", note: str = "", replace_link_id: str | None = None,
                       window: dict | None = None) -> dict:
    """Fit a non-repairable model to a position's own failure history (a design position:
    the history of the units built from it), or to its class's pooled history when its own
    is thin (scope auto), save it to Models and attach it (role fitted). failure_mode_ids:
    the failure modes it's for (failures by other modes count as suspensions). window
    ({since?, until?}, ISO days): only the lives whose fitment started then ("since 2022"),
    recorded on the link (source.window, with the lives and failures it used) and in the name."""
    import pandas as pd

    from backend.maintenance import loop
    from backend.services import datasets as datasets_service
    from backend.services import models as models_service

    if distribution not in FIT_DISTRIBUTIONS:
        raise _errors.Invalid(f"The distribution is one of {', '.join(FIT_DISTRIBUTIONS)}.")
    if scope not in FIT_SCOPES:
        raise _errors.Invalid(f"The scope is one of {', '.join(FIT_SCOPES)}.")
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
    modes = m._mode_ids_on(position_id, failure_mode_ids)
    texts = {(m.s.node(m.org, mid) or {}).get("text", "").strip().lower() for mid in modes}
    design = m._design_root_of(position_id)
    if design:
        own, own_scope = m.design_rollup(position_id)["life_data"]["rows"], "design"
    else:
        own, own_scope = m.life_data(position_id), "position"

    from backend.maintenance import rcm_decisions, rcm_evidence

    try:
        window = rcm_decisions.clean_window(window)
    except rcm_decisions.RcmValidationError as err:
        raise _errors.Invalid(str(err)) from None
    if window:
        window = {k: window[k] for k in ("since", "until") if k in window}

    def usable(rows):
        rows = rcm_evidence.in_window(rows, window)
        rows = [r for r in _rows_for(m, rows, texts) if (r["xr"] if r["c"] == 2 else r["x"]) > 0]
        return rows, sum(1 for r in rows if r["c"] != 1)

    needed = 1 if distribution == "exponential" else loop.MIN_FAILURES
    rows, failures = usable(own)
    used, class_name, class_key = own_scope, "", ""
    class_failures = None
    if scope == "class" or (scope == "auto" and failures < needed):
        class_key = m._class_key(p)
        class_name = m._class_label(class_key)
        if class_key:
            try:
                crows, class_failures = usable(m.class_life_data(class_key)["rows"])
            except _errors.NotFound:
                crows, class_failures = [], 0
            if scope == "class" or class_failures >= needed:
                rows, failures, used = crows, class_failures, "class"
        elif scope == "class":
            raise _errors.Invalid(f"{p['name']} has no position class to pool from.")
    if failures < needed:
        whose = "its class's pooled history" if used == "class" else (
            "the units built from it" if used == "design" else "this position's history")
        also = (f" (its class {class_name} has {class_failures})" if class_failures is not None and used != "class"
                else "")
        for_modes = (" for those failure modes" if modes else "") + (
            f" among {rcm_decisions.window_words(window)}" if window else "")
        hint = " With one failure, fit exponential (a constant failure rate) until more are on record." \
            if failures == 1 and distribution != "exponential" else ""
        raise _errors.Invalid(f"{whose[0].upper()}{whose[1:]} has {failures} failure{'s' if failures != 1 else ''}"
                         f"{for_modes}{also}; a {distribution} model needs at least {needed}.{hint} "
                         "Or assign a saved model instead.")
    buf = io.StringIO()
    if any(r["c"] == 2 for r in rows):
        pd.DataFrame(loop._interval_rows(rows), columns=["shortest", "longest", "censored"]).to_csv(buf, index=False)
        mapping = {"xl": "shortest", "xr": "longest", "c": "censored"}
    else:
        pd.DataFrame({"days": [r["x"] for r in rows], "censored": [r["c"] for r in rows]}).to_csv(buf, index=False)
        mapping = {"x": "days", "c": "censored"}
    what = p["name"] if used != "class" else class_name
    if modes:
        words = ", ".join(sorted((m.s.node(m.org, mid) or {}).get("text", "") for mid in modes))
        what = f"{what}: {words}"
    spans = f", {rcm_decisions.window_words(window).split(' fitted ', 1)[-1].split(' (')[0]}" if window else ""
    name = f"{what[:150]} (from maintenance records{spans})"
    dataset = datasets_service.create_dataset(db, f"{what[:150]}: maintenance life data.csv",
                                              buf.getvalue().encode(), m.org)
    model = models_service.save_model(db, name, dataset, distribution, mapping, [], None, "days", owner_id=m.org)
    source = {"scope": used, "failures": failures, "suspensions": len(rows) - failures,
              "records": model_basis.records_key(rows), "distribution": model.distribution_id} | (
                  {"class_name": class_name, "class_key": class_key} if used == "class" else {}) | (
                  {"window": {**window, "lives": len(rows), "failures": failures}} if window else {})
    return m.link_position_model(position_id, "model", model.id, "fitted", modes, model.name, note, source,
                                 replace_link_id)


def bayes_position(m, db, owners, hidden, position_id: str, baseline: dict | None = None, trust: str = "guide",
                   exclude=(), age=None, save: bool = False, name: str | None = None, note: str = "",
                   replace_link_id: str | None = None, owner_id: str | None = None) -> dict:
    """A Bayesian update of a baseline with this position's history (bayes_life.py): the
    preview (``save`` false: what the prior says, the history it uses, the update, the plot),
    or saved to Models and attached here (role bayesian). ``baseline`` left out: the position
    class's model. ``exclude``: fitment ids to leave out."""
    from backend.services import bayes_life

    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
    spec = dict(baseline or {})
    if not spec:
        cm = m.class_model_of(position_id)
        if cm is None:
            words = (f"{p['name']} has no class model to start from: pick a saved model, give numbers you know or a "
                     "B10 you believe.")
            if save:
                raise _errors.Invalid(f"Pick a baseline: {words}")
            # The preview says so in words (not a refusal): the dialog shows it while the class's model is chosen.
            return {"needs_baseline": True, "words": words, "position": {"id": p["id"], "name": p["name"]}}
        spec = {"model_id": cm["model_id"]}
    try:
        base = bayes_life.baseline_from(db, owners, hidden, spec)
        rows = bayes_life.position_rows(m, position_id, base.get("unit") or "days", exclude)
        model, result, priors = bayes_life.update(base, trust, rows, age)
    except bayes_life.BayesError as err:
        raise _errors.Invalid(str(err)) from None
    result["position"] = {"id": p["id"], "name": p["name"]}
    if not save:
        return result
    if model is None:
        raise _errors.Invalid("There's no history at this position to update with yet: the baseline stands as it is.")
    doc = bayes_life.save(db, owner_id or m.org, model, result, priors, name, note)
    source = {"method": bayes_life.METHOD, "label": result["label"], "baseline": base["name"],
              "baseline_model_id": base.get("model_id"), "trust": result["trust"]["id"], "scope": "position",
              "failures": result["counts"]["failures"], "suspensions": result["counts"]["suspensions"]}
    link = m.link_position_model(position_id, "model", doc.id, "bayesian", None, doc.name, note, source,
                                 replace_link_id)
    return {**link, "update": {k: result[k] for k in ("words", "posterior", "b10", "mean", "counts", "label")}}
