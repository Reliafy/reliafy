"""Reading a cell: dates and numbers in the ways other systems write them, and paths.

Dates are local: the day written is the day in the workspace, and a time that carries its
own offset (``2021-04-03T23:30:00Z``) is the day it was in the workspace's time zone. A
date that can be read two ways (03/04/2021) is never guessed: the mapping says which comes
first, or another date in the same sheet does (25/04/2021 can only be day first).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone, tzinfo

from backend.maintenance.core.errors import Invalid
from backend.services import time_zones
from backend.services.excel import serial_day

#: How a sheet's dates are written: which part comes first.
DATE_ORDERS = ("auto", "day_first", "month_first", "year_first")
_EXAMPLE = {"day_first": "day first (31/12/2026)", "month_first": "month first (12/31/2026)",
            "year_first": "year first (2026-12-31)"}
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")
_NONE = {"", "-", "--", "n/a", "na", "null", "none", "nil"}
_ZEROS = re.compile(r"(?=.*0)[0\s./:T-]{8,}$")
EARLIEST, LATEST = 1900, 2199

_TIME = (r"(?:[T\s,]+(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<s>\d{2})(?:[.,]\d+)?)?\s*(?P<ap>[ap]\.?m\.?)?"
         r"\s*(?P<z>Z|UTC|GMT|[+-]\d{2}:?\d{2})?)?\s*$")
_YMD = re.compile(r"(?P<y>\d{4})([-/.])(?P<m>\d{1,2})\2(?P<d>\d{1,2})" + _TIME, re.I)
_COMPACT = re.compile(r"(?P<y>\d{4})(?P<m>\d{2})(?P<d>\d{2})$")
_PARTS = re.compile(r"(?P<a>\d{1,2})(?P<sep>[-/. ])(?P<b>\d{1,2})(?P=sep)(?P<c>\d{4}|\d{2})" + _TIME, re.I)
_DAY_NAME = r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
_D_MON_Y = re.compile(_DAY_NAME + r"(?P<d>\d{1,2})(?:st|nd|rd|th)?[-\s./]*(?P<mon>[a-z]{3,9})\.?[-\s,./]*"
                      r"(?P<y>\d{4}|\d{2})" + _TIME, re.I)
_MON_D_Y = re.compile(_DAY_NAME + r"(?P<mon>[a-z]{3,9})\.?[-\s]+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<y>\d{4})"
                      + _TIME, re.I)
_Y_M = re.compile(r"(?P<y>\d{4})[-/](?P<m>\d{1,2})$")
_M_Y = re.compile(r"(?P<m>\d{1,2})[-/.](?P<y>\d{4})$")
_MON_Y = re.compile(r"(?P<mon>[a-z]{3,9})\.?[-\s/,]+(?P<y>\d{4})$", re.I)


def date_order(value) -> str:
    """How dates are written, from a request: day_first, month_first, year_first, auto, or
    a pattern in the usual letters (DD/MM/YYYY, mm-dd-yy, %d.%m.%Y)."""
    text = str(value or "").strip()
    if not text:
        return "auto"
    known = text.lower().replace(" ", "_").replace("-", "_")
    if known in DATE_ORDERS:
        return known
    letters = [c for c in text.lower() if c in "dmy"]
    seen = "".join(dict.fromkeys(letters))
    found = {"dmy": "day_first", "mdy": "month_first", "ymd": "year_first"}.get(seen)
    if found is None:
        raise Invalid(f"The date format is day_first, month_first, year_first or auto, or a pattern like DD/MM/YYYY; "
                      f"got '{text}'.")
    return found


def _month(name: str) -> int | None:
    key = name.lower()[:3]
    if key not in _MONTHS:
        return None
    n = _MONTHS.index(key) + 1
    full = _MONTH_NAMES[n - 1].lower()
    return n if full.startswith(name.lower()) or name.lower() == "sept" else None


class Dates:
    """Reads one sheet's dates. ``order``: one of DATE_ORDERS; with auto, :meth:`settle`
    looks through the sheet for a date that can only be read one way."""

    def __init__(self, order: str = "auto", tz: tzinfo | None = None, today: str | None = None):
        self.order = self.asked = order
        self.tz = tz
        self.today = today or date.today().isoformat()
        self.settled_by: str | None = None  # the date that said which way round
        self.mixed: tuple[str, str] | None = None

    def settle(self, cells: Iterable[str]) -> None:
        """With auto: read them all day first (or month first) when some can only be that way
        round and none only the other."""
        if self.order != "auto":
            return
        day = month = None
        for text in cells:
            m = _PARTS.match(str(text or "").strip())
            if m is None or m["sep"] == ".":
                continue
            a, b = int(m["a"]), int(m["b"])
            if a > 12 >= b >= 1 and a <= 31:
                day = day or str(text).strip()
            elif b > 12 >= a >= 1 and b <= 31:
                month = month or str(text).strip()
        if day and month:
            self.mixed = (day, month)
        elif day or month:
            self.order, self.settled_by = ("day_first", day) if day else ("month_first", month)

    def two_ways(self, text: str) -> bool:
        """Whether a cell is a date that could be two."""
        m = _PARTS.match(text)
        if m is None or m["sep"] == "." or self.order != "auto":
            return False
        a, b = int(m["a"]), int(m["b"])
        return a != b and 1 <= a <= 12 and 1 <= b <= 12

    def describe(self) -> str:
        """How they were read, for the preview ('' when nothing needed saying)."""
        if self.settled_by:
            return f"Dates are read {_EXAMPLE[self.order]}: {self.settled_by} can only be read that way."
        return f"Dates are read {_EXAMPLE[self.order]}." if self.order != "auto" else ""

    def read(self, value) -> tuple[str, str] | None:
        """(ISO day, precision) or None for a blank. precision: exact, or month or year when
        that's all the cell says (the day is then the first of it). ValueError, in words that
        follow the row and column, when it isn't a date or could be two."""
        text = " ".join(str(value or "").split())
        if text.lower() in _NONE or _ZEROS.match(text):
            return None  # blank, or 00.00.0000 as some systems write it
        serial = serial_day(text)
        if serial:  # an Excel date stored as its number
            return serial, "exact"
        for pattern in (_YMD, _COMPACT):
            m = pattern.match(text)
            if m:
                return self._day(text, m, int(m["y"]), int(m["m"]), int(m["d"]))
        m = _PARTS.match(text)
        if m:
            return self._parts(text, m)
        for pattern in (_D_MON_Y, _MON_D_Y):
            m = pattern.match(text)
            month = _month(m["mon"]) if m else None
            if m and month:
                return self._day(text, m, self._year(m["y"]), month, int(m["d"]))
        for pattern in (_Y_M, _M_Y, _MON_Y):
            m = pattern.match(text)
            if m:
                month = _month(m["mon"]) if pattern is _MON_Y else int(m["m"])
                if month and 1 <= month <= 12 and EARLIEST <= int(m["y"]) <= LATEST:
                    return f"{int(m['y']):04d}-{month:02d}-01", "month"
        if re.fullmatch(r"\d{4}", text) and EARLIEST <= int(text) <= LATEST:
            return f"{text}-01-01", "year"
        raise ValueError(f"'{_shown(text)}' isn't a date (2026-12-31 always reads as one).")

    def _year(self, text: str) -> int:
        """A two-digit year is the latest that isn't after next year: 21 is 2021, 98 is 1998."""
        y = int(text)
        if len(text) == 4:
            return y
        century = int(self.today[:2]) * 100
        return century + y if century + y <= int(self.today[:4]) + 1 else century - 100 + y

    def _parts(self, text: str, m: re.Match) -> tuple[str, str] | None:
        a, b, c = int(m["a"]), int(m["b"]), m["c"]
        order = self.order
        if order == "year_first" and len(c) == 2:
            return self._day(text, m, self._year(m["a"]), b, int(c))
        if order in ("auto", "year_first"):
            if m["sep"] == "." or a == b or (a > 12 >= b):
                order = "day_first"  # 03.04.2021 is written day first wherever dots are used
            elif b > 12 >= a:
                order = "month_first"
            else:
                raise ValueError(self._two_ways(text, a, b, self._year(c)))
        day, month = (a, b) if order == "day_first" else (b, a)
        if not 1 <= month <= 12 and 1 <= day <= 12:
            raise ValueError(f"'{_shown(text)}' isn't a date read {_EXAMPLE[order]}. If the sheet writes them the "
                             "other way round, change the date format in the mapping.")
        return self._day(text, m, self._year(c), month, day)

    def _two_ways(self, text: str, a: int, b: int, year: int) -> str:
        if not (1 <= a <= 12 and 1 <= b <= 12):
            return f"'{_shown(text)}' isn't a date (2026-12-31 always reads as one)."
        both = f" (the sheet has dates both ways round: {self.mixed[0]} and {self.mixed[1]})" if self.mixed else ""
        return (f"'{_shown(text)}' could be {a} {_MONTH_NAMES[b - 1]} or {b} {_MONTH_NAMES[a - 1]} {year}{both}. "
                "Say in the mapping whether the day or the month comes first.")

    def _day(self, text: str, m: re.Match, year: int, month: int, day: int) -> tuple[str, str] | None:
        if year == 9999:
            return None  # "no end", as some systems write it
        try:
            found = date(year, month, day)
        except ValueError:
            raise ValueError(f"'{_shown(text)}' isn't a date: there's no such day.") from None
        if not EARLIEST <= year <= LATEST:
            raise ValueError(f"'{_shown(text)}' is outside the years kept ({EARLIEST} to {LATEST}).")
        zone = m.groupdict().get("z")
        if zone:
            hour = int(m["h"]) % 12 + (12 if m["ap"].lower().startswith("p") else 0) if m["ap"] else int(m["h"])
            if hour > 23 or int(m["mi"]) > 59:
                raise ValueError(f"'{_shown(text)}' isn't a time of day.")
            offset = timezone.utc if zone.isalpha() else timezone(
                (1 if zone[0] == "+" else -1) * timedelta(hours=int(zone[1:3]), minutes=int(zone[-2:])))
            moment = datetime(year, month, day, hour, int(m["mi"]), tzinfo=offset)
            return time_zones.day_of(moment, self.tz), "exact"
        return found.isoformat(), "exact"


_NUMBER = re.compile(r"[-+]?\d[\d.,' ]*$")
_AROUND = re.compile(r"^(?:[A-Za-z]{3}\s*|[$\u20ac\u00a3\u00a5]\s*)|(?:\s*[A-Za-z]{1,6}\.?|\s*[$\u20ac\u00a3\u00a5])$")


class Numbers:
    """Reads one sheet's numbers. ``12,5`` and ``1.234,50`` are written where the comma is the
    decimal mark, ``1,234.50`` where the point is: :meth:`settle` looks through the sheet for one
    that says which, for those that don't (``1.234``)."""

    def __init__(self) -> None:
        self.comma = False  # the comma is the decimal mark

    def settle(self, cells: Iterable[str]) -> None:
        comma = point = False
        for text in cells:
            text = str(text or "").strip()
            c, d = text.rfind(","), text.rfind(".")
            if c >= 0 and d >= 0:
                comma, point = comma or c > d, point or d > c
            elif c >= 0 and text.count(",") == 1 and len(text) - c - 1 != 3:
                comma = True
            elif d >= 0 and text.count(".") == 1 and len(text) - d - 1 != 3:
                point = True
        self.comma = comma and not point

    def read(self, value) -> float | None:
        """The number, or None for a blank. A currency or a unit beside it is left out (AUD
        1,200.00; 3.5 h). ValueError, in words that follow the row and column, otherwise."""
        text = " ".join(str(value or "").replace("\u00a0", " ").split())
        if text.lower() in _NONE:
            return None
        bare = _AROUND.sub("", text, count=2).strip()
        trailing_minus = bare.endswith("-")  # as some systems write a credit: 12.50-
        bare = bare.rstrip("-").strip()
        if not _NUMBER.match(bare):
            raise ValueError(f"'{_shown(text)}' isn't a number.")
        bare = bare.replace("'", "").replace(" ", "")
        c, d = bare.rfind(","), bare.rfind(".")
        comma = c > d if c >= 0 and d >= 0 else self.comma or (
            c >= 0 and bare.count(",") == 1 and len(bare) - c - 1 != 3)
        bare = bare.replace(".", "").replace(",", ".") if comma else bare.replace(",", "")
        try:
            found = float(bare)
        except ValueError:
            raise ValueError(f"'{_shown(text)}' isn't a number.") from None
        return -found if trailing_minus else found


def _shown(text: str) -> str:
    return text if len(text) <= 60 else text[:57] + "..."


def squash(text) -> str:
    """Spaces as a person means them: none at the ends, one between words."""
    return " ".join(str(text or "").split())


def fold(text) -> str:
    """How two cells are compared: case and spacing aside."""
    return squash(text).casefold()


def split_path(value) -> list[str]:
    """A path's levels, as the asset tree's own sheet writes them (hierarchy.py): ``>`` (or
    ``›``) separates them; ``/`` or ``\\`` only in a path with neither."""
    from backend.maintenance.hierarchy import split_path as split

    return split(value)
