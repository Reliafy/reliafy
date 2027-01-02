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

The modules: ``versions`` (the pins and install commands a script names), ``text`` (names and
literals), ``models`` (a block's model as script text), ``script`` (``_Script``, the lines for each
kind of block), ``defaults`` (the app's default time axis), ``sections`` (header, imports, helpers,
connections), ``nonrepairable`` and ``repairable`` (the two bodies) and ``build`` (``to_python``).
The code a script carries is text: it has its own helpers and never imports this package.
"""

from backend.services.rbd.export.versions import (  # noqa: F401
    detect_versions, install_commands, run_command
)
from backend.services.rbd.export.text import (  # noqa: F401
    slugify, filename, _lit, _num, _one_line
)
from backend.services.rbd.export.models import (  # noqa: F401
    _effective_spec, bayes_recipe, bayes_fit, _Missing, _dist_expr
)
from backend.services.rbd.export.defaults import (  # noqa: F401
    _default_t_max, _seeded
)
from backend.services.rbd.export.build import (  # noqa: F401
    to_python
)
