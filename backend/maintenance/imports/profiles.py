"""How a sheet is read: which of its columns feeds which field, what its codes mean, and
how its dates are written. A mapping can be kept in the workspace by name (an import
profile), so next month's export from the same system goes in as this month's did.

A mapping, saved or given with the import::

    {"columns": {"position": "Functional Loc.", "fitted": "Start-up date", "class": ""},
     "values": {"failed": {"DMG": "yes", "PM01": "no", "*": "no"}},
     "date_format": "day_first"}

``columns``: each field's heading in the sheet; "" doesn't read the field; a field left out
is matched by its usual names. ``values``: what a choice's codes mean (case aside); ``*`` is
every code not listed, and without it a code nobody has explained is refused. ``date_format``:
day_first, month_first, year_first, or auto (from the sheet, when it can only be one).

Events: ``import_profile.saved {id, name, kind, columns, values, date_format, on}`` (again
with the same id: changed), ``import_profile.removed {id, on}``. A removed profile stays in
the graph, marked.
"""

from __future__ import annotations

import json

from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _text
from backend.maintenance.imports import fields as _fields
from backend.maintenance.imports.cells import date_order, fold
from backend.maintenance.imports.kinds import kind_of
from backend.maintenance.store import GraphStore, new_id

MAX_PROFILES = 200
MAX_CODES = 1000  # codes explained for one field
ANY = "*"


# ---- the projectors ----------------------------------------------------------------------

def _profile_saved(s: GraphStore, org: str, p: dict) -> None:
    before = s.node(org, p["id"]) or {}
    s.put_node(org, p["id"], "ImportProfile", {
        "name": p["name"], "kind": p["kind"], "columns": p["columns"], "values": p["values"],
        "date_format": p["date_format"], "created": before.get("created") or p["on"], "updated": p["on"]})


def _profile_removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": True, "removed_on": p["on"]})


PROJECTORS = {"import_profile.saved": _profile_saved, "import_profile.removed": _profile_removed}


# ---- a mapping, checked ---------------------------------------------------------------------

def check_mapping(kind: _fields.Kind, given) -> dict:
    """A mapping from a request, checked and tidied: {columns, values, date_format}."""
    if not isinstance(given, dict):
        raise Invalid("A mapping is {columns: {field: heading}, values: {field: {code: meaning}}, date_format}.")
    extra = sorted(set(given) - {"columns", "values", "date_format", "name", "kind", "id", "created", "updated"})
    if extra:
        raise Invalid(f"A mapping has columns, values and date_format; it doesn't take {', '.join(map(str, extra))}.")
    columns = {}
    for name, heading in _table(given.get("columns"), "columns", "{field: the sheet's heading}").items():
        kind.field(str(name))
        columns[str(name)] = _text(heading, "column's heading", max_len=1000)
    values = {}
    for name, codes in _table(given.get("values"), "values", "{field: {code: meaning}}").items():
        f = kind.field(str(name))
        if f.type != "choice":
            raise Invalid(f"{f.label} takes what the cell says, so it has no codes to explain.")
        codes = _table(codes, f"values for {f.name}", "{code: meaning}")
        if len(codes) > MAX_CODES:
            raise Invalid(f"At most {MAX_CODES} codes can be explained for one field.")
        out = {}
        for code, meaning in codes.items():
            meaning = "yes" if meaning is True else "no" if meaning is False else str(meaning or "").strip().lower()
            if meaning not in f.words:
                raise Invalid(f"{f.label}: '{code}' can mean {' or '.join(f.words)}, not '{meaning}'.")
            out[_text(code, "code", max_len=1000)] = meaning
        if out:
            values[f.name] = out
    return {"columns": columns, "values": values, "date_format": date_order(given.get("date_format"))}


def profile_given(text: str | None):
    """A form's ``profile``: a saved mapping's name or id, or a mapping in full as JSON."""
    text = (text or "").strip()
    if not text.startswith("{"):
        return text or None
    try:
        return json.loads(text)
    except ValueError:
        raise Invalid("The mapping isn't valid JSON.") from None


def with_its_mapping(m, args: dict) -> dict:
    """What the app's import was given (``profile``, ``kind``...), kept until it's approved: it's read then as it
    was when it was sent, so the saved mapping it named is written out. That can be changed or removed meanwhile."""
    mapping = m.mapping_in_full(profile_given(args.get("profile")), args.get("kind"))
    return {**args, "profile": json.dumps(mapping) if mapping else ""}


def _table(value, what: str, shape: str) -> dict:
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise Invalid(f"The mapping's {what} is {shape}.")
    return value


class Mapping:
    """A mapping fitted to one sheet: reads a row's fields."""

    def __init__(self, kind: _fields.Kind, header: list[str], given: dict | None = None, name: str = ""):
        self.kind, self.header, self.name = kind, list(header), name
        given = given or {"columns": {}, "values": {}, "date_format": "auto"}
        self.date_format = given["date_format"]
        self.values = {f: {fold(code): meaning for code, meaning in codes.items()}
                       for f, codes in given["values"].items()}
        self.columns = self._fit(given["columns"])
        if not any(f in self.columns for f in kind.needs):
            raise Invalid(kind.needs_text + (f" The sheet has: {_some(self.header)}." if self.header else "")
                          + " Say which of its columns it is in the mapping.")
        lacking = [kind.field(f).label for f in kind.also_needs if f not in self.columns]
        if lacking:
            raise Invalid(f"No column is mapped to {_and(lacking)}, and a {kind.label.lower()} sheet needs "
                          f"{'it' if len(lacking) == 1 else 'them'}. The sheet has: {_some(self.header)}.")
        if kind.one_of and not any(f in self.columns for f in kind.one_of):
            raise Invalid(f"No column is mapped to {_either([kind.field(f).label for f in kind.one_of])}, and a "
                          f"{kind.label.lower()} sheet needs one of them. The sheet has: {_some(self.header)}.")

    def _fit(self, asked: dict[str, str]) -> dict[str, str]:
        exact = {h: h for h in self.header}
        loose: dict[str, str] = {}
        for h in self.header:
            loose.setdefault(_fields.norm(h), h)
        out, missing = {}, []
        for f, heading in asked.items():
            if not heading:
                continue
            found = exact.get(heading) or loose.get(_fields.norm(heading))
            if found is None:
                missing.append(f"{self.kind.field(f).label} from '{heading}'")
            else:
                out[f] = found
        if missing:
            whose = f"The mapping '{self.name}'" if self.name else "The mapping"
            raise Invalid(f"{whose} reads {', '.join(missing)}, but the sheet has no such column. It has: "
                          f"{_some(self.header)}.")
        named = _fields.named_columns(self.kind, [h for h in self.header if h not in out.values()])
        return {**{f: h for f, h in named.items() if f not in asked}, **out}

    def raw(self, row: dict, name: str) -> str:
        heading = self.columns.get(name)
        return "" if heading is None else str(row.get(heading) or "").strip()

    def heading(self, name: str) -> str:
        """What the sheet calls a field, for a message."""
        return self.columns.get(name) or self.kind.field(name).label

    def choice(self, name: str, raw: str) -> str | None:
        """Which of a choice's answers a cell means; ValueError when nobody has said."""
        f = self.kind.field(name)
        codes = self.values.get(name) or {}
        if fold(raw) in codes:
            return codes[fold(raw)]
        if not raw:
            return f.blank
        if ANY in codes:
            return codes[ANY]
        plain = _fields.norm(raw)
        for answer, words in f.words.items():
            if plain in words:
                return answer
        raise ValueError(f"'{raw[:60]}' isn't {_either(f.words)}. Say what it means in the mapping.")

    def of_type(self, type: str) -> list[str]:
        """The sheet's columns that feed fields of a type (date, number)."""
        return [self.columns[f.name] for f in self.kind.fields if f.type == type and f.name in self.columns]

    def dates(self) -> list[str]:
        """The sheet's date columns."""
        return self.of_type("date")

    def read_as(self) -> dict:
        """How the headings were taken, for the preview."""
        used = {h: f for f, h in self.columns.items()}
        return {"profile": self.name or None, "columns": dict(self.columns),
                "unused": [h for h in self.header if h not in used and h.strip()]}


def _either(words) -> str:
    words = list(words)
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} or {words[-1]}"


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _some(header: list[str], limit: int = 30) -> str:
    named = [h for h in header if h.strip()]
    return ", ".join(named[:limit]) + (f" and {len(named) - limit} more" if len(named) > limit else "")


def _view(node: dict) -> dict:
    return {k: node.get(k) for k in ("id", "name", "kind", "columns", "values", "date_format", "created", "updated")}


# ---- on the workspace ------------------------------------------------------------------------

class ImportProfileOps:
    """The workspace's saved mappings (``Maintenance``'s methods)."""

    def import_profiles(self, kind: str | None = None) -> list[dict]:
        """The saved mappings, by name; ``kind``: only those for that kind of sheet."""
        if kind:
            kind_of(kind)
        return sorted((_view(p) for p in self.s.nodes(self.org, "ImportProfile")
                       if not p.get("removed") and (not kind or p["kind"] == kind)),
                      key=lambda p: (p["name"].casefold(), p["kind"]))

    def import_profile(self, ref: str, kind: str | None = None) -> dict:
        """A saved mapping by its id or its name (case aside)."""
        saved = self.import_profiles(kind)
        found = next((p for p in saved if p["id"] == ref), None) \
            or next((p for p in saved if fold(p["name"]) == fold(ref)), None)
        if found is None:
            there = f" Saved for this kind of sheet: {', '.join(p['name'] for p in saved)}." if saved else \
                " None is saved for this kind of sheet yet."
            raise Invalid(f"There's no saved mapping called '{str(ref)[:80]}'.{there}")
        return found

    def save_import_profile(self, name, kind="history", columns=None, values=None, date_format=None,
                            profile_id=None) -> dict:
        """Keep a mapping by name. The same name (for the same kind of sheet) replaces the one
        there; ``profile_id``: change that one, its name too."""
        sheet = kind_of(kind)
        name = _text(name, "mapping's name", required=True, max_len=100)
        mapping = check_mapping(sheet, {"columns": columns, "values": values, "date_format": date_format})
        if not any(mapping["columns"].get(f) for f in sheet.needs) and any(
                f in mapping["columns"] for f in sheet.needs):
            raise Invalid(sheet.needs_text)
        saved = self.import_profiles(sheet.name)
        same = next((p for p in saved if fold(p["name"]) == fold(name)), None)
        if profile_id:
            now = next((p for p in saved if p["id"] == profile_id), None)
            if now is None:
                raise NotFound(profile_id)
            if same and same["id"] != profile_id:
                raise Invalid(f"Another mapping is called '{same['name']}'.")
        else:
            now = same
        if now is None:
            self._quota("ImportProfile", MAX_PROFILES, what="import mappings")
        elif now["name"] == name and all(now[k] == mapping[k] for k in mapping):
            return now
        pid = now["id"] if now else new_id()
        self._emit("import_profile.saved", {"id": pid, "name": name, "kind": sheet.name, **mapping,
                                            "on": self.today()})
        return _view(self._get(pid, "ImportProfile"))

    def remove_import_profile(self, ref: str) -> dict:
        """Take a saved mapping off the list. What was imported with it stays."""
        node = self.s.node(self.org, str(ref), "ImportProfile")
        found = _view(node) if node and not node.get("removed") else self.import_profile(ref)
        self._emit("import_profile.removed", {"id": found["id"], "on": self.today()})
        return {"id": found["id"], "name": found["name"], "removed": True}

    def import_mapping(self, kind: str, header: list[str], profile=None) -> Mapping:
        """The mapping a sheet is read with: a saved one (its name or id), one given in full,
        or none (each field by its usual names)."""
        sheet = kind_of(kind)
        if profile in (None, "", {}):
            return Mapping(sheet, header)
        if isinstance(profile, str):
            saved = self.import_profile(profile, sheet.name)
            return Mapping(sheet, header, {k: saved[k] for k in ("columns", "values", "date_format")}, saved["name"])
        return Mapping(sheet, header, check_mapping(sheet, profile), _text(profile.get("name"), "mapping's name", max_len=100))

    def mapping_in_full(self, profile, kind: str | None) -> dict | None:
        """The mapping a sheet names, written out (with its name), to read it the same way later."""
        if not isinstance(profile, str) or not profile:
            return profile or None
        saved = self.import_profile(profile, kind_of(kind or "history").name)
        return {k: saved[k] for k in ("name", "columns", "values", "date_format")}
