import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import EmptyState from "./ui/EmptyState.jsx";
import RowMenu from "./RowMenu.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ColumnFilter from "./ColumnFilter.jsx";
import TreeControlsMenu from "./TreeControlsMenu.jsx";
import { Chevron, Highlight, PinIcon } from "./OutlineBits.jsx";
import { NotesMark, Cell, CellEditor, LevelIcon, PhoneStatus, cellHint, cellTip, phoneLine } from "./RcmWorksheet.jsx";
import useOutlineNav from "./useOutlineNav.js";
import { pinsSkip, tailFor } from "../outlineTree.js";
import { arrangementsOffered, CHIP_MARK, PANE, chipsFor, TREE_ROW_MARKERS, clampWidth, markersOf, nextGutter, rowTag } from "../assetTree.js";
import { TASK_WITH_INTERVAL, cellRow, fitWidths, isRcmRow, opensWide, phonePositionLine } from "../explorerRcm.js";
import { isFullScreenKey } from "../fullScreen.js";
import { LEVEL_OF, NAME_COLUMN, ROLE } from "../rcmWorksheet.js";
import { pastedCells } from "../fmeaWorksheet.js";
import { isDeleteKey } from "../treeDelete.js";
import { isEditable, panelRowMore } from "../contextMenu.js";
import { areaMenu } from "../explorerMenu.js";
import { badge as redundancyBadge } from "../redundancy.js";
import "./RedundancyPane.css";
import "./TreeAsk.css";
import { formatCount } from "../format.js";
import ListSearch from "./ListSearch.jsx";
import Reason from "./ui/Reason.jsx";
import IconButton from "./ui/IconButton.jsx";

// The asset tree as a second-level menu beside the site menu: the outline
// (indent, arrow, name, at most three markers). Over it, two lines: the title
// and counts with the Positions / Locations switch (ArrangeSwitch) and « on
// the right; then the search box with the ⋯ menu beside it (TreeControlsMenu:
// the levels 1·2·3·4·All, Close everything, the Show only filters), the same
// on every tab. Adding is in the tree itself: a row's menu has New … inside,
// and a quiet last row (`addRow`) adds at the top level. Only the rows on
// screen are in the page, so a plant of thousands of positions scrolls and
// opens smoothly; the rows the first one sits inside stay pinned at the top.
// The keyboard follows the tree view pattern: ↑ ↓ Home End Page Up/Down, → ←
// to open, close or move to the child or parent, type to jump, Enter to go
// to the detail. Its edge drags to resize it; « folds it to a thin rail.
//
// With `table` (the Explorer's RCM tab) the same tree is the first column of
// one table: its rows go on into each position's functions, functional
// failures and failure modes (nested in the same tree), every row has the
// RCM's columns beside it and the column headers sit at the top. One scroll
// container, one set of rows, one selection; the tree column stays put when
// the table scrolls sideways.
//
// On a wide screen the frame is the same on both tabs, so switching tabs moves
// nothing but what's meant to change: the pane takes the page's width, with
// two slim rows over it (the tree's title, counts, switch and « beside the
// panel's heading; then the search box and ⋯ beside the panel's tabs), and under them the
// tree, as wide as the tree column, with the table's columns (the RCM tab) or
// the panel's page (`side`, the Summary tab) beside it. The same elements stay
// in the page across the tabs (the search box, the tree's scroll area, the
// heading, the tabs), so the scroll, the focus and what's open stay put.
//
// On a phone each row is two lines on the RCM tab (the name, then the RCM's
// main columns in words). Each row's actions (adding inside it,
// editing, deleting, deciding) are in its menu (`rowMenu`): right-click the
// row, press its ⋯ button (shown on hover and focus; always on a touch screen),
// or Shift+F10 / the Menu key on the focused row. `rowMenu.actions(r, {keyboard})`
// is told how the menu was opened: from the keyboard (Shift+F10, the Menu key)
// or with a pointer (right-click, the ⋯ button), so the page can offer the
// moves a drag does only where there's no dragging.
//
// A branch can be pinned (treePin.js): the tree then starts at that row. It
// says so without a row of its own: on a wide screen the tree's column header
// reads "Pinned: <name>" with a ✕ (Show everything) beside it; on a phone (no
// column header) the pinned row itself has the pin before its name and the ✕
// at its end. "Show whole tree" at the top of the ⋯ menu un-pins too.
// `branch`: {key, name, path, onUnpin} while one is; `branchNote`: a few words
// in the same place (the column header; the counts on a phone) when the page
// un-pinned to show something outside the branch.
//
// A row's Focus here / Focus › (treeRowMenu.js isolateItems) closes every
// other branch and opens that row; nothing is hidden. While it's on
// (`focused`: {name, onClear}) the tree column's header says "Focused: <name>"
// in an accent pill with a Clear focus button (on a phone, a line under the
// search box), and the ⋯ menu offers Clear focus too: what was open before, back.
//
// A question under a row (`ask`: {key, node}; the plain tree only): a gap a whole number of rows
// tall under that row, the rows after it moved down, with the page's question in it (TreeAsk.jsx:
// does a new look-alike position back up its sibling?). `fresh`: rows just added, marked.
//
// Presentational: the page (AssetExplorer) holds the state.

const HEAD_H = 30;
// A title longer than this (a product's name) goes on two smaller lines beside the arrangement switch.
const LONG_TITLE = 14;
// The tree column's header on the RCM tab: what its rows are.
// The table's vertical scrollbar (styled 12 px wide in AssetExplorer.css).
const SCROLLBAR_W = 12;
// Short, so it fits the tree column at 1280 px; the levels in full are its tooltip.
export const TREE_HEAD = "Function, standard, failure, mode or task";
const TREE_HEAD_TIP = "Function, performance standard, functional failure, failure mode or task";
// The soft shadow on a side of the table with more to scroll to: its width,
// and how far from the end it fades in.
const SHADE_W = 16;
const SHADE_FADE = 24;

// The table (the RCM tab, a wide screen) fitted to its pane: its columns
// narrowed (never below their least) so it scrolls sideways only when it
// must, and with the Interval column not shown, the interval in the Task cell.
// `room`: the scroll area's width inside its scrollbar (null: not measured yet).
function fitTable(table, room) {
  if (!table) return table;
  const fold = table.foldInterval && table.cols.some((c) => c.id === "task");
  const cols = fold ? table.cols.map((c) => (c.id === "task" ? TASK_WITH_INTERVAL : c)) : table.cols;
  // The Task cell with the interval in it takes the Interval column's room too.
  const base = fold ? { ...table.widths, task: table.widths.task + (table.intervalW || 0) } : table.widths;
  const mins = cols.some((c) => c.min) ? Object.fromEntries(cols.filter((c) => c.min).map((c) => [c.id, c.min])) : null;
  const widths = room == null ? base : fitWidths(cols.map((c) => c.id), base, room - table.treeW, mins);
  return { ...table, cols, widths, total: table.treeW + cols.reduce((t, c) => t + widths[c.id], 0) };
}

const ICON = {
  group: <path d="M2 4h12M2 8h12M2 12h8" strokeWidth="1.6" strokeLinecap="round" />,
  slot: <><rect x="2.5" y="2.5" width="11" height="11" rx="2.5" strokeWidth="1.5" /><circle cx="8" cy="8" r="2.3" fill="currentColor" stroke="none" /></>,
  emptyslot: <rect x="2.5" y="2.5" width="11" height="11" rx="2.5" strokeWidth="1.5" strokeDasharray="2 2" />,
  // An item class (the tree by Classes): a tag.
  cls: <><path d="M2.5 8.2V3.5a1 1 0 0 1 1-1h4.7a1 1 0 0 1 .7.3l4.8 4.8a1 1 0 0 1 0 1.4l-4.7 4.7a1 1 0 0 1-1.4 0L2.8 8.9a1 1 0 0 1-.3-.7z" strokeWidth="1.4" strokeLinejoin="round" /><circle cx="5.6" cy="5.6" r="1" fill="currentColor" stroke="none" /></>,
  loc: <><path d="M8 14s4.5-4.2 4.5-7.5a4.5 4.5 0 1 0-9 0C3.5 9.8 8 14 8 14z" strokeWidth="1.5" /><circle cx="8" cy="6.5" r="1.6" fill="currentColor" stroke="none" /></>,
  item: <path d="M8 1.8 14 5v6L8 14.2 2 11V5z M2 5l6 3.2L14 5M8 8.2v6" strokeWidth="1.4" strokeLinejoin="round" />,
};

// The Measurements tab's rows: what each measures, by its kind.
const MEAS_ICON = {
  condition: <><path d="M3 12a5 5 0 1 1 10 0" strokeWidth="1.5" strokeLinecap="round" /><path d="M8 12l2.6-3.4" strokeWidth="1.5" strokeLinecap="round" /></>,
  counter: <><rect x="2" y="4.5" width="12" height="7" rx="1.5" strokeWidth="1.4" /><path d="M5.5 6.8v2.4M8 6.8v2.4M10.5 6.8v2.4" strokeWidth="1.3" strokeLinecap="round" /></>,
  setting: <><path d="M4 2.5v11M8 2.5v11M12 2.5v11" strokeWidth="1.3" strokeLinecap="round" /><circle cx="4" cy="10" r="1.6" fill="currentColor" /><circle cx="8" cy="5.5" r="1.6" fill="currentColor" /><circle cx="12" cy="9" r="1.6" fill="currentColor" /></>,
  fed: <><path d="M2.5 9.5c1.5-3 3-3 4.5 0s3 3 4.5 0" strokeWidth="1.4" strokeLinecap="round" /><path d="M13.5 4.5v7" strokeWidth="1.4" strokeLinecap="round" /></>,
  channel: <><path d="M2 8h2l1.5-4 2 8 2-6 1.5 2H14" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></>,
  consumable: <><path d="M5 2.5h6M6 2.5v3L3.5 12a1.2 1.2 0 0 0 1.1 1.5h6.8a1.2 1.2 0 0 0 1.1-1.5L10 5.5v-3" strokeWidth="1.4" strokeLinejoin="round" /><path d="M5 9.5h6" strokeWidth="1.3" /></>,
};

// The Modelling tab's rows: a life curve, a repairable model's rising count, a wear path.
const MODEL_ICON = {
  life: <path d="M2.5 3c1.8 0 2.8 1.2 4 4s2.6 5.5 7 6" strokeWidth="1.5" strokeLinecap="round" />,
  repairable: <path d="M2.5 13.5h3v-3h3v-3h3v-4h2" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />,
  degradation: <><path d="M2.5 12.5 13.5 4" strokeWidth="1.5" strokeLinecap="round" /><path d="M2.5 4.5h11" strokeWidth="1.2" strokeDasharray="2 2" /></>,
  // A model's Strategy row: a target (the plan it aims at).
  strategy: <><circle cx="8" cy="8" r="5.5" strokeWidth="1.4" /><circle cx="8" cy="8" r="2" strokeWidth="1.4" /></>,
};

export function RowIcon({ r }) {
  // The Missions tab's rows: a route through phases (dots along a path).
  if (r.type === "mission") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M2.5 12.5c2-5 4-5 5.5-2.5s3.5 2.5 5.5-5" strokeWidth="1.4" strokeLinecap="round" />
        <circle cx="2.5" cy="12.5" r="1.3" fill="currentColor" /><circle cx="13.5" cy="5" r="1.3" fill="currentColor" />
      </svg>
    );
  }
  // A mission's phase: one stop along the route.
  if (r.type === "phase") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M2.5 8h11" strokeWidth="1.3" strokeLinecap="round" /><circle cx="8" cy="8" r="2.2" fill="currentColor" />
      </svg>
    );
  }
  // Under a phase: a covariate (a gauge needle: a value the phase sets) and a node status rule (a
  // block with a switch beside it: its state in the phase), told apart by shape, not colour.
  if (r.type === "mcov") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M2.5 11.5a5.5 5.5 0 0 1 11 0" strokeWidth="1.4" strokeLinecap="round" /><path d="M8 11.5 10.8 7" strokeWidth="1.4" strokeLinecap="round" />
        <circle cx="8" cy="11.5" r="1.1" fill="currentColor" stroke="none" />
      </svg>
    );
  }
  if (r.type === "mrule") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <rect x="1.8" y="4.5" width="6" height="7" rx="1.2" strokeWidth="1.4" />
        <rect x="9.5" y="6" width="5" height="4" rx="2" strokeWidth="1.3" /><circle cx="12.5" cy="8" r="1.1" fill="currentColor" stroke="none" />
      </svg>
    );
  }
  // The Maintenance tab's rows: a task (a spanner).
  if (r.type === "mtask") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M10.2 2.4a3.2 3.2 0 0 0-3.9 4.1L2.6 10.2a1.4 1.4 0 0 0 2 2l3.7-3.7a3.2 3.2 0 0 0 4.1-3.9l-1.9 1.9-1.6-.4-.4-1.6z" strokeWidth="1.3" strokeLinejoin="round" />
      </svg>
    );
  }
  // A work package (tasks done together on one visit): a box; one of its tasks listed under it is
  // the task's spanner. A Forecast row: rising bars; its lines a quiet dot.
  if (r.type === "mpkg") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M2.5 5.2 8 2.5l5.5 2.7v5.6L8 13.5l-5.5-2.7z" strokeWidth="1.3" strokeLinejoin="round" /><path d="M2.5 5.2 8 8l5.5-2.8M8 8v5.5" strokeWidth="1.2" strokeLinejoin="round" />
      </svg>
    );
  }
  if (r.type === "mpref") return <RowIcon r={{ ...r, type: "mtask" }} />;
  // A task's extra (its labour, a part, its cost: taskExtras.js): a quiet dot, as it's not a task.
  if (r.type === "mxtra") {
    return (
      <svg className="tp-ic tp-ic-meas tp-ic-extra" viewBox="0 0 16 16" width="14" height="14" fill="currentColor" stroke="none" aria-hidden="true">
        <circle cx="8" cy="8" r="1.6" />
      </svg>
    );
  }
  if (r.type === "mfc") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        <path d="M3.5 13V9.5M8 13V6.5M12.5 13V3.5M2 13.5h12" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
    );
  }
  if (r.type === "mfcl") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="currentColor" stroke="none" aria-hidden="true">
        <circle cx="8" cy="8" r="1.6" />
      </svg>
    );
  }
  if (r.type === "pmodel") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        {MODEL_ICON[r.ref.family] || MODEL_ICON.life}
      </svg>
    );
  }
  if (r.type === "meas") {
    return (
      <svg className="tp-ic tp-ic-meas" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
        {MEAS_ICON[r.ref.mkind] || MEAS_ICON.condition}
      </svg>
    );
  }
  // The "Not under a functional failure" and "No standard" headings take the
  // icon of what's under them.
  if (isRcmRow(r)) return <LevelIcon type={r.type === "unassigned" || r.type === "nofail" ? "fail" : r.type === "nostd" ? "std" : r.type} className="tp-ic" />;
  let kind = r.type;
  // A position is a position: the icon only says whether an item is fitted.
  // The lines icon is for the pane's own headings ("No home yet" and so on).
  if (r.type === "pos") kind = r.ref.item ? "slot" : "emptyslot";
  // A position above a place's positions, shown for context (assetTree.js VIA).
  if (r.ref?.via) kind = "emptyslot";
  return (
    <svg className="tp-ic" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" aria-hidden="true">
      {ICON[kind] || ICON.group}
    </svg>
  );
}

function Markers({ r, rcm, onGoto }) {
  if (!TREE_ROW_MARKERS) return null;
  const list = markersOf(r, { rcm });
  if (!list.length) return null;
  return (
    <span className="tp-mk">
      {list.map((m) => (
        // The ↑ n marker (a failure that causes ones above): a click goes up to
        // the first of them. Not a tab stop, as no marker is (the panel lists them).
        <span key={m.kind} className={`tp-mini ${m.kind}${m.inside ? " inside" : ""}${m.effect && onGoto ? " go" : ""}`} title={m.label}
              onClick={m.effect && onGoto ? (e) => { e.stopPropagation(); onGoto(m.effect); } : undefined}>
          <span aria-hidden="true">{m.text}</span>
          <span className="sr-only">{m.label}</span>
        </span>
      ))}
    </span>
  );
}

// Bold: the pane's own headings, the places, and an item with positions on it.
// A position above a place's own (VIA) is muted instead, the way a search's context rows are.
const heading = (r) => (r.type === "group" && !r.ref?.via) || r.type === "loc" || r.type === "cls" || (r.type === "item" && r.kids.length > 0);
const label = (r) => (isRcmRow(r) ? r.ref.text : r.ref.name) || "(no name)";

// What a row's menu is called, for screen readers: "Actions for Function: Pump water".
const menuLabel = (r) => `Actions for ${isRcmRow(r) ? `${LEVEL_OF[r.type]?.label}: ` : ""}${label(r)}`;

// The row's ⋯ button: the same menu as a right-click, for touch and for anyone
// who doesn't know to right-click. Not a tab stop (the row is; Shift+F10 opens
// the menu from it).
function MoreButton({ r, open, onMenu }) {
  return (
    <button type="button" className={"tt-more" + (open ? " open" : "")} tabIndex={-1} aria-haspopup="menu" aria-expanded={open}
            aria-label={menuLabel(r)} title="Actions (or right-click the row)"
            onDoubleClick={(e) => e.stopPropagation()}
            onClick={(e) => {
              e.stopPropagation();
              const b = e.currentTarget.getBoundingClientRect();
              // A click from the keyboard (Enter on it, a screen reader) has no pointer: detail 0.
              onMenu(r.key, { x: b.left, y: b.bottom + 2 }, { keyboard: e.detail === 0 });
            }}>
      <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
        <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
      </svg>
    </button>
  );
}

// Positions, Locations or Classes: the switch in the pane's heading (the shared
// SegmentedControl: Tab reaches the one on, ← → move and choose). With `locked`
// (the RCM and FME(C)A tabs are by position) it stays on show, greyed, and says
// why, so the heading looks the same on every tab.
export function ArrangeSwitch({ value, options, onChange, locked = null }) {
  return (
    <SegmentedControl size="sm" className="tp-arrange" label="Arrange by" value={value} disabled={locked || false}
                      onChange={(v) => { if (v !== value) onChange(v); }}
                      options={options.map((o) => ({ value: o.value, label: o.label, title: `${o.label}: ${o.title}` }))} />
  );
}

// What the RCM tab says on the row of the position picked when it has no
// functions yet: how to start (the position's row menu: Add function).
export const NO_FUNCTIONS = "No functions yet. Right-click the position (or press its ⋯) and choose Add function.";
const NO_FUNCTIONS_PHONE = "No functions yet. Tap ⋯ to add one.";

// A position's second line on a phone, on the RCM tab: its failure modes and those inside it.
function posLine(r, hint) {
  return hint ? NO_FUNCTIONS_PHONE : phonePositionLine(r);
}

// A reference row's tooltip: what it is and what a click does.
const causeTip = (r) => (r.ref.inside === false
  ? `${r.ref.text} (on ${r.ref.on}) isn't inside ${r.ref.effect_position || "this position"} any more, so it no longer counts. Click to go there; Unlink takes it off.`
  : `Caused by: ${r.ref.text} (on ${r.ref.on}). Click to go there.`);

// The tree's own part of a row: indent, arrow, icon, name, markers.
function TreeBit({ r, v, open, phone, query, rcm, pinRoot, onGoto, info = null }) {
  const has = r.kids.length > 0;
  const inner = r.kids.length;
  const indent = Math.min(v.depth, phone ? 8 : 30) * 14;
  const tag = rowTag(r);
  return (
    <>
      <span className="tp-indent" style={{ width: indent }} />
      {has ? (
        <span className={"tp-chev" + (open ? " open" : "")} aria-hidden="true"><Chevron /></span>
      ) : <span className="tp-chev-sp" />}
      <RowIcon r={r} />
      {pinRoot && <span className="tp-pinmark" title={`Pinned: ${pinRoot.path}`}><PinIcon size={13} /><span className="sr-only">Pinned: </span></span>}
      {isRcmRow(r) && <span className="sr-only">{LEVEL_OF[r.type]?.label}: </span>}
      <span className="tp-nm" title={r.type === "cause" ? causeTip(r) : r.ref?.via ? `${label(r)}: ${r.ref.note}`
        : r.type === "pos" && r.ref?.redundancy ? `${label(r)}. ${redundancyBadge(r.ref.redundancy).title}` : label(r).length > 24 ? label(r) : undefined}>
        <Highlight text={label(r)} query={query} />
        {r.ref?.via && <span className="sr-only"> (not at this place)</span>}
      </span>
      {/* What the plant calls it; or, for a name another row has too, the row it sits in, so the right one is picked. */}
      {tag && <span className="tp-on tp-tag text-muted xs"><Highlight text={tag} query={query} /></span>}
      {!tag && r.where && !isRcmRow(r) && <span className="tp-on text-muted xs" title={`${label(r)} in ${r.where}`}>in {r.where}</span>}
      {r.type === "cause" && <span className="tp-on text-muted xs" title={causeTip(r)}>on {r.ref.on}</span>}
      {/* A work package's task, listed under it: where the task is (it shows there too). */}
      {r.type === "mpref" && r.ref.on && <span className="tp-on text-muted xs" title={`${label(r)} is on ${r.ref.on}`}>on {r.ref.on}</span>}
      {/* In a redundancy set (Redundancy inside… on its parent): "1 of 2", or "Standby set". */}
      {r.type === "pos" && r.ref?.redundancy && (() => {
        const b = redundancyBadge(r.ref.redundancy);
        // Whole or not at all: the name and the tag come first, and the name's tooltip says the set.
        return <span className="tp-set"><span className="redundancy-badge" title={b.title}><span className="sr-only">Redundancy: </span>{b.text}</span></span>;
      })()}
      {/* A check's task: what's done when it finds it, quietly after its name (the rows are one line high). */}
      {r.type === "task" && r.ref.on_found && !phone && (
        <span className="tp-on text-muted xs" title={`${ROLE[r.ref.outcome]?.then || "Then, if found:"} ${r.ref.on_found}`}>
          {ROLE[r.ref.outcome]?.then || "Then, if found:"} {r.ref.on_found}
        </span>
      )}
      {/* A class says how many positions are under it, the classes inside it included. */}
      {r.type === "cls" ? (
        <span className="tp-cnt" title={`${formatCount(r.sum.positions)} position${r.sum.positions === 1 ? "" : "s"} under this class`}>
          {formatCount(r.sum.positions)}<span className="sr-only"> position{r.sum.positions === 1 ? "" : "s"}</span>
        </span>
      ) : TREE_ROW_MARKERS && has && !open && inner > 0 && <span className="tp-cnt" title={`${inner} directly inside`}>{formatCount(inner)}</span>}
      {info}
      <Markers r={r} rcm={rcm} onGoto={onGoto} />
    </>
  );
}

// The ✕ on the pinned row (a phone): the whole tree again. Always shown, a
// 36 px target; not a tab stop (the ⋯ menu's Show whole tree is, from the keyboard).
function UnpinButton({ pinRoot }) {
  return (
    <button type="button" className="tp-unpin" tabIndex={-1} aria-label="Show everything" title="Show everything"
            onDoubleClick={(e) => e.stopPropagation()}
            onClick={(e) => { e.stopPropagation(); pinRoot.onUnpin(); }}>
      <span aria-hidden="true">✕</span>
    </button>
  );
}

// The RCM table's drag and drop (a wide screen): the mark on the row under
// the pointer (into: an outline; before / after: a line at its top or
// bottom; no: a red outline), drawn inside the row so nothing moves.
function dropClass(drag, key) {
  const o = drag?.over;
  if (!o || o.key !== key) return "";
  // A task's row dropped to link it (a copy): the outline says "+ Link here".
  return o.state === "no" ? " drop-no" : ` drop-${o.zone || "into"}${o.copy ? " drop-copy" : ""}`;
}

function Row({ v, r, top, height, open, focused, dim, pinned, pinGap = false, underPin = false, phone, query, onToggle, onPick, rcm, table, onMenu, menuOpen, rowW, pinRoot, fresh = false }) {
  const has = r.kids.length > 0;
  const drag = table && !phone ? table.drag : null;
  const multi = table?.multi || null;
  const picked = !!drag?.picked?.has(r.key) || !!multi?.picked?.has(r.key);
  // A long press on a phone opens the row's menu, as a right-click does (iOS sends no contextmenu).
  const press = useRef(null);
  const pressed = useRef(false);
  const movable = !!drag && !pinned && drag.canDrag(r);
  const cls = "tp-row" + (focused ? " focus" : "") + (dim || r.ref?.via ? " dim" : "") + (pinned ? " pin" : "") + (pinGap ? " pin-gap" : "") + (heading(r) ? " grp" : "")
    + (table ? ` tt tt-${r.type}` : "") + (menuOpen ? " menu-open" : "") + (picked ? " picked" : "")
    + (movable ? " movable" : "") + dropClass(drag, r.key) + (drag?.dragging?.has(r.key) ? " dragged" : "")
    // A row whose pinned copy is on show at the top: hidden under it, so no half of it peeks
    // out below the pins as a ghost (kept when it has the focus, for the keyboard).
    + (underPin && !focused ? " under-pin" : "")
    // Just added (New position inside, Add several…): marked, while the parent stays picked.
    + (fresh && !pinned ? " is-new" : "");
  const common = {
    className: cls,
    role: pinned ? undefined : table ? "row" : "treeitem",
    "aria-hidden": pinned ? "true" : undefined,
    id: pinned ? undefined : `tp-${r.key}`,
    "data-key": r.key,
    "aria-level": pinned ? undefined : v.depth + 1,
    "aria-setsize": pinned ? undefined : v.size,
    "aria-posinset": pinned ? undefined : v.pos,
    "aria-expanded": pinned || !has ? undefined : open,
    "aria-selected": pinned ? undefined : focused || (picked ? true : undefined),
    tabIndex: pinned ? undefined : focused ? 0 : -1,
    style: { top: pinned ? undefined : top, height, width: table && !phone ? table.total : rowW },
    onClick: (e) => {
      if (pressed.current) { pressed.current = false; return; }
      if (e.target.closest("input, select, .sel-trigger, .sel-menu, a, button.rw-todo-btn, .tt-more, .tp-unpin")) return;
      // Rows picked together (table.multi): Shift-click a range, Ctrl/⌘-click one more or one
      // fewer; neither opens anything. A plain click picks the row alone and goes on as usual.
      // On a phone, while selecting (table.multi.mode), a tap picks or drops the row.
      if (multi && multi.mode && !pinned && multi.can(r) && !e.target.closest(".tp-chev")) {
        e.preventDefault();
        multi.onToggle(r.key);
        return;
      }
      if (multi && !pinned && (e.shiftKey || e.ctrlKey || e.metaKey) && !e.target.closest(".tp-chev")) {
        e.preventDefault();
        multi.onClick(r.key, e);
        return;
      }
      if (multi && !e.target.closest(".tp-chev")) multi.onClick(r.key, e);
      // Failure modes picked with Shift / Ctrl / Cmd-click, to drag (or move) together.
      if (drag && r.type === "mode" && (e.shiftKey || e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        drag.onPickMany(r.key, e);
        return;
      }
      if (drag?.picked?.size) drag.onPickMany(null, e);
      // In the table a double-click on the chevron opens or closes the row
      // once (its second click isn't another toggle).
      if (e.target.closest(".tp-chev")) {
        if (!(table && e.detail > 1)) onToggle(r.key);
      } else onPick(r.key, { go: true, cell: !!e.target.closest(".rw-c.can") });
    },
    // The RCM table (a wide screen): a double-click on the name of a function,
    // performance standard, functional failure or failure mode opens its
    // details across the table; not on a data cell (an editable one's own
    // double-click edits it in place), a control or the chevron.
    // A measurement row (the Measurements tab) spreads its details the same way.
    onDoubleClick: table && !phone && table.onOpen && opensWide(r) ? (e) => {
      if (e.target.closest("input, select, .sel-trigger, .sel-menu, textarea, a, button, .tp-chev, .rw-c, [contenteditable='true']")) return;
      e.preventDefault();
      window.getSelection?.()?.removeAllRanges?.();
      table.onOpen(r.key);
    } : undefined,
    // Right-click opens the row's menu (the browser's own stays on a field
    // being edited in it, and on a row with no menu).
    // The browser's menu is blocked only when the row's own opens (never a right-click that does
    // nothing); a row with no menu leaves it to the tree's own fallback (TreePane's onContextMenu).
    onContextMenu: onMenu ? (e) => {
      if (isEditable(e.target)) return;
      // From the keyboard (the Menu key, Shift+F10) there's no pointer: under the row's name.
      const kb = e.button !== 2 || (!e.clientX && !e.clientY);
      if (onMenu(r.key, kb ? cornerOf(e.currentTarget) : { x: e.clientX, y: e.clientY }, { keyboard: kb })) e.preventDefault();
    } : undefined,
    ...(phone && onMenu && !pinned ? {
      onTouchStart: (e) => {
        if (e.touches.length !== 1 || e.target.closest("input, button, a")) return;
        const { clientX: x, clientY: y } = e.touches[0];
        clearTimeout(press.current);
        pressed.current = false;
        press.current = setTimeout(() => {
          pressed.current = true;
          onMenu(r.key, { x, y }, { keyboard: false });
        }, 500);
      },
      onTouchMove: () => clearTimeout(press.current),
      // Lifting the finger after a long press keeps the menu open: no mouse events or click are
      // made from this touch (they closed the menu and opened the row's details sheet), and the
      // guard on the click is dropped from the lift, not from when the menu opened.
      onTouchEnd: (e) => {
        clearTimeout(press.current);
        if (!pressed.current) return;
        if (e.cancelable) e.preventDefault();
        setTimeout(() => { pressed.current = false; }, 400);
      },
      onTouchCancel: () => clearTimeout(press.current),
    } : {}),
  };
  const more = onMenu && <MoreButton r={r} open={!!menuOpen} onMenu={onMenu} />;
  const unpin = pinRoot && <UnpinButton pinRoot={pinRoot} />;
  if (!table) {
    return <div {...common}><TreeBit r={r} v={v} open={open} phone={phone} query={query} rcm={rcm} pinRoot={pinRoot} />{unpin}{more}</div>;
  }
  if (phone && table.phoneRow) {
    // A tab with its own cells (the Measurements tab): its words for the second line.
    const { line, status } = table.phoneRow(r, open);
    return (
      <div {...common}>
        <div className="tt-l1">
          <TreeBit r={r} v={v} open={open} phone query={query} rcm={rcm} table pinRoot={pinRoot} onGoto={table.onGoto} />
          {status && <span className="tt-st">{status}</span>}
          {unpin}{more}
        </div>
        {line && <div className="tt-l2 text-muted xs" style={{ paddingLeft: Math.min(v.depth, 8) * 14 + 40 }}>{line}</div>}
      </div>
    );
  }
  if (phone) {
    // The second line: the page's own words for the tab (the FME(C)A's
    // scores), else the RCM's main columns, or a position's own modes.
    const line = table.phoneLine ? (r.type === "pos" && table.hint === r.key ? NO_FUNCTIONS_PHONE : table.phoneLine(cellRow(r)))
      : r.type === "pos" ? posLine(r, table.hint === r.key) : phoneLine(cellRow(r));
    return (
      <div {...common}>
        <div className="tt-l1">
          <TreeBit r={r} v={v} open={open} phone query={query} rcm={rcm} table pinRoot={pinRoot} onGoto={table.onGoto}
                   info={<NotesMark r={r} />} />
          {(isRcmRow(r) || (table.fmea && r.type === "pos")) && <span className="tt-st"><PhoneStatus r={cellRow(r)} fmea={!!table.fmea} /></span>}
          {unpin}{more}
        </div>
        {line && <div className="tt-l2 text-muted xs" style={{ paddingLeft: Math.min(v.depth, 8) * 14 + 40 }}>{line}</div>}
      </div>
    );
  }
  if (table.renderCell) {
    // A tab with its own cells (the Measurements tab): each column's, and a
    // parent row's roll-up across them all.
    const span = table.rollupOf ? table.rollupOf(r, open) : "";
    // `rollupLead`: columns a parent row keeps as cells before its roll-up (the Maintenance tab's
    // soonest Next due), drawn by `renderLead`; the roll-up runs across the rest.
    const lead = span != null && span !== false && table.rollupLead?.length
      ? table.cols.filter((c) => table.rollupLead.includes(c.id)) : [];
    const spanCols = lead.length ? table.cols.filter((c) => !lead.includes(c)) : table.cols;
    const allW = spanCols.reduce((t, c) => t + table.widths[c.id], 0);
    return (
      <div {...common}>
        <div className="tt-tree" role="rowheader" style={{ width: table.treeW }}>
          <TreeBit r={r} v={v} open={open} query={query} rcm={rcm} table onGoto={table.onGoto} />{more}
        </div>
        {/* No columns (a pane open beside the tree): no roll-up cell either. A width under zero
            isn't applied, so the text kept its last (wide) one, the table kept its sideways
            scroll and the tree column slid out of sight. */}
        {!table.cols.length ? null : span != null && span !== false && r.type !== "meas" && r.type !== "pmodel" ? (
          <>
            {lead.map((c) => (
              <div key={c.id} role="gridcell" className={"rw-c" + (c.num ? " num" : "") + ` mt-c-${c.id}`} style={{ width: table.widths[c.id] }}>
                {table.renderLead ? table.renderLead(r, c) : null}
              </div>
            ))}
            <div role="gridcell" aria-colspan={spanCols.length} className="rw-c tt-rollup-c" style={{ width: allW }}>
              {span && <span className="rw-sum tt-rollup-t text-muted xs" style={{ width: Math.max(0, allW - 16) }} title={typeof span === "string" ? span : undefined}>{span}</span>}
            </div>
          </>
        ) : table.cols.map((c) => (
          <div key={c.id} role="gridcell" className={"rw-c" + (c.num ? " num" : "") + ` mt-c-${c.id}`} style={{ width: table.widths[c.id] }}>
            {table.renderCell(r, c)}
          </div>
        ))}
        <div className="rw-c rw-fill" aria-hidden="true" />
      </div>
    );
  }
  const editCol = table.editing?.key === r.key ? table.editing.col : null;
  const cr = cellRow(r);
  // A parent row's roll-up (the FME(C)A's "3 of 5 scored"): in the first of the
  // leading text columns, running on over the blank ones beside it.
  const rollup = table.rollup && r.type !== "mode" ? table.rollup.text(cr) : "";
  let rollRun = 0;
  if (rollup) {
    for (const c of table.cols) {
      if (!table.rollup.ids.has(c.id)) break;
      rollRun += 1;
    }
  }
  // Tab from a cell being edited: the next one in the row that can be, the row's name first.
  const tabFrom = (col) => (by) => {
    const cells = [table.canEditName(r) && "name", ...table.cols.filter((c) => isRcmRow(r) && !table.readOnly && c.edit && c.can(cr)).map((c) => c.id)].filter(Boolean);
    const next = cells[cells.indexOf(col) + by];
    return next ? () => table.onEdit(r.key, next) : null;
  };
  // Cells copied from a sheet, pasted into the one being edited: that one and the ones after it.
  const pasteFrom = (col) => table.onPasteRow && r.type === "mode" ? (text) => {
    const got = pastedCells(text);
    if (!got) return null;
    if (got.rows > 1) return "Copy one row of the sheet at a time: each failure mode is its own row.";
    const cells = table.cols.filter((c) => c.edit && c.can(cr)).map((c) => c.id);
    const from = cells.indexOf(col);
    const to = cells.slice(from, from + got.cells.length);
    if (from < 0 || to.length < got.cells.length) return `${got.cells.length} cells were copied, and only ${cells.length - from} can be filled from here.`;
    return table.onPasteRow(r, to.map((id, i) => [id, got.cells[i]]));
  } : null;
  const rollW = rollRun ? table.cols.slice(0, rollRun).reduce((t, c) => t + table.widths[c.id], 0) : 0;
  return (
    <div {...common}>
      <div className="tt-tree" role="rowheader" style={{ width: table.treeW }}
           title={drag && !movable ? drag.block(r) || undefined : undefined}
           onPointerDown={movable && editCol !== "name" ? (e) => drag.begin(e, r.key) : undefined}
           onDoubleClick={!table.onOpen && table.canEditName(r) ? (e) => { e.stopPropagation(); table.onEdit(r.key, "name"); } : undefined}>
        {movable && editCol !== "name" && <span className="tt-grip" aria-hidden="true" style={{ left: Math.max(0, Math.min(v.depth, 30) * 14 - 13) }}><GripIcon /></span>}
        {editCol === "name"
          ? <CellEditor col={NAME_COLUMN} r={cr} onCommit={(raw) => table.onCommit(r, "name", raw)} onCancel={table.onCancel}
                        onTab={tabFrom("name")} onLost={table.onLost} />
          : <><TreeBit r={r} v={v} open={open} query={query} rcm={rcm} table onGoto={table.onGoto}
                       info={<NotesMark r={r} />} />{more}</>}
      </div>
      {table.hint === r.key && editCol == null ? (
        <div role="gridcell" aria-colspan={table.cols.length} className="rw-c tt-empty-hint"
             style={{ width: table.cols.reduce((t, c) => t + table.widths[c.id], 0) }}>
          {NO_FUNCTIONS}
        </div>
      ) : table.cols.map((c, ci) => {
        const rcmRow = isRcmRow(r);
        if (rollRun && ci < rollRun) {
          return (
            <div key={c.id} role="gridcell" className={"rw-c" + (ci === 0 ? " tt-rollup-c" : "")} style={{ width: table.widths[c.id] }}>
              {ci === 0 && <span className="rw-sum tt-rollup-t text-muted xs" style={{ width: Math.max(0, rollW - 16) }} title={rollup}>{rollup}</span>}
            </div>
          );
        }
        const can = rcmRow && !table.readOnly && c.edit && c.can(cr);
        // A failure mode's Task cell drags its (first) task to another failure mode or a position.
        const task = drag && !pinned && c.id === "task" && r.type === "mode" && editCol !== c.id ? drag.taskOf(r) : null;
        return (
          <div key={c.id} role="gridcell" className={"rw-c" + (c.align === "num" ? " num" : "") + (can ? " can" : "") + (task ? " tt-task-drag" : "")}
               style={{ width: table.widths[c.id] }}
               onPointerDown={task ? (e) => drag.begin(e, r.key, task) : undefined}
               onClick={can && table.clickEdits && focused && editCol !== c.id ? (e) => { e.stopPropagation(); table.onEdit(r.key, c.id); } : undefined}
               onDoubleClick={can ? (e) => { e.stopPropagation(); table.onEdit(r.key, c.id); } : undefined}
               title={editCol !== c.id ? cellTip(c, cr, can) : undefined} aria-description={editCol !== c.id ? cellHint(can) : undefined}>
            {editCol === c.id
              ? <CellEditor col={c} r={cr} onCommit={(raw) => table.onCommit(r, c.id, raw)} onCancel={table.onCancel}
                            onTab={tabFrom(c.id)} onLost={table.onLost} onPasteCells={pasteFrom(c.id)} />
              : (rcmRow || cr.sum.modes) ? <Cell col={c} r={r.type === "pos" ? { ...cr, type: "fn" } : cr} query={query} readOnly={table.readOnly}
                                               onDecision={table.onDecision} onToDecide={table.onToDecide && !pinned ? () => table.onToDecide(r.key) : null} linkChecks
                                               onWorking={table.onNotes ? (id) => table.onNotes({ type: "fn", key: id }) : null} /> : null}
          </div>
        );
      })}
      <div className="rw-c rw-fill" aria-hidden="true" />
    </div>
  );
}

function GripIcon() {
  return (
    <svg viewBox="0 0 10 16" width="8" height="13" fill="currentColor">
      <circle cx="3" cy="3" r="1.3" /><circle cx="7" cy="3" r="1.3" /><circle cx="3" cy="8" r="1.3" />
      <circle cx="7" cy="8" r="1.3" /><circle cx="3" cy="13" r="1.3" /><circle cx="7" cy="13" r="1.3" />
    </svg>
  );
}

// Where a menu opened from the keyboard goes: under the start of the row's name.
function cornerOf(row) {
  const el = row.querySelector(".tp-nm") || row;
  const b = el.getBoundingClientRect();
  return { x: b.left, y: b.bottom + 2 };
}

// Its props come in groups, each a plain object (the names inside are the ones used below):
// `pane` the frame (title, width, folded, phone, the status line, what to say when empty);
// `tree` what's drawn (the rows, what's open, the row in focus, the tab's `table`, the add row);
// `rows` what a row does (pick, open or close, Enter, its menu); `tools` the search box and the
// ⋯ menu (query, chips, levels, Reset view); `arrange` the Positions / Locations switch;
// `pin` a pinned branch and a focus; `slots` the page's own pieces (heading, tabs, side).
export default function TreePane({ pane, tree, rows, tools, arrange, pin, slots }) {
  const {
    title, titleLevel = 2, treeLabel, phone, width, onWidth, collapsed,
    onCollapse, notice, statusText, empty, fullScreenKey = false, layoutKey = "", anchorKey = null,
  } = pane;
  const {
    display, list, index, open, filter, focus,
    scrollTo, addRow = null, ask = null, fresh = null, rcmMarks = false, table: tableIn = null,
  } = tree;
  const { onPick, onToggle, onEnter, rowMenu = null } = rows;
  const {
    query, onQuery, chips, onChips, chipCounts = null, floor = null,
    level = null, onLevel, onCloseAll, changed = [], onReset, menuActions = [],
  } = tools;
  const { mode, onMode, canArrange = true, arrangements = null, arrangeLocked = null, design = false } = arrange;
  const { branch = null, branchNote = null, focused = null } = pin;
  const { head = null, headTabs = null, phoneTabs = null, side = null, sideWide = false } = slots;
  const TitleTag = titleLevel === 1 ? "h1" : "h2";
  // A phone's table row: 2px, the 40px first line (its touch targets), then a 16px meta line
  // (2px into the first line's box), so the meta line's descenders aren't cut by the row's edge.
  const H = phone ? (tableIn ? 56 : 44) : 30;
  const wide = !phone;
  const wideTable = !!tableIn && wide;
  // The details panel filling the table's room (table.expanded, a wide
  // screen): only the tree column shows, beside it, so the place is kept and
  // another row can be picked; the panel follows it.
  // sideWide: work in the table's room on a tab with no table (the Summary tab's Apply to built
  // items…, or another system's sheet): the side takes the room the table would have, as an expanded panel does.
  const expanded = (wideTable && !!tableIn.expanded) || (wide && !tableIn && sideWide);
  // The scroll area's width inside its scrollbar (the RCM tab, a wide screen),
  // measured before each paint, so the columns fit it from the first frame.
  const [room, setRoom] = useState(null);
  const table = wideTable ? fitTable(tableIn, room) : tableIn;
  // The tree folded to a thin rail (the Summary tab, a wide screen).
  const railed = collapsed && wide && !table;
  const treeW = railed ? PANE.rail : width;
  const maxPins = phone ? 2 : 4;
  const headH = phone ? 0 : HEAD_H;
  const { scroller, onScroll, syncScroll, onKey, pins, reveal, drawn } = useOutlineNav({
    display, list, index, open, focus, rowHeight: H, maxPins, onPick, onToggle, onEnter, headerHeight: headH,
    measureKey: `${railed}${phone}${!!table}${!!side}`, rowId: (key) => `tp-${key}`,
    nameOf: (r) => label(r),
  });
  const pinnedKeys = useMemo(() => new Set(pins), [pins]);
  // More levels above the first row than there's room to pin (two rows on a phone): the top one
  // and the nearest are pinned, with a mark between them for the levels left out.
  const pinGap = pinsSkip(display, index, pins);
  // A little blank space at the end, so the furthest the tree scrolls is a whole number of
  // rows: then a row brought into view at the end (reveal rounds to whole rows) sits on a
  // row's edge too, and no half row peeks out under the rows pinned at the top.
  const tail = useRef(null);
  useLayoutEffect(() => {
    const el = scroller.current;
    const t = tail.current;
    if (!el || !t) return;
    const now = t.offsetHeight;
    const want = tailFor(el.scrollHeight - now - el.clientHeight, H);
    if (want !== now) t.style.height = `${want}px`;
  });

  // A row's menu (rowMenu: {actions(r, {keyboard}) → [{id, label}], onAction(r, id)}):
  // {key, at, keyboard} while it's open. Opening it picks the row; closing
  // puts the focus back on the row. Whether a row has a menu at all (its ⋯
  // button) is asked as the keyboard would see it (the most it can offer).
  const [rowOpen, setRowOpen] = useState(null);
  const itemsFor = (key, { keyboard = true } = {}) => (rowMenu && display.rows.has(key) ? rowMenu.actions(display.rows.get(key), { keyboard }) : []);
  const openMenu = (key, at, { keyboard = false } = {}) => {
    if (!itemsFor(key, { keyboard }).length) return false;
    // A row outside the rows picked together becomes the one picked (its menu acts on it alone).
    table?.multi?.onMenu?.(key);
    if (key !== focus) onPick(key, {});
    setAreaOpen(null);
    setRowOpen({ key, at, keyboard });
    return true;
  };
  // The tree's areas that aren't a row (column headers, the space under the rows, the add row, the
  // headings): the tree's own menu (explorerMenu.js areaMenu). The panel beside it (its heading,
  // tabs and body): the menu of the row it's about; a row in it with its own ⋯ opens that.
  const [areaOpen, setAreaOpen] = useState(null);
  const areaItems = areaMenu({
    add: addRow ? { label: addRow.label, disabled: addRow.disabled, reason: addRow.reason } : null,
    levels: !!onLevel, focused: !!focused, pinned: !!branch,
  });
  const onArea = (id) => {
    if (id === "area-add") return addRow?.onAdd?.();
    if (id.startsWith("level:")) return id === "level:0" ? onCloseAll?.() : onLevel?.(Number(id.slice(6)));
    if (id === "focus-clear-area") return focused?.onClear?.();
    if (id === "unpin-area") return branch?.onUnpin?.();
    return undefined;
  };
  const fallbackMenu = (e) => {
    if (e.defaultPrevented || isEditable(e.target) || e.target.closest(".ovm-menu")) return;
    const at = { x: e.clientX, y: e.clientY };
    const inRow = e.target.closest(".tp-row");
    // A row of the panel with its own ⋯ (an LSA list, readings, the RCM worksheet's rows).
    const more = !inRow && panelRowMore(e.target);
    if (more) {
      e.preventDefault();
      more.click();
      return;
    }
    const inTree = e.target.closest(".tp-scroll, .tt-head, .tp-head, .tt-bar > .tt-cell, .tt-row2 > .tt-cell, .tp-addrow-line, .tp-railcol");
    if (!inTree && focus != null && display.rows.has(focus) && openMenu(focus, at)) {
      e.preventDefault();
      return;
    }
    if (!areaItems.length) return;
    e.preventDefault();
    setRowOpen(null);
    setAreaOpen({ at });
  };
  const closeMenu = () => {
    const key = rowOpen?.key;
    setRowOpen(null);
    if (key != null) document.getElementById(`tp-${key}`)?.focus({ preventScroll: true });
  };
  const keys = (e) => {
    if (e.target.closest(".tt-head button, .tp-addrow")) return;
    // F is the page's full screen (its own key handler), not a jump to a row.
    if (fullScreenKey && isFullScreenKey(e)) return;
    if (rowMenu && focus != null && itemsFor(focus).length && (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey))
        && !e.target.closest("input, select, .sel-trigger, .sel-menu, textarea, [contenteditable='true']")) {
      e.preventDefault();
      const row = document.getElementById(`tp-${focus}`);
      if (row) openMenu(focus, cornerOf(row), { keyboard: true });
      return;
    }
    // A reference row (a failure below that causes the one above): Enter or
    // Space goes to the real row, Delete unlinks it.
    const fr = focus != null ? display.rows.get(focus) : null;
    // Shift+Up / Down on a pickable row picks the next one too (the range from where it started).
    if (fr && table?.multi?.can(fr) && e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp")
        && !e.target.closest("input, select, .sel-trigger, .sel-menu, textarea, button, a, [contenteditable='true']")) {
      const at = list.findIndex((x) => x.key === focus);
      const dir = e.key === "ArrowDown" ? 1 : -1;
      let to = at + dir;
      // Rows that can't be picked (a position, a package) are passed over.
      while (list[to] && !table.multi.can(display.rows.get(list[to].key))) to += dir;
      const next = list[to];
      if (next) {
        e.preventDefault();
        if (!table.multi.picked.has(focus)) table.multi.onToggle(focus);
        table.multi.onClick(next.key, { shiftKey: true });
        onPick(next.key, {});
        reveal(next.key);
      }
      return;
    }
    // Space on a row that's picked with others (table.multi) adds it or takes it out.
    if (fr && table?.multi?.can(fr) && e.key === " " && !e.ctrlKey && !e.metaKey && !e.altKey
        && !e.target.closest("input, select, .sel-trigger, .sel-menu, textarea, button, a, [contenteditable='true']")) {
      e.preventDefault();
      table.multi.onToggle(fr.key);
      return;
    }
    if (fr?.type === "cause" && rowMenu && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest("input, select, .sel-trigger, .sel-menu, textarea, button, a, [contenteditable='true']")) {
      const act = e.key === "Enter" || e.key === " " ? "go" : e.key === "Delete" ? "unlink" : null;
      if (act) {
        e.preventDefault();
        rowMenu.onAction(fr, act);
        return;
      }
    }
    // Delete or Backspace on a row its menu can delete: the Delete… dialog (not while typing).
    if (fr && rowMenu && isDeleteKey(e) && !e.target.closest("button, a")) {
      const del = itemsFor(focus).find((a) => a.id === "tree-delete");
      if (del && !del.disabled) {
        e.preventDefault();
        rowMenu.onAction(fr, "tree-delete");
        return;
      }
    }
    onKey(e);
  };

  // Keep a row in view when the page asks (scrollTo changes: a breadcrumb or
  // a "Directly inside" row picked).
  useEffect(() => {
    if (scrollTo?.key) reveal(scrollTo.key, true);
  }, [scrollTo]); // eslint-disable-line react-hooks/exhaustive-deps

  // Switching tab adds or removes the RCM rows: the selected position stays
  // where it was on screen. At the top (or the end) of the tree there may be
  // no room to keep it there; then the place it had is kept until the tree is
  // scrolled or another row picked, so switching back puts everything back
  // exactly where it was. The same when a read brings rows that come or go
  // above it (someone else's change, or a newer answer replacing an earlier
  // one) with nothing opened or closed: the row picked stays where it is.
  // On a phone the rows are taller on a tab with cells (two lines), so the place kept
  // is rounded to a whole row there: the rows pinned at the top then sit on a row's
  // edge, with no half row peeking out under them.
  const anchor = useRef({ key: null, offset: 0, layout: layoutKey, held: null, at: null, open: null, H });
  useLayoutEffect(() => {
    const el = scroller.current;
    const a = anchor.current;
    const shifted = a.layout === layoutKey && a.open === open && a.at != null && index.get(a.key) !== a.at;
    if (el && (a.layout !== layoutKey || shifted) && a.key != null && index.has(a.key)) {
      const exact = index.get(a.key) * H - a.offset;
      const want = a.H && a.H !== H ? Math.round(exact / H) * H : exact;
      el.scrollTop = Math.max(0, want);
      a.held = Math.abs(el.scrollTop - want) >= 1 ? { key: a.key, top: el.scrollTop } : null;
      a.at = index.get(a.key);
      syncScroll();
    }
    a.layout = layoutKey;
  });
  const record = () => {
    const el = scroller.current;
    const a = anchor.current;
    if (!el || anchorKey == null || !index.has(anchorKey)) return;
    if (a.held && a.held.key === anchorKey && Math.abs(el.scrollTop - a.held.top) < 1) return;
    anchor.current = { ...a, key: anchorKey, offset: index.get(anchorKey) * H - el.scrollTop, held: null, at: index.get(anchorKey), open, H };
  };
  useEffect(record);

  // The Summary tab's tree is exactly as wide as the RCM tab's tree column:
  // its scroll area adds the scrollbar's width (none where scrollbars float
  // over the content), with the gutter always kept, so the rows never narrow
  // when the scrollbar comes and goes.
  const [gutter, setGutter] = useState(0);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el || !wide || table) return;
    const cs = getComputedStyle(el);
    const g = Math.max(0, el.offsetWidth - el.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth));
    // Only ever wider (nextGutter): a measure that flips with the width it sets
    // (a browser rounding the bar's width, a bar that comes and goes) would
    // otherwise update the state on every render, without end.
    const next = nextGutter(gutter, g);
    if (next !== gutter) setGutter(next);
  });

  // The table's width to fit (before each paint, and as the window or the
  // panel beside it changes), and the soft shadows on the sides with more to
  // scroll to: on the left at the tree column's edge (the columns slide under
  // it), on the right at the scroll area's edge; each fades in over the last
  // few pixels before its end, and neither shows when everything fits. They
  // sit over the scroll area (not in it), so overlay scrollbars and the sticky
  // tree column don't matter.
  const shadeL = useRef(null);
  const shadeR = useRef(null);
  const treeColW = table?.treeW ?? 0;
  // The table's own width: the scroll area's scrollWidth can count a few
  // pixels more than can be scrolled to (the scrollbar's gutter).
  const tableW = useRef(0);
  tableW.current = wideTable ? table.total : 0;
  const paintShade = useCallback(() => {
    const el = scroller.current;
    const l = shadeL.current;
    const r = shadeR.current;
    if (!el || !l || !r) return;
    const max = Math.min(el.scrollWidth, tableW.current || el.scrollWidth) - el.clientWidth;
    const x = el.scrollLeft;
    const place = (s, left, on) => {
      s.style.top = `${el.offsetTop + el.clientTop}px`;
      s.style.height = `${el.clientHeight}px`;
      s.style.left = `${left}px`;
      s.style.opacity = String(on);
    };
    place(l, el.offsetLeft + treeColW, max > 1 ? Math.min(1, x / SHADE_FADE) : 0);
    place(r, el.offsetLeft + el.clientWidth - SHADE_W, max > 1 ? Math.min(1, (max - x) / SHADE_FADE) : 0);
    l.dataset.on = x > 0.5 && max > 1 ? "true" : "false";
    r.dataset.on = max - x > 0.5 && max > 1 ? "true" : "false";
  }, [treeColW]); // eslint-disable-line react-hooks/exhaustive-deps
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el || !wideTable) return;
    if (el.clientWidth !== room) setRoom(el.clientWidth);
    paintShade();
  });
  useEffect(() => {
    const el = scroller.current;
    if (!el || !wideTable || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => {
      setRoom(el.clientWidth);
      paintShade();
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [wideTable, paintShade]); // eslint-disable-line react-hooks/exhaustive-deps

  // Only the tree column on show (a pane or the details in the table's room): nothing is left
  // to scroll sideways to, so the tree goes back to its left edge whatever the table was at.
  useLayoutEffect(() => {
    if (expanded && scroller.current) scroller.current.scrollLeft = 0;
  }, [expanded]); // eslint-disable-line react-hooks/exhaustive-deps

  // Drag the edge to resize; ← → when it has focus; double-click resets.
  const startResize = (e) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = width;
    const el = e.currentTarget;
    el.setPointerCapture?.(e.pointerId);
    const move = (ev) => onWidth(clampWidth(startW + ev.clientX - startX, window.innerWidth));
    const up = () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  };

  const unfold = (
    <IconButton variant="secondary" onClick={() => onCollapse(false)}
                label="Show the tree" aria-expanded="false" title="Show the tree (Ctrl+\)">»</IconButton>
  );
  const dim = (key) => filter && !filter.match.has(key);
  // A tab's own chips (the RCM's, the FME(C)A's) show on that tab only.
  const chipList = chipsFor({ tab: table ? table.tab || "rcm" : null, design });
  const status = statusText ? <p className={"tp-status text-muted xs" + (wide ? " tt-line2" : "")} role="status" title={statusText}>{statusText}</p> : null;
  // One line under the title, the switch and the fold button, across the cell, cut short with the
  // whole text in its tooltip: on a wide screen a message (an error, the filter's matches) or else the
  // locked switch's reason; on a phone the reason (its messages sit under the search box). So the bar
  // is one height on every tab and nothing under it moves when a tab locks the switch.
  const lockWhy = canArrange && typeof arrangeLocked === "string" ? arrangeLocked : null;
  // The line's room is kept when there's nothing to say, so the title and the switch sit at the same
  // height on every tab (a phone keeps it only where the switch shows).
  const line2 = wide || canArrange ? ((wide && status) || (lockWhy ? <Reason className="tt-line2" title={lockWhy}>{lockWhy}</Reason>
    : <span className="tt-line2" aria-hidden="true" />)) : null;
  const titleClass = "tp-title" + (typeof title === "string" && title.length > LONG_TITLE ? " is-long" : "");
  const titleRow = (
    <div className={"tp-title-row" + (line2 ? " has-line2" : "")}>
      {/* A long name (a product's) takes two smaller lines in the same height; longer still, or where the pane is
          narrow, it is cut short (the switch keeps its words): the whole title in its tooltip. */}
      {wide ? <div className="tt-title"><TitleTag className={titleClass} title={typeof title === "string" ? title : undefined}>{title}</TitleTag></div>
        : <TitleTag className={titleClass} title={typeof title === "string" ? title : undefined}>{title}</TitleTag>}
      {canArrange && <ArrangeSwitch value={mode} options={arrangements || arrangementsOffered()} onChange={onMode} locked={lockWhy ? true : arrangeLocked} />}
      {/* Folding is for the Summary tab; on the RCM and FME(C)A tabs the tree
          is the table's first column, so the button stays, greyed, and says
          why: the pane's header looks the same on every tab. */}
      {wide && (
        <IconButton variant="secondary" className={"tp-fold" + (table ? " is-off" : "")} onClick={() => onCollapse(true)}
                    disabled={!!table} label="Fold the tree away" aria-expanded="true"
                    title={table ? `The tree is the first column of the ${table.what || "RCM"} table here, so it stays open` : "Fold the tree away (Ctrl+\\)"}>«</IconButton>
      )}
      {line2}
    </div>
  );
  // The search line: the filter box (one size on every tab, so it doesn't move), then the ⋯ menu (the levels and the
  // Show only filters; its badge counts what isn't as usual).
  const search = (
    <div className="tp-search-row">
      <ListSearch value={query} onChange={onQuery} className="tp-search" size="sm"
                  placeholder={table ? (table.tab === "measurements" ? "Filter: name, tag, kind, state" : table.tab === "models" ? "Filter: model, kind, source" : table.fmea ? "Filter: name, tag, failure modes" : "Filter: name, tag, failures, tasks") : "Filter: name, tag, item, serial"}
                  label={table ? `Filter the tree and its ${table.what || "RCM"}` : "Filter the tree"} />
      <TreeControlsMenu
        pinned={branch ? { name: branch.name, onUnpin: branch.onUnpin } : null}
        focused={focused}
        levels={{ value: level, onLevel, onCloseAll }}
        // Each Show only filter with the marker it matches in the tree: the
        // markers' key (the "not analysed" one only where it shows).
        chips={chipList.map((c) => ({ ...c, on: chips.includes(c.id), mark: TREE_ROW_MARKERS && (c.id !== "unanalysed" || rcmMarks) ? CHIP_MARK[c.id] : null,
          count: chipCounts?.[c.id] ?? null }))}
        floor={floor}
        markNote="A row's markers count what's on it; dashed ones count everything inside it too."
        onChip={(id) => onChips(chips.includes(id) ? chips.filter((x) => x !== id) : [...chips, id])}
        changed={changed} onReset={onReset} actions={menuActions} />
    </div>
  );
  // While a branch is pinned, the tree's column header says so (a wide screen,
  // both tabs): the pin, "Pinned: <name>" (cut short, the whole path in its
  // tooltip) and a ✕ to show everything. Just after un-pinning to show
  // something outside the branch, a few words in its place.
  const pinHead = branch ? (
    <span className="tt-pinned" role="group" aria-label="Pinned branch">
      <PinIcon size={13} />
      <span className="tt-pinned-nm" title={`Pinned: ${branch.path || branch.name}`}>Pinned: <strong>{branch.name}</strong></span>
      <button type="button" className="tt-pinned-x" onClick={branch.onUnpin} aria-label="Show everything" title="Show everything">
        <span aria-hidden="true">✕</span>
      </button>
    </span>
  ) : branchNote ? <span className="tt-pinned-note" role="status">{branchNote}</span> : null;
  // A column filter on (table.filter): the tree column's header says so, with a one-click clear.
  const tfilter = table?.filter || null;
  const filterHead = tfilter?.words ? (
    <span className="tt-filtered" role="status">
      <span className="tt-filtered-nm" title={tfilter.words}>{tfilter.words}</span>
      <button type="button" onClick={tfilter.onClear} aria-label="Clear the filters" title="Show every row again">Clear</button>
    </span>
  ) : null;
  // A row focused: the tree column's header says on what, with Clear focus (what was open before).
  const focusHead = focused ? (
    <span className="tt-filtered tt-focused" role="group" aria-label="Focus">
      <span className="tt-filtered-nm" title={`Focused: ${focused.name}`}>Focused: {focused.name}</span>
      <button type="button" onClick={focused.onClear} title="Open the tree as it was before the focus">Clear focus</button>
    </span>
  ) : null;
  // Rows picked together (table.multi): how many, with Clear (and Done on a phone, where
  // tapping picks rows until then).
  const multiSel = table?.multi && (table.multi.picked.size || table.multi.mode) ? table.multi : null;
  const selHead = multiSel ? (
    <span className="tt-filtered tt-focused tt-selected" role="status">
      <span className="tt-filtered-nm">{multiSel.picked.size ? `${multiSel.picked.size} selected` : "Tap rows to select"}</span>
      <button type="button" onClick={multiSel.onClear} title="Unselect every row">Clear</button>
      {multiSel.mode && <button type="button" onClick={multiSel.onDone} title="Keep the selection and go back to opening rows">Done</button>}
    </span>
  ) : null;
  // Nothing picked yet: a quiet one-line hint that several rows can be (no boxes to show it).
  const selHint = table?.multi && !selHead && !focusHead && table.multi.hint
    ? <span className="tt-select-hint text-muted xs" title={table.multi.hint}>{table.multi.hint}</span> : null;
  // The two slim rows over the tree (a wide screen, both tabs): the tree's
  // title, counts and ⋯ over the tree column, beside the panel's heading (the
  // way up over the row's name, and its actions); then the search box over the
  // tree column, beside the panel's tabs. On a phone the title, the tabs, the
  // search box and the counts stack over the tree.
  const controls = wide ? (
    <div className="tt-top">
      <div className="tt-bar">
        <div className={"tt-cell" + (railed ? " tt-rail" : "")} style={{ width: treeW }}>{railed ? unfold : titleRow}</div>
        <div className="tt-headslot">{head}</div>
      </div>
      <div className="tt-row2">
        <div className="tt-cell" style={{ width: treeW }}>{railed ? null : search}</div>
        <div className="tt-tabslot">{headTabs}</div>
        {notice}
      </div>
    </div>
  ) : (
    <div className="tp-head">
      {titleRow}
      {phoneTabs}
      {search}
      {(focusHead || selHead || selHint) && <div className="tt-filterline">{focusHead}{selHead}{selHint}</div>}
      {tfilter && (
        <div className="tt-filterline">
          <ColumnFilter wide label="Filter" facets={tfilter.facetsAll()} chosen={tfilter.chosen} onChange={tfilter.onChange} onClear={tfilter.onClear} />
          {filterHead}
        </div>
      )}
      {notice}
      {branchNote && !branch ? <p className="tp-status text-muted xs" role="status">{branchNote}</p> : status}
    </div>
  );

  // A row on the Summary tab (a wide screen) is as wide as the RCM tab's tree cell.
  const rowProps = { phone, query, onToggle, rcm: rcmMarks, table, rowW: wide && !table ? width : undefined };
  // A question under a row (the plain tree only: `ask` {key, node}, TreeAsk.jsx): the rows after it
  // move down by its height, a whole number of rows (three where the tree is narrow), so the tree's
  // own scrolling sums stay in rows.
  const askAt = ask && !table && index.has(ask.key) ? index.get(ask.key) : null;
  const askH = askAt == null ? 0 : (phone || (width && width < 360) ? 3 : 2) * H;
  const topOf = (i) => i * H + (askAt != null && i > askAt ? askH : 0);
  // The pinned row on a phone: the pin before its name and the ✕ at its end.
  const pinRootOf = (key) => (phone && branch && key === branch.key ? branch : undefined);
  const menuProps = (key) => (itemsFor(key).length ? { onMenu: openMenu, menuOpen: rowOpen?.key === key } : {});
  const columnHeads = !phone && (
    <div className="tt-head" role={wideTable ? "row" : undefined} aria-hidden={wideTable || pinHead || focusHead || selHead ? undefined : "true"}
         style={{ width: wideTable ? table.total : width, height: HEAD_H }}>
      <div className="tt-h tt-h-tree" role={wideTable ? "columnheader" : undefined} style={{ width: wideTable ? table.treeW : width }}
           aria-label={wideTable && (pinHead || focusHead || selHead) ? table.treeHead || TREE_HEAD : undefined}
           title={wideTable && !selHead && table.multi?.hint && (pinHead || focusHead || filterHead) ? table.multi.hint : wideTable && !pinHead && !focusHead && !selHead && !table.treeHead ? TREE_HEAD_TIP : undefined}>
        {pinHead || ((wideTable && filterHead) || focusHead || selHead ? null
          : <span className="tt-h-lbl">{wideTable ? table.treeHead || TREE_HEAD : treeLabel || title}</span>)}
        {focusHead}
        {selHead}
        {selHint && wideTable && !filterHead && !pinHead ? selHint : null}
        {wideTable && filterHead}
      </div>
      {wideTable && table.cols.map((c) => {
        // With `onSort` (the FME(C)A tab) a header with something to sort by
        // is a button: highest first, then lowest, then the worksheet's own order.
        const sortable = !!table.onSort && !!c.sort;
        const sorted = sortable && table.sort?.col === c.id ? table.sort.dir : 0;
        return (
          <div key={c.id} role="columnheader" className={"tt-h" + (c.align === "num" ? " num" : "") + (sorted ? " is-sorted" : "")} style={{ width: table.widths[c.id] }}
               aria-sort={sorted ? (sorted === -1 ? "descending" : "ascending") : sortable ? "none" : undefined}
               title={c.title ? `${c.label}: ${c.title}` : c.label}>
            {sortable ? (
              <button type="button" className="plain tt-sortbtn" onClick={() => table.onSort(c.id)}
                      aria-label={c.sortWords
                        // A column sorted lowest first, then highest (Next due: soonest, then latest), then none.
                        ? `${c.label}: sort${sorted === 1 ? ` ${c.sortWords[1]}` : sorted === -1 ? ": back to the tree's order" : ` ${c.sortWords[0]}`}`
                        : `${c.label}: sort${sorted === -1 ? " lowest first" : sorted === 1 ? ": back to the worksheet's order" : " highest first"}`}>
                {c.head || c.label}{sorted ? <span className="tt-sortarrow" aria-hidden="true">{sorted === -1 ? "▼" : "▲"}</span> : null}
              </button>
            ) : <span className="tt-h-lbl">{c.head || c.label}</span>}
            {tfilter && tfilter.facetsFor(c.id).length > 0 && (
              <ColumnFilter label={c.label} facets={tfilter.facetsFor(c.id)} chosen={tfilter.chosen} onChange={tfilter.onChange}
                            onClear={() => tfilter.onClearCol(c.id)} />
            )}
          </div>
        );
      })}
      {wideTable && <div className="tt-h rw-fill" aria-hidden="true">{table.headTools}</div>}
    </div>
  );

  return (
    <aside className={"tp" + (table ? " tp-table" : "") + (railed ? " tp-railed" : "")} aria-label={title} onContextMenu={fallbackMenu}>
      {controls}
      <div className={"tt-main" + (expanded ? " tt-expanded" : "")}>
        {railed ? <div className="tp-railcol" style={{ width: PANE.rail }} /> : (
        <div className="tp-scroll" ref={scroller} onScroll={() => { onScroll(); record(); if (wideTable) paintShade(); }} onKeyDown={keys}
             role={table ? "treegrid" : "tree"} aria-label={table ? `${treeLabel || title} and their ${table.what || "RCM"}` : treeLabel || title}
             aria-multiselectable={table?.drag?.picked?.size || table?.multi ? "true" : "false"}
             style={wide && !table ? { width: width + gutter } : expanded ? { width: table.treeW + SCROLLBAR_W } : undefined}>
          {columnHeads}
          {pins.length > 0 && (
            <div className="tp-pins" style={{ top: headH }}>
              <div className="tp-pins-in">
                {pins.map((k, n) => {
                  const v = list[index.get(k)];
                  const r = display.rows.get(k);
                  return (
                    <Row key={k} v={v} r={r} height={H} open={open.has(k)} focused={k === focus} pinned pinGap={n === 1 && pinGap} {...rowProps} {...menuProps(k)} pinRoot={pinRootOf(k)}
                         onPick={(key) => { onPick(key, {}); reveal(key, true); }} />
                  );
                })}
              </div>
            </div>
          )}
          <div className="tp-body" style={{ height: list.length * H + askH, width: wideTable ? table.total : wide ? width : undefined }}>
            {drawn.map((i) => {
              const v = list[i];
              const r = display.rows.get(v.key);
              return (
                <Row key={v.key} v={v} r={r} top={topOf(i)} height={H} open={open.has(v.key)} focused={v.key === focus}
                     dim={dim(v.key)} underPin={pinnedKeys.has(v.key)} onPick={onPick} {...rowProps} {...menuProps(v.key)} pinRoot={pinRootOf(v.key)}
                     fresh={!!fresh?.has(v.key)} />
              );
            })}
            {askAt != null && (
              <div className="tp-ask" style={{ top: (askAt + 1) * H, height: askH, paddingLeft: Math.min(list[askAt].depth, phone ? 8 : 30) * 14 + 26 }}>
                {ask.node}
              </div>
            )}
          </div>
          {/* Adding at the top level: a quiet last row of the tree (a row's
              own menu adds inside it). Not while filtering: what's added
              might not match. */}
          {addRow && !filter && list.length > 0 && (
            <div className="tp-addrow-line" style={{ height: H, width: wideTable ? table.treeW : wide ? width : undefined }}>
              <button type="button" className="plain tp-addrow" onClick={addRow.onAdd} disabled={!!addRow.disabled}>
                <span className="tp-addrow-plus" aria-hidden="true">+</span>
                <span className="tp-addrow-nm">{addRow.label}</span>
                {/* Why it's greyed, in the row (one line: the whole sentence on hover where it's cut). */}
                {addRow.disabled && <Reason className="tp-addrow-why"><span title={addRow.reason}>{addRow.reason}</span></Reason>}
              </button>
              {addRow.several && (
                <button type="button" className="plain tp-addrow-several" onClick={addRow.several.onAdd}
                        disabled={!!addRow.disabled}>
                  <span className="tp-addrow-nm">{addRow.several.label}</span>
                </button>
              )}
            </div>
          )}
          {!list.length && <EmptyState inline as="div" className="tp-pane-note" style={wide && !table ? { width } : undefined}>{empty}</EmptyState>}
          <div ref={tail} className="tp-tail" aria-hidden="true" />
        </div>
        )}
        {wideTable && (
          <>
            <div className="tt-shade tt-shade-l" ref={shadeL} aria-hidden="true" />
            <div className="tt-shade tt-shade-r" ref={shadeR} aria-hidden="true" />
          </>
        )}
        {side}
      </div>
      {rowOpen && itemsFor(rowOpen.key, rowOpen).length > 0 && (
        <RowMenu items={itemsFor(rowOpen.key, rowOpen)} at={rowOpen.at} label={menuLabel(display.rows.get(rowOpen.key))} anchorId={`tp-${rowOpen.key}`} onClose={closeMenu}
                 onChoose={(id) => rowMenu.onAction(display.rows.get(rowOpen.key), id)} />
      )}
      {areaOpen && (
        <RowMenu items={areaItems} at={areaOpen.at} label={`Actions for ${treeLabel || title}`} anchorId={null}
                 onClose={() => setAreaOpen(null)} onChoose={onArea} />
      )}
      {wide && !railed && (
        <div className="tp-edge" role="separator" aria-orientation="vertical" aria-label={table ? "Resize the tree column" : "Resize the tree"}
             aria-valuemin={PANE.min} aria-valuemax={Math.round(window.innerWidth * 0.6)} aria-valuenow={width}
             style={{ left: width - 4, right: "auto" }}
             tabIndex={0} onPointerDown={startResize} onDoubleClick={() => onWidth(PANE.initial)}
             onKeyDown={(e) => {
               if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                 e.preventDefault();
                 onWidth(clampWidth(width + (e.key === "ArrowLeft" ? -16 : 16), window.innerWidth));
               }
             }} />
      )}
    </aside>
  );
}
