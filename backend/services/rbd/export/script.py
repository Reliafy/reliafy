"""``_Script``: what one export collects as it writes each block (variable names, imports,
placeholders) and the lines that build each kind of block.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from backend.optional import noted
from backend.services import rbd_analysis, rbd_repeats
from backend import units
from backend.services.rbd.export.text import (_Names, _comment, _lit, _num, _one_line, _str_lines,
                                              _surpyval_attr)
from backend.services.rbd.export.models import (_Missing, _beta_factor, _ccf_imports, _dist_expr,
                                                _effective_spec, _wrapped, bayes_recipe)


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
            return self._standby(data, label, var, visited)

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

    def _standby(self, data, label, var, visited=frozenset()):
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
            if key not in made and (spec or {}).get("kind") == "subsystem":
                # A unit that is a whole saved diagram (duty/standby pump sets): its nested diagram.
                made[key] = self._subsystem({"rbd": spec.get("rbd") or {}}, where,
                                            self.names.make(f"{var}_unit{i + 1}"), visited)
            elif key not in made:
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
                noted("services.rbd.export.script._subsystem")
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
