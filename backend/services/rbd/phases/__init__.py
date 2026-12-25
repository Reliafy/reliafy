"""Phased missions on a non-repairable diagram (#160).

A mission (take-off, cruise, landing) runs through phases in order, each with
its own duration and its own needs: a block that only matters in some phases,
or a vote node that needs more of its inputs in one phase than another. The
blocks are the same physical components throughout: one that fails in a phase
stays failed in the later ones, so the mission's reliability is not the
product of the phases'. RePyability's ``PhasedMission`` takes exactly this:
one ``NonRepairableRBD`` per phase over the same components, and works the
mission out exactly with a decision diagram over each component's life split
into one segment per phase (Esary and Ziehms), or by simulation where that
diagram would be too large.

A diagram holds its phases as::

    "phases": [
      {"name": "Take-off", "duration": 0.1,
       "not_needed": ["c3"],         # blocks this phase doesn't need
       "votes": {"k1": 2}},          # a vote node's required count in this phase
      {"name": "Cruise", "duration": 5,
       "values": {"Temperature": 15},          # Use / Environment values for the phase
       "block_values": {"c2": {"temp_C": 40}}} # one block's own, over the phase's
    ]

A diagram can hold more missions over the same blocks (``missions``: each with
an id, a name and phases like these; :mod:`.rbd_missions`); ``phases`` itself
is the diagram's own mission, as it always was.

Each phase's diagram is the drawn diagram with:

* every block in ``not_needed`` replaced by a perfectly reliable stand-in of
  its own (under a name of its own, so the block's real life still runs
  through the phase: a block that isn't needed now can still fail, and is
  then failed in a later phase that needs it). A repeated block's copies go
  with it;
* each vote node's required count taken from ``votes`` where given.

The mission is RePyability's ``PhasedMission.from_diagram`` (A18, 16 Nov 2026):
the drawn diagram once, and each phase a ``MissionPhase`` setting its blocks'
states, models and vote counts. A block can be on ``standby`` in a phase
(``"standby": ["c2"]``): idle until the phase's structure needs it (a block it
backs up has failed), then running to the phase's end. Idle, a cold spare
neither ages nor fails; ``dormancy`` (``{"c2": 0.1}``) makes it warm, ageing at
that fraction of the clock (RePyability's ``dormancy_factor``).
``start_probability`` (``{"c2": 0.95}``) is the chance it starts when called
on; one that fails to start has failed for the rest of the mission and the next
spare is tried. Spares may differ: each keeps its own model. A block whose
covariates change by phase can't also stand by (its life is already a function
of the mission's clock).

A block can run on a life model of the phase's own (``"models": {"c2":
{distribution_id, params}}``): it runs on that model through the phase, its age
carried in and out (RePyability's ``BlockSetting(model=...)``).

Exact where RePyability is: with no block on standby, the phases' decision
diagram (Esary and Ziehms); with blocks on standby, a Markov chain when every
block's life has a constant failure rate. Otherwise the take-overs can only be
simulated (``analysis_routes()`` says which): a seeded simulation, Pro like
every simulation (:func:`rbd_standby.simulation`). A mission too large for the
decision diagram is simulated as before.

A block can be ``guaranteed`` working in a phase (``"guaranteed": ["c4"]``):
it runs and ages there but can't fail in it (RePyability's ``"guaranteed"``
state), so its hazard over the phase is never spent; one already failed stays
failed. Each block is in one state per phase: working (the default), standby,
guaranteed or not needed.

Blocks pinned working or failed are perfectly reliable or failed throughout.
Covariates set per phase (``values``, ``block_values``) reach the blocks whose
covariates were left open at their positions (:mod:`.covariate_binding`): such
a block's life then follows its phases' values along the mission's clock, its
age carried from one phase into the next (:mod:`.rbd_missions`). What the
engine has no place for is refused in plain words rather than approximated:
common-cause groups (a phased mission doesn't model them) and a repairable
diagram.

The modules: ``notes`` (limits, simulation settings and the notes results carry), ``parse`` (the
stored phases), ``build`` (the ``PhasedMission`` from a diagram), ``extras`` (renewals, placeholders
and the weakest blocks beside a result), ``analysis`` (working the mission out) and ``script`` (the
section Download as Python adds).
"""

from backend.services.rbd.phases.notes import (  # noqa: F401
    AS_OF_NOW_NOTE, MISSION_PRO_MESSAGE, PhaseError
)
from backend.services.rbd.phases.parse import (  # noqa: F401
    _usage, apply_set, carry, has_phases, parse_phases, validation_warnings
)
from backend.services.rbd.phases.build import (  # noqa: F401
    _two_clock_on_clock, mission_graph, with_state
)
from backend.services.rbd.phases.extras import (  # noqa: F401
    placeholder_ids, placeholder_note
)
from backend.services.rbd.phases.analysis import (  # noqa: F401
    agent_summary, analyze_for_owner, analyze_phases
)
from backend.services.rbd.phases.script import (  # noqa: F401
    python_section
)
