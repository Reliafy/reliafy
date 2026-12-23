"""What a maintenance request can be refused with, and whether work management is on."""

from __future__ import annotations

from backend import config


class NotFound(KeyError):
    """No such node in this organisation."""


class Invalid(ValueError):
    """The request can't be done as asked (HTTP 422). The message is for people (the app
    shows it as it is); ``agent`` is an optional line for an agent or script, naming the
    tool call that does it, added only on the MCP and CLI side."""

    def __init__(self, *args, agent: str = ""):
        super().__init__(*args)
        self.agent = agent


class NeedsChoice(Invalid):
    """A move can go ahead only once someone says what each of its tasks by use
    should count at the new position (HTTP 409): ``choice`` lists those tasks,
    each with what it counts now and the measurements it could count there."""

    status = 409

    def __init__(self, text: str, choice: dict):
        super().__init__(text)
        self.choice = choice


class Changed(Invalid):
    """Someone else changed the same thing while the caller had it open (HTTP 409):
    nothing was saved, so their change isn't lost under the caller's older copy."""

    status = 409


class LimitReached(Invalid):
    """An organisation has reached one of its limits (HTTP 422)."""

    status = 422


class ReadOnly(Invalid):
    """This person may read the workspace, not change it (HTTP 402, as every write refused for a
    plan): a team member without Pro, a team whose owner's Pro ended, a plan that ended
    (access.py). ``code`` says which."""

    status = 402

    def __init__(self, text: str, code: str = "pro_required"):
        super().__init__(text)
        self.code = code


WORK_MANAGEMENT_OFF = ("Work management is turned off: Reliafy is set up as reliability software here, so "
                       "work orders, visits and to-do lists aren't available. Plans, forecasts, history and "
                       "failure reports (with their corrective actions) work as before.")


WORK_ORDERS_OFF_HERE = ("Work orders are turned off in this workspace, so work orders, visits and to-do lists are "
                        "hidden. Plans, schedules, forecasts, history and failure reports work as before. Turn them "
                        "back on in Settings; nothing was deleted.")


class WorkManagementOff(Invalid):
    """Work management is turned off (config.WORK_MANAGEMENT, or by the ``workspace`` for
    itself): anything about executing
    work (work orders, package visits, the to-do list) is refused (HTTP 409); the
    reliability side works as before, failure reports and their corrective actions included."""

    status = 409

    def __init__(self, workspace: bool = False):
        super().__init__(WORK_ORDERS_OFF_HERE if workspace else WORK_MANAGEMENT_OFF, agent=(
            "A task's last done is a plan input: maintenance tasks.set_last_done. History goes in as data: "
            "maintenance fitments.add_past, fitments.remove (how it ended) or an import."))


def _open_work_why(who: str, m=None) -> str:
    """Why something with open work orders can't be retired; where work orders are turned
    off they're hidden, so say how they can be dealt with."""
    if work_management_on(m):
        return f"{who} open work orders. Close or cancel them first."
    if not work_management_on():
        return (f"{who} open work orders from before work management was turned off: they are kept, hidden. "
                "Turn work management back on to close or cancel them, or delete it with everything inside "
                "(that cancels them).")
    return (f"{who} open work orders from before work orders were turned off in this workspace: they are kept, "
            "hidden. Turn work orders back on in Settings to close or cancel them, or delete it with everything "
            "inside (that cancels them).")


def work_management_on(m=None) -> bool:
    """Whether work orders are used: in ``m``'s workspace (a Maintenance), or, with none given,
    on this deployment at all (WORK_MANAGEMENT, on by default; MAINTENANCE_WORK_ORDERS is its
    earlier name). The deployment's setting is the ceiling: a workspace may turn work orders
    off for itself (workspace_settings.py), never on where the deployment has none.

    Pass ``m`` wherever there is one. Without it the answer is the deployment's alone, for what
    has no workspace yet (GET /api/config, the tool list's text)."""
    if not config.WORK_MANAGEMENT:
        return False
    return True if m is None else m.work_orders_on()


def work_orders_off(m=None) -> WorkManagementOff:
    """The refusal for ``m``'s workspace: turned off there, or on the whole deployment."""
    return WorkManagementOff(workspace=m is not None and work_management_on())


class RateLimited(LimitReached):
    """Too many changes in the last minute (HTTP 429)."""

    status = 429
