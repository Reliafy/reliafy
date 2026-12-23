"""Design changes reaching built items (Products; operators only, behind the Maintenance flag).

A product's design changes after items are built from it: a position added or retired, a task's
interval changed, a life model linked. What reaches the built items, and how:

* **Life models follow on their own**, as redundancy sets and missions do: a model linked,
  relinked or taken off on a design position reaches every built copy of that position that
  wasn't relinked on the item (``overridden``). One taken off on the item stays off. Apply also
  catches up the links made before copies followed.
* **Positions and tasks go through Apply**: a dry run lists, per built item, what would be
  added, changed, retired or skipped and why (nothing written), then Apply writes the changes
  ticked. A copy edited on the item is skipped (it's the item's own) and can be made to follow
  the design again. A position the design retired is never removed from an item while it has
  history there (a fitment, readings, failure reports, work orders): it's listed under "Not
  offered". An empty one is retired only when ticked.
* **Apply sets the item's revision** (the field is prefilled with the design's). An item that
  skips a change still takes the new revision, and counts it as "behind the design".
* **An Apply can be undone** until something is recorded on a position it added.

Events (new types only; older logs replay unchanged):

* ``design.revised {position_id, rev, on, note}``: the design's revision label from now on (a
  name and a date; nothing else moves). ``design.declared`` keeps its meaning.
* ``design.applied {apply_id, design_position_id, items, rev, on, counts, record}``: one Apply,
  written after its changes. Those are ordinary events (``position.created``,
  ``position.implements``, ``task.updated``, ``position.model_linked``...), each carrying the
  ``apply_id``; ``record`` keeps what each item had before, for the undo.
* ``design.apply_undone {apply_id, on}``: the reversing events (same ``apply_id``) are written
  first. The log is never rewritten.
* ``copy.follow_reset {kind, copy_id, design_id, on}``: "Follow the design again" on a copy edited
  on the item (kind ``group``, ``model``, ``task`` or ``mission``), with the events that set it
  back to the design's.

A built task knows the design task it came from (``from_design {task_id, hash}``, set by
``task.updated`` at the build or the Apply; ``hash`` is the task as written, so a copy whose own
fingerprint differs was edited on the item). Copies made before Dec 2026 have none: they're
matched by name on their position, and taken as following the design.
"""

from __future__ import annotations

import hashlib
import json

from backend.maintenance.store import GraphStore, new_id
from backend.maintenance.task_copy import SETTINGS, copy_settings, emit_settings, settings_view
from backend.maintenance.core import helpers as _helpers
from backend.maintenance.core import limits as _limits
from backend.maintenance.core import errors as _errors

#: What a task copy takes from its design task (and what Apply compares).
TASK_FIELDS = ("name", "interval", "unit", "outcome", "also_interval", "also_unit", "instructions", "checklist",
               "trade", "source", "reference")
MAX_APPLY_ITEMS = 500  # built items one Apply takes
KINDS = ("position_added", "position_removed", "task_added", "task_changed", "task_retired", "model_linked")
FOLLOW_KINDS = ("group", "model", "task", "mission")
APPLIES_SHOWN = 20  # recent Applies listed on a product
UNDONE = "Apply undone."  # the reason on what an undo retires: as if it had never been added


def task_fingerprint(task: dict | None, settings: dict | None = None) -> str:
    """A task's fields (and, when it has any, its settings in comparable form: task_copy.settings_view)
    as a short hash. A task with no settings hashes as it did before settings were compared."""
    body = {k: (task or {}).get(k) for k in TASK_FIELDS}
    if settings:
        body["settings"] = settings
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:20]


# ---- projectors ---------------------------------------------------------------------------

def _design_revised(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["position_id"]) or {}
    design = dict(node.get("design") or {})
    revs = list(node.get("design_revisions") or [])
    if not revs and design.get("rev"):
        revs.append({"rev": design["rev"], "on": design.get("on"), "note": ""})  # the one it had
    revs.append({"rev": p["rev"], "on": p.get("on"), "note": p.get("note") or ""})
    s.patch_node(org, p["position_id"], {"design": {**design, "rev": p["rev"]}, "design_revisions": revs})


def _design_applied(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["apply_id"], "DesignApply",
               {k: p.get(k) for k in ("design_position_id", "items", "rev", "on", "counts", "record")}
               | {"undone": False})


def _design_apply_undone(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["apply_id"], {"undone": True, "undone_on": p.get("on")})


def _copy_follow_reset(s: GraphStore, org: str, p: dict) -> None:
    # A set's or a model link's copy follows again; a task's is reset by the task.updated beside it,
    # a mission's in the RBD store (built_missions.py).
    if p.get("kind") in ("group", "model") and s.node(org, p["copy_id"]):
        s.patch_node(org, p["copy_id"], {"overridden": False})


PROJECTORS = {
    "design.revised": _design_revised,
    "design.applied": _design_applied,
    "design.apply_undone": _design_apply_undone,
    "copy.follow_reset": _copy_follow_reset,
}


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _interval_words(t: dict) -> str:
    if t.get("interval") in (None, ""):
        return "no interval"
    return f"every {t.get('interval'):g} {t.get('unit') or ''}".strip() if isinstance(t.get("interval"), (int, float)) \
        else f"every {t.get('interval')} {t.get('unit') or ''}".strip()


# ---- the operations (a mixin of Maintenance) ----------------------------------------------

class DesignApplyOps:
    """Methods added to ``Maintenance``."""

    # -- provenance

    def _mode_words(self, mode_id: str) -> str:
        fm = self.s.node(self.org, mode_id) if mode_id else None
        return ((fm or {}).get("text") or "").strip().lower()

    def _task_print(self, task: dict | None) -> str:
        """task_fingerprint with the task's settings, each failure mode by its words."""
        return task_fingerprint(task, settings_view(task or {}, self._mode_words))

    def _edited_on_item(self, copy: dict) -> bool:
        """Whether a built task was edited since it last took its design's (its hash then, with or
        without settings: one stamped before settings were compared has the plain hash)."""
        fd = copy.get("from_design") or {}
        return bool(fd.get("hash")) and fd["hash"] not in (self._task_print(copy), task_fingerprint(copy))

    def _settings_for(self, design_task: dict, built_pid: str) -> dict:
        """A design task's settings for its copy on a built position: its failure modes the built
        position's of the same words."""
        by_text = {(fm.get("text") or "").strip().lower(): fm["id"] for fm in self._modes_on(built_pid)}
        return copy_settings(design_task, lambda mid: by_text.get(self._mode_words(mid)) if mid else None)

    def _stamp_task_copies(self, task_map: dict[str, str]) -> None:
        """Each copied task (design task id -> copy id) knows where it came from."""
        for src, dst in task_map.items():
            task = self.s.node(self.org, src)
            self._emit("task.updated", {"id": dst, "changes": {
                "from_design": {"task_id": src, "hash": self._task_print(task)}}})

    # -- life models follow the design

    def _built_twins(self, design_pid: str) -> list[dict]:
        """The live built positions implementing a design position."""
        return [p for p in self.s.inn(self.org, design_pid, "IMPLEMENTS")
                if p["label"] == "Position" and not p.get("retired")]

    def _link_copies(self, link: dict, built_pid: str, every: bool = False) -> list[dict]:
        """A built position's copies of a design link (taken off ones too with ``every``): by the
        link's id, or (copies made before Dec 2026) by the design position and the model."""
        out = []
        for x in self.s.out(self.org, built_pid, "HAS_MODEL") if not every else \
                [n for n in self.s.nodes(self.org, "ModelLink") if n.get("position_id") == built_pid]:
            src = x.get("source") or {}
            if x.get("role") != "design" or (x.get("removed") and not every):
                continue
            if src.get("design_link_id") == link["id"] or (
                    not src.get("design_link_id") and src.get("design_position_id") == link.get("position_id")
                    and x.get("model_type") == link.get("model_type") and x.get("model_id") == link.get("model_id")):
                out.append(x)
        return out

    def _copy_one_link(self, link: dict, built_pid: str) -> str:
        by_text = {(fm.get("text") or "").strip().lower(): fm["id"] for fm in self._modes_on(built_pid)}
        modes = []
        for mid in link.get("failure_mode_ids") or []:
            fm = self.s.node(self.org, mid)
            got = fm and by_text.get((fm.get("text") or "").strip().lower())
            if got and got not in modes:
                modes.append(got)
        lid = new_id()
        self._emit("position.model_linked", {
            "id": lid, "position_id": built_pid, "model_type": link.get("model_type"),
            "model_id": link.get("model_id"), "role": "design", "failure_mode_ids": modes,
            "name": link.get("name") or "", "note": link.get("note") or "",
            "source": {"design_position_id": link.get("position_id"), "design_role": link.get("role"),
                       "design_link_id": link["id"]}, "on": self.today()})
        return lid

    def _link_missing(self, link: dict, built_pid: str) -> str | None:
        """Why a built position shouldn't take a design link now ("" when it should, None when it
        has it already)."""
        if self._link_copies(link, built_pid):
            return None
        if any(x.get("removed") for x in self._link_copies(link, built_pid, every=True)):
            return "Taken off on the item"
        if any(x.get("model_type") == link.get("model_type") and x.get("model_id") == link.get("model_id")
               for x in self._model_links(built_pid)):
            return None  # it has that model on a row of its own
        return ""

    def _flow_design_link(self, link_id: str) -> int:
        """A model linked on a design position: every built copy of it takes it too."""
        link = self.s.node(self.org, link_id)
        if not link or link.get("role") == "design" or not self._design_root_of(link["position_id"]):
            return 0
        made = 0
        for b in self._built_twins(link["position_id"]):
            if self._link_missing(link, b["id"]) == "":
                self._copy_one_link(link, b["id"])
                made += 1
        return made

    def _flow_design_unlink(self, link_id: str) -> None:
        link = self.s.node(self.org, link_id)
        if not link or link.get("role") == "design" or not self._design_root_of(link["position_id"]):
            return
        for b in self._built_twins(link["position_id"]):
            for x in self._link_copies(link, b["id"]):
                if not x.get("overridden"):
                    self._emit("position.model_unlinked", {"id": x["id"], "on": self.today()})

    def _flow_design_relink(self, link_id: str) -> None:
        link = self.s.node(self.org, link_id)
        if not link or link.get("role") == "design" or not self._design_root_of(link["position_id"]):
            return
        for b in self._built_twins(link["position_id"]):
            for x in self.s.out(self.org, b["id"], "HAS_MODEL"):
                if x.get("role") == "design" and not x.get("removed") and not x.get("overridden") \
                        and (x.get("source") or {}).get("design_link_id") == link_id:
                    self._emit("position.model_relinked", {"id": x["id"], "model_id": link["model_id"],
                                                           "name": link.get("name") or "",
                                                           "note": link.get("note") or ""})

    # -- revisions

    def _revisions(self, design: dict) -> list[dict]:
        info = design.get("design") or {}
        revs = list(design.get("design_revisions") or [])
        if not revs:
            revs = [{"rev": info.get("rev") or "", "on": info.get("on"), "note": ""}]
        return revs

    def new_revision(self, product_id: str, rev, note="") -> dict:
        """Name a change to the design (a revision label and today's date). Nothing else moves:
        built items take it when changes are applied to them."""
        design = self._live_design(product_id)
        rev_text = _helpers._text(rev, "revision", required=True)[:_limits.SHORT_TEXT]
        if rev_text == (design.get("design") or {}).get("rev"):
            raise _errors.Invalid(f"{design['name']} is on revision {rev_text} already: give the new one's label.")
        if any(r["rev"] == rev_text for r in self._revisions(design)):
            raise _errors.Invalid(f"Revision {rev_text} was used before on {design['name']}: give a new label.")
        self._emit("design.revised", {"position_id": design["id"], "rev": rev_text, "on": self.today(),
                                      "note": _helpers._text(note, "note")})
        return self.product(design["id"]) | {"revisions": self._revisions(self._get(design["id"], "Position"))}

    # -- what differs between the design and each built item

    def _design_context(self, design: dict) -> dict:
        tree = [p for p in self._tree_positions(design["id"]) if not p.get("retired")]
        parent, path = {}, {}
        for p in tree:  # parents first
            par = self._parent(p["id"])
            parent[p["id"]] = par["id"] if par and par["label"] == "Position" else None
            path[p["id"]] = (path[parent[p["id"]]] + " › " if parent[p["id"]] in path else "") + p["name"]
        revs = sorted((r for r in self._revisions(design) if r.get("on")), key=lambda r: r["on"])
        reports: dict[str, int] = {}
        for r in self.s.nodes(self.org, "FailureReport"):
            if r.get("position_id"):
                reports[r["position_id"]] = reports.get(r["position_id"], 0) + 1

        def since(day) -> str | None:
            hit = [r["rev"] for r in revs if day and r["on"] <= str(day)[:10]]
            return hit[-1] if hit else None
        return {"design": design, "tree": tree, "parent": parent, "path": path, "since": since,
                "reports": reports}

    def _history_facts(self, pid: str, ctx: dict) -> list[str]:
        """What has been recorded on a built position, as facts ("Has 2 failure reports")."""
        facts = []
        fits = self._fitments_at(pid)
        if fits:
            facts.append(f"Has {_plural(len(fits), 'fitment')}")
        points = [x for x in self.s.inn(self.org, pid, "ON") if x["label"] == "MeasurementPoint"]
        if any(x.get("latest_on") or self.s.inn(self.org, x["id"], "OF") for x in points):
            facts.append("Has readings")
        if ctx["reports"].get(pid):
            facts.append(f"Has {_plural(ctx['reports'][pid], 'failure report')}")
        wos = [w for w in self.s.inn(self.org, pid, "ON") if w["label"] == "WorkOrder"]
        if wos:
            facts.append(f"Has {_plural(len(wos), 'work order')}")
        return facts

    def _task_copies_on(self, built_pid: str) -> tuple[dict, dict]:
        """A built position's tasks: ({design task id: copy}, {name: live copy with no provenance})."""
        by_src, by_name = {}, {}
        for t in self.s.inn(self.org, built_pid, "ON"):
            if t["label"] != "Task" or (t.get("retired") and t.get("retired_reason") == UNDONE):
                continue
            src = (t.get("from_design") or {}).get("task_id")
            if src:
                by_src[src] = t
            elif not t.get("retired"):
                by_name.setdefault((t.get("name") or "").strip().lower(), t)
        return by_src, by_name

    def _task_detail(self, design_task: dict, copy: dict) -> str:
        words = self._mode_words
        parts = []
        if (design_task.get("interval"), design_task.get("unit")) != (copy.get("interval"), copy.get("unit")):
            parts.append(f"{_interval_words(copy)} → {_interval_words(design_task).replace('every ', '', 1)}")
        if design_task.get("name") != copy.get("name"):
            parts.append(f"name “{copy.get('name')}” → “{design_task.get('name')}”")
        rest = [k for k in TASK_FIELDS if k not in ("name", "interval", "unit")
                and design_task.get(k) != copy.get(k)]
        mine, theirs = settings_view(copy, words), settings_view(design_task, words)
        rest += [k for k in SETTINGS if mine.get(k) != theirs.get(k)]
        if rest:
            parts.append(", ".join(k.replace("_", " ") for k in rest) + " changed")
        return "; ".join(parts)

    def _unit_diff(self, top: dict, ctx: dict) -> dict:
        """What differs between the design and one built item: {changes (offered), skipped,
        not_offered}. Each entry: key, kind, where, what, detail, since; skipped and not offered ones
        give their reason as a fact."""
        unit = self._unit_map(top["id"])
        every = self._tree_positions(top["id"])
        changes: list[dict] = []
        skipped: list[dict] = []
        not_offered: list[dict] = []
        path, since = ctx["path"], ctx["since"]

        # Positions the design gained (a child of one it gained comes with it).
        for d in ctx["tree"]:
            par = ctx["parent"][d["id"]]
            if d["id"] in unit or par is None or par not in unit:
                continue
            entry = {"key": f"position+:{d['id']}", "kind": "position_added", "design_id": d["id"],
                     "where": path[par], "what": d["name"], "since": since(d.get("created")),
                     "detail": ""}
            inside = sum(1 for p in self._tree_positions(d["id"]) if not p.get("retired")) - 1
            if inside:
                entry["detail"] = f"with {_plural(inside, 'position')} inside"
            gone = [p for p in every if p.get("design_position_id") == d["id"] and p.get("retired")
                    and p.get("retired_reason") != UNDONE]
            if gone:
                skipped.append(entry | {"reason": f"Deleted on the item, {gone[-1].get('retired_on') or ''}".strip(", ")})
            else:
                changes.append(entry | {"default": True})

        # Positions the design retired: an empty one is offered (not ticked); one with history isn't.
        removed = {}
        for b in every:
            dp = b.get("design_position_id")
            if b.get("retired") or not dp or b["id"] == top["id"]:
                continue
            dnode = self.s.node(self.org, dp)
            if dnode is None or dnode.get("retired"):
                removed[b["id"]] = (b, dnode or {})
        for bid, (b, dnode) in removed.items():
            facts = self._history_facts(bid, ctx)
            stays = [c for c in self._live_children(bid, "Position") if c["id"] not in removed]
            if stays:
                facts.append(f"Has {_plural(len(stays), 'position')} inside that the design keeps")
            par = self._parent(bid)
            entry = {"key": f"position-:{dnode.get('id') or b['design_position_id']}", "kind": "position_removed",
                     "design_id": b["design_position_id"], "built_id": bid,
                     "where": par["name"] if par else "", "what": b["name"],
                     "since": since(dnode.get("retired_on")), "detail": ""}
            if facts:
                not_offered.append(entry | {"reason": "; ".join(facts)})
            else:
                changes.append(entry | {"default": False})

        # Tasks, and life models linked before copies followed.
        for d in ctx["tree"]:
            if d["id"] not in unit:
                continue
            bpid = unit[d["id"]]
            by_src, by_name = self._task_copies_on(bpid)
            design_tasks = self._tasks_on(d["id"])
            for dt in design_tasks:
                copy = by_src.get(dt["id"]) or by_name.get((dt.get("name") or "").strip().lower())
                base = {"design_id": dt["id"], "where": path[d["id"]], "what": dt.get("name") or "",
                        "since": None}
                if copy is None:
                    changes.append(base | {"key": f"task+:{dt['id']}", "kind": "task_added", "default": True,
                                           "detail": _interval_words(dt)})
                    continue
                if copy.get("retired"):
                    skipped.append(base | {"key": f"task+:{dt['id']}", "kind": "task_added",
                                           "detail": _interval_words(dt), "reason": "Retired on the item",
                                           "copy": {"kind": "task", "id": copy["id"]}})
                    continue
                if self._task_print(dt) == self._task_print(copy):
                    continue
                entry = base | {"key": f"task~:{dt['id']}", "kind": "task_changed", "built_id": copy["id"],
                                "detail": self._task_detail(dt, copy)}
                if self._edited_on_item(copy):
                    skipped.append(entry | {"reason": "Edited on the item", "copy": {"kind": "task", "id": copy["id"]}})
                else:
                    changes.append(entry | {"default": True})
            live_ids = {t["id"] for t in design_tasks}
            for src, copy in by_src.items():
                if src in live_ids or copy.get("retired"):
                    continue
                dt = self.s.node(self.org, src) or {}
                if not dt.get("retired"):
                    continue
                entry = {"key": f"task-:{src}", "kind": "task_retired", "design_id": src, "built_id": copy["id"],
                         "where": path[d["id"]], "what": copy.get("name") or "", "since": since(dt.get("retired_on")),
                         "detail": ""}
                if self._edited_on_item(copy):
                    skipped.append(entry | {"reason": "Edited on the item", "copy": {"kind": "task", "id": copy["id"]}})
                else:
                    changes.append(entry | {"default": True})
            for link in self._model_links(d["id"]):
                why = self._link_missing(link, bpid)
                if why is None:
                    overridden = next((x for x in self._link_copies(link, bpid) if x.get("overridden")
                                       and x.get("model_id") != link.get("model_id")), None)
                    if overridden:
                        skipped.append({"key": f"model+:{link['id']}", "kind": "model_linked", "design_id": link["id"],
                                        "where": path[d["id"]], "what": link.get("name") or "", "since": None,
                                        "detail": "", "reason": "Edited on the item",
                                        "copy": {"kind": "model", "id": overridden["id"]}})
                    continue
                entry = {"key": f"model+:{link['id']}", "kind": "model_linked", "design_id": link["id"],
                         "where": path[d["id"]], "what": link.get("name") or "", "since": since(link.get("linked_on")),
                         "detail": ""}
                if why:
                    skipped.append(entry | {"reason": why})
                else:
                    changes.append(entry | {"default": True})
        return {"changes": changes, "skipped": skipped, "not_offered": not_offered}

    def _live_tops(self, product_id: str) -> list[dict]:
        return [t for t in self._built_tops(product_id) if not t.get("retired")]

    def _apply_rows(self, product_id: str) -> list[dict]:
        rows = [a for a in self.s.nodes(self.org, "DesignApply") if a.get("design_position_id") == product_id]
        rows.sort(key=lambda a: (a.get("on") or "", a["id"]), reverse=True)
        out = []
        for a in rows[:APPLIES_SHOWN]:
            blocked = None if a.get("undone") else self._undo_blocker(a)
            out.append({"apply_id": a["id"], "on": a.get("on"), "rev": a.get("rev"), "items": len(a.get("items") or []),
                        "counts": a.get("counts") or {}, "undone": bool(a.get("undone")),
                        "can_undo": not a.get("undone") and blocked is None, "undo_blocked": blocked})
        return out

    def design_changes(self, product_id: str) -> dict:
        """What differs between a product's design and each item built from it: the design's
        changes (each with how many items it applies to), each item's counts (applies, skipped, not
        offered; ``behind`` is all three), what's skipped and why, the revisions and recent Applies."""
        design = self._live_design(product_id)
        ctx = self._design_context(design)
        merged: dict[str, dict] = {}
        not_offered: dict[str, dict] = {}
        items, skipped = [], []
        for top in self._live_tops(design["id"]):
            diff = self._unit_diff(top, ctx)
            serial = self._built_serial(top)
            for c in diff["changes"]:
                row = merged.setdefault(c["key"], {k: c[k] for k in ("key", "kind", "where", "what", "detail", "since",
                                                                      "default")} | {"items": 0})
                row["items"] += 1
            for c in diff["not_offered"]:
                row = not_offered.setdefault(c["key"], {k: c[k] for k in ("key", "kind", "where", "what")}
                                             | {"items": 0, "reasons": []})
                row["items"] += 1
                row["reasons"].append({"serial": serial, "reason": c["reason"]})
            for c in diff["skipped"]:
                skipped.append({"serial": serial, "top_position_id": top["id"]}
                               | {k: c.get(k) for k in ("key", "kind", "where", "what", "detail", "reason", "copy")})
            items.append({"serial": serial, "top_position_id": top["id"], "rev": top.get("design_rev", ""),
                          "applies": len(diff["changes"]), "skipped": len(diff["skipped"]),
                          "not_offered": len(diff["not_offered"]),
                          "behind": len(diff["changes"]) + len(diff["skipped"]) + len(diff["not_offered"])})
        items.sort(key=lambda r: r["serial"].lower())
        order = {k: i for i, k in enumerate(KINDS)}
        changes = sorted(merged.values(), key=lambda c: (order[c["kind"]], c["where"].lower(), c["what"].lower()))
        revs = self._revisions(design)
        on_rev: dict[str, int] = {}
        for it in items:
            on_rev[it["rev"]] = on_rev.get(it["rev"], 0) + 1
        return {"product": {"id": design["id"], "name": design["name"], "rev": (design.get("design") or {}).get("rev", "")},
                "changes": changes, "items": items, "skipped": skipped,
                "not_offered": sorted(not_offered.values(), key=lambda c: (c["where"].lower(), c["what"].lower())),
                "revisions": [r | {"items": on_rev.get(r["rev"], 0)} for r in reversed(revs)],
                "applies": self._apply_rows(design["id"])}

    # -- Apply

    def apply_design(self, product_id: str, items=None, changes=None, rev=None, dry_run: bool = True,
                     spread_from=None) -> dict:
        """Apply a product's design changes to items built from it. items: their tree tops (default:
        every item with a change that applies). changes: the change keys from design_changes (default:
        those ticked by default; a retired design position is never ticked by default). rev: the
        revision the items are marked with (default the design's). dry_run (default) writes nothing
        and says, per item, what would be added, changed or skipped and why. spread_from: a date to
        spread the new tasks' first dates from, evenly across their interval over the items
        (first_dates.py; ``spread`` lists them, in a dry run too); None: each starts from today, as
        always."""
        spread_from = _helpers._day(spread_from, "date to spread from") if spread_from not in (None, "") else None
        design = self._live_design(product_id)
        ctx = self._design_context(design)
        tops = {t["id"]: t for t in self._live_tops(design["id"])}
        if items is not None:
            wanted = [str(x) for x in (items or [])]
            if len(wanted) > MAX_APPLY_ITEMS:
                raise _errors.Invalid(f"At most {MAX_APPLY_ITEMS} items at once.")
            stray = [x for x in wanted if x not in tops]
            if stray:
                raise _errors.Invalid("Pick items built from this product (items: their tree's top position ids, from "
                                 f"design_changes); not one of them: {', '.join(stray[:5])}.")
        else:
            wanted = None
        rev_text = _helpers._text((design.get("design") or {}).get("rev", "") if rev is None else rev, "revision")[:_limits.SHORT_TEXT]
        keys = None if changes is None else {str(k) for k in changes}
        plans = []
        for tid, top in tops.items():
            if wanted is not None and tid not in wanted:
                continue
            diff = self._unit_diff(top, ctx)
            take = [c for c in diff["changes"] if (c["default"] if keys is None else c["key"] in keys)]
            if wanted is None and not (take or diff["skipped"] or diff["not_offered"]
                                       or top.get("design_rev", "") != rev_text):
                continue
            left = [c for c in diff["changes"] if c not in take]
            plans.append((top, take, diff["skipped"], diff["not_offered"], left))
        # An item with nothing picked and on the revision already is listed (what it skips) but not written.
        plans = [(top, take, skip, nope, left, bool(take) or top.get("design_rev", "") != rev_text)
                 for top, take, skip, nope, left in plans]
        if not any(x[-1] for x in plans):
            raise _errors.Invalid("Nothing to apply: no item has a change that applies (or none was picked), and "
                             "they're all on that revision.")
        counts = {"items": sum(1 for x in plans if x[-1]), "positions_added": 0, "positions_retired": 0, "tasks_added": 0,
                  "tasks_changed": 0, "tasks_retired": 0, "models_linked": 0, "skipped": 0, "not_offered": 0}
        kind_count = {"position_added": "positions_added", "position_removed": "positions_retired",
                      "task_added": "tasks_added", "task_changed": "tasks_changed", "task_retired": "tasks_retired",
                      "model_linked": "models_linked"}
        rows = []
        for top, take, skip, nope, left, writes in plans:
            for c in take:
                counts[kind_count[c["kind"]]] += 1
            counts["skipped"] += len(skip)
            counts["not_offered"] += len(nope)
            rows.append({"serial": self._built_serial(top), "top_position_id": top["id"],
                         "rev": top.get("design_rev", ""), "changes": take, "skipped": skip,
                         "not_offered": nope, "behind": len(skip) + len(nope) + len(left), "written": writes})
        out = {"dry_run": dry_run, "product": {"id": design["id"], "name": design["name"]}, "rev": rev_text,
               "counts": counts, "items": rows}
        if dry_run:
            planned = [(self._built_serial(top), take) for top, take, *_, writes in plans if writes]
            return out | ({"spread": self.spread_to_apply(planned, spread_from)} if spread_from else {})
        apply_id = new_id()
        record = []
        self._event_tag = {"apply_id": apply_id}
        try:
            for top, take, *_, writes in plans:
                if writes:
                    record.append(self._apply_one(top, take, rev_text, ctx))
            spread = self.spread_applied(record, spread_from) if spread_from else []
        finally:
            self._event_tag = None
        self._emit("design.applied", {"apply_id": apply_id, "design_position_id": design["id"],
                                      "items": [r["top"] for r in record], "rev": rev_text, "on": self.today(),
                                      "counts": counts, "record": record})
        return out | {"apply_id": apply_id, **({"spread": spread} if spread_from else {}),
                      "message": f"Applied to {_plural(len(record), 'item')}; they're on revision {rev_text}."}

    def _carried_map(self, top_id: str) -> dict[str, str]:
        return {loc["design_location_id"]: loc["id"] for loc in self.s.nodes(self.org, "Location")
                if loc.get("carried_by") == top_id and loc.get("design_location_id") and not loc.get("retired")}

    def _apply_one(self, top: dict, take: list[dict], rev: str, ctx: dict) -> dict:
        """Write one item's changes; what it had before, for the undo."""
        unit = self._unit_map(top["id"])
        today = self.today()
        rec: dict = {"top": top["id"], "old_rev": top.get("design_rev", ""), "positions_added": [],
                     "positions_retired": [], "tasks_added": [], "task_changes": [], "tasks_retired": [],
                     "tasks_retired_with": [], "models_linked": []}
        by_kind: dict[str, list[dict]] = {}
        for c in take:
            by_kind.setdefault(c["kind"], []).append(c)
        places = self._carried_map(top["id"])
        for c in by_kind.get("position_added", []):
            src = self._get(c["design_id"], "Position")
            parent = unit[ctx["parent"][src["id"]]]
            new = new_id()
            plan = self._copy_read(src, new, src["name"], parent)
            task_map: dict[str, str] = {}
            self._copy_write(plan, new, parent, today, place_map=places, task_map=task_map)
            mapping = {s["id"]: pid for s, pid, *_ in plan}
            for s_id, pid in mapping.items():
                self._emit("position.implements", {"position_id": pid, "design_position_id": s_id, "design_rev": rev})
            self._stamp_task_copies(task_map)
            self._copy_model_links(mapping)
            self._copy_design_meters(mapping)
            rec["positions_added"] += list(mapping.values())
        for c in sorted(by_kind.get("position_removed", []), key=lambda c: -len(self._ancestor_ids(c["built_id"]))):
            pid = c["built_id"]
            for t in self._tasks_on(pid):
                self._emit("task.retired", {"id": t["id"], "on": today, "reason": "Retired on the design."})
                rec["tasks_retired_with"].append(t["id"])
            self._emit("position.retired", {"id": pid, "on": today, "reason": "Retired on the design."})
            rec["positions_retired"].append(pid)
        for c in by_kind.get("task_added", []):
            dt = self._get(c["design_id"], "Task")
            bpid = unit[self._task_subject(dt)]
            rec["tasks_added"].append(self._copy_task(dt, bpid, today))
        for c in by_kind.get("task_changed", []):
            dt, copy = self._get(c["design_id"], "Task"), self._get(c["built_id"], "Task")
            changes = {k: dt.get(k) for k in TASK_FIELDS if dt.get(k) != copy.get(k)}
            rec["task_changes"].append({"id": copy["id"], "old": {k: copy.get(k) for k in changes},
                                        "old_settings": {k: copy.get(k) for k in SETTINGS if copy.get(k) is not None},
                                        "old_from_design": copy.get("from_design")})
            emit_settings(self._emit, copy["id"], self._settings_for(dt, self._task_subject(copy)), copy)
            self._emit("task.updated", {"id": copy["id"], "changes": changes | {
                "from_design": {"task_id": dt["id"], "hash": self._task_print(dt)}}})
        for c in by_kind.get("task_retired", []):
            self._emit("task.retired", {"id": c["built_id"], "on": today, "reason": "Retired on the design."})
            rec["tasks_retired"].append(c["built_id"])
        for c in by_kind.get("model_linked", []):
            link = self._get(c["design_id"], "ModelLink")
            rec["models_linked"].append(self._copy_one_link(link, unit[link["position_id"]]))
        self._emit("position.implements", {"position_id": top["id"], "design_position_id": top["design_position_id"],
                                           "design_rev": rev})
        return rec

    def _task_subject(self, task: dict) -> str:
        on = [n for n in self.s.out(self.org, task["id"], "ON")]
        return on[0]["id"] if on else ""

    def _copy_task(self, dt: dict, built_pid: str, today: str) -> str:
        """A design task's copy on a built position (its modes matched by their words)."""
        from backend.maintenance.projectors.tasks import _TASK_EXTRAS

        by_text = {(fm.get("text") or "").strip().lower(): fm["id"] for fm in self._modes_on(built_pid)}
        linked = []
        for fm in self.s.out(self.org, dt["id"], "MITIGATES"):
            got = by_text.get((fm.get("text") or "").strip().lower())
            if got and got not in linked:
                linked.append(got)
        tid = new_id()
        self._emit("task.added", {
            "id": tid, "position_id": built_pid, "failure_mode_id": linked[0] if linked else None, "start": today,
            **{k: dt.get(k) for k in ("outcome", "interval", "unit")},
            **{k: dt[k] for k in _TASK_EXTRAS if k in dt and k != "point_id"}, "name": dt.get("name") or "",
        } | ({"failure_mode_ids": linked} if len(linked) > 1 else {}))
        emit_settings(self._emit, tid, self._settings_for(dt, built_pid))
        self._emit("task.updated", {"id": tid, "changes": {"from_design": {"task_id": dt["id"],
                                                                            "hash": self._task_print(dt)}}})
        return tid

    # -- Undo

    def _undo_blocker(self, a: dict) -> str | None:
        """Why an Apply can't be undone any more (something recorded on a position it added), or None."""
        reports = {r.get("position_id") for r in self.s.nodes(self.org, "FailureReport")}
        ctx = {"reports": {pid: 1 for pid in reports if pid}}
        for rec in a.get("record") or []:
            for pid in rec.get("positions_added") or []:
                node = self.s.node(self.org, pid) or {}
                facts = self._history_facts(pid, ctx)
                if facts:
                    return f"{node.get('name') or 'A position it added'}: {facts[0].lower()} recorded since."
        return None

    def undo_apply(self, apply_id: str) -> dict:
        """Undo an Apply: the reversing events (tagged with its apply_id), then design.apply_undone.
        Refused once something is recorded on a position it added. A task edited on the item since is
        left as it is (listed in ``skipped``)."""
        a = self._get(str(apply_id or ""), "DesignApply")
        if a.get("undone"):
            raise _errors.Invalid("That Apply was undone already.")
        blocked = self._undo_blocker(a)
        if blocked:
            raise _errors.Invalid(f"It can't be undone: {blocked}")
        today = self.today()
        skipped: list[str] = []
        self._event_tag = {"apply_id": a["id"]}
        try:
            for rec in a.get("record") or []:
                for lid in rec.get("models_linked") or []:
                    link = self.s.node(self.org, lid) or {}
                    if link and not link.get("removed"):
                        self._emit("position.model_unlinked", {"id": lid, "on": today})
                for tid in (rec.get("tasks_added") or []) + [t for pid in rec.get("positions_added") or []
                                                             for t in [x["id"] for x in self._tasks_on(pid)]]:
                    task = self.s.node(self.org, tid) or {}
                    if task and not task.get("retired"):
                        self._emit("task.retired", {"id": tid, "on": today, "reason": UNDONE})
                for ch in rec.get("task_changes") or []:
                    task = self.s.node(self.org, ch["id"]) or {}
                    if self._edited_on_item(task):
                        skipped.append(f"{task.get('name') or 'A task'} was edited on the item since: left as it is.")
                        continue
                    if "old_settings" in ch:
                        emit_settings(self._emit, ch["id"], ch["old_settings"], task)
                    self._emit("task.updated", {"id": ch["id"], "changes": dict(ch["old"])
                                                | {"from_design": ch.get("old_from_design")}})
                for tid in (rec.get("tasks_retired") or []):
                    task = self.s.node(self.org, tid) or {}
                    if task.get("retired"):
                        self._emit("task.restored", {"id": tid, "on": today})
                for pid in reversed(rec.get("positions_retired") or []):
                    node = self.s.node(self.org, pid) or {}
                    if node.get("retired"):
                        self._emit("position.restored", {"id": pid, "on": today})
                for tid in rec.get("tasks_retired_with") or []:
                    task = self.s.node(self.org, tid) or {}
                    if task.get("retired"):
                        self._emit("task.restored", {"id": tid, "on": today})
                added = rec.get("positions_added") or []
                depth = {pid: len(self._ancestor_ids(pid)) for pid in added}
                for pid in sorted(added, key=lambda p: -depth[p]):
                    node = self.s.node(self.org, pid) or {}
                    if node and not node.get("retired"):
                        self._emit("position.retired", {"id": pid, "on": today, "reason": UNDONE})
                top = self.s.node(self.org, rec["top"]) or {}
                if top:
                    self._emit("position.implements", {"position_id": rec["top"],
                                                       "design_position_id": top.get("design_position_id"),
                                                       "design_rev": rec.get("old_rev") or ""})
        finally:
            self._event_tag = None
        self._emit("design.apply_undone", {"apply_id": a["id"], "on": today})
        return {"apply_id": a["id"], "undone": True, "items": len(a.get("record") or []), "skipped": skipped,
                "message": f"Undone: {_plural(len(a.get('record') or []), 'item')} back as they were."}

    # -- Follow the design again

    def _follow_pair(self, kind: str, copy_id: str) -> tuple[dict, dict]:
        """(the item's copy, the design's) for a copy edited on the item."""
        if kind == "group":
            copy = self._get(copy_id, "RedundancyGroup")
            design = self.s.node(self.org, copy.get("design_group_id") or "", "RedundancyGroup")
        elif kind == "model":
            copy = self._get(copy_id, "ModelLink")
            src = copy.get("source") or {}
            design = self.s.node(self.org, src.get("design_link_id") or "", "ModelLink") if copy.get("role") == "design" \
                else None
        elif kind == "task":
            copy = self._get(copy_id, "Task")
            design = self.s.node(self.org, (copy.get("from_design") or {}).get("task_id") or "", "Task")
            if design is None:
                # A copy from before tasks knew their design task: the design task of that name.
                pos = self.s.node(self.org, self._task_subject(copy)) or {}
                dp = pos.get("design_position_id")
                design = next((t for t in (self._tasks_on(dp) if dp else [])
                               if (t.get("name") or "").strip().lower() == (copy.get("name") or "").strip().lower()), None)
        else:
            raise _errors.Invalid(f"kind is one of {', '.join(FOLLOW_KINDS)}.")
        if design is None or design.get("retired") or design.get("removed"):
            raise _errors.Invalid("Its design's copy is gone: there's nothing to follow.")
        return copy, design

    def _follow_view(self, kind: str, node: dict) -> dict:
        if kind == "group":
            return {"name": node.get("name") or "", "k": node.get("k"), "mode": node.get("mode") or "active",
                    "standby": node.get("standby") or "", "members": len(self._members(node["id"]))}
        if kind == "model":
            return {"name": node.get("name") or "", "model_type": node.get("model_type"),
                    "model_id": node.get("model_id")}
        return {k: node.get(k) for k in TASK_FIELDS}

    def follow_design(self, kind: str, copy_id: str, dry_run: bool = True) -> dict:
        """Make a built item's copy edited there follow its design's again (a redundancy set, a model
        link or a task; a mission goes through built_missions.follow_mission). dry_run (default) shows
        the item's copy beside the design's; then it's set to the design's and follows it until it's
        edited on the item again."""
        copy, design = self._follow_pair(kind, str(copy_id or ""))
        out = {"kind": kind, "copy_id": copy["id"], "design_id": design["id"], "dry_run": dry_run,
               "mine": self._follow_view(kind, copy), "design": self._follow_view(kind, design)}
        if dry_run:
            return out
        if kind == "group":
            have = [m["id"] for m in self._members(copy["id"])]
            unit = self._unit_map(self._top_of(have[0])["id"]) if have else {}
            want = [unit[m["id"]] for m in self._members(design["id"]) if m["id"] in unit]
            k = int(design.get("k") or 1)
            if len(want) < 2 or not 1 <= k < len(want):
                raise _errors.Invalid("The design's set can't stand on this item (some of its positions aren't on it).")
            for pid in [p for p in want if p not in have]:
                if self._in_live_group(pid):
                    raise _errors.Invalid("One of the design's positions is in another set on this item: take it out "
                                     "first.")
            for pid in [p for p in want if p not in have]:
                self._emit("group.member_added", {"group_id": copy["id"], "position_id": pid})
            for pid in [p for p in have if p not in want]:
                self._emit("group.member_removed", {"group_id": copy["id"], "position_id": pid})
            self._emit("group.updated", {"id": copy["id"], "changes": {
                k2: design.get(k2) for k2 in ("name", "k", "mode", "standby") if design.get(k2) is not None}})
            if design.get("start_probability") is not None or design.get("dormancy") is not None:
                self._emit("group.standby_set", {"group_id": copy["id"], "start_probability": design.get("start_probability"),
                                                 "dormancy": design.get("dormancy")})
        elif kind == "model":
            self._emit("position.model_relinked", {"id": copy["id"], "model_id": design["model_id"],
                                                   "name": design.get("name") or "", "note": design.get("note") or ""})
        else:
            emit_settings(self._emit, copy["id"], self._settings_for(design, self._task_subject(copy)), copy)
            self._emit("task.updated", {"id": copy["id"], "changes": {k: design.get(k) for k in TASK_FIELDS} | {
                "from_design": {"task_id": design["id"], "hash": self._task_print(design)}}})
        self._emit("copy.follow_reset", {"kind": kind, "copy_id": copy["id"], "design_id": design["id"],
                                         "on": self.today()})
        return out | {"follows_design": True, "message": "It follows the design's again."}
