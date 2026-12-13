"""Missions on an RBD: named phased missions over the one diagram (Derryn, 9 Nov 2026: "Missions
are RBDs, so they belong to positions").

A diagram can be flown, driven or run in more than one way: a survey drone has a corridor
inspection and a survey grid, each a mission through its own phases (take-off, transit, survey,
landing) over the same blocks. A mission is stored **on its RBD**, so the diagram stays the one
source of truth for the blocks a mission's phases switch off, the vote nodes they change, and the
covariates they set::

    graph["missions"] = [
      {"id": "a1b2c3d4", "name": "Corridor inspection",
       "phases": [{"name": "Take-off", "duration": 0.05, "votes": {"k1": 4},
                   "values": {"Air temperature": 35},            # set once for the phase
                   "block_values": {"m3": {"temp_C": 50}}},      # one block's own, over it
                  {"name": "Transit", "duration": 0.4, "not_needed": ["cam"]}]},
    ]

A mission can also have an RBD of its own (one RBD per mission, built from what's inside its
position): that diagram carries ``graph["mission_of"] = {"position_id": …}`` and its own mission
(``phases``, named by ``mission_name``) is the mission, kept even before it has phases. The
position finds it by that key; it isn't one of the position's models, so it never becomes the
model a parent's block takes. Deleting that mission deletes its RBD.

``graph["phases"]`` (the builder's "Phased mission…", #160) is the diagram's own mission and
stays where it is: it reads as one more mission (id ``mission``, named by ``mission_name`` or
"Mission"), so diagrams saved before missions keep working unchanged. A position has the
missions of the RBDs linked to it; nothing is inherited from a parent position.

Each phase's covariates reach the blocks whose covariates were left open at their positions
(:mod:`.covariate_binding`: NSWC-11, accelerated life and proportional-hazards models). For a
phase, its values are the diagram's Use and Environment values and its block values are each
block's own, so the usual order holds: fixed at the position, then the block's own (this phase's,
then the diagram's), then the phase's value, then the diagram's, then a default. A block whose
values differ between phases follows them along the mission's clock with its age carried on
(standard phased-mission analysis: the same parts age across the whole mission): an NSWC-11 rate
by the time spent at each rate, an accelerated life model by cumulative exposure, a
proportional-hazards model by its hazard at each phase's values (both SurPyval's step schedules).
A phase missing a value waits: the mission is worked out up to it and says which blocks need what.

The modules: ``shape`` (the stored list), ``setup`` (start, calendar, starting state),
``simple`` (a mission on one life model), ``wiring`` (notes on the diagram), ``store`` (save, find,
remove), ``results`` (the summary and what a result was worked out from), ``covariates`` (what
phases can set), ``schedules`` (a schedule within a phase, an aged block's stress so far),
``analysis`` (working a mission out) and ``views`` (the pane, the tree and the positions' lists).
"""

from backend.services.rbd.missions.shape import (  # noqa: F401
    _name, duration, LEGACY_ID, LEGACY_NAME, mission_of, MissionError
)
from backend.services.rbd.missions.setup import (  # noqa: F401
    clock_of, parse_setup, SETUP_KEY, setup_of, START_KEY, starting_state, with_what_ifs
)
from backend.services.rbd.missions.simple import (  # noqa: F401
    is_simple, simple_block, simple_bound, start_of
)
from backend.services.rbd.missions.wiring import (  # noqa: F401
    all_in_series, said_all_needed, series_warning
)
from backend.services.rbd.missions.store import (  # noqa: F401
    carry, find, keep_setup, missions_of, rbd_name_after, remove, save
)
from backend.services.rbd.missions.results import (  # noqa: F401
    result_record, summary
)
from backend.services.rbd.missions.covariates import (  # noqa: F401
    _inputs_cache, gather
)
from backend.services.rbd.missions.schedules import (  # noqa: F401
    split_past
)
from backend.services.rbd.missions.analysis import (  # noqa: F401
    analyze, bind, combine, counted_measures, needs_message
)
from backend.services.rbd.missions.views import (  # noqa: F401
    detail, mark_out_of_date, own_missions, position_missions
)
