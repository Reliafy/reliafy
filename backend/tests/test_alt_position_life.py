"""#1175 (ANL-J16): an accelerated life model linked to a position with every stress fixed there shows
its life at those stresses (row, panel and plot), not at its lowest tested stress."""

import math

import mongomock
import pytest

from backend.maintenance import covariate_positions as cp
from backend.maintenance import position_model_links as pml
from backend.maintenance import position_model_store as pms
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

ORG = "org-alt-position"
OWNERS = [ORG, "__samples__"]
ALT = "sample-alt-seal"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["alt_position_life"]
    samples.seed_samples(d)
    return d


def _coef(db):
    from backend.services import alt as alt_service

    doc = alt_service.get_model(db, ALT, OWNERS)
    ev = alt_service.evaluate(db, ALT, [333.15, 0.5], OWNERS)
    return doc, {c["name"]: c["value"] for c in ev["bounds"]["coefficients"]}


def test_every_stress_fixed_shows_the_life_there(m, db):
    a = m.create_position("Seal")["id"]
    link = cp.bind(m, db, ORG, OWNERS, a, {"source": "alt", "ref": ALT, "fixed": {"temp_C": "50 °C", "load": 0.6}})
    [row] = pms.describe(m, db, OWNERS, frozenset(), [link])
    life, ref = row["model"]["numbers"]
    # Hand calculation from the fitted coefficients: eta = c * exp(a / T) * S ** n at T = 323.15 K
    # (50 °C) and S = 0.6 -- about 2,480 h, where the lowest tested stress (333.15 K, 0.5) gives about 2,100 h.
    _, k = _coef(db)
    eta = k["c"] * math.exp(k["a"] / 323.15) * 0.6 ** k["n"]
    assert life["value"] == pytest.approx(eta, rel=1e-3)
    assert life["lower"] < life["value"] < life["upper"]
    assert ref["text"] == "the stress fixed here (Temperature 50 °C, Load 0.6)"
    lowest = k["c"] * math.exp(k["a"] / 333.15) * 0.5 ** k["n"]
    assert abs(life["value"] - lowest) > 100  # the old figure, at the lowest tested stress

    detail = pml.detail(m, db, OWNERS, frozenset(), link["id"])
    assert detail["curves"]["what"] == "Reliability at the stress fixed here (Temperature 50 °C, Load 0.6)"


def test_a_stress_left_open_keeps_the_model_as_fitted(m, db):
    a = m.create_position("Seal")["id"]
    link = cp.bind(m, db, ORG, OWNERS, a, {"source": "alt", "ref": ALT, "fixed": {"load": 0.6}})
    [row] = pms.describe(m, db, OWNERS, frozenset(), [link])
    assert "lowest tested stress" in row["model"]["numbers"][1]["text"]
