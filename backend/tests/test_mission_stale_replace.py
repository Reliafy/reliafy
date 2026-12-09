"""SYS-HND-01: a product design's mission after both pumps' models are replaced (Models tab, the
model row's More › Replace with…) says it's out of date, on every way it's read (the mission's own
detail, its answers, Calculate), until it's refreshed, and Refresh moves it to the new figure.

HX-5 skid: Pump A and Pump B, any 1 of 2 needed (all running), each Weibull eta 12,000 h, beta 1.8;
plate exchanger MTBF 60,000 h; controller MTBF 40,000 h; a 2,000-hour season, from new. Two items
are built from the design first. Then both pumps take the field fit (Weibull eta 5,150 h, beta 2.97).
By hand: R = (1 - (1 - Rp)^2) * exp(-2000/60000) * exp(-2000/40000), Rp = exp(-(2000/eta)^beta):
0.91865 on the design model, 0.91690 on the field fit.
"""

import json
import math

import pytest

from backend.maintenance import built_missions
from backend.maintenance import position_models as pm
from backend.routers import rbd_missions as missions_router
from backend.services import mission_requests as missions
from backend.services import models as models_service
from backend.services import rbd_missions as rm
from backend.services.access import AccessCtx
from backend.tests.test_mission_subassembly_kept import ORG, OWNERS, db, m  # noqa: F401 - fixtures


def _ctx():
    return AccessCtx(user={"uid": ORG, "email": "a@x.com", "name": "A"}, uid=ORG, workspace="personal",
                     write_owner=ORG, read_owners=OWNERS, list_owners=ORG, share_fallback=False)


def _model(db, name, dist, params):
    return models_service.import_model(db, ORG, name, dist, unit="Hours", params=params).id


def _weibull(db, name, eta, beta):
    return _model(db, name, "weibull", [{"name": "alpha", "value": eta}, {"name": "beta", "value": beta}])


def _by_hand(eta, beta):
    rp = math.exp(-((2000 / eta) ** beta))
    return (1 - (1 - rp) ** 2) * math.exp(-2000 / 60000) * math.exp(-2000 / 40000)


def test_replacing_both_pumps_models_marks_the_design_mission_out_of_date(m, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(missions, "maintenance_for", lambda *a, **k: m)
    top = m.create_product("HX-5 skid", part_number="HX5")["id"]
    a = m.create_position("Pump A", parent_id=top)["id"]
    b = m.create_position("Pump B", parent_id=top)["id"]
    px = m.create_position("Plate exchanger", parent_id=top)["id"]
    ctl = m.create_position("Controller", parent_id=top)["id"]
    m.create_group("Pumps", [a, b], k=1)
    design = _weibull(db, "Pump A design", 12000, 1.8)
    pm.link_saved(m, db, OWNERS, set(), a, "model", design)
    pm.link_saved(m, db, OWNERS, set(), b, "model", design)
    pm.link_saved(m, db, OWNERS, set(), px, "model", _model(db, "PX", "exponential", [{"name": "failure_rate", "value": 1 / 60000}]))
    pm.link_saved(m, db, OWNERS, set(), ctl, "model", _model(db, "Ctl", "exponential", [{"name": "failure_rate", "value": 1 / 40000}]))
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Season", tree=True,
                                setup={"clock": "operating", "from": "new"}, length={"value": 2000, "unit": "hours"})
    rid = made["rbd"]["id"]
    for serial in ("HX5-101", "HX5-102"):
        built_missions.build_item(m, db, OWNERS, set(), top, serial, dry_run=False)

    def answers():
        rbd = missions.readable_rbd(db, rid, _ctx())
        return missions.mission_answers_for(db, _ctx(), rbd, rm.LEGACY_ID)[1]

    first = answers()
    assert first.get("out_of_date") is None
    assert first["chance"]["value"] == pytest.approx(_by_hand(12000, 1.8), rel=1e-6)
    assert first["chance"]["value"] == pytest.approx(0.91865, abs=1e-5)

    field = _weibull(db, "Pump field fit", 5150, 2.97)
    for pos in (a, b):  # Replace with…: the new model takes the old row's place
        pm.link_saved(m, db, OWNERS, set(), pos, "model", field, None, "", m.position_models(pos)[0]["id"])

    got = answers()
    assert sorted(x["label"] for x in got["out_of_date"]["blocks"]) == ["Pump A", "Pump B"]
    assert got["chance"]["method"] == "out_of_date"
    detail = json.loads(missions_router.get_mission(rid, rm.LEGACY_ID, session=db, ctx=_ctx()).body)
    assert detail["summary"]["out_of_date"]["blocks"]

    out = pm.refresh_mission_rbd(m, db, OWNERS, set(), top, rid, ORG)
    assert sorted(x["label"] for x in out["refreshed"]) == ["Pump A", "Pump B"]
    got = answers()
    assert got.get("out_of_date") is None
    assert got["chance"]["value"] == pytest.approx(_by_hand(5150, 2.97), rel=1e-6)
    assert got["chance"]["value"] == pytest.approx(0.91690, abs=1e-5)
