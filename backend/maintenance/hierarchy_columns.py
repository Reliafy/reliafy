"""The asset tree's spreadsheet: its columns, the other names they go by in a sheet made
elsewhere, and which heading of a file feeds which column (hierarchy.py reads the rows)."""

from __future__ import annotations

import re

# The Hierarchy sheet's columns, in order: (field, heading, what it is).
COLUMNS = [
    ("id", "ID", "Reliafy's id for the position. Leave it as exported: it's how a row finds its position again "
                 "when a name or path changes. Blank for a new position (or your own codes: an ID only needs to "
                 "be unique in the file, for Parent ID)."),
    ("parent_id", "Parent ID", "The ID of the position it sits inside. Used only when Path is blank; written for "
                               "reference and for sheets from systems that list a parent rather than a path."),
    ("path", "Path", "Where it sits: every level from the top, separated by ' > ' (Plant 1 > Unit 2 > Feed pump A). "
                     "Change it to move a position. Its parent must be in the file or already in Reliafy."),
    ("name", "Name", "The position's name. Blank: the last part of the Path. Change it to rename (keep the Path "
                     "as it was, or change both)."),
    ("tag", "Tag", "Its tag or functional location code (P-101)."),
    ("position_class", "Position class", "What kind of position it is, to compare like with like "
                                         "(Centrifugal pump)."),
    ("description", "Description", "A short line on what it is."),
    ("location", "Location", "Where it physically is, as a path (Site A > Pump house), when set on the position "
                             "itself; positions inside it are there too. Made if it doesn't exist."),
    ("item_id", "Item ID", "Reliafy's id for the item fitted there now (as exported)."),
    ("item", "Fitted item", "The item fitted there now (its name)."),
    ("serial", "Item serial", "The item's serial number."),
    ("part_number", "Item part number", "The item's part number."),
    ("manufacturer", "Item manufacturer", "Who made it."),
    ("model", "Item model", "Its model."),
    ("item_class", "Item class", "The item's class, as a path in the class taxonomy (Rotating > Pump). Made if "
                                 "it doesn't exist."),
    ("installed_on", "Installed on", "When the item went in: a date (2024-03-15), or a month (2024-03) or year "
                                     "(2024) when that's all that's known, or unknown when nobody knows (its age is then counted "
                                     "from the import, the least it can be, and results say so). Required "
                                     "for a newly fitted item, unless its Reading says what it has run since it was "
                                     "fitted: left blank then, the reading is its age."),
    ("counter", "Counter", "Optional: what the position's counter counts, its unit (hours, cycles, km, starts). "
                           "With a Reading, a counter read by hand is added where the position has none in "
                           "that unit."),
    ("reading", "Reading", "The counter's reading, a number (3000). Counters only go up: one earlier than the "
                           "counter's last reading is left alone."),
    ("read_on", "Read on", "When it was read: a date (2026-12-06). Blank: the day of the import."),
]
HEADINGS = [h for _, h, _ in COLUMNS]
LOCATION_COLUMNS = [("id", "ID", "Reliafy's id for the location."),
                    ("path", "Path", "Where it sits, every level from the top (Site A > Pump house)."),
                    ("description", "Description", "A short line on what it is.")]
CLASS_COLUMNS = [("id", "ID", "Reliafy's id for the item class."),
                 ("path", "Path", "Its place in the taxonomy (Rotating > Pump > Centrifugal)."),
                 ("code", "Code", "Your own code for it (to map to a standard you hold)."),
                 ("description", "Description", "A short line on what it is.")]

# Other names a column may go by in a sheet made elsewhere (matched without case or punctuation).
ALIASES = {
    "id": ("id", "position id", "floc id", "key"),
    "parent_id": ("parent id", "parent", "parent key", "superior", "superior floc"),
    "path": ("path", "position path", "position", "functional location", "floc", "hierarchy"),
    "name": ("name", "position name", "position name only", "title"),
    "tag": ("tag", "tag number", "floc code", "code"),
    "position_class": ("position class", "class", "equipment class", "type"),
    "description": ("description", "notes", "note"),
    "location": ("location", "location path", "site", "physical location"),
    "item_id": ("item id",),
    "item": ("fitted item", "item", "equipment", "item name", "unit fitted", "fitted unit", "item fitted"),
    "serial": ("item serial", "serial", "serial number", "serial no", "sn"),
    "part_number": ("item part number", "part number", "part no", "pn"),
    "manufacturer": ("item manufacturer", "manufacturer", "make", "oem"),
    "model": ("item model", "model", "model number"),
    "item_class": ("item class",),
    "installed_on": ("installed on", "installed", "install date", "fitted", "fitted on", "in service"),
    "counter": ("counter", "counter unit", "meter", "meter unit"),
    "reading": ("reading", "counter reading", "meter reading"),
    "read_on": ("read on", "reading date", "read date", "reading on"),
}
# What a plain equipment list calls its positions, read as Name when it has neither a Path nor a Name.
LIST_NAMES = ("equipment", "equipment name", "asset", "asset name", "equipment description", "position description")
SIDE_ALIASES = {"id": ("id",), "path": ("path", "location", "class", "name"), "code": ("code",),
                "description": ("description", "notes")}


def _norm(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _columns(header, aliases) -> dict[str, str]:
    """Which sheet column feeds each field: the exact heading first, then an alias."""
    normed: dict[str, str] = {}
    for h in header:
        normed.setdefault(_norm(h), h)
    out: dict[str, str] = {}
    taken: set[str] = set()
    for field, names in aliases.items():
        for name in names:
            h = normed.get(_norm(name))
            if h is not None and h not in taken:
                out[field] = h
                taken.add(h)
                break
    return out


def hierarchy_columns(header) -> dict[str, str]:
    """:func:`_columns` for the Hierarchy sheet. A plain list (Equipment, Tag, Unit fitted) has
    neither a Path nor a Name: its Equipment column names the positions."""
    cols = _columns(header, ALIASES)
    if "path" in cols or "name" in cols:
        return cols
    name = next((h for want in LIST_NAMES for h in header if _norm(h) == want), None)
    return cols if name is None else {**_columns([h for h in header if h != name], ALIASES), "name": name}


def columns_read(header: list[str], cols: dict[str, str]) -> dict:
    """How the Hierarchy sheet's headings were taken, for the preview: ``read`` (a heading of the
    file's own and the column it was read as), ``named`` (headings taken under their own name),
    ``unused``, and ``flat`` (nothing says what sits
    inside what, so every new position is an asset of its own at the top)."""
    names = {field: h for field, h, _ in COLUMNS}
    used = {h: names[f] for f, h in cols.items()}
    return {"read": [{"heading": h, "as": used[h]} for h in header if h in used and _norm(h) != _norm(used[h])],
            "named": [h for h in header if h in used and _norm(h) == _norm(used[h])],
            "unused": [h for h in header if h not in used and str(h).strip()],
            "flat": not any(f in cols for f in ("path", "parent_id"))}
