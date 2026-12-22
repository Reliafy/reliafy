"""Forecasts from a two-group (mixture) life; which models a forecast refuses, in words; how much of an answer
lies past the model's data; the usage a life in calendar time starts with; a warranty table's shipments by name
(ANL-J01: the only forecast on offer came from the model just shown not to fit; REL-03)."""

import numpy as np
import pytest

from backend.tests.test_fleet import A, _fleet_with
from backend.tests.test_fleet_bulk import session  # noqa: F401 - a fixture

# Two groups: 22% wear out near 23 months, the rest fail slowly.
ALPHA, BETA, SHARE = (150.0, 23.5), (0.857, 6.9), (0.78, 0.22)


def _sf(t):
    t = np.asarray(t, dtype=float)
    return sum(w * np.exp(-(t / a) ** b) for a, b, w in zip(ALPHA, BETA, SHARE))


def _mixture(db, unit="months", last_seen=None, kind="distribution"):
    from backend.db import to_doc
    from backend.schema import Model

    params = [p for j, (a, b, w) in enumerate(zip(ALPHA, BETA, SHARE), start=1)
              for p in ({"name": f"alpha{j}", "value": a}, {"name": f"beta{j}", "value": b}, {"name": f"weight{j}", "value": w})]
    model = Model(id="mix", name="Two groups", owner_id=A, kind=kind, distribution_id="mixture", dataset_id="d", spec={},
                  results={"kind": kind, "distribution_id": "mixture", "base_distribution_id": "weibull", "mixture": 2,
                           "params": params, "unit": unit,
                           **({"data_range": {"first_failure": 1.0, "last_seen": last_seen}} if last_seen else {})})
    db.models.insert_one(to_doc(model))
    return model


ITEMS = [{"id": "a", "name": "Batch 1", "current_use": 10.0, "count": 300}, {"id": "b", "name": "Batch 2", "current_use": 2.0, "count": 200}]


def test_first_failures_from_a_two_group_life_by_hand(session):  # noqa: F811
    from backend.services import fleet as fs

    fleet = _fleet_with(session, A, _mixture(session), ITEMS, method="single", rate=1.0)
    out = fs.compute(session, fleet, [A])
    assert out["status"] == "ok", out
    p = [1 - _sf(age + 12) / _sf(age) for age in (10.0, 2.0)]
    assert out["expected"] == pytest.approx(300 * p[0] + 200 * p[1], rel=1e-6)
    # Exact counting, given the model (a mixture's parameters have no intervals to add).
    assert out["interval_method"] == "exact" and not out.get("fit_uncertainty")
    var = 300 * p[0] * (1 - p[0]) + 200 * p[1] * (1 - p[1])
    assert out["interval"][1] - out["expected"] == pytest.approx(1.645 * var ** 0.5, abs=1.5)


def test_replacements_from_a_two_group_life(session):  # noqa: F811
    from backend.services import fleet as fs

    model = _mixture(session)
    once = fs.compute(session, _fleet_with(session, A, model, ITEMS, method="single", rate=1.0), [A])
    again = fs.compute(session, _fleet_with(session, A, model, ITEMS, method="renewals", rate=1.0), [A],
                       spares_opts={"lead_time": 2, "service_level": 0.95})
    assert again["status"] == "ok", again
    assert once["expected"] < again["expected"] < 1.3 * once["expected"]  # a few replacements fail as well
    assert again["spares"]["status"] == "ok" and again["spares"]["hold"] > 0


def test_a_forecast_past_the_data_says_how_much_of_it(session):  # noqa: F811
    from backend.services import fleet as fs

    said = lambda out: [w for w in out.get("warnings") or [] if "past the oldest" in w]  # noqa: E731
    model = _mixture(session, last_seen=12.0)
    out = fs.compute(session, _fleet_with(session, A, model, ITEMS, method="single", rate=1.0), [A])
    total = out["expected"]
    inside = 300 * (1 - _sf(12.0) / _sf(10.0)) + 200 * (1 - _sf(12.0) / _sf(2.0))
    assert said(out) == [f"{total - inside:.3g} of the {total:.3g} expected first failures are at ages past the oldest in "
                         "the model's data (12 months). Past there the forecast rests on the fitted curve alone."]
    session.models.update_one({"_id": "mix"}, {"$set": {"results.data_range.last_seen": 40.0}})
    assert not said(fs.compute(session, _fleet_with(session, A, model, ITEMS, method="single", rate=1.0), [A]))


def test_a_model_that_isnt_one_life_is_refused_in_words(session):  # noqa: F811
    from backend.services import fleet as fs

    with pytest.raises(fs.FleetValidationError, match="fit every failure as one life, or as two groups"):
        fs.create_fleet(session, "By mode", _mixture(session, kind="competing_risks").id, A)


@pytest.mark.parametrize("unit,rate", [("months", 1.0), ("Days", 30.4375), ("years", round(1 / 12, 6)), ("hours", 0.0), ("km", 0.0)])
def test_a_life_in_calendar_time_passes_by_itself(session, unit, rate):  # noqa: F811
    from backend.services import fleet as fs

    fleet = fs.create_fleet(session, "Shipped", _mixture(session, unit=unit).id, A)
    assert fleet.settings["default_rate"] == rate and fleet.settings["period_label"] == "months"


def test_a_warranty_tables_running_units_are_named_by_shipment(session):  # noqa: F811
    from backend.services import datasets as ds
    from backend.services import fleet as fs
    from backend.services import fleet_items
    from backend.services import models as ms

    rows = "Shipped,From,To,Units,Status\n" + "\n".join(
        f"{m} 2026,{lo},{hi},{n},{c}" for m, last in (("Jan", 3), ("Feb", 2), ("Mar", 1))
        for lo, hi, n, c in [*((k, k + 1, 5 + k, 2) for k in range(last)), (last, "", 400, 1)])
    dataset = ds.create_dataset(session, "returns.csv", rows.encode(), A)
    model = ms.save_model(session, "Returns", dataset, "weibull", {"xl": "From", "xr": "To", "n": "Units", "c": "Status"},
                          [], None, unit="months", owner_id=A)
    out = fleet_items.running_units(session, fs.create_fleet(session, "Returns", model.id, A), [A])
    assert [(it["name"], it["current_use"], it["count"]) for it in out["items"]] == [
        ("Jan 2026", 3.0, 400), ("Feb 2026", 2.0, 400), ("Mar 2026", 1.0, 400)]
