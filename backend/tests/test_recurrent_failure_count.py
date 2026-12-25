"""The failures a repairable fit reports: 14 failure rows and one end-of-
record row (c = 1) are 14 failures, not 15. The end-of-record row only says
where the record ends."""

import mongomock
import pandas as pd
import pytest

from backend import recurrent as rec
from backend.tests import python_scripts
from backend.tests.test_recurrent import A, _client

TIMES = [120, 340, 610, 790, 1010, 1150, 1420, 1600, 1730, 1980, 2110, 2300, 2480, 2650]


def _frame():
    rows = [{"unit": "P1", "hours": t, "c": 0} for t in TIMES] + [{"unit": "P1", "hours": 3000, "c": 1}]
    return pd.DataFrame(rows)


MAPPING = {"i": "unit", "x": "hours", "c": "c"}


@pytest.mark.parametrize("model", ["crow_amsaa", "hpp", "grp_i"])
def test_an_end_of_record_row_is_not_a_failure(model):
    payload, _ = rec.fit(_frame(), MAPPING, model, "hours", gof_test=False)
    assert payload["n_events"] == 14
    assert payload["n_events_basis"] == "failures"


def test_a_result_saved_with_the_old_count_is_refitted_on_read():
    from backend.schema import RecurrentModelDoc
    from backend.services import recurrent as recurrent_service

    payload, _ = rec.fit(_frame(), MAPPING, "crow_amsaa", "hours", gof_test=False)
    old = {k: v for k, v in payload.items() if k != "n_events_basis"}
    assert recurrent_service._stale_results(RecurrentModelDoc(id="m", name="M", owner_id=A, dataset_id="d",
                                                              spec={}, results=old))
    assert not recurrent_service._stale_results(RecurrentModelDoc(id="m", name="M", owner_id=A, dataset_id="d",
                                                                  spec={}, results=payload))


def test_the_page_and_the_script_say_14(monkeypatch, tmp_path):
    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    from backend.auth import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        csv = _frame().to_csv(index=False).encode()
        r = client.post("/api/recurrent/models", data={**MAPPING, "unit": "hours", "model": "crow_amsaa",
                                                       "name": "Pump"}, files={"file": ("p.csv", csv, "text/csv")})
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        assert client.get(f"/api/recurrent/models/{mid}").json()["results"]["n_events"] == 14
        out = python_scripts.run(client.get(f"/api/recurrent/models/{mid}/export.py").text, tmp_path)
        assert out["Failures"]["value"] == 14
    finally:
        app.dependency_overrides.clear()
