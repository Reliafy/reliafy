"""A block's model as script text: the saved model behind a block, a Bayesian update's recipe
and refit, the SurPyval expression that rebuilds a distribution, and a common-cause group's call.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from backend.optional import noted
from backend.fitting import DISTRIBUTIONS
from backend.services.rbd.export.text import _num, _one_line, _surpyval_attr

# Unit hints for the parameters whose unit is the diagram's time unit.
_PARAM_UNITS = {
    ("weibull", "alpha"): "{u}",
    ("exponential", "failure_rate"): "1/{u}",
    ("normal", "mu"): "{u}",
    ("normal", "sigma"): "{u}",
    ("lognormal", "mu"): "ln({u})",
    ("rayleigh", "sigma"): "{u}",
    ("loglogistic", "alpha"): "{u}",
    ("expo_weibull", "alpha"): "{u}",
}


# ---------------------------------------------------------------------------
# Non-repairable models -> SurPyval expressions
# ---------------------------------------------------------------------------
class _Missing(Exception):
    """A block whose model can't be reproduced in a plain script."""


def _effective_spec(model: Optional[dict], resolve_model) -> Optional[dict]:
    """The model spec on a saved model's current fit.

    A block linked to a saved model always takes the model's current parameters (the copy stored
    on the block can be out of date: backend/services/rbd_live_models.py), as the analysis does;
    the block's own copy is used only when the saved model can't be read.
    """
    if not model:
        return model
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id or resolve_model is None:
        return model
    has_params = bool(model.get("params")) and model.get("distribution_id")
    try:
        saved = resolve_model(model_id)
    except Exception:  # noqa: BLE001 - treated as unresolvable
        noted("services.rbd.export.models._effective_spec")
        saved = None
    if not saved:
        return {**model, "_unresolved": True} if not has_params else model
    merged = dict(model)
    for key in ("kind", "name", "distribution", "unit"):
        if saved.get(key) and (not merged.get(key) or key in ("name", "distribution", "unit")):
            merged[key] = saved[key]
    plain = model.get("kind") in (None, "distribution", "two_clock") and saved.get("kind") in (
        None, "distribution", "two_clock")
    if plain and saved.get("params") and saved.get("distribution_id"):
        merged.pop("converted", None)
        for key in ("distribution_id", "distribution", "params", "extras", "base_distribution_id"):
            merged[key] = saved.get(key)
    elif not has_params:
        for key in ("distribution_id", "distribution", "params", "extras", "base_distribution_id"):
            if saved.get(key) is not None:
                merged[key] = saved[key]
    return merged


def bayes_recipe(model: Optional[dict], resolve_model) -> Optional[dict]:
    """The recipe (distribution, unit, history and prior) of the saved Bayesian update a block
    picks, or None: the same blocks ``rbd_analysis.saved_bayesian_fit`` takes as their model's
    posterior predictive. A model that can't be read keeps the block's own parameters there, and
    so here."""
    if not isinstance(model, dict) or model.get("source") != "saved" or resolve_model is None:
        return None
    if model.get("kind") not in (None, "distribution"):
        return None
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id:
        return None
    try:
        saved = resolve_model(model_id)
    except Exception:  # noqa: BLE001 - treated as unresolvable
        noted("services.rbd.export.models.bayes_recipe")
        return None
    recipe = (saved or {}).get("bayes")
    if not recipe or not recipe.get("x") or recipe.get("priors") is None:
        return None
    from backend.services import bayes_life

    return recipe if recipe.get("distribution_id") in bayes_life.DISTS else None


def bayes_fit(recipe: dict):
    """The SurPyval Bayesian fit a recipe rebuilds (the app's own refit, unwrapped). NumPy's global
    random state is left as it was, so a seeded time scale draws what the app's does."""
    from backend.services import bayes_life

    state = np.random.get_state()
    try:
        live = bayes_life.rebuild({"distribution_id": recipe["distribution_id"], "unit": recipe.get("unit"),
                                   "bayes": recipe})
    finally:
        np.random.set_state(state)
    return bayes_life.bayesian_fit(live)


def _wrapped(value: Any, indent: str, lead: int = 0, tail: int = 0, width: int = 79) -> list[str]:
    """``value`` as a Python literal over lines that fit ``width``: inline where it fits,
    otherwise a dict or list with one item per line, four spaces in. The first line carries
    no indent (``lead`` characters come before it on its line, ``tail`` after the last)."""
    from backend.services import python_export as px

    flat = px.literal(value)
    if lead + len(flat) + tail <= width or not isinstance(value, (dict, list)) or not value:
        return [flat]
    inner = indent + "    "
    lines = ["{" if isinstance(value, dict) else "["]
    items = value.items() if isinstance(value, dict) else ((None, v) for v in value)
    for k, v in items:
        head = f"{px.literal(k)}: " if k is not None else ""
        sub = _wrapped(v, inner, len(inner) + len(head), 1, width)
        lines.append(f"{inner}{head}{sub[0]}")
        lines.extend(sub[1:])
        lines[-1] += ","
    lines.append(indent + ("}" if isinstance(value, dict) else "]"))
    return lines


def _describe(model: dict) -> str:
    return _one_line(model.get("distribution") or model.get("name") or "model")


def _dist_expr(model: Optional[dict], label: str, unit: str) -> tuple[str, str]:
    """``(expression, description)`` for a plain parametric non-repairable model, else
    raise :class:`_Missing` with a user-facing explanation."""
    if not model:
        raise _Missing(
            f"Block '{label}' has no non-repairable model in Reliafy. Set its "
            "distribution here, e.g. surv.Weibull.from_params([alpha, beta])."
        )
    kind = model.get("kind")
    what = _describe(model)
    if kind == "regression":
        raise _Missing(
            f"Block '{label}' uses a fitted proportional-hazards/regression "
            f"model ({what}), which Reliafy evaluates at the covariate values "
            "set on the calculator (or along the block's covariate schedule). "
            "Set its parameters here, e.g. "
            "surv.Weibull.from_params([alpha, beta]) for the covariates you "
            "want."
        )
    if kind == "joint":
        raise _Missing(
            f"Block '{label}' is a condition-based block ({what}): one unit "
            "of a joint model fitted in Reliafy, given its readings. Its "
            "model lives only in your workspace. Fit it with SurPyval "
            "(the model's own Download as Python does) and put the unit in "
            "the diagram as repyability.JointNode(model, Z=..., markers=..., "
            "age=...)."
        )
    if kind == "nonparametric":
        raise _Missing(
            f"Block '{label}' uses a non-parametric model ({what}), which "
            "an RBD doesn't take (RePyability refuses one). Fit a "
            "parametric distribution to the same data and set it here, "
            "e.g. surv.Weibull.fit(x, c)."
        )
    if model.get("_unresolved"):
        raise _Missing(
            f"Block '{label}' uses a saved model that couldn't be read. Set "
            "its parameters here, e.g. surv.Weibull.from_params([alpha, beta])."
        )
    dist_id = model.get("distribution_id")
    from backend.services import rbd_mixture

    if rbd_mixture.is_mixture(model):
        # Two failure modes in one population (#318): surpyval's mixture.
        try:
            return rbd_mixture.script_expr(model, label), f"mixture: {rbd_mixture.describe(model)}"
        except rbd_mixture.MixtureError as exc:
            raise _Missing(f"{exc} Set its modes here.") from None
    entry = DISTRIBUTIONS.get(dist_id)
    attr = _surpyval_attr(dist_id) if entry else None
    if entry is None or attr is None:
        raise _Missing(
            f"Block '{label}' uses a distribution ('{what}') Reliafy can't "
            "analyse in an RBD. Set a supported non-repairable model here."
        )
    params = model.get("params") or []
    try:
        by_name = {p["name"]: float(p["value"]) for p in params if "name" in p}
        names = list(getattr(entry["dist"], "parameter_names", []) or [])
        if names and all(n in by_name for n in names):
            pairs = [(n, by_name[n]) for n in names]
        else:  # the order they were given in, as the app does
            pairs = [(p.get("name") or f"p{i}", float(p["value"]))
                     for i, p in enumerate(params)]
    except (KeyError, TypeError, ValueError):
        pairs = []
    if not pairs:
        raise _Missing(
            f"Block '{label}' is missing its {what} parameters. Set them here."
        )
    # Offset, limited-failure proportion and zero-inflation, by SurPyval's
    # keywords: the proportion Reliafy stores as "p" is ``lfp_p`` since
    # SurPyval 0.23 (#608; ``p=`` warns there and fails in 0.24), so the
    # header then says the script needs 0.23 or later.
    extras = []
    stored = model.get("extras") or {}
    for key, kw in (("gamma", "gamma"), ("p", "lfp_p"), ("f0", "f0"), ("hr", "hr")):
        value = stored.get(key)
        if value is None and key == "p":
            value = stored.get("lfp_p")
        if value is not None:
            extras.append((kw, float(value)))
    args = ", ".join(_num(v) for _, v in pairs)
    expr = f"surv.{attr}.from_params([{args}]"
    expr += "".join(f", {k}={_num(v)}" for k, v in extras) + ")"

    def fmt(n, v):
        hint = _PARAM_UNITS.get((dist_id, n)) if unit else None
        return f"{n}={v:g}" + (f" {hint.format(u=unit)}" if hint else "")

    desc = f"{entry['name']}(" + ", ".join(fmt(n, v) for n, v in pairs)
    desc += "".join(f", {k}={v:g}" for k, v in extras) + ")"
    return expr, desc


def _ccf_imports(ccf) -> set:
    """The names a script's common-cause groups need (#84: MGL as well)."""
    from backend.services import rbd_ccf_models

    return {"CCFGroup"} | {rbd_ccf_models.class_name(g) if isinstance(g, dict) else "BetaFactor"
                           for _, g, _ in ccf}


def _beta_factor(beta, basis: str) -> str:
    """The ``BetaFactor`` call for a group (its basis only when it isn't
    RePyability's default, the probability); a group given as its dict, an
    ``MGL`` call where it has the letters after beta (#84)."""
    if isinstance(beta, dict):
        from backend.services import rbd_ccf_models

        return rbd_ccf_models.script_expr(beta, basis)
    if basis == "probability":
        return f"BetaFactor({_num(beta)})"
    return f"BetaFactor({_num(beta)}, basis={basis!r})"
