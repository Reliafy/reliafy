"""Public share links for RBDs: the graph goes out sanitised, the analysis is
computed server-side in the grantor's scope, and the same ownership rules as
every other public link apply."""

import matplotlib
import pytest

matplotlib.use("Agg")

from backend.tests.test_public_links import A, B, client  # noqa: F401 - fixture


def _component(node_id, label, alpha, beta, repair=None):
    node = {
        "id": node_id,
        "type": "component",
        "position": {"x": 0, "y": 0},
        "data": {
            "label": label,
            "model": {
                "source": "saved",
                "modelId": "model-" + node_id,
                "distribution_id": "weibull",
                "distribution": "Weibull",
                "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}],
            },
        },
    }
    if repair is not None:
        node["data"]["repair"] = {
            "source": "params", "distribution_id": "lognormal",
            "params": [{"name": "mu", "value": repair}, {"name": "sigma", "value": 0.4}],
        }
    return node


def _rbd_graph(repairable=False, extra_nodes=(), extra_edges=()):
    repair = 2.0 if repairable else None
    return {
        "unit": "hours",
        "repairable": repairable,
        "ccf_groups": [],
        "nodes": [
            {"id": "input", "type": "input", "data": {"label": "Input"}, "position": {"x": 0, "y": 0}},
            {"id": "output", "type": "output", "data": {"label": "Output"}, "position": {"x": 600, "y": 0}},
            _component("ctrl", "Controller", 2000, 1.6, repair),
            _component("pumpA", "Pump A", 900, 1.4, repair),
            _component("pumpB", "Pump B", 900, 1.4, repair),
            *extra_nodes,
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "ctrl"},
            {"id": "e2", "source": "ctrl", "target": "pumpA"},
            {"id": "e3", "source": "ctrl", "target": "pumpB"},
            {"id": "e4", "source": "pumpA", "target": "output"},
            {"id": "e5", "source": "pumpB", "target": "output"},
            *extra_edges,
        ],
    }


def _save_rbd(client, name="Cooling loop", graph=None):
    r = client.post("/api/rbds", json={"name": name, "graph": graph or _rbd_graph()})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _link_rbd(client, rbd_id):
    r = client.post("/api/public-links", json={"collection": "rbds", "artifact_id": rbd_id})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_rbd_link_public_read_carries_graph_and_analysis(client):
    client.act_as(A)
    rbd_id = _save_rbd(client)
    token = _link_rbd(client, rbd_id)
    # Several links per artifact, like every other collection.
    assert client.post(
        "/api/public-links", json={"collection": "rbds", "artifact_id": rbd_id}
    ).json()["token"] != token

    client.act_as(None)
    pub = client.get(f"/api/public/{token}")
    assert pub.status_code == 200
    data = pub.json()
    assert data["collection"] == "rbds"
    assert data["shared_by"] == "Alice"
    a = data["artifact"]
    assert a["name"] == "Cooling loop"
    assert a["graph"]["unit"] == "Hours"  # stored "hours", shown in the app's spelling (#265)
    assert {n["id"] for n in a["graph"]["nodes"]} == {"input", "output", "ctrl", "pumpA", "pumpB"}
    assert len(a["graph"]["edges"]) == 5
    # Positions survive so the public canvas matches the owner's layout.
    assert a["graph"]["nodes"][2]["position"] == {"x": 0, "y": 0}

    # The analysis is computed server-side: reliability curve, MTTF, B-lives.
    an = a["analysis"]
    assert a["analysis_error"] is None
    assert an.get("kind") != "repairable"
    assert an["unit"] == "Hours"  # shown in the app's spelling (#265)
    assert an["mttf"] > 0 and an["blife"]["b10"] > 0
    assert len(an["time"]) == len(an["system"]["sf"]) > 10
    assert an["structure"]["min_cut_sets"]


def test_rbd_public_payload_has_no_identities_or_saved_ids(client):
    client.act_as(A)
    rbd_id = _save_rbd(client)
    token = _link_rbd(client, rbd_id)
    client.act_as(None)
    r = client.get(f"/api/public/{token}")
    body = r.text
    assert "owner_id" not in body and "updated_by" not in body and "read_only" not in body
    assert "edited_by" not in body and "Ann" not in body
    assert A not in body and "a@x.com" not in body
    # Saved-model references are the owner's artifact ids — not shared.
    assert "modelId" not in body and "model-ctrl" not in body
    # ...but the model summary the canvas renders is still there.
    model = r.json()["artifact"]["graph"]["nodes"][2]["data"]["model"]
    assert model["distribution"] == "Weibull" and len(model["params"]) == 2


def test_rbd_repairable_public_read_reports_availability(client, monkeypatch):
    from backend.services import rbd_analysis

    monkeypatch.setattr(rbd_analysis.limits, "_AVAIL_SIMS", 50)

    # Modules outside the package still read this on the package (the runtime quote, Download as Python).

    monkeypatch.setattr(rbd_analysis, "_AVAIL_SIMS", 50)
    client.act_as(A)
    rbd_id = _save_rbd(client, name="Repairable loop", graph=_rbd_graph(repairable=True))
    token = _link_rbd(client, rbd_id)
    # Public links never simulate: until the owner runs it there's a note.
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["analysis"] is None
    assert "hasn't calculated this diagram's availability" in a["analysis_note"]
    # The owner (entitled: billing is off) runs it once; the link serves that.
    client.act_as(A)
    r = client.get(f"/api/rbds/{rbd_id}/analyze")
    assert r.status_code == 200 and r.json()["cached"] is False
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["graph"]["repairable"] is True
    assert a["analysis_note"] is None
    an = a["analysis"]
    assert an["kind"] == "repairable" and an["cached"] is True
    assert 0 < an["steady_state_availability"] <= 1
    assert an["mean_up_time"] > 0 and an["mean_down_time"] > 0


def test_a_plants_shared_page_says_what_it_delivers(client, monkeypatch):
    """Capacities on the blocks: the link carries the production figures too, in step with the owner's."""
    from backend.services import rbd_analysis

    monkeypatch.setattr(rbd_analysis.limits, "_AVAIL_SIMS", 50)
    monkeypatch.setattr(rbd_analysis, "_AVAIL_SIMS", 50)
    client.act_as(A)
    graph = _rbd_graph(repairable=True)
    for node in graph["nodes"]:
        if node["id"] in ("pumpA", "pumpB"):
            node["data"]["capacity"] = 50
    graph["production"] = {"demand": 100, "unit": "m3/h"}
    rbd_id = _save_rbd(client, name="Pumping station", graph=graph)
    token = _link_rbd(client, rbd_id)
    assert client.get(f"/api/rbds/{rbd_id}/analyze").status_code == 200
    mine = client.post("/api/rbds/production", json={"graph": graph}).json()["production"]
    client.act_as(None)
    an = client.get(f"/api/public/{token}").json()["artifact"]["analysis"]
    made = an["production"]
    assert made["production_availability"] == pytest.approx(mine["production_availability"], rel=1e-9)
    # A pump down halves the output, though the station is still up.
    assert made["production_availability"] < an["steady_state_availability"]
    assert made["capacity_unit"] == "m3/h"


def test_rbd_subsystem_resolves_in_grantor_scope_and_hides_its_id(client):
    client.act_as(A)
    sub_id = _save_rbd(client, name="Pump pair")
    top = _rbd_graph(extra_nodes=[{
        "id": "ss1", "type": "subsystem", "position": {"x": 300, "y": 200},
        "data": {"label": "Sub-system", "kind": "subsystem", "rbd": {"id": sub_id, "name": "Pump pair"}},
    }], extra_edges=[
        {"id": "e6", "source": "ctrl", "target": "ss1"},
        {"id": "e7", "source": "ss1", "target": "output"},
    ])
    top_id = _save_rbd(client, name="Plant", graph=top)
    token = _link_rbd(client, top_id)

    client.act_as(None)
    r = client.get(f"/api/public/{token}")
    assert r.status_code == 200
    a = r.json()["artifact"]
    assert a["analysis"] is not None and a["analysis_error"] is None
    ss = next(n for n in a["graph"]["nodes"] if n["id"] == "ss1")
    assert ss["data"]["rbd"] == {"name": "Pump pair"}
    assert sub_id not in r.text


def test_rbd_unanalysable_diagram_still_renders(client):
    client.act_as(A)
    graph = _rbd_graph()
    graph["nodes"][2]["data"]["model"] = None  # controller has no non-repairable model
    rbd_id = _save_rbd(client, name="Draft", graph=graph)
    token = _link_rbd(client, rbd_id)
    client.act_as(None)
    r = client.get(f"/api/public/{token}")
    assert r.status_code == 200
    a = r.json()["artifact"]
    assert a["analysis"] is None
    assert "needs a life model" in a["analysis_error"]
    assert len(a["graph"]["nodes"]) == 5


def test_rbd_only_owner_can_link_and_revoked_link_is_gone(client):
    client.act_as(A)
    rbd_id = _save_rbd(client)
    token = _link_rbd(client, rbd_id)

    client.act_as(B)
    r = client.post("/api/public-links", json={"collection": "rbds", "artifact_id": rbd_id})
    assert r.status_code == 404
    assert client.delete(f"/api/public-links/{token}").status_code == 404
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 200

    client.act_as(A)
    assert client.delete(f"/api/public-links/{token}").status_code == 200
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 404


def test_rbd_link_dies_with_diagram(client):
    client.act_as(A)
    rbd_id = _save_rbd(client)
    token = _link_rbd(client, rbd_id)
    assert client.delete(f"/api/rbds/{rbd_id}").status_code == 200
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 404


def test_rbd_link_reads_r_at_the_owners_calculated_time(client):
    # The owner calculated the saved diagram at 4,000 h: its shared page (and a report section,
    # which renders the same payload) reads R(t) there, not at the middle of the axis.
    client.act_as(A)
    rbd_id = _save_rbd(client)
    assert client.get(f"/api/rbds/{rbd_id}").json()["calc_time"] is None
    r = client.post("/api/rbds/analyze", json={"graph": _rbd_graph(), "rbd_id": rbd_id, "evaluate_at": 400})
    assert r.status_code == 200, r.text
    # The owner's own page opens at it too.
    assert client.get(f"/api/rbds/{rbd_id}").json()["calc_time"] == 400
    # A changed, unsaved diagram calculated at another time doesn't replace it.
    other = _rbd_graph()
    other["nodes"][2]["data"]["model"]["params"][0]["value"] = 5000
    assert client.post("/api/rbds/analyze", json={"graph": other, "rbd_id": rbd_id, "evaluate_at": 9}).status_code == 200
    token = _link_rbd(client, rbd_id)
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["evaluated_at"] == 400
    imp = a["analysis"]["importance"]
    assert imp["time"] == 400 and imp["time_basis"] == "given"
    assert 0 < imp["reliability"] < 1


def test_rbd_link_keeps_the_typed_time_when_reopened_and_calculated_with_no_time(client):
    # Calculated at 4,000 h with its band, then reopened: the page's own Calculate (and a plain one
    # with "Running time" left automatic) sends no time. The shared page stays at 4,000 h, band and all.
    client.act_as(A)
    rbd_id = _save_rbd(client)
    band = {"level": 0.9, "b_lives": [1, 10, 50], "times": None}
    r = client.post("/api/rbds/analyze", json={"graph": _rbd_graph(), "rbd_id": rbd_id, "evaluate_at": 4000,
                                               "band": band})
    assert r.status_code == 200, r.text
    token = _link_rbd(client, rbd_id)
    client.act_as(None)
    before = client.get(f"/api/public/{token}").json()["artifact"]
    assert before["evaluated_at"] == 4000

    client.act_as(A)
    for body in ({"graph": _rbd_graph(), "rbd_id": rbd_id},
                 {"graph": _rbd_graph(), "rbd_id": rbd_id, "evaluate_at": None, "band": band}):
        assert client.post("/api/rbds/analyze", json=body).status_code == 200
    client.act_as(None)
    after = client.get(f"/api/public/{token}").json()["artifact"]
    assert after["evaluated_at"] == 4000
    assert before["analysis"].get("band") and after["analysis"].get("band") == before["analysis"]["band"]
    assert after["analysis"]["importance"]["time"] == 4000


def test_rbd_save_keeps_a_calculation_made_just_before_it(client):
    # Calculated at 4,000 h a moment before the diagram as calculated was saved (the analyse
    # didn't match the saved diagram yet): the save carries the time, so the shared page reads it there.
    client.act_as(A)
    first = _rbd_graph()
    first["nodes"][2]["data"]["model"]["params"][0]["value"] = 5000
    rbd_id = _save_rbd(client, graph=first)
    assert client.post("/api/rbds/analyze", json={"graph": _rbd_graph(), "rbd_id": rbd_id,
                                                  "evaluate_at": 4000}).status_code == 200
    assert client.get(f"/api/rbds/{rbd_id}/calc").json()["evaluate_at"] is None  # not the saved one

    r = client.post("/api/rbds", json={"name": "Cooling loop", "graph": _rbd_graph(), "id": rbd_id,
                                       "calc": {"evaluate_at": 4000, "band": {"level": 0.9, "b_lives": [10]}}})
    assert r.status_code == 200, r.text
    # A save with no typed time, or a malformed one, keeps it.
    for calc in ({"evaluate_at": None}, {"evaluate_at": "soon"}, {"evaluate_at": -3}):
        assert client.post("/api/rbds", json={"name": "Cooling loop", "graph": _rbd_graph(), "id": rbd_id,
                                              "calc": calc}).status_code == 200
    token = _link_rbd(client, rbd_id)
    client.act_as(None)
    assert client.get(f"/api/public/{token}").json()["artifact"]["evaluated_at"] == 4000


def test_the_diagram_names_its_blocks_saved_models_as_they_are_called_now(client):
    """A block linked to a saved model keeps the name it was linked with; the diagram's
    GET gives each linked model's name now, so the canvas shows it after a rename, and
    says who edited the diagram last (as fleets and RCM studies do)."""
    client.act_as(A)
    client.db.models.insert_one({"_id": "model-ctrl", "name": "Controller life", "owner_id": A})
    rbd_id = _save_rbd(client)
    client.db.models.insert_one({"_id": "model-pumpA", "name": "Someone else's", "owner_id": B})
    got = client.get(f"/api/rbds/{rbd_id}").json()
    # Only the models the viewer can read; one that doesn't resolve is left out.
    assert got["model_names"] == {"model-ctrl": "Controller life"}
    assert got["updated_by"] and got["updated_at"]
    client.db.models.update_one({"_id": "model-ctrl"}, {"$set": {"name": "Controller life (2026 refit)"}})
    assert client.get(f"/api/rbds/{rbd_id}").json()["model_names"] == {"model-ctrl": "Controller life (2026 refit)"}


def _r_cooling_loop(t):
    # Controller Weibull(2000, 1.6) in series with two pumps Weibull(900, 1.4), either enough.
    import math

    pump = math.exp(-((t / 900.0) ** 1.4))
    return math.exp(-((t / 2000.0) ** 1.6)) * (1.0 - (1.0 - pump) ** 2)


def _calculate(client, rbd_id, at):
    r = client.post("/api/rbds/analyze", json={"graph": _rbd_graph(), "rbd_id": rbd_id, "evaluate_at": at})
    assert r.status_code == 200, r.text


def _shown_at(client, token):
    client.act_as(None)
    artifact = client.get(f"/api/public/{token}").json()["artifact"]
    client.act_as(A)
    return artifact["evaluated_at"], artifact["analysis"]["importance"]["reliability"]


def test_a_later_calculate_never_moves_what_a_shared_page_shows(client):
    # The evidence was kept at 400 h; a later Calculate at another time (a look, by anyone who may edit
    # it) mustn't move the shared page. Only "Show … on shared pages" does, and it says who did.
    client.act_as(A)
    rbd_id = _save_rbd(client)
    _calculate(client, rbd_id, 400)
    token = _link_rbd(client, rbd_id)
    _calculate(client, rbd_id, 9000)
    at, r = _shown_at(client, token)
    # Hand: R(400) = e^-(0.2^1.6) x (1 - (1 - e^-((400/900)^1.4))^2) = 0.92300.
    assert at == 400 and abs(r - _r_cooling_loop(400)) < 1e-9

    kept = client.get(f"/api/rbds/{rbd_id}/calc").json()
    assert kept["evaluate_at"] == 400 and kept["set_by"] == "Alice" and kept["set_at"]
    assert kept["shared"] == {"links": 1, "reports": 0}
    r = client.put(f"/api/rbds/{rbd_id}/calc", json={"evaluate_at": 2000})
    assert r.status_code == 200, r.text
    assert r.json()["evaluate_at"] == 2000 and r.json()["set_by"] == "Alice"
    assert r.json()["shared"] == {"links": 1, "reports": 0}
    assert client.put(f"/api/rbds/{rbd_id}/calc", json={"evaluate_at": -1}).status_code == 422
    at, r = _shown_at(client, token)
    assert at == 2000 and abs(r - _r_cooling_loop(2000)) < 1e-9

    # Someone who can't edit it can't move it.
    client.act_as(B)
    assert client.put(f"/api/rbds/{rbd_id}/calc", json={"evaluate_at": 5}).status_code in (403, 404)


def test_calculating_or_saving_never_changes_a_page_somebody_has(client):
    # A link made before any time was chosen: the first typed Calculate, or a save carrying the time of the
    # last one, changed what its reader saw with nothing said first.
    client.act_as(A)
    rbd_id = _save_rbd(client)
    token = _link_rbd(client, rbd_id)
    before = _shown_at(client, token)
    assert before[0] is None
    _calculate(client, rbd_id, 400)
    saved = client.post("/api/rbds", json={"name": "Cooling loop", "graph": _rbd_graph(), "id": rbd_id, "calc": {"evaluate_at": 400}})
    assert saved.status_code == 200, saved.text
    assert _shown_at(client, token) == before
    # With the link gone, nobody is reading it: a Calculate keeps its time again.
    assert client.delete(f"/api/public-links/{token}").status_code == 200
    _calculate(client, rbd_id, 400)
    assert client.get(f"/api/rbds/{rbd_id}/calc").json()["evaluate_at"] == 400


def test_a_diagram_in_a_report_keeps_its_time_too(client):
    client.act_as(A)
    rbd_id = _save_rbd(client)
    _calculate(client, rbd_id, 400)
    section = {"collection": "rbds", "artifact_id": rbd_id}
    report = client.post("/api/reports", json={"title": "Own time", "sections": [{**section, "at": 900}]}).json()
    shared = lambda: client.get(f"/api/rbds/{rbd_id}/calc").json()["shared"]  # noqa: E731
    assert shared() == {"links": 0, "reports": 0}  # that section doesn't follow the diagram's time
    assert client.put(f"/api/reports/{report['id']}", json={"title": "The diagram's", "sections": [section]}).status_code == 200
    assert shared() == {"links": 0, "reports": 1}
    client.post("/api/rbds", json={"name": "Cooling loop", "graph": _rbd_graph(), "id": rbd_id, "calc": {"evaluate_at": 9000}})
    (shown,) = client.get(f"/api/reports/{report['id']}/view").json()["sections"]
    assert shown["artifact"]["evaluated_at"] == 400


def test_rbd_repairable_link_reads_a_simulation_run_over_a_chosen_window(client, monkeypatch):
    # ANL-J13: a simulation run over a window picked in the Calculator is keyed with that window; the
    # shared page looked only for the default window's and said the simulation hadn't been run.
    from backend.services import rbd_analysis

    monkeypatch.setattr(rbd_analysis.limits, "_AVAIL_SIMS", 50)
    monkeypatch.setattr(rbd_analysis, "_AVAIL_SIMS", 50)
    client.act_as(A)
    rbd_id = _save_rbd(client, name="Repairable loop", graph=_rbd_graph(repairable=True))
    token = _link_rbd(client, rbd_id)
    r = client.get(f"/api/rbds/{rbd_id}/analyze", params={"t_max": 5000, "simulate": True})
    assert r.status_code == 200, r.text
    assert r.json()["t_simulation"] == 5000
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["analysis_note"] is None
    an = a["analysis"]
    assert an["has_simulation"] is True and an["t_simulation"] == 5000
    assert 0 < an["steady_state_availability"] <= 1


def _ring_graph(t=None):
    """Five points on a ring of lines failing 0.05 a year, with a tie Z1-Z3 failing 0.08."""
    lines = [("Z1", "Z2", 0.05), ("Z2", "Z3", 0.05), ("Z3", "Z4", 0.05), ("Z4", "Z5", 0.05), ("Z5", "Z1", 0.05), ("Z1", "Z3", 0.08)]
    points = [{"id": z, "type": "knode", "position": {"x": i * 100, "y": 0}, "data": {"label": z, "n": 1}}
              for i, z in enumerate(("Z1", "Z2", "Z3", "Z4", "Z5"))]
    blocks = [{"id": a + b, "type": "component", "position": {"x": 0, "y": 100}, "data": {"label": f"{a}-{b}", "model": {
        "source": "params", "distribution_id": "exponential", "unit": "Years",
        "params": [{"name": "failure_rate", "value": rate}]}}} for a, b, rate in lines]
    return {
        "unit": "Years", "repairable": False, "ccf_groups": [], "network": {"source": "input", "target": "output", "terminals": "all"},
        "nodes": [{"id": "input", "type": "input", "data": {"label": "Input"}, "position": {"x": 0, "y": 0}},
                  {"id": "output", "type": "output", "data": {"label": "Output"}, "position": {"x": 600, "y": 0}}, *points, *blocks],
        "edges": [{"id": f"{a}{b}{i}", "source": s, "target": d} for a, b, _r in lines
                  for i, (s, d) in enumerate(((a, a + b), (a + b, b)))],
        **({"tab_settings": {"network": {"t": t}}} if t else {}),
    }


def test_a_networks_shared_page_and_report_show_whether_its_points_stay_connected(client):
    client.act_as(A)
    rbd_id = _save_rbd(client, "Ring", _ring_graph("1"))
    token = _link_rbd(client, rbd_id)
    assert client.get(f"/api/rbds/{rbd_id}/calc").json()["evaluate_at"] == 1.0
    pick = next(r for r in client.get("/api/reports/items").json()["items"] if r["artifact_id"] == rbd_id)
    assert pick["reads_at"] == {"unit": "Years", "t": 1.0, "network": True}
    reports = [client.post("/api/reports", json={"title": "Grid", "sections": [
        {"collection": "rbds", "artifact_id": rbd_id, **at}]}).json() for at in ({}, {"at": 2})]
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["analysis_error"] is None and a["evaluated_at"] == 1.0
    out = a["analysis"]
    assert out["kind"] == "network" and out["t"] == 1.0
    assert out["reliability"] == pytest.approx(0.98979, abs=5e-6)
    assert [p["label"] for p in out["terminals"]] == ["Z1", "Z2", "Z3", "Z4", "Z5"]
    assert len(out["pairs"]) == 10 and out["pairs"][0]["reliability"] <= out["pairs"][-1]["reliability"]
    client.act_as(A)
    first, second = (client.get(f"/api/reports/{r['id']}/view").json()["sections"][0]["artifact"]["analysis"] for r in reports)
    assert first["t"] == 1.0 and second["t"] == 2.0 and second["reliability"] < first["reliability"]


def test_a_network_with_no_time_kept_is_read_where_its_about_90_percent(client):
    client.act_as(A)
    token = _link_rbd(client, _save_rbd(client, "Ring", _ring_graph()))
    client.act_as(None)
    a = client.get(f"/api/public/{token}").json()["artifact"]
    assert a["evaluated_at"] is None and a["analysis"]["t_given"] is False
    assert a["analysis"]["reliability"] == pytest.approx(0.9, abs=0.02)
