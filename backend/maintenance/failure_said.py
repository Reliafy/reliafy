"""What failed, said or put right once a job is closed (Dec 2026).

A job closes with what was done, and a repair, a replacement or an inspection may name the failure mode. When it didn't,
or named the wrong one, it's said here, and counts from then on as if it had been said at the close: in the failure
ranking, in Performance and in the lives a model is fitted to. The job keeps who changed it, when, and what it said
before.

New event (older logs replay unchanged; what a close event means stays as it was):

* ``action.failure_said {id, work_order_id, position_id, failure_mode_id, text, was, on, by, by_name}``: the failure mode
  the action ``id`` names from now on (null: not known). ``was`` {failure_mode_id, text, reason}: what it said until now.

  ``fitment_id`` and ``reason``, for a replacement: the fitment it ended, and what for (failure, planned or other).
  Naming what failed makes it a failure.

  ``made`` {kind, on, on_fitment}, on a corrective job closed with nothing recorded: the action itself, a repair on the
  day it closed.

Nothing that was worked out from the old answer is redone here. A model fitted to an asset's lives says it's out of date
wherever it's shown (model_basis.py), and the job lists the ones that are.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterator

from backend.maintenance.core.dates_costs import _end_reason, _same_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.terms import END_REASONS, OPEN_STATUSES
from backend.maintenance.projectors.failure_reports import _repoint
from backend.maintenance.store import GraphStore, new_id

FAILURE, PLANNED = "failure", "planned"


# ---- the projector ---------------------------------------------------------------------

def _failure_said(s: GraphStore, org: str, p: dict) -> None:
    from backend.maintenance.projectors.tasks import _action_recorded

    was = p["was"]
    if p.get("made"):
        _action_recorded(s, org, {"id": p["id"], "work_order_id": p["work_order_id"], **p["made"]})
    _repoint(s, org, "FOUND", p["id"], was.get("failure_mode_id"), p.get("failure_mode_id"))
    if p.get("fitment_id"):
        s.patch_node(org, p["fitment_id"], {"end_reason": p["reason"], "failure_mode_id": p.get("failure_mode_id")})
    job = s.node(org, p["work_order_id"])
    s.patch_node(org, p["work_order_id"], {"failure_changes": [*(job.get("failure_changes") or []), {
        "action_id": p["id"], "position_id": p["position_id"], "on": p["on"], "by": p.get("by"),
        "by_name": p.get("by_name") or "", "text": p.get("text"), "reason": p.get("reason"),
        "was": {"text": was.get("text"), "reason": was.get("reason")}, "made": bool(p.get("made"))}]})


PROJECTORS = {"action.failure_said": _failure_said}


def export_rows(r) -> Iterator[dict]:
    """Each change, for the full export (export_all.py)."""
    for job in r.nodes("WorkOrder"):
        for x in job.get("failure_changes") or []:
            yield {"work_order_id": job["id"], "number": job["number"], "action_id": x["action_id"], "on": x["on"],
                   "by": x["by_name"], "text": x["text"], "reason": x["reason"], "was_text": x["was"]["text"],
                   "was_reason": x["was"]["reason"], "position_id": x["position_id"], "position": r.path(x["position_id"])}


class FailureSaidOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what failed, on a job that's closed."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- reading ---------------------------------------------------------------------------

    def _action_failure(self, action: dict) -> dict:
        """What an action says failed: {mode, ended (the fitment it took off), at (the position), item}, each None when
        the record doesn't say. An action keeps the ``item`` it was on, not the position; with nothing fitted, it was
        where the failure mode it names is."""
        def one(type: str) -> dict | None:
            return next((x for x in self.s.out(self.org, action["id"], type) if type != "ON" or x["label"] == "Fitment"), None)
        mode, ended = one("FOUND"), one("ENDS")
        item = ended or one("ON") or one("STARTS")  # each a fitment
        at = self.s.out(self.org, item["id"], "AT") if item else self.s.inn(self.org, mode["id"], "CAN_FAIL_AS") if mode else []
        return {"mode": mode, "ended": ended if ended and ended.get("to") and not ended.get("voided") else None,
                "at": at[0] if at else None, "item": item}

    @staticmethod
    def _is_about_failing(action: dict, mode: dict | None) -> bool:
        return bool(mode) or action["kind"] in ("repair", "replace") or (
            action["kind"] == "inspect" and action.get("finding") in ("found_failed", "degraded"))

    def _job_places(self, job: dict) -> list[dict]:
        """The assets a job covers, as its close offers them: its own, or those its lines are at, and what's inside."""
        on = self.s.out(self.org, job["id"], "ON")[0]
        tops = [on["id"]] if on["label"] == "Position" else list(dict.fromkeys(
            x["position_id"] for x in job.get("lines") or [] if x.get("position_id")))
        out: dict[str, dict] = {}
        for top in tops:
            node = self.s.node(self.org, top, "Position")
            if node is None or node.get("retired"):
                continue
            out.setdefault(top, {"id": top, "name": node["name"]})
            for x in self._inside_positions(top):
                out.setdefault(x["id"], {"id": x["id"], "name": f"{node['name']} › {x['label']}"})
        return list(out.values())

    def _item_job_fitment(self, job: dict) -> dict | None:
        """On an item's job: where the item was fitted the day the job closed."""
        on = self.s.out(self.org, job["id"], "ON")[0]
        return self._fitted_on(self._fitments_of(on["id"]), job["closed"]) if on["label"] == "Item" else None

    @staticmethod
    def _fitted_on(fitments: list[dict], day: str) -> dict | None:
        """The one there on a day: on the day of a swap, the one that came out."""
        there = [f for f in fitments if f["from"][:10] <= day[:10] <= (f.get("to") or "9999-12-31")[:10]]
        return min(there, key=lambda f: f["from"], default=None)

    def _nothing_recorded(self, job: dict, actions: list[dict]) -> bool:
        """Whether a corrective job's close says nothing of what was done to what."""
        return job.get("type") == "corrective" and all(a["kind"] == "other" for a in actions)

    def what_failed(self, job: dict) -> dict:
        """For a closed job's page: ``can`` [{action_id, places: [{id, name}], position_id, reason}], what may be said of
        each action (action_id None: of the job, closed with nothing recorded); ``changes``, what was said since it
        closed, the first first; ``out_of_date``, the models it left so. {} when there's none of it."""
        if job["status"] != "closed":
            return {}
        actions = sorted(self.s.out(self.org, job["id"], "INCLUDES"), key=lambda a: a["on"])
        can, everywhere = [], None
        for a in actions:
            said = self._action_failure(a)
            if not self._is_about_failing(a, said["mode"]):
                continue
            at = said["at"]
            if said["item"]:
                places = [{"id": at["id"], "name": at["name"]}]
            else:
                places = everywhere = self._job_places(job) if everywhere is None else everywhere
            can.append(self._sayable(job, a["id"], places, at, said["ended"]))
        if self._nothing_recorded(job, actions):
            fitted = self._item_job_fitment(job)
            at = self.s.out(self.org, fitted["id"], "AT")[0] if fitted else None
            can.append(self._sayable(job, None, [{"id": at["id"], "name": at["name"]}] if at else self._job_places(job), at, None))
        can = [x for x in can if x["places"]]
        changes = [{k: x[k] for k in ("action_id", "on", "text", "reason", "was", "made")} | {"by": x["by_name"]}
                   for x in job.get("failure_changes") or []]
        if not can and not changes and not job.get("corrections"):
            return {}
        return {"what_failed": {"can": can, **({"changes": changes} if changes else {}),
                                **({"out_of_date": self._now_out_of_date(job)} if changes or job.get("corrections") else {})}}

    def _sayable(self, job: dict, action_id: str | None, places: list[dict], at: dict | None, ended: dict | None) -> dict:
        """One of ``can``: ``position_id`` is where it was, or most likely was; None when it's one of several."""
        own = places and (len(places) == 1 or not job.get("lines"))  # a job on one asset may have been inside it
        return {"action_id": action_id, "places": places, "position_id": at["id"] if at else places[0]["id"] if own else None,
                "reason": ended and ended.get("end_reason")}

    def _now_out_of_date(self, job: dict) -> list[dict]:
        """The models fitted to the lives a job's changes were about (a close put right: all it covers), where those
        differ from what they were fitted on: [{name, model_id, model_type, text, position, class?, decisions: [{text, position}]}], the ``decisions`` that
        rest on each; ``class``: it's the model of the position's class."""
        from backend.maintenance.position_model_store import EVIDENCE_TYPE, stale

        found: dict[str, dict] = {}
        about = [x["position_id"] for x in job.get("failure_changes") or []]
        about += [x["id"] for x in self._job_places(job)] if job.get("corrections") else []
        for pid in dict.fromkeys(about):
            at = self.s.node(self.org, pid, "Position")
            if at is None:
                continue
            for link in self.position_models(pid):
                said = stale(self, link)
                if said:
                    found.setdefault(link["model_id"], {"name": link["name"], "model_id": link["model_id"], "model_type": link["model_type"],
                                                        "text": said, "position": {"id": pid, "name": at["name"]}})
            key = self._class_key(at)
            changed = key and self.class_model_out_of_date(key)
            if changed:
                name = self._class_label(key)
                model = next((x for n, x in self.class_models().items() if n == name), None) or {}
                found.setdefault(model.get("model_id") or key, {
                    "name": f"{name} (class)", "model_id": model.get("model_id"), "model_type": "model", "class": name,
                    "position": {"id": pid, "name": at["name"]},
                    "text": f"Out of date: {changed['text'][0].lower()}{changed['text'][1:]}. Refit it"})
        resting = self.decisions_using() if found else {}
        return [{**x, "decisions": [{"text": d["text"], "position": d["position"]} for d in
                                    resting.get((EVIDENCE_TYPE.get(x["model_type"]), x["model_id"]), [])]} for x in found.values()]

    # ---- saying it -------------------------------------------------------------------------

    def say_what_failed(self, work_order_id: str, action_id: str | None = None, failure_mode_id: str | None = None,
                        failure_mode_text: str | None = None, position_id: str | None = None,
                        reason: str | None = None) -> dict:
        """Name, or change, what failed on a closed job: the failure mode one of its actions was about, by id or in
        words ("" when it isn't known after all). ``action_id``: which, when there's more than one it could be.
        ``position_id``: which asset, when the record doesn't say (nothing was fitted there) and the job covers more
        than one. ``reason``, of a replacement: failure, planned or other; naming a failure mode says failure.
        Returns the job, with what's now out of date."""
        self._need_work_management()
        with self.s.exclusive():
            self._memo.clear()
            job = self._get(work_order_id, "WorkOrder")
            number = f"#{job['number']}"
            if job["status"] != "closed":
                raise Invalid(f"{number} is still open: name what failed as you close it." if job["status"] in OPEN_STATUSES
                              else f"{number} was cancelled, so nothing was done on it.")
            if reason not in (None, "", *END_REASONS):
                raise Invalid("The reason is failure, planned or other.")
            mine = self._which_action(job, number, action_id)
            action = self.s.node(self.org, mine["action_id"], "Action") if mine["action_id"] else None
            said = self._action_failure(action) if action else {"mode": None, "ended": None}
            at = self._which_place(number, mine, position_id, failure_mode_id)
            mode, ended = said["mode"], said["ended"]
            was = {"failure_mode_id": mode and mode["id"], "text": mode and mode["text"], "reason": ended and ended.get("end_reason")}
            if reason and ended is None:
                raise Invalid("Only a replacement takes a reason (failure or planned).")
            if failure_mode_id or failure_mode_text is not None:
                ref = self._mode_ref(at, failure_mode_id or None, failure_mode_text)
            elif reason:
                ref = ("id", mode["id"]) if mode and reason != PLANNED else None
            else:
                raise Invalid("Say what failed: one of the asset's failure modes, or in words.",
                              agent="Give failure_mode_id or failure_mode_text (\"\" when it isn't known after all).")
            why = ended and (_end_reason(reason, ref) if reason else FAILURE if ref else was["reason"])
            if action is None and ref is None:
                raise Invalid(f"Nothing was recorded on {number}, so say what failed.")
            fitment = None
            if action is None:
                fitment = self._item_job_fitment(job) or self._fitted_on(self._fitments_at(at), job["closed"])
            known = ref and self._mode_named(at, ref)
            if (known or ref) == was["failure_mode_id"] and why == was["reason"]:
                raise Invalid(f"{number} says that already.")
            mode_id = self._mode_id(at, ref)
            new = self.s.node(self.org, mode_id, "FailureMode") if mode_id else None
            self._emit("action.failure_said", {
                "id": action["id"] if action else new_id(), "work_order_id": job["id"], "position_id": at,
                "failure_mode_id": mode_id, "text": new and new["text"], "was": was, "on": self.today(), **self._signed_by(),
                **({"fitment_id": ended["id"], "reason": why} if ended else {}),
                **({} if action else {"made": {"kind": "repair", "on": job["closed"], "on_fitment": fitment and fitment["id"]}})})
        return self.work_order(job["id"])

    def _mode_named(self, at: str, ref: tuple) -> str | None:
        """The failure mode a checked reference is, if it's one the asset has."""
        kind, value = ref
        return value if kind == "id" else next((x["id"] for x in self._modes_on(at) if _same_text(x["text"], value)), None)

    def _which_action(self, job: dict, number: str, action_id: str | None) -> dict:
        can = (self.what_failed(job).get("what_failed") or {}).get("can") or []
        if action_id:
            found = [x for x in can if x["action_id"] == action_id]
            if not found:
                raise Invalid(f"That isn't something done on {number} that a failure mode goes with: a repair, a replacement, "
                              "or an inspection that found something failed or degraded.")
        else:
            found = can
        if not found:
            raise Invalid(f"Nothing done on {number} goes with a failure mode. Report the failure on the asset instead.")
        if len(found) > 1:
            raise Invalid(f"More than one thing was done on {number}: say which.",
                          agent="action_id is one of get.work_order's actions: " + ", ".join(str(x["action_id"]) for x in found[:10]))
        return found[0]

    def _which_place(self, number: str, mine: dict, position_id: str | None, failure_mode_id: str | None) -> str:
        """Which of the assets it may have been at: the one named, else the failure mode's, else the likeliest."""
        places = [x["id"] for x in mine["places"]]
        if position_id and position_id not in places:
            raise Invalid(f"That was done at {mine['places'][0]['name']}." if len(places) == 1 else
                          f"{number} doesn't cover that asset.")
        on = self.s.inn(self.org, failure_mode_id, "CAN_FAIL_AS") if failure_mode_id else []
        found = position_id or next((x["id"] for x in on if x["id"] in places), None) or mine["position_id"]
        if found is None:
            raise Invalid(f"{number} covers more than one asset: say which it was.", agent="Give position_id.")
        return found
