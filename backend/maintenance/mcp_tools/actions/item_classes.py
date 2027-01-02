"""``item_classes.<action>`` (item classes and conditions) and ``manufacturers.<action>`` (the
manufacturer register).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance import taxonomy
from backend.maintenance import conditions as register_io
from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import ITEM_CLASSES, MANUFACTURERS
from backend.maintenance.mcp_tools.shared import m_for, none_is_null, run
from backend.mcp_actions import choice as _choice


Attributes = Annotated[list[dict[str, Any]] | None, Field(description=(
    "The class's own attributes: [{name, unit?, kind?: number | text | choice, options?: [..] for a "
    "choice}], e.g. [{name: 'Flow', unit: 'm3/h'}, {name: 'Shaft seal', kind: 'choice', options: "
    "['mechanical seal', 'packing']}]. kind defaults to number when there's a unit, else text. Classes "
    "inside it inherit them; never repeat an inherited one."))]


def item_condition(m, action, condition_id, name, parent_id, kind, unit, code, description, move_to_top_level,
                   reason, target_id, value, note, conditions, csv, dry_run, source):
    """maintenance_item_classes' condition actions."""
    if action == "create_condition":
        return run(m.create_condition, name, parent_id, kind, unit or "", code or "", description or "")
    if action == "update_condition":
        kwargs = {k: v for k, v in (("name", name), ("kind", kind), ("unit", unit), ("code", code),
                                    ("description", description)) if v is not None}
        if parent_id or move_to_top_level:
            kwargs["parent_id"] = None if move_to_top_level else parent_id
        return run(m.update_condition, condition_id, **kwargs)
    if action == "retire_condition":
        return run(lambda: (m.retire_condition(condition_id, reason or ""), {"retired": condition_id})[1])
    if action == "restore_condition":
        return run(m.restore_condition, condition_id)
    if action == "apply_condition":
        return run(m.apply_condition, target_id, condition_id, value, note or "")
    if action == "exclude_condition":
        return run(m.exclude_condition, target_id, condition_id, note or "")
    if action == "remove_condition":
        return run(m.remove_condition, target_id, condition_id)
    if (conditions is None) == (csv is None):
        raise ToolError("Give the conditions as JSON (conditions) or CSV text (csv), one of them.")

    def go():
        rows = register_io.rows_from_json(conditions) if conditions is not None else register_io.rows_from_csv(csv)
        return register_io.run(m, rows, _d(dry_run, True), _d(source, "imported"))
    return run(go)


def maintenance_item_classes(action: _choice(ITEM_CLASSES), ctx: Context, item_class_id: Annotated[
                                 str | None, Field(description=(
                                     "The class; for assign, 'none' takes the target's class away."))] = None,
                             name: str | None = None, parent_id: str | None = None, code: str | None = None,
                             level: Annotated[str | None, Field(description=(
                                 "The user's name for its level, e.g. class, type, subunit, maintainable "
                                 "item."))] = None,
                             description: str | None = None, attributes: Attributes = None,
                             move_to_top_level: bool | None = None, reason: str | None = None,
                             target_id: Annotated[str | None, Field(description=(
                                 "assign: an item or a catalogue part. *_condition: a location, position, "
                                 "item or connection."))] = None,
                             condition_id: str | None = None,
                             kind: Annotated[Literal["presence", "value"] | None, Field(description=(
                                 "A condition: presence (default) or value (a number in unit)."))] = None,
                             unit: str | None = None, value: float | str | None = None,
                             note: str | None = None,
                             conditions: Annotated[list[dict[str, Any]] | None, Field(description=(
                                 "import_conditions: [{path: 'Hazardous area > Zone 1', kind?, unit?, code?, "
                                 "description?}]."))] = None,
                             classes: Annotated[list[dict[str, Any]] | None, Field(description=(
                                 "import, as JSON: [{path: 'Rotating equipment > Pump > Centrifugal', code?, "
                                 "level?, description?, attributes?: [{name, unit?, kind?, options?}]}], or "
                                 "{name, parent?: path} for path, or nested with children: [...]."))] = None,
                             csv: Annotated[str | None, Field(description=(
                                 "import, as CSV text with a header: path (or name, parent), code, level, "
                                 "description, attributes ('Flow (m3/h); Stages [number]; Seal [choice: "
                                 "mechanical | packing]')."))] = None,
                             dry_run: bool | None = None, source: str | None = None) -> dict[str, Any]:
    """Item classes (optional): what KIND OF THING items and parts are, as a tree with attributes
    inherited down it (Rotating equipment > Pump > Centrifugal). Not a position's position_class,
    which is the duty and pools life data. Read it with maintenance list.item_classes. Also the
    condition register (Outdoor, Seawater, Zone 1) and what things are exposed to."""
    m = m_for(ctx)
    if action.endswith("_condition") or action == "import_conditions":
        return item_condition(m, action, condition_id, name, parent_id, kind, unit, code, description,
                              move_to_top_level, reason, target_id, value, note, conditions, csv, dry_run, source)
    if action == "create":
        return run(m.create_item_class, name, parent_id, code or "", level or "", description or "", attributes)
    if action == "update":
        kwargs = {k: v for k, v in (("name", name), ("code", code), ("level", level),
                                    ("description", description)) if v is not None}
        if parent_id or move_to_top_level:
            kwargs["parent_id"] = None if move_to_top_level else parent_id
        return run(m.update_item_class, item_class_id, **kwargs)
    if action == "set_attributes":
        return run(m.set_item_class_attributes, item_class_id, attributes or [])
    if action == "retire":
        return run(lambda: (m.retire_item_class(item_class_id, reason or ""), {"retired": item_class_id})[1])
    if action == "restore":
        return run(m.restore_item_class, item_class_id)
    if action == "assign":
        return run(m.assign_item_class, target_id, none_is_null(item_class_id))
    if action == "import":
        if (classes is None) == (csv is None):
            raise ToolError("Give the classes as JSON (classes) or CSV text (csv), one of them.")

        def go():
            rows = taxonomy.rows_from_json(classes) if classes is not None else taxonomy.rows_from_csv(csv)
            return taxonomy.run(m, rows, _d(dry_run, True), _d(source, "imported"))
        return run(go)
    return run(taxonomy.load_starter, m, _d(dry_run, True))


def maintenance_manufacturers(action: _choice(MANUFACTURERS), ctx: Context,
                              manufacturer_id: Annotated[str | None, Field(description=(
                                  "The register entry; for link, 'none' unlinks the target."))] = None,
                              name: str | None = None, aliases: list[str] | None = None,
                              add_aliases: list[str] | None = None, remove_aliases: list[str] | None = None,
                              into_manufacturer_id: str | None = None,
                              target_id: Annotated[str | None, Field(description=(
                                  "link: an item or a catalogue part."))] = None,
                              dry_run: bool | None = None, reason: str | None = None) -> dict[str, Any]:
    """The manufacturer register: one entry per maker, tying its spellings together ('KSB',
    'K.S.B.', 'KSB SE & Co. KGaA'). Items and parts keep their typed manufacturer text and link to an
    entry. Find one first with maintenance get.manufacturer_match."""
    m = m_for(ctx)
    if action == "create":
        return run(m.create_manufacturer, name, aliases or [])
    if action == "update":
        return run(m.update_manufacturer, manufacturer_id, name, add_aliases or [], remove_aliases or [])
    if action == "merge":
        return run(m.merge_manufacturers, manufacturer_id, into_manufacturer_id)
    if action == "retire":
        return run(m.retire_manufacturer, manufacturer_id, reason or "")
    if action == "restore":
        return run(m.restore_manufacturer, manufacturer_id)
    if action == "link":
        return run(m.link_manufacturer, target_id, none_is_null(manufacturer_id))
    return run(m.link_manufacturers_by_name, _d(dry_run, True))
