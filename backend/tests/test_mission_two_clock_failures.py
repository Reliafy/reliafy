"""Failures to expect on a mission keep a two-clock block's starts so far (#1128).

SUP-MIS-02: a two-clock block's state is {age: hours, count: starts}. The failures-to-expect twin
runs it at a usage rate r (SurPyval's at_usage(r): t hours wear it t x (1 + k r) on the combined
clock hours + k x starts), but the count was dropped, so its age there was its hours alone: worn
hours x (1 + k r) on the combined clock, not hours + k x starts (2,985 where 3,688 was right).

Here: seals on hours + 20 x starts (Weibull 9,000, 1.5), r = 0.25 starts an hour (k r = 5), aged
1,000 h and 30 starts: combined 1,000 + 20 x 30 = 1,600, so 1,600 / 6 = 266.67 h on the twin's
clock (before: 1,000 h, i.e. 6,000 combined). Checked against a plain Weibull (9,000, 1.5) on the
combined clock, at age 1,600 over 100 x 6 = 600 combined hours, through the same exact route.
"""

import pytest

from backend.services import mission_answers as ma
from backend.tests.test_rbd_repairable_missions import resolve, two_clock
from backend.tests.test_rbd_usage_phases import graph, node, weib

STATE = {"A": {"age": 1000.0, "count": 30.0}}


def _one(model):
    g = graph([node("A", model)], [("input", "A"), ("A", "output")], [])
    g.pop("phases")
    return ma._twin(g, {})  # as the answers build it: each failed block replaced at once


def test_a_two_clock_blocks_age_on_the_twin_keeps_its_starts():
    state, moved = ma.twin_two_clock_ages(_one(two_clock(0.25)), STATE, resolve)
    assert moved == {"A"}
    assert state["A"]["age"] == pytest.approx((1000 + 20 * 30) / (1 + 20 * 0.25))  # 266.67 h
    # A block without a count, or not on two clocks, is left as it is.
    same, none = ma.twin_two_clock_ages(_one(two_clock(0.25)), {"A": {"age": 1000.0}}, resolve)
    assert same == {"A": {"age": 1000.0}} and none == set()


def test_failures_to_expect_match_the_combined_clock():
    twin = _one(two_clock(0.25))
    state, _ = ma.twin_two_clock_ages(twin, STATE, resolve)
    got = ma.expected_failures(twin, resolve, 100.0, state, simulate=False)
    want = ma.expected_failures(_one(weib(9000, 1.5)), resolve, 600.0, {"A": {"age": 1600.0}}, simulate=False)
    assert got["method"] == "exact" and want["method"] == "exact"
    assert got["expected"] == pytest.approx(want["expected"], rel=1e-6)
    # Hours alone (the old age) is a different answer.
    old = ma.expected_failures(_one(weib(9000, 1.5)), resolve, 600.0, {"A": {"age": 6000.0}}, simulate=False)
    assert old["expected"] > got["expected"] * 1.5
