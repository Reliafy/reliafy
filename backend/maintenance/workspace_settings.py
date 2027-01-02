"""Choices a workspace makes for all of Maintenance: whether it uses work orders.

The deployment's ``WORK_MANAGEMENT`` is the ceiling (core/errors.py ``work_management_on``): where
it's off no workspace has work orders; where it's on each may turn them off for itself. Off hides
work orders, visits and the to-do list, and nothing raises one; plans, schedules, forecasts and the
record of work done stay. Nothing is deleted: turned on again, the work orders there were are back
as they were left.

New event (older logs replay unchanged): ``workspace_settings.set {work_orders, on}``, one node per
workspace, replaced each time. A workspace with none uses work orders, as every workspace did
before. The choice is in the graph, so each workspace's own is read with it: nothing is kept
between requests, and the daily run reads each workspace's as it comes to it.
"""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid, WORK_MANAGEMENT_OFF, work_management_on

SETTINGS_ID = "workspace-settings"


def _settings_set(s, org: str, p: dict) -> None:
    s.put_node(org, SETTINGS_ID, "WorkspaceSettings", {"work_orders": bool(p.get("work_orders", True)),
                                                       "changed": p.get("on")})


PROJECTORS = {"workspace_settings.set": _settings_set}


def work_orders_chosen(store, org: str) -> bool:
    """Whether the workspace uses work orders, by its own choice alone."""
    return bool((store.node(org, SETTINGS_ID, "WorkspaceSettings") or {}).get("work_orders", True))


class WorkspaceSettingsOps:
    def work_orders_on(self) -> bool:
        """This workspace's own choice (core/errors.py ``work_management_on(m)`` asks it, under the
        deployment's). Read once until something changes: the lists ask for every row."""
        if "work_orders_chosen" not in self._memo:
            self._memo["work_orders_chosen"] = work_orders_chosen(self.s, self.org)
        return self._memo["work_orders_chosen"]

    def workspace_settings(self) -> dict:
        """{work_orders: used here, available: whether this deployment has them at all,
        open_work_orders: how many are open now, shown or hidden}."""
        from backend.maintenance.core.terms import OPEN_STATUSES

        return {"work_orders": work_management_on(self), "available": work_management_on(),
                "open_work_orders": sum(1 for w in self.s.nodes(self.org, "WorkOrder") if w["status"] in OPEN_STATUSES)}

    def set_work_orders(self, on: bool) -> dict:
        """Turn work orders on or off for the workspace. Off hides them and raises none; nothing
        is deleted."""
        if not isinstance(on, bool):
            raise Invalid("work_orders is true or false.")
        if on and not work_management_on():
            raise Invalid(WORK_MANAGEMENT_OFF)
        if on != self.work_orders_on():
            self._emit("workspace_settings.set", {"work_orders": on, "on": self.today()})
        return self.workspace_settings()
