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


def test_what_is_kept_until_somebody_agrees_says_the_day_it_happened():
    """Every record or work action with a day that's today when it's left out, but those where left out means
    something else: a correction leaves the day as it was, and a new item has one only with a place."""
    from backend.maintenance.mcp_tools import write_actions

    dated = {f"{area}.{verb}" for area, (_, table, *_) in write_actions._areas().items()
             for verb, (_, optional, _) in table.items() if "on" in optional.split()}
    dated = {do for do in dated if wc.ACTIONS.get(do) in (wc.RECORD, wc.WORK)} - {"measurements.correct", "items.create"}
    assert dated == {do for do, name in wc.DAY_OF.items() if name == "on"}

    def said(do, **args):
        return wc.as_said({"do": do, "args": args}, "2027-01-03")["args"]

    assert said("work_orders.close", work_order_id="w") == {"work_order_id": "w", "on": "2027-01-03"}
    assert said("work_orders.close", work_order_id="w", on="2027-01-01")["on"] == "2027-01-01"
    assert "on" not in said("measurements.record", point_id="p", value=1, at="2027-01-02T09:00")
    assert said("app.close_work_order", work_order_id="w", body={"on": None})["body"] == {"on": "2027-01-03"}
    assert said("tasks.update", task_id="t", interval=2) == {"task_id": "t", "interval": 2}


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
