"""A renewals forecast's counts worked out, not simulated.

RePyability's ``cost_by_window`` gives one item's chance of every number of failures and planned
replacements in each of a run of windows, from its age now, numerically (about 1e-6). Items fail
independently, so a fleet's count in a window is the convolution of its items', and its expected count and
its 90% range both come from that one distribution: a year reads the same on its own and inside a longer
forecast.

Planned replacement at an age starts with the forecast. From a later start an item runs to failure until
then, so what the windows see is the item's age at the start: its age now carried forward if it's still
running, or the age of the replacement put in when it failed. Each of those ages is counted from the start
under the policy (one past the age is replaced at once, in the first window) and weighed by its chance.
"""

from __future__ import annotations

from collections import Counter
from typing import NamedTuple, Optional

import numpy as np

from backend.optional import left_out
from backend.services import worked_part
from backend.warn_capture import ignore_warnings

# Distinct items (age, use a period, end) worked out exactly, and the renewals they may hold between them
# (the work grows with the renewals in each window); past either, the figures stay simulated, labelled so.
_EXACT_ITEM_GROUPS = 60
_EXACT_ITEM_RENEWALS = 100.0
# The same for the periods: distinct items × periods × the lives each may use up (about two seconds).
_EXACT_PERIOD_CELLS = 700.0
# And from a later start or with planned replacement, where each period takes about twice as long.
_EXACT_WINDOW_CELLS = 300.0
# And for the years, which are few: distinct items × years × the lives each may use up.
_EXACT_YEAR_CELLS = 700.0
# The time to a later start is cut into pieces to say when a replacement went in: this many a life.
_START_PIECES = 8
# Rows and columns of a distribution this unlikely are left out, so a large fleet's stays small.
_TRIM = 1e-13


class Joint:
    """The chance of each number of failures and planned replacements together: ``P[i, j]`` that of
    ``f0 + i`` failures and ``p0 + j`` planned replacements."""

    __slots__ = ("P", "f0", "p0")

    def __init__(self, P=((1.0,),), f0: int = 0, p0: int = 0):
        P = np.clip(np.asarray(P, dtype=float), 0.0, None)
        rows = np.flatnonzero(P.sum(axis=1) > _TRIM)
        cols = np.flatnonzero(P.sum(axis=0) > _TRIM)
        P = P[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        self.P, self.f0, self.p0 = P / P.sum(), f0 + int(rows[0]), p0 + int(cols[0])

    def __add__(self, other: "Joint") -> "Joint":
        """The two independent counts together."""
        from scipy.signal import convolve2d, fftconvolve

        way = convolve2d if self.P.size * other.P.size < 1_000_000 else fftconvolve
        return Joint(way(self.P, other.P), self.f0 + other.f0, self.p0 + other.p0)

    def times(self, n: int) -> "Joint":
        """``n`` such independent counts together."""
        out, base = Joint(), self
        while n:
            if n & 1:
                out = out + base
            n >>= 1
            if n:
                base = base + base
        return out

    def mean(self) -> tuple[float, float]:
        """The expected failures and planned replacements."""
        f, p = (np.arange(n) for n in self.P.shape)
        return self.f0 + float(f @ self.P.sum(axis=1)), self.p0 + float(self.P.sum(axis=0) @ p)

    def variance(self) -> float:
        """The variance of the failures."""
        f, chance = np.arange(self.P.shape[0]), self.P.sum(axis=1)
        return max(float(f**2 @ chance - (f @ chance) ** 2), 0.0)

    def interval(self, a: float, b: float = 0.0) -> list[float]:
        """The 90% two-sided range of ``a × failures + b × planned``."""
        at = a * self.f0 + b * self.p0
        return [at + v for v in worked_part.block(self.P, a, b)["interval"]]


class Counts(NamedTuple):
    """``each``: {(age, rate, end): (chance of a failure, expected failures, expected planned)} over the
    horizon. ``total``, ``years`` and ``periods``: the fleet's failures and planned replacements over the
    horizon and in each year and period (None: too many to work out)."""

    each: dict
    total: Joint
    years: Optional[list]
    periods: Optional[list]


def _mixed(parts: list) -> np.ndarray:
    """``[(chance, P)]`` as one distribution."""
    out = np.zeros(np.max([P.shape for _w, P in parts], axis=0))
    for weight, P in parts:
        out[:P.shape[0], :P.shape[1]] += weight * P
    return out


def _mean(dist) -> float:
    return float(np.atleast_1d(dist.mean())[0])


def _pieces(use: float, life: float, every: float, ends) -> np.ndarray:
    """The ends of the pieces of ``use`` (the time to a later start) in which a replacement may go in, ``ends``
    the windows' after it. Within a piece the replacement's planned ones fall in the same windows: a piece
    ends where it would reach the planned age at the start or at the end of a window."""
    cuts = np.linspace(0.0, use, _START_PIECES * max(1, int(np.ceil(use / life))) + 1)
    reach = min(use, every)
    ages = [k * every - end for end in (0.0, *ends) for k in range(1, int((end + reach) / every) + 2)]
    return np.unique(np.concatenate([cuts, [use - x for x in ages if 0.0 < x < reach]]))


class _Items:
    """Each item's counts in the windows between ``stops`` (periods from the start of the forecast, from 0)."""

    def __init__(self, dist, life: float, lead: float, every: Optional[float]):
        from repyability import NonRepairable

        self.part = NonRepairable(dist, unplanned_cost=1.0, planned_cost=0.0)
        self.dist, self.life, self.lead, self.every = dist, life, lead, every
        self._seen: dict = {}  # replacements put in before the start have the same ages for every item

    def _count(self, age: float, ends, every) -> list:
        """``P[failures, planned]`` in each window, then from now to the last end."""
        policy = {} if every is None else {"every": every, "resets": True}
        with np.errstate(all="ignore"), ignore_warnings():
            got = self.part.cost_by_window(ends, age=age, **policy)
        return [w.probabilities for w in (*got.windows, got.total)]

    def _sf(self, x) -> np.ndarray:
        with np.errstate(all="ignore"), ignore_warnings():
            return np.asarray(self.dist.sf(np.asarray(x, dtype=float)), dtype=float)

    def windows(self, age: float, rate: float, stops) -> tuple[list, Optional[np.ndarray]]:
        """The chance of each count, ``P[failures, planned]``, in each window and in all of them (None
        when it takes a call of its own: run to failure from a later start)."""
        if self.lead > 0 and self.every is None:  # what happens before the start isn't counted
            return self._count(age, [rate * (self.lead + k) for k in stops], None)[1:-1], None
        ends = tuple(rate * k for k in stops[1:])
        if self.lead <= 0 or self.every is None:
            found = self._count(age, ends, self.every)
            return found[:-1], found[-1]
        parts = []
        for start_age, chance in self._at_start(age, rate * self.lead, self.every, ends):
            key = (start_age, ends)
            if key not in self._seen:
                self._seen[key] = self._count(start_age, ends, self.every)
            parts.append((chance, self._seen[key]))
        found = [_mixed([(chance, counted[k]) for chance, counted in parts]) for k in range(len(ends) + 1)]
        return found[:-1], found[-1]

    def _at_start(self, age: float, use: float, every: float, ends) -> list[tuple[float, float]]:
        """``[(age, chance)]``: an item's age after ``use`` more, run to failure: its own, or that of a
        replacement put in within one of the pieces (``_pieces``), at its middle."""
        kept = float(self._sf(age + use) / self._sf(age))
        cuts = _pieces(use, self.life, every, ends)
        put_in = np.array([Joint(P).mean()[0] for P in self._count(age, cuts[1:], None)[:-1]])
        ages = use - (cuts[:-1] + cuts[1:]) / 2
        chance = put_in * self._sf(ages)
        if chance.sum() > 0:
            chance = chance * (1.0 - kept) / chance.sum()
        return [(age + use, kept)] + [(float(a), float(c)) for a, c in zip(ages, chance) if c > 0]


def count(dist, ages, rates, periods: int, years=None, *, lead: float = 0.0, every: Optional[float] = None,
          ends=None) -> Optional[Counts]:
    """The fleet's counts over ``periods`` from ``lead`` periods after today: run to failure, or with
    planned replacement at age ``every`` from the start. ``years``: the periods (0-based) in each year.
    ``ends``: each item's last period counted (a warranty limit). None when it can't be done, or not quickly."""
    last = np.full(len(ages), float(periods)) if ends is None else np.minimum(np.asarray(ends, float), periods)
    same = Counter((float(a), float(r), float(e)) for a, r, e in zip(ages, rates, last) if r > 0 and e > 0)
    if periods < 1 or len(same) > _EXACT_ITEM_GROUPS:
        return None
    try:
        life = _mean(dist)
    except Exception:  # noqa: BLE001 - no finite mean: simulate
        left_out("fleet.counts")
        return None
    if not np.isfinite(life) or life <= 0:
        return None
    cycle = life if every is None else min(life, every)
    lives = {key: 1.0 + key[1] * (lead + key[2]) / cycle for key in same}
    if sum(lives.values()) > _EXACT_ITEM_RENEWALS:
        return None
    use_rates = Counter(key[1] for key in same)

    def work(stops) -> float:
        windows = sum(sum(s < key[2] for s in stops[:-1]) * n for key, n in lives.items())
        if every is not None and lead > 0:  # the replacements put in before the start, then each item's own
            for rate, n in use_rates.items():
                pieces = len(_pieces(rate * lead, life, every, [rate * s for s in stops[1:]]))
                windows += pieces * (len(stops) - 1 + n)
        return windows

    by_year = [0.0] + [float(g[-1] + 1) for g in years or []]
    by_period = [float(k) for k in range(periods + 1)]
    wanted = {}
    if len(by_year) > 2 and work(by_year) <= _EXACT_YEAR_CELLS:
        wanted["years"] = by_year
    if periods > 1 and work(by_period) <= (_EXACT_PERIOD_CELLS if every is None and lead <= 0
                                           else _EXACT_WINDOW_CELLS):
        wanted["periods"] = by_period
    each: dict = {}
    fleet = {name: [Joint()] * (len(stops) - 1) for name, stops in wanted.items()}
    total = Joint()
    try:
        items = _Items(dist, life, lead, every)
        for (age, rate, end), n in same.items():
            whole = None
            for name, stops in wanted.items():
                found, together = items.windows(age, rate, [s for s in stops if s < end] + [end])
                whole = together if whole is None else whole
                for k, P in enumerate(found):
                    fleet[name][k] = fleet[name][k] + Joint(P).times(n)
            if whole is None:
                whole = items.windows(age, rate, [0.0, end])[0][0]
            each[(age, rate, end)] = (1.0 - float(whole[0].sum()), *Joint(whole).mean())
            total = total + Joint(whole).times(n)
    except (ValueError, TypeError, NotImplementedError, ArithmeticError, AttributeError, IndexError):
        return None
    if not all(np.isfinite(v) and v >= -1e-9 for got in each.values() for v in got):
        return None
    return Counts(each, total, [total] if len(by_year) == 2 else fleet.get("years"),
                  [total] if periods == 1 else fleet.get("periods"))
