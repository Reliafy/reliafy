"""Views of the Orders page kept by name: its tab and filters, for whoever saved them or for everyone (Dec 2026).

A view is only the page's address given a name: nothing in it is worked out, and opening one gives the jobs that
match it then. ``person`` "me" is whoever opens it, so one saved for everyone shows each their own.

New events (older logs replay unchanged): ``order_view.saved {id, name, tab, filters, owner, on}``, the whole view
as it is now (``owner``: the member it's only for, by their id; None: everyone's), and ``order_view.removed
{id, on}``. The filters are words in the page's address, by the same names.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterator

from backend.maintenance.assigned import priority_of
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound
from backend.maintenance.core.helpers import _text
from backend.maintenance.store import GraphStore, new_id

#: What raised a job, as the open tab's filter says it: a task, a work package, or somebody by hand.
KINDS = ("task", "package", "hand", "law")
#: What each of the page's tabs can be narrowed by, as its address says it.
TABS: dict[str, tuple[str, ...]] = {
    "open": ("location", "kind", "q", "person", "priority"),
    "due": ("location", "q", "days", "weeks"),
    "closed": ("q", "person", "priority"),
}
MAX_VIEWS = 500  # in one workspace, everybody's together
MAX_NAME = 60
MAX_WORDS = 200


def _saved(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "OrderView", {"name": p["name"], "tab": p["tab"], "filters": p["filters"],
                                           "owner": p.get("owner"), "on": p["on"]})


def _removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": True})


def export_rows(r) -> Iterator[dict]:
    """The views everyone has, for the full export (export_all.py). A person's own aren't the workspace's."""
    return (v for v in r.nodes("OrderView") if not v.get("removed") and v.get("owner") is None)


PROJECTORS = {"order_view.saved": _saved, "order_view.removed": _removed}


class OrderViewOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: the Orders page's saved views."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def _views_kept(self) -> list[dict]:
        return [v for v in self.s.nodes(self.org, "OrderView") if not v.get("removed")]

    def _views_seen(self) -> list[dict]:
        """The views the reader has: everyone's, and their own."""
        return [v for v in self._views_kept() if v.get("owner") in (None, self.actor)]

    def order_views(self) -> dict:
        """The Orders page's saved views, the reader's own and everyone's, A to Z: {views: [{id, name, tab, filters,
        everyone}]}. Somebody else's own aren't in it."""
        self._need_work_management()
        rows = [{"id": v["id"], "name": v["name"], "tab": v["tab"], "filters": dict(v["filters"]),
                 "everyone": v.get("owner") is None} for v in self._views_seen()]
        return {"views": sorted(rows, key=lambda v: (v["name"].casefold(), not v["everyone"]))}

    def _filters_given(self, tab: str, filters) -> dict[str, str]:
        if tab not in TABS:
            raise Invalid(f"A view is of one of the page's tabs: {', '.join(TABS)}.")
        if filters is not None and not isinstance(filters, dict):
            raise Invalid("The filters are given by name: {priority: 'urgent'}.")
        given = {str(k): " ".join(str(v).split()) for k, v in (filters or {}).items() if v not in (None, "")}
        extra = sorted(set(given) - set(TABS[tab]))
        if extra:
            raise Invalid(f"The {tab} tab can't be narrowed by {', '.join(extra)}.",
                          agent=f"filters for tab {tab}: {', '.join(TABS[tab])}.")
        if any(len(v) > MAX_WORDS for v in given.values()):
            raise Invalid(f"A filter is at most {MAX_WORDS} characters.")
        if given.get("kind", KINDS[0]) not in KINDS:
            raise Invalid("The kind is task (from a task), package (from a package), hand (added by hand) or law "
                          "(required by law).")
        if given.get("priority") != "none":
            priority_of(given.get("priority"))
        for key in ("days", "weeks"):
            if key in given and not (given[key].isdigit() and 0 < int(given[key]) <= 366):
                raise Invalid(f"The {key} ahead are a whole number, at most 366.")
        if "location" in given:
            self._get(given["location"], "Location")
        return {k: given[k] for k in TABS[tab] if k in given}

    def save_order_view(self, name=None, tab=None, filters=None, everyone=None, view_id=None) -> dict:
        """Keep a tab of the Orders page and its filters by name: for the person saving it, or for ``everyone`` in
        the workspace. ``view_id``: change that one instead, only what's given. Returns the views (:meth:`order_views`)
        with ``id``, the one saved. A name is used once among a person's own, and once among everyone's."""
        self._need_work_management()
        was = self._view_named(view_id) if view_id else None
        if was is None and len(self._views_kept()) >= MAX_VIEWS:
            raise LimitReached(f"A workspace holds {MAX_VIEWS} saved views at most. Delete one nobody uses first.")
        if was is not None and name is None:
            name = was["name"]
        name = " ".join(_text(name, "name", required=True, max_len=MAX_NAME).split())
        if was and tab is None and filters is None:
            tab, chosen = was["tab"], dict(was["filters"])
        else:
            tab = tab or (was["tab"] if was else "open")
            chosen = self._filters_given(tab, filters)
        owner = (was["owner"] if was else self.actor) if everyone is None else None if everyone else self.actor
        for v in self._views_seen():
            if v.get("owner") == owner and v["name"].casefold() == name.casefold() and (was is None or v["id"] != was["id"]):
                raise Invalid(f"There's a view called “{v['name']}” already. Give this one another name, or change that one.")
        id = was["id"] if was else new_id()
        new = {"name": name, "tab": tab, "filters": chosen, "owner": owner}
        if was is None or any(was.get(k) != v for k, v in new.items()):
            self._emit("order_view.saved", {"id": id, **new, "on": self.today()})
        return {**self.order_views(), "id": id}

    def _view_named(self, view_id) -> dict:
        found = next((v for v in self._views_seen() if v["id"] == view_id), None)
        if found is None:
            raise NotFound(view_id)
        return found

    def remove_order_view(self, view_id: str) -> dict:
        """Take a saved view away: the reader's own, or everyone's. No job changes. Returns the views left."""
        self._need_work_management()
        self._emit("order_view.removed", {"id": self._view_named(view_id)["id"], "on": self.today()})
        return self.order_views()
