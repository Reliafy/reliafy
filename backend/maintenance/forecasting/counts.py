"""How many times a part fails in each of a run of windows, from its age today: RePyability's numbers, in the
shape the forecast's rows read.

A window may start later than today (``before``: how much the part runs until then, in its life's unit). It is
worked out from the part's age today through everything before it: a part that fails before the window starts is
replaced then, and its replacement is what runs in the window. So a later window's count is the sum of its months in
the forecast from today.

A fleet's hundreds of lives at different ages are one life over one run of windows: :class:`AtAges` asks RePyability
for enough ages to draw the curve, reads the rest off it, and checks it against ages worked out in full."""

from __future__ import annotations

from backend.optional import noted
from typing import Any

import numpy as np

#: The span of ages one curve covers, as a share of the windows' and the life's own scale, and its points.
_AGE_BANDS = 6
_POINTS = 13
#: The most a curve may differ, at an age worked out in full, for it to be used.
_TOLERANCE = 1e-6


class _Windows:
    """A life forecast over windows in operating time (not calendar periods), the shape the rows
    read from ``failures_by_period``."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _count_at(counts, probabilities, q: float) -> float:
    """The smallest count whose chance of that many or fewer reaches ``q`` (a percentile of a count)."""
    cum = np.cumsum(np.asarray(probabilities, dtype=float))
    at = int(np.searchsorted(cum, q / 100.0 - 1e-12))
    return float(counts[min(at, len(counts) - 1)])


def _total_of(whole) -> dict:
    """One window's distribution (RePyability's) as the total the rows read."""
    probs = [float(p) for p in whole.failure_probabilities]
    counts = np.arange(len(probs))
    return {"expected_failures": float(whole.expected_failures), "expected_cost": float(whole.mean),
            "cost_low": float(whole.percentiles[0]), "cost_high": float(whole.percentiles[1]),
            "failures_low": _count_at(counts, probs, 5.0), "failures_high": _count_at(counts, probs, 95.0),
            "failure_probabilities": probs, "probability": 1.0 - probs[0] if probs else 0.0}


def _nothing_runs(n: int, has_cost: bool) -> _Windows:
    """No use in any window: no failure in them, for certain."""
    zero = np.zeros(n)
    money = zero if has_cost else None
    return _Windows(method="numerical", notes=(), expected_failures=zero, expected_cost=money, cost_low=money,
                    cost_high=money, failures_low=zero, failures_high=zero,
                    total={"expected_failures": 0.0, "expected_cost": 0.0, "cost_low": 0.0, "cost_high": 0.0,
                           "failures_low": 0.0, "failures_high": 0.0, "failure_probabilities": [1.0],
                           "probability": 0.0})


def by_windows(part, ends, age: float, policy: dict, before: float = 0.0) -> _Windows:
    """A part's expected failures, cost and their 90% range (the 5th to 95th percentile) in each of
    a run of windows, ``ends`` in the life's unit from now: RePyability's
    ``NonRepairable.cost_by_window`` (or, run to failure with no cost, its exact ``failures``).
    What ``schedule.failures_by_period`` does for calendar periods, for windows of running hours, and for
    windows that start ``before`` from now (``age`` and the ``policy``'s ``since_renewal`` are today's)."""
    ends = np.maximum.accumulate(np.asarray(ends, dtype=float))
    n = len(ends)
    before = max(0.0, float(before))
    has_cost = getattr(part, "cu", None) is not None
    if n and not ends[-1] > before:
        return _nothing_runs(n, has_cost)
    # cost_by_window takes windows that increase: one in which nothing runs has nothing in it.
    moving = np.diff(ends, prepend=before) > 0.0 if before > 0.0 else np.ones(n, dtype=bool)
    lead = [before] if before > 0.0 else []
    kw = {"resets": policy.get("resets"), "age": age, "since_renewal": policy.get("since_renewal"),
          "levels": (5.0, 95.0)}
    found = whole = None
    try:
        got = part.cost_by_window([*lead, *ends[moving]], policy.get("every"), **kw)
        found = list(got.windows)[len(lead):]
        whole = part.cost_by_window([before, ends[-1]], policy.get("every"), **kw).windows[1] if lead else got.total
    except (ValueError, NotImplementedError):
        if policy.get("every") is not None:
            raise
    if found is not None:
        def per(read):
            out = np.zeros(n)
            out[moving] = [float(read(w)) for w in found]
            return out

        def count(q):
            return per(lambda w: _count_at(np.arange(len(w.failure_probabilities)), w.failure_probabilities, q))

        return _Windows(method="numerical", notes=(), expected_failures=per(lambda w: w.expected_failures),
                        expected_cost=per(lambda w: w.mean) if has_cost else None,
                        cost_low=per(lambda w: w.percentiles[0]) if has_cost else None,
                        cost_high=per(lambda w: w.percentiles[1]) if has_cost else None,
                        failures_low=count(5.0), failures_high=count(95.0), total=_total_of(whole))
    got = part.failures([*lead, *ends], age=age)
    expected = np.diff(np.asarray(got.expected_failures, dtype=float), prepend=0.0)[len(lead):]
    in_all = float(expected.sum())
    # The chance of a failure inside a later window isn't what failures gives (by its end, from now): not given.
    chance = float(np.asarray(got.probability, dtype=float)[-1]) if n and not lead else None if lead else 0.0
    total = {"expected_failures": in_all, "expected_cost": in_all * part.cu if has_cost and n else None,
             "probability": chance}
    return _Windows(method="exact", notes=("No ranges: the part has no cost the windows can be worked out with.",),
                    expected_failures=expected, expected_cost=expected * part.cu if has_cost else None,
                    cost_low=None, cost_high=None, failures_low=None, failures_high=None, total=total)


def use_by_period(found: list[dict]) -> list[dict]:
    """What the lives forecast run in each period in their own unit, where that isn't hours: one entry for all
    that run the same ("each of 512 door engines: 14,260 km in January"), the most first. {unit, amounts [per
    period], total, items, positions [{id, name}] (the first few)}."""
    same: dict[tuple, dict] = {}
    for r in found:
        if r.get("use") is None:
            continue
        unit, amounts = r["use"]
        amounts = [round(float(a), 3) for a in amounts]
        entry = same.setdefault((unit, *amounts), {"unit": unit, "amounts": amounts, "total": round(sum(amounts), 3),
                                                   "items": 0, "positions": []})
        entry["items"] += 1
        if len(entry["positions"]) < 3:
            entry["positions"].append(r["row"]["position"])
    return sorted(same.values(), key=lambda e: -e["items"])


class AtAges:
    """One life, run to failure, over one run of windows (``ends``, from ``before``: :func:`by_windows`), at any
    age today: the expected failures in each window and the chance of each count over all of them.

    The first few ages in a band are worked out in full. After that the band's curve is drawn from RePyability's
    figures at ``_POINTS`` ages (Chebyshev points: a polynomial through them), and used only when it gives the ages
    already worked out to ``_TOLERANCE``: the figures are the same, for a tenth of the work on a fleet of 500."""

    def __init__(self, dist, ends, before: float = 0.0):
        from repyability import NonRepairable

        self.part = NonRepairable(dist, unplanned_cost=1.0)
        self.ends = np.maximum.accumulate(np.asarray(ends, dtype=float))
        self.before = max(0.0, float(before))
        self.ranges = True
        try:
            scale = float(np.atleast_1d(dist.mean())[0])
        except Exception:  # noqa: BLE001 - a life with no finite mean: every age in full
            noted("maintenance.forecasting.counts.__init__")
            scale = 0.0
        self.width = 2.0 * scale / _AGE_BANDS if np.isfinite(scale) and scale > 0.0 else 0.0
        self._full: dict[int, list] = {}  # band: [(age, figures)] worked out in full
        self._curve: dict[int, Any] = {}  # band: its polynomial, or None (not smooth enough: each in full)

    def _figures(self, age: float) -> np.ndarray:
        """[the expected failures in each window..., the chances of 0, 1, 2... failures over them all] (RePyability's)."""
        lead = [self.before] if self.before > 0.0 else []
        got = self.part.failures([*lead, *self.ends], age=age)
        expected = np.diff(np.asarray(got.expected_failures, dtype=float), prepend=0.0)[len(lead):]
        if not self.ranges:
            return expected
        try:
            if lead:
                whole = self.part.cost_by_window([self.before, float(self.ends[-1])], age=age, levels=(5.0, 95.0)).windows[1]
            else:
                whole = self.part.cost_distribution(float(self.ends[-1]), age=age, levels=(5.0, 95.0))
        except (ValueError, NotImplementedError):
            self.ranges = False
            return expected
        return np.concatenate([expected, np.asarray(whole.failure_probabilities, dtype=float)])

    def _drawn(self, band: int):
        """The band's curve through ``_POINTS`` ages, or None when it isn't the same figures."""
        from scipy.interpolate import BarycentricInterpolator

        k = np.arange(_POINTS)
        ages = self.width * (band + (1.0 + np.cos(np.pi * (k + 0.5) / _POINTS)) / 2.0)
        rows = [self._figures(float(a)) for a in ages]
        size = max(len(r) for r in rows)
        curve = BarycentricInterpolator(ages, np.array([np.pad(r, (0, size - len(r))) for r in rows]))
        for age, figures in self._full[band]:
            near = np.asarray(curve(age))
            wide = max(len(near), len(figures))
            if np.abs(np.pad(near, (0, wide - len(near))) - np.pad(figures, (0, wide - len(figures)))).max() > _TOLERANCE:
                return None
        return curve

    def at(self, age: float, cost: float) -> _Windows | None:
        """The windows at one age, each failure priced ``cost``; None when the life's ranges can't be had (the
        caller asks RePyability its own way)."""
        n = len(self.ends)
        if not n or not self.ends[-1] > self.before:
            return _nothing_runs(n, True)
        age = float(age)
        band = int(age // self.width) if self.width > 0.0 else 0
        curve = self._curve.get(band)
        if curve is None:
            done = self._full.setdefault(band, [])
            if len(done) >= _POINTS and band not in self._curve and self.width > 0.0 and self.ranges:
                curve = self._curve[band] = self._drawn(band)
        figures = np.asarray(curve(age)) if curve is not None else self._figures(age)
        if not self.ranges:
            return None
        if curve is None:
            self._full.setdefault(band, []).append((age, figures))
        expected = np.clip(figures[:n], 0.0, None)
        chances = np.clip(figures[n:], 0.0, None)
        chances = chances / chances.sum()
        counts = np.arange(len(chances))
        low, high = _count_at(counts, chances, 5.0), _count_at(counts, chances, 95.0)
        count = float(expected.sum())
        return _Windows(method="numerical", notes=(), expected_failures=expected, expected_cost=expected * cost,
                        failures_low=None, failures_high=None, cost_low=None, cost_high=None,
                        total={"expected_failures": count, "expected_cost": count * cost,
                               "cost_low": low * cost, "cost_high": high * cost, "failures_low": low,
                               "failures_high": high, "failure_probabilities": [float(p) for p in chances],
                               "probability": 1.0 - float(chances[0])})
