"""Beta (four-parameter) and Uniform: no Wald interval on a fitted end (#1155).

An end is a threshold the data bound (a ≤ the earliest failure, b ≥ the latest time), so the
likelihood isn't regular there and a Fisher-information interval has no basis. ANA-NRP-24's
cartridges (shortest life 209.0 h, longest 824.4 h) showed a's interval running to 229 h and b's
down to 748 h, ends the data rule out. Now the ends carry no interval and say why."""

import numpy as np
import pandas as pd

from backend import fitting, param_intervals
from backend.services import model_export

LIVES = pd.DataFrame({"t": np.random.default_rng(24).beta(1.4, 2.0, 40) * 660.0 + 205.0})


def test_beta4_ends_have_no_interval_and_say_why():
    res = fitting.fit("beta4", LIVES, {"x": "t"})
    by = {p["name"]: p for p in res["params"]}
    for end in ("a", "b"):
        assert by[end]["ci"] is None and by[end]["se"] is None
        assert by[end]["ci_reason"] == param_intervals.ENDS_REASON
    assert by["a"]["value"] <= LIVES["t"].min() and by["b"]["value"] >= LIVES["t"].max()


def test_a_saved_beta4_fit_reads_without_its_old_end_intervals():
    saved = {"kind": "distribution", "distribution_id": "beta4", "ci_level": 0.9,
             "params": [{"name": "alpha", "value": 1.42, "se": 0.3, "ci": [0.98, 2.06]},
                        {"name": "beta", "value": 2.05, "se": 0.5, "ci": [1.35, 3.1]},
                        {"name": "a", "value": 202.0, "se": 16.4, "ci": [175.0, 229.0]},
                        {"name": "b", "value": 863.9, "se": 70.0, "ci": [748.0, 980.0]}]}
    out = param_intervals.corrected_results(saved)
    by = {p["name"]: p for p in out["params"]}
    assert by["a"]["ci"] is None and by["b"]["ci"] is None and by["alpha"]["ci"] is not None


def test_download_as_python_drops_the_end_intervals_too():
    lines = "\n".join(model_export._print_params_lines("Beta4", with_intervals=True, no_interval=("a", "b")))
    assert "errors = [None if name in ('a', 'b') else se" in lines
