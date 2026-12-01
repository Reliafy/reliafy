"""#988: a repairable model's row on a position gives its failure rate and MTBF "now" at the
position's age (its counter), not at the model's horizon. Crow-AMSAA with cif (t / 900)^1.4 and a
10,000 h horizon: the rate is 1.4/900 * (t/900)^0.4, 0.00408 /h at 10,000 h, 0.00258 /h at V1's
3,200 h. Where no age can be read the stored figure stays, labelled with where it's taken."""

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import recurrent as recurrent_service

ORG = "org-rate-now"
OWNERS = [ORG]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["rate_now"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _rate(t):
    return 1.4 / 900 * (t / 900) ** 0.4


def _vehicle(m, db, name, hours=None):
    pid = m.create_position(name)["id"]
    model = recurrent_service.save_from_params(db, "Haul fleet (Crow-AMSAA)", "crow_amsaa",
                                               [{"name": "alpha", "value": 900}, {"name": "beta", "value": 1.4}],
                                               10000, "hours", ORG)
    link = pm.link_saved(m, db, OWNERS, set(), pid, "recurrent_model", model.id)
    if hours is not None:
        meter = m.add_point(pid, "Engine hours", kind="counter", unit="hours")["id"]
        m.fit(pid, new_item={"name": f"{name} truck"}, on="2025-01-06")
        m.record_reading(meter, 0, at="2025-01-06T00:00")
        m.record_reading(meter, hours, at=f"{m.today()}T00:00")
    return link


def _numbers(m, db, link):
    [row] = pm.describe(m, db, OWNERS, set(), [link])
    return {n["id"]: n for n in row["model"]["numbers"]}


def test_the_rate_now_is_at_the_vehicle_s_age(m, db):
    assert _rate(10000) == pytest.approx(0.00408, abs=5e-6) and _rate(3200) == pytest.approx(0.00258, abs=5e-6)
    nums = _numbers(m, db, _vehicle(m, db, "V1", hours=3200))
    assert nums["rate"]["label"] == "Failure rate now"
    assert nums["rate"]["value"] == pytest.approx(_rate(3200), rel=1e-6)
    assert nums["rate"]["at"] == "at 3,200 hours (its age now)"
    assert nums["mtbf"]["value"] == pytest.approx(1 / _rate(3200), rel=1e-6)
    # V4 at 1,600 h has its own rate: each vehicle no longer shows the same horizon figure.
    v4 = _numbers(m, db, _vehicle(m, db, "V4", hours=1600))
    assert v4["rate"]["value"] == pytest.approx(_rate(1600), rel=1e-6)


def test_with_no_age_the_horizon_figure_says_where_it_is_taken(m, db):
    nums = _numbers(m, db, _vehicle(m, db, "Spare"))
    assert nums["rate"]["label"] == "Failure rate"
    assert nums["rate"]["value"] == pytest.approx(_rate(10000), rel=1e-6)
    assert nums["rate"]["at"] == "at 10,000 hours (the model's horizon)"
