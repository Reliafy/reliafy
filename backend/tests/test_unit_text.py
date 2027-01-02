"""Units in running text (#265).

Units are stored and shown canonical ("Hours"), but a sentence reads "in
hours" and "per hour", never "in Hours" or "per Hours". One definition of the
units lives in ``backend.units``; the RBD analysis uses it rather than its own
copy.
"""

import re

from backend import units
from backend.maintenance import rcm_decisions
from backend.services import rbd_analysis, rbd_intervals, rbd_sensitivity, strategy, strategy_store
from backend.schema import StrategyAnalysis

# A capitalised known unit after a lower-case word: "in Hours", "about 500 Hours".
_MID_SENTENCE = re.compile(r"[a-z0-9,)] (Seconds|Minutes|Hours|Days|Weeks|Months|Years|Cycles|Hour|Month)\b")


def _clean(text: str) -> None:
    assert not _MID_SENTENCE.search(text), text


def test_one_definition_of_the_units():
    # rbd_analysis uses backend.units' functions, not a copy of the tables.
    assert rbd_analysis.normalize_unit is units.normalize_unit
    assert not hasattr(rbd_analysis, "_UNIT_ALIASES")
    assert not hasattr(rbd_analysis, "_CANONICAL_UNITS")
    assert units.canonical_unit("hrs") == "Hours"
    assert units.canonical_unit("km") == "Kilometres"
    assert units.canonical_unit("Flights") == "Flights"


def test_unit_in_text():
    assert units.unit_in_text("Hours") == "hours"
    assert units.unit_in_text("hrs") == "hrs"
    assert units.unit_in_text("Kilometres") == "kilometres"
    assert units.unit_in_text("kWh") == "kWh"  # not a known time unit: kept as typed
    assert units.unit_in_text(None) == ""
    assert units.unit_in_text(" Months ") == "months"


def test_rbd_unit_warning_reads_lower_case():
    graph = {"unit": "Hours", "nodes": [
        {"id": "a", "data": {"label": "Pump", "model": {"name": "Pump life", "unit": "flight hours"}}}]}
    (warning,) = rbd_analysis.unit_warnings(graph)
    _clean(warning)
    assert "fitted in flight hours" in warning and "diagram's unit is hours" in warning
    # Cycles in an hours diagram is refused until the block has a usage rate (no warning beside a number).
    graph["nodes"][0]["data"]["model"]["unit"] = "Cycles"
    assert rbd_analysis.unit_warnings(graph) == []
    (blocked,) = rbd_analysis.unconverted_blocks(graph)
    msg = rbd_analysis.unconverted_message([blocked])
    _clean(msg)
    assert "model in cycles" in msg and "counts in hours" in msg and "cycles per hour" in msg
    # A unit of the same kind (months in hours) is converted, not warned about.
    graph["nodes"][0]["data"]["model"]["unit"] = "Months"
    assert rbd_analysis.unit_warnings(graph) == []


def test_strategy_sentences_read_lower_case():
    weibull = [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 3.0}]
    out = strategy.optimal_replacement("weibull", weibull, 1.0, 10.0, unit="Hours")
    _clean(out["recommendation"])
    assert " hours." in out["recommendation"]
    assert out["unit"] == "Hours"  # the field itself stays canonical

    ffi = strategy.failure_finding("exponential", [{"name": "failure_rate", "value": 1e-4}], 0.99, unit="Hours")
    _clean(ffi["note"])
    assert " hours to keep" in ffi["note"]

    demo = strategy.demonstration_test(method="mtbf", mtbf=1000, confidence=0.9, unit="Hours")
    _clean(demo["summary"])


def test_headlines_and_verdicts_read_lower_case():
    doc = StrategyAnalysis(id="s1", owner_id="u", name="x", kind="failure_finding",
                           results={"interval": 120.0, "unit": "Hours"})
    head = strategy_store.headline(doc)
    _clean(head)
    assert head.endswith("120 hours")

    mismatch = rcm_decisions._unit_mismatch({"interval_unit": "Cycles"}, "Hours")
    _clean(mismatch["reason"])
    assert "is in cycles but the linked analysis is in hours" in mismatch["reason"]
    # Months and hours are both time: converted, no mismatch.
    assert rcm_decisions._unit_mismatch({"interval_unit": "Months"}, "Hours") is None

    assert rbd_sensitivity._per("Hours") == "per hour"
    msg = rbd_intervals._not_met("", False, None, 5.0, "Hours")
    _clean(msg)
    assert "per hour" in msg


def test_one_of_a_unit_reads_singular():
    assert units.with_unit("1", "hours") == "1 hour"
    assert units.with_unit("1", "flight hours") == "1 flight hour"
    assert units.with_unit("1.5", "hours") == "1.5 hours"
    assert units.with_unit("0", "hours") == "0 hours"
    assert units.with_unit("1", "") == "1"
    for u in [
        "kWh",
        "km",
        "ms",
        "hrs",
        "MPa",
        "Celsius",
        "batteries",
        "boxes",
        "starts/day",
    ]:
        assert units.singular_unit(u) == u
    assert units.singular_unit("Flights") == "Flight"


def test_demonstration_reads_singular_for_one_hour():
    r = strategy.demonstration_test(
        reliability=0.9, confidence=0.9, mission_time=1, failures=0, unit="Hours"
    )
    assert r["summary"].startswith("Test 22 units for 1 hour each")
    assert [row["label"] for row in r["tradeoff"]["rows"]] == ["1 hour (1×)"]
    assert strategy_store.demonstration_headline(r) == "22 units × 1 hour, 0 failures"


def _fh_block(nid, duty=None, unit="flight hours"):
    data = {"label": nid.title(), "model": {"name": f"{nid} life", "unit": unit}}
    if duty is not None:
        data["duty"] = duty
    return {"id": nid, "type": "component", "data": data}


def test_a_duty_turns_the_diagram_clock_into_flight_hours():
    """A repairable diagram in hours whose blocks run 3% of the time, with
    models fitted in flight hours: the duty counts their life in running time,
    so no block is warned about. A block with no Runs share is, in one
    accurate line; a model in days is converted to hours, so not warned about."""
    graph = {"unit": "Hours", "repairable": True,
             "nodes": [_fh_block("engine", 0.03), _fh_block("belt", 0.03), _fh_block("radio"),
                       _fh_block("seal", 0.03, unit="Days")]}
    warnings = rbd_analysis.unit_warnings(graph)
    assert not any("Engine" in w or "Belt" in w for w in warnings)
    (radio,) = [w for w in warnings if "Radio" in w]
    assert "running all the time" in radio and "Runs" in radio and "not converted" not in radio
    assert not any("Seal" in w for w in warnings)


def test_a_non_repairable_diagram_still_warns_about_flight_hours():
    """The Runs share is read by availability (repairable) diagrams only."""
    graph = {"unit": "Hours", "nodes": [_fh_block("engine", 0.03)]}
    (warning,) = rbd_analysis.unit_warnings(graph)
    assert "not converted" in warning
