"""The parts every script has: the header docstring, the imports, the helper classes and
functions a diagram needs, and the list of connections.
"""

from __future__ import annotations

import textwrap
from datetime import timezone

from backend.units import unit_in_text
from backend.services.rbd.export.versions import install_commands
from backend.services.rbd.export.text import _doc_text, _lit
from backend.services.rbd.export.script import _Script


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
            file_name, lfp=False, what=None, notes=None):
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
    for note in notes or []:
        lines += ["", *textwrap.wrap(_doc_text(note), 79)]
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
