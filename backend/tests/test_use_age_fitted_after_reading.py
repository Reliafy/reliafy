"""An item fitted after its counter's latest reading is aged from its fit date (#1129).

SYS-MIS-13: an engine read 11 days ago and replaced yesterday was aged from the reading: the use
projected over all 11 days (8.04 h) where only the day since fitting is its own (0.73 h).

Here: an hours counter read 0 thirty-one days ago and 4,000 eleven days ago (200 h a day). The old
item was fitted before both readings; the new one yesterday. By hand its age today is
1 day x 200 h = 200 h (before: 11 days x 200 = 2,200 h).
"""

from datetime import date, timedelta

import pytest

from backend.maintenance import forecast
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore


def _ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "org-fit-after-reading", "tester")


def test_an_item_fitted_after_the_last_reading_is_aged_from_its_fit_date(m):
    pid = m.create_position("Engine 1")["id"]
    m.fit(pid, new_item={"name": "E-100"}, on=_ago(60))
    hrs = m.add_point(pid, "Engine hours", kind="counter", unit="hours")["id"]
    m.record_reading(hrs, 0, on=_ago(31))
    m.record_reading(hrs, 4000, on=_ago(11))
    old = forecast._use_age(m, pid, m.current_fitment(pid), "hours", 0, age_only=True)
    assert old["per_day"] == pytest.approx(200, rel=1e-6)  # 4,000 h over 20 days
    # Its age goes on through today: the 11 days since the reading at 200 h a day are its own.
    assert old["projected"]["added"] == pytest.approx(11 * 200, rel=1e-6)
    m.replace(pid, on=_ago(1), reason="planned", new_item={"name": "E-200"})
    use = forecast._use_age(m, pid, m.current_fitment(pid), "hours", 0, age_only=True)
    # One day of its own use, 200 h; before, the 11 days since the reading (2,200 h).
    assert use["age"] == pytest.approx(200, rel=1e-6)
    assert use["projected"]["added"] == pytest.approx(200, rel=1e-6)
