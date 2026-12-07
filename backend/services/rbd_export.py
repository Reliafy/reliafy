"""Export a saved RBD as a standalone, runnable Python script.

:func:`to_python` turns a builder graph (the React Flow ``nodes``/``edges``
document :mod:`backend.services.rbd_analysis` analyses) into a PEP 8 script
that rebuilds the same diagram with SurPyval + RePyability and runs the same
calculation the app does:

* a **non-repairable** diagram prints the system reliability at a few times,
  the MTTF (the integral of R(t), exactly as the app computes it), the B10/B50
  lives and the six importance measures at the app's representative time;
* a **repairable** diagram prints the exact steady-state availability, mean
  up/down time and failure frequency, the exact availability over the window
  (``point_availability`` on the app's grid, the mission availability and the
  expected failures, outages, downtime and cost from ``expected_events`` /
  ``expected_cost``, from new or from ``STATE``, as the app's free figures),
  then runs the same seeded availability simulation as the app: the same
  ``t_simulation``, antithetic pairs, run to the same precision target on the
  window's mean availability (so a run that reaches it reproduces the app's
  numbers exactly).

The translation mirrors ``rbd_analysis`` block by block — one RBD node per
builder node, series/parallel count blocks and hot standby as a single
equivalent node, cold standby as a ``StandbyModel``, k-of-n voting gates as a
perfectly reliable node with ``k``, beta-factor common-cause groups, nested
sub-systems as nested RBDs, pinned blocks via ``working_nodes`` /
``broken_nodes``. Anything a plain script can't reproduce (a fitted
proportional-hazards / non-parametric / load-sharing model, an unresolvable
sub-system, a block with no non-repairable model) becomes a clearly marked placeholder
that raises with an explanation instead of silently computing something else.

The output is deterministic for a given graph and ``exported_at``: nodes and
edges keep the graph's own order and every generated name is stable.
"""

from __future__ import annotations

import builtins
import json
import keyword
import re
import textwrap
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from backend.fitting import DISTRIBUTIONS
from backend.services import (rbd_analysis, rbd_ccf, rbd_next_failure, rbd_repeats, rbd_sensitivity,
                              rbd_start_chance)
from backend import units
from backend.units import unit_in_text

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_VERSIONS = {"surpyval": "0.31", "repyability": "0.21"}
_REPYABILITY_GIT = "https://github.com/derrynknife/RePyability.git"

# Names the script itself uses at module level; block variables avoid them
# (as well as keywords and builtins such as ``filter`` or ``input``).
_RESERVED = {
    "np", "os", "json", "surv", "plt", "rbd", "rbd_independent", "main",
    "missing_model", "voting_gate", "pinned_stand_in", "mean_time_to_failure", "b_life",
    "save_results", "results", "exact_over_window", "node_states", "window_mean",
}


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def _pin_from(path: Path, pattern: str) -> Optional[str]:
    try:
        match = re.search(pattern, path.read_text(encoding="utf-8"))
    except OSError:
        return None
    return match.group(1) if match else None


def _installed(dist: str) -> Optional[str]:
    try:
        from importlib.metadata import version

        return version(dist)
    except Exception:  # noqa: BLE001 - not installed / no metadata
        return None


@lru_cache(maxsize=1)
def detect_versions() -> dict:
    """The SurPyval / RePyability versions this deployment is built with.

    Read from the pins the build uses (SurPyval in ``requirements.txt``,
    RePyability in the ``Dockerfile``); in the runtime image, where only
    ``requirements.txt`` is copied, fall back to the installed package and
    finally to the known-good defaults.
    """
    # Only a version reads as one: the Dockerfile pins RePyability by commit,
    # and a commit hash that starts with a digit (1f7701c9...) isn't a version.
    # Its comment names the tag that commit is ("RePyability v0.18"), or the
    # pin itself is a tag ("RePyability.git@v0.18").
    surpyval = _pin_from(
        _REPO_ROOT / "requirements.txt", r"(?m)^surpyval==([0-9]+\.[0-9][\w.\-]*)"
    ) or _installed("surpyval")
    repyability = _pin_from(
        _REPO_ROOT / "Dockerfile", r"RePyability(?:\.git@| )v([0-9]+\.[0-9][\w.\-]*)"
    ) or _installed("repyability")
    return {
        "surpyval": surpyval or _DEFAULT_VERSIONS["surpyval"],
        "repyability": repyability or _DEFAULT_VERSIONS["repyability"],
    }


def install_commands(versions: Optional[dict] = None) -> list[str]:
    """The shell commands that install what an exported script needs, pinned
    to this deployment's versions: SurPyval from PyPI, RePyability's two extra
    dependencies, then RePyability from git with ``--no-deps`` (so pip can't
    re-resolve SurPyval to a newer release than the one it was tested on). The script
    header and the MCP export's
    ``run`` field both come from here."""
    v = versions or detect_versions()
    return [
        f'pip install "surpyval=={v["surpyval"]}"',
        "pip install networkx tqdm",
        f'pip install --no-deps "git+{_REPYABILITY_GIT}@v{v["repyability"]}"',
    ]


def run_command(file_name: str, versions: Optional[dict] = None) -> str:
    """One shell line that installs the pinned packages and runs the script."""
    return " && ".join([*install_commands(versions), f"python {file_name}"])


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------
def slugify(name: str) -> str:
    """A safe, importable file stem for a diagram name."""
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore")
    slug = re.sub(r"[^a-z0-9]+", "_", text.decode("ascii").lower()).strip("_")
    if len(slug) > 60:  # trim at a word boundary
        slug = slug[:61].rsplit("_", 1)[0] or slug[:60]
    if not slug:
        return "reliability_block_diagram"
    return slug if not slug[0].isdigit() else f"rbd_{slug}"


def filename(name: str) -> str:
    """The download file name for a diagram called ``name``."""
    return f"{slugify(name)}.py"


def _one_line(text: Any) -> str:
    """Collapse whitespace/control characters so text is safe in a comment."""
    out = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in str(text))
    return re.sub(r"\s+", " ", out).strip()


def _doc_text(text: Any) -> str:
    """``text`` made safe inside the script's triple-quoted docstring: one
    line, backslashes as ``/`` and every run of double quotes as single
    quotes, so it can't end the docstring or start an escape sequence."""
    out = _one_line(text).replace("\\", "/")
    return re.sub(r'"{2,}', lambda m: "'" * len(m.group()), out)


def _lit(value: Any) -> str:
    """A Python literal for an id/label, double-quoted for strings (a JSON
    string is also a valid Python string literal)."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return repr(value)


def _num(value: Any) -> str:
    """A float literal that round-trips exactly (``repr``)."""
    return repr(float(value))


def _comment(text: str, indent: str = "") -> list[str]:
    """``text`` as ``#`` comment lines wrapped to 79 columns."""
    return [
        f"{indent}# {ln}"
        for ln in textwrap.wrap(
            _one_line(text), width=77 - len(indent),
            break_long_words=False, break_on_hyphens=False,
        )
    ]


def _str_lines(text: str, indent: str) -> list[str]:
    """A long string literal split into implicitly concatenated pieces."""
    pieces = textwrap.wrap(
        _one_line(text), width=max(79 - len(indent) - 4, 30),
        drop_whitespace=False, break_long_words=True, break_on_hyphens=False,
    ) or [""]
    return [f"{indent}{_lit(piece)}" for piece in pieces]


class _Names:
    """Stable, unique snake_case identifiers derived from block labels."""

    def __init__(self):
        self.used: set[str] = set(_RESERVED)

    def make(self, label: str, fallback: str = "block") -> str:
        text = unicodedata.normalize("NFKD", label or "").encode("ascii", "ignore")
        base = re.sub(r"[^a-z0-9]+", "_", text.decode("ascii").lower()).strip("_")
        base = base[:40].rstrip("_") or fallback
        if base[0].isdigit():
            base = f"{fallback}_{base}"
        if keyword.iskeyword(base) or base in dir(builtins):
            base = f"{base}_block"
        name, i = base, 2
        while name in self.used:
            name = f"{base}_{i}"
            i += 1
        self.used.add(name)
        return name


@lru_cache(maxsize=None)
def _surpyval_attr(dist_id: str) -> Optional[str]:
    """The ``surpyval.<Name>`` attribute of a distribution in DISTRIBUTIONS."""
    import surpyval

    entry = DISTRIBUTIONS.get(dist_id)
    if entry is None:
        return None
    for attr in sorted(dir(surpyval)):
        if getattr(surpyval, attr, None) is entry["dist"]:
            return attr
    return None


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


# ---------------------------------------------------------------------------
# Script assembly
# ---------------------------------------------------------------------------
class _Script:
    """Accumulates the block definitions and records what gets imported."""

    def __init__(self, unit: str, resolve_model, resolve_subsystem):
        self.unit = unit
        self.resolve_model = resolve_model
        self.resolve_subsystem = resolve_subsystem
        self.names = _Names()
        self.imports: set[str] = set()
        self.uses_surv = False
        self.uses_missing = False
        self.uses_lfp = False  # a block written with lfp_p= (SurPyval >= 0.23)
        self.uses_bayes = False  # a saved Bayesian update, refitted with fit_bayes
        self.uses_stand_in = False
        self.uses_rec = False  # a block on a fitted repairable model (surpyval.recurrent)
        self.uses_simulated = False  # a standby block simulated (no exact reliability)
        self.uses_time_scaled = False  # a life in another unit, read on the diagram's clock
        self.lines: list[str] = []  # block definitions, in order
        self.subsystems: dict[str, str] = {}  # rbd id -> variable
        self.placeholders: list[str] = []  # labels of raising blocks

    # -- emitters ---------------------------------------------------------
    def comment(self, text: str) -> None:
        self.lines.extend(_comment(text))

    def missing(self, var: str, message: str, label: str) -> str:
        self.uses_missing = True
        self.placeholders.append(label)
        self.lines.append(
            "# TODO: placeholder - this block raises until you set its model."
        )
        self.lines.append(f"{var} = missing_model(")
        self.lines.extend(_str_lines(message, "    "))
        self.lines.append(")")
        return var

    def bayesian(self, recipe: dict, spec: dict, label: str, var: str, prefix_comment: str = "") -> str:
        """Emit a saved Bayesian update: refit from its history and prior (SurPyval's
        ``fit_bayes``, exact on a grid, so the same numbers every run) and take its posterior
        predictive (RePyability's ``PosteriorPredictive``), as the app does."""
        from backend.services import bayes_life

        dist_id = recipe["distribution_id"]
        attr = _surpyval_attr(dist_id) or bayes_life.DISTS[dist_id].__name__
        self.uses_surv = True
        self.uses_bayes = True
        self.imports.add("PosteriorPredictive")
        name = _one_line(spec.get("name") or "")
        self.comment(f"{prefix_comment or label}: a Bayesian update of a {bayes_life.LABELS[dist_id]} "
                     f"baseline{f' - saved model {_lit(name)}' if name else ''}.")
        self.comment("Its posterior predictive, the curve the model's page shows: the life of a new unit "
                     "with the uncertainty in the parameters averaged in (not the distribution at the "
                     "parameters' middle values). Refitted from the history and prior saved with it.")
        fit_var = self.names.make(f"{var}_fit")
        x = np.asarray(recipe["x"], dtype=float).reshape(-1, 2).tolist()
        c = [int(v) for v in np.ravel(recipe.get("c") or [])]
        L = self.lines
        L.append(f"{fit_var} = surv.{attr}.fit_bayes(")
        for comment, call, value in (
                ("Each time as (shortest, longest): equal for an exact time, a span for inspection data.",
                 "np.array", x),
                ("0 = failed, 1 = still running.", "np.array", c),
                ("The prior: the baseline, weighed by how much it was trusted.", "priors=PriorSpec.from_dict",
                 recipe["priors"])):
            L.extend(_comment(comment, "    "))
            parts = _wrapped(value, "    ", lead=4 + len(call) + 1, tail=2)
            parts[0] = f"    {call}({parts[0]}"
            parts[-1] += "),"
            L.extend(parts)
        L.append(f"    unit={_lit(recipe.get('unit') or None)},")
        L.append(")")
        L.append(f"{var} = PosteriorPredictive({fit_var})")
        return var

    def dist(self, spec, label, var, prefix_comment: str = "") -> str:
        """Emit ``var = surv.X.from_params(...)`` (or a placeholder)."""
        from backend.services import rbd_repairable_blocks as rrb

        from backend.services import model_units

        if rrb.is_repairable(spec):
            return self.repairable_model(spec, label, var)
        from backend.services import rbd_one_shot

        if rbd_one_shot.is_one_shot(spec):
            return self.one_shot(spec, label, var, prefix_comment)
        from backend.services import rbd_wear

        if rbd_wear.is_wear(spec):
            return self.wear(spec, label, var, prefix_comment)
        from backend.services import rbd_degrading

        if rbd_degrading.is_degrading(spec):
            return self.degrading(spec, label, var, prefix_comment)
        recipe = bayes_recipe(spec, self.resolve_model)
        conv = model_units.conversion(spec, self.unit) if model_units.convertible_kind(spec) else None
        if recipe is not None:
            if conv is None:
                return self.bayesian(recipe, spec, label, var, prefix_comment)
            # Its posterior is in the saved model's unit: read on the diagram's clock, as the app does.
            inner = self.bayesian(recipe, spec, label, self.names.make(f"{var}_own_unit"), prefix_comment)
            return self.time_scaled(var, inner, conv, label)
        spec = _effective_spec(spec, self.resolve_model)
        converted, conv = model_units.convert_model(spec, self.unit)
        if conv is not None and model_units.needs_wrap(converted):
            # No parameter rule for this family (the 0-to-1 beta): its own life, read on this clock.
            inner = self.dist({**spec, "unit": ""}, label, self.names.make(f"{var}_own_unit"), prefix_comment)
            return self.time_scaled(var, inner, conv, label)
        if conv is not None:
            spec = converted
            self.comment(f"{prefix_comment or label}: {model_units.words(conv)} - its parameters are "
                         f"converted ({units.conversion_note(conv['from'], conv['to'])}).")
        try:
            expr, desc = _dist_expr(spec, label, self.unit)
        except _Missing as exc:
            return self.missing(var, str(exc), label)
        self.uses_surv = True
        self.uses_lfp = self.uses_lfp or ", lfp_p=" in expr
        head = f"{prefix_comment or label}: {desc}"
        self.comment(head)
        if spec and (spec.get("modelId") or spec.get("model_id")):
            name = _one_line(spec.get("name") or "")
            self.comment(f'Fitted in Reliafy - saved model "{name}".' if name
                         else "Fitted in Reliafy (a saved model).")
            # The app's optional confidence band (drawn from the fit's
            # covariance) isn't reproduced: the script uses point estimates.
            self.comment("Point estimate - Reliafy's confidence band draws "
                         "these parameters from the fit's covariance.")
        if spec and spec.get("placeholder"):
            self.lines.append(
                "# NOTE: placeholder parameters - illustrative values, "
                "replace with real data."
            )
        line = f"{var} = {expr}"
        if len(line) > 79:
            line = f"{var} = (\n    {expr}\n)"
        self.lines.append(line)
        return var

    def repairable_model(self, spec, label, var) -> str:
        """Emit a fitted repairable model (#367): surpyval's model at its
        parameters, which RePyability takes as the component's life and
        repair."""
        from backend.services import rbd_repairable_blocks as rrb

        from backend.services import model_units

        spec, conv = model_units.convert_model(spec, self.unit)
        if conv is not None:
            self.comment(f"{label}: {model_units.words(conv)} - its parameters are converted "
                         f"({units.conversion_note(conv['from'], conv['to'])}).")
        try:
            process = rrb.build(spec, label, self.resolve_model)
            expr = rrb.script_model(spec, process)
            verdict = rrb.wear_verdict(process)
        except rrb.AnalysisError as exc:
            return self.missing(var, str(exc), label)
        self.uses_surv = True
        self.uses_rec = True
        self.comment(f"{label}: repairable model {rrb.NAMES.get(rrb.form_of(process), '')} - how it fails "
                     "between replacements (RePyability takes its repairs from it).")
        self.comment(verdict["text"])
        if spec.get("source") == "saved":
            name = _one_line(spec.get("name") or "")
            self.comment(f'Fitted in Reliafy - saved repairable model "{name}" (point estimates).')
        line = f"{var} = {expr}"
        if len(line) > 79:
            line = f"{var} = (\n    {expr}\n)"
        self.lines.append(line)
        return var

    def time_scaled(self, var: str, inner: str, conv: dict, label: str) -> str:
        """Emit ``var = TimeScaled(inner, c)``: a life in another unit read on the diagram's clock."""
        from backend.services import model_units

        self.uses_time_scaled = True
        self.comment(f"{label}: {model_units.words(conv)} - read on this diagram's clock "
                     f"({units.conversion_note(conv['from'], conv['to'])}).")
        self.lines.append(f"{var} = TimeScaled({inner}, {conv['factor']!r})")
        return var

    # -- non-repairable blocks -------------------------------------------
    def block(self, node: dict, visited: frozenset) -> tuple[str, Optional[int]]:
        """Emit one builder node's reliability; return ``(expr, k)``."""
        ntype = node.get("type")
        data = node.get("data") or {}
        label = _one_line(data.get("label") or node.get("id"))
        pinned = data.get("state") in ("working", "failed")

        if ntype == "knode":
            n = max(int(data.get("n") or 1), 1)
            self.imports.add("PerfectReliability")
            return "PerfectReliability", n

        var = self.names.make(label)
        snapshot = (len(self.lines), len(self.placeholders), set(self.imports),
                    self.uses_surv, self.uses_missing, dict(self.subsystems))
        self.lines.append("")
        if data.get("covariate_schedules"):  # #52: covariates along a schedule
            from backend.services import rbd_tvc

            self.comment(rbd_tvc.export_note(data, label))
        expr = self._nonrepairable_block(node, ntype, data, label, var, visited)
        if pinned and len(self.placeholders) > snapshot[1]:
            # Reliafy analyses a pinned block via the override alone, so a
            # block it can't model stands in as perfectly reliable (never
            # consulted) rather than stopping the script.
            (start, n_missing, self.imports, self.uses_surv,
             self.uses_missing, self.subsystems) = snapshot
            del self.lines[start:]
            del self.placeholders[n_missing:]
            self.lines.append("")
            self.comment(
                f"{label}: pinned {data.get('state')} in Reliafy - its model "
                "isn't needed (the override below fixes its state), so it "
                "stands in as perfectly reliable."
            )
            self.imports.add("PerfectReliability")
            self.lines.append(f"{var} = PerfectReliability")
            return var, None
        return expr, None

    def degrading(self, spec, label, var, prefix_comment: str = "") -> str:
        """A degrading block: RePyability's DegradingNode of its stages, each a capacity and the life
        it spends in it (as the app builds it, rbd_degrading)."""
        from backend.services import rbd_degrading

        try:
            stages = rbd_degrading.stages(spec, label)
        except rbd_degrading.DegradingError as exc:
            return self.missing(var, str(exc), label)
        self.comment(f"{prefix_comment or label}: degrades through {len(stages)} stage(s), each a capacity and "
                     "the time it spends there; it fails when the last ends.")
        parts = []
        for i, stage in enumerate(stages, start=1):
            stage_var = self.dist(stage["model"], f"{label} stage {i}", self.names.make(f"{var}_stage_{i}"),
                                  f"{label}, stage {i} (capacity {stage['capacity']:g})")
            parts.append(f"({stage['capacity']!r}, {stage_var})")
        self.imports.add("DegradingNode")
        self.lines.append(f"{var} = DegradingNode([{', '.join(parts)}])")
        return var

    def wear(self, spec, label, var, prefix_comment: str = "") -> str:
        """A wear-process block: SurPyval's gamma or Wiener process to its limit, its rates per diagram
        unit (as the app builds it, rbd_wear)."""
        import math

        from backend.services import rbd_wear
        from backend.units import normalize_unit, unit_factor

        try:
            s = rbd_wear.spec(spec, label)
        except rbd_wear.WearError as exc:
            return self.missing(var, str(exc), label)
        c = 1.0
        if normalize_unit(spec.get("unit")) and normalize_unit(self.unit) \
                and normalize_unit(spec.get("unit")) != normalize_unit(self.unit):
            c = unit_factor(spec.get("unit"), self.unit)
            if c is None:
                return self.missing(var, f"Block '{label}' wears per {spec.get('unit')}, which this diagram's "
                                         f"{self.unit} can't be converted to.", label)
        self.uses_surv = True
        self.comment(f"{prefix_comment or label}: {rbd_wear.words(spec)}.")
        if s["process"] == "gamma":
            self.lines.append(f"{var} = surv.degradation.GammaProcessModel(alpha={s['a'] / c!r}, beta={s['b']!r}, "
                              f"threshold={s['threshold']!r}, y0={s['y0']!r})")
        else:
            self.lines.append(f"{var} = surv.degradation.WienerProcessModel(mu={s['a'] / c!r}, "
                              f"sigma={s['b'] / math.sqrt(c)!r}, threshold={s['threshold']!r}, y0={s['y0']!r})")
        return var

    def one_shot(self, spec, label, var, prefix_comment: str = "") -> str:
        """A one-shot block: a fixed probability of failing over its demands, or an exponential in
        time when it is demanded at a rate (as the app builds it, rbd_one_shot)."""
        from backend.services import rbd_one_shot

        try:
            r = rbd_one_shot.reliability(spec, label)
            rate = rbd_one_shot.demand_rate(spec, self.unit, label)
            n = rbd_one_shot.demand_count(spec, label)
        except rbd_one_shot.OneShotError as exc:
            return self.missing(var, str(exc), label)
        self.uses_surv = True
        self.comment(f"{prefix_comment or label}: one-shot, {rbd_one_shot.words(spec, self.unit)}.")
        if rate is not None:
            self.comment(f"Demanded {rate:.6g} times per unit of time: R(t) = {r!r} ** ({rate:.6g} t), an "
                         "exponential life.")
            import math

            self.lines.append(f"{var} = surv.Exponential.from_params([{-rate * math.log(r)!r}])")
        else:
            self.comment(f"Works on every one of its {int(n)} demands with {r!r} ** {int(n)}; failing is a fixed "
                         "probability, however long the mission.")
            self.lines.append(f"{var} = surv.FixedEventProbability.from_params([1 - {r!r} ** {int(n)}])")
        return var

    def _nonrepairable_block(self, node, ntype, data, label, var, visited):
        if ntype == "component":
            return self.dist(data.get("model"), label, var)

        if ntype in ("series", "parallel"):
            count = max(int(data.get("n") or 1), 1)
            unit_var = self.dist(data.get("model"), f"{label} (one unit)",
                                 self.names.make(f"{var}_unit"))
            self.imports.add("RepeatedNode")
            meaning = ("all must work" if ntype == "series"
                       else "any one is enough")
            self.comment(f"{label}: {count} identical units in {ntype} "
                         f"({meaning}).")
            self.lines.append(
                f'{var} = RepeatedNode({unit_var}, {count}, "{ntype}")'
            )
            return var

        if ntype == "standby":
            return self._standby(data, label, var)

        if ntype == "loadshare":
            return self.missing(var, (
                f"Block '{label}' is a load-sharing group whose units follow a "
                "fitted accelerated-failure-time (AFT) load-life model saved "
                "in Reliafy, which isn't included in this script. Rebuild it "
                "with repyability.LoadSharingModel([aft_model] * units, "
                "load=..., k=...) using your own fitted AFT model."
            ), label)

        if ntype == "subsystem":
            return self._subsystem(data, label, var, visited)

        return self.missing(var, (
            f"Block '{label}' is an unsupported block type ('{ntype}')."
        ), label)

    def _standby(self, data, label, var):
        from backend.services import rbd_standby

        errors = rbd_standby.own_errors(data, label)
        if errors:
            return self.missing(var, errors[0], label)
        k = rbd_standby.operating(data, label)
        spares = rbd_standby.spare_count(data)
        specs = rbd_standby.unit_specs(data, label)
        names = rbd_standby.unit_names(data, label)
        # One variable per distinct model: identical units share it, so
        # RePyability sees them as identical (exact forms for identical units).
        made: dict = {}
        unit_vars = []
        distinct = len({rbd_standby._spec_key(sp) for sp in specs})
        for i, (spec, where) in enumerate(zip(specs, names)):
            key = rbd_standby._spec_key(spec)
            if key not in made:
                if distinct == 1:
                    made[key] = self.dist(spec, f"{label} (each unit)", self.names.make(f"{var}_unit"))
                elif i == 0:
                    made[key] = self.dist(spec, f"{label} (duty unit)" if k == 1 else where,
                                          self.names.make(f"{var}_duty"))
                else:
                    made[key] = self.dist(spec, where, self.names.make(
                        f"{var}_spare" if i >= k else f"{var}_unit{i + 1}"))
            unit_vars.append(made[key])
        same = distinct == 1
        duty = unit_vars[0]
        n_units = k + spares
        dormancy = rbd_analysis._standby_dormancy(data, label)
        start = rbd_standby.start_probability(data)
        if not (k == 1 and dormancy >= 1.0 and start == 1.0):
            # Cold, warm, or hot with spares that may fail to start; k units
            # running (#84). A spare that fails to start is skipped and the
            # next one tried (start_probability).
            reason = rbd_standby.limit_for(data, label)
            if reason and not data.get("simulate"):
                return self.missing(var, f"{reason} {rbd_standby.SIMULATE_OFFER}", label)
            self.imports.add("StandbyModel")
            starts = " A spare that doesn't start is skipped and the next tried." if start < 1.0 else ""
            self.comment(f"{label}: standby - {rbd_standby.describe(data, label)}; it fails when fewer than "
                         f"{k} can run.{starts}")
            options = [f"k={k}"]
            if dormancy > 0.0:
                options.append(f"dormancy_factor={_num(dormancy)}")
            if start < 1.0:
                options.append(f"start_probability={_num(start)}")
            target = f"{var}_arrangement" if reason else var
            units = ", ".join(unit_vars)
            line = f"{target} = StandbyModel([{units}], {', '.join(options)})"
            if len(line) > 79:
                self.lines.append(f"{target} = StandbyModel(")
                self.lines.append(f"    [{units}],")
                self.lines.extend(f"    {o}," for o in options)
                self.lines.append(")")
            else:
                self.lines.append(line)
            if reason:
                # Simulated, as Reliafy simulates it (Pro): the share of the same
                # seeded lifetimes still running, so the figures match the app's.
                self.uses_simulated = True
                self.comment(f"{reason} So it's simulated, as in Reliafy: its reliability is the share of "
                             f"{rbd_standby.SIM_LIVES:,} simulated lifetimes still running (seed "
                             f"{rbd_standby.SIM_SEED}), within about +/-{rbd_standby.dkw_half_width(rbd_standby.SIM_LIVES):.3f} "
                             "of the truth at every time (90%).")
                self.lines.append(f"{var} = SimulatedLives({target})")
            return var
        self.comment(
            f"{label}: hot standby - all {n_units} units run from t=0, so it "
            "is active parallel redundancy (any one unit is enough)."
        )
        if same:
            self.imports.add("RepeatedNode")
            self.lines.append(
                f'{var} = RepeatedNode({duty}, {n_units}, "parallel")'
            )
            return var
        # Units that differ: a small nested parallel diagram.
        self.imports.add("NonRepairableRBD")
        members = [("duty", duty)] + [
            (f"spare{i + 1}", v) for i, v in enumerate(unit_vars[1:])
        ]
        self.lines.append(f"{var} = NonRepairableRBD(")
        self.lines.append("    [")
        for key, _ in members:
            self.lines.append(f'        ("in", "{key}"), ("{key}", "out"),')
        self.lines.append("    ],")
        self.lines.append("    {")
        self.lines.extend(f'        "{key}": {v},' for key, v in members)
        self.lines.append("    },")
        self.lines.append('    input_node="in",')
        self.lines.append('    output_node="out",')
        self.lines.append(")")
        return var

    def _subsystem(self, data, label, var, visited):
        ref = data.get("rbd") or {}
        sub_id = ref.get("id")
        sub_name = _one_line(ref.get("name") or "sub-system")
        if not sub_id:
            return self.missing(var, (
                f"Block '{label}' is a sub-system with no diagram selected."
            ), label)
        if sub_id in visited:
            return self.missing(var, (
                f"Block '{label}': sub-system '{sub_name}' refers to itself "
                "(a cycle), so it can't be built."
            ), label)
        if sub_id in self.subsystems:
            self.comment(f"{label}: the nested diagram '{sub_name}' again.")
            self.lines.append(f"{var} = {self.subsystems[sub_id]}")
            return var
        graph = None
        if self.resolve_subsystem is not None:
            try:
                graph = self.resolve_subsystem(sub_id)
            except Exception:  # noqa: BLE001 - treated as unresolvable
                graph = None
        if not graph:
            return self.missing(var, (
                f"Block '{label}' is a nested sub-system ('{sub_name}') that "
                "couldn't be included in this export. Rebuild that diagram "
                "here as a NonRepairableRBD (or export it from Reliafy "
                "separately and import it)."
            ), label)
        self.lines.append("")
        self.comment(
            f"--- Sub-system '{sub_name}' (used by block '{label}'): a nested "
            "diagram analysed as a single block. ---"
        )
        section = self.diagram(graph, visited | {sub_id}, top=False)
        self.lines.append("")
        self.comment(f"{label}: the nested diagram '{sub_name}'.")
        self.imports.add("NonRepairableRBD")
        self._rbd_call(var, section, with_ccf=True)
        self.subsystems[sub_id] = var
        return var

    # -- whole diagrams -----------------------------------------------------
    def diagram(self, graph: dict, visited: frozenset, top: bool) -> dict:
        """Emit every block of ``graph``; return its structure for the
        ``NonRepairableRBD(...)`` call."""
        nodes = graph.get("nodes") or []
        node_ids = {n.get("id") for n in nodes}
        edges = [
            (e["source"], e["target"])
            for e in graph.get("edges") or []
            if e.get("source") and e.get("target")
        ]
        rel: list[tuple[Any, str, str]] = []  # (id, expr, label)
        k: dict[Any, int] = {}
        working, broken = [], []
        # Repeated blocks: RePyability takes a copy as the *name* of the node
        # it repeats, so every appearance is one component (as in Reliafy).
        repeats, problems = rbd_repeats.find_repeats(nodes)
        copy_labels = rbd_repeats.copy_labels(nodes, repeats)
        for node in nodes:
            ntype = node.get("type")
            if ntype in ("input", "output"):
                continue
            nid = node.get("id")
            data = node.get("data") or {}
            label = _one_line(data.get("label") or nid)
            if nid in repeats:
                rel.append((nid, _lit(repeats[nid]), _one_line(copy_labels[nid])))
                continue
            if rbd_repeats.repeat_of(node) is not None:
                var = self.names.make(label)
                self.lines.append("")
                rel.append((nid, self.missing(var, problems[nid], label), label))
                continue
            expr, k_required = self.block(node, visited)
            if k_required is not None:
                k[nid] = k_required
            rel.append((nid, expr, label))
            if data.get("state") == "working":
                working.append(nid)
            elif data.get("state") == "failed":
                broken.append(nid)
        present = {nid for nid, _, _ in rel if nid not in repeats}
        ccf = []
        for g in graph.get("ccf_groups") or []:
            members = [m for m in (g.get("members") or []) if m in present]
            members = list(dict.fromkeys(members))
            if len(members) < 2:
                continue
            from backend.services import rbd_ccf_models

            beta = rbd_analysis._group_beta(g)
            if (beta is not None and 0.0 < beta < 1.0) or rbd_ccf_models.is_shocks(g):
                # As the app builds it (#210): the rate basis by default; the
                # beta factor, the multiple Greek letter model (#84) or the alpha factors.
                ccf.append((members, rbd_ccf_models.model_fields(g), rbd_analysis.ccf_basis(g)))
        return {
            "edges": edges,
            "rel": rel,
            "k": k,
            "input": "input" if "input" in node_ids else None,
            "output": "output" if "output" in node_ids else None,
            "ccf": ccf,
            "working": working if top else [],
            "broken": broken if top else [],
            "ignored_pins": (working + broken) if not top else [],
            "repeats": repeats,
        }

    def _rbd_call(self, var: str, s: dict, with_ccf: bool) -> None:
        """Emit an inline ``var = NonRepairableRBD(...)`` for a sub-system."""
        L = self.lines
        L.append(f"{var} = NonRepairableRBD(")
        L.append("    [")
        for src, dst in s["edges"]:
            L.append(f"        ({_lit(src)}, {_lit(dst)}),")
        L.append("    ],")
        L.append("    {")
        for nid, expr, label in s["rel"]:
            note = " (repeated)" if nid in s["repeats"] else ""
            L.append(f"        {_lit(nid)}: {expr},  # {label[:60]}{note}")
        L.append("    },")
        if s["k"]:
            L.append("    k={" + ", ".join(
                f"{_lit(n)}: {v}" for n, v in s["k"].items()) + "},")
        if s["input"]:
            L.append(f"    input_node={_lit(s['input'])},")
        if s["output"]:
            L.append(f"    output_node={_lit(s['output'])},")
        if with_ccf and s["ccf"]:
            self.imports.update(_ccf_imports(s["ccf"]))
            L.append("    ccf_groups=[")
            for members, beta, basis in s["ccf"]:
                L.append(f"        CCFGroup(members={_lit(members)}, "
                         f"model={_beta_factor(beta, basis)}),")
            L.append("    ],")
        L.append(")")
        if s["ignored_pins"]:
            self.comment(
                "Blocks pinned working/failed inside a sub-system are not "
                "overridden (Reliafy only applies pins on the top diagram)."
            )


# ---------------------------------------------------------------------------
# App defaults (time axis, simulation horizon)
# ---------------------------------------------------------------------------
def _default_t_max(graph: dict, resolve_model, resolve_subsystem,
                   visited: frozenset = frozenset(), unit=None) -> Optional[float]:
    """The app's default time-axis end: the largest per-block time scale
    (``rbd_analysis._model_hi``), each block in the top diagram's ``unit``
    (a model fitted in another unit of its kind converted, as the app does).
    A nested sub-system contributes the largest scale of its own blocks (the
    app estimates it by simulation)."""
    from backend.services import model_units

    unit = graph.get("unit") if unit is None else unit
    his = []
    for node in graph.get("nodes") or []:
        ntype = node.get("type")
        if ntype in ("input", "output", "knode", None):
            continue
        data = node.get("data") or {}
        if ntype == "subsystem":
            sub_id = (data.get("rbd") or {}).get("id")
            if not sub_id or sub_id in visited or resolve_subsystem is None:
                continue
            try:
                sub = resolve_subsystem(sub_id)
            except Exception:  # noqa: BLE001
                sub = None
            if sub:
                hi = _default_t_max(sub, resolve_model, resolve_subsystem,
                                    visited | {sub_id}, unit)
                if hi:
                    his.append(hi)
            continue
        data = dict(data)
        fits = {}  # a saved Bayesian update: its refitted fit, so the scale is its predictive's
        for key in ("model", "standbyModel"):
            recipe = bayes_recipe(data.get(key), resolve_model)
            if recipe is not None:
                model_id = data[key].get("modelId") or data[key].get("model_id")
                try:
                    fits[model_id] = {"model": bayes_fit(recipe)}
                except Exception:  # noqa: BLE001 - the block's own parameters below
                    pass
            if data.get(key):
                data[key] = model_units.convert_model(_effective_spec(data[key], resolve_model), unit)[0]
        from backend.services import rbd_standby

        try:
            # A standby block set to be simulated: its scale from the simulation (as the app's).
            with rbd_standby.simulation("run"), rbd_analysis.in_unit(unit):
                model, _ = rbd_analysis._node_reliability(
                    {**node, "data": data}, None, set(), fits.get if fits else None, None
                )
            hi = rbd_analysis._model_hi(model)
        except Exception:  # noqa: BLE001 - the script raises for this block
            continue
        if hi:
            his.append(float(hi))
    return max(his) if his else None


def _seeded(fn, *args):
    """Run ``fn`` under a fixed NumPy seed (the app's series/parallel time
    scale is a small Monte-Carlo mean), restoring the caller's RNG state."""
    state = np.random.get_state()
    np.random.seed(20240925)
    try:
        return fn(*args)
    finally:
        np.random.set_state(state)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def to_python(
    graph: dict,
    name: str,
    resolve_model: Optional[Callable[[str], Optional[dict]]] = None,
    resolve_subsystem: Optional[Callable[[str], Optional[dict]]] = None,
    versions: Optional[dict] = None,
    exported_at: Optional[datetime] = None,
    evaluate_at: Optional[float] = None,
) -> str:
    """Render ``graph`` as a standalone Python script.

    ``resolve_model(model_id)`` returns a saved model's summary —
    ``{"name", "kind", "distribution_id", "distribution", "params",
    "extras", "unit"}``, plus ``"bayes"`` (the recipe) for a Bayesian update
    — or ``None``; it fills in a saved-model block's fitted parameters when
    the block doesn't carry them, and a Bayesian update is refitted from its
    recipe and written as its posterior predictive.
    ``resolve_subsystem(rbd_id)`` returns a nested diagram's graph (or
    ``None``); without it sub-system blocks become explanatory placeholders.
    ``versions`` overrides :func:`detect_versions` and ``exported_at`` the
    export timestamp (both mainly for tests). ``evaluate_at`` (a
    non-repairable diagram) is the Calculator's "Evaluate at t": the script
    reads the importance measures at it, as the page does.
    """
    graph = graph or {}
    versions = {**detect_versions(), **(versions or {})}
    exported_at = exported_at or datetime.now(timezone.utc)
    unit = _one_line(graph.get("unit") or "")
    repairable = bool(graph.get("repairable"))
    script = _Script(unit, resolve_model, resolve_subsystem)
    # #160: a network has its own body; a phased mission adds to the diagram's.
    from backend.services import rbd_network, rbd_phases

    network = not repairable and rbd_network.is_network(graph)
    if repairable:
        body = _repairable_body(script, _expanded(graph, resolve_model, resolve_subsystem))
    elif network:
        body = rbd_network.python_body(script, graph, resolve_model,
                                       resolve_subsystem)
    else:
        good_t = evaluate_at is not None and np.isfinite(evaluate_at) and evaluate_at > 0
        body = _nonrepairable_body(script, graph, resolve_model,
                                   resolve_subsystem, float(evaluate_at) if good_t else None)
        body = rbd_phases.python_section(body, graph, script)
    header = _header(name, unit, repairable, versions, exported_at,
                     script.placeholders, filename(name), lfp=script.uses_lfp,
                     what=rbd_network.PYTHON_WHAT if network else None)
    imports = _imports(script, repairable)
    helpers = _helpers(script)
    parts = [helpers] if helpers else []
    production = _production_main(graph)
    if production:
        # Production availability (#122): after main(), on the same diagram.
        body = body.replace(_MAIN_CALL, production)
    parts.append(body)
    # PEP 8: two blank lines around top-level definitions.
    from backend.services import python_export

    # The installed versions are checked before anything is imported.
    check = "\n".join(python_export.version_check(
        needs_repyability=bool(script.imports), versions=versions)).strip("\n")
    text = (header + "\n\n\n" + check + "\n\n\n" + imports + "\n\n\n"
            + "\n\n\n".join(p.strip("\n") for p in parts) + "\n")
    # Collapse runs of blank lines (PEP 8: at most two).
    return re.sub(r"\n{4,}", "\n\n\n", text)


def _expanded(graph: dict, resolve_model, resolve_subsystem) -> dict:
    """A repairable graph with its n-identical and sub-system blocks drawn out, exactly as the
    analysis does (rbd_repairable_expand), so the script runs the diagram Reliafy analysed
    (DSC-J09: a 'parallel' n=3 block was analysed but the script stopped on it). A block the
    analysis refuses (load-sharing, a sub-system that can't be read) stays, and the script stops
    on it in its own words."""
    from backend.services import rbd_repairable_expand

    try:
        return rbd_repairable_expand.expand(graph, resolve_model, resolve_subsystem)
    except Exception:  # noqa: BLE001 - the analysis's refusal; the script names the block
        return graph


_MAIN_CALL = 'if __name__ == "__main__":\n    main()'


def _production_main(graph: dict):
    from backend.services import rbd_capacity

    return rbd_capacity.export_main(graph)


def _command_lines(commands: list[str]) -> list[str]:
    """Indented docstring lines for shell commands, breaking one that would
    pass 79 columns before its quoted git URL (``\\`` continuation)."""
    lines = []
    for cmd in commands:
        head, sep, tail = cmd.partition(' "git+')
        if len(cmd) + 4 > 79 and sep:
            lines += [f"    {head} \\", f'        "git+{tail}']
        else:
            lines.append(f"    {cmd}")
    return lines


def _header(name, unit, repairable, versions, exported_at, placeholders,
            file_name, lfp=False, what=None):
    title = _doc_text(name or "Untitled RBD")
    sp, rp = versions["surpyval"], versions["repyability"]
    what = (
        "the same availability calculation as Reliafy: the exact steady-state "
        "availability, mean up/down time and failure frequency, the exact "
        "availability over the window with its expected failures, outages, "
        "downtime and cost, then the same seeded Monte-Carlo availability "
        "simulation."
        if repairable else
        "the same reliability calculation as Reliafy: the system reliability "
        "R(t), the MTTF, the B10/B50 lives and the component importance "
        "measures."
    ) if what is None else what
    lines = [
        f'"""{title}',
        "",
        "Reliability block diagram exported from Reliafy <https://reliafy.com>",
        f"on {exported_at.astimezone(timezone.utc):%Y-%m-%d} (UTC).",
        "",
        *textwrap.wrap(
            "This standalone script rebuilds the diagram with SurPyval + "
            "RePyability and runs " + what, 79),
        "",
        f"Tested with surpyval=={sp} and repyability=={rp}. Install them with:",
        "",
        *_command_lines(install_commands(versions)),
        "",
        *textwrap.wrap(
            "Like Reliafy's own build, RePyability is installed with "
            "--no-deps after SurPyval and its two extra dependencies, so pip "
            "can't swap in an older SurPyval from PyPI. matplotlib (installed "
            "with SurPyval) is only used for the optional plot.", 79),
        "",
        *(textwrap.wrap(
            "Needs SurPyval 0.23 or later: a limited-failure block is built "
            "with lfp_p=, SurPyval's name for the proportion that ever fails "
            "since 0.23.", 79) + [""] if lfp else []),
        "Run:",
        "",
        f"    python {file_name}",
        "",
    ]
    if repairable:
        lines += textwrap.wrap(
            "The simulation runs until the window's mean availability is "
            "known precisely enough, as in Reliafy (up to RELIAFY_MAX_SIMS "
            "histories, default 20000). Set RELIAFY_N_SIMS to run exactly "
            "that many histories instead (fewer runs faster). The "
            "steady-state figures are exact and don't depend on it.", 79)
        lines.append("")
    lines += textwrap.wrap(
        "Set RELIAFY_RESULTS_JSON=results.json to also save the numbers as "
        "JSON.", 79)
    lines.append("")
    lines.append(f"Times are in {_doc_text(unit_in_text(unit))}." if unit else
                 "Times are in the diagram's time unit (none was set).")
    if placeholders:
        lines.append("")
        lines += textwrap.wrap(
            "NOTE: some blocks couldn't be exported with their model and "
            "raise until you set one (search for 'TODO: placeholder'): "
            + ", ".join(_doc_text(p) for p in placeholders) + ".", 79)
    lines.append('"""')
    return "\n".join(lines)


def _imports(script: _Script, repairable: bool) -> str:
    out = ["import json", "import os", "import sys", *(["import time"] if repairable else []), "",
           "import numpy as np"]
    if script.uses_surv or (repairable and script.uses_stand_in):
        out.append("import surpyval as surv")
    if script.uses_bayes:
        out.append("from surpyval.bayes.prior import PriorSpec")
    if script.uses_rec:
        out.append("from surpyval import recurrent as rec")
    names = sorted(script.imports)
    if names:
        line = "from repyability import " + ", ".join(names)
        if len(line) > 79:
            out.append("from repyability import (")
            out.extend(f"    {n}," for n in names)
            out.append(")")
        else:
            out.append(line)
    if not repairable:  # the default time for the importance measures is solved for
        out.append("from scipy.optimize import brentq")
    return "\n".join(out)


def rbd_standby_lives() -> int:
    from backend.services import rbd_standby

    return rbd_standby.SIM_LIVES


def rbd_standby_seed() -> int:
    from backend.services import rbd_standby

    return rbd_standby.SIM_SEED


def _helpers(script: _Script) -> str:
    out = []
    if script.uses_missing:
        out.append(textwrap.dedent('''
            def missing_model(message):
                """Stand-in for a block whose model couldn't be exported."""
                raise NotImplementedError(message)
        '''))
    if script.uses_simulated:
        out.append(textwrap.dedent(f'''
            class SimulatedLives:
                """A standby arrangement RePyability has no exact reliability for,
                simulated as Reliafy simulates it: its reliability is the share of
                {rbd_standby_lives():,} seeded lifetimes (StandbyModel.random) still running."""

                def __init__(self, model, lives={rbd_standby_lives()}, seed={rbd_standby_seed()}):
                    self.model = model
                    self.lives = lives
                    self.draws = np.sort(np.asarray(model.random(lives, seed=seed), dtype=float))

                def sf(self, x):
                    x = np.asarray(x, dtype=float)
                    out = 1.0 - np.searchsorted(self.draws, x, side="right") / self.lives
                    return out if out.ndim else float(out)

                def ff(self, x):
                    return 1.0 - self.sf(x)

                def random(self, size, seed=None):
                    return self.model.random(size, seed=seed)

                def mean(self):
                    return float(self.draws.mean())
        '''))
    if script.uses_time_scaled:
        out.append(textwrap.dedent('''
            class TimeScaled:
                """A life in another unit (days, say) on this diagram's clock (hours): ``c`` of the
                diagram's units make one of the model's, so it is read at ``t / c``."""

                def __init__(self, model, c):
                    self.model = model
                    self.c = float(c)
                    self.dist = getattr(model, "dist", None)

                def sf(self, x):
                    return self.model.sf(np.asarray(x, dtype=float) / self.c)

                def ff(self, x):
                    return self.model.ff(np.asarray(x, dtype=float) / self.c)

                def df(self, x):
                    return np.asarray(self.model.df(np.asarray(x, dtype=float) / self.c)) / self.c

                def hf(self, x):
                    return np.asarray(self.model.hf(np.asarray(x, dtype=float) / self.c)) / self.c

                def Hf(self, x):
                    return self.model.Hf(np.asarray(x, dtype=float) / self.c)

                def random(self, size, *args, **kwargs):
                    return np.asarray(self.model.random(size, *args, **kwargs), dtype=float) * self.c

                def mean(self, *args, **kwargs):
                    return float(self.model.mean(*args, **kwargs)) * self.c
        '''))
    if script.uses_stand_in:
        out.append(textwrap.dedent('''
            def pinned_stand_in():
                """A block pinned working or failed with no life or repair model:
                the pin fixes its state, so this never-failing stand-in is never
                consulted (exactly as Reliafy models it)."""
                return NonRepairable(
                    surv.Weibull.from_params([1e12, 1.0]),
                    surv.Exponential.from_params([1.0]),
                )
        '''))
    return "\n\n\n".join(h.strip("\n") for h in out)


def _edges_lines(edges) -> list[str]:
    out = [
        "# Connections, input to output (block ids as in the Reliafy diagram).",
        "EDGES = [",
    ]
    out += [f"    ({_lit(a)}, {_lit(b)})," for a, b in edges]
    out.append("]")
    return out


def _nonrepairable_body(script: _Script, graph, resolve_model,
                        resolve_subsystem, evaluate_at: Optional[float] = None) -> str:
    L = script.lines
    L.append("# " + "-" * 75)
    L.append("# Blocks: one non-repairable model per block, built exactly as")
    L.append("# Reliafy builds them.")
    L.append("# " + "-" * 75)
    s = script.diagram(graph, frozenset(), top=True)
    script.imports.add("NonRepairableRBD")

    t_max = _seeded(_default_t_max, graph, resolve_model, resolve_subsystem)
    t_max = float(t_max) if t_max and np.isfinite(t_max) and t_max > 0 else 1.0

    out = list(L)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The diagram")
    out.append("# " + "-" * 75)
    out += _edges_lines(s["edges"])
    out.append("")
    out.append("# Each block's reliability model.")
    if s["repeats"]:
        out.append("# A value naming another block makes that entry a repeated "
                   "block: one physical")
        out.append("# component drawn in several places, which works or has "
                   "failed in all of them")
        out.append("# at once. Its results are reported once, under the "
                   "original block.")
    out.append("RELIABILITIES = {")
    for nid, expr, label in s["rel"]:
        note = (f"  # voting gate: {s['k'][nid]} of its inputs must work"
                if nid in s["k"] else "")
        if nid in s["repeats"]:
            note = f"  # {label[:40]}: the same component, drawn again"
        out.append(f"    {_lit(nid)}: {expr},{note}")
    out.append("}")
    out.append("")
    out.append("# k-out-of-n voting gates: how many incoming branches must work.")
    out.append("K = {" + ", ".join(f"{_lit(n)}: {v}" for n, v in s["k"].items())
               + "}")
    out.append("")
    out.append("LABELS = {")
    for nid, _, label in s["rel"]:
        if nid in s["repeats"]:
            continue
        out.append(f"    {_lit(nid)}: {_lit(label)},")
    out.append("}")
    out.append("")
    out += _pins(s)
    out.append("")
    io = []
    if s["input"]:
        io.append(f"input_node={_lit(s['input'])}")
    if s["output"]:
        io.append(f"output_node={_lit(s['output'])}")
    io += _capacity_lines(graph, out)
    io_args = "".join(f"    {a},\n" for a in io)
    if s["ccf"]:
        script.imports.update(_ccf_imports(s["ccf"]))
        out.append("# Common-cause failure: a beta-factor share of each "
                   "member's failures takes")
        out.append("# the whole group out together. basis=\"rate\" splits "
                   "each member's failure")
        out.append("# rate, which holds over the whole life (RePyability's "
                   "default, the")
        out.append("# probability, is a rare-event model for short missions).")
        out.append("CCF_GROUPS = [")
        for members, beta, basis in s["ccf"]:
            out.append("    CCFGroup(")
            out.append(f"        members={_lit(members)},")
            out.append(f"        model={_beta_factor(beta, basis)},")
            out.append("    ),")
        out.append("]")
        out.append("")
        out.append("rbd = NonRepairableRBD(\n    EDGES,\n    RELIABILITIES,\n"
                   "    k=K,\n" + io_args + "    ccf_groups=CCF_GROUPS,\n)")
        out.append("")
        pinned = set(s["working"]) | set(s["broken"])
        if any(m in pinned for members, *_ in s["ccf"] for m in members):
            out.append("# RePyability's importance measures can't hold a "
                       "common-cause group's member")
            out.append("# working or failed, so (as in Reliafy) they are "
                       "evaluated on the same diagram")
            out.append("# without the coupling.")
            out.append("rbd_independent = NonRepairableRBD(\n    EDGES,\n"
                       "    RELIABILITIES,\n    k=K,\n" + io_args + ")")
            imp_rbd = "rbd_independent"
        else:
            # RePyability 0.11 (#140): the importance measures take the
            # groups in, as the app's do.
            out.append("# The importance measures take the common-cause "
                       "groups in: a member is")
            out.append("# conditioned on its state through the groups' "
                       "shocks.")
            imp_rbd = "rbd"
    else:
        out.append("rbd = NonRepairableRBD(\n    EDGES,\n    RELIABILITIES,\n"
                   "    k=K,\n" + io_args + ")")
        imp_rbd = "rbd"
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The calculation")
    out.append("# " + "-" * 75)
    out.append(f"UNIT = {_lit(script.unit)}")
    out.append(f"UNIT_TEXT = {_lit(unit_in_text(script.unit))}  # the unit in sentences")
    out.append("# Upper bound for the time axis: the longest-lived block's "
               "99th-percentile")
    out.append("# life. The axis itself ends where the SYSTEM's reliability "
               "reaches 1%,")
    out.append("# found by system_horizon() below — exactly as Reliafy sizes it.")
    out.append(f"T_MAX_CEILING = {_num(t_max)}")
    out.append("GRID_POINTS = 200")
    out.append("# The Calculator's \"Evaluate at t\" when this was downloaded; None")
    out.append("# is the default, where the system reliability falls to 90%.")
    out.append("# Change it to rank the blocks at another time.")
    out.append(f"EVALUATE_AT = {_num(evaluate_at) if evaluate_at is not None else 'None'}")
    out.append("")
    out.append("")
    out.append(_NONREPAIRABLE_MAIN.replace("__IMP__", imp_rbd).strip("\n"))
    return "\n".join(out)


def _capacity_lines(graph: dict, out: list[str]) -> list[str]:
    """Block capacities and the demand (#122): their constants appended to
    ``out``, and the constructor argument that passes them on."""
    from backend.services import rbd_capacity

    lines = rbd_capacity.export_lines(graph)
    if not lines:
        return []
    out += lines
    out.append("")
    return ["capacity=CAPACITY"]


def _pins(s: dict) -> list[str]:
    return [
        "# What-if overrides: blocks pinned working (perfectly reliable) or "
        "failed",
        "# in Reliafy. Add block ids here to explore other scenarios.",
        f"WORKING_NODES = {_set_literal(s['working'])}",
        f"BROKEN_NODES = {_set_literal(s['broken'])}",
    ]


def _set_literal(items) -> str:
    return "{" + ", ".join(_lit(i) for i in items) + "}" if items else "set()"


_NONREPAIRABLE_MAIN = '''
def ccf_bases(model):
    """The bases of the common-cause groups in a diagram and those nested
    in it (empty without any)."""
    out = {g.model.basis for g in getattr(model, "ccf_groups", None) or []}
    for node in (getattr(model, "reliabilities", None) or {}).values():
        if isinstance(node, NonRepairableRBD):
            out |= ccf_bases(node)
    return out


def mean_time_to_failure(model, horizon, **overrides):
    """MTTF exactly as Reliafy computes it.

    A diagram with common-cause groups, with no block pinned: RePyability's
    exact ``rbd.mean()`` (adaptive quadrature). It refuses a group on the
    probability basis, which doesn't describe a lifetime, and so does
    Reliafy: then there is no MTTF (None). Otherwise the integral of R(t)
    dt: the horizon is doubled (up to 8 times) until R(t) has decayed below
    1e-4, then R(t) is integrated with the trapezoid rule on 4000 points.
    """
    bases = ccf_bases(model)
    if "probability" in bases:
        return None
    if bases and not any(overrides.values()):
        try:
            mean = float(model.mean())
            if np.isfinite(mean) and mean > 0:
                return mean
        except NotImplementedError:
            return None
        except Exception:  # the integral below still stands
            pass
    t_end = horizon
    for _ in range(8):
        if model.sf(np.array([t_end]), **overrides)[0] < 1e-4:
            break
        t_end *= 2.0
    grid = np.linspace(0.0, t_end, 4000)
    return float(np.trapezoid(model.sf(grid, **overrides), grid))


def system_horizon(model, ceiling, **overrides):
    """Where the time axis ends, exactly as Reliafy sizes it: about 15% past
    the time the SYSTEM's reliability first reaches 1%, searched on a log grid
    up to ``ceiling`` (falling back to the ceiling if it never gets that low).
    One very reliable block shouldn't stretch the axis while the system is
    long dead."""
    probe = np.geomspace(ceiling * 1e-6, ceiling, 400)
    sf = np.asarray(model.sf(probe, **overrides), dtype=float)
    if not np.all(np.isfinite(sf)) or sf[0] < 0.01:
        return ceiling
    below = np.nonzero(sf <= 0.01)[0]
    if below.size == 0:
        return ceiling
    return float(min(ceiling, probe[below[0]] * 1.15))


def b_life(model, times, sf, fraction, **sf_kwargs):
    """Time by which ``fraction`` of systems have failed: when the system
    reliability falls to 1 - fraction, solved exactly (as Reliafy does, so
    B10 matches its "Design life R >= 90%"). 0 when the reliability starts
    at or below it; None when it never falls to it. If the solve fails, it is
    read off the reliability curve (None if beyond the time axis)."""
    target = 1.0 - fraction
    if sf[0] <= target:
        return float(times[0])
    try:
        with np.errstate(all="ignore"):
            t = float(model.time_to_reliability(target, **sf_kwargs))
        return t if np.isfinite(t) else None
    except ValueError:
        return None  # the reliability never falls to the target
    except Exception:  # noqa: BLE001 - fall back to the curve below
        pass
    below = np.nonzero(sf <= target)[0]
    if not below.size:
        return None
    i = below[0]
    s0, s1 = sf[i - 1], sf[i]
    if s1 == s0:
        return float(times[i])
    step = (s0 - target) / (s0 - s1)
    return float(times[i - 1] + step * (times[i] - times[i - 1]))


def default_time(model, times, sf, **sf_kwargs):
    """The time Reliafy's read-outs default to: when the system reliability
    falls to 90%, solved exactly. If it doesn't cross 90% on the time axis,
    the point on the axis closest to 90% (or the middle of the axis)."""
    below = np.nonzero(sf <= 0.9)[0]
    if sf[0] > 0.9 and below.size:
        i = int(below[0])

        def gap(t):
            r = np.atleast_1d(model.sf(float(t), **sf_kwargs))
            return float(r[0]) - 0.9

        lo, hi = float(times[i - 1]), float(times[i])
        if gap(hi) == 0.0:
            return hi
        if gap(lo) > 0.0 > gap(hi):
            return float(brentq(gap, lo, hi, xtol=1e-12 * max(hi, 1.0),
                                rtol=1e-12))
    i = int(np.argmin(np.abs(sf - 0.9)))
    if not 0.0 < sf[i] < 1.0:
        i = len(times) // 2
    return float(times[i])


def show_or_save(fig, plt):
    """Save the plot beside this script; open a window only in an interactive
    run, so a run from a scheduler or a pipeline never waits on one."""
    png = os.path.splitext(os.path.abspath(__file__))[0] + ".png"
    fig.savefig(png, dpi=150, bbox_inches="tight")
    print(f"Plot saved to {png}")
    if sys.stdout.isatty() and plt.get_backend().lower() != "agg":
        plt.show()


def save_results(results):
    """Write the numbers to $RELIAFY_RESULTS_JSON, when it is set."""
    path = os.environ.get("RELIAFY_RESULTS_JSON")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)


def main():
    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""

    # System reliability R(t) over the time axis.
    t_max = system_horizon(rbd, T_MAX_CEILING, **overrides)
    times = np.linspace(0.0, t_max, GRID_POINTS)
    system_sf = np.asarray(rbd.sf(times, **overrides), dtype=float)

    mttf = mean_time_to_failure(rbd, t_max, **overrides)
    b10 = b_life(rbd, times, system_sf, 0.10, **overrides)
    b50 = b_life(rbd, times, system_sf, 0.50, **overrides)

    # The time the importance measures are read at: the Calculator's
    # "Evaluate at t" when one was typed (EVALUATE_AT), else Reliafy's
    # default, when the system reliability falls to 90%.
    t_rep = (EVALUATE_AT if EVALUATE_AT is not None
             else default_time(rbd, times, system_sf, **overrides))

    # R(t) at a few round times around the MTTF (around the middle of the
    # time axis without one), plus the default read-out time.
    centre = mttf if mttf is not None else t_max / 2
    checkpoints = [float(f"{centre * f:.2g}") for f in (0.25, 0.5, 1.0, 2.0)]
    checkpoints.append(t_rep)
    print("System reliability R(t)")
    reliability = {}
    for t in checkpoints:
        r = float(rbd.sf(t, **overrides))
        reliability[repr(t)] = r
        print(f"  R({t:,.6g}{unit}) = {r:.6f}")

    if mttf is None:
        print("MTTF: not given (a common-cause group on the probability "
              "basis doesn't describe a lifetime; use basis='rate')")
    else:
        print(f"MTTF: {mttf:,.6g}{unit}")
    for name, value in (("B10", b10), ("B50", b50)):
        shown = f"{value:,.6g}{unit}" if value is not None else "not reached"
        print(f"{name} life: {shown}")

    # Importance measures at the same default time.
    model = __IMP__
    with np.errstate(all="ignore"):
        measures = {
            "Birnbaum": model.birnbaum_importance(t_rep, **overrides),
            "Fussell-Vesely": model.fussell_vesely(
                t_rep, fv_type="c", **overrides
            ),
            "Criticality": model.criticality_importance(t_rep, **overrides),
            "RAW": model.risk_achievement_worth(t_rep, **overrides),
            "RRW": model.risk_reduction_worth(t_rep, **overrides),
            "Improvement": model.improvement_potential(t_rep, **overrides),
        }
    blocks = [n for n in LABELS if n not in K]  # voting gates aren't blocks
    width = max([len(LABELS[n][:28]) for n in blocks] + [5])
    print(f"\\nImportance at t = {t_rep:,.6g}{unit}")
    print("  " + "Block".ljust(width) + "".join(
        f"{name:>15}" for name in measures))
    importance = {name: {} for name in measures}
    for node in blocks:
        row = "  " + LABELS[node][:28].ljust(width)
        for name, values in measures.items():
            value = float(np.atleast_1d(values[node])[0])
            importance[name][node] = value
            row += f"{value:>15.4g}"
        print(row)

    results = {
        "unit": UNIT,
        "t_max": t_max,
        "reliability": reliability,
        "mttf": mttf,
        "b10": b10,
        "b50": b50,
        "importance_time": t_rep,
        "importance": importance,
        "curve": {"t": times.tolist(), "sf": system_sf.tolist()},
    }
    save_results(results)

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("(Install matplotlib to plot the reliability curve.)")
    else:
        fig, ax = plt.subplots()
        ax.plot(times, system_sf)
        ax.set_xlabel(f"Time ({UNIT})" if UNIT else "Time")
        ax.set_ylabel("System reliability R(t)")
        ax.set_ylim(0.0, 1.02)
        ax.grid(True, alpha=0.3)
        show_or_save(fig, plt)
    return results


if __name__ == "__main__":
    main()
'''


# ---------------------------------------------------------------------------
# Repairable (availability)
# ---------------------------------------------------------------------------
def _scheduled_life(script: _Script, data: dict, label: str, var: str) -> tuple[str, Optional[str]]:
    """``(life, schedule)`` variables for a repairable block on a covariate schedule (#372): the
    fitted regression model rebuilt from its parameters (``surv.from_dict``) and the schedule as
    the app lowers it (:func:`rbd_tvc.repairable_schedule`), so the script simulates what Reliafy
    does. A placeholder when the fit can't be read here."""
    from backend.services import rbd_tvc
    from backend.services.python_export import literal

    life_var = script.names.make(f"{var}_life")
    try:
        got = rbd_tvc.repairable_schedule(data, "component", label, script.resolve_model)
    except rbd_analysis.AnalysisError as exc:
        return script.missing(life_var, str(exc), label), None
    if got is None:
        return script.missing(life_var, (
            f"Block '{label}' uses a fitted covariate model on a schedule, which couldn't be read for this "
            "script. Fit it with SurPyval and give it with its StepSchedule as the component's "
            "'covariates'."), label), None
    model, schedule, notes = got
    try:
        saved = json.loads(model.to_json())
    except Exception:  # noqa: BLE001 - a model surpyval can't write
        return script.missing(life_var, (
            f"Block '{label}': its fitted covariate model can't be written out here. Fit it with SurPyval and "
            "give it with its StepSchedule as the component's 'covariates'."), label), None
    script.uses_surv = True
    L = script.lines
    paths = "; ".join(f"{n} = {rbd_tvc.describe(sp)}" for n, sp in (rbd_tvc.of_node(data) or {}).items())
    script.comment(f"{label}: life from a covariate model fitted in Reliafy (its parameters below), under a "
                   f"schedule on the diagram's clock - {paths}. A repaired or replaced unit carries on under the "
                   "load in force at that time (repairs reset its age, never the schedule).")
    for note in notes:
        script.comment(note)
    L.append(f"{life_var} = surv.from_dict(")
    L += ["    " + line for line in _wrapped(saved, "    ", 4)]
    L.append(")")
    sched_var = script.names.make(f"{var}_schedule")
    def edge(e: float) -> str:
        return repr(float(e)) if np.isfinite(e) else ("-np.inf" if e < 0 else "np.inf")

    edges = [edge(e) for e in np.asarray(schedule.edges, dtype=float)]
    rows = np.asarray(schedule.Z, dtype=float).tolist()
    L.append(f"{sched_var} = surv.StepSchedule(")
    L.append("    [")
    line = "       "
    for e in edges:
        if len(line) + len(e) + 2 > 79:
            L.append(line.rstrip())
            line = "       "
        line += f" {e},"
    L.append(line.rstrip())
    L.append("    ],")
    L += ["    " + ln for ln in _wrapped(rows, "    ", 4, 1)]
    L[-1] += ","
    L.append(f"    period={literal(None if schedule.period is None else float(schedule.period))},")
    L.append(")")
    return life_var, sched_var


def _repairable_body(script: _Script, graph) -> str:
    from backend.services import rbd_export_costs, rbd_maintenance

    L = script.lines
    L.append("# " + "-" * 75)
    L.append("# Blocks: each component fails by its non-repairable model and")
    L.append("# is restored by its repair-time model (a NonRepairable")
    L.append("# component in RePyability).")
    L.append("# " + "-" * 75)
    script.imports.update({"NodeState", "NonRepairable", "RepairableRBD"})
    nodes = graph.get("nodes") or []
    node_ids = {n.get("id") for n in nodes}
    edges = [
        (e["source"], e["target"])
        for e in graph.get("edges") or []
        if e.get("source") and e.get("target")
    ]
    comps: list[tuple[Any, str, str]] = []
    k: dict[Any, int] = {}
    working, broken = [], []
    for node in nodes:
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        nid = node.get("id")
        data = node.get("data") or {}
        label = _one_line(data.get("label") or nid)
        state = data.get("state")
        if state == "working":
            working.append(nid)
        elif state == "failed":
            broken.append(nid)
        pinned = state in ("working", "failed")
        if ntype == "knode":
            k[nid] = max(int(data.get("n") or 1), 1)
            if state == "failed":
                # A vote point pinned failed: a stand-in held broken.
                script.uses_stand_in = True
                comps.append((nid, "pinned_stand_in()", label))
                continue
            # A junction (RePyability 0.12): it never fails, is folded out of
            # every analysis, and can't be pinned.
            if state == "working":
                working.remove(nid)
            script.imports.add("PerfectReliability")
            comps.append((nid, "PerfectReliability", label))
            continue
        var = script.names.make(label)
        L.append("")
        if rbd_repeats.repeat_of(node) is not None:
            # As in Reliafy: availability analysis can't honour a repeated
            # block, so the script stops here rather than approximate it.
            script.missing(var, rbd_repeats.repairable_message(
                nodes, {nid: rbd_repeats.repeat_of(node)}), label)
            comps.append((nid, var, label))
            continue
        if ntype not in ("component", "standby"):
            script.missing(var, (
                f"Block '{label}' is a '{ntype}' block, which Reliafy doesn't "
                "support in repairable (availability) diagrams - use "
                "component and standby blocks (each with a non-repairable model and a "
                "repair time) and k-of-n gates."
            ), label)
            comps.append((nid, var, label))
            continue
        if pinned and not (data.get("model") and (data.get("repair") or data.get("instant_repair"))):
            script.uses_stand_in = True
            script.comment(
                f"{label}: pinned {state} in Reliafy with no life/repair "
                "model - the override fixes its state, so a never-failing "
                "stand-in is used."
            )
            L.append(f"{var} = pinned_stand_in()")
            comps.append((nid, var, label))
            continue
        schedule_var = None
        if (data.get("covariate_schedules") and ntype == "component"
                and (data.get("model") or {}).get("kind") == "regression"):
            # #372: the fitted regression model run under its covariate schedule on the diagram's clock.
            life, schedule_var = _scheduled_life(script, data, label, var)
        else:
            life = script.dist(data.get("model"), f"{label} (life)",
                               script.names.make(f"{var}_life"))
        repair_var = script.names.make(f"{var}_repair")
        if data.get("instant_repair"):
            repair = '"instant"'  # repaired in zero time: fails, never down
        elif not data.get("repair"):
            repair = script.missing(repair_var, (
                f"Block '{label}' has no repair-time distribution. Repairable "
                "diagrams need one on every component, e.g. "
                "surv.LogNormal.from_params([mu, sigma])."
            ), label)
        else:
            repair = script.dist(data.get("repair"), f"{label} (repair time)",
                                 repair_var)
        if ntype == "standby":
            # A duty unit plus spares, each repaired on its own (#156).
            rbd_export_costs.standby(script, nid, data, label, var, life, repair)
            comps.append((nid, var, label))
            continue
        if schedule_var is not None:
            if rbd_maintenance.has_extras(data):
                rbd_export_costs.component(script, data, label, var, life, repair)
                L.append(f'{var}["covariates"] = {schedule_var}')
            else:
                L.append(f"{var} = {{")
                L.append(f'    "reliability": {life},')
                L.append(f'    "repairability": {repair},')
                L.append(f'    "covariates": {schedule_var},')
                L.append("}")
            comps.append((nid, var, label))
            continue
        if rbd_maintenance.has_extras(data) or (data.get("model") or {}).get("kind") == "repairable":
            # Costs, instant repair, maintenance (#99/#100), a repairable model and its
            # replacement rule (#367): a component spec.
            rbd_export_costs.component(script, data, label, var, life, repair)
            comps.append((nid, var, label))
            continue
        line = f"{var} = NonRepairable({life}, {repair})"
        if len(line) > 79:
            line = f"{var} = NonRepairable(\n    {life},\n    {repair},\n)"
        L.append(line)
        comps.append((nid, var, label))

    horizon = rbd_analysis._availability_horizon(graph)

    out = list(L)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The diagram")
    out.append("# " + "-" * 75)
    out += _edges_lines(edges)
    out.append("")
    out.append("# Each block's repairable component.")
    out.append("COMPONENTS = {")
    for nid, expr, label in comps:
        out.append(f"    {_lit(nid)}: {expr},")
    out.append("}")
    out.append("")
    out.append("# k-out-of-n voting gates: how many incoming branches must work.")
    out.append("K = {" + ", ".join(f"{_lit(n)}: {v}" for n, v in k.items()) + "}")
    out.append("")
    out.append("LABELS = {")
    for nid, _, label in comps:
        out.append(f"    {_lit(nid)}: {_lit(label)},")
    out.append("}")
    out.append("")
    out += _pins({"working": working, "broken": broken})
    out.append("")
    groups = rbd_export_costs.diagram_lines(graph)
    if groups:
        out += groups
        out.append("")
    ccf = _repairable_ccf(graph, {nid for nid, _, _ in comps})
    io = []
    if "input" in node_ids:
        io.append("input_node='input'")
    if "output" in node_ids:
        io.append("output_node='output'")
    io += rbd_export_costs.rbd_kwargs(graph)
    io += _capacity_lines(graph, out)
    if ccf:
        # Common-cause groups (#226): followed over time, in every figure, or
        # left out of every figure where RePyability refuses them (main()).
        script.imports.update(_ccf_imports(ccf))
        out.append("# Common-cause groups (beta factor): each splits its members' failure rate")
        out.append("# between their own causes and a shared one that fails them together. As in")
        out.append("# Reliafy they are in every figure, or - where RePyability refuses them (a")
        out.append("# member whose life isn't exponential, limited repair crews, ...) - in none,")
        out.append("# and main() says why (see common_cause_refusal).")
        out.append("CCF_GROUPS = [")
        for members, beta, basis in ccf:
            out.append(f"    CCFGroup(members={members!r}, model={_beta_factor(beta, basis)}),")
        out.append("]")
        out.append("")
        out.append("")
        out.append("def build_rbd(ccf_groups=None):")
        out.append('    """The diagram, with these common-cause groups (None: without any)."""')
        out.append("    return RepairableRBD(\n        EDGES,\n        COMPONENTS,\n        k=K,\n"
                   + "".join(f"        {a},\n" for a in io) + "        ccf_groups=ccf_groups,\n    )")
        out.append("")
        out.append("")
        out.append("rbd = build_rbd(CCF_GROUPS)")
    else:
        out.append("rbd = RepairableRBD(\n    EDGES,\n    COMPONENTS,\n    k=K,\n"
                   + "".join(f"    {a},\n" for a in io) + ")")
    if graph.get("safety_function"):
        out.append("")
        out += rbd_export_costs.safety_constants(graph, "build_rbd(CCF_GROUPS)" if ccf else None)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The calculation")
    out.append("# " + "-" * 75)
    out.append(f"UNIT = {_lit(script.unit)}")
    out.append(f"UNIT_TEXT = {_lit(unit_in_text(script.unit))}  # the unit in sentences")
    out.append("# Reliafy's default simulation length: 10x the largest "
               "parameter in the")
    out.append("# diagram, long enough to reach steady state.")
    out.append(f"T_SIMULATION = {_num(horizon)}")
    out.append("# Reliafy runs the simulation to a precision target: antithetic "
               "pairs of")
    out.append("# histories, in batches of BATCH, until the confidence interval "
               "of the")
    out.append("# window's mean availability is within the tolerance (see "
               "availability_tolerance)")
    out.append("# or MAX_SIMS have run (Reliafy's limit comes from a time "
               "budget).")
    out.append(f"STOP_CONFIDENCE = {rbd_analysis._AVAIL_STOP_CONFIDENCE!r}  # the precision target's level")
    out.append(f"CONFIDENCE = {rbd_analysis._AVAIL_CONFIDENCE!r}  # the interval shown, as Reliafy's results")
    out.append(f"BATCH = {rbd_analysis._AVAIL_BATCH}")
    out.append(f"REL_TOLERANCE = {rbd_analysis._AVAIL_REL_TOLERANCE!r}")
    out.append(f"MAX_TOLERANCE = {rbd_analysis._AVAIL_MAX_TOLERANCE!r}")
    out.append(f"MIN_TOLERANCE = {rbd_analysis._AVAIL_MIN_TOLERANCE!r}")
    out.append('MAX_SIMS = int(os.environ.get("RELIAFY_MAX_SIMS", '
               f'"{rbd_analysis._AVAIL_SIMS}"))')
    out.append("# Set RELIAFY_N_SIMS to run exactly that many histories instead.")
    out.append('N_SIMS = int(os.environ.get("RELIAFY_N_SIMS") or 0)')
    out.append("")
    out.append("# The exact figures over time (no simulation) cover WINDOW, on "
               "Reliafy's grid:")
    out.append("# EXACT_POINTS evenly spaced times plus EXACT_EARLY_POINTS "
               "log-spaced ones near")
    out.append("# the start.")
    out.append("WINDOW = T_SIMULATION")
    out.append(f"EXACT_POINTS = {rbd_analysis.EXACT_POINTS}")
    out.append(f"EXACT_EARLY_POINTS = {rbd_analysis.EXACT_EARLY_POINTS}")
    out.append("# The simulated window's mean availability (and cost) is "
               "reported exactly, as")
    out.append("# in Reliafy, for a diagram of up to EXACT_WINDOW_MEAN_MAX_BLOCKS "
               "blocks; above it")
    out.append("# Reliafy reports the simulated mean, and so does this script "
               "(see window_mean).")
    out.append(f"N_BLOCKS = {rbd_analysis.count_blocks(graph)}  "
               "# components and standby groups, as Reliafy counts them")
    out.append(f"EXACT_WINDOW_MEAN_MAX_BLOCKS = {rbd_analysis.EXACT_WINDOW_MEAN_MAX_BLOCKS}")
    out.append("# Start them from the blocks' current states instead of new, "
               "as Reliafy's")
    out.append('# "As of now": by block id, {"down": True, "since": <time into '
               'the repair>}')
    out.append('# or {"age": <time since new>}; blocks left out are new. '
               'For example')
    first = next((nid for nid, _, _ in comps if nid not in k and nid not in working and nid not in broken),
                 None)
    if first is not None:
        out.append(f'# STATE = {{{_lit(first)}: {{"down": True, "since": 2.0}}}}')
    out.append("# (As of now, Reliafy sizes its default window to the blocks' remaining")
    out.append("# life; set WINDOW to the window the app shows to match it exactly.)")
    out.append("STATE = {}")
    starts = _start_chances(graph)
    if starts:
        out.append("# Each block's chance of starting when the window starts with a demand, as")
        out.append("# Reliafy counts it: once, at the start of the window. A block that fails to")
        out.append("# start goes straight into repair; after any repair it is taken to start. A")
        out.append("# block down in STATE is in repair, so its chance doesn't apply. The window")
        out.append("# figures and the simulation are mixed over the start states (start_outcomes,")
        out.append("# StartChanceMix); the long-run figures don't depend on the start.")
        out.append("START_CHANCE = {" + ", ".join(f"{_lit(n)}: {p!r}" for n, p in starts.items()) + "}")
    if rbd_export_costs.uses_extras(graph):
        out += rbd_export_costs.pilot_constant() + rbd_export_costs.constants(graph)
    out.append("")
    out.append("")
    main = rbd_export_costs.main_source(_REPAIRABLE_MAIN, graph).strip("\n")
    if ccf:
        assert main.count(_MAIN_START) == 1 and main.count(_MAIN_RESULTS) == 1
        main = main.replace(_MAIN_START, _MAIN_START_CCF).replace(_MAIN_RESULTS, _MAIN_RESULTS_CCF)
    # As of now (#220, #221): the next failure's code, as the app runs it.
    helpers = (rbd_next_failure.export_source() + "\n\n" + _NEXT_FAILURE_REPORT.strip("\n") + "\n\n\n"
               + rbd_sensitivity.export_source() + "\n\n")
    if ccf:
        # Common cause in every figure or none, as the app decides (#226).
        helpers += "\n" + rbd_ccf.export_source() + "\n\n"
    if starts:
        # A block's start chance, mixed over the start states as the app does.
        helpers += "\n" + rbd_start_chance.export_source() + "\n\n" + _START_HELPER.strip("\n") + "\n\n\n"
        assert main.count(_MAIN_OVERRIDES) == 1
        main = main.replace(_MAIN_OVERRIDES, _MAIN_START_CHANCE + _MAIN_OVERRIDES, 1)
        if not ccf:
            main = main.replace("\ndef main():\n", "\ndef main():\n    global rbd\n", 1)
    out.append(main.replace("\ndef main():", "\n" + helpers + "\ndef main():", 1))
    return "\n".join(out)


_NEXT_FAILURE_REPORT = '''
def report_next_failure(overrides):
    """The time to the next system failure from STATE (simulated, as in
    Reliafy): its mean, the mean residual life (a lower bound while some
    histories haven't failed in the window), percentiles and causes."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    runs, antithetic, window, _, _ = next_failure_simulation(
        rbd, T_SIMULATION, {**overrides, "state": node_states()})
    times, causes, up_now = first_failures(runs)
    out = next_failure_summary(times, causes, up_now, window, antithetic, LABELS)
    bound = "at least " if out["mean_is_lower_bound"] else ""
    print(f"\\nNext system failure from now ({out['n_simulations']} histories over "
          f"{window:,.6g}{unit}):")
    if out["down_now"] > 0:
        print(f"  the system is down now in {out['down_now']:.0%} of them: "
              "their next failure is after it is restored")
    print(f"  mean time to it (mean residual life): {bound}{out['mean'] or 0:,.6g}{unit} "
          f"({out['confidence']:.0%} CI {out['mean_lower'] or 0:,.6g} to {out['mean_upper'] or 0:,.6g})")
    for key, value in out["percentiles"].items():
        print(f"  {key}: " + (f"{value:,.6g}{unit}" if value is not None else "after the window"))
    for row in out["causes"]:
        print(f"  caused by {row['label']}: {row['share']:.1%}")
    return {"from": "now", "method": "simulated", **out}
'''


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


def _start_chances(graph: dict) -> dict:
    """``{block id: chance it starts}`` for the blocks whose start chance counts (not pinned)."""
    try:
        return {b["id"]: b["chance"] for b in rbd_start_chance.blocks(graph) if not b["pinned"]}
    except rbd_start_chance.StartChanceError:
        return {}


_MAIN_OVERRIDES = '''    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
'''
_MAIN_START_CHANCE = '''    # Blocks that may not start at the window's start (START_CHANCE), as in Reliafy.
    rbd = with_start_chances(rbd)
'''
_START_HELPER = '''
def with_start_chances(plain):
    """The diagram with START_CHANCE: its window figures and simulation mixed
    over the start states (the blocks down in STATE are in repair, so theirs
    don't apply). The diagram itself when no chance counts."""
    chances = {node: p for node, p in START_CHANCE.items() if not STATE.get(node, {}).get("down")}
    outcomes = start_outcomes(chances)
    if len(outcomes) == 1 and not outcomes[0][1]:
        return plain
    print("Start chances, counted once at the start of the window: "
          + ", ".join(f"{LABELS.get(node, node)} {p:.4%}" for node, p in chances.items()))
    return StartChanceMix(plain, [
        (weight, {node: NodeState(alive=False, down_for=0.0) for node in failed})
        for weight, failed in outcomes
    ])
'''


# main() with common-cause groups (#226): in every figure, or in none.
_MAIN_START = '''
def main():
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
'''
_MAIN_START_CCF = '''
def main():
    global rbd
    # Common cause in every figure or in none, as in Reliafy: where
    # RePyability's chains or its simulation refuse a group (from STATE, with
    # the pins), the diagram is analysed without its groups, and says why.
    left_out = common_cause_refusal(rbd, WORKING_NODES, BROKEN_NODES, node_states())
    if left_out:
        print(f"Common-cause groups left out of every figure: {left_out}")
        rbd = build_rbd()
    common_cause = {"groups": len(CCF_GROUPS), "included": not left_out, "reason": left_out}
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
'''
_MAIN_RESULTS = '''        "exact": exact,
    }
'''
_MAIN_RESULTS_CCF = '''        "exact": exact,
        "common_cause": common_cause,
    }
'''


def _repairable_ccf(graph: dict, nodes: set) -> list:
    """``(members, beta, basis)`` of the common-cause groups Reliafy builds
    for a repairable diagram (as :func:`rbd_analysis._ccf_groups`; the basis
    doesn't change RePyability's chains)."""
    out = []
    for g in graph.get("ccf_groups") or []:
        members = list(dict.fromkeys(m for m in g.get("members") or [] if m in nodes))
        from backend.services import rbd_ccf_models

        beta = rbd_analysis._group_beta(g)
        if len(members) >= 2 and ((beta is not None and 0.0 < beta < 1.0) or rbd_ccf_models.is_shocks(g)):
            out.append((members, rbd_ccf_models.model_fields(g), rbd_analysis.ccf_basis(g, repairable=True)))
    return out


_REPAIRABLE_MAIN = '''
def show_or_save(fig, plt):
    """Save the plot beside this script; open a window only in an interactive
    run, so a run from a scheduler or a pipeline never waits on one."""
    png = os.path.splitext(os.path.abspath(__file__))[0] + ".png"
    fig.savefig(png, dpi=150, bbox_inches="tight")
    print(f"Plot saved to {png}")
    if sys.stdout.isatty() and plt.get_backend().lower() != "agg":
        plt.show()


def save_results(results):
    """Write the numbers to $RELIAFY_RESULTS_JSON, when it is set."""
    path = os.environ.get("RELIAFY_RESULTS_JSON")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)


def availability_tolerance(unavailability):
    """The precision target for the window's mean availability, as in
    Reliafy: REL_TOLERANCE of the unavailability (of the availability, for a
    system that is mostly down), never looser than MAX_TOLERANCE."""
    if not np.isfinite(unavailability):
        return MAX_TOLERANCE
    scale = min(max(unavailability, 0.0), max(1.0 - unavailability, 0.0))
    return float(min(max(REL_TOLERANCE * scale, MIN_TOLERANCE), MAX_TOLERANCE))


def simulate(availability, tolerance, overrides):
    """The seeded availability simulation, in antithetic pairs: N_SIMS
    histories when set, else run to the tolerance."""
    # A plain simulation, as in Reliafy: RePyability's default intervals
    # are the exact mean's, with no error, so a run to the tolerance would
    # stop after one batch.
    # From the blocks' states now when STATE is set, as Reliafy's As of now.
    run = dict(t_simulation=T_SIMULATION, method="c", seed=1, antithetic=True,
               control_variate=False, conditional=False, state=node_states())
    if N_SIMS:
        return rbd.availability(mc_samples=N_SIMS + N_SIMS % 2, **run, **overrides)
    max_n = max(2, MAX_SIMS - MAX_SIMS % 2)
    batch = min(BATCH, max_n)
    sim = rbd.availability(mc_samples=batch, tolerance=tolerance, confidence=STOP_CONFIDENCE,
                           max_samples=max_n, **run, **overrides)
    # One batch that saw no system downtime has a zero-width interval: for a
    # system that does go down, that's a lack of evidence, not precision.
    if availability < 1.0 and not sim.system_downtime > 0 and sim.n_simulations < max_n:
        sim = rbd.availability(mc_samples=max_n, **run, **overrides)
    return sim


def node_states():
    """STATE as RePyability NodeStates (None: every block new)."""
    return {
        node: (NodeState(alive=False, down_for=float(s.get("since") or 0.0))
               if s.get("down") else NodeState(age=float(s.get("age") or 0.0)))
        for node, s in STATE.items()
    } or None


def window_mean(overrides, name):
    """``(value, basis)``: the simulated window's expected availability
    (``"mission_availability"``) or cost (``"expected_cost"``), exact where
    RePyability works it out (basis "exact" or "numerical"), as Reliafy
    reports it beside the simulation's interval; ``(None, "simulation")``
    otherwise."""
    if N_BLOCKS > EXACT_WINDOW_MEAN_MAX_BLOCKS:
        # Above EXACT_WINDOW_MEAN_MAX_BLOCKS blocks Reliafy doesn't compute
        # the window's exact mean with every run (it takes too long), so it
        # reports the simulated mean: this script does too, to match it.
        return None, "simulation"
    route = rbd.analysis_routes()[name].route
    if route not in ("exact", "numerical"):
        return None, "simulation"
    with np.errstate(all="ignore"):
        if name == "expected_cost":
            return float(rbd.expected_cost(T_SIMULATION, state=node_states(), **overrides).mean), route
        value = float(rbd.mission_availability(T_SIMULATION, state=node_states(), **overrides))
    return min(1.0, max(0.0, value)), route


def exact_over_window(overrides):
    """The availability over WINDOW, computed exactly with no simulation, as
    Reliafy's free figures: A(t) on the app's grid, the mission availability,
    and the expected system failures, outages, downtime and cost. None when
    RePyability's analysis_routes() has no exact route for this diagram."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    routes = rbd.analysis_routes()
    for name in ("point_availability", "expected_events"):
        if routes[name].route not in ("exact", "numerical"):
            print(f"\\nNo exact availability over time ({routes[name].route}): "
                  f"{routes[name].reason}")
            return None
    state = node_states()
    times = np.unique(np.concatenate([
        np.linspace(0.0, WINDOW, EXACT_POINTS),
        np.geomspace(WINDOW * 1e-4, WINDOW * 0.05, EXACT_EARLY_POINTS),
    ]))
    try:
        with np.errstate(all="ignore"):
            curve = rbd.point_availability(times, state=state, **overrides)
            events = rbd.expected_events(WINDOW, state=state, **overrides)
            cost = None
            if rbd.has_costs and routes["expected_cost"].route in ("exact", "numerical"):
                cost = rbd.expected_cost(WINDOW, state=state, **overrides)
    except NotImplementedError as exc:
        print(f"\\nNo exact availability over time: {exc}")
        return None
    mission = 1.0 - events.system_downtime / WINDOW
    outages = events.system_failures + events.system_planned_outages
    start = "now" if state else "new"
    print(f"\\nExact over {WINDOW:,.6g}{unit} from {start} "
          f"({routes['point_availability'].route}, no simulation):")
    print(f"  mission availability: {mission:.6f}")
    print(f"  availability at the end: {curve[-1]:.6f} (lowest {curve.min():.6f})")
    print(f"  expected system failures: {events.system_failures:,.6g}")
    print(f"  expected outages (failures + planned): {outages:,.6g}")
    print(f"  expected downtime: {events.system_downtime:,.6g}{unit}")
    if cost is not None:
        print(f"  expected running cost: {cost.mean:,.6g}")
    return {
        "from": start,
        "window": WINDOW,
        "times": times.tolist(),
        "availability": np.asarray(curve, dtype=float).tolist(),
        "mission_availability": mission,
        "expected_failures": events.system_failures,
        "planned_outages": events.system_planned_outages,
        "expected_outages": outages,
        "downtime": events.system_downtime,
        "cost": None if cost is None else float(cost.mean),
    }


def no_stoppage_over_window(overrides):
    """The chance of no system failure (no stoppage) over WINDOW, from new or
    from STATE, with no simulation, as Reliafy's free figure: RePyability's
    first_failure_sf, exact for a series structure (any lives) or for
    exponential lives and repairs. None, with the reason, where only the
    simulation gives it."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    start = "now" if node_states() else "new"
    if overrides["working_nodes"] or overrides["broken_nodes"]:
        print("No exact chance of no stoppage: blocks are pinned working or failed.")
        return None
    route = rbd.analysis_routes()["first_failure_sf"]
    if route.route not in ("exact", "numerical"):
        print(f"No exact chance of no stoppage ({route.route}): {route.reason}")
        return None
    try:
        with np.errstate(all="ignore"):
            value = float(np.asarray(rbd.first_failure_sf(WINDOW, state=node_states())).reshape(-1)[0])
    except NotImplementedError as exc:
        print(f"No exact chance of no stoppage: {exc}")
        return None
    value = min(1.0, max(0.0, value))
    print(f"Chance of no stoppage over {WINDOW:,.6g}{unit} from {start} ({route.route}): {value:.6f}")
    # The calculator's Reliability view: the mean time to the first system failure, exact on the same route.
    with np.errstate(all="ignore"):
        mean = float(rbd.mean_time_to_first_failure(state=node_states()))
    print(f"Mean time to the first system failure from {start} ({route.route}): {mean:,.6g}{unit}")
    return {"from": start, "window": WINDOW, "value": value, "method": route.route,
            "mean_time_to_first_failure": mean}


def main():
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    blocks = [n for n in LABELS if n not in K]  # voting gates aren't blocks

    # Exact long-run figures (independent blocks; Birnbaum/Vesely formula).
    with np.errstate(all="ignore"):
        availability = float(rbd.mean_availability(**overrides))
        mean_up = float(rbd.mean_up_time(**overrides))
        mean_down = float(rbd.mean_down_time(**overrides))
        frequency = float(rbd.system_failure_frequency(**overrides))
        birnbaum = rbd.birnbaum_importance(**overrides)
    print(f"Steady-state availability: {availability:.6f}")
    print(f"Unavailability: {1.0 - availability:.3e}")
    print(f"Mean up time: {mean_up:,.6g}{unit}")
    print(f"Mean down time: {mean_down:,.6g}{unit}")
    print(f"Failure frequency: {frequency:.6g} per unit time"
          + (f" ({UNIT})" if UNIT else ""))

    # Exact availability over the window, no simulation (as in Reliafy).
    exact = exact_over_window(overrides)

    # Monte-Carlo availability over time, seeded exactly as in Reliafy.
    tolerance = availability_tolerance(1.0 - availability)
    if N_SIMS:
        print(f"\\nSimulating {N_SIMS} histories of {T_SIMULATION:,.6g}{unit}...")
    else:
        print(f"\\nSimulating histories of {T_SIMULATION:,.6g}{unit} until the "
              f"window's mean availability is known to +/-{tolerance:.3g}...")
    sim = simulate(availability, tolerance, overrides)
    window = sim.mean_availability_interval(CONFIDENCE)
    print(f"  window mean availability: {window.estimate:.6f} "
          f"({CONFIDENCE:.0%} CI {window.lower:.6f} to {window.upper:.6f}, "
          f"{sim.n_simulations} histories)")
    # The window's mean, exact where RePyability works it out (as in
    # Reliafy); the interval above stays the simulation's.
    window_exact, window_basis = window_mean(overrides, "mission_availability")
    if window_exact is not None:
        print(f"  window mean availability ({window_basis}): {window_exact:.6f}")
    elif N_BLOCKS > EXACT_WINDOW_MEAN_MAX_BLOCKS:
        print(f"  (the simulated mean stands, as in Reliafy: {N_BLOCKS} blocks is more "
              f"than the {EXACT_WINDOW_MEAN_MAX_BLOCKS} its exact window mean is computed for)")
    print(f"  simulated mean up time: {sim.mean_up_time:,.6g}{unit}")
    print(f"  simulated mean down time: {sim.mean_down_time:,.6g}{unit}")
    print(f"  simulated failure frequency: {sim.failure_frequency:.6g}")

    node_availability = rbd.node_availability()
    # Share of system downtime, as on Reliafy's Block importance table: the
    # failure-oriented criticality, Birnbaum x block unavailability / system
    # unavailability, exact at the long-run availabilities (pinned blocks count
    # as always up or always down). The simulated split of summed block
    # downtime is a different measure, so it is kept apart and named as such.
    unavailability = 1.0 - availability
    block_downtime = {n: sim.node_downtime.get(n, 0.0) for n in blocks}
    total_block_downtime = sum(block_downtime.values()) or 1.0
    width = max([len(LABELS[n][:28]) for n in blocks] + [5])
    print("\\n  " + "Block".ljust(width) + f"{'Availability':>15}"
          f"{'Birnbaum':>12}{'Share of system downtime':>26}")
    per_block = {}
    for node in blocks:
        if node in WORKING_NODES:
            a_i = 1.0
        elif node in BROKEN_NODES:
            a_i = 0.0
        else:
            a_i = float(node_availability[node])
        b = float(birnbaum[node])
        share = b * (1.0 - a_i) / unavailability if unavailability > 0 and np.isfinite(b) else None
        per_block[node] = {
            "availability": node_availability[node],
            "birnbaum": b,
            "share_of_system_downtime": share,
            "simulated_share_of_block_downtime": block_downtime[node] / total_block_downtime,
        }
        shown = f"{share:>26.1%}" if share is not None else f"{'-':>26}"
        print("  " + LABELS[node][:28].ljust(width)
              + f"{node_availability[node]:>15.6f}"
              + f"{b:>12.4g}" + shown)
    print("  (Share of system downtime: Birnbaum x block unavailability / system "
          "unavailability, exact, long run.)")

    results = {
        "unit": UNIT,
        "steady_state_availability": availability,
        "mean_up_time": mean_up,
        "mean_down_time": mean_down,
        "failure_frequency": frequency,
        "t_simulation": T_SIMULATION,
        "n_simulations": int(sim.n_simulations),
        "precision": {
            "window_availability": window.estimate if window_exact is None else window_exact,
            "window_availability_basis": window_basis,
            "simulated_window_availability": window.estimate,
            "lower": window.lower,
            "upper": window.upper,
            "standard_error": window.standard_error,
            "tolerance": tolerance,
        },
        "simulated": {
            "mean_up_time": sim.mean_up_time,
            "mean_down_time": sim.mean_down_time,
            "failure_frequency": sim.failure_frequency,
        },
        "blocks": per_block,
        "exact": exact,
    }
    # What to improve (#225): each lever moved a step the way that raises the
    # long-run availability, ranked as Reliafy's panel ranks it.
    results["what_to_improve"] = what_to_improve(rbd, overrides, LABELS, K, WHAT_TO_IMPROVE_STEP)
    # The chance of no stoppage over the window, exact where it can be (as in Reliafy).
    results["no_stoppage"] = no_stoppage_over_window(overrides)
    # As of now (STATE): the time to the next system failure from the blocks'
    # states, its mean (the mean residual life) and the blocks that cause it.
    if node_states():
        results["next_failure"] = report_next_failure(overrides)
    save_results(results)

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("(Install matplotlib to plot the availability curve.)")
    else:
        fig, ax = plt.subplots()
        ax.step(sim.timeline, sim.availability, where="post", label="simulated")
        if exact is not None:
            ax.plot(exact["times"], exact["availability"], label="exact A(t)")
        ax.axhline(availability, linestyle="--", label="steady state")
        ax.set_xlabel(f"Time ({UNIT})" if UNIT else "Time")
        ax.set_ylabel("System availability A(t)")
        ax.legend()
        ax.grid(True, alpha=0.3)
        show_or_save(fig, plt)
    return results


if __name__ == "__main__":
    main()
'''
