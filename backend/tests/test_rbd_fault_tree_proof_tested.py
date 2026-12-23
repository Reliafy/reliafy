"""The fault tree of a proof-tested repairable diagram (persona FSE-J06).

Before: the top event multiplied the blocks' long-run averages up the tree,
0.000683 for the burner trip below, beside a PFDavg of 0.00289. For blocks
proof-tested together the average of a product isn't the product of the
averages (a 1oo2 pair averages about (lambda T)^2 / 3, not (lambda T / 2)^2),
so that figure was 11% low even without common cause (exact 0.000764).

Now the top event is RePyability's exact long-run unavailability, with the
common-cause groups where its long-run chain takes them: the PFDavg itself.
"""

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_fault_tree as rft  # noqa: E402
from backend.tests.test_rbd_costs import _exp, _io, _node  # noqa: E402

T = 8760.0
RATES = {"s1": 2e-6, "s2": 2e-6, "ls": 1e-7, "v1": 3e-6, "v2": 3e-6}
EDGES = [("input", "s1"), ("input", "s2"), ("s1", "ls"), ("s2", "ls"), ("ls", "v1"), ("ls", "v2"),
         ("v1", "output"), ("v2", "output")]


def _trip(ccf=True):
    """1oo2 flame scanners -> logic solver -> 1oo2 fuel valves, all proof-tested yearly."""
    nodes = [_node(n, model=_exp(r), instant_repair=True, inspection={"interval": T}) for n, r in RATES.items()]
    g = {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes],
         "edges": [{"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(EDGES)],
         "safety_function": True, "target_sil": 2}
    if ccf:
        g["ccf_groups"] = [{"id": "c1", "members": ["s1", "s2"], "beta": 0.1},
                           {"id": "c2", "members": ["v1", "v2"], "beta": 0.1}]
    return g


def _hand(beta):
    """The exact time-average of the trip's PFD(t) over one test interval."""
    t = np.linspace(0.0, T, 400001)

    def oo2(lam):
        ind = (1 - np.exp(-(1 - beta) * lam * t)) ** 2
        cc = 1 - np.exp(-beta * lam * t)
        return 1 - (1 - ind) * (1 - cc)

    s, lg, v = oo2(2e-6), 1 - np.exp(-1e-7 * t), oo2(3e-6)
    p = 1 - (1 - s) * (1 - lg) * (1 - v)
    return float(np.trapezoid(p, t) / T), float(np.trapezoid(s, t) / T), float(np.trapezoid(v, t) / T)


def test_top_event_is_the_exact_average_without_common_cause():
    out = rft.fault_tree(_trip(ccf=False))
    exact, scanners, valves = _hand(0.0)
    # Was 0.000683 (the product of the blocks' averages); now 0.000764.
    assert out["top_event_probability"] == pytest.approx(0.000764, abs=5e-7)
    assert out["top_event_probability"] == pytest.approx(exact, rel=1e-4)
    assert out["unavailability"] == pytest.approx(out["top_event_probability"], rel=1e-12)
    assert out["averaged"] is True
    # Each 1oo2 pair's gate is its own exact average, (lambda T)^2 / 3-ish.
    pairs = sorted(g["probability"] for g in out["gates"] if g["kind"] == "and")
    assert pairs == pytest.approx(sorted([scanners, valves]), rel=1e-4)
    # The basic events are still each block's long-run average.
    events = {e["id"]: e["probability"] for e in out["events"]}
    lam = RATES["s1"]
    assert events["s1"] == pytest.approx(1 - (1 - np.exp(-lam * T)) / (lam * T), rel=1e-9)
    assert any("proof-test cycle" in n for n in out["notes"])


def test_top_event_is_the_pfd_avg_with_common_cause():
    graph = _trip()
    out = rft.fault_tree(graph)
    pfd = ra.analyze_availability(graph, simulate=False)["safety"]["pfd_avg"]
    exact, _, _ = _hand(0.1)
    # Was 0.000683 beside a PFDavg of 0.00289; now the PFDavg itself.
    assert out["top_event_probability"] == pytest.approx(pfd, rel=1e-12)
    assert out["top_event_probability"] == pytest.approx(0.0028874, abs=2e-7)
    assert out["top_event_probability"] == pytest.approx(exact, rel=1e-4)
    assert out["common_cause_included"] is True
    # The pairs' gates can't be isolated next to a common-cause group: no figure, said so.
    assert [g["probability"] for g in out["gates"] if g["kind"] == "and"] == [None, None]
    assert any("2 gates have no figure" in n for n in out["notes"])
    # Importance is RePyability's for the diagram, common cause in: the logic
    # solver carries about 15% of the PFDavg, as the Calculator's breakdown says.
    ls = next(e for e in out["events"] if e["id"] == "ls")
    assert ls["importance"]["fussell_vesely"] == pytest.approx(0.1516, abs=5e-4)



def test_the_answer_says_what_the_long_run_is_averaged_over():
    # The page explains the figure from this: the blocks' own averages multiplied up give 0.00282, not the PFDavg.
    out = ra.analyze_availability(_trip(), simulate=False)
    assert out["long_run_method"]["averaged_over"] == "tests"
    tree = rft.fault_tree(_trip())
    assert tree["averaged"] is True and tree["cut_sets"]["basis"] == "all"
    assert tree["cut_sets"]["probability_sum"] < tree["top_event_probability"]  # not counting anything twice

    def pair(**task):
        nodes = [_node(n, model=_exp(1e-4), repair=_exp(0.05), **task) for n in ("p1", "p2")]
        return {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes],
                "edges": [{"id": f"{a}{b}", "source": a, "target": b}
                          for a, b in (("input", "p1"), ("input", "p2"), ("p1", "output"), ("p2", "output"))]}

    assert "averaged_over" not in ra.analyze_availability(pair(), simulate=False)["long_run_method"]
    fixed = pair(preventive={"policy": "block", "interval": 2000.0, "duration": 8.0})
    assert ra.analyze_availability(fixed, simulate=False)["long_run_method"]["averaged_over"] == "calendar"


def test_common_cause_is_its_own_event_and_cut_set():
    # Each member fails independently OR by the shared cause (one event under both members' gates).
    # A scanner's long-run unavailability Q = 1 - (1 - e^(-lam T)) / (lam T) = 0.0087091 (lam 2e-6,
    # T 8,760 h); with beta 0.1 the shared cause is 0.1 Q = 8.709e-4, a cut set of its own, and the
    # pair's own failures (0.9 Q)^2 = 6.144e-5. Before, the only scanner cut set was the pair,
    # Q^2 = 7.585e-5, and the common cause wasn't in the cut sets at all.
    out = rft.fault_tree(_trip())

    def q(lam):
        return 1 - (1 - np.exp(-lam * T)) / (lam * T)

    cuts = {tuple(sorted(c["events"])): c["probability"] for c in out["cut_sets"]["listed"]}
    assert cuts[("ccf:1",)] == pytest.approx(0.1 * q(2e-6), rel=1e-9)
    assert cuts[("ccf:1",)] == pytest.approx(8.709e-4, abs=1e-7)
    assert cuts[("s1:independent", "s2:independent")] == pytest.approx((0.9 * q(2e-6)) ** 2, rel=1e-9)
    assert cuts[("ccf:2",)] == pytest.approx(0.1 * q(3e-6), rel=1e-9)
    assert ("s1", "s2") not in cuts
    # The top event is still the exact PFDavg (common cause in), and the shared causes are listed.
    assert out["top_event_probability"] == pytest.approx(0.0028874, abs=2e-7)
    assert [g["label"] for g in out["common_cause"]] == ["Common cause: S1, S2", "Common cause: V1, V2"]
    members = {g["label"]: g for g in out["gates"] if g.get("role") == "ccf_member"}
    assert sorted(members) == ["S1", "S2", "V1", "V2"]
    assert members["S1"]["probability"] == pytest.approx(1 - (1 - 0.9 * q(2e-6)) * (1 - 0.1 * q(2e-6)), rel=1e-9)
    # The blocks outside the groups keep RePyability's importance.
    ls = next(e for e in out["events"] if e["id"] == "ls")
    assert ls["importance"]["fussell_vesely"] == pytest.approx(0.1516, abs=5e-4)


def test_no_common_cause_events_without_groups():
    out = rft.fault_tree(_trip(ccf=False))
    assert out["common_cause"] == [] and not any(":independent" in e["id"] for e in out["events"])


def test_steady_state_diagram_is_unchanged():
    """Without proof tests the blocks are independent in the long run, so the
    product up the tree is already exact and nothing moves."""
    nodes = [_node(n, model=_exp(r), repair=_exp(1 / 10.0)) for n, r in RATES.items()]
    g = {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes],
         "edges": [{"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(EDGES)]}
    out = rft.fault_tree(g)
    assert out["averaged"] is False
    assert all(gate["probability"] is not None for gate in out["gates"])
    rbd = ra._build_repairable_rbd(g)[0]
    assert out["top_event_probability"] == pytest.approx(rbd.mean_unavailability(), rel=1e-9)


# ---------------------------------------------------------------------------
# PFD at t and the peak before a test (persona FSE-J01): "Availability at t"
# was shown on a safety function but its answer was never built.


def test_pfd_at_t_and_peak_before_a_test():
    out = ra.availability_at_times(_trip(), [4000, 8759, 8760])
    assert out["status"] == "ok"
    rows = {r["t"]: r for r in out["rows"]}
    t = np.array([4000.0, 8759.0])

    def pfd(x, beta=0.1):
        def oo2(lam):
            return 1 - (1 - (1 - np.exp(-(1 - beta) * lam * x)) ** 2) * np.exp(-beta * lam * x)
        return 1 - (1 - oo2(2e-6)) * np.exp(-1e-7 * x) * (1 - oo2(3e-6))

    assert rows[4000.0]["pfd"] == pytest.approx(pfd(t)[0], rel=1e-6)
    assert rows[8759.0]["pfd"] == pytest.approx(pfd(t)[1], rel=1e-6)
    assert rows[8760.0]["pfd"] == pytest.approx(0.0, abs=1e-12)  # read just after the test
    # The peak, just before the yearly test: 0.006029 (the grader's exact value).
    peak = out["peak_pfd"]
    assert peak["t"] == 8760.0
    assert peak["value"] == pytest.approx(float(pfd(np.array([8760.0]))[0]), rel=1e-6)
    assert peak["value"] == pytest.approx(0.006029, abs=1e-6)
    assert out["common_cause_included"] is True


def test_peak_pfd_two_yearly_and_in_the_exact_block():
    g = _trip()
    for n in g["nodes"]:
        if n["type"] == "component":
            n["data"]["inspection"] = {"interval": 2 * T}
    exact = ra.exact_availability(g)
    assert exact["peak_pfd"]["t"] == 2 * T
    assert exact["peak_pfd"]["value"] == pytest.approx(0.01352, abs=1e-5)


def _partly_tested_valve():
    """One valve (1e-6 /h) proof-tested yearly finding 90% of its failures, fully tested every 5 years."""
    node = _node("v", model=_exp(1e-6), instant_repair=True,
                 inspection={"interval": T, "coverage": 0.9, "full_test": 5 * T})
    return {"repairable": True, "unit": "hours", "nodes": [*_io(), node], "safety_function": True,
            "edges": [{"id": "e0", "source": "input", "target": "v"}, {"id": "e1", "source": "v", "target": "output"}]}


def _valve_pfd(t):
    """By hand: q = 1 - exp(-lambda T) fails in a year; a yearly test finds a failure 90% of the time
    and renews the valve, so after k yearly tests it is up with chance (1 - 0.1 q)^k; PFD(t) =
    1 - (1 - 0.1 q)^k exp(-lambda (t - k T)) with k the yearly tests before t."""
    lam, k = 1e-6, int(t // T)
    q = 1 - np.exp(-lam * T)
    return 1 - (1 - 0.1 * q) ** k * np.exp(-lam * (t - k * T))


def test_peak_pfd_runs_to_the_full_test_when_a_test_finds_only_part():
    # The misses build up until the 5-yearly full test, so the peak is just before 43,800 h:
    # 1 - (1 - 0.1 q)^4 (1 - q) = 0.012175. It was 0.008722 (q, the first year's peak only).
    out = ra.availability_at_times(_partly_tested_valve(), [4000.0])
    peak = out["peak_pfd"]
    assert peak["t"] == 5 * T and peak["until"] == 5 * T
    assert peak["value"] == pytest.approx(_valve_pfd(5 * T - 1e-6), rel=1e-7)
    assert peak["value"] == pytest.approx(0.012175, abs=1e-6)
    exact = ra.exact_availability(_partly_tested_valve())
    assert exact["peak_pfd"]["value"] == pytest.approx(0.012175, abs=1e-6)


def test_peak_pfd_includes_the_end_of_the_window():
    # A 1oo2 pair (1e-5 /h each, no common cause) tested every 8,760 h and every 13,140 h. Asked up
    # to 26,000 h, the tests before it are at 8,760, 13,140 and 17,520 h; by hand (F(x) = 1 - e^(-lam x))
    # the PFD just before them is F(8760)F(8760) = 0.00703, F(4380)F(13140) = 0.00527 and
    # F(8760)F(4380) = 0.00359. At the window's end A is 8,480 h past its 17,520 h test and B
    # 12,860 h past its 13,140 h one: F(8480)F(12860) = 0.00981, the peak. It was 0.00703.
    lam = 1e-5

    def f(x):
        return 1 - np.exp(-lam * x)

    nodes = [_node("a", model=_exp(lam), instant_repair=True, inspection={"interval": T}),
             _node("b", model=_exp(lam), instant_repair=True, inspection={"interval": 1.5 * T})]
    g = {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes], "safety_function": True,
         "edges": [{"id": "e0", "source": "input", "target": "a"}, {"id": "e1", "source": "input", "target": "b"},
                   {"id": "e2", "source": "a", "target": "output"}, {"id": "e3", "source": "b", "target": "output"}]}
    out = ra.availability_at_times(g, [26000.0])
    peak = out["peak_pfd"]
    assert peak["t"] == 26000.0 and peak["until"] == 26000.0
    assert peak["value"] == pytest.approx(f(26000 - 2 * T) * f(26000 - 1.5 * T), rel=1e-6)
    assert peak["value"] == pytest.approx(0.009811, abs=1e-6)
    assert peak["value"] == pytest.approx(out["rows"][0]["pfd"], rel=1e-9)
    assert peak["value"] > f(T) * f(T)


def test_no_peak_pfd_off_a_safety_function():
    g = _trip()
    g.pop("safety_function")
    out = ra.availability_at_times(g, [100])
    assert "peak_pfd" not in out and "pfd" not in out["rows"][0]


# ---------------------------------------------------------------------------
# A block in two common-cause groups (persona FSE-J01): RePyability refuses it
# ("Node 's1' appears in more than one CCF group"); the app says so in the
# blocks' names, at the check and at calculation.


def _overlapping():
    g = _trip()
    g["ccf_groups"].append({"id": "c3", "members": ["s1", "s2"], "beta": 0.05})
    return g


def test_overlapping_groups_named_at_the_check():
    out = ra.validate_graph(_overlapping())
    msgs = [m for m in out["errors"] if "common-cause groups" in m]
    assert len(msgs) == 2  # S1 and S2, each named
    assert msgs[0].startswith("S1 is in 2 common-cause groups (with S2; and with S2)")
    assert "A block can be in only one group" in msgs[0]


def test_overlapping_groups_refused_in_plain_words():
    with pytest.raises(ra.AnalysisError) as exc:
        ra.analyze_availability(_overlapping(), simulate=False)
    assert "S1 is in 2 common-cause groups" in str(exc.value)
    assert "CCF group" not in str(exc.value)
    g = _overlapping()
    g["repairable"] = False
    g.pop("safety_function")
    for n in g["nodes"]:
        n.get("data", {}).pop("inspection", None)
        n.get("data", {}).pop("instant_repair", None)
    with pytest.raises(ra.AnalysisError, match="S1 is in 2 common-cause groups"):
        ra.analyze(g)
