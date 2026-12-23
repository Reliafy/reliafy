"""Which maintenance routes every signed-in account may use, written down.

The asset tree, its failure reports and its FME(C)A are open to everyone; the rest of Maintenance
isn't (``backend/maintenance/access.py``). A route says which by the dependency it takes:
``tree_maintenance*`` or ``maintenance*``.

``fixtures/maintenance_open_routes.txt`` lists every route in the order declared (order decides which
answers), each ``open``, ``closed`` or ``own`` (it makes its own check). Two things read it:

- this test, so a route opened or closed shows in the change that does it;
- the browser test ``frontend/smoke/treeonly.spec.js``, which runs the Assets pages as an ordinary
  account and fails if one offers something a closed route would refuse.

After opening or closing a route on purpose, write the list again:

    python -m backend.tests.test_maintenance_open_routes --update
"""
from __future__ import annotations

import difflib
import sys
from pathlib import Path

LIST = Path(__file__).parent / "fixtures" / "maintenance_open_routes.txt"


def declared() -> list[str]:
    from backend.routers import maintenance
    from backend.routers.maintenance import _base

    open_to_all = {_base.tree_maintenance, _base.tree_maintenance_write}
    closed = {_base.maintenance, _base.maintenance_write}

    def who(route) -> str:
        takes = {d.call for d in route.dependant.dependencies}
        return "open" if takes & open_to_all else "closed" if takes & closed else "own"

    return [f"{who(route)} {' '.join(sorted(route.methods))} {route.path}" for route in maintenance.router.routes]


def test_the_routes_open_to_every_account_are_the_recorded_ones():
    recorded, now = LIST.read_text().splitlines(), declared()
    if now != recorded:
        changes = "\n".join(difflib.unified_diff(recorded, now, "recorded", "now", lineterm="", n=0))
        raise AssertionError(
            "Which maintenance routes are open to every account isn't what's recorded. If the change is meant, run "
            "`python -m backend.tests.test_maintenance_open_routes --update`, and check the Assets pages offer what "
            "the account can now do (frontend/smoke/treeonly.spec.js).\n" + changes)


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        LIST.write_text("\n".join(declared()) + "\n")
        print(f"wrote {LIST}")
    else:
        print("\n".join(declared()))
