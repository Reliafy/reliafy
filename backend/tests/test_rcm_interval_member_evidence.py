"""The P-F calculator in a task's panel starts from the calculation saved with that task: in a
combination of tasks each member keeps its own evidence, so the starting inputs read the member's
(the decision's own evidence is empty there)."""

from types import SimpleNamespace

from backend.maintenance import rcm_decisions
from backend.services import rcm_intervals


def _mode():
    member = {"outcome": "on_condition", "task_id": "t25", "evidence": {"type": "strategy_analysis", "id": "a1"}}
    other = {"outcome": "on_condition", "task_id": "t50", "evidence": None}
    return {"decision": {"outcome": "on_condition", "evidence": None, "outcomes": [member, other]}}


def _fetch(kind, aid):
    assert (kind, aid) == ("strategy_analysis", "a1")
    return SimpleNamespace(name="Belt: check interval", kind="on_condition_interval",
                           inputs={"pf_interval": 120.0, "pf_unit": "flight hours", "detection_probability": 0.9})


def test_a_members_saved_calculation_is_where_its_task_starts():
    got = rcm_intervals.starting_inputs(_mode(), [], _fetch, task_id="t25")
    assert got["previous"]["kind"] == "on_condition_interval"
    assert got["previous"]["inputs"]["pf_unit"] == "flight hours"
    assert got["evidence"]["id"] == "a1"


def test_a_task_without_its_own_evidence_falls_back_to_the_decisions():
    got = rcm_intervals.starting_inputs(_mode(), [], _fetch, task_id="t50")
    assert "previous" not in got and got["evidence"] is None


def test_what_a_checks_interval_was_worked_out_from_is_read_with_its_decision():
    def fetch(kind, aid):
        doc = _fetch(kind, aid)
        return SimpleNamespace(**{**vars(doc), "id": aid, "results": {}, "inputs": doc.inputs | {"act_time": None}})

    decision = {"outcome": "on_condition", "interval": 60, "interval_unit": "hours", "evidence": {"type": "strategy_analysis", "id": "a1"}}
    assert rcm_decisions._resolve_decision_core(decision, fetch)["check_from"] == {"pf_interval": 120.0, "pf_unit": "flight hours"}
