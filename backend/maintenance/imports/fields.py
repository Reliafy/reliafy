"""What each kind of sheet can hold: its fields, the headings they go by in a sheet made
elsewhere, and for a field that takes a choice (did it fail?), the words that mean each one.

``aliases`` are taken without asking: a sheet with those headings needs no mapping.
``hints`` are only suggested, for someone to confirm: the names other systems use, which
don't always mean the same thing ("ID", "Reason").
"""

from __future__ import annotations

import re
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


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    row: str  # what one row is
    fields: tuple[Field, ...]
    #: Of these fields, at least one must have a column.
    needs: tuple[str, ...]
    needs_text: str
    #: What the report counts, in the order it's said: (its key, one, many).
    counts: tuple[tuple[str, str, str], ...] = ()

    def field(self, name: str) -> Field:
        found = next((f for f in self.fields if f.name == name), None)
        if found is None:
            raise Invalid(f"A {self.label.lower()} sheet has no field '{name}'. Its fields: "
                          f"{', '.join(f.name for f in self.fields)}.")
        return found

    def view(self) -> dict:
        return {"kind": self.name, "label": self.label, "row": self.row, "needs": list(self.needs),
                "fields": [{"name": f.name, "label": f.label, "help": f.help, "type": f.type,
                            **({"answers": dict(f.answers)} if f.words else {})} for f in self.fields]}

    def summary(self, report: dict, done: bool) -> str:
        """What a sheet came to: "3 new rows, 409 already here. Adds 1 position and 3 items."""
        said = f"{_n(report['new'], 'new row', 'new rows')}, {report['already_there']:,} already here."
        made = [_n(report[key], one, many) for key, one, many in self.counts if report.get(key)]
        if made:
            said += f" {'Added' if done else 'Adds'} {_and(made)}."
        return said


def _n(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


POSITION_ID = Field(
    "position_id", "Position ID", "The position's own id in the other system (its functional location code). Kept "
    "on the position, and how a later import finds it again.",
    aliases=("position external id", "external position id"),
    hints=("functional location id", "floc id", "position id", "location id", "functional location code", "floc code",
           "location code"))

HISTORY = Kind(
    "history", "History", "one item fitted at one position, from the day it went in to the day it came out", (
        Field("position", "Position", "Where it was fitted, as a path from the top: Plant 1 > Unit 2 > Feed pump. "
              "Levels that don't exist are made.",
              aliases=("position", "position path", "path", "functional location", "floc", "asset",
                       "equipment position"),
              hints=("functional loc", "functional location description", "location description", "location path",
                     "technical object", "installed at", "location", "hierarchy")),
        POSITION_ID,
        Field("class", "Position class", "What kind of position it is, to compare like with like (Centrifugal pump).",
              aliases=("class", "position class", "type", "equipment class"),
              hints=("object type", "equipment type", "equipment category", "asset type", "classification")),
        Field("item", "Item", "What was fitted: its name or description.",
              aliases=("item", "equipment", "component", "unit", "item name"),
              hints=("equipment description", "asset description", "description of technical object",
                     "item description", "description", "asset name")),
        Field("external_id", "Item ID", "The item's own id in the other system (its equipment or asset number). Kept "
              "on the item, and how a later import finds it again.",
              aliases=("external id", "item external id", "external item id"),
              hints=("equipment number", "equipment no", "equipment id", "asset number", "assetnum", "asset no",
                     "asset id", "item id", "id")),
        Field("serial", "Serial number", "The item's serial number.",
              aliases=("serial", "serial number", "serial no", "sn"),
              hints=("serialnum", "manufacturer serial number", "manufacturers serial number", "manufserialno",
                     "serial nr")),
        Field("manufacturer", "Manufacturer", "Who made it.", aliases=("manufacturer", "make", "brand", "oem"),
              hints=("manufacturer of asset", "vendor", "mfr")),
        Field("model", "Model", "Its model.", aliases=("model", "model number"),
              hints=("model no", "model type", "manufacturer model number")),
        Field("part_number", "Part number", "The item's part number.",
              aliases=("part number", "part no", "part", "pn"),
              hints=("material", "material number", "itemnum", "stock code", "manufacturer part number")),
        Field("fitted", "Fitted", "The day it went in (a month or a year if that's all that's known).", "date",
              aliases=("fitted", "installed", "install date", "fitted on", "in service", "start"),
              hints=("installation date", "installdate", "date installed", "start up date", "start date", "valid from",
                     "commissioned", "commissioning date", "in service date")),
        Field("removed", "Removed", "The day it came out. Blank: it's still fitted.", "date",
              aliases=("removed", "removal date", "removed on", "out of service", "end"),
              hints=("date removed", "dismantled", "dismantling date", "valid to", "end date", "date out",
                     "out of service date", "removed date")),
        Field("failed", "Failed", "Whether it came out because it failed. A column of codes works too: say which "
              "codes mean it failed.", "choice",
              aliases=("failed", "failure", "failed?", "removed because it failed", "reason"),
              hints=("reason for removal", "removal reason", "reason code", "failure code", "failurecode", "damage code",
                     "problem code", "problemcode", "activity code", "activity type", "breakdown", "movement type",
                     "status"),
              words={"yes": ("yes", "y", "true", "1", "failed", "failure", "fail"),
                     "no": ("no", "n", "false", "0", "planned", "preventive", "pm", "upgrade")}, blank="no",
              answers={"yes": "It failed", "no": "It didn't fail"}),
        Field("failure_mode", "Failure mode", "How it failed. Added to the position's failure modes.",
              aliases=("failure mode", "mode", "cause", "failure cause"),
              hints=("damage", "damage text", "damage description", "failure description", "problem", "cause text",
                     "cause code", "failure code description")),
    ), needs=("position", "position_id"),
    needs_text="There's no position column (a path like 'House > Pool > Pump').",
    counts=(("positions_created", "position", "positions"), ("items_created", "item", "items"),
            ("fitments", "fitment", "fitments"), ("failures", "failure", "failures"),
            ("ids_added", "ID to what was here", "IDs to what was here")))

KINDS: dict[str, Kind] = {k.name: k for k in (HISTORY,)}


def kind_of(name) -> Kind:
    found = KINDS.get(str(name or "history"))
    if found is None:
        raise Invalid(f"The sheet is one of {', '.join(KINDS)}; got '{name}'.")
    return found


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
    """The fields whose column goes by a name taken without asking."""
    out: dict[str, str] = {}
    _claim(kind, header, out, lambda f: f.aliases)
    return out


def suggest_columns(kind: Kind, header: list[str]) -> dict[str, str]:
    """:func:`named_columns`, and then the likely ones among the rest: for someone to confirm."""
    out = named_columns(kind, header)
    _claim(kind, header, out, lambda f: f.hints)
    return out
