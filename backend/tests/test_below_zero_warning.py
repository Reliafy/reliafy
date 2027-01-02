"""A whole-line distribution fitted to times from new says, in words, what
chance it puts on failing before 0 (which can't happen)."""

import numpy as np
import pandas as pd
import pytest
from surpyval import Normal

from backend import fitting

T = np.random.default_rng(2).weibull(1.5, 30) * 1000


@pytest.mark.parametrize("dist_id", ["normal", "logistic", "gumbel"])
def test_whole_line_fits_say_the_chance_of_failing_before_zero(dist_id):
    r = fitting.fit(dist_id, pd.DataFrame({"t": T}), {"x": "t"}, unit="hours")
    words = " ".join(r.get("warnings") or [])
    assert "chance of failing before 0 hours" in words and "can't happen" in words


def test_the_share_is_the_models_own_cdf_at_zero():
    r = fitting.fit("normal", pd.DataFrame({"t": T}), {"x": "t"}, unit="hours")
    f0 = float(Normal.fit(T).ff(0))
    assert f"{f0:.1%}" in " ".join(r["warnings"])


def test_no_warning_for_a_life_distribution_or_data_below_zero():
    assert not fitting.fit("weibull", pd.DataFrame({"t": T}), {"x": "t"}).get("warnings")
    r = fitting.fit("normal", pd.DataFrame({"t": T - 500}), {"x": "t"})
    assert not any("before 0" in w for w in r.get("warnings") or [])
