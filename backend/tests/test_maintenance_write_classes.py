"""Every change to a maintenance workspace is classed (write_classes.py): the actions of the
maintenance tool, and the event types every way in ends as."""

from backend.maintenance import write_classes as wc
from backend.maintenance.service import PROJECTORS


def _write_actions() -> set[str]:
    from backend.maintenance import mcp_tools
    from backend.maintenance.mcp_tools import registry

    was_on = bool(mcp_tools.TOOL_NAMES)
    mcp_tools.register()
    reads = {k[len("maintenance_"):] for k in registry.READ_KEYS}
    actions = {name for name in registry.TOOL_TABLES["maintenance"][1] if name not in reads}
    if not was_on:
        mcp_tools.unregister()  # as it was found, for the tests that follow
    return actions


def test_every_write_action_is_classed():
    actions = _write_actions()
    assert len(actions) > 150  # the list is really read
    missing, gone = sorted(actions - set(wc.ACTIONS)), sorted(set(wc.ACTIONS) - actions)
    assert not missing, f"Say what each is in write_classes.ACTIONS: {missing}"
    assert not gone, f"No such action any more, take out of write_classes.ACTIONS: {gone}"


def test_every_event_type_is_classed():
    missing, gone = sorted(set(PROJECTORS) - set(wc.EVENTS)), sorted(set(wc.EVENTS) - set(PROJECTORS))
    assert not missing, f"Say what each is in write_classes.EVENTS: {missing}"
    assert not gone, f"No such event any more, take out of write_classes.EVENTS: {gone}"


def test_the_classes_are_the_ones_described():
    assert set(wc.ACTIONS.values()) <= set(wc.CLASSES) and set(wc.EVENTS.values()) <= set(wc.CLASSES)
    # What decides what's due is a plan change, whichever way it's made.
    for name in ("tasks.update", "tasks.retire", "packages.add_task", "failure_modes.decide", "positions.retire"):
        assert wc.ACTIONS[name] == wc.PLAN
    # Work carries on, and nobody's answer needs an approval of its own.
    assert wc.ACTIONS["work_orders.generate"] == wc.WORK and wc.EVENTS["approval.answered"] == wc.FREE


def test_a_devices_changes_sent_together_are_each_classed():
    event = {"type": "op.applied", "payload": {"events": [{"type": "reading.added", "payload": {}},
                                                          {"type": "task.updated", "payload": {}}]}}
    assert wc.class_of(event) == {wc.RECORD, wc.PLAN}
    assert wc.class_of({"type": "work_order.closed", "payload": {}}) == {wc.WORK}
