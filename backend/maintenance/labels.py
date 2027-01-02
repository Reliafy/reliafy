"""What a printed label's code leads to (Dec 2026).

The code on a label is an address with one id in it, ``/a/<id>``: no name, tag or workspace. The id is the
asset's own, which it keeps when it's renamed or moved, so a label never has to be printed again for that.
Opening it needs a sign-in; then this finds which of the person's workspaces has it, since the one they had
open may be another. Somebody who may not see it gets the same answer as for an id that was never used.
"""

from __future__ import annotations

import re

from backend.maintenance.core.errors import NotFound

#: What a label can be on: an asset, a thing, a place, and a part where a store keeps it.
KINDS = ("Position", "Item", "Location", "Stock")
_STOCK = re.compile(r"^[^-]{12}-[^-]{12}$")


def scanned(user: dict, id) -> dict:
    """``{workspace, kind, id, all}``: ``workspace`` as X-Workspace-Id takes it, ``all`` whether the person may
    open all of Maintenance there; for a part in a store, its ``part_id`` and ``location_id`` too."""
    from backend.db import get_db
    from backend.maintenance.access import access_of
    from backend.maintenance.runtime import get_store
    from backend.services import access as access_service

    id = str(id or "")
    if _STOCK.match(id):  # as a shelf's label has it: the part and the store, by the start of each id
        id = f"stock-{id}"
    places = [(access_service.PERSONAL, user["uid"])] + [
        (t["_id"], access_service.team_principal(t["_id"])) for t in access_service.user_teams(get_db(), user["uid"])]
    store = get_store()
    for workspace, org in places:
        node = store.node(org, id)
        if node is None or node["label"] not in KINDS:
            continue
        may = access_of(user, org)
        if not (may.all or may.tree and node["label"] != "Stock"):
            continue
        out = {"workspace": workspace, "kind": node["label"].lower(), "id": node["id"], "all": may.all}
        if node["label"] == "Stock":
            for key, edge in (("part_id", "OF"), ("location_id", "AT")):
                found = store.out(org, id, edge)
                out[key] = found[0]["id"] if found else None
        return out
    raise NotFound(id)
