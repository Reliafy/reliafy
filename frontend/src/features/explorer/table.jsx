// The table the Explorer hands TreePane.
import { useEffect } from "react";
import { modesUnder } from "../../explorerFmea.js";
import { dragBlock, dragSource } from "../../rcmDrag.js";
import { ColumnChooser, EDITABLE } from "../../components/RcmWorksheet.jsx";
import { firstToDecide, tableCols, usualCols, withTableCols } from "../../explorerRcm.js";
import { COLUMN, tasksOf } from "../../rcmWorksheet.js";
import {
  TREE_HEAD as FMEA_TREE_HEAD, anyDue, columnOffered as fmeaColumn, columnsOffered as fmeaColumns, nextSort, phoneLine as fmeaPhoneLine, scoredWords,
  tableCols as fmeaTableCols, usualCols as fmeaUsualCols, withTableCols as withFmeaCols,
} from "../../fmeaWorksheet.js";
import { explorerCmms } from "../../explorerTabs.js";
import { IMPORT_SHEET } from "../../rcmImport.js";
import { openGuide } from "../../components/HelpButton.jsx";
import { HELP_FMEA, FMEA_ROLLUP_COLS } from "./pieces.js";

// The RCM and FME(C)A tabs' columns, and whether something fills the table's room (`wideDetails`).
export function buildColumns(scope) {
  const {
    phone, narrow, wide, fmeaOn, rcmOn, missionTabOn, tasksOn, opsOn, sheetFor, rprefs, fprefs, pkgPane, pmissions, linkedEvidence, display,
    panePosition, paneKind, wideOn, posRow, panel,
  } = scope;

  // The RCM tab: the table's columns beside the tree, the heading over them,
  // and the details of the function, failure or mode picked.
  // The Evidence check column only once evidence is linked somewhere (or as
  // chosen in the Columns menu). A window under 1400 px: fewer usual columns
  // (no Interval, folded into the Task cell, nor Evidence check), so the table
  // fits beside the tree; its columns narrow to fit too (TreePane). A row's details open beside it: the
  // columns they don't already say (tableCols `beside`).
  // The FME(C)A tab: the worksheet's columns (fmeaWorksheet.js), remembered apart from the RCM's.
  const shownCols = fmeaOn ? fmeaTableCols(fprefs, { narrow, wide, due: anyDue(display) }) : tableCols(rprefs, linkedEvidence, { narrow, beside: rcmOn && panel && !phone });
  const colMap = fmeaOn ? fmeaColumn() : COLUMN;
  const prefsW = fmeaOn ? fprefs.widths : rprefs.widths;
  // The details expanded (a wide screen, the details shown): only the tree column beside them.
  // The fit or the prediction open (a wide screen): the same, it in the table's room.
  // On the Operations tab the operating plan is the position's details: beside the table, not across it.
  // The Missions tab on a position with no missions here or below: its landing state fills the table
  // area (what a mission is for, New mission…, Read the guide), as a section page's empty state does.
  // Not on a phone, where the tree is the screen (EmptyState): there the row's ⋯ menu has New mission….
  const missionsLanding = missionTabOn && !phone && !panePosition && !!pmissions.links && posRow?.type === "pos"
    && (display.rows.get(posRow.key)?.mall?.missions || 0) === 0;
  // The import open on the tab it belongs to (another tab closes it).
  const importOn = !!sheetFor && (sheetFor.mode === "plan" ? tasksOn : rcmOn);
  const paneWide = ((!!panePosition && !(opsOn && paneKind === "plan")) || (tasksOn && !!pkgPane) || missionsLanding || importOn) && !phone;
  const wideDetails = wideOn || paneWide;
  const cols = wideDetails ? [] : shownCols.map((id) => colMap[id]).filter(Boolean);
  const widths = {};
  for (const c of cols) widths[c.id] = prefsW[c.id] ?? c.width;
  // The Columns menu is about the table on its own, not what gives way to a row's details.
  const colsChoice = fmeaOn ? shownCols : tableCols(rprefs, linkedEvidence, { narrow });
  Object.assign(scope, { shownCols, colsChoice, missionsLanding, importOn, wideDetails, cols, widths });
}

// The table TreePane draws on this tab (the RCM's and FME(C)A's own is built here), the message, and the RCM's heading menu and column chooser.
export function useExplorerTable(scope) {
  const {
    phone, narrow, wide, tab, fmeaOn, rcmOn, measOn, setPanel, detailsHeading, modelsOn, missionTabOn, tasksOn, opsOn, tableOn, data, frame, colsOpen, setColsOpen, rcm,
    display, setSheetFor, setRcmFocus, editing, setEditing, setDeciding, rprefs, setRprefs, message, setMessage, setFprefs, fsort, setFsort, excel, picked,
    whole, shownWidth, selPos, reveal, pickMany, beginDrag, drag, exportRcm, exportExcel, commit, commitMany, openItem, openPrint, nothing, what, row, posRow,
    shownCols, colsChoice, wideDetails, cols, widths, measTable, modelTable, missionTable, taskTable, opsTable, viewOnly,
  } = scope;
  const table = opsOn ? opsTable : measOn ? measTable : modelsOn ? modelTable : missionTabOn ? missionTable : tasksOn ? taskTable : rcmOn ? {
    cols, widths, treeW: shownWidth, total: shownWidth + cols.reduce((t, c) => t + widths[c.id], 0), expanded: wideDetails,
    foldInterval: !fmeaOn && !shownCols.includes("interval"),
    intervalW: rprefs.widths.interval ?? COLUMN.interval.width,
    // Which tab's table this is: its chips, its tree column's heading, its
    // name for screen readers, the phone's second line, and the column sorted by.
    tab, fmea: fmeaOn, what, treeHead: fmeaOn ? FMEA_TREE_HEAD : null,
    phoneLine: fmeaOn ? fmeaPhoneLine : null,
    // The FME(C)A tab: a function's or position's "3 of 5 scored" across its
    // text columns (a wide screen), not under Cause.
    rollup: fmeaOn ? { ids: FMEA_ROLLUP_COLS, text: (cr) => scoredWords(cr.sum) } : null,
    sort: fmeaOn ? fsort : null, onSort: fmeaOn ? (col) => setFsort((s) => nextSort(s, col)) : null,
    editing, readOnly: !!viewOnly,
    canEditName: (r) => !viewOnly && EDITABLE.has(r.type),
    onEdit: (key, col) => { scope.holdPanel(); setRcmFocus(key); setEditing({ key, col }); },
    // The FME(C)A tab, a worksheet to fill in: a click on a cell of the row already picked edits it, and
    // cells copied from a sheet paste across the row.
    clickEdits: fmeaOn, onPasteRow: fmeaOn && !viewOnly ? commitMany : null,
    onCommit: commit, onCancel: () => setEditing(null), onLost: (why) => scope.say(why, "error"), onDecision: (r) => setDeciding(r),
    // "2 to decide" on a row above: down to the first failure mode with no decision, its details beside it.
    onToDecide: async (key) => {
      if (!(await scope.leaveTask())) return;
      const at = firstToDecide(whole, key);
      if (!at) return;
      reveal(at);
      setPanel(true);
      setTimeout(() => detailsHeading.current?.focus({ preventScroll: true }), 0);
    },
    // A double-click on a function, standard, failure or mode (on its name, not on a cell edited in place): its details, expanded.
    onOpen: openItem,
    // A decision's linked notes (evidence "working") in the table: the function is picked and its
    // details open with its notes and rationale in full.
    onNotes: (r) => scope.openNotes(r.type === "std" ? r.ref.function_id : r.key),
    onGoto: (key) => reveal(key),
    // The position picked, when it has no functions yet: its row says how to start.
    hint: !wideDetails && rcm?.positions && posRow?.type === "pos" && !posRow.rcmKids && !(fmeaOn && modesUnder(whole, posRow.key).length) ? posRow.key : null,
    // Drag and drop (a wide screen): which rows move, the mark on the row
    // under the pointer, the failure modes picked to move together.
    drag: rcm && !phone && !fmeaOn && !viewOnly ? {
      begin: beginDrag,
      canDrag: (r) => !!dragSource(whole, r.key),
      block: (r) => dragBlock(r),
      taskOf: (r) => tasksOf(r.ref).find((t) => t.id) || null,
      picked,
      onPickMany: pickMany,
      over: drag?.key ? { key: drag.key, zone: drag.zone, state: drag.verdict?.state, copy: drag.src.kind === "copy" } : null,
      // A copy leaves its row where it is: never shown as moving.
      dragging: drag ? new Set(drag.src.kind === "task" || drag.src.kind === "copy" ? [] : drag.src.keys) : null,
    } : null,
  } : null;
  const msg = message && (
    <p className={"tt-msg " + message.tone + (message.long ? " is-long" : message.action ? " has-act" : "")} role="status" title={message.text}>
      {message.long ? <span className="tt-msg-t">{message.text}</span> : message.text}
      {message.action && <>{" "}<button type="button" className="link tt-msg-act" onClick={() => { const a = message.action; setMessage(null); a.onSelect(); }}>{message.action.label}</button></>}
    </p>
  );
  // The panel's heading and tabs, in the two slim rows over the tree on both
  // tabs (a wide screen): the same elements on each, so nothing in them is
  // drawn afresh and the focus stays on the tab picked.
  const summaryRow = !tableOn && data && !nothing ? row : null;
  // The RCM and FME(C)A tabs' "…": the worksheet in and out, the column
  // chooser (it hangs under the heading's controls), and the FME(C)A's print
  // view and guide. Adding a function is the position's row menu (and the RCM
  // position panel's button).
  const rcmMenu = rcmOn && posRow?.type === "pos" ? [
    // The worksheet's import brings in the RCM's decisions too: with the rest of Maintenance only.
    explorerCmms() && { ...IMPORT_SHEET, onSelect: () => setSheetFor({ id: posRow.key, name: posRow.ref.name }) },
    { id: "export-csv", label: "Export CSV", onSelect: () => exportRcm(posRow) },
    fmeaOn && excel && { id: "export-excel", label: "Export Excel", onSelect: () => exportExcel(posRow) },
    !phone && { id: "columns", label: "Columns…", onSelect: () => setColsOpen(true) },
    fmeaOn && { id: "print", label: "Print view", onSelect: () => openPrint(posRow.key) },
    fmeaOn && { id: "guide", label: "Read the guide", onSelect: () => openGuide(HELP_FMEA.guide) },
  ].filter(Boolean) : [];
  const moreButton = () => frame.current?.querySelector(".tt-headslot .ovm-trigger");
  const columns = colsOpen && !phone && (fmeaOn ? (
    <ColumnChooser open cols={shownCols} usual={fmeaUsualCols({ narrow, wide, due: anyDue(display) })} columns={fmeaColumns()}
                   onCols={(next, o) => setFprefs((p) => withFmeaCols(p, next, o))}
                   onClose={() => setColsOpen(false)} returnFocus={moreButton} />
  ) : (
    <ColumnChooser open cols={colsChoice} usual={usualCols({ narrow })}
                   onCols={(next, o) => setRprefs((p) => withTableCols(p, next, colsChoice, o))}
                   onClose={() => setColsOpen(false)} returnFocus={moreButton} />
  ));
  // Another tab or position: the chooser closes (it was for that table).
  useEffect(() => setColsOpen(false), [tab, selPos, phone, setColsOpen]);
  Object.assign(scope, { table, msg, summaryRow, rcmMenu, moreButton, columns });
}
