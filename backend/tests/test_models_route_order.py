"""The datasets and models routes are declared in a fixed order.

Where two paths both match a request, the route declared first answers it: ``/models/from-library``,
``/models/fit-with-prior``, ``/models/from-params`` and ``/models/per-demand`` sit beside
``/models/{model_id}`` routes, and ``/datasets/preview`` beside ``/datasets/{dataset_id}``. The
routes are spread over the modules of ``backend/routers/models/``, which the package imports one
after another, so moving a route (or the order of those imports) can change which route answers
without any other test noticing.

``fixtures/models_route_order.txt`` lists every route of the router, one ``METHODS path`` per
line, in the order declared. After adding, moving or removing a route on purpose, check that no
earlier path now takes its requests, then write the list again:

    python -m backend.tests.test_models_route_order --update
"""
from __future__ import annotations

import difflib
import sys
from pathlib import Path

SNAPSHOT = Path(__file__).parent / "fixtures" / "models_route_order.txt"


def declared() -> list[str]:
    from backend.routers import models

    return [f"{' '.join(sorted(route.methods))} {route.path}" for route in models.router.routes]


def test_the_models_routes_are_declared_in_the_recorded_order():
    recorded = SNAPSHOT.read_text().splitlines()
    now = declared()
    if now != recorded:
        changes = "\n".join(difflib.unified_diff(recorded, now, "recorded", "now", lineterm="", n=2))
        raise AssertionError(
            "The datasets and models routes are not in the recorded order. Order decides which route "
            "answers when two paths match the same request (a literal path must come before a "
            "parameter in the same place), so a route that moved can be answered by another. If the "
            "change is meant, check the routes around it, then run "
            "`python -m backend.tests.test_models_route_order --update`.\n" + changes)


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        SNAPSHOT.write_text("\n".join(declared()) + "\n")
        print(f"wrote {SNAPSHOT}")
    else:
        print("\n".join(declared()))
