// The Explorer's Measurements tab: its actions, table, heading menu and details.
import { useMemo } from "react";
import { MEAS_TABLE_COLS, MEAS_TREE_HEAD, MeasCell, MeasSide, measPhoneRow, retireMeasurement } from "../../components/MeasurementTable.jsx";
import { isMeasRow, measAddActions, rollupText as measRollup } from "../../explorerMeasurements.js";
import { measColumns as measColumnsFor, measurementsCsv } from "../../measurementsTable.js";
import { exportFilename } from "../../rcmImport.js";
import { saveText } from "../../sparesPlan.js";
import { ColumnChooser } from "../../components/RcmWorksheet.jsx";
import { liveKids } from "../../treeRowMenu.js";
import { useViewOnly } from "../../components/MaintenanceDoor.jsx";
import { TREE_ONLY_TABS } from "../../explorerTabs.js";
import { designRev as revisionOf, isDesignScope } from "../../products.js";

// What a measurement row's menu does (and `viewOnly`, `designScope` and `kids`, which the other tabs' menus read).
export function useMeasurementActions(scope) {
  const { root, tab, phone, data, detailsHeading, setMeasModal, confirm, setExpanded, say, meas, pick } = scope;

  // Why nothing on this tab can be changed: a team that's view only, or a plan that ended (the tree and its
  // failure reports can still be changed then).
  const viewOnly = useViewOnly({ tree: TREE_ONLY_TABS.has(tab) });
  const designScope = isDesignScope(data, root);
  const designRev = revisionOf(data, root);
  const kids = useMemo(() => liveKids(data?.positions), [data]);
  // A measurement row's ⋯ (the Measurements tab).
  // A measurement row's details spread across the table, the tree kept (as an
  // RCM row's double-click, its Open and Enter do): a double-click on its name,
  // Open in its ⋯, or Enter on it. Esc (or Back to table) puts them beside it again.
  const openMeas = (key) => {
    pick(key, { go: true });
    if (!phone) setExpanded(true);
    setTimeout(() => detailsHeading.current?.focus(), 0);
  };
  // Adding under a position (its row's menu, or the heading's "…": explorerMeasurements.js measAddActions).
  const measAdd = (r, id) => {
    const target = { kind: "position", id: r.key };
    if (id === "add-counter") setMeasModal({ kind: "add", target, preset: "counter" });
    else if (id === "add-point") setMeasModal({ kind: "add", target, preset: "condition" });
    else if (id === "add-setting") setMeasModal({ kind: "add", target, preset: "setting" });
    else if (id === "add-consumable") setMeasModal({ kind: "consumable", position: { id: r.key, name: r.ref.name || "(no name)" } });
    else if (id === "add-channel") setMeasModal({ kind: "channel", target });
  };
  const measAction = (r, id) => {
    if (id.startsWith("add-")) return measAdd(r, id);
    const row = r.ref.row;
    if (id === "page" || id === "bands") openMeas(r.key);
    else if (id === "record") setMeasModal({ kind: "read", item: row.item });
    else if (id === "use") setMeasModal({ kind: "use", item: row.item });
    else if (id === "meter") setMeasModal({ kind: "meter", item: row.item });
    else if (id === "limits") setMeasModal({ kind: "limits", item: row.item });
    else if (id === "move") setMeasModal({ kind: "move", item: row.item });
    else if (id === "retire") retireMeasurement(confirm, row, (text) => { say(text); meas.load(); });
  };
  Object.assign(scope, { viewOnly, designScope, designRev, kids, openMeas, measAdd, measAction });
}

// The Measurements tab's table.
export function buildMeasurementTable(scope) {
  const { workOrders, measCols, meas, display, shownWidth, reveal, openMeas, wideDetails } = scope;
  // The Measurements tab's table: the tree, then Kind, Latest, State, Trend,
  // Next due and Record; a position's roll-up across them.
  const mcols = wideDetails ? [] : measColumnsFor(MEAS_TABLE_COLS, workOrders).filter((c) => measCols.includes(c.id));
  const mwidths = Object.fromEntries(mcols.map((c) => [c.id, c.width]));
  const measTable = {
    cols: mcols, widths: mwidths, treeW: shownWidth, total: shownWidth + mcols.reduce((t, c) => t + c.width, 0), expanded: wideDetails,
    tab: "measurements", what: "measurements", treeHead: MEAS_TREE_HEAD, readOnly: true,
    canEditName: () => false, onEdit: () => {}, onCommit: () => {}, onCancel: () => {}, onGoto: (key) => reveal(key),
    renderCell: (r, c) => (isMeasRow(r) ? <MeasCell r={r} col={c} onSaved={meas.patch} /> : null),
    onOpen: (key) => (isMeasRow(display.rows.get(key)) ? openMeas(key) : undefined),
    rollupOf: (r, isOpen) => (r.type === "pos" ? measRollup(r, isOpen) : null),
    phoneRow: (r, isOpen) => measPhoneRow(r, r.type === "pos" ? measRollup(r, isOpen) : ""),
    hint: null, drag: null,
  };
  Object.assign(scope, { measTable });
}

// The Measurements tab's heading menu and column chooser.
export function buildMeasurementMenu(scope) {
  const {
    workOrders, phone, measOn, tabMenu, colsOpen, setColsOpen, measCols, setMeasCols, panel, say, whole, focusRow, viewOnly, measAdd, posRow,
    moreButton,
  } = scope;
  // The Measurements tab's "…": add one of each kind on the position picked,
  // the columns, the CSV of everything under it; and the row picked's own
  // (Record a reading…, Edit limits…, Move…, from its details).
  const exportMeas = (r) => {
    const out = [];
    const walk = (k) => {
      const x = whole.rows.get(k);
      if (!x) return;
      if (isMeasRow(x)) out.push(x.ref.row);
      for (const c of x.kids) walk(c);
    };
    walk(r.key);
    saveText(measurementsCsv(out), exportFilename(r.ref.name, { what: "measurements" }));
    say("Downloaded the measurements as CSV.", "ok", { fade: true });
  };
  // The adds are the ones a position row's menu starts with (one list: measAddActions).
  const measMenu = measOn && posRow?.type === "pos" ? [
    ...measAddActions(posRow, { viewOnly }).map((a) => ({ ...a, title: a.reason, onSelect: () => measAdd(posRow, a.id.slice(5)) })),
    !phone && { id: "m-columns", label: "Columns…", onSelect: () => setColsOpen(true) },
    { id: "m-csv", label: "Export CSV", onSelect: () => exportMeas(posRow) },
    ...(isMeasRow(focusRow) && panel ? tabMenu || [] : []),
  ].filter(Boolean) : [];
  const measColumns = measOn && colsOpen && !phone && (
    <ColumnChooser open cols={measCols} usual={MEAS_TABLE_COLS.map((c) => c.id)} columns={measColumnsFor(MEAS_TABLE_COLS, workOrders)}
                   onCols={(next) => setMeasCols(next)} onClose={() => setColsOpen(false)} returnFocus={moreButton} />
  );
  Object.assign(scope, { measMenu, measColumns });
}

// A measurement row's details.
export function buildMeasurementSide(scope) {
  const {
    phone, measOn, data, detailsHeading, setTabMenu, panel, setPanel, meas, focusRow, expandDetails, collapseDetails, wideDetails, closeDetails,
  } = scope;
  // The Measurements tab with a row picked: its details beside the table (a sheet on a phone).
  const measRow = measOn && panel && isMeasRow(focusRow) ? focusRow : null;
  const measSide = measRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <MeasSide r={measRow} phone={phone} expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                onClose={closeDetails} headingRef={detailsHeading} onMenu={setTabMenu} onChanged={() => meas.load()}
                today={data?.today} />
    </div>
  ) : null;
  Object.assign(scope, { measSide });
}
