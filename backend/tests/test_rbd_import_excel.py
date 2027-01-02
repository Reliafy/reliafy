"""RBD import from Excel: the downloadable template (which must itself import
and analyse), two-sheet and single-sheet layouts, block types, parameter
columns, repair data, errors, the column-mapping fallback and the API."""

import io
import json

import mongomock
import pytest
from openpyxl import Workbook, load_workbook

from backend.services import rbd_import
from backend.services.rbd_graph import normalize_graph
from backend.services.rbd_import import excel as rx
from backend.services.rbd_import import RbdImportError


def _book(sheets: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _one(data, name="plant.xlsx", mapping=None):
    (d,) = rbd_import.import_file(data, name, mapping)
    return d


def _nodes(graph):
    return {n["id"]: n for n in graph["nodes"]}


def _edges(graph):
    return {(e["source"], e["target"]) for e in graph["edges"]}


# ---------------------------------------------------------------------------
# The template
# ---------------------------------------------------------------------------


def test_template_has_readme_blocks_and_connections():
    wb = load_workbook(io.BytesIO(rx.build_template()), read_only=True)
    assert wb.sheetnames == ["README", "Blocks", "Connections"]
    readme = " ".join(str(c) for row in wb["README"].iter_rows(values_only=True) for c in row if c)
    for word in ("Weibull", "Exponential", "k-of-n", "standby", "MTTR", "Feeds", "network", "point"):
        assert word in readme


def test_template_imports_and_analyses():
    import matplotlib

    matplotlib.use("Agg")
    from backend.services import rbds as rbds_service

    d = _one(rx.build_template(), "reliafy-rbd-template.xlsx")
    assert d.source_format == "Excel" and d.name == "reliafy-rbd-template" and d.warnings == []
    g = d.graph
    nodes = _nodes(g)
    assert nodes["P1"]["model"] == {"distribution_id": "weibull",
                                    "params": [{"name": "alpha", "value": 5000.0}, {"name": "beta", "value": 1.4}]}
    assert nodes["V"]["type"] == "knode" and nodes["V"]["n"] == 2 and nodes["V"]["k"] == 3
    assert nodes["C"]["type"] == "standby" and nodes["C"]["spares"] == 1 and nodes["C"]["cold"] is True
    assert nodes["C"]["model"]["params"] == [{"name": "failure_rate", "value": 1 / 20000}]
    assert nodes["OV"]["model"]["distribution_id"] == "lognormal"
    assert ("input", "F1") in _edges(g) and ("OV", "output") in _edges(g)
    assert g["unit"] == "Hours" and not g.get("repairable")

    graph = normalize_graph(g)
    db = mongomock.MongoClient()["t"]
    assert rbds_service.validate_graph(db, graph, ["u"])["valid"]
    result = rbds_service.analyze_graph(db, graph, ["u"])
    assert 0 < result["mttf"] < 8000


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------


def test_two_sheets_with_other_names_and_synonyms():
    data = _book({
        "Instructions": [["read me"]],
        "Components": [
            ["Tag", "Component", "Dist", "Eta", "Shape", "MTBF"],
            ["A", "Motor", "Weibull", 1000, 2, None],
            ["B", "Gearbox", "Exponential", None, None, 4000],
            ["C", "Belt", None, None, None, 500],          # blank distribution + MTBF -> exponential
        ],
        "Links": [["Source", "Target"], ["Motor", "B"], ["B", "C"]],
    })
    d = _one(data)
    nodes = _nodes(d.graph)
    assert nodes["A"]["label"] == "Motor"
    assert nodes["A"]["model"]["params"] == [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.0}]
    assert nodes["C"]["model"] == {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 0.002}]}
    assert _edges(d.graph) == {("input", "A"), ("A", "B"), ("B", "C"), ("C", "output")}


def test_single_sheet_with_feeds_column_and_block_types():
    data = _book({"Plant": [
        ["Name", "Type", "Distribution", "Failure rate", "Count", "Dormancy", "Feeds"],
        ["Supply", "", "Exponential", 1e-4, None, None, "Pump 1, Pump 2; Pump 3"],
        ["Pump 1", "", "Exponential", 1e-3, None, None, "Vote"],
        ["Pump 2", "", "Exponential", 1e-3, None, None, "Vote"],
        ["Pump 3", "", "Exponential", 1e-3, None, None, "Vote"],
        ["Vote", "2oo3", None, None, None, None, "Fans"],
        ["Fans", "parallel", "Exponential", 2e-3, 2, None, "Backup"],
        ["Backup", "warm standby", "Exponential", 5e-4, None, None, "output"],
    ]})
    d = _one(data)
    nodes = _nodes(d.graph)
    assert nodes["Vote"]["type"] == "knode" and nodes["Vote"]["n"] == 2 and nodes["Vote"]["k"] == 3
    assert nodes["Fans"]["type"] == "parallel" and nodes["Fans"]["n"] == 2
    assert nodes["Backup"]["type"] == "standby" and nodes["Backup"]["dormancy"] == 0.5
    assert any("warm standby with no dormancy" in w for w in d.warnings)
    assert {("Supply", "Pump_1"), ("Supply", "Pump_3"), ("Backup", "output"), ("input", "Supply")} <= _edges(d.graph)
    normalize_graph(d.graph)


def test_fed_by_column_and_series_fallback():
    fed = _book({"Blocks": [
        ["ID", "Distribution", "alpha", "beta", "Fed by"],
        ["a", "Weibull", 100, 1.5, None],
        ["b", "Weibull", 100, 1.5, "a"],
    ]})
    assert _edges(_one(fed).graph) == {("input", "a"), ("a", "b"), ("b", "output")}

    plain = _book({"Blocks": [
        ["ID", "Distribution", "alpha", "beta"],
        ["a", "Weibull", 100, 1.5],
        ["b", "Weibull", 200, 1.5],
        ["c", "Weibull", 300, 1.5],
    ]})
    d = _one(plain)
    assert _edges(d.graph) == {("input", "a"), ("a", "b"), ("b", "c"), ("c", "output")}
    assert any("in series" in w for w in d.warnings)


def test_mu_sigma_and_other_distributions():
    data = _book({"Blocks": [
        ["ID", "Distribution", "mu", "sigma", "alpha", "beta"],
        ["n", "Normal", 500, 50, None, None],
        ["l", "log-normal", 6.2, 0.4, None, None],
        ["g", "Gamma", None, None, 3, 0.01],
        ["r", "Rayleigh", None, 300, None, None],
    ]})
    nodes = _nodes(_one(data).graph)
    assert nodes["n"]["model"]["distribution_id"] == "normal"
    assert nodes["l"]["model"]["params"] == [{"name": "mu", "value": 6.2}, {"name": "sigma", "value": 0.4}]
    assert nodes["g"]["model"]["params"] == [{"name": "alpha", "value": 3.0}, {"name": "beta", "value": 0.01}]
    assert nodes["r"]["model"]["params"] == [{"name": "sigma", "value": 300.0}]


# ---------------------------------------------------------------------------
# Repair
# ---------------------------------------------------------------------------


def test_repairable_when_every_block_has_a_repair_time():
    data = _book({"Blocks": [
        ["ID", "Type", "Distribution", "alpha", "beta", "MTTR", "Repair distribution", "Repair mu", "Repair sigma"],
        ["a", "", "Weibull", 1000, 1.5, 10, None, None, None],
        ["b", "", "Weibull", 1000, 1.5, None, "Lognormal", 2, 0.5],
        ["v", "1 of 2", None, None, None, None, None, None, None],
    ], "Connections": [["From", "To"], ["a", "v"], ["b", "v"]]})
    d = _one(data)
    assert d.graph["repairable"] is True
    nodes = _nodes(d.graph)
    assert nodes["a"]["repair"] == {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 0.1}]}
    assert nodes["b"]["repair"]["distribution_id"] == "lognormal"
    assert "repair" not in nodes["v"]
    normalize_graph(d.graph)


def test_partial_repair_data_opens_non_repairable_and_keeps_the_times_given():
    data = _book({"Blocks": [
        ["ID", "Distribution", "alpha", "beta", "MTTR"],
        ["a", "Weibull", 1000, 1.5, 10],
        ["b", "Weibull", 1000, 1.5, None],
    ]})
    d = _one(data)
    assert not d.graph.get("repairable")
    assert _nodes(d.graph)["a"]["repair"]["distribution_id"] == "exponential" and "repair" not in _nodes(d.graph)["b"]
    (note,) = d.non_repairable_notes
    assert note in d.warnings and "not every block has a repair time (missing: “b”)" in note
    # The times kept change nothing while it's non-repairable, and are there when it's switched.
    from backend.services import rbd_analysis

    graph = normalize_graph(d.graph)
    plain = {**graph, "nodes": [{**n, "data": {k: v for k, v in (n.get("data") or {}).items() if k != "repair"}} for n in graph["nodes"]]}
    asked = [rbd_analysis.analyze(g, t_max=500.0) for g in (graph, plain)]
    assert asked[0]["system"] == asked[1]["system"]
    problems = rbd_analysis.validate_graph({**graph, "repairable": True})["errors"]
    assert len(problems) == 1 and "“b” has no repair-time distribution" in problems[0]


def test_a_standby_group_keeps_its_repair_times_through_analysis_export_and_import():
    """Three groups in series, each with spares on a shelf: the sheet's repair times are kept, the
    availability is the birth-death chain's, and the diagram's own JSON brings it all back."""
    import numpy as np

    from backend.services import rbd_analysis, rbd_json

    rows = [("Pumps", 4, 3, 6000, 720), ("Motors", 4, 2, 9000, 480), ("Gearboxes", 2, 2, 12000, 1440)]
    d = _one(_book({"Blocks": [["ID", "Type", "Running", "Spares", "Distribution", "MTTF", "MTTR", "Feeds", "Unit"],
                               *[[n, "standby", k, s, "Exponential", life, back, feeds, "hours"]
                                 for (n, k, s, life, back), feeds in zip(rows, ["Motors", "Gearboxes", None])]]}))
    assert d.graph["repairable"] is True and not d.non_repairable_notes
    assert not any("repair" in w.lower() for w in d.warnings), d.warnings

    def up(k, spares, life, back):
        """k units run, each failing at 1/life; every failed one is back after a mean ``back``."""
        p = [1.0]
        for i in range(k + spares):
            p.append(p[-1] * min(k, k + spares - i) / life * back / (i + 1))
        return sum(p[:spares + 1]) / sum(p)

    want = float(np.prod([up(*r[1:]) for r in rows]))
    graph = normalize_graph(d.graph)
    assert rbd_analysis.validate_graph(graph)["errors"] == []
    got = rbd_analysis.analyze_availability(graph, simulate=False)
    assert got["availability_basis"] == "exact" and got["steady_state_availability"] == pytest.approx(want, abs=1e-9)

    back = rbd_import.import_file(rbd_json.to_json(rbd_json.to_document(graph, "Line")).encode(), "line.json")[0]
    again = normalize_graph(back.graph)
    assert again["repairable"] is True and not any("repair" in w.lower() for w in back.warnings)
    assert rbd_analysis.analyze_availability(again, simulate=False)["steady_state_availability"] == pytest.approx(want, abs=1e-9)


@pytest.mark.parametrize("kind, extra", [("series", {"Count": 2}), ("parallel", {"Count": 2}), ("standby", {"Spares": 1})])
def test_every_type_a_sheet_names_can_be_repaired(kind, extra):
    from backend.services import rbd_analysis

    col, n = next(iter(extra.items()))
    d = _one(_book({"Blocks": [["ID", "Type", "Distribution", "failure_rate", "MTTR", col],
                               ["a", "", "Exponential", 1e-3, 10, None], ["s", kind, "Exponential", 1e-3, 10, n]]}))
    assert d.graph["repairable"] is True and _nodes(d.graph)["s"]["repair"]
    assert rbd_analysis.validate_graph(normalize_graph(d.graph))["errors"] == []


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sheets, message", [
    ({"Blocks": [["ID", "Distribution", "alpha", "beta"], ["a", "Weibull", 100, 1], ["a", "Weibull", 100, 1]]},
     "used twice"),
    ({"Blocks": [["ID", "Distribution", "alpha"], ["a", "Weibull", 100]]}, "needs alpha and beta"),
    ({"Blocks": [["ID", "Distribution", "alpha", "beta"], ["a", "Weibull", "lots", 1]]}, "isn't a number"),
    ({"Blocks": [["ID", "Distribution", "alpha", "beta"], ["a", "Weibull", -5, 1]]}, "greater than zero"),
    ({"Blocks": [["ID", "Distribution", "failure_rate"], ["a", "Pareto", 1]]}, "unsupported distribution"),
    ({"Blocks": [["ID", "Type", "Distribution", "failure_rate"], ["a", "gizmo", "Exponential", 1]]}, "unknown block type"),
    ({"Blocks": [["ID", "Type", "Distribution", "failure_rate"], ["a", "", "", None], ["b", "", "Exponential", 1]]},
     "no failure distribution"),
    ({"Blocks": [["ID", "failure_rate", "Feeds"], ["a", 1, "zzz"]]}, "isn't a block"),
    ({"Blocks": [["ID", "failure_rate", "Feeds"], ["a", 1, "b"], ["b", 1, "a"]]}, "loop"),
    ({"Blocks": [["ID", "failure_rate", "Feeds"], ["a", 1, "a"]]}, "connected to itself"),
    ({"Blocks": [["ID", "Type", "failure_rate", "Required", "Feeds"], ["a", "", 1, None, "v"], ["v", "k-of-n", None, 2, None]]},
     "needs 2 working branches"),
    ({"Blocks": [["ID", "Type", "Distribution", "failure_rate"], ["p", "parallel", "Exponential", 1]]}, "Count"),
])
def test_errors_are_user_facing(sheets, message):
    with pytest.raises(RbdImportError, match=message):
        _one(_book(sheets))


def test_unrecognised_layout_asks_for_a_mapping():
    data = _book({"Sheet1": [["Kit", "Life", "Shape"], ["Pump", 1000, 2]]})
    with pytest.raises(rx.ExcelNeedsMapping) as exc:
        _one(data)
    assert exc.value.code == "excel_mapping"


def test_explicit_mapping():
    data = _book({
        "Sheet1": [["Kit", "Life", "Shape", "Kind"], ["Pump", 1000, 2, "W"], ["Valve", 3000, 1, "W"]],
        "Wires": [["up", "down"], ["Pump", "Valve"]],
    })
    mapping = {
        "blocks": {"sheet": "Sheet1", "header_row": 1,
                   "mapping": {"label": "Kit", "alpha": "Life", "beta": "Shape"}},
        "connections": {"sheet": "Wires", "header_row": 1, "mapping": {"from": "up", "to": "down"}},
    }
    d = _one(data, mapping=mapping)
    nodes = _nodes(d.graph)
    assert nodes["Pump"]["model"]["distribution_id"] == "weibull"      # alpha + beta, no distribution column
    assert _edges(d.graph) == {("input", "Pump"), ("Pump", "Valve"), ("Valve", "output")}
    with pytest.raises(RbdImportError, match="ID or Name"):
        _one(data, mapping={"blocks": {"sheet": "Sheet1", "mapping": {"alpha": "Life"}}})
    with pytest.raises(RbdImportError, match="no column"):
        _one(data, mapping={"blocks": {"sheet": "Sheet1", "mapping": {"label": "Nope"}}})


def test_legacy_workbooks_are_refused_with_advice():
    with pytest.raises(RbdImportError, match="save it as .xlsx"):
        rbd_import.import_file(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64, "plant.xls")


# ---------------------------------------------------------------------------
# Networks: lines that work both ways
# ---------------------------------------------------------------------------

RING = [("Z1-Z2", "Z1", "Z2"), ("Z2-Z3", "Z2", "Z3"), ("Z3-Z4", "Z3", "Z4"), ("Z4-Z1", "Z4", "Z1")]


def _network(d, t=100.0):
    from backend.services import rbd_network

    return rbd_network.analyze_network(normalize_graph(d.graph), t=t)


def _ring_all(r):
    return r ** 4 + 4 * r ** 3 * (1 - r)  # every point stays joined while at most one line is down


def test_a_list_of_lines_is_a_network_and_a_ring_is_fine():
    import math

    d = _one(_book({"Lines": [["Line", "From", "To", "MTTF", "Unit"], *[[n, a, b, 1000, "Hours"] for n, a, b in RING]]}))
    assert d.graph["network"]["terminals"] == "all"
    points = {n["label"]: n for n in d.graph["nodes"] if n["type"] == "knode"}
    assert set(points) == {"Z1", "Z2", "Z3", "Z4"} and all(n["n"] == 1 and n["k"] == 2 for n in points.values())
    assert len(d.graph["edges"]) == 8 and not any("input" in e or "output" in e for e in _edges(d.graph))
    assert d.warnings == ["It's worked out for every point staying connected. The Calculator tab has the other choices."]
    assert _network(d)["reliability"] == pytest.approx(_ring_all(math.exp(-0.1)), abs=1e-9)


def test_a_line_list_on_a_links_sheet_with_two_named_ends():
    import math

    rows = [["Name", "From", "To", "MTTF"], ["A", "Input", "J", 1000], ["B", "Output", "J", 1000], ["C", "Output", "Input", 1000]]
    d = _one(_book({"Links": rows}))
    assert d.graph["network"] == {"source": "input", "target": "output"}
    r = math.exp(-0.1)
    assert _network(d)["reliability"] == pytest.approx(1 - (1 - r) * (1 - r * r), abs=1e-9)


def test_a_station_with_a_life_of_its_own_is_a_block_the_lines_join():
    rows = [["Name", "From", "To", "MTTF"], ["Station", None, None, 500], ["L1", "Z1", "Station", 1000],
            ["L2", "Station", "Z2", 1000]]
    d = _one(_book({"Sheet1": rows}))
    assert [n["label"] for n in d.graph["nodes"] if n["type"] == "knode"] == ["Z1", "Z2"]
    assert _network(d)["reliability"] == pytest.approx(2.718281828 ** -0.4, abs=1e-6)


def test_points_as_rows_with_a_connections_sheet_either_way_round():
    import math

    blocks = [["ID", "Type", "MTTF", "MTTR"], *[[z, "point", None, None] for z in ("Z1", "Z2", "Z3", "Z4")],
              *[[n, None, 1000, 8] for n, _a, _b in RING]]
    wires = [["From", "To"], *[[a, n] for n, a, _b in RING], *[[b, n] for n, _a, b in RING]]
    d = _one(_book({"Blocks": blocks, "Connections": wires}))
    assert d.graph["network"]["terminals"] == "all" and "repairable" not in d.graph
    assert any("nothing repaired" in w for w in d.warnings)
    assert _network(d)["reliability"] == pytest.approx(_ring_all(math.exp(-0.1)), abs=1e-9)


def test_a_loop_through_junctions_is_read_as_a_network_and_says_so():
    blocks = [["ID", "Type", "Required", "MTTF"], *[[z, "k-of-n", 1, None] for z in ("Z1", "Z2", "Z3", "Z4")],
              *[[n, None, None, 1000] for n, _a, _b in RING]]
    wires = [["From", "To"], *[[a, n] for n, a, _b in RING], *[[n, b] for n, _a, b in RING]]
    d = _one(_book({"Blocks": blocks, "Connections": wires}))
    assert d.graph["network"]["terminals"] == "all"
    assert any("read as a network" in w for w in d.warnings) and not any("vote" in w.lower() for w in d.warnings)


def test_a_vote_has_no_place_in_a_network():
    blocks = [["ID", "Type", "Required", "MTTF"], ["Z1", "point", None, None], ["V", "k-of-n", 2, None], ["L", None, None, 10],
              ["M", None, None, 10]]
    with pytest.raises(RbdImportError, match="no meaning in a network"):
        _one(_book({"Blocks": blocks, "Connections": [["From", "To"], ["Z1", "L"], ["Z1", "M"], ["L", "V"], ["M", "V"]]}))


def test_feeds_and_fed_by_between_blocks_stay_a_block_diagram():
    rows = [["Name", "Fed by", "Feeds", "MTTF"], ["A", "Input", "B", 100], ["B", "A", "Output", 100]]
    d = _one(_book({"Blocks": rows}))
    assert "network" not in d.graph and _edges(d.graph) == {("input", "A"), ("A", "B"), ("B", "output")}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

USER = {"uid": "user-xl", "email": "xl@example.org", "name": "XL"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: USER
    tc = TestClient(app)
    tc.db = test_db
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def test_template_endpoint(client):
    r = client.get("/api/rbds/import/template.xlsx")
    assert r.status_code == 200
    assert r.headers["content-type"] == XLSX
    assert "reliafy-rbd-template.xlsx" in r.headers["content-disposition"]
    assert load_workbook(io.BytesIO(r.content), read_only=True).sheetnames == ["README", "Blocks", "Connections"]


def test_import_endpoint_with_template(client):
    r = client.post("/api/rbds/import", files={"file": ("my.xlsx", rx.build_template(), XLSX)})
    assert r.status_code == 200, r.text
    (d,) = r.json()["diagrams"]
    assert d["source_format"] == "Excel" and d["n_nodes"] == 9
    assert client.db.rbds.count_documents({}) == 0


def test_import_endpoint_asks_for_and_accepts_a_mapping(client):
    data = _book({"Sheet1": [["Kit", "Life", "Shape"], ["Pump", 1000, 2]]})
    r = client.post("/api/rbds/import", files={"file": ("odd.xlsx", data, XLSX)})
    assert r.status_code == 422 and r.json()["code"] == "excel_mapping"
    mapping = {"blocks": {"sheet": "Sheet1", "header_row": 1,
                          "mapping": {"label": "Kit", "alpha": "Life", "beta": "Shape"}}}
    r = client.post("/api/rbds/import", files={"file": ("odd.xlsx", data, XLSX)}, data={"mapping": json.dumps(mapping)})
    assert r.status_code == 200, r.text
    assert r.json()["diagrams"][0]["n_nodes"] == 3
    bad = client.post("/api/rbds/import", files={"file": ("odd.xlsx", data, XLSX)}, data={"mapping": "{nope"})
    assert bad.status_code == 422
