"""How often, as other systems and people write it: into the app's intervals and calendar rules.

    3 + MONTHS (two columns)     every 3 months
    6M, 3 mth, 500 h, quarterly  the same, in one cell
    500 h or 6 months            two limits, whichever comes first
    first Monday of every month, 15th of every month, 1 March every year,
    every 2 weeks on Tuesday     a rule (how_often.py)
    12 months at a shutdown      at the first planned shutdown from then on

It only reads the words. Whether a rule is one the app has, and every date that follows from it, is
how_often.py's and the scheduling library's.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from backend.maintenance import how_often
from backend.maintenance.core.measurements import USAGE_UNITS, _is_calendar
from backend.maintenance.rcm_decisions import norm_unit

_UNITS = {
    "days": "d day days dy dys daily", "weeks": "w wk wks week weeks wkly weekly",
    "months": "m mo mos mon mth mths mnth mnths month months monthly",
    "years": "y yr yrs year years a pa annum annual annually yearly",
    "hours": "h hr hrs hour hours", "cycles": "cyc cycle cycles", "starts": "start starts", "km": "km kms kilometre "
    "kilometres kilometer kilometers", "miles": "mi mile miles",
}
_UNIT = {word: unit for unit, words in _UNITS.items() for word in words.split()}
_USE = re.compile(r"^(?:operating|running|run|service|engine|flight|machine|meter)\s+(?=h)")

# Said in one word.
_WORDS = {
    "daily": (1, "days"), "weekly": (1, "weeks"), "fortnightly": (2, "weeks"), "monthly": (1, "months"),
    "quarterly": (3, "months"), "half yearly": (6, "months"), "semi annual": (6, "months"),
    "semi annually": (6, "months"), "annual": (1, "years"), "annually": (1, "years"), "yearly": (1, "years"),
    "biennial": (2, "years"), "biennially": (2, "years"),
}
_TWICE = ("bimonthly", "bi monthly", "biweekly", "bi weekly", "biannual", "bi annual", "biannually", "bi annually")
_COUNT = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_NTH = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5,
        "last": -1, "second last": -2, "2nd last": -2}
_DAY = "|".join(rf"{d[:3].lower()}\w*" for d in how_often.WEEKDAYS)
_MONTH = {name.lower()[:n]: i for i, name in enumerate(how_often.MONTHS, 1) for n in (3, 4, len(name))}
_MONTHS = "|".join(sorted(_MONTH, key=len, reverse=True))
_ORDINAL = "|".join(sorted(_NTH, key=len, reverse=True))
_EVERY_MONTH = r"(?:the|every|each|a)(?:\s+(?P<n>\w+))?\s+months?"
_EVERY_YEAR = r"(?:\s+(?:every|each|a|of every|of each)(?:\s+(?P<n>\w+))?\s+years?|\s+(?:yearly|annually))?"
_ON = r"(?:on\s+)?(?:the\s+)?"

_RULES: tuple[tuple[re.Pattern, Callable[[dict], dict]], ...] = (
    # first Monday of every month; last Friday of every 3 months
    (re.compile(rf"{_ON}(?P<nth>{_ORDINAL})\s+(?P<weekday>{_DAY})\s+(?:of|in)\s+{_EVERY_MONTH}"),
     lambda g: {"kind": "monthly", "every": _n(g["n"]), "weekday": _weekday(g["weekday"]), "nth": _NTH[g["nth"]]}),
    # 15th of every month; day 15 of each month; last day of every month
    (re.compile(rf"{_ON}(?:day\s+)?(?P<day>\d{{1,2}}|last\s+day)(?:st|nd|rd|th)?(?:\s+day)?\s+(?:of|in)\s+{_EVERY_MONTH}"),
     lambda g: {"kind": "monthly", "every": _n(g["n"]), "day": _day_of(g["day"])}),
    # monthly on the first Monday; every 3 months on the 15th
    (re.compile(rf"(?:monthly|every\s+(?:(?P<n>\w+)\s+)?months?)\s+on\s+(?:the\s+)?(?:(?P<nth>{_ORDINAL})\s+"
                rf"(?P<weekday>{_DAY})|(?:day\s+)?(?P<day>\d{{1,2}}|last\s+day)(?:st|nd|rd|th)?)"),
     lambda g: {"kind": "monthly", "every": _n(g["n"]),
                **({"weekday": _weekday(g["weekday"]), "nth": _NTH[g["nth"]]} if g["nth"] else {"day": _day_of(g["day"])})}),
    # first Tuesday of November (every year)
    (re.compile(rf"{_ON}(?P<nth>{_ORDINAL})\s+(?P<weekday>{_DAY})\s+(?:of|in)\s+(?P<month>{_MONTHS})\b{_EVERY_YEAR}"),
     lambda g: {"kind": "yearly", "every": _n(g["n"]), "month": _MONTH[g["month"]], "weekday": _weekday(g["weekday"]),
                "nth": _NTH[g["nth"]]}),
    # 1 March every year; the 1st of March each year; every 2 years on 1 March
    (re.compile(rf"{_ON}(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<month>{_MONTHS})\b{_EVERY_YEAR}"),
     lambda g: {"kind": "yearly", "every": _n(g["n"]), "month": _MONTH[g["month"]], "day": int(g["day"])}),
    (re.compile(rf"(?:yearly|annually|every\s+(?:(?P<n>\w+)\s+)?years?)\s+on\s+(?:the\s+)?(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
                rf"\s+(?:of\s+)?(?P<month>{_MONTHS})"),
     lambda g: {"kind": "yearly", "every": _n(g["n"]), "month": _MONTH[g["month"]], "day": int(g["day"])}),
    # every Tuesday; weekly on Tuesday; every 2 weeks on Tuesday
    (re.compile(rf"(?:every|each|weekly\s+on|(?:every\s+(?:(?P<n>\w+)\s+)?weeks?|fortnightly(?P<two>))\s+on)\s+(?:a\s+)?"
                rf"(?P<weekday>{_DAY})"),
     lambda g: {"kind": "weekly", "every": 2 if g["two"] is not None else _n(g["n"]),
                "weekdays": [_weekday(g["weekday"])]}),
)
_SHUTDOWN = re.compile(r"\s*,?\s*(?:at|on|in)\s+(?:the\s+|a\s+|an\s+)?(?:next\s+|planned\s+|first\s+)*(?:shutdowns?|outages?|"
                       r"turnarounds?)$")
_FIRST = re.compile(r"[\s,(]*(?:which\s?ever|what\s?ever)\s+(?:comes\s+|is\s+|occurs\s+|falls\s+)?(?:first|sooner|earlier|"
                    r"soonest|earliest)(?:\s+(?:comes|occurs))?[\s)]*$")
_OR = re.compile(r"\s+or\s+(?:every\s+)?|\s*[/;|]\s*|\s+\+\s+|,\s+")
_AMOUNT = re.compile(r"(?:(?:every|each|per|once(?:\s+(?:a|every|per))?)\s+)?(?P<n>[\d][\d.,]*|[a-z]+)?[\s-]*(?P<unit>[a-z][a-z ]*)?$")


@dataclass(frozen=True)
class Often:
    """A task's timing: its limits (one, or two whichever comes first) and a rule, if it's one."""

    limits: tuple[tuple[float, str], ...]
    rule: dict | None = None

    @property
    def args(self) -> dict:
        """What :meth:`Maintenance.create_task` takes."""
        (every, unit), *rest = self.limits
        out = {"interval": every, "unit": unit, "rule": self.rule}
        return out | ({"also_interval": rest[0][0], "also_unit": rest[0][1]} if rest else {})

    @property
    def by_calendar(self) -> bool:
        return all(_is_calendar(unit) for _, unit in self.limits)


def _n(text: str | None) -> int:
    if text in (None, ""):
        return 1
    if text.isdigit():
        return int(text)
    if text in _COUNT:
        return _COUNT[text]
    raise ValueError("no such number")


def _weekday(text: str) -> str:
    return next(d for d in how_often.WEEKDAYS if d.lower().startswith(text.rstrip("s")[:3]))


def _day_of(text: str) -> int:
    return 31 if text.startswith("last") else int(text)  # a day past a short month's end is its last


def unit_of(text: str) -> str | None:
    """The app's word for a unit, or None when it isn't one we know."""
    word = _USE.sub("", " ".join(str(text or "").lower().replace(".", " ").replace("(s)", "s").split()))
    named = norm_unit(word)
    return _UNIT.get(word) or (named if named in USAGE_UNITS or named == "landings" else None)


def read(text: str, unit: str, number: Callable[[str], float | None]) -> Often:
    """``text``, with ``unit`` from a column of its own when there is one. ``number`` reads a number
    as the sheet writes them. ValueError, in words that follow the row and column."""
    said = " ".join(str(text or "").split())
    low = said.lower().rstrip(".").replace("\u2013", "-")
    if not low:
        raise ValueError("It doesn't say how often.")
    own = unit_of(unit) if unit else None
    if unit and own is None:
        raise ValueError(f"'{unit}' isn't a unit we know: use days, weeks, months, years, hours, cycles, starts or km.")
    found = _rule(low)
    if found is not None:
        return found
    shutdown = _SHUTDOWN.search(low)
    parts = [p for p in _OR.split(_FIRST.sub("", low[:shutdown.start()] if shutdown else low)) if p]
    if len(parts) > 2:
        raise ValueError(f"'{said}' has {len(parts)} limits, and a task has at most two (500 h or 6 months).")
    limits = [_limit(p, said, own if len(parts) == 1 else None, number) for p in parts]
    if own and len(parts) == 1 and limits[0][1] != own:
        raise ValueError(f"'{said}' is in {limits[0][1]}, and the unit's column says {own}. Make them agree.")
    if len(limits) == 2 and limits[0][1] == limits[1][1]:
        raise ValueError(f"'{said}' has two limits in {limits[0][1]}: keep the shorter.")
    rule = None
    if shutdown:
        every, per = limits[0]
        if len(limits) > 1 or not _is_calendar(per) or every != int(every):
            raise ValueError(f"'{said}': work at a shutdown goes by whole days, weeks, months or years.")
        rule = how_often.check_rule({"kind": "shutdowns", "every": int(every), "unit": per})
    return Often(tuple(limits), rule)


def _rule(low: str) -> Often | None:
    text = low.replace("-", " ").replace(",", " ")
    text = " ".join(text.split())
    for pattern, build in _RULES:
        found = pattern.fullmatch(text)
        if not found:
            continue
        got = found.groupdict()
        try:
            rule = how_often.check_rule(build({k: got.get(k) for k in ("n", "nth", "weekday", "day", "month", "two")}))
        except ValueError:
            return None  # a word that isn't a number, or a day no month has: said as not understood
        return Often((how_often.interval_of(rule),), rule)
    return None


def _limit(text: str, said: str, unit: str | None, number: Callable[[str], float | None]) -> tuple[float, str]:
    word = " ".join(text.replace("-", " ").split())
    if word in _TWICE:
        raise ValueError(f"'{said}' can mean two things (twice as often, or half as often): write it as a number and "
                         "a unit, such as 2 months.")
    if word.removeprefix("every ") in _WORDS and word not in ("a", "m"):
        return _WORDS[word.removeprefix("every ")]
    found = _AMOUNT.fullmatch(text)
    if found:
        amount, per = found["n"], found["unit"]
        if amount and not amount[0].isdigit() and amount not in _COUNT:
            amount, per = None, " ".join(x for x in (amount, per) if x)  # "every week": the word is the unit
        per = unit_of(per) if per else unit
        if per:
            every = float(_COUNT[amount]) if amount in _COUNT else number(amount) if amount else 1.0
            if not every or every < 0:
                raise ValueError(f"'{said}' isn't how often something is done: it's more than 0.")
            return every, per
        if amount and not found["unit"]:
            months = "1 month" if amount == "1" else f"{amount} months"
            raise ValueError(f"'{said}' has no unit: write {months} or {amount} h, or map the column that has it.")
    raise ValueError(f"'{said}' isn't an interval we can read. Write a number and a unit (3 months, 500 h or 6 months), or a "
                     "rule such as first Monday of every month, 15th of every month, or 1 March every year.")
