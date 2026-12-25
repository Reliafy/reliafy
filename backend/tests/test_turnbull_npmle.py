"""The Turnbull estimate is the NPMLE: the product-limit over Turnbull's risk
sets, not SurPyval's default Fleming-Harrington reading of them. Checked
against the estimate worked by hand on inspection data whose intervals don't
overlap (where the NPMLE is the share still working at each inspection)."""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from backend import fitting
from backend.tests.test_model_export import _save, _script, client  # noqa: F401 - client is a fixture

# Twelve units checked every 1,000 h: one found failed by 1,000, two between 1,000 and 2,000, three between
# 2,000 and 3,000, two between 3,000 and 4,000, two between 4,000 and 5,000; two still working at 5,000.
ROWS = [(0, 1000)] + [(1000, 2000)] * 2 + [(2000, 3000)] * 3 + [(3000, 4000)] * 2 + [(4000, 5000)] * 2
CSV = "last_ok,found,status\n" + "".join(f"{a},{b},2\n" for a, b in ROWS) + "5000,,1\n5000,,1\n"
DF = pd.DataFrame({"last_ok": [a for a, _ in ROWS] + [5000, 5000],
                   "found": [b for _, b in ROWS] + [np.nan, np.nan],
                   "status": [2] * len(ROWS) + [1, 1]})
MAPPING = {"xl": "last_ok", "xr": "found", "c": "status"}
# By hand: the share still working at each inspection.
NPMLE = {1000: 11 / 12, 2000: 9 / 12, 3000: 6 / 12, 4000: 4 / 12, 5000: 2 / 12}


def test_turnbull_gives_the_npmle_by_hand():
    r = fitting.fit("turnbull", DF, MAPPING)
    model = fitting._MODEL_STORE[r["functions"]["model_id"]]["model"]
    for t, want in NPMLE.items():
        assert float(model.sf(t + 1)) == pytest.approx(want, abs=1e-6), t
    # Not the Fleming-Harrington reading it gave before (0.92 just after 1,000 h).
    assert float(model.sf(1001)) != pytest.approx(0.92, abs=1e-3)


def test_download_as_python_fits_the_same_estimate(client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import run

    model = _save(client, CSV, distribution="turnbull", xl="last_ok", xr="found", c="status", unit="hours")
    script = _script(client, model["id"])
    assert "turnbull_estimator='Kaplan-Meier'" in script
    run(script, tmp_path)  # runs on its own
