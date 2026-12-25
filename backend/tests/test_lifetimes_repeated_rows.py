"""NEW-J14: a seal log with two rows entered twice. The dataset page said "a fit would refuse
them" in left-truncation words while the fit took them; now the repeats are named, and the message
for an item's two rows at one time is in plain words and doesn't claim a fit refuses them.

Since SYS-HND-01, an item column on plain lives names each row's unit and every row is a life, as
the fit reads it; only start-and-stop rows follow one item over time (``item_data``)."""

import pandas as pd
import pytest

from backend.services import lifetimes as L

READING = {"x": "life", "c": "status", "i": "seal", "c_map": {"failed": 0, "still fitted": 1}}


def _log():
    rows = [("S01", 1200, "failed"), ("S02", 3400, "still fitted"), ("S03", 2100, "failed"),
            ("S02", 3400, "still fitted"), ("S04", 900, "failed"), ("S04", 900, "failed")]
    return pd.DataFrame(rows, columns=["seal", "life", "status"])


def test_exact_repeats_are_named_and_drawn_once():
    out = L.for_frame(_log(), READING)
    assert out["repeated_rows"] == [4, 6]
    # Named, and still counted as the fit counts them: one life per row.
    assert out["mode"] == "rows" and out["summary"]["units"] == 6
    assert [ln["id"] for ln in out["lines"]] == ["S01", "S02", "S03", "S02", "S04", "S04"]


def test_no_item_column_no_repeat_flag():
    df = pd.DataFrame({"life": [100, 100, 250], "status": ["failed"] * 3})
    out = L.for_frame(df, {"x": "life", "c": "status", "c_map": {"failed": 0}})
    assert out["repeated_rows"] == []


def test_an_items_two_rows_at_one_time_are_said_plainly_and_not_as_a_fit_refusal():
    df = pd.DataFrame([("S08", 3200, "failed"), ("S08", 3200, "still fitted")], columns=["seal", "life", "status"])
    # As plain lives they are two seals' lives, as the fit reads them: nothing refused.
    s = L.for_frame(df, READING)["summary"]
    assert (s["units"], s["failed"], s["running"]) == (2, 1, 1)
    # Followed over time, the item's line can't be drawn: said in plain words.
    with pytest.raises(L.LifetimesError) as err:
        L.item_data(df.assign(status=[0, 1]), {"x": "life", "c": "status", "i": "seal"})
    assert err.value.fit is False
    text = str(err.value)
    assert "“S08” has 2 rows at 3200 (rows 1 and 2)" in text and "truncat" not in text


def test_a_second_life_column_is_not_guessed_as_a_covariate():
    """MNE-COP-01: de_hours and nde_hours on one motor; nde_hours was put in Z."""
    from backend.services import dataset_reading

    preview = {"columns": ["motor", "de_hours", "nde_hours", "load"], "n_rows": 120,
               "preview": [["M001", 21000.0, 25000.0, 3.5]], "dtypes": ["str", "float64", "float64", "float64"],
               "n_unique": [120, 120, 119, 12], "blanks": [0, 0, 0, 0], "values": [None, None, None, None],
               "whole": [None, False, False, False]}
    r = dataset_reading.guess(preview)
    assert r["x"] == "de_hours" and r["z"] == ["load"] and "nde_hours" in r["not_used"]


def test_from_now_on_one_system_says_one_system_not_fleet():
    """FLT-J06: HT-04's final drive, five failures to 24,000 h. From now on: 5 ((29/24)^1.829 - 1)
    = 2.07 in the next 5,000 h, and the note names the one system instead of a "fleet rate"."""
    from backend import recurrent as rec
    from backend import recurrent_forecast as rf

    df = pd.DataFrame({"truck": ["HT-04"] * 6, "hours": [6100, 11800, 15900, 19700, 22600, 24000],
                       "failed": [0, 0, 0, 0, 0, 1]})
    _, cid = rec.fit(df, {"x": "hours", "i": "truck", "c": "failed"}, "crow_amsaa", "hours", gof_test=False)
    out = rf.from_now(rec.get_live(cid), 5000)
    assert out["n_systems"] == 1 and "fleet" not in out["note"] and "HT-04" in out["note"]


def test_a_serial_typed_two_ways_is_said_and_both_rows_still_counted():
    df = pd.DataFrame([("P1", "BT-09", 6110, "failed"), ("P1", "bt-09", 6110, "failed"), ("P1", "BT-10", 7100, "failed"),
                       ("P2", "BT-11", 7100, "failed")], columns=["line", "belt", "life", "status"])
    said = ["Counted as 2 lives: rows 1 and 2, the same but for “BT-09” and “bt-09”. If they are one unit typed two "
            "ways, take one out of the data."]
    reading = {"x": "life", "c": "status", "c_map": {"failed": 0}}
    for r in (reading, {**reading, "i": "belt"}, {**reading, "i": "line"}):
        out = L.for_frame(df, r)
        assert out["typed_two_ways"] == said and out["summary"]["units"] == 4 and out["repeated_rows"] == []


def test_one_id_typed_two_ways_on_rows_that_differ():
    df = pd.DataFrame({"belt": ["SN 09", "BT-10", "9", "BT-10"], "life": [10, 20, 30, 40]})
    assert L.for_frame(df, {"x": "life", "i": "belt"})["typed_two_ways"] == [
        "Counted as different units: “SN 09” and “9” (rows 1 and 3). If they are one unit typed two ways, make them "
        "the same in the data."]
    # With no column of ids, a number typed two ways isn't a unit's name; nor is a word in any column.
    assert L.for_frame(df, {"x": "life"})["typed_two_ways"] == []
    sites = pd.DataFrame({"site": ["North", "north"], "life": [100, 100]})
    assert L.for_frame(sites, {"x": "life"})["typed_two_ways"] == []


def test_many_pairs_are_named_up_to_five():
    ids = [f"{p}{k}" for k in range(1, 9) for p in ("B-", "b")]
    out = L.for_frame(pd.DataFrame({"belt": ids, "life": range(1, 17)}), {"x": "life", "i": "belt"})["typed_two_ways"]
    assert len(out) == 6 and out[-1] == "And 3 more like those."
