"""A temperature stress of an accelerated life model fitted in kelvin (the valve-seal sample), set in an RBD
block, as the diagram's value or in a mission's phase: typed in °C, K or °F and converted, its unit shown,
and impossible values refused. 40 °C gives the same answer as 313.15 K (and as 104 °F)."""

import mongomock
import pytest

from backend.maintenance import covariate_positions as cp
from backend.services import covariate_binding as cb
from backend.services import rbd_analysis
from backend.services import rbd_missions as rm
from backend.services.rbd_graph import normalize_graph
from backend.tests.test_covariate_binding import ALT, ORG, OWNERS, _analyse, _system, m  # noqa: F401 - m is a fixture


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["alt_stress_units"]
    samples.seed_samples(d)
    return d


def _graph(m, db, **data):  # noqa: F811
    _, a, _ = _system(m)
    link = cp.bind(m, db, ORG, OWNERS, a, {"source": "alt", "ref": ALT, "fixed": {"load": 0.6}})
    block = cp.block_model(link)
    block = {**block, "data": {**block.get("data", {}), **data}} if data else block
    return normalize_graph({"unit": "hours", "nodes": [{"id": "in", "type": "input"}, {"id": "out", "type": "output"},
                                                       {"id": "s", "type": "component", "label": "Seal", **block}],
                            "edges": [{"source": "in", "target": "s"}, {"source": "s", "target": "out"}]})


def test_the_temperature_input_shows_its_units(db):
    temp, load = cb.inputs_of({"source": "alt", "ref": ALT}, db, OWNERS)
    assert temp["temperature"] is True and temp["unit"] == "K" and temp["units"] == ["°C", "K", "°F"]
    assert temp["entered_unit"] == "°C" and "40 °C" in temp["help"]
    assert "temperature" not in load


@pytest.mark.parametrize("value,kelvin", [(313.15, 313.15), ("313.15 K", 313.15), ("40 °C", 313.15),
                                          ("40C", 313.15), ({"value": 104, "unit": "°F"}, 313.15),
                                          ("-40 °F", 233.15)])
def test_a_temperature_is_read_in_its_unit(value, kelvin):
    inp = {"label": "Temperature", "temperature": True}
    assert cb.temperature_kelvin(inp, value) == pytest.approx(kelvin)


@pytest.mark.parametrize("value,words", [(40, "probably °C"), ("-300 °C", "absolute zero"), ("0 K", "absolute zero"),
                                         ("-500 °F", "absolute zero"), ("40 V", "isn't a temperature unit"),
                                         ("hot", "must be a temperature")])
def test_impossible_or_unitless_cold_values_are_refused(value, words):
    with pytest.raises(cb.BindingError, match=words):
        cb.temperature_kelvin({"label": "Temperature", "temperature": True}, value)


def test_40_celsius_on_the_block_is_313_15_kelvin(m, db):  # noqa: F811
    kelvin = _analyse(db, _graph(m, db, covariate_values={"temp_C": 313.15}))["mttf"]
    celsius = _analyse(db, _graph(m, db, covariate_values={"temp_C": "40 °C"}))["mttf"]
    fahrenheit = _analyse(db, _graph(m, db, covariate_values={"temp_C": "104 °F"}))["mttf"]
    assert celsius == pytest.approx(kelvin, rel=1e-9) and fahrenheit == pytest.approx(kelvin, rel=1e-9)


def test_the_diagrams_value_in_celsius_matches_the_input_in_kelvin(m, db):  # noqa: F811
    g = _graph(m, db)
    g["conditions"] = [{"name": "Temperature", "role": "environment", "unit": "K", "value": 313.15}]
    kelvin = _analyse(db, g)["mttf"]
    g["conditions"] = [{"name": "Temperature", "role": "environment", "unit": "°C", "value": 40}]
    assert _analyse(db, g)["mttf"] == pytest.approx(kelvin, rel=1e-9)


def test_a_bare_40_is_refused_rather_than_read_as_40_kelvin(m, db):  # noqa: F811
    with pytest.raises(rbd_analysis.AnalysisError, match="probably °C"):
        _analyse(db, _graph(m, db, covariate_values={"temp_C": 40}))


def test_a_missions_phase_takes_celsius_too(m, db):  # noqa: F811
    g = _graph(m, db)
    rows = rm.gather(g, lambda b: cb.inputs_of(b, db, OWNERS))["rows"]
    [temp] = rows
    assert temp["temperature"] is True and temp["units"] == ["°C", "K", "°F"] and temp["entered_unit"] == "°C"
    kelvin = rm.analyze(db, OWNERS, g, [{"name": "Hot", "duration": 300, "values": {temp["name"]: 313.15}}])
    celsius = rm.analyze(db, OWNERS, g, [{"name": "Hot", "duration": 300, "values": {temp["name"]: "40 °C"}}])
    assert celsius["reliability"] == pytest.approx(kelvin["reliability"], rel=1e-9)
    assert 0 < kelvin["reliability"] < 1


@pytest.mark.parametrize("value, kelvin", [
    ("40 °C", 313.15), (" 313.15 K ", 313.15), ("104F", 313.15), ("4e1 °C", 313.15), ("+.5e3 K", 500.0), ("300.", 300.0)])
def test_a_temperature_typed_with_its_unit_is_read(value, kelvin):
    assert cb.temperature_kelvin({"label": "Temperature"}, value) == pytest.approx(kelvin)


@pytest.mark.parametrize("value", ["", "hot", "40 °C\nx", "1" + " " * 200_000 + "\nx", "9" * 200_000])
def test_a_temperature_that_is_not_one_is_refused(value):
    with pytest.raises(cb.BindingError):
        cb.temperature_kelvin({"label": "Temperature"}, value)
