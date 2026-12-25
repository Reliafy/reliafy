// Product structure (#435): parts made of parts. The structure tree (expand and
// collapse, quantities, refs, indenture levels), the quantities rolled up, where a
// part is used, and the modals that change a structure, the indenture level list,
// import a BOM and make positions from a structure.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  addPartComponent, getMaintenanceOverview, getPartLevels, getPartStructure, importBom, isSpreadsheetFile,
  getTaskTable, listMaintenanceParts, positionsFromStructure, removePartComponent, setPartLevel, setPartLevels,
  updatePartComponent, SPREADSHEET_ACCEPT,
} from "../api.js";
import { Field, PositionPicker, flatten } from "./MaintenanceParts.jsx";
import { BLANK_PART, NEW_PART, NewPartFields, createNewPart, newPartMissing } from "./PartForms.jsx";
import FormModal from "./ui/FormModal.jsx";
import { useSpreadsheet } from "./ExcelSheetPicker.jsx";
import {
  bomFormatText, bomImportSummary, bomIsIndented, levelsIn, positionsPlanSummary, qtyNumber, qtyText,
} from "../maintenanceStructure.js";
import Loading from "./ui/Loading.jsx";
import { Checkbox, Radio, Select, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import NestedList from "./ui/NestedList.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Button from "./ui/Button.jsx";
import { RowMore } from "./LibRows.jsx";
import Section from "./ui/Section.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { explorerPath } from "../assetTree.js";
import { partsPath, partsShown } from "../redirects.js";
import { partsCsv } from "../lsaExports.js";
import { exportFilename } from "../rcmImport.js";
import { saveText } from "../sparesPlan.js";
import { itemPagePath, productViewPath } from "../products.js";

const partLink = (id) => `/asset-register/parts/${id}`;
// A task on its Maintenance tab: the product's page for a design's, the Explorer for an asset's.
const taskPath = (t) => (t.design ? productViewPath(t.design.id, "maintenance", { sel: t.on.id, mtask: t.id })
  : t.on_kind === "item" ? itemPagePath(t.on.id)
  : explorerPath(t.on_kind === "location" ? "locations" : "positions", { sel: t.on.id, tab: "maintenance", mtask: t.id }));

// ---- the tree ------------------------------------------------------------------------

// A line of the structure: quantity, part number (opens the part), name, level, ref, the total
// when it differs, and (with onEdit / onRemove, below the top) its ⋯ menu: Edit…, Remove from structure….
const structureRow = ({ onEdit, onRemove, parentOf }) => (node, { key, primary }) => {
  const parentId = parentOf(key);
  return (
    <>
      {node.qty != null && <span className="maint-qty">{qtyText(node.qty)}</span>}
      <Link {...primary} className="nl-name" to={partLink(node.id)}>{node.part_number}</Link>
      <span>{node.name}</span>
      {node.level && <span className="maint-badge">{node.level}</span>}
      {node.ref && <span className="text-muted">{node.ref}</span>}
      {node.total != null && node.qty != null && Number(node.total) !== Number(node.qty) && (
        <span className="text-muted">{qtyNumber(node.total)} in all</span>
      )}
      {node.more && <span className="text-muted">(more not shown)</span>}
      {parentId && (onEdit || onRemove) && (
        <RowMore name={`${node.part_number} ${node.name || ""}`.trim()}
                 actions={[onEdit && { id: "edit", label: "Edit…", onSelect: () => onEdit({ parentId, node }) }]}
                 deleteLabel="Remove from structure…" onDelete={onRemove && (() => onRemove({ parentId, node }))} />
      )}
    </>
  );
};

// A structure tree, opened two levels down to start with (Expand all / Collapse all over it;
// collapsed, the first level below the top still shows).
// With onEdit / onRemove, each line (below the top) can be changed from here. A row's key is
// its path of part ids, so a part used in two assemblies opens and closes in each.
export function StructureTree({ tree, onEdit, onRemove, showTop = true }) {
  const nodes = showTop ? [tree] : tree.children || [];
  // The part a line sits in: the id before its own in its key (the tree's top when it isn't shown).
  const parentOf = (key) => {
    const ids = key.split("/");
    return ids.length > 1 ? ids[ids.length - 2] : showTop ? null : tree.id;
  };
  return (
    <NestedList nodes={nodes} label={`Structure of ${tree.part_number}`} getText={(n) => n.part_number}
                defaultOpen={showTop ? 3 : 2} controls collapsedLevel={showTop ? 2 : 1}
                renderRow={structureRow({ onEdit, onRemove, parentOf })} />
  );
}

// ---- quantities rolled up ------------------------------------------------------------------

// On a product's design (`design`) it's the bill of materials only: how many go
// into one, with no stock (on hand) and nothing installed (a design isn't operated).
// design: a product's (its page has no stock), with `designId` its top position: the file then says
// what its planned tasks use of each part in a year.
export function RollupCard({ structure, design = false, designId = null, rev = "" }) {
  const [every, setEvery] = useState(false);
  const [failed, setFailed] = useState(null);
  const save = async () => {
    setFailed(null);
    try {
      const tasks = designId ? (await getTaskTable({ position_id: designId })).tasks : null;
      saveText(partsCsv(structure, tasks), exportFilename(structure.part.part_number, { what: "Parts list", rev }));
    } catch (e) {
      setFailed(e.message);
    }
  };
  const rows = (structure.rollup || []).filter((r) => every || r.lowest);
  const installed = !design && structure.items > 0;
  return (
    <Panel.Section title="Quantities rolled up" headingLevel={2} page aside={<><Checkbox className="text-muted" checked={every} onChange={(e) => setEvery(e.target.checked)} label="Every level" />
      <button type="button" className="secondary sm" onClick={save}>Export CSV</button></>}>
      {failed && <InlineError>{failed}</InlineError>}
      <p className="text-muted">
        How many of each part go into one {structure.part.part_number}, multiplied down the tree (an SRU inside an LRU
        counts by both quantities). {every ? "Every part below it." : "The lowest level only: tick Every level for assemblies and replaceable units too."}
      </p>
      <div className="maint-scroll"><table className="table">
        <thead><tr><th>Part number</th><th>Part</th><th>Level</th><th>In one</th>
          {installed && <th>Installed ({structure.items} {structure.items === 1 ? "item" : "items"})</th>}
          {!design && <th>On hand</th>}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td><Link to={partLink(r.id)}>{r.part_number}</Link></td>
              <td>{r.name}</td>
              <td className="text-muted sm">{r.level || "—"}</td>
              <td>{qtyNumber(r.total)} {r.unit && r.unit !== "each" ? r.unit : ""}</td>
              {installed && <td>{qtyNumber(r.installed)}</td>}
              {!design && <td className="text-muted sm">{qtyNumber(r.on_hand)}</td>}
            </tr>
          ))}
        </tbody>
      </table></div>
    </Panel.Section>
  );
}

// ---- where used --------------------------------------------------------------------------

export function WhereUsedCard({ used }) {
  const tasks = used.tasks || [];
  const nothing = !used.parents.length && !used.positions.length && !used.items.length && !tasks.length;
  return (
    <Panel.Section title="Where used" headingLevel={2} page>
      {nothing ? <EmptyState inline>Not in any other part's structure, on any position's parts list, in any task's spares, or fitted anywhere.</EmptyState> : (
        <>
          {used.parents.length > 0 && (
            <Section className="ruled" title="In these parts">
              <ul className="maint-list">
                {used.assemblies.map((a) => (
                  <li key={a.id}>
                    <Link to={partLink(a.id)}>{a.part_number}</Link> {a.name}
                    {a.level && <> <span className="maint-badge">{a.level}</span></>}
                    <span className="text-muted"> · {qtyNumber(a.total)} in one{a.direct ? "" : " (further up)"}
                      {a.direct && (used.parents.find((p) => p.id === a.id)?.ref) ? ` · ${used.parents.find((p) => p.id === a.id).ref}` : ""}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {tasks.length > 0 && (
            <Section className="ruled" title="Tasks that use it" count={used.tasks_total}>
              <ul className="maint-list">
                {tasks.map((t) => (
                  <li key={t.id}>
                    <Link to={taskPath(t)}>{t.name}</Link>
                    <span className="text-muted"> · {[...t.on.path, t.on.name].join(" › ")} · {qtyNumber(t.quantity)} each time
                      {t.failure_modes.length > 0 && ` · for ${t.failure_modes.map((m) => m.text).join(", ")}`}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {used.positions.length > 0 && (
            <Section className="ruled" title="Positions">
              <ul className="maint-list">
                {used.positions.map((p, i) => (
                  <li key={`${p.position.id}-${p.how}-${i}`}>
                    <Link to={`/asset-register/positions/${p.position.id}`}>{p.position.name}</Link>
                    {p.position.path.length > 0 && <span className="text-muted"> · {p.position.path.join(" › ")}</span>}
                    <span className="text-muted"> · {p.how === "fitted"
                      ? <>fitted: <Link to={`/asset-register/items/${p.item.id}`}>{p.item.name}{p.item.serial ? ` ${p.item.serial}` : ""}</Link></>
                      : `on its parts list (${p.role}, ${qtyNumber(p.quantity)} a job)`}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {used.items.length > 0 && (
            <Section className="ruled" title="Items" count={used.counts.items}>
              <ul className="maint-list">
                {used.items.map((it) => (
                  <li key={it.id}>
                    <Link to={`/asset-register/items/${it.id}`}>{it.name}</Link>
                    {it.serial && <span className="text-muted"> · {it.serial}</span>}
                    <span className="text-muted"> · {it.fitted_to ? `fitted to ${it.fitted_to.name}` : it.location || "not fitted"}
                      {!it.linked && " · its part number typed in, not linked"}</span>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </>
      )}
    </Panel.Section>
  );
}

// ---- changing a structure ---------------------------------------------------------------

// Add a line to a part's structure (line: null), or change one ({parentId, node}). A part the catalogue
// hasn't got is made here, as on a position's parts list (PartForms.jsx).
export function ComponentModal({ part, line, onClose, onDone }) {
  const [catalogue, setCatalogue] = useState(null);
  const [childId, setChildId] = useState("");
  const [qty, setQty] = useState(line ? qtyNumber(line.node.qty) : "1");
  const [ref, setRef] = useState(line?.node.ref || "");
  const [fresh, setFresh] = useState(BLANK_PART);
  const made = useRef(null); // the new part once it's in the catalogue, so a second try doesn't make it again
  useEffect(() => {
    if (!line) listMaintenanceParts().then((d) => setCatalogue(d.parts)).catch(() => setCatalogue([]));
  }, [line]);
  const options = (catalogue || []).filter((p) => p.id !== part.id && !(part.components || []).some((c) => c.id === p.id));
  const making = !line && childId === NEW_PART;
  const missing = (line ? null : making ? newPartMissing(fresh) : childId ? null : "Choose the part that goes in it.")
    || (Number(qty) > 0 ? null : "Say how many, more than 0.");
  const submit = async () => {
    if (line) return onDone(await updatePartComponent(line.parentId, line.node.id, { quantity: qty, ref }));
    if (making) made.current = made.current || await createNewPart(fresh);
    return onDone(await addPartComponent(part.id, { childId: making ? made.current.id : childId, quantity: qty, ref }));
  };
  return (
    <FormModal title={line ? `${line.node.part_number} in ${line.parentId === part.id ? part.part_number : "its assembly"}`
                             : `Add a part to ${part.part_number}`}
               submitLabel={line ? "Save" : "Add"} canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={submit}>
      {!line && (
        <Field label="Part">
          {catalogue === null ? <Loading inline /> : (
            <Select autoFocus value={childId} onChange={(e) => setChildId(e.target.value)}>
              <option value="">Choose…</option>
              <option value={NEW_PART}>New part…</option>
              {options.map((p) => <option key={p.id} value={p.id}>{p.part_number} {p.name}{p.level ? ` (${p.level})` : ""}</option>)}
            </Select>
          )}
        </Field>
      )}
      {making && <NewPartFields part={fresh} onChange={setFresh} />}
      <Field label={`How many in one ${part.part_number}`}>
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={qty} onChange={(e) => setQty(e.target.value)} />
      </Field>
      <Field label="Reference" optional>
        <TextInput value={ref} placeholder="e.g. B1, B2 (a designator or position in the assembly)" onChange={(e) => setRef(e.target.value)} />
      </Field>
      {!line && <p className="text-muted">A part can't go inside one it's already inside: that would make a loop.</p>}
    </FormModal>
  );
}

export async function removeLine(line) {
  return removePartComponent(line.parentId, line.node.id);
}

// A part's indenture level, from the workspace's list.
export function LevelModal({ part, onClose, onDone }) {
  const [levels, setLevels] = useState(null);
  const [level, setLevel] = useState(part.level || "");
  useEffect(() => {
    getPartLevels().then((d) => setLevels(d.levels)).catch(() => setLevels([]));
  }, []);
  return (
    <FormModal title={`Indenture level of ${part.part_number}`} submitLabel="Save" onClose={onClose}
               onSubmit={async () => onDone(await setPartLevel(part.id, level))}>
      <Field label="Level">
        <Select autoFocus value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">None</option>
          {(levels || []).map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
        </Select>
      </Field>
      <p className="text-muted">Where it sits in a structure: a system, an assembly, a line-replaceable unit… The list is the
        workspace's own{partsShown() ? <>: change it from the <Link to={partsPath()}>Parts page</Link></> : ""}.</p>
    </FormModal>
  );
}

// The workspace's indenture level list: rename (the parts at a level follow), add,
// reorder, and remove one no part is at.
export function LevelsModal({ onClose, onDone }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    getPartLevels().then((d) => setRows(d.levels.map((l) => ({ was: l.name, name: l.name, parts: l.parts }))))
      .catch(() => setRows([]));
  }, []);
  const set = (i, name) => setRows(rows.map((r, j) => (j === i ? { ...r, name } : r)));
  const move = (i, by) => {
    const next = [...rows];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    setRows(next);
  };
  const submit = async () => {
    const kept = rows.filter((r) => r.name.trim());
    const renamed = Object.fromEntries(kept.filter((r) => r.was && r.was !== r.name.trim()).map((r) => [r.was, r.name.trim()]));
    onDone(await setPartLevels(kept.map((r) => r.name.trim()), renamed));
  };
  return (
    <FormModal title="Indenture levels" submitLabel="Save" canSubmit={!!rows?.some((r) => r.name.trim())}
               missing={!rows ? "Reading the levels…" : rows.some((r) => r.name.trim()) ? null : "Name at least one level."}
               onClose={onClose} onSubmit={submit}>
      <p className="text-muted">Top first. Rename a level and the parts at it follow. A level parts are at can't be removed.</p>
      {rows === null ? <Loading /> : (
        <ol className="maint-levels">
          {rows.map((r, i) => (
            <li key={i}>
              <TextInput aria-label={`Level ${i + 1}`} value={r.name} maxLength={60} onChange={(e) => set(i, e.target.value)} />
              <span className="text-muted">{r.parts ? `${r.parts} part${r.parts === 1 ? "" : "s"}` : ""}</span>
              <Button variant="link" size="sm" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</Button>
              <Button variant="link" size="sm" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</Button>
              <Button variant="link" size="sm" disabled={r.parts > 0} aria-label={`Remove ${r.name || "this level"}`}
                      title={r.parts > 0 ? "Parts are at this level" : "Remove"} onClick={() => setRows(rows.filter((_, j) => j !== i))}>×</Button>
            </li>
          ))}
        </ol>
      )}
      {rows && <button className="secondary" onClick={() => setRows([...rows, { was: null, name: "", parts: 0 }])}>Add a level</button>}
    </FormModal>
  );
}

// ---- importing a BOM -----------------------------------------------------------------------

const FIELD_NAMES = {
  parent: "parent part number", part_number: "part number", quantity: "quantity", name: "nomenclature",
  level: "indenture level", bom_level: "BOM level", manufacturer: "manufacturer", ref: "reference",
};

export function ImportBomModal({ onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [preview, setPreview] = useState(null);
  const [byDepth, setByDepth] = useState(false);
  const { chooseSheet, modal } = useSpreadsheet();
  const pick = async (f) => {
    setPreview(null); setSheet(null); setFile(null); setByDepth(false);
    if (!f) return;
    if (isSpreadsheetFile(f)) {
      const choice = await chooseSheet(f);
      if (!choice) return;
      setSheet(choice);
    }
    setFile(f);
  };
  const send = (dryRun, levelsByDepth = byDepth) =>
    importBom(file, { dryRun, sheet: sheet?.sheet, headerRow: sheet?.headerRow, levelsByDepth });
  const nameByDepth = async (on) => {  // checked again with the names, so the preview shows them
    setByDepth(on);
    try { setPreview(await send(true, on)); } catch { setPreview(null); }
  };
  return (
    <>
      <FormModal title="Import a BOM" submitLabel={preview?.ok ? "Import" : "Check it"} canSubmit={!!file} missing={file ? null : "Choose the file with your bill of materials."} onClose={onClose}
                 onSubmit={async () => (preview?.ok ? onDone(await send(false)) : setPreview(await send(true)))}>
        <p className="text-muted">
          A bill of materials as CSV or Excel, one row per line: the parent's part number (NHA), the part number that goes
          in it (PN), the quantity, and optionally nomenclature, indenture level, manufacturer and reference. An indented
          BOM works too: rows in tree order with a level instead of a parent (0/1/2, .1/..2, 1.1.2 or an LCN). Parts are
          matched by part number and missing ones are created. Every row is checked first; if any is wrong, nothing is
          imported. Running the same file again changes nothing.
        </p>
        <Field label="File"><input type="file" accept={`.csv,${SPREADSHEET_ACCEPT}`} onChange={(e) => pick(e.target.files[0] || null)} /></Field>
        {sheet && <p className="text-muted">Sheet {sheet.sheet}{sheet.headerRow ? `, headers in row ${sheet.headerRow}` : ""}.</p>}
        {preview && (
          <>
            <p>{bomImportSummary(preview)}</p>
            {preview.format && <p className="text-muted">Read as: {bomFormatText(preview)}</p>}
            {bomIsIndented(preview) && (
              <Checkbox className="text-muted" checked={byDepth} onChange={(e) => nameByDepth(e.target.checked)}
                        label={<>Name each part's indenture level by its depth, from this workspace's list (a part's own indenture
                          level column still wins)</>} />
            )}
            <p className="text-muted">Columns: {Object.entries(preview.columns).map(([f, c]) => `${FIELD_NAMES[f] || f} = "${c}"`).join("; ")}.</p>
            {preview.errors.length > 0 && (
              <ul className="maint-list">{preview.errors.map((e, i) => <li key={i} className="maint-overdue">{e.row ? `Row ${e.row}: ` : ""}{e.error}</li>)}</ul>
            )}
            {preview.conflicts.length > 0 && (
              <ul className="maint-list">{preview.conflicts.map((x, i) => <li key={i} className="text-muted">{x.part_number}, {x.field}: {x.why}</li>)}</ul>
            )}
          </>
        )}
      </FormModal>
      {modal}
    </>
  );
}

// ---- positions from a structure ----------------------------------------------------------

export function PositionsFromStructureModal({ structure, onClose, onDone }) {
  const [positions, setPositions] = useState(null);
  const [parentId, setParentId] = useState(null);
  const found = levelsIn(structure.tree, structure.indenture_levels);
  const [every, setEvery] = useState(found.length === 0);
  const [chosen, setChosen] = useState(new Set(found));
  const [preview, setPreview] = useState(null);
  useEffect(() => {
    getMaintenanceOverview().then((d) => setPositions(flatten(d.tree))).catch(() => setPositions([]));
  }, []);
  const opts = (dryRun) => ({ parentId, levels: every ? null : found.filter((l) => chosen.has(l)), dryRun });
  const flip = (l) => { const n = new Set(chosen); n.has(l) ? n.delete(l) : n.add(l); setChosen(n); setPreview(null); };
  return (
    <FormModal title={`Positions from ${structure.part.part_number}`} submitLabel={preview ? "Create positions" : "Check it"}
               canSubmit={every || chosen.size > 0} missing={every || chosen.size ? null : "Tick at least one level."} onClose={onClose}
               onSubmit={async () => (preview ? onDone(await positionsFromStructure(structure.part.id, opts(false)))
                 : setPreview(await positionsFromStructure(structure.part.id, opts(true))))}>
      <p className="text-muted">Turns the structure into positions: one for each part and each one of its quantity (Pump unit 1,
        Pump unit 2), tagged with the line's references, each with its part as the replacement part. Positions already there
        with the same name are used again.</p>
      <Field label="Under">
        {positions === null ? <Loading inline />
          : <PositionPicker positions={positions} value={parentId} onChange={(v) => { setParentId(v); setPreview(null); }} />}
      </Field>
      <fieldset className="maint-fieldset">
        <legend>Which levels become positions</legend>
        <Radio checked={every} onChange={() => { setEvery(true); setPreview(null); }} label="Every part" />
        {found.length > 0 && (
          <Radio checked={!every} onChange={() => { setEvery(false); setPreview(null); }} label="Only these levels:" />
        )}
        {!every && (
          <div className="maint-row mt-1">
            {found.map((l) => (
              <Checkbox key={l} checked={chosen.has(l)} onChange={() => flip(l)} label={l} />
            ))}
          </div>
        )}
        {!every && <p className="text-muted">A part at another level (or none) is passed through: what's inside it comes in under the position above.</p>}
      </fieldset>
      {preview && (
        <>
          <p>{positionsPlanSummary(preview)}</p>
          <ul className="maint-list">
            {preview.positions.slice(0, 40).map((r, i) => (
              <li key={i} className={r.new ? undefined : "text-muted"}>{r.path}{r.tag && <span className="text-muted"> · {r.tag}</span>}
                {!r.new && " (already there)"}</li>
            ))}
          </ul>
          {preview.positions.length > 40 && <p className="text-muted">and {preview.positions.length - 40} more.</p>}
        </>
      )}
    </FormModal>
  );
}

// ---- an item's part, read-only -------------------------------------------------------------

// On an item's page: its part's structure, when the part has one.
export function ItemPartStructureCard({ part }) {
  const [structure, setStructure] = useState(null);
  useEffect(() => {
    if (part?.id) getPartStructure(part.id).then(setStructure).catch(() => setStructure(null));
  }, [part?.id]);
  if (!structure || !(structure.tree.children || []).length) return null;
  return (
    <Panel.Section title="What it's made of" headingLevel={2} page aside={<><Link to={partLink(part.id)}>{part.part_number}'s structure</Link></>}>
      <p className="text-muted">As designed: the structure of its part, {part.part_number}. Change it on the part's page.</p>
      <StructureTree tree={structure.tree} showTop={false} />
    </Panel.Section>
  );
}
