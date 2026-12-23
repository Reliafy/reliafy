"""What's wrong with a sheet, said so that whoever keeps it can put it right: the row, the
column, what the cell holds and what to do. The same thing wrong on many rows is said once,
with its rows.
"""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid

MAX_LISTED = 200  # different problems kept (the count goes on)
SHOWN_ROWS = 5  # row numbers named before "and 20 more"
IN_MESSAGE = 10  # problems in the message itself; the rest are in ``problems``
MESSAGE_CHARS = 1500  # and what they may come to (a refusal's text has a limit: backend/errors.py)


def rows_text(rows: list[int]) -> str:
    """"Row 4", "Rows 3, 9 and 14", "Rows 3, 9, 14, 15, 21 and 20 more"."""
    if len(rows) == 1:
        return f"Row {rows[0]}"
    if len(rows) <= SHOWN_ROWS:
        return f"Rows {', '.join(str(r) for r in rows[:-1])} and {rows[-1]}"
    return f"Rows {', '.join(str(r) for r in rows[:SHOWN_ROWS])} and {len(rows) - SHOWN_ROWS:,} more"


class Said:
    """Lines about rows, each said once with the rows it's about, in the order met."""

    def __init__(self):
        self._groups: dict[tuple[str, str], list[int]] = {}
        self.count = 0
        self.rows: set[int] = set()  # every row something was said about

    def add(self, row: int | None, column: str, text: str, about: tuple[int, ...] = ()) -> None:
        """``about``: the rows, for a line with no ``row`` of its own because it names them."""
        self.count += 1
        self.rows.update(about if row is None else (row,))
        key = (column, text)
        if key not in self._groups and len(self._groups) >= MAX_LISTED:
            return
        self._groups.setdefault(key, []).extend([] if row is None else [row])

    def add_all(self, other: "Said") -> None:
        """Another's lines too, all in the order of the rows they're about."""
        for (column, text), rows in other._groups.items():
            self._groups.setdefault((column, text), []).extend(rows)
        self.count += other.count
        self.rows |= other.rows
        self._groups = dict(sorted(self._groups.items(), key=lambda g: min(g[1], default=0)))

    def __bool__(self) -> bool:
        return bool(self.count)

    def listed(self) -> list[dict]:
        return [{"rows": sorted(set(rows)), "column": column, "text": text}
                for (column, text), rows in self._groups.items()]

    def lines(self) -> list[str]:
        out = []
        for g in self.listed():
            where = [*([rows_text(g["rows"])] if g["rows"] else []), *([g["column"]] if g["column"] else [])]
            out.append(f"{', '.join(where)}: {g['text']}" if where else g["text"])
        return out


class ImportProblems(Invalid):
    """A sheet that can't go in as it is (HTTP 422). The message says the first few;
    ``problems`` lists them ({rows, column, text}), ``count`` is how many there are and
    ``refused`` how many rows they're about."""

    def __init__(self, said: Said):
        shown: list[str] = []
        listed = 0
        for line, group in list(zip(said.lines(), said.listed()))[:IN_MESSAGE]:
            if shown and sum(len(x) for x in shown) + len(line) > MESSAGE_CHARS:
                break
            shown.append(line[:MESSAGE_CHARS])
            listed += max(1, len(group["rows"]))
        more = said.count - listed
        self.said = said
        super().__init__(" ".join(shown) + (f" And {more:,} more like these or others." if more > 0 else ""))
        self.problems = said.listed()
        self.count = said.count
        self.refused = len(said.rows)


def refuse(said: Said) -> None:
    """Raise when anything was said."""
    if said:
        raise ImportProblems(said)
