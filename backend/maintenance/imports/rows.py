"""Reading a sheet's rows, a cell at a time: what each field says, with everything wrong noted by
row and column rather than stopping at the first.
"""

from __future__ import annotations

from collections.abc import Iterator

from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _text
from backend.maintenance.core.limits import LONG_TEXT, MAX_AMOUNT, SHORT_TEXT
from backend.maintenance.imports.cells import Dates, Numbers
from backend.maintenance.imports.problems import Said
from backend.maintenance.imports.profiles import Mapping


class Row:
    """One row, as read through the mapping."""

    def __init__(self, sheet: "Sheet", n: int, cells: dict):
        self.sheet, self.n = sheet, n
        self._cells = cells
        self._before = sheet.said.count

    @property
    def ok(self) -> bool:
        """Nothing wrong with it so far."""
        return self.sheet.said.count == self._before

    def bad(self, name: str, text: str) -> None:
        """Something wrong in a field (``name``), or with the row as a whole ("")."""
        self.sheet.said.add(self.n, self.sheet.mapping.heading(name) if name else "", text)

    def raw(self, name: str) -> str:
        return self.sheet.mapping.raw(self._cells, name)

    def text(self, name: str, what: str, max_len: int = SHORT_TEXT) -> str:
        try:
            return _text(self.raw(name), what, max_len=max_len)
        except Invalid as err:
            self.bad(name, str(err))
            return ""

    def long(self, name: str, what: str) -> str:
        return self.text(name, what, LONG_TEXT)

    def when(self, name: str, past: bool = True) -> tuple[str, str] | None:
        """A date and how well it's known (exact, month, year); None for a blank. ``past``: not
        one to come."""
        try:
            found = self.sheet.dates.read(self.raw(name))
            if found and past and found[0] > self.sheet.latest:
                raise ValueError(f"{found[0]} is in the future.")
            return found
        except ValueError as err:
            self.bad(name, str(err))
            return None

    def day(self, name: str, past: bool = True) -> str:
        """A date known to the day ('' for a blank)."""
        found = self.when(name, past)
        if found and found[1] != "exact":
            self.bad(name, f"'{self.raw(name)}' is only a {found[1]}: give the day.")
        return found[0] if found else ""

    def number(self, name: str, what: str) -> float | None:
        """A number, 0 or more (None for a blank)."""
        try:
            found = self.sheet.numbers.read(self.raw(name))
            if found is not None and not 0 <= found <= MAX_AMOUNT:
                raise ValueError(f"The {what} can't be {'negative' if found < 0 else 'that large'}.")
            return found
        except ValueError as err:
            self.bad(name, str(err))
            return None

    def choice(self, name: str) -> str | None:
        try:
            return self.sheet.mapping.choice(name, self.raw(name))
        except ValueError as err:
            self.bad(name, str(err))
            return None


class Sheet:
    """A sheet's rows through its mapping: ``said`` collects what's wrong, ``notes`` what's worth
    knowing. ``latest``: the latest day something can have happened."""

    def __init__(self, rows: list[dict], numbers: list[int], mapping: Mapping, dates: Dates, notes: Said, latest: str):
        self.mapping, self.dates, self.notes, self.latest = mapping, dates, notes, latest
        self.said = Said()
        self.numbers = Numbers()
        self._rows, self._at = rows, numbers
        dates.settle(row.get(h) or "" for h in mapping.dates() for row in rows)
        self.numbers.settle(row.get(h) or "" for h in mapping.of_type("number") for row in rows)

    def __iter__(self) -> Iterator[Row]:
        for n, cells in zip(self._at, self._rows):
            yield Row(self, n, cells)

    def has(self, name: str) -> bool:
        """Whether a column feeds the field."""
        return name in self.mapping.columns
