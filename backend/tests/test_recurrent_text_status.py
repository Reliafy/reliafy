"""A repairable fit's status column of words: failure words are failures,
end-of-record words ("now", "censored", "running", "suspended") close the
system's record, and any other word is refused by name. Before, every word
read as NaN and NaN as a failure, so each "now" row was one more failure.

The worked example: two systems, three failures each, then a "now" row.
Read right it is 6 failures (SurPyval's Crow-AMSAA on c = 0/1 gives
beta 1.076); read the old way it was 8 failures and beta 1.425.
"""

import numpy as np
import pandas as pd
import pytest
from surpyval.recurrent import CrowAMSAA

from backend import recurrent as rec
from backend import recurrent_systems
from backend.fitting import FitError

SYS = ["A"] * 4 + ["B"] * 4
TIMES = [100, 250, 400, 500, 80, 300, 450, 600]
CODES = [0, 0, 0, 1, 0, 0, 0, 1]
MAPPING = {"i": "sys", "x": "t", "c": "status"}


def _frame(words):
    return pd.DataFrame({"sys": SYS, "t": TIMES, "status": words})


def _beta(payload):
    return next(p["value"] for p in payload["params"] if p["name"] == "beta")


def test_now_rows_close_the_record_not_count_as_failures():
    words = ["failed", "failed", "failed", "now"] * 2
    payload, _ = rec.fit(_frame(words), MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert payload["n_events"] == 6
    ref = CrowAMSAA.fit(x=np.array(TIMES, float), i=np.array(SYS), c=np.array(CODES))
    assert _beta(payload) == pytest.approx(ref.params[1], rel=1e-6)
    assert _beta(payload) == pytest.approx(1.0762, abs=1e-3)
    # The old reading (every row a failure) for the record: 8 failures, beta 1.425.
    old = CrowAMSAA.fit(x=np.array(TIMES, float), i=np.array(SYS), c=np.zeros(8, int))
    assert old.params[1] == pytest.approx(1.4246, abs=1e-3)
    # And the words fit is the same as the 0/1 codes.
    coded, _ = rec.fit(_frame(CODES), MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert _beta(coded) == pytest.approx(_beta(payload))
    assert not any(w["id"] == "no_record_end" for w in payload.get("warnings") or [])


@pytest.mark.parametrize("fail, end", [
    ("Failed", "Now"), ("failure", "censored"), ("F", "S"), ("fail", "running"), ("Failed", "Suspended"),
    ("FAILED", "end of record"), ("failed", "End_of_observation"),
])
def test_the_vocabulary_reads_both_ways(fail, end):
    words = [fail, fail, fail, end] * 2
    assert rec.censor_flags(_frame(words), "status").tolist() == [float(c) for c in CODES]


def test_numbers_and_blanks_are_unchanged():
    df = _frame(["0", 0, None, 1, 0, "", 0.0, "1"])
    flags = rec.censor_flags(df, "status")
    assert flags.tolist()[:2] == [0.0, 0.0] and flags.tolist()[3] == 1.0 and flags.tolist()[7] == 1.0
    assert np.isnan(flags.tolist()[2]) and np.isnan(flags.tolist()[5])


def test_unknown_words_are_refused_by_name():
    words = ["failed", "failed", "maybe", "now", "failed", "failed", "unsure", "now"]
    with pytest.raises(FitError) as err:
        rec.fit(_frame(words), MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert "'maybe'" in str(err.value) and "'unsure'" in str(err.value)


def test_end_of_test_and_costs_read_the_words_too():
    words = ["failed", "failed", "failed", "now"] * 2
    df = _frame(words)
    # Each system's "now" row is its own end, so a typed end of test before it is not refused.
    out, mapping = rec.with_record_end(df, MAPPING, 550)
    assert mapping["tr"] == rec.RECORD_END_COLUMN
    df = df.assign(cost=[10] * 8)
    costs = recurrent_systems.system_costs(df, {**MAPPING, "cost": "cost"})
    assert sum(s["failures"] for s in costs["systems"]) == 6
