// The Explorer (Assets › Explorer, views/AssetExplorer.jsx), in parts.
//
// The page was one function; it is now that function's body cut, in its own order, into parts.
// A part is a function that takes `scope`: one plain object, made new on every render, that holds
// the page's names for that render. A part reads the names it needs at its top
// (const { tab, data } = scope), does its work, and adds the names other parts read
// (Object.assign(scope, { … })). So each part's first and last lines say what it depends on and
// what it gives.
//
// - A name starts with use when the part calls hooks; the others are plain functions (build… makes
//   something drawn: a table, a menu, a side). Neither is a
//   component: the page calls them all, once each, on every render, so the hooks run in one fixed order.
// - The order is the page's (AssetExplorer.jsx lists it) and it matters: effects run in it, and a part
//   can read at its top only what an earlier part added.
// - A function that runs after the render (a click's handler, an effect) may call something a later
//   part adds: it reads it as scope.name at that moment. The later part adds such a name straight
//   after declaring it (scope.name = name).
// - A tab's file (rcm, measurements, models, missions, tasks, operations) holds that tab's parts: its
//   actions, its table, its heading menu and its details. The other files are the page's own jobs.
// - explorerScope.test.js checks every name read from scope is one an earlier (or, for scope.name,
//   a later) part adds.
export { useExplorerAddress } from "./address.js";
export { useExplorerState } from "./state.js";
export { useTreeRead } from "./treeRead.js";
export { useTableState } from "./tableState.js";
export { useExplorerRows } from "./rows.js";
export { useShownRows } from "./shownRows.js";
export { useSelection } from "./selection.js";
export { useOpenOnTab } from "./openOnTab.js";
export { useAddressRows } from "./addressRows.js";
export { useTabSwitch } from "./tabSwitch.js";
export { useReveal } from "./reveal.js";
export { usePane } from "./pane.js";
export { rcmRowActions, useRcmSide } from "./rcm.jsx";
export { pinAndFocus } from "./pinFocus.js";
export { useRcmMoves } from "./rcmMoves.js";
export { useMeasurementActions, buildMeasurementTable, buildMeasurementMenu, buildMeasurementSide } from "./measurements.jsx";
export { modelActions, buildModelTable, buildModelMenu, buildModelSide } from "./models.jsx";
export { missionActions, buildMissionTable, buildMissionSide } from "./missions.jsx";
export { taskActions, buildTaskTable, buildTaskMenu, buildTaskSide } from "./tasks.jsx";
export { rowMenus } from "./rowMenu.js";
export { useDetailsAcross } from "./detailsAcross.js";
export { useTreeLevels } from "./treeLevels.js";
export { treeChanges } from "./treeChanges.js";
export { useExplorerStatus } from "./status.jsx";
export { buildColumns, useExplorerTable } from "./table.jsx";
export { buildOperationsTable } from "./operations.jsx";
export { buildExports } from "./exports.js";
export { buildHead } from "./head.jsx";
export { buildSummary } from "./summary.jsx";
export { buildPaneSide } from "./paneSide.jsx";
export { buildSide } from "./side.jsx";
export { useTreeAsk } from "./treeAsk.jsx";
export { explorerLayout } from "./layout.jsx";
