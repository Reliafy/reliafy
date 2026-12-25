"""A task's settings beyond its fields, carried to a copy (Dec 2026).

A task's name, interval, outcome and the like are in its ``task.added`` payload. Its other
settings each have their own event: whether it is supporting, its trigger (a failure, a find, an
event or a reading), its LSA record, what it restores, its "how often" rule, its season, what
happens to it on a replacement, its costs. Building an item from its design and Apply to built
items used to copy the fields only, so a corrective response became a 12-monthly routine task and
a supporting task stopped being one on the built item.

``SETTINGS`` lists them; ``emit_settings`` writes a copy's from its source (failure-mode ids
mapped to the copy's modes); ``settings_view`` is the comparable form (each failure mode named by
its words, a measuring point left out: a copy has its own points), which Apply compares and
fingerprints.
"""

from __future__ import annotations

from typing import Callable

#: Node fields that are a task's settings (each set by its own event).
SETTINGS = ("support", "trigger", "resources", "restoration", "restorations", "basis", "older_than", "rule",
            "season", "excluding", "on_replace", "cost", "visit_cost", "counts_from", "checklist_answers")


def _blank(v) -> bool:
    return v in (None, "", [], {})


def _strip_points(resources: dict) -> dict:
    record = dict(resources)
    if record.get("tools"):
        record["tools"] = [{k: v for k, v in x.items() if k != "point_id"} for x in record["tools"]]
    return record


def _strip_line_points(answers: list[dict]) -> list[dict]:
    return [{k: v for k, v in a.items() if k != "point_id"} for a in answers]


def _own_line_points(want: list[dict], have: list[dict]) -> list[dict]:
    """``want`` with each line that names no measuring point naming the one the copy's own line does."""
    points = {a["text"]: a["point_id"] for a in have if a.get("point_id")}
    return [{**a, "point_id": points[a["text"]]} if a.get("kind") == "number" and not a.get("point_id")
            and a["text"] in points else a for a in want]


def _mapped_support(support: dict, mode_map: Callable[[str], str | None]) -> dict:
    ids = [mode_map(x) for x in support.get("failure_mode_ids") or []]
    return {**support, "failure_mode_ids": sorted({x for x in ids if x})}


def _mapped_trigger(trigger: dict, mode_map: Callable[[str], str | None]) -> dict | None:
    kind = trigger.get("kind")
    if kind == "reading":
        return None  # it watches the source's measuring point: a copy has its own (none yet)
    if kind in ("failure", "found"):
        got = mode_map(trigger.get("failure_mode_id"))
        return {**trigger, "failure_mode_id": got} if got else None
    return dict(trigger)


def copy_settings(task: dict, mode_map: Callable[[str], str | None]) -> dict:
    """The source task's settings as the copy should hold them: {field: value}, blank ones left out.
    ``mode_map``: a source failure mode's id -> the copy's (None: no copy of it)."""
    out: dict = {}
    for k in SETTINGS:
        v = task.get(k)
        if _blank(v):
            continue
        if k == "support":
            v = _mapped_support(v, mode_map)
        elif k == "trigger":
            v = _mapped_trigger(v, mode_map)
        elif k == "resources":
            v = _strip_points(v)
        elif k == "checklist_answers":
            v = _strip_line_points(v)
        elif k == "restorations":
            v = {mode_map(m): r for m, r in v.items() if mode_map(m)}
        if not _blank(v):
            out[k] = v
    return out


def emit_settings(emit: Callable[[str, dict], None], tid: str, want: dict, have: dict | None = None) -> None:
    """The events that give task ``tid`` the settings ``want`` (from copy_settings), where they
    differ from ``have`` (its own now; None: a new task, which has none). What its next one counts
    from is the caller's (plan_dates.give_settings): the plan's dates are the copy's own."""
    have = have or {}

    def changed(*keys) -> bool:
        return any(want.get(k) != (None if _blank(have.get(k)) else have.get(k)) for k in keys)

    if changed("restoration", "restorations"):
        emit("task.restoration_set", {"id": tid, "restoration": want.get("restoration")})
        for mode, r in (want.get("restorations") or {}).items():
            emit("task.restoration_set", {"id": tid, "failure_mode_id": mode, "restoration": r})
    if changed("support"):
        emit("task.support_set", {"id": tid, "support": want.get("support")})
    if changed("trigger"):
        emit("task.trigger_set", {"id": tid, "trigger": want.get("trigger")})
    if changed("resources"):
        emit("task.resources_set", {"id": tid, "resources": want.get("resources")})
    if changed("basis"):
        emit("task.basis_set", {"id": tid, "basis": want.get("basis")})
    if changed("older_than"):
        emit("task.shutdown_age_set", {"id": tid, "older_than": want.get("older_than")})
    if changed("rule"):
        emit("task.rule_set", {"task_id": tid, "rule": want.get("rule")})
    if changed("season", "excluding"):
        emit("task.season_set", {"id": tid, "season": want.get("season"), "excluding": want.get("excluding")})
    if changed("on_replace"):
        emit("task.on_replace_set", {"id": tid, "on_replace": want.get("on_replace")})
    if changed("cost"):
        emit("task.cost_set", {"id": tid, "cost": want.get("cost")})
    if changed("visit_cost"):
        emit("task.visit_cost_set", {"id": tid, "visit_cost": want.get("visit_cost")})
    own = have.get("checklist_answers") or []
    answers = _own_line_points(want.get("checklist_answers") or [], own)
    if answers != own:
        emit("task.checklist_answers_set", {"id": tid, "answers": answers})


def settings_view(task: dict, mode_words: Callable[[str], str]) -> dict:
    """A task's settings in a form a design task and its copy can be compared by: each failure
    mode by its words, a reading trigger and a tool's measuring point left out. Blank: {}."""
    def words(mode_id):
        return mode_words(mode_id) if mode_id else None

    view = copy_settings(task, words)
    if "support" in view:
        view["support"] = {**view["support"], "failure_mode_ids": sorted(
            words(x) or "" for x in (task.get("support") or {}).get("failure_mode_ids") or [])}
    return view
