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


WORK_MANAGEMENT_OFF = ("Work management is turned off: Reliafy is set up as reliability software here, so "
                       "work orders, visits and to-do lists aren't available. Plans, forecasts, history and "
                       "failure reports (with their corrective actions) work as before.")


class WorkManagementOff(Invalid):
    """Work management is turned off (config.WORK_MANAGEMENT): anything about executing
    work (work orders, package visits, the to-do list) is refused (HTTP 409); the
    reliability side works as before, failure reports and their corrective actions included."""

    status = 409

    def __init__(self):
        super().__init__(WORK_MANAGEMENT_OFF, agent=(
            "A task's last done is a plan input: maintenance tasks.set_last_done. History goes in as data: "
            "maintenance fitments.add_past, fitments.remove (how it ended) or an import."))


def _open_work_why(who: str) -> str:
    """Why something with open work orders can't be retired; with work management turned
    off they're hidden, so say how they can be dealt with."""
    if work_management_on():
        return f"{who} open work orders. Close or cancel them first."
    return (f"{who} open work orders from before work management was turned off: they are kept, hidden. "
            "Turn work management back on to close or cancel them, or delete it with everything inside "
            "(that cancels them).")


def work_management_on() -> bool:
    """Whether this deployment has work management (WORK_MANAGEMENT, on by default;
    MAINTENANCE_WORK_ORDERS is its earlier name)."""
    return bool(config.WORK_MANAGEMENT)


class RateLimited(LimitReached):
    """Too many changes in the last minute (HTTP 429)."""

    status = 429
