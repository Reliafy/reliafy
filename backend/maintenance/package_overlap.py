"""How a top package's visits relate to other packages on the same asset (Dec 2026): recorded and
read back only.

Three kinds of link, each from one top package to others on its asset:

* ``covers``: when this package's visit falls in another's window, that other visit isn't held
  (an annual overhaul covers the quarterly service);
* ``joins``: when another package's visit falls in this one's window, this one moves to it and is
  done at the same stop (a lubrication round joins the inspection);
* ``needs``: this package is done only at another's visits (an oil change needs the shutdown).

With them, ``early_days`` (how many days before its date a visit may be brought forward; the late
side stays the package's ``tolerance`` in days) and ``when_covered``: what the package's own clock
does after a visit of it was covered or moved: ``restart`` (count again from that visit), ``keep``
(stay on its own dates) or None, by its timing (fixed dates keep their dates; counted from the last
visit, or by operating hours, counts again).

New event (older logs replay unchanged): ``package.overlap_set {id, covers, joins, needs,
early_days, when_covered, on}``. It carries the whole setting each time, a replacement, not a
patch; the projector writes one field, ``overlap``, on the package (None when nothing is set).

Nothing here works out dates. Due dates, next visits, work orders and forecasts read none of it:
each package's visits are still worked out on their own.

"Same asset" is what a package read's ``asset`` says: the top of the position tree the package
lives in (``_package_subject``, where its tasks meet). A package on a location has no asset, so it
takes no links (its window and clock can still be set).
"""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _list

LINKS = ("covers", "joins", "needs")
CLOCKS = ("restart", "keep")
#: when_covered's word for "by its timing" (stored as None).
BY_TIMING = "by_timing"
MAX_EARLY_DAYS = 366
MAX_LINKS = 50  # packages named in one list

# The other direction of each link, as a package read names it.
REVERSE = {"covers": "covered_by", "joins": "joined_by", "needs": "needed_by"}

# Rough days in each calendar unit: only to order a strategy's packages longest first.
_UNIT_DAYS = {"days": 1.0, "weeks": 7.0, "months": 30.44, "years": 365.25}


def _overlap_set(s: GraphStore, org: str, p: dict) -> None:
    setting = {"covers": list(p.get("covers") or []), "joins": list(p.get("joins") or []),
               "needs": list(p.get("needs") or []), "early_days": int(p.get("early_days") or 0),
               "when_covered": p.get("when_covered")}
    empty = not any(setting[k] for k in LINKS) and not setting["early_days"] and setting["when_covered"] is None
    s.patch_node(org, p["id"], {"overlap": None if empty else setting})


PROJECTORS = {"package.overlap_set": _overlap_set}


def stored(pkg: dict) -> dict:
    """A package's setting as stored, with the defaults filled in."""
    value = pkg.get("overlap") or {}
    return {"covers": list(value.get("covers") or []), "joins": list(value.get("joins") or []),
            "needs": list(value.get("needs") or []), "early_days": int(value.get("early_days") or 0),
            "when_covered": value.get("when_covered")}


def resolved_clock(pkg: dict) -> str:
    """restart or keep: the stored choice, else by its timing (fixed dates keep; counted from the last
    visit, or by operating hours, restart)."""
    chosen = (pkg.get("overlap") or {}).get("when_covered")
    if chosen in CLOCKS:
        return chosen
    return "restart" if pkg.get("timing") == "from_last_visit" or pkg.get("unit") == "hours" else "keep"


def _early_days(value) -> int:
    if isinstance(value, bool):
        raise Invalid("early_days is a whole number of days from 0 to 366 (how early a visit may be brought "
                      "forward).")
    try:
        days = float(value)
    except (TypeError, ValueError, OverflowError):
        raise Invalid("early_days is a whole number of days from 0 to 366 (how early a visit may be brought "
                      "forward).") from None
    if not days.is_integer() or not 0 <= days <= MAX_EARLY_DAYS:
        raise Invalid("early_days is a whole number of days from 0 to 366 (how early a visit may be brought "
                      "forward).")
    return int(days)


def _when_covered(value) -> str | None:
    if value == BY_TIMING:
        return None
    if value not in CLOCKS:
        raise Invalid("when_covered is restart (count again from the visit that covered it), keep (stay on its own "
                      "dates) or by_timing (on the plan's dates, keep; counted from the day it was done, or by hours, "
                      "restart).")
    return value


def _loop(edges: dict[str, list[tuple[str, str]]]) -> list[tuple[str, str, str]] | None:
    """A loop in ``edges`` ({from: [(to, how)]}) as its links [(from, how, to)], or None."""
    state: dict[str, int] = {}
    path: list[tuple[str, str, str]] = []

    def visit(node: str) -> list[tuple[str, str, str]] | None:
        state[node] = 1
        for to, how in edges.get(node, ()):
            if state.get(to) == 1:
                start = next(i for i, link in enumerate(path + [(node, how, to)]) if link[0] == to)
                return (path + [(node, how, to)])[start:]
            if state.get(to) is None:
                path.append((node, how, to))
                found = visit(to)
                if found:
                    return found
                path.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if state.get(node) is None:
            found = visit(node)
            if found:
                return found
    return None


class PackageOverlapOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: how a top package's visits relate to
    others on the same asset (recorded and read; no dates are worked out from it)."""

    def _overlap_asset(self, pkg: dict) -> str | None:
        """The asset a top package is on (a package read's ``asset``): None on a location."""
        subject = self._package_subject(pkg)
        if subject is None or subject["label"] != "Position":
            return None
        return self._asset_top(subject["id"])

    def _overlap_target(self, pkg: dict, asset: str | None, ref, where: str) -> str:
        """One package named in a list, checked: a live top package on the same asset, not this one."""
        ref = str(ref or "")
        other = self.s.node(self.org, ref) if ref else None
        if other is None or other.get("label") != "WorkPackage":
            raise Invalid(f"{where}: there's no work package {ref or '(blank)'}. Use the package ids from maintenance "
                          "list.packages.")
        if other["id"] == pkg["id"]:
            raise Invalid(f"{where}: {pkg['name']} can't name itself.")
        if other.get("retired"):
            raise Invalid(f"{where}: {other['name']} has been retired. Restore it first, or leave it out.")
        chain = self._package_chain(other)
        if len(chain) > 1:
            raise Invalid(f"{where}: {other['name']} is a layer on {chain[-1]['name']} and visits with it. Name the "
                          f"top package, {chain[-1]['name']}, instead.")
        if asset is None:
            raise Invalid(f"{where}: {pkg['name']} is on a location, not on an asset's positions, so it can't link to "
                          "other packages. Its early_days and when_covered can still be set.")
        if self._overlap_asset(other) != asset:
            raise Invalid(f"{where}: {other['name']} isn't on the same asset as {pkg['name']}. Links are only between "
                          "packages on one asset's positions.")
        return other["id"]

    def set_package_overlap(self, package_id, covers=None, joins=None, needs=None, early_days=None,
                            when_covered=None) -> dict:
        """How a top package's visits relate to other packages on the same asset: the packages it
        covers, joins and needs, how many days early a visit may be brought forward (the late side is
        its tolerance) and its clock after a covered or moved visit (restart, keep, or by_timing).
        None keeps what's stored; an empty list clears a list. Recorded and read back only: no due
        date, visit or forecast changes with it."""
        pkg = self._live_package(package_id)
        chain = self._package_chain(pkg)
        if len(chain) > 1:
            raise Invalid(f"{pkg['name']} is a layer on {chain[-1]['name']} and visits with it: set how visits meet "
                          f"on the top package, {chain[-1]['name']}.")
        setting = stored(pkg)
        asset = self._overlap_asset(pkg)
        for name, value in (("covers", covers), ("joins", joins), ("needs", needs)):
            if value is None:
                continue
            ids = [self._overlap_target(pkg, asset, ref, name)
                   for ref in _list(value, f"packages in {name}", MAX_LINKS)]
            setting[name] = list(dict.fromkeys(ids))
        if early_days is not None:
            setting["early_days"] = _early_days(early_days)
        if when_covered is not None:
            setting["when_covered"] = _when_covered(when_covered)
        seen: dict[str, str] = {}
        for name in LINKS:
            for ref in setting[name]:
                if ref in seen:
                    other = (self.s.node(self.org, ref) or {}).get("name") or ref
                    raise Invalid(f"{other} is in both {seen[ref]} and {name}: a package goes in one list only.")
                seen[ref] = name
        self._check_overlap_loop(pkg, setting)
        if setting != stored(pkg):
            self._emit("package.overlap_set", {"id": pkg["id"], **setting, "on": self.today()})
        return self.package(pkg["id"])

    def _check_overlap_loop(self, pkg: dict, setting: dict) -> None:
        """The links over every live package, this one's as it would be, read as "the first outranks
        the second" (it covers it, it's joined by it, it's needed by it), may not go round in a loop."""
        edges: dict[str, list[tuple[str, str]]] = {}
        for other in self.s.nodes(self.org, "WorkPackage"):
            if other.get("retired"):
                continue
            own = setting if other["id"] == pkg["id"] else stored(other)
            for ref in own["covers"]:
                edges.setdefault(other["id"], []).append((ref, "covers"))
            for name in ("joins", "needs"):
                for ref in own[name]:
                    edges.setdefault(ref, []).append((other["id"], REVERSE[name]))
        found = _loop(edges)
        if found:
            def name_of(ref):
                return (self.s.node(self.org, ref) or {}).get("name") or ref
            words = {"covers": "covers", "joined_by": "is joined by", "needed_by": "is needed by"}
            text = "; ".join(f"{name_of(a)} {words[how]} {name_of(b)}" for a, how, b in found)
            raise Invalid(f"These links go round in a loop: {text}. Take one of them off.")

    # -- reads --

    def _overlap_index(self) -> dict[str, dict[str, list[str]]]:
        """For each package, the packages linking to it: {id: {covered_by, joined_by, needed_by}}."""
        memo = self._memo.get("overlap_index")
        if memo is not None:
            return memo
        out: dict[str, dict[str, list[str]]] = {}
        for other in sorted(self.s.nodes(self.org, "WorkPackage"), key=lambda x: (x["name"].lower(), x["id"])):
            if not other.get("overlap"):
                continue
            own = stored(other)
            for name in LINKS:
                for ref in own[name]:
                    out.setdefault(ref, {}).setdefault(REVERSE[name], []).append(other["id"])
        self._memo["overlap_index"] = out
        return out

    def _overlap_ref(self, ref: str) -> dict:
        """A linked package as a read names it: id, name and status (active, paused, retired)."""
        node = self.s.node(self.org, ref)
        if node is None or node.get("label") != "WorkPackage":
            return {"id": ref, "name": None, "status": "missing"}
        return {"id": ref, "name": node["name"], "status": self._package_status(self._package_chain(node))}

    def _overlap_view(self, pkg: dict) -> dict | None:
        """A top package's links, window and clock (None for a layer: it visits with its top package)."""
        if self._package_parent(pkg["id"]) is not None:
            return None
        own = stored(pkg)
        late = self._tolerance_days(pkg)
        clock = resolved_clock(pkg)
        theirs = self._overlap_index().get(pkg["id"], {})
        how = "counts again from the visit that covered or moved it" if clock == "restart" else "keeps its own dates"
        out = {name: [self._overlap_ref(ref) for ref in own[name]] for name in LINKS}
        out |= {"early_days": own["early_days"], "late_days": late, "when_covered": own["when_covered"],
                "clock": clock,
                "text": f"{own['early_days']} days early, {late} days late; when covered, it {how}"
                        + ("" if own["when_covered"] else " (by its timing)")}
        out |= {back: [self._overlap_ref(ref) for ref in theirs.get(back, [])] for back in REVERSE.values()}
        return out

    def package_strategy(self, position_id) -> dict:
        """Every live top package on the asset a position is in (packages on its positions; not on
        locations), longest interval first, each with its cadence, window and links, and ``flags``
        about the links as recorded. No dates: nothing is worked out from the links here."""
        position = self._get(str(position_id or ""), "Position")
        asset = self._asset_top(position["id"])
        rows, on_asset = [], set()
        for pkg in self.s.nodes(self.org, "WorkPackage"):
            if pkg.get("retired") or self._package_parent(pkg["id"]) is not None:
                continue
            if self._overlap_asset(pkg) != asset:
                continue
            on_asset.add(pkg["id"])
            every = float(pkg["every"])
            # Longest first; a package by operating hours is placed as if running all day (24 h a day).
            length = every / 24.0 if pkg["unit"] == "hours" else every * _UNIT_DAYS.get(pkg["unit"], 1.0)
            rows.append((-length, pkg["name"].lower(), pkg["id"], {
                "id": pkg["id"], "name": pkg["name"], "status": self._package_status([pkg]),
                "timing": pkg["timing"], "cadence": {"every": pkg["every"], "unit": pkg["unit"],
                                                     "text": self._cadence_text(pkg)},
                "trade": pkg.get("trade", ""), "shutdown": bool(pkg.get("shutdown")),
                "overlap": self._overlap_view(pkg)}))
        rows.sort(key=lambda r: r[:3])
        packages = [r[3] for r in rows]
        flags = []
        by_id = {p["id"]: p for p in packages}
        for p in packages:
            view = p["overlap"]
            for name in LINKS:
                for ref in view[name]:
                    entry = {"package": p["id"], name: ref["id"]}
                    if ref["status"] in ("paused", "retired", "missing"):
                        flags.append({"kind": f"linked_package_{ref['status']}", **entry})
                    elif ref["id"] not in on_asset:
                        flags.append({"kind": "linked_package_other_asset", **entry})
                    other = by_id.get(ref["id"])
                    if name == "covers" and other and not other["overlap"]["early_days"] \
                            and not other["overlap"]["late_days"]:
                        flags.append({"kind": "same_day_only", **entry})
                    if name == "needs" and other and not other["shutdown"]:
                        flags.append({"kind": "needs_not_a_shutdown", **entry})
        return {"asset": self._subject_brief(self.s.node(self.org, asset)), "packages": packages, "flags": flags}
