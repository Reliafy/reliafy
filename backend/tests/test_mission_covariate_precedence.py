"""Which value a block takes in a mission phase (#1126).

ANL-J16: a block's own value in the RBD beat the phase's, though the phase's value is "set once for
the phase: every block it feeds takes it". A summer typed at 75 °C was ignored (77.4% where 73.1%
was right). ANA-CVR-13: once a diagram value named after the input's key matched the block, the
row took that name, and the phase's values (saved under the row's earlier name) were no longer
found: every phase ran at the diagram's value (71.3% where 65.1% was right).

The order is now: the block's own value in this phase, the phase's value, the block's own value in
the RBD, the diagram's value, the model's default.

Checked against the ALT seal model's own cumulative-exposure curve (surpyval ``sf_tvc`` on a step
schedule: 200 h at 343.15 K, then 300 h at 368.15 K, load 0.6), as test_rbd_named_missions does.
"""

import numpy as np
import pytest

from backend.services import covariate_binding as cb
from backend.services import rbd_missions as rm
from backend.tests.test_rbd_named_missions import ALT, IO, OWNERS, _node, db  # noqa: F401

PHASES = [{"name": "Cool", "duration": 200, "values": {"Temperature": 343.15}},
          {"name": "Hot", "duration": 300, "values": {"Temperature": 368.15}}]


def _seal(**data):
    return {"unit": "hours", "nodes": [*IO, _node("s", "Seal", {"kind": "bound", "binding": {
        "source": "alt", "ref": ALT, "fixed": {"load": 0.6}}}, **data)],
        "edges": [{"source": "input", "target": "s"}, {"source": "s", "target": "output"}]}


def _want(db):  # noqa: F811
    from surpyval import StepSchedule

    from backend.services import alt as alt_service

    live = alt_service.get_live_model(db, ALT, OWNERS)
    s = StepSchedule.from_changepoints([0.0, 200.0], np.array([[343.15, 0.6], [368.15, 0.6]]))
    return float(live.sf_tvc(np.array([500.0]), s)[0])


def test_the_phase_value_beats_the_blocks_own_value_in_the_rbd(db):  # noqa: F811
    want = _want(db)
    # The block's own 343.15 K in the RBD: before, both phases ran at it (the hot phase ignored).
    g = _seal(covariate_values={"temp_C": 343.15})
    out = rm.analyze(db, OWNERS, g, PHASES)
    assert out["reliability"] == pytest.approx(want, rel=1e-6)
    rows = rm.gather(g, lambda b: cb.inputs_of(b, db, OWNERS))["rows"]
    hot = rm.phase_rows(rows, PHASES[1])[0]["blocks"][0]
    assert hot["source"] == "phase" and hot["used"] == 368.15
    # A phase that sets nothing still falls back to the block's own.
    none = rm.phase_rows(rows, {"name": "Idle", "duration": 1})[0]["blocks"][0]
    assert none["source"] == "own" and none["used"] == 343.15
    # The block's own value in this phase still beats the phase's.
    over = {**PHASES[1], "block_values": {"s": {"temp_C": 343.15}}}
    assert rm.phase_rows(rows, over)[0]["blocks"][0]["source"] == "override"


def test_a_diagram_value_named_for_the_input_doesnt_hide_the_phases_values(db):  # noqa: F811
    want = _want(db)
    # The diagram's value is named temp_C (the input's key), so the row takes that name; the phases'
    # values were saved under "Temperature". Before, both phases ran at the diagram's 343.15 K.
    g = {**_seal(), "conditions": [{"name": "temp_C", "role": "environment", "unit": "K", "value": 343.15}]}
    rows = rm.gather(g, lambda b: cb.inputs_of(b, db, OWNERS))["rows"]
    assert rows[0]["name"] == "temp_C"
    assert rm.phase_rows(rows, PHASES[1])[0]["value"] == 368.15
    out = rm.analyze(db, OWNERS, g, PHASES)
    assert out["reliability"] == pytest.approx(want, rel=1e-6)


@pytest.mark.parametrize("state", [{"s": {"age": 600.0}},
                                   {"s": {"age": 600.0, "stress_so_far": {"temp_C": 368.15}}}])
def test_if_renewed_flies_the_renewed_block_through_the_phases_from_new(db, state):  # noqa: F811
    # The seal 600 h old. "If renewed" is the mission with it new: the same as the from-new mission,
    # 200 h cool then 300 h hot. Before, its phase steps stayed moved on by its age (and its stress
    # so far stayed in front), so the renewed seal ran the whole mission at the first phase's value.
    want = _want(db)
    out = rm.analyze(db, OWNERS, _seal(), PHASES, current_state=state)
    [row] = out["renewals"]
    assert row["id"] == "s" and row["reliability"] == pytest.approx(want, rel=1e-6)
    assert out["reliability"] < want  # the aged seal itself is worse off
