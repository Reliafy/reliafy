"""FME(C)A criticality from the position's model in use (Dec 2026):

- a model in calendar time is put in operating hours at the position's duty, not 24 h a day: a
  crusher's MTBF of 147.5 days on 5,500 h a year is 147.5 × 5,500 / 365 = 2,222.6 operating
  hours, λ = 4.50e-4 per operating hour, so Cm = β α λ t = 1 × 0.1 × 4.50e-4 × 5,500 × 0.5 = 0.124
  (at 24 h a day it read 0.0777, 37% low);
- a Weibull in use reaches Cm: its average rate over the operating time, H(t) / t. A Weibull with
  α 1,000 h and β 2 over 500 h: H = (500 / 1,000)² = 0.25, λ = 5e-4 /h, Cm = 0.7 × 1 × 0.25 = 0.175;
- an item's mode ratios are totalled, and a total that isn't 1 is said."""

from types import SimpleNamespace

import pytest

from backend.maintenance import fmea, rcm_graph
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

ORG = "user-fmeca-rate-units"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _doc(distribution_id, params, unit):
    return SimpleNamespace(kind="distribution", results={
        "distribution_id": distribution_id, "unit": unit,
        "params": [{"name": k, "value": v} for k, v in params.items()]})


def _sheet(m, monkeypatch, pid, doc):
    from backend.maintenance import position_models

    m.link_position_model(pid, "model", "the-model", name="Crusher life")
    monkeypatch.setattr(position_models, "fetcher", lambda *a, **k: (lambda kind, _id: doc if kind == "model" else None))
    [p] = rcm_graph.resolve(None, m.rcm_worksheet(pid, "this"), "owner", m=m)["positions"]
    return p, {md["text"]: md for md in p["unassigned"]}


def test_a_calendar_time_model_is_put_in_operating_hours_at_the_duty(m, monkeypatch):
    from backend.services import running_clock

    pid = m.create_position("Cone crusher")["id"]
    m.set_operating_plan(pid, {"background": {"kind": "rate", "amount": 5500, "per": "year"}}, from_=m.today())
    ring = m.add_failure_mode(pid, "Ring wear")["id"]
    m.score_failure_mode(ring, {"mode_ratio": 0.1, "loss_probability": 0.5, "operating_time": 5500})
    p, modes = _sheet(m, monkeypatch, pid, _doc("exponential", {"failure_rate": 1 / 147.5}, "days"))
    hpd = running_clock.for_position(m, pid).hours_per_day
    assert hpd == pytest.approx(5500 / 365, rel=1e-3)
    lam = 1 / (147.5 * hpd)  # per operating hour
    got = modes["Ring wear"]
    assert got["rate_from"]["value"] == pytest.approx(lam)
    assert got["cm"] == pytest.approx(0.5 * 0.1 * lam * 5500)
    assert got["cm"] == pytest.approx(0.124, abs=5e-4)  # was 0.0777 at 24 h a day
    assert "duty" in got["rate_from"]["text"]


def test_with_no_duty_a_calendar_model_runs_all_the_time_and_says_so(m, monkeypatch):
    pid = m.create_position("Pump")["id"]
    fm = m.add_failure_mode(pid, "Seal leak")["id"]
    m.score_failure_mode(fm, {"mode_ratio": 1, "loss_probability": 1, "operating_time": 100})
    _p, modes = _sheet(m, monkeypatch, pid, _doc("exponential", {"failure_rate": 0.01}, "days"))
    got = modes["Seal leak"]
    assert got["rate_from"]["value"] == pytest.approx(0.01 / 24)
    assert "runs all the time" in got["rate_from"]["text"]


def test_a_weibull_in_use_reaches_the_criticality_as_its_average_rate(m, monkeypatch):
    pid = m.create_position("Seal")["id"]
    fm = m.add_failure_mode(pid, "Face wear")["id"]
    m.score_failure_mode(fm, {"mode_ratio": 0.7, "loss_probability": 1, "operating_time": 500})
    later = m.add_failure_mode(pid, "No time yet")["id"]
    m.score_failure_mode(later, {"mode_ratio": 0.3, "loss_probability": 1})
    p, modes = _sheet(m, monkeypatch, pid, _doc("weibull", {"alpha": 1000, "beta": 2}, "hours"))
    got = modes["Face wear"]
    assert got["rate_from"]["value"] == pytest.approx(0.25 / 500)
    assert got["cm"] == pytest.approx(0.175)
    assert "H(t) / t" in got["rate_from"]["text"]
    assert modes["No time yet"].get("cm") is None and "operating time" in modes["No time yet"]["cm_note"]
    assert "cum_hazard" not in p["rate"]  # the read carries no function
    assert p["fmea"]["mode_ratio_total"] == pytest.approx(1.0) and p["fmea"]["mode_ratio_note"] is None


def test_mode_ratios_are_totalled_and_a_total_that_isnt_one_is_said():
    modes = [{"mode_ratio": r} for r in (0.25, 0.4, 0.2, 0.1, 0.1, 0.05)]  # 1.10
    out = fmea.position_summary(modes)
    assert out["mode_ratio_total"] == pytest.approx(1.10)
    assert out["mode_ratio_note"] == "Mode ratios total 1.1 across 6 modes: an item's mode ratios total 1."
    # Short of 1 with every mode given one: said; with some still blank: not yet.
    assert fmea.position_summary([{"mode_ratio": 0.5}, {"mode_ratio": 0.35}])["mode_ratio_note"]
    assert fmea.position_summary([{"mode_ratio": 0.5}, {}])["mode_ratio_note"] is None
    assert fmea.position_summary([{}])["mode_ratio_total"] is None
