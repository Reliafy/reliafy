"""Imports: RBD files, Excel workbooks and RCM tables.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import copy
import json
from typing import Annotated, Any, Literal, Optional, Union

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import fitting
from backend.services import datasets as datasets_service
from backend.services import rbd_graph
from backend.services import rbd_import
from backend.services import rbd_repeats
from backend.services.rbd_import import structure as rbd_structure
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.services import uploads as uploads_service

from backend.mcp.context import _check_graph_refs, _db, _url
from backend.mcp.plans import _cap

from backend.mcp.actions.fault_trees import _save_imported_trees
from backend.mcp.actions.rbd_build import _resolver
from backend.mcp.actions.rbd_shapes import _get_rbd, _rbd_brief
from backend.mcp.actions.uploads import (
    INLINE_MAX_BYTES, _IMPORT_NOTES, _OUTLINE_NODES, _RCM_VALUES, _RbdFormat, _UPLOAD_ID, _lean_outline,
    _sheet_list, _untrusted_file, _workbook_table,
)
from backend.mcp import auth as _auth


# Blocks that carry a non-repairable model of their own (not junctions, sub-systems or
# repeated copies).
_MODEL_FREE_TYPES = ("input", "output", "knode", "subsystem")
_STAND_IN_MODEL = {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
                   "params": [{"name": "failure_rate", "value": 1.0}]}
_PREVIEW_EDGES = 200    # edges listed per previewed diagram
_UNIT_ASK = ("The file doesn't state a time unit, so the diagram's unit is blank. Ask the user what the rates "
             "and times are per, then import with time_unit (e.g. 'Hours') — or set it later with change rbd_edit "
             "{op: 'set', unit}. Don't assume one.")


def _modelless_blocks(graph: dict) -> list[dict]:
    """Imported blocks with no non-repairable model (a BlockSim block Reliafy can't
    represent, an Open-PSA or Galileo fixed-probability event): the user sets one."""
    return [n for n in graph.get("nodes") or []
            if n.get("type") not in _MODEL_FREE_TYPES and not (n.get("data") or {}).get("model")
            and rbd_repeats.repeat_of(n) is None]


def _check_import(db, graph: dict, owners) -> dict:
    """validate_graph for an imported diagram. One whose only problem is
    blocks still needing a non-repairable model is importable — it's checked with a
    stand-in model on each (never saved) and comes back with ``needs_model``."""
    check = rbds_service.validate_graph(db, graph, owners)
    if check.get("valid", False):
        return check
    missing = _modelless_blocks(graph)
    if not missing:
        return check
    ids = {n["id"] for n in missing}
    stand_in = copy.deepcopy(graph)
    for n in stand_in["nodes"]:
        if n["id"] in ids:
            n.setdefault("data", {})["model"] = dict(_STAND_IN_MODEL)
    check_in = rbds_service.validate_graph(db, stand_in, owners)
    if not check_in.get("valid", False):
        return check
    return {**check_in, "needs_model": [(n.get("data") or {}).get("label") or n["id"] for n in missing]}


def _save_imported(db, user: dict, diagrams, *, name: Optional[str], save: bool, only: Optional[list[str]],
                   upload: Optional[dict], rbd_id: Optional[str] = None, replace: bool = False) -> dict:
    """Validate imported diagrams and (``save``) save them — all or nothing
    against the RBD cap. Returns each diagram's brief, import notes, its time
    unit, a one-line structure and a concise node list (never the whole
    graph) — a preview adds its edges and minimal cut sets, to check the
    conversion before saving (#187). Deletes the upload once saved.

    With ``rbd_id`` the one imported diagram is saved as a new copy of that
    diagram (named “<its name> (copy)”), which is left as it was — as the
    app's import always opens a new diagram — or, with ``replace``, over it."""
    uid = user["uid"]
    owners = _auth._owners(uid)
    if only:
        wanted = {o.strip().lower() for o in only if o and o.strip()}
        picked = [d for d in diagrams if d.name.strip().lower() in wanted]
        if not picked:
            raise ToolError("None of the diagrams named in only are in this file. It holds: "
                            + "; ".join(f"“{d.name}”" for d in diagrams[:50]) + ".")
        diagrams = picked
    ready, skipped = [], []
    for d in diagrams:
        try:
            graph = rbd_graph.normalize_graph(d.graph, resolve_saved_model=_resolver(db, owners))
        except rbd_graph.GraphError as exc:
            skipped.append({"name": d.name, "error": str(exc)})
            continue
        check = _check_import(db, graph, owners)
        if not check.get("valid", False):
            skipped.append({"name": d.name, "error": "; ".join(check.get("errors") or ["invalid structure"])})
            continue
        ready.append((d, graph, check))
    if not ready:
        raise ToolError("Nothing in this file could be imported: "
                        + "; ".join(f"{s['name']}: {s['error']}" for s in skipped[:10]))
    target = None
    if rbd_id:
        if len(ready) != 1:
            raise ToolError("rbd_id takes one diagram, but this import holds several.")
        target = _get_rbd(db, uid, rbd_id)
        if replace and samples_service.is_sample(target.owner_id):
            raise ToolError(f"“{target.name}” is a shared sample diagram, so it can't be overwritten. Leave "
                            "replace off to save the import as a copy of it.")
    overwrite = target is not None and replace

    def title(d) -> str:
        if target is not None and not (name and name.strip()):
            return target.name if overwrite else f"{target.name} (copy)"
        if name and name.strip():
            return name.strip() if len(ready) == 1 else f"{name.strip()} — {d.name}"
        return d.name

    saved = []
    if save:
        for _, graph, _ in ready:
            _check_graph_refs(db, user, graph)
        if not overwrite:
            _cap(db, user, "rbds", "RBDs", n=len(ready))
        for d, graph, _ in ready:
            saved.append(rbds_service.save_rbd(db, title(d)[:200], graph, uid,
                                               rbd_id=target.id if overwrite else None))
        if upload is not None:
            uploads_service.delete(db, upload["_id"])
    items = []
    for i, (d, graph, check) in enumerate(ready):
        item = {"name": title(d), "source_format": d.source_format}
        if saved:
            item.update(_rbd_brief(saved[i]))
        else:
            item["n_blocks"] = sum(1 for n in graph["nodes"] if n.get("type") not in ("input", "output"))
        item["unit"] = graph.get("unit") or ""
        if not item["unit"]:
            item["unit_warning"] = _UNIT_ASK
        item["analytic"] = check.get("analytic", True)
        if check.get("needs_model"):
            item["analysable"] = False
            item["needs_model"] = check["needs_model"][:_OUTLINE_NODES]
            item["needs_model_note"] = (
                "These blocks have no non-repairable model (the import notes say why), so the diagram can't be analysed "
                "until each gets one: change rbd_edit with the user's data, or the user sets them in the builder. "
                "Don't invent values.")
        item["import_notes"] = d.warnings[:_IMPORT_NOTES]
        if len(d.warnings) > _IMPORT_NOTES:
            item["more_import_notes"] = len(d.warnings) - _IMPORT_NOTES
        shape = rbd_structure.describe(graph)
        item["structure"] = shape["structure"]
        if not save:
            if shape["cut_sets"] is not None:
                item["minimal_cut_sets"] = shape["cut_sets"]
                item["n_cut_sets"] = shape["n_cut_sets"]
            edges = graph.get("edges") or []
            item["edges"] = [f"{e['source']} -> {e['target']}" for e in edges[:_PREVIEW_EDGES]]
            if len(edges) > _PREVIEW_EDGES:
                item["n_edges"] = len(edges)
        item.update(_lean_outline(graph, check))
        items.append(item)
    out: dict[str, Any] = {"saved": bool(saved), "diagrams": items}
    if target is not None and saved:
        if overwrite:
            out.update(action="replaced", replaced=target.id, id=target.id,
                       note=f"Replaced the contents of “{target.name}” (id {target.id}) with the import.")
        else:
            out.update(action="copied", id=saved[0].id, copy_of=target.id,
                       note=(f"Saved as a new diagram “{saved[0].name}” (id {saved[0].id}); “{target.name}” "
                             "is unchanged. Pass replace=true to overwrite it instead."))
    if skipped:
        out["skipped"] = skipped
    if not save:
        out["note"] = ("Preview only — nothing saved. Call again with save=true (only=[names] picks diagrams)"
                       + ("; the upload is kept for an hour." if upload is not None else "."))
    return out


def _excel_mapping_error(exc: Exception, data: bytes, filename: str) -> ToolError:
    from backend.services.rbd_import import excel as rbd_excel

    fields = ", ".join(f["id"] for f in rbd_excel.BLOCK_FIELDS)
    return ToolError(
        f"{exc} Call change import_excel with target=rbd_template and mapping — {{field: column}} plus sheet for the "
        "blocks sheet, or the full form {\"blocks\": {\"sheet\", \"header_row\", \"mapping\": {field: column}}, "
        "\"connections\": {\"sheet\", \"mapping\": {\"from\": column, \"to\": column}}}. Block fields: "
        f"{fields}. " + _sheet_list(data, filename))


def import_rbd(
    ctx: Context,
    upload_id: Annotated[Optional[str], Field(max_length=64, description=(
        "A file sent through change upload_create (purpose rbd_import): ReliaSoft BlockSim (.rsgz / .rsr), Open-PSA "
        "XML, Galileo .dft, RePyability JSON (rbd.to_json(), or analyse rbd_export_json), or an .xlsx in Reliafy's "
        "RBD template layout."))] = None,
    # A JSON file's text arrives parsed (the MCP layer pre-parses JSON strings), so an object is accepted too.
    content: Annotated[Optional[Union[str, dict[str, Any]]], Field(description=(
        "Instead of upload_id, for SMALL text files only (Open-PSA XML, Galileo DFT text or JSON, RePyability "
        "JSON), at most 200 KB. Anything else or larger: change upload_create."))] = None,
    format: Annotated[Optional[_RbdFormat], Field(description=(
        "Parse as this format. Omit to detect it from the content."))] = None,
    name: Annotated[Optional[str], Field(max_length=200, description=(
        "A name for the diagram (a prefix when the file holds several). Default: the file's own names."))] = None,
    save: Annotated[bool, Field(description="False = preview what would be imported, saving nothing.")] = True,
    only: Annotated[Optional[list[str]], Field(description=(
        "Import just these diagrams, by name (a BlockSim project can hold many; preview with save=false or "
        "get kind upload)."))] = None,
    time_unit: Annotated[Optional[str], Field(max_length=40, description=(
        "What the file's rates and times are per ('Hours', 'Cycles', …), used only when the file doesn't "
        "state a unit itself (Galileo never does). Ask the user rather than guess; parameters are never "
        "rescaled."))] = None,
    as_fault_tree: Annotated[bool, Field(description=(
        "Open-PSA and Galileo only: save each top event as a fault tree (list kind fault_trees) instead of an "
        "RBD."))] = False,
) -> dict[str, Any]:
    """Import diagrams from a BlockSim, Open-PSA, Galileo, RePyability JSON or Reliafy Excel
    template file (upload_id), or small pasted text (content, at most 200 KB), saving each as an RBD (all or
    nothing against the plan's limit). Returns per diagram its id, unit (unit_warning when the file states none),
    structure, import notes to relay, needs_model and its nodes. save=false previews with edges and cut sets."""
    user, db = _auth._caller(ctx), _db()
    if (upload_id is None) == (content is None):
        raise ToolError("Give either upload_id (a file sent through change upload_create) or content (small text) — "
                        "exactly one.")
    upload = None
    if content is not None:
        data = (json.dumps(content) if isinstance(content, dict) else content).encode("utf-8")
        if len(data) > INLINE_MAX_BYTES:
            raise ToolError(
                f"content is {len(data) // 1024} KB; inline content is limited to {INLINE_MAX_BYTES // 1024} KB. "
                "Call change upload_create (purpose rbd_import, filename) and send the file with the curl command it "
                "gives, then change import_rbd with the upload_id.")
        if format in ("blocksim", "excel"):
            raise ToolError(f"{format} files are binary — send them with change upload_create, not as content.")
        filename = {"openpsa": "inline.xml", "galileo": "inline.dft",
                    "repyability": "inline.json"}.get(format or "", "inline.txt")
    else:
        upload, data = uploads_service.read(db, upload_id, user["uid"])
        filename = upload["filename"]
    with _untrusted_file(user["uid"]):
        try:
            diagrams = rbd_import.import_file(data, filename, format=format, time_unit=time_unit,
                                              as_fault_tree=as_fault_tree)
        except rbd_import.RbdImportError as exc:
            if getattr(exc, "code", None) == "excel_mapping":
                raise _excel_mapping_error(exc, data, filename) from None
            raise
        # RePyability JSON from Reliafy: links back to the saved models and diagrams this user can open.
        owners = _auth._owners(user["uid"])
        rbd_import.link_references(diagrams, _resolver(db, owners),
                                   lambda rid: rbds_service.get_rbd(db, rid, owners))
        if as_fault_tree:
            out = _save_imported_trees(db, user, diagrams, name=name, save=save, only=only)
            if save and upload is not None and out["saved"]:
                uploads_service.delete(db, upload["_id"])
            return out
        return _save_imported(db, user, diagrams, name=name, save=save, only=only, upload=upload)


def _excel_dataset(db, user, doc, data, sheet, mapping, name, header_row) -> dict:
    from backend.services import excel

    filename = doc["filename"]
    table = _workbook_table(data, filename, sheet, header_row)
    if mapping:
        missing = [str(src) for src in mapping.values() if not isinstance(src, str) or src not in table.header]
        if missing:
            raise ToolError(f"Sheet “{table.sheet}” has no column “{missing[0]}”. Its columns: "
                            + ", ".join(table.header) + ".")
        idx = [table.header.index(src) for src in mapping.values()]
        table = excel.Table(sheet=table.sheet, header=[str(k) for k in mapping],
                            rows=[[r[i] for i in idx] for r in table.rows], row_numbers=table.row_numbers,
                            header_row=table.header_row, notes=table.notes)
    _cap(db, user, "datasets", "datasets")
    text = excel.to_csv(table).decode("utf-8")
    default = excel.csv_filename(filename, table.sheet, 2).rsplit(".", 1)[0]
    ds = datasets_service.create_dataset(db, (name or default).strip()[:200],
                                         datasets_service.normalize_pasted(text), user["uid"])
    uploads_service.delete(db, doc["_id"])
    out = {"target": "dataset", "sheet": table.sheet, "header_row": table.header_row,
           "id": ds.id, "name": ds.name, "n_rows": ds.n_rows, "columns": [c["name"] for c in ds.columns],
           "preview": datasets_service.preview_rows(ds, 5), "url": _url(f"/data/{ds.id}")}
    if table.notes:
        out["notes"] = table.notes
    if header_row is None and table.header_row == 0:
        out["hint"] = fitting.SHEET_HEADER_HINT  # guessed: the first rows are all numbers (#434)
    return out


_RCM_OPTION_KEYS = ("mapping", "consequence_map", "outcome_map", "extra_columns")


def _excel_rcm_position(db, user, doc, data, sheet, mapping, header_row, position_id, dry_run=False) -> dict:
    """An FMEA / RCM worksheet added to a maintenance position's RCM (only adds;
    backend/maintenance/rcm_sheet.py)."""
    from backend.maintenance import rcm_sheet, write_classes
    from backend.maintenance.approvals import gate
    from backend.maintenance.approvals.files import packed
    from backend.maintenance.core.errors import ReadOnly
    from backend.maintenance.mcp_tools.gate import held_error
    from backend.maintenance.service import Invalid, NotFound
    from backend.maintenance.runtime import own_maintenance
    from backend.services import excel, rcm_import

    try:
        m = own_maintenance(user, write=True)
    except ReadOnly as err:
        raise ToolError(str(err)) from None
    if m is None:
        raise ToolError("position_id: positions aren't available on your account.")
    table = rcm_sheet.read_table(data, doc["filename"], sheet, header_row)
    if mapping and any(k in mapping for k in _RCM_OPTION_KEYS):
        # The options shape; the maps alone keep the column mapping guessed from the header.
        options = dict(mapping)
        if not isinstance(options.get("mapping"), dict):
            options["mapping"] = rcm_sheet.default_options(table)["mapping"]
    elif mapping:
        options = {"mapping": dict(mapping)}
    else:
        options = rcm_sheet.default_options(table)
    if "mode" not in options["mapping"]:
        raise ToolError(
            f"Couldn't tell which column of “{table.sheet}” holds the failure modes. Give mapping: "
            f"{{field: column}} with fields {', '.join(rcm_import.FIELD_IDS)} (mode is required). Its "
            "columns: " + ", ".join(table.header) + ".")
    options.setdefault("extra_columns", rcm_import.default_extra_columns(table.header, options["mapping"]))

    def ops() -> list[dict]:  # as the app's own import is kept, for a rule that holds it
        return [{"do": "app.import_rcm_sheet", "args": {
            "position_id": position_id, "sheet": sheet, "header_row": str(table.header_row),
            "options": json.dumps(options),
            "file": packed(doc["filename"], data)}}]
    try:
        if dry_run:
            result = rcm_sheet.run(m, position_id, table, options, dry_run=True)
        else:
            result = gate.through(m, gate.Change(
                write_classes.PLAN, lambda on: rcm_sheet.run(on, position_id, table, options, dry_run=False), ops,
                lambda answer: not answer["ok"]))
    except gate.Sent as sent:
        return {"target": "rcm", "position_id": position_id, "written": False, **sent.answer}
    except gate.Held as err:
        raise held_error(err) from None
    except NotFound:
        raise ToolError("Position not found in your maintenance workspace (maintenance overview has the tree)."
                        ) from None
    except (Invalid, excel.ExcelError) as err:
        raise ToolError(str(err)) from None
    if result["ok"] and not dry_run and doc.get("_id"):
        uploads_service.delete(db, doc["_id"])
    given = {"consequence": options.get("consequence_map") or {}, "outcome": options.get("outcome_map") or {}}
    unmapped = {k: [v for v in vals if v.get("guess") is None and str(v.get("value")) not in given.get(k, {})]
                [:_RCM_VALUES] for k, vals in (result.get("values") or {}).items()}
    out = {"target": "rcm", "position_id": position_id, "written": not result["dry_run"],
           **{k: result[k] for k in ("ok", "sheet", "header_row", "counts", "errors")},
           "mapping": options["mapping"], "extra_columns": options.get("extra_columns") or [],
           "warnings": result["warnings"][:_IMPORT_NOTES],
           "url": _url(f"/asset-register/explorer?arrange=positions&tab=rcm&sel={position_id}")}
    if dry_run:
        out["functions"] = result.get("functions") or []
        out["note"] = ("A preview: nothing was written and the upload is kept. Show it to the user, then import "
                       "again with dry_run false (the same mapping).")
    elif not result["ok"]:
        out["note"] = "Nothing was added: fix the rows in errors and import again (the upload is kept)."
    if any(unmapped.values()):
        out["unmapped_values"] = {k: v for k, v in unmapped.items() if v}
        maps = (f"mapping {{consequence_map: {{value: one of {', '.join(rcm_import.CONSEQUENCE_CHOICES)}}}, "
                f"outcome_map: {{value: one of {', '.join(rcm_import.OUTCOME_CHOICES)}}}}} (the column mapping is "
                "kept unless you give mapping.mapping)")
        out["unmapped_note"] = (
            "These consequence / decision values weren't recognised and would be left unset: preview again with "
            f"{maps}."
            if dry_run or not result["ok"] else
            "These consequence / decision values weren't recognised and were left unset. The modes are added now, "
            "so importing again won't change them: decide each with maintenance failure_modes.decide (its ids: "
            f"maintenance get.rcm). Next time, preview first (dry_run true) with {maps}.")
    if result["notes"]:
        out["notes"] = result["notes"]
    return out


def _excel_rbd(db, user, doc, data, sheet, mapping, name, header_row, rbd_id, replace=False) -> dict:
    filename = doc["filename"]
    excel_mapping = mapping
    if mapping and "blocks" not in mapping:
        if not sheet:
            raise ToolError("A flat {field: column} mapping needs sheet (the blocks sheet).")
        excel_mapping = {"blocks": {"sheet": sheet, "header_row": header_row, "mapping": mapping}}
    try:
        diagrams = rbd_import.import_file(data, filename, excel_mapping=excel_mapping, format="excel")
    except rbd_import.RbdImportError as exc:
        if getattr(exc, "code", None) == "excel_mapping":
            raise _excel_mapping_error(exc, data, filename) from None
        raise
    return {"target": "rbd_template",
            **_save_imported(db, user, diagrams, name=name, save=True, only=None, upload=doc, rbd_id=rbd_id,
                             replace=replace)}


def import_excel(
    ctx: Context,
    upload_id: _UPLOAD_ID,
    target: Annotated[Literal["dataset", "rcm", "rbd_template"], Field(description=(
        "dataset: one sheet saved as a dataset; rcm: an FMEA / RCM worksheet (one row per failure mode) added to "
        "a position's RCM (needs position_id); rbd_template: Reliafy's Excel RBD "
        "template (Blocks + Connections sheets) saved as an RBD."))],
    sheet: Annotated[Optional[str], Field(description=(
        "The sheet to read. Needed when the workbook has several sheets with data (get kind upload lists them)."
    ))] = None,
    mapping: Annotated[Optional[dict[str, Any]], Field(description=(
        "dataset: optional {dataset column: sheet column} to keep (and rename) only those columns. rcm: "
        "{field: column} with fields function, standard, failure, mode (required), effects, consequence, "
        "outcome, task, interval, interval_unit, notes — omit to use the guess from the headers; or "
        "{mapping, consequence_map, outcome_map, extra_columns}. rbd_template: omit for the template layout; "
        "else {field: column} for the blocks sheet (with sheet) or {blocks: {sheet, header_row, mapping}, "
        "connections: {sheet, mapping: {from, to}}}."))] = None,
    name: Annotated[Optional[str], Field(max_length=200, description=(
        "A name for the new dataset or diagram. Default: from the file and sheet."))] = None,
    rbd_id: Annotated[Optional[str], Field(description=(
        "rbd_template only: an existing diagram of the user's. The import is saved as a new copy of it "
        "(“<name> (copy)”, or name), leaving it unchanged — unless replace=true, which overwrites its contents. "
        "The result's action says which (copied / replaced) and id is the diagram saved."
    ))] = None,
    replace: Annotated[bool, Field(description=(
        "rbd_template with rbd_id only: overwrite that diagram instead of saving a copy. Only when the user "
        "asked to replace it."))] = False,
    position_id: Annotated[Optional[str], Field(max_length=64, description=(
        "rcm only, required: add the worksheet (or a CSV) to this position's RCM. Only adds: importing it again "
        "adds nothing."
    ))] = None,
    dry_run: Annotated[Optional[bool], Field(description=(
        "rcm only: true previews what it would add (nothing written, the upload kept). Preview first."
    ))] = None,
    header_row: Annotated[Optional[int], Field(ge=0, description=(
        "The sheet row holding the column names (1-based; 0 = no header row). Default: guessed."))] = None,
) -> dict[str, Any]:
    """Import an uploaded .xlsx: a sheet as a dataset, an FMEA / RCM worksheet onto a position's
    RCM (position_id), or Reliafy's RBD template as a diagram
    (rbd_id: a new copy of it; replace=true: over it). Look first with get kind upload. Formulas are
    read as last saved, never evaluated."""
    if dry_run is not None and target != "rcm":
        raise ToolError("dry_run applies to target rcm (an RBD template previews with uploads import_rbd save false).")
    user, db = _auth._caller(ctx), _db()
    doc, data = uploads_service.read(db, upload_id, user["uid"])
    if not uploads_service.is_excel(doc) and not (target == "rcm" and position_id):  # a position takes CSV too
        raise ToolError(f"This upload isn't an Excel workbook (it's {doc.get('detected_format')}). CSV goes to "
                        "change dataset_upload / change rbd_upload_outage_log with upload_id; diagram files to change import_rbd.")
    if rbd_id and target != "rbd_template":
        raise ToolError("rbd_id applies to target rbd_template.")
    if replace and not rbd_id:
        raise ToolError("replace applies with rbd_id (the diagram to overwrite).")
    if position_id and target != "rcm":
        raise ToolError("position_id applies to target rcm.")
    if target == "rcm" and not position_id:
        raise ToolError("target rcm needs position_id: the maintenance position whose RCM the worksheet is added to "
                        "(maintenance overview has the tree).")
    with _untrusted_file(user["uid"]):
        if target == "dataset":
            return _excel_dataset(db, user, doc, data, sheet, mapping, name, header_row)
        if target == "rcm" and position_id:
            return _excel_rcm_position(db, user, doc, data, sheet, mapping, header_row, position_id, dry_run)
        return _excel_rbd(db, user, doc, data, sheet, mapping, name, header_row, rbd_id, replace)


def import_rcm(
    ctx: Context,
    position_id: Annotated[str, Field(max_length=64, description=(
        "The maintenance position whose RCM the rows are added to (maintenance overview has the tree)."))],
    upload_id: Annotated[Optional[str], Field(description=(
        "A CSV or .xlsx sent with change upload_create (purpose excel). Or csv instead."))] = None,
    csv: Annotated[Optional[str], Field(min_length=1, max_length=1_000_000, description=(
        "The worksheet as CSV text, a header row then one row per failure mode. Or upload_id instead."))] = None,
    sheet: Annotated[Optional[str], Field(description="A workbook's sheet to read (get kind upload lists them).")] = None,
    mapping: Annotated[Optional[dict[str, Any]], Field(description=(
        "As change import_excel target rcm: {field: column} (mode or task required), or {mapping, consequence_map, "
        "outcome_map, extra_columns}. Omit to use the guess from the headers."))] = None,
    header_row: Annotated[Optional[int], Field(ge=0, description=(
        "The row holding the column names (1-based; 0 = none). Default: guessed."))] = None,
    dry_run: Annotated[bool, Field(description="true previews what it would add; nothing written. Preview first.")
                       ] = False,
) -> dict[str, Any]:
    """Add an RCM or FMEA worksheet, or a task plan (one row per failure mode, with its task and interval), to a
    position's RCM from CSV text or an uploaded CSV / .xlsx, as the position's RCM import does in the app. A row
    with a task and no failure mode is a plain task on the position (counts.plain_tasks).
    Only adds: importing it again adds nothing (a plain task matches by Task ID, else name)."""
    if (upload_id is None) == (csv is None):
        raise ToolError("Give exactly one of upload_id (a file from change upload_create) or csv (the text).")
    user, db = _auth._caller(ctx), _db()
    if upload_id:
        doc, data = uploads_service.read(db, upload_id, user["uid"])
    else:
        doc, data = {"_id": None, "filename": "rcm.csv"}, csv.encode("utf-8")
    with _untrusted_file(user["uid"]):
        return _excel_rcm_position(db, user, doc, data, sheet, mapping, header_row, position_id, dry_run)
