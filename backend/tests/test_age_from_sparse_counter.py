"""Part ages from a counter read less than twice in the last year.

Generator set G-3: engine and alternator fitted 5 Feb 2024, fuel pump 4 Aug 2025, starter motor
3 Nov 2025. Its run-hour counter reads 0 h (5 Feb 2024), 2,900 h (4 Aug 2025) and 4,200 h (1 Dec
2026); its start counter 0, 1,400 (3 Nov 2025) and 2,300 (1 Dec 2026). Only the last reading of
each falls in the year before 1 Dec 2026, so the ages were refused ("No age yet: needs two readings
in the last year") while the same page's forecast read about 2.69 h a day from the latest two.

By hand, on 1 Dec 2026: engine and alternator 4,200 - 0 = 4,200 h, fuel pump 4,200 - 2,900 =
1,300 h, starter 2,300 - 1,400 = 900 starts. The rate is (4,200 - 2,900) / 484 days = 2.686 h a
day. The 12-month forecast of failures: engine 0.2062 + alternator 0.04357 + fuel pump 0.1225 = 0.3723
for the hours lives. The starter goes by its starts, 900 / 393 = 2.29 a day: its chance of failing in the
year is 1 - exp((900 / 1,500)^2.5 - (1,735.9 / 1,500)^2.5) = 0.6871, and 0.7314 failures with a new one's.
"""

import mongomock
import pytest

from backend.maintenance import forecast
from backend.maintenance import position_forecast as pf
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service

ORG = "org-sparse-counter"
OWNERS = [ORG]


@pytest.fixture()
def m():
    got = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    got.as_of = "2026-12-01"
    return got


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["sparse_counter"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _model(db, name, dist, params, unit):
    return models_service.import_model(db, ORG, name, dist, unit=unit, params=params).id


def _g3(m, db):
    top = m.create_position("Generator set G-3")["id"]
    wb = lambda a, b: [{"name": "alpha", "value": a}, {"name": "beta", "value": b}]  # noqa: E731
    parts = {"Engine": ("weibull", wb(6000, 1.6), "Hours", "2024-02-05"),
             "Alternator": ("weibull", wb(20000, 1.2), "Hours", "2024-02-05"),
             "Starter motor": ("weibull", wb(1500, 2.5), "starts", "2025-11-03"),
             "Fuel pump": ("exponential", [{"name": "failure_rate", "value": 1 / 8000}], "Hours", "2025-08-04")}
    ids = {}
    for name, (dist, params, unit, on) in parts.items():
        ids[name] = m.create_position(name, parent_id=top)["id"]
        pm.link_saved(m, db, OWNERS, set(), ids[name], "model", _model(db, name, dist, params, unit))
        m.fit(ids[name], new_item={"name": f"{name} item"}, on=on)
    hours = m.add_point(top, "G-3 run-hour counter", kind="counter", unit="hours")["id"]
    starts = m.add_point(top, "G-3 start counter", kind="counter", unit="starts")["id"]
    for on, v in (("2024-02-05", 0), ("2025-08-04", 2900), ("2026-12-01", 4200)):
        m.record_reading(hours, v, at=f"{on}T00:00")
    for on, v in (("2024-02-05", 0), ("2025-11-03", 1400), ("2026-12-01", 2300)):
        m.record_reading(starts, v, at=f"{on}T00:00")
    return top, ids


@pytest.mark.parametrize("today, extra_hours, extra_starts", [
    ("2026-12-01", 0.0, 0.0),
    # A day after the last reading: each age carried on a day at its counter's rate.
    ("2026-12-02", 1300 / 484, 900 / 393)])
def test_ages_come_from_the_counter_readings(m, db, today, extra_hours, extra_starts):
    top, ids = _g3(m, db)
    m.as_of = today
    fetch = pm.fetcher(db, OWNERS, set())
    want = {"Engine": 4200 + extra_hours, "Alternator": 4200 + extra_hours, "Fuel pump": 1300 + extra_hours,
            "Starter motor": 900 + extra_starts}
    for name, age in want.items():
        [row] = pm.ages_now(m, fetch, ids[name])
        assert row["age"] == pytest.approx(age, abs=0.01), (name, row)


def test_the_rate_falls_back_to_the_latest_two_readings():
    readings = [{"on": "2024-02-05", "value": 0}, {"on": "2025-08-04", "value": 2900}, {"on": "2026-12-01", "value": 4200}]
    rate, _ = forecast._counter_rate(readings)
    assert rate == pytest.approx(1300 / 484, rel=1e-6)
    assert forecast._counter_rate(readings[-1:]) == (None, 0)


def test_the_whole_set_forecast_is_0_3723(m, db):
    top, _ = _g3(m, db)
    got = pf.position_forecast(m, top, root=top, fetch=pm.fetcher(db, OWNERS, set()))
    by = {r["position"]["name"]: r for r in got["models"]}
    assert sum(r["expected_failures"] for n, r in by.items() if n != "Starter motor") == pytest.approx(0.3723, abs=1e-3)
    starter = by["Starter motor"]
    assert starter["probability"] == pytest.approx(0.6871, abs=1e-3)
    assert starter["expected_failures"] == pytest.approx(0.7314, abs=1e-3) and starter["unit"] == "starts"
    assert "starts from the readings of G-3 start counter on Generator set G-3, about 2.29 starts a day" in starter["rests_on"]
    assert got["totals"]["failures"] == pytest.approx(0.3723 + 0.7314, abs=1e-3)
    # A plan that runs all the time says nothing of starts: still the counter's.
    m.set_operating_plan(top, {"background": {"kind": "continuous"}}, from_="2026-12-01")
    again = pf.position_forecast(m, top, root=top, fetch=pm.fetcher(db, OWNERS, set()))
    assert next(r for r in again["models"] if r["unit"] == "starts")["probability"] == starter["probability"]


def test_the_forecast_reads_one_reading_as_the_mission_does(m, db):
    """FLT-J04: an engine fitted new on 1 Jan 2020 with its own hour meter read once, 11,800 h today. A mission
    flown as today counts it from 0 at fitting (11,800 h); the spares forecast said its age "isn't known"
    (it wanted a reading at the fitting date). Both now read 11,800 h. The window runs 24 h a day (no duty,
    no counter rate), so the engine (Weibull 30,000 h, shape 2) fails in the year with chance, by hand,
    1 − exp(−[(20,560/30,000)² − (11,800/30,000)²]) ≈ 0.2702; a failed engine is replaced new, so the
    failures expected are that plus the small chance its replacement fails too (well under 0.01)."""
    top = m.create_position("HT-02")["id"]
    eng = m.create_position("Engine", parent_id=top)["id"]
    pm.link_saved(m, db, OWNERS, set(), eng, "model",
                  _model(db, "Engine", "weibull", [{"name": "alpha", "value": 30000}, {"name": "beta", "value": 2}], "Hours"))
    m.fit(eng, new_item={"name": "Engine item"}, on="2020-01-01")
    hrs = m.add_point(eng, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(hrs, 11800, at="2026-12-01T00:00")
    got = pf.position_forecast(m, top, root=top, fetch=pm.fetcher(db, OWNERS, set()))
    assert not any("isn't known" in str(x) for x in got.get("not_counted") or [])
    import math

    [row] = got["models"]
    assert row["age"] == pytest.approx(11800)
    first = 1 - math.exp(-((20560 / 30000) ** 2 - (11800 / 30000) ** 2))
    assert first <= got["totals"]["failures"] <= first + 0.01
