"""A messy repair log (17 rows): a row with no truck, an 'n/a' hour, two
repairs of T-02 at 1,500 h and T-03's repair at 3,400 h after its 3,000 h
end of record. Each is said, not silently fixed: the blank row is left out
(it used to become a system called "nan"), and the late repair is named
with what the fit did about it."""

from pathlib import Path

import pandas as pd
import pytest

from backend import recurrent as rec
from backend import recurrent_models as extra

CSV = Path(__file__).parent / "fixtures" / "truck_repairs_messy.csv"
MAPPING = {"i": "truck", "x": "hours_at_repair", "tr": "record_end_h"}


def _frame(**kw):
    return pd.read_csv(CSV, keep_default_na=False, **kw)  # 'n/a' and the blank id stay text, as uploaded


@pytest.mark.parametrize("model", ["crow_amsaa", "grp_i"])
def test_a_blank_system_id_is_left_out_not_made_a_system(model):
    payload, _ = rec.fit(_frame(), MAPPING, model, "hours", gof_test=False)
    assert payload["n_systems"] == 4
    ids = set(rec.build_inputs(_frame(), MAPPING)["i"].tolist())
    assert ids == {"T-01", "T-02", "T-03", "T-04"} and "nan" not in ids and "" not in ids
    notes = {w["id"]: w["text"] for w in payload["warnings"]}
    assert notes["blank_system"].startswith("Row 13 has no system id")


def test_the_covariate_rows_line_up_with_the_events():
    df = _frame()
    keep = extra.keep_mask(df, MAPPING)
    assert int(keep.sum()) == len(rec.build_inputs(df, MAPPING)["x"])


def test_each_problem_is_named():
    payload, _ = rec.fit(_frame(), MAPPING, "crow_amsaa", "hours", gof_test=False)
    notes = {w["id"]: w["text"] for w in payload["warnings"]}
    assert "Row 16" in notes["bad_time"] and "'n/a'" in notes["bad_time"]
    late = notes["event_after_record_end"]
    assert "T-03 has a failure at 3,400" in late and "end of record at 3,000" in late and "changes the numbers" in late
    assert "T-02 at 1,500" in notes["same_time_failures"]


def test_a_clean_log_has_no_notes():
    df = _frame()
    clean = df[(df.truck != "") & (df.hours_at_repair != "n/a")].drop_duplicates()
    clean = clean[~((clean.truck == "T-03") & (clean.hours_at_repair == "3400"))]
    payload, _ = rec.fit(clean, MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert not [w for w in payload.get("warnings") or []
                if w["id"] in ("blank_system", "bad_time", "event_after_record_end", "same_time_failures")]
    assert payload["beta"] == pytest.approx(0.8604, abs=0.005)  # the scenario's closed form, cleaned


def test_duane_says_how_it_is_fitted_and_matches_crow_amsaa():
    df = _frame()
    clean = df[(df.truck != "") & (df.hours_at_repair != "n/a")]
    duane, _ = rec.fit(clean, MAPPING, "duane", "hours", gof_test=False)
    crow, _ = rec.fit(clean, MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert duane["fit_method"]["id"] == "mle" and "not the classic straight line" in duane["fit_method"]["text"]
    assert crow["fit_method"]["text"] == "Crow-AMSAA (NHPP), fitted by maximum likelihood."
    # The same likelihood with other parameters: Duane's alpha is Crow-AMSAA's beta, and the rates agree.
    alpha = next(p["value"] for p in duane["params"] if p["name"] == "alpha")
    assert alpha == pytest.approx(crow["beta"], rel=1e-4)
    assert duane["mtbf"] == pytest.approx(crow["mtbf"], rel=1e-4)


def test_one_unit_typed_two_ways_is_pointed_out():
    """412 and SN 00412: two systems to the fit, so twice the hours for one pump's failures."""
    df = pd.DataFrame({"sn": ["412", "SN 00412", "0407", "419"], "t": [300.0, 700.0, 500.0, 900.0]})
    r, _ = rec.fit(df, {"i": "sn", "x": "t"}, "hpp", "hours", record_end=1000, gof_test=False)
    note = next(w["text"] for w in r["warnings"] if w["id"] == "systems_typed_two_ways")
    assert "“412” and “SN 00412”" in note and "0407" not in note
    clean = df.assign(sn=["412", "412", "407", "419"])
    r, _ = rec.fit(clean, {"i": "sn", "x": "t"}, "hpp", "hours", record_end=1000, gof_test=False)
    assert not any(w["id"] == "systems_typed_two_ways" for w in r.get("warnings") or [])
