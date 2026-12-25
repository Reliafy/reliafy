"""What a kind of sheet is made of (kinds.py lists them): its fields, the headings they go by in
a sheet made elsewhere, and for a field that takes a choice (did it fail?), the words that mean
each one.

``aliases`` are taken without asking: a sheet with those headings needs no mapping.
``hints`` are only suggested, for someone to confirm: the names other systems use, which
don't always mean the same thing ("ID", "Reason").
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from backend.maintenance.core.errors import Invalid


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    help: str
    type: str = "text"  # text, date, choice, number
    aliases: tuple[str, ...] = ()
    hints: tuple[str, ...] = ()
    #: A choice's answers and the words that mean each, as sheets write them.
    words: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: What a blank cell means, for a choice (None: nothing said).
    blank: str | None = None
    #: How each answer reads on screen.
    answers: dict[str, str] = field(default_factory=dict)
    #: The heading it's listed under on screen, for a kind with many.
    group: str = ""
    #: The field a likely column goes to instead, when it holds words (not codes) and that field has none.
    words_to: str | None = None


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    row: str  # what one row is
    fields: tuple[Field, ...]
    #: Of these fields, at least one must have a column.
    needs: tuple[str, ...]
    needs_text: str
    #: And every one of these.
    also_needs: tuple[str, ...] = ()
    #: And of these, at least one.
    one_of: tuple[str, ...] = ()
    #: What the report counts, in the order it's said: (its key, one, many).
    counts: tuple[tuple[str, str, str], ...] = ()
    #: What the sheet came to, for a kind that says it its own way: said(report, done). What ``counts`` adds follows.
    said: Callable[[dict, bool], str] | None = None

    def field(self, name: str) -> Field:
        found = next((f for f in self.fields if f.name == name), None)
        if found is None:
            raise Invalid(f"A {self.label.lower()} sheet has no field '{name}'. Its fields: "
                          f"{', '.join(f.name for f in self.fields)}.")
        return found

    def view(self) -> dict:
        return {"kind": self.name, "label": self.label, "row": self.row, "needs": list(self.needs),
                "also_needs": list(self.also_needs), "one_of": list(self.one_of),
                "fields": [{"name": f.name, "label": f.label, "help": f.help, "type": f.type,
                            **({"group": f.group} if f.group else {}),
                            **({"answers": dict(f.answers)} if f.words else {})} for f in self.fields]}

    def summary(self, report: dict, done: bool) -> str:
        """What a sheet came to: "3 new rows, 409 already here. Adds 1 position and 3 items."""
        said = self.said(report, done) if self.said else \
            f"{_n(report['new'], 'new row', 'new rows')}, {report['already_there']:,} already here."
        made = [_n(report[key], one, many) for key, one, many in self.counts if report.get(key)]
        if made:
            said += f" {'Added' if done else 'Adds'} {_and(made)}."
        return said


def _n(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def norm(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _claim(kind: Kind, header: list[str], taken: dict[str, str], names) -> None:
    """Give each field without a column the first heading among ``names(field)`` that no
    other field has."""
    normed: dict[str, str] = {}
    for h in header:
        normed.setdefault(norm(h), h)
    used = set(taken.values())
    for f in kind.fields:
        if f.name in taken:
            continue
        for name in names(f):
            heading = normed.get(norm(name))
            if heading is not None and heading not in used:
                taken[f.name] = heading
                used.add(heading)
                break


def named_columns(kind: Kind, header: list[str]) -> dict[str, str]:
    """The fields whose column goes by a name taken without asking: the field's own
    (``position_id``, as a script sends it), or one of its usual ones."""
    out = {f.name: f.name for f in kind.fields if f.name in header}
    _claim(kind, header, out, lambda f: f.aliases)
    return out


def suggest_columns(kind: Kind, header: list[str], coded: Callable[[str], bool] = lambda heading: False) -> dict[str, str]:
    """:func:`named_columns`, and then the likely ones among the rest: for someone to confirm.
    ``coded(heading)``: whether a column holds codes, not words. One that does (``Equipment``, with
    10004711 in it) is an ID and not a name, when another column has the name. The other way round, one
    that holds words may name another field's (``words_to``): a plan's ``Equipment`` of ``Feed pump``
    is where the task is done, not the item it goes with."""
    out = named_columns(kind, header)
    there = {norm(h) for h in header}
    for f in kind.fields:
        code = next((g for g in kind.fields if g.name not in out and f.name in out
                     and norm(out[f.name]) in map(norm, g.hints)), None)
        if code and there & set(map(norm, f.hints)) and coded(out[f.name]):
            out[code.name] = out.pop(f.name)
    _claim(kind, header, out, lambda f: f.hints)
    for f in kind.fields:
        to, likely = f.words_to, out.get(f.name)
        if to and to not in out and likely and norm(likely) in map(norm, f.hints) and not coded(likely):
            out[to] = out.pop(f.name)
    return out
