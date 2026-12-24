"""One save on a screen that makes several changes, held for approval as one: they're gathered in a draft as
they're made, and it's sent once (routers/maintenance/_gate.py says how a screen asks for this).

Each is tried on a copy with those before it, and answers what it did there, so a screen that saves a new
task and then what it needs carries on as it always has. What it adds gets the same id every time it's
run (store.ids_from), so the id the screen was given is still the one when the draft is issued.
"""

from __future__ import annotations

from typing import Any

from backend.maintenance import write_classes as _classes
from backend.maintenance.approvals import gate as _gate
from backend.maintenance.approvals.says import plan_lines
from backend.maintenance.core.errors import Invalid
from backend.maintenance.long_work import when_settled
from backend.maintenance.store import new_id

#: Beside a kept change's own arguments: what the ids of the things it adds are worked out from.
IDS = "_ids"


def add(m, name: str, args: dict, draft_id: str | None = None) -> tuple[Any, str]:
    """Put a screen's change (``name``: its route function) in the draft being gathered, or a new one:
    (its answer, the draft's id)."""
    change = _classes.as_said({"do": f"{_classes.SCREEN_AREA}.{name}", "args": {**args, IDS: new_id()}}, m.today())
    did = draft_id or new_id()

    def tried() -> dict:
        draft = _being_gathered(m, draft_id) if draft_id else None
        changes = [*(draft["changes"] if draft else []), change]
        trial = m._try_changes(changes, kept=changes)
        m._need_clean(trial)
        trial.need_room()
        now, before = trial.basis(), (draft or {}).get("basis") or {}
        return {"answer": trial.results[-1]["result"], "changes": m._draft_changes(changes),
                "title": _gate.title_of(plan_lines(trial), trial),
                # What an earlier one started from stays, as editing a draft keeps it.
                "basis": {part: {**now[part], **(before.get(part) or {})} for part in ("records", "links")}}

    def write(found: dict) -> Any:
        if draft_id:
            m._emit("plan_draft.edited", {"id": did, **{k: found[k] for k in ("title", "changes", "basis")},
                                          **m._signed_by(), "on": m.today()})
        else:
            m._emit("plan_draft.opened", m._new_draft(did, found["changes"], found["basis"], found["title"], ""))
        return found["answer"]

    return when_settled(m, tried, write), did


def _being_gathered(m, draft_id: str) -> dict:
    draft = m._open_draft(draft_id)
    if draft["by"] != m.actor or not all(c["do"].startswith(f"{_classes.SCREEN_AREA}.") for c in draft["changes"]):
        raise Invalid("That draft isn't one being gathered here.")
    return draft
