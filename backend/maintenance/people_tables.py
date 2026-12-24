"""The maintenance tool's actions on who does the work (assigned.py): what each takes, and its text. Kept beside
the other areas' tables (mcp_tables.py), which reads them from here."""

from __future__ import annotations

PEOPLE: dict[str, tuple[str, str, str]] = {
    "assign": ("work_order_ids people", "", """Give open work orders to people, in place of whoever has them. people:
        the lead first, up to nine others, each {uid} (people_data.team; 'me') or {name} for somebody outside the team;
        [] leaves them with nobody."""),
    "set_priority": ("work_order_ids", "priority", """Open work orders' priority: urgent, high, normal or low; left out
        clears it."""),
    "plan": ("work_order_ids", "planned_for", """The day open work orders are planned for; left out clears it. Their due
        dates stay."""),
    "set_usual": ("target_id", "people priority open_jobs", """Who usually does a task or a work package, and how
        urgent it is: each job raised from now on takes both. people [] nobody; priority '' none; left out: kept.
        open_jobs true: the open jobs that haven't started too (people_data.usual lists them: ask first)."""),
    "hand_over": ("uid", "to", """Everything one person has goes to another in one go: their open work orders, and the
        tasks and packages they usually do. to: {uid} or {name}; left out, to nobody. For somebody who has left the
        team (people_data.team's left)."""),
    "set_rate": ("uid", "rate", """A member's usual hourly rate from today (left out: none), which prices the hours
        logged for them by uid. Only whoever runs the workspace sees or sets one. Hours already logged stay as they
        are."""),
}

PEOPLE_DATA: dict[str, tuple[str, str, str]] = {
    "team": ("", "", """The people to pick from, by uid; and left, those who aren't in the team any more with work still
        in their name."""),
    "my_work": ("", "", """The open work orders I'm on: late, this week (due or planned by Sunday) and later, the most
        urgent first."""),
    "usual": ("target_id", "", """Who usually does a task or a package, its priority, and the open jobs raised from it,
        each with why it counts as started."""),
    "work_orders": ("", "person priority status location_id", """Work orders (list.work_orders) of one person: a uid,
        'me', 'nobody' or 'name:Acme Pumps' (a typed name); and of one priority ('none': none set). status: open
        (default), as list.work_orders."""),
}

#: Not in the maintenance tool's listing (its action list is full): guide topic run names them.
GUIDE_ONLY = frozenset({*(f"people.{name}" for name in PEOPLE), *(f"people_data.{name}" for name in PEOPLE_DATA)})
