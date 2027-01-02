import "../features/explorer/loadOrder.js";
import {
  useExplorerAddress, useExplorerState, useTreeRead, useTableState, useExplorerRows, useShownRows, useSelection, useOpenOnTab, useAddressRows,
  useTabSwitch, useReveal, usePane, rcmRowActions, pinAndFocus, useRcmMoves, useMeasurementActions, modelActions, missionActions, taskActions,
  rowMenus, useDetailsAcross, useTreeLevels, treeChanges, useExplorerStatus, buildColumns, buildMeasurementTable, buildModelTable, buildMissionTable,
  buildTaskTable, buildOperationsTable, useExplorerTable, buildMeasurementMenu, buildModelMenu, buildTaskMenu, buildExports, buildHead, useRcmSide, buildSummary,
  buildMeasurementSide, buildModelSide, buildMissionSide, buildTaskSide, buildPaneSide, buildSide, useTreeAsk, explorerLayout,
} from "../features/explorer/index.js";

// Assets › Explorer: one page, one tree pane over the whole
// register, arranged by positions or by locations (the switch in the pane's
// heading, and the address follows: ?arrange=). The
// tree is a second-level menu beside the site menu; the panel beside it shows
// the row picked; its heading's "…" menu has "Open the full page" for the
// position's (or location's, or item's) own page. On a phone the tree is the whole screen
// and picking a row slides to the panel; Back (or the phone's back gesture)
// slides back.
//
// With no ?arrange=, it opens on the arrangement used last on this device
// (else Positions) and says so in the address. ?place=none (from the Assets
// list's last row): only the positions at no location yet. ?sel=<id>: open
// with that row picked. The old Positions, Items and Locations addresses
// redirect here (redirects.js).
//
// The panel has tabs (explorerTabs.js): ?tab=rcm opens a position's RCM, and
// the tab stays as you walk the tree (rows without it show Summary); the
// address keeps the position picked (?sel=).
//
// On the RCM tab the tree and the RCM are one table (TreePane with its
// columns): the tree, arranged by positions, is the first column, each
// position's functions › functional failures › failure modes nested in it,
// and every row has the RCM's columns beside it; the panel's heading sits over
// it. Picking a function, failure or mode opens its details beside the table.
// Under each failure mode, one row per task of its decision (the fifth level,
// explorerRcm.js modeTaskRows): picked, its own details (kind and interval,
// what's done when found, instructions, evidence, what it serves, logistics).
// A task row is addressed like any row: ?tab=rcm&sel=T:<mode>:<task>.
// Each row's menu (right-click, its ⋯ button, or Shift+F10) adds inside it (a
// function on a position, a functional failure on a function, a failure mode
// on a functional failure) and has the row's other actions; the tree grows. On the Summary tab the tree is the positions alone
// and the page about the row picked is beside it. Full screen (F, Esc to leave)
// gives the tree and the panel the whole screen, as the RBD editor's.
//
// The panel's heading has the same two controls on every tab: the "…" menu
// (the tab's own items that aren't a row's: the RCM's Import worksheet… (an
// FMEA / RCM worksheet), Export CSV and Columns…; the Maintenance tab's Import
// maintenance plan… (the plan a position has, one task per row); Open the full
// page last) and Full screen. Adding,
// pinning and the row's other changes are in the tree's row menu.
//
// "Pin this branch" (a row's menu, or its right-click) shows
// only that row and what's inside it (treePin.js): ?pin=<id>, so Back un-pins
// and a link opens pinned; not remembered on this device. The tree's column
// header says so ("Pinned: <name>", its path in the tooltip, and a ✕ to show
// everything; on a phone the pinned row itself), with no row of its own, and
// "Show whole tree" heads the ⋯ menu. The way up in the panel's heading still shows the whole path: a crumb
// above the pinned row moves the pin up to it. Asked to show a row outside the
// branch (?sel=, a link, a new row), the page shows the whole tree again and
// says so; a pinned row that's gone (retired, deleted) quietly un-pins.
//
// "Focus ›" in a row's menu (both tabs; treeIsolate.js) is a one-off change
// to what's open: every other branch closes (still on show), the rows above
// it stay open, and it opens 1, 2 or 3 levels below it, or all of them. Then
// it's picked and brought into view. Nothing is hidden and the address stays.
//
// The RCM tab's row menus: Move to… (and a failure mode's Move a task…) on
// every row that moves, with the mouse too: one picker for every kind
// (RcmMoveModal), the way to move without dragging and the easy way to move a
// long way. Move up / down (and a standard's) are offered only where there's
// no dragging: on a phone, and in a menu opened from the keyboard (Shift+F10
// or the Menu key), so the keyboard can still make every move a drag can.
//
// Switching tabs moves nothing but what's meant to change (a wide screen): the
// same frame on both (TreePane's two slim rows over the tree, the panel's
// heading and tabs in them), the tree as wide on both, its scroll, what's open
// and the row picked kept, and the focus left on the tab picked.

// Scoped to one tree (`root`, or ?root=: a product's design from its page, an
// item's tree from Items) it shows that tree alone, by position; unscoped, it
// leaves the products' designs and items' trees out (products.js). `tabKey`:
// the address's name for its tabs (?view= on a product's page). `heading`: the
// picked row's heading level (1 where the tree is the page, as a product's is).
export default function AssetExplorer({ root: rootProp = null, tabKey = "tab", title: titleProp = null, heading: headingProp = null }) {
  // This render's names (features/explorer/index.js says how the parts share them): each part reads
  // the ones it needs and adds its own, in the order below.
  const scope = { headingProp, rootProp, tabKey, titleProp };
  useExplorerAddress(scope);
  useExplorerState(scope);
  useTreeRead(scope);
  useTableState(scope);
  useExplorerRows(scope);
  useShownRows(scope);
  useSelection(scope);
  useOpenOnTab(scope);
  useAddressRows(scope);
  useTabSwitch(scope);
  useReveal(scope);
  usePane(scope);
  rcmRowActions(scope);
  pinAndFocus(scope);
  useRcmMoves(scope);
  useMeasurementActions(scope);
  modelActions(scope);
  missionActions(scope);
  taskActions(scope);
  rowMenus(scope);
  useDetailsAcross(scope);
  useTreeLevels(scope);
  treeChanges(scope);
  useExplorerStatus(scope);
  buildColumns(scope);
  buildMeasurementTable(scope);
  buildModelTable(scope);
  buildMissionTable(scope);
  buildTaskTable(scope);
  buildOperationsTable(scope);
  useExplorerTable(scope);
  buildMeasurementMenu(scope);
  buildModelMenu(scope);
  buildTaskMenu(scope);
  buildExports(scope);
  buildHead(scope);
  useRcmSide(scope);
  buildSummary(scope);
  buildMeasurementSide(scope);
  buildModelSide(scope);
  buildMissionSide(scope);
  buildTaskSide(scope);
  buildPaneSide(scope);
  buildSide(scope);
  useTreeAsk(scope);
  return explorerLayout(scope);
}
