// The Explorer's address: which tree, tab and arrangement the URL asks for, and changing its query.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useWorkspace } from "../../WorkspaceProvider.jsx";
import { TREE_TABLE_TABS, addressTab, forecastRedirect, maintenanceRedirect, positionsTreeLock } from "../../explorerTabs.js";
import { ARRANGEMENTS, arrangementFor, loadTreeState } from "../../assetTree.js";
import { EXPLORER_LABEL } from "../../navigation.js";
import usePhone from "../../usePhone.js";
import { scopeHasClasses } from "../../products.js";
import { useWorkManagementOn } from "../../ConfigProvider.jsx";
import { useNarrowTable, useWideTable } from "./pieces.js";

// What the address asks for: the tree's root, the tab, the arrangement, and the two ways to change the query.
export function useExplorerAddress(scope) {
  const { headingProp, rootProp, tabKey, titleProp } = scope;
  // Work management off (workManagement.js): an event logged raises nothing.
  const workOrders = useWorkManagementOn();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const root = rootProp || params.get("root") || null;
  const { workspace, activeTeam } = useWorkspace();
  const phone = usePhone();
  const narrow = useNarrowTable();
  const wide = useWideTable();
  const saved = useMemo(() => loadTreeState(workspace), [workspace]);
  const tab = addressTab(params.get(tabKey), { arrange: params.get("arrange"), sel: params.get("sel") });
  // The tree-table: the RCM tab, or the FME(C)A tab (the same table with the
  // worksheet's columns and its own graft; `fmeaOn` says which).
  const fmeaOn = tab === "fmea";
  const rcmOn = tab === "rcm" || fmeaOn;
  // The Measurements tab is a tree-table too (Derryn, 9 Nov 2026: "line up with the
  // tree, just like in the RCM table"): each position's measurement rows hang under
  // it, with the table's columns beside them. `tableOn`: either table.
  const measOn = tab === "measurements";
  // The Models tab (Derryn, 9 Nov 2026): the models on each position hang under it, the same way.
  const modelsOn = tab === "models";
  // Its missions (Derryn, 22 Nov 2026: "A mission is a sub item on the tree to covariate and RBD
  // models"): rows under the model each is flown on, in the same tree-table (nestMissions). It was
  // a view of its own (?tab=missions, which opens this tab now).
  // The Missions tab (Derryn, 23 Nov 2026: step 3 of the missions plan): every mission here and
  // below, under the position it lives on, each with its phases and their covariates and node
  // status rules (graftMissions). A mission opens with its setup and its two answers.
  const missionTabOn = tab === "missions";
  const missionsOn = modelsOn || missionTabOn;
  // The Maintenance tab (Derryn, 22 Nov 2026): each position's tasks hang under it, the same way,
  // with a roll-up at every level (explorerTasks.js); its packages sit at the meeting point of
  // their tasks. No forecasts in the tree (Derryn, 23 Nov 2026: quick one-off work lives in the left
  // menu's tools; Forecast… went to Decisions › Forecasts › Spares forecast). One table: no
  // inner views (an old ?mview= or ?tab=lsa address becomes the table's own, maintenanceRedirect).
  const tasksOn = tab === "maintenance";
  // The Operations tab (Derryn, 23 Nov 2026): how each position runs, as columns on the
  // position's own row (explorerOperations.js); a position's details are its operating plan.
  const opsOn = tab === "operations";
  // A tree-table tab: the tree is by positions on it, and the switch is locked (positionsTreeLock).
  const tableOn = TREE_TABLE_TABS.has(tab);
  const arrangeLock = positionsTreeLock(tab);
  // RCM (and the FME(C)A) is by position: on its tab the tree is arranged by positions.
  // One tree on show (a product's design, an item's tree) opens by positions; its
  // Locations (?arrange=locations) are its own layout, never what's remembered here.
  // An asset's tree has Classes too (?arrange=classes): the classes of what's fitted
  // inside that asset, and nothing else's (a design has nothing fitted, so no Classes).
  const [read, setData] = useState(null);
  // The tree read is for the root it was read with: a new root (Classes on the picked row's asset,
  // an asset opened on its own) takes the address at its word until its own read
  // is in, and the last tree isn't drawn meanwhile (another asset's rows never show in this one's).
  const [dataRoot, setDataRoot] = useState(root);
  const data = dataRoot === root ? read : null;
  const scopedClasses = !!root && scopeHasClasses(data, { ownPage: !!rootProp });
  // An asset opened on its own (never a product's design, which has its own page): it can be merged
  // into another asset, and a row inside it made its own asset (assetMerge.js).
  const assetTree = !!root && !rootProp && data?.scope?.kind !== "design";
  const unitBranch = root && data?.scope?.kind === "unit" ? { id: root, name: data.scope.name || "(no name)" } : null;
  const mode = arrangementFor({ param: params.get("arrange"), remembered: saved.mode, rcm: !!arrangeLock, scoped: !!root, classes: scopedClasses });
  const notPlaced = mode === "positions" && params.get("place") === "none";
  const title = titleProp || EXPLORER_LABEL;
  // Inside a product's page (its own h1), the picked row's name is an h2.
  const heading = headingProp ?? (rootProp ? 2 : 1);
  const treeLabel = ARRANGEMENTS.find((a) => a.value === mode).tree;

  // The address always says the arrangement, so it can be shared as it is.
  useEffect(() => {
    if (rootProp || params.get("arrange") === mode) return; // a product's page keeps its own address
    const q = new URLSearchParams(params);
    q.set("arrange", mode);
    navigate(`${location.pathname}?${q}${location.hash}`, { replace: true, state: location.state });
  }, [params, mode, navigate, location, rootProp]);

  const setQuery_ = useCallback((change) => {
    const q = new URLSearchParams(params);
    change(q);
    if (q.toString() === params.toString()) return;
    navigate(`${location.pathname}?${q}${location.hash}`, { replace: true, state: location.state });
  }, [params, navigate, location]);
  // An old address of an Explorer forecast (?forecast=, ?mview=forecast or spares, a Forecast row
  // picked): the spares forecast in the left menu, filled in from that position or task.
  useEffect(() => {
    const to = forecastRedirect(params, { tabKey });
    if (to) navigate(to, { replace: true });
  }, [params, tabKey, navigate]);
  // An old address of the Maintenance tab's inner views (?tab=lsa, ?mview=packages, …): the one
  // table's own (a package open, a task's What it needs), in place.
  useEffect(() => {
    if (forecastRedirect(params, { tabKey })) return;
    const to = maintenanceRedirect(params, { tabKey });
    if (to) navigate(`${location.pathname}?${to}${location.hash}`, { replace: true, state: location.state });
  }, [params, tabKey, navigate, location]);
  // A change Back should undo (pinning a branch, and un-pinning it).
  const pushQuery = useCallback((change, state) => {
    const q = new URLSearchParams(params);
    change(q);
    if (q.toString() === params.toString()) return;
    navigate(`${location.pathname}?${q}${location.hash}`, { state });
  }, [params, navigate, location]);
  Object.assign(scope, {
    workOrders, navigate, location, params, root, activeTeam, workspace, phone, narrow, wide, saved, tab, fmeaOn, rcmOn, measOn, modelsOn,
    missionTabOn, missionsOn, tasksOn, opsOn, tableOn, arrangeLock, setData, setDataRoot, data, scopedClasses, assetTree, unitBranch, mode, notPlaced,
    title, heading, treeLabel, setQuery_, pushQuery,
  });
}
