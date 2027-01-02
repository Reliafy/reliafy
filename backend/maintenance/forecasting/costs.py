"""Planned cost by kind (labour, materials, visits), the visits a package makes, what a cost
rests on, and the prompts for what's missing."""

from __future__ import annotations

from datetime import date

import numpy as np

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance
from backend.maintenance.forecasting.windows import _money
from backend.maintenance.package_overlap import LINKS
from backend.maintenance.forecasting.lives import _mode_tasks, _pf_of


# ---- planned cost by kind, and what's missing --------------------------------------------------

def _split_each(view: dict) -> tuple[float, float]:
    """One doing of a task, its cost by kind: (labour, parts and consumables), from its LSA lines
    (labour at the trade rates; spares at their unit cost; consumables). A typed cost is what's
    charged: the LSA's parts are taken from it first, then its labour; what the LSA doesn't price is
    the rest of the planned cost ("other")."""
    cost = view.get("cost") or {}
    lsa = cost.get("lsa") or {}
    lab = float(lsa.get("labour_cost") or 0.0)
    mat = float(lsa.get("materials_cost") or 0.0)
    amount = cost.get("amount")
    if amount is None:
        return 0.0, 0.0
    if cost.get("source") == "typed":
        mat = min(mat, float(amount))
        lab = min(lab, float(amount) - mat)
    return lab, mat


def _planned_split(planned, lab, mat, visits=0.0) -> dict:
    planned, lab, mat, visits = float(planned), float(lab), float(mat), float(visits)
    return {"labour_cost": _money(lab), "materials_cost": _money(mat), "visits_cost": _money(visits),
            "other_planned_cost": _money(max(0.0, planned - lab - mat - visits))}


def _visits(m: Maintenance, tasks_out: list[dict], starts: list, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Each visit's cost besides its tasks (visit_costs.py), by period: (cost, count). A package's
    visit_cost once each time its tasks fall due together, whatever positions they're on; a task in no
    package with a visit_cost, each time it does. Visits to the same position at the same time (or the
    same day, on the calendar) are one, charged the largest visit cost among them once."""
    visits = visit_list(m, tasks_out)
    cost_arr, count_arr = np.zeros(n), np.zeros(n)
    day_starts = np.array(starts)
    for cost, day in visits.values():
        idx = max(0, min(n - 1, int(np.searchsorted(day_starts, date.fromisoformat(day), side="right")) - 1))
        cost_arr[idx] += cost
        count_arr[idx] += 1
    return cost_arr, count_arr


def _shutdown_of(entry: dict | None) -> tuple[str, float] | None:
    """(package id, cost each shut) for a task in an active shutdown package with a cost, else None."""
    if not entry or not entry["active"]:
        return None
    for pkg in (entry["package"], entry["root"]):
        sd = pkg.get("shutdown") or {}
        if sd.get("cost"):
            return pkg["id"], float(sd["cost"])
    return None


def _linked_assets(m: Maintenance, roots: set) -> dict[str, str]:
    """Of these top packages, the ones linked to another (package_overlap.py), each with the asset they're on."""
    index = m._overlap_index()
    out = {}
    for ref in roots if index else ():
        pkg = m.s.node(m.org, ref)
        if pkg and (ref in index or any(m._links(pkg)[how] for how in LINKS)):
            out[ref] = m._overlap_asset(pkg)
    return {ref: asset for ref, asset in out.items() if asset}


def visit_list(m: Maintenance, tasks_out: list[dict]) -> dict:
    """The visits with a cost of their own: {(position id, moment or day): (cost, day)}, one entry a visit
    (see _visits), named by one of its tasks. A package's visit is one visit however many positions its
    tasks are on. Where visits meet on a position at the same time (two packages, or a task's own), they're
    one, charged the largest cost among them; so are those of packages linked to each other, on an asset the same day,
    whichever of its positions their tasks are on (visits_meet.py: one stop). A shutdown package's cost each shut (shutdowns.py) is charged
    once a shut, on the first visit of that day among its tasks (PLN-J13: May's 77,275 was left out)."""
    index = m._package_index()
    found: list[tuple] = []  # (its position and time, its package or None, day, cost, shutdown)
    at: dict = {}  # (package, position, day): the times that day its tasks there fall due
    for t in tasks_out:
        entry = index.get(t["id"])
        if entry:
            cost = 0.0 if not entry["active"] else max(float(entry["root"].get("visit_cost") or 0),
                                                       float(entry["package"].get("visit_cost") or 0))
        else:
            cost = float((m.s.node(m.org, t["id"]) or {}).get("visit_cost") or 0)
        shut = _shutdown_of(entry)
        if not cost and shut is None:
            continue
        root = entry["root"]["id"] if entry else None
        keys = t["moments"] if len(t["moments"]) == len(t["dates"]) else t["dates"]
        for key, day in zip(keys, t["dates"]):
            k = (t["position"]["id"], key or day)
            found.append((k, root, day, cost, shut))
            if root and k[1] != day:
                at.setdefault((root, k[0], day), set()).add(k[1])
    one: dict = {}  # which visit each position and time is part of, by one of them

    def visit(k):
        while one.setdefault(k, k) != k:
            k = one[k]
        return k

    linked = _linked_assets(m, {root for _k, root, _d, _c, _s in found if root})
    # A package's first time that day at one position is the visit that's its first at another, its
    # second is their second (a round done twice a day): meters reach a limit at slightly different times.
    same: dict = {}
    for k, root, day, _cost, _shut in found:
        mine = visit(k)
        if root:
            times = sorted(at.get((root, k[0], day), ()))
            first = visit(same.setdefault((root, day, times.index(k[1]) if k[1] in times else 0), k))
            if first != mine:
                one[mine] = first
        stop = linked.get(root) if root else None
        if stop is not None:
            mine, first = visit(k), visit(same.setdefault((stop, day), k))
            if first != mine:
                one[mine] = first
    visits: dict = {}
    shuts: dict = {}
    for k, _root, day, cost, shut in found:
        k = visit(k)
        if cost:
            visits[k] = (max(cost, visits.get(k, (0.0, day))[0]), day)
        if shut is not None:
            shuts.setdefault((shut[0], day), (k, shut[1], day))
    for k, extra, day in shuts.values():
        visits[k] = (visits.get(k, (0.0, day))[0] + extra, day)
    return visits


def _cost_basis_words(t: dict, unpriced: list[dict]) -> dict:
    """What each cost rests on, in words, for the screen and the tool."""
    planned = ("Planned: each task's cost each time × the times it falls due. Labour is its LSA's labour at the "
               "trade rates, parts and consumables its LSA's lines; each visit's call-out and setup (the package's visit "
               "cost, once a visit) and a shutdown's cost each shut (once a shut); a typed cost the LSA doesn't "
               "explain is \"other\".")
    unplanned = ("Unplanned: expected failures × what a failure costs (its repair, plus its downtime × the cost of "
                 "an hour down), each figure the failure mode's own, else its position class's.")
    if unpriced:
        names = ", ".join(sorted({f"{r['position']['name']}: {r['name']}" for r in unpriced}))
        unplanned += f" Not costed (no failure cost set): {names}."
    return {"planned": planned, "unplanned": unplanned}


def _explorer_link(position_id: str, root, tab: str, sel: str | None = None, **extra) -> str:
    from urllib.parse import urlencode

    q = {"arrange": "positions", **({"root": root} if root else {}), "sel": sel or position_id, "tab": tab, **extra}
    return "/asset-register/explorer?" + urlencode(q)


def _prompts(m: Maintenance, fetch, tree, tasks_out: list[dict], models: list[dict], root) -> dict:
    """What to enter for the forecast to count more (plan step 1, Nov 2026), each with a link to
    where it's entered: tasks with no modelled effect on failures, failure modes with no failure
    cost, and on-condition checks with no P-F interval."""
    counted_ids: set = set()
    why: dict = {}
    for r in models:
        for c in r.get("tasks_counted") or []:
            counted_ids.add(c["task"]["id"])
        for c in r.get("tasks_not_counted") or []:
            why.setdefault(c["task"]["id"], c)
    lives_for: set = set()
    for r in models:
        if r.get("failure_modes"):
            lives_for.update(x["id"] for x in r["failure_modes"])
        else:
            lives_for.update(fm["id"] for fm in m._modes_on(r["position"]["id"]))
    no_effect, seen = [], set()
    for t in tasks_out:
        if t["id"] in counted_ids or t["id"] in seen or why.get(t["id"], {}).get("support"):
            continue
        seen.add(t["id"])
        serves = [fm for fm in m.s.out(m.org, t["id"], "MITIGATES") if not fm.get("retired")]
        if t["id"] in why:
            reason = why[t["id"]]["reason"]
        elif not serves:
            reason = "it serves no failure mode, so no failure here changes with it"
        elif not any(fm["id"] in lives_for for fm in serves):
            reason = "its failure modes have no life model in this forecast"
        else:
            reason = "it has no modelled effect on failures"
        link_tab, extra = ("models", {}) if reason.startswith("its failure modes have no life") else (
            "maintenance", {"mtask": t["id"]})
        no_effect.append({"task": {"id": t["id"], "name": t["name"]}, "position": t["position"], "reason": reason,
                          "link": _explorer_link(t["position"]["id"], root, link_tab, **extra)})
    no_cost, no_pf, pf_seen = [], [], set()
    for node, _depth in tree:
        here = {"id": node["id"], "name": node.get("name", "")}
        for fm in m._modes_on(node["id"]):
            c = m.failure_consequence(node, [fm["id"]])
            if c["per_failure"] is None:
                no_cost.append({"mode": {"id": fm["id"], "text": fm.get("text") or ""}, "position": here,
                                "counted": fm["id"] in lives_for,
                                "link": _explorer_link(node["id"], root, "maintenance", addtask=node["id"], fm=fm["id"],
                                                       respond="failure")})
        if fetch is None:
            continue
        for x in _mode_tasks(m, node, None):
            task = x["task"]
            if x["outcome"] != "on_condition" or task["id"] in pf_seen or svc._on_event_only(task):
                continue
            if _pf_of(fetch, x["evidence"]) is None:
                pf_seen.add(task["id"])
                no_pf.append({"task": {"id": task["id"], "name": task.get("name") or ""},
                              "mode": {"id": x["mode"]["id"], "text": x["mode"].get("text") or ""}, "position": here,
                              "link": _explorer_link(node["id"], root, "rcm", sel=x["mode"]["id"], fm=x["mode"]["id"])})
    for r in models:
        if r["cost_per_failure"] is None and not r.get("failure_modes") and not m._modes_on(r["position"]["id"]):
            # A life for every failure of a position with no failure modes: its class's cost, or a mode of its own.
            no_cost.append({"mode": None, "life": r["name"], "position": r["position"], "counted": True,
                            "reason": "a life for every failure here, with no failure mode and no class failure cost: "
                                      "add the failure mode it's for and enter its cost, or set the class's",
                            "link": _explorer_link(r["position"]["id"], root, "rcm")})
    no_cost.sort(key=lambda x: (not x["counted"], x["position"]["name"].lower()))
    return {"no_effect": no_effect, "no_failure_cost": no_cost, "no_pf": no_pf}
