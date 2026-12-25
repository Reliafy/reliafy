// Changing the Explorer's tab, full screen's key, and the layout kept on this device.
import { useCallback, useEffect, useRef } from "react";
import { VIEW_PARAMS } from "../../measurementsTab.js";
import { TABLE_PANES } from "../../tablePane.js";
import { IMPORT_DISCARD } from "../../components/ImportPane.jsx";
import { CHIP_IDS as FMEA_CHIP_IDS } from "../../fmeaWorksheet.js";
import { hasOpenLayer, isFullScreenKey } from "../../fullScreen.js";
import { EXPLORER_PANEL_TABS } from "../../explorerTabs.js";
import { carryOver, loadTreeState, saveTreeState } from "../../assetTree.js";

// Changing tab, the F key for full screen, and the layout remembered on this device.
export function useTabSwitch(scope) {
  const {
    rootProp, tabKey, params, root, workspace, phone, tab, data, mode, setQuery_, openBy, selected, setSelected, width, widthSet, collapsed, setChips,
    setRpnRaw, paneDirty, toggleFull, confirm, sheetFor, sheetDirty, setRcmFocus, setPanel, setEditing, setFsort, whole, focusRow,
  } = scope;

  // `view`: the ?mview= of a panel tab's inner view (explorerTabs.js PANEL_TABS: Maintenance's
  // Packages and Forecast); null or left out, none. The same tab with another view changes only that.
  // Another tab closes the pane open beside the table (a mission with a phase being added, how a
  // position runs): it asks first when something in the pane isn't saved (false: told to stay).
  const setTab = async (t, opts = {}) => {
    if (t !== tab && paneDirty.current && (scope.paneKind === "mission" || scope.paneKind === "plan")) {
      if (!(await confirm(TABLE_PANES[scope.paneKind].discard))) return false;
      paneDirty.current = false;
    }
    if (t !== tab && !(await scope.leaveTask())) return false;
    if (t !== tab && sheetFor && sheetDirty.current && !(await confirm(IMPORT_DISCARD))) return false;
    setTabNow(t, opts);
    return true;
  };
  const setTabNow = (t, { view = null } = {}) => {
    if (t === tab) {
      // The tab pressed again with a report open on it: back to its list.
      if (t === "reports" && params.get("report")) setQuery_((q) => q.delete("report"));
      if (EXPLORER_PANEL_TABS && (params.get("mview") || null) !== view) {
        setQuery_((q) => {
          if (view) q.set("mview", view);
          else q.delete("mview");
          // A package or task open in the view left goes with it.
          for (const k of ["package", "task", "packaging", "mtask", "addtask", "rates", "forecast", "mpkg", "needs"]) q.delete(k);
        });
      }
      return;
    }
    setEditing(null);
    // The Maintenance tab's Tasks view is a tree-table too, by positions or by locations alike.
    const toTasks = t === "maintenance" && !view;
    const toTable = t === "rcm" || t === "fmea" || t === "measurements" || t === "models" || t === "missions" || toTasks;
    if (!toTable) {
      // Back to Summary: the rows below positions go; the selection is the position they were on.
      setRcmFocus(null);
      setPanel(false);
    }
    // Each tab's own chips go with it (the FME(C)A's and the RCM's are about
    // different columns); between the two tables the row picked stays (the
    // same keys), a row the other table hasn't falling back to its position.
    if (t !== "rcm") setChips((c) => c.filter((x) => !["undecided", "hidden", "check"].includes(x)));
    if (t !== "fmea") setChips((c) => c.filter((x) => !FMEA_CHIP_IDS.includes(x)));
    if (t !== "fmea") setFsort(null);
    if (t !== "fmea") setRpnRaw("");
    if (t !== "models") setChips((c) => c.filter((x) => x !== "stale"));
    if (toTable && tab !== "summary" && focusRow?.type === "pos") setPanel(false);
    let keep = null;
    if (toTable && mode !== "positions") {
      keep = carryOver(focusRow, "positions", { display: whole, positions: data?.positions });
      if (keep) setSelected((s) => ({ ...s, positions: keep }));
    }
    setQuery_((q) => {
      if (t === "summary") q.delete(tabKey);
      else q.set(tabKey, t);
      if (EXPLORER_PANEL_TABS) {
        if (view) q.set("mview", view);
        else q.delete("mview");
      }
      if (toTable && !toTasks) q.set("arrange", "positions");
      // How a position runs goes with the Operations tab: left in the address, it would bring
      // Summary and Monitoring straight back there (pane.js, for an old address).
      if (t !== "operations") q.delete("plan");
      // The report open in the Failure reports tab goes with the tab.
      if (t !== "reports") q.delete("report");
      // And the packaging open in the LSA tab.
      if (t !== "lsa") q.delete("packaging");
      // And a task, its Add task or the trade rates open in the Maintenance tab.
      if (t !== "maintenance") for (const k of ["mtask", "addtask", "rates", "below", "forecast", "mpkg", "needs"]) q.delete(k);
      // So does a point or channel open in full in the Measurements tab.
      if (t !== "measurements") for (const k of VIEW_PARAMS) q.delete(k);
    });
  };

  // F toggles full screen (not while typing, nor with a dialog or menu open,
  // nor with a modifier: Ctrl+F still finds); Esc leaves it. In the tree too:
  // there F is full screen, not a jump to a row starting with F (TreePane's
  // fullScreenKey); the other letters still jump.
  useEffect(() => {
    if (phone) return undefined;
    const onKey = (e) => {
      if (e.defaultPrevented || !isFullScreenKey(e) || hasOpenLayer(document)) return;
      // In the RBD builder (the table area), F is the builder's own full screen.
      if (e.target?.closest?.(".rbd-shell")) return;
      e.preventDefault();
      toggleFull();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [phone, toggleFull]);

  // Remembered on this device, a moment after each change, and on the way out.
  const latest = useRef(null);
  latest.current = { mode, open: openBy, selected, width, widthSet, collapsed };
  // One tree on show (an asset opened on its own, an item's tree) keeps only the pane's own layout
  // (its width, folded or not): what's open and picked there isn't the whole Explorer's.
  const keepLayout = useCallback(() => {
    const now = latest.current;
    if (!root) return saveTreeState(workspace, now);
    if (rootProp) return undefined;
    return saveTreeState(workspace, { ...loadTreeState(workspace), width: now.width, widthSet: now.widthSet, collapsed: now.collapsed });
  }, [workspace, root, rootProp]);
  useEffect(() => {
    const t = setTimeout(keepLayout, 200);
    return () => clearTimeout(t);
  }, [keepLayout, mode, openBy, selected, width, widthSet, collapsed]);
  useEffect(() => {
    if (root && rootProp) return undefined;
    const flush = keepLayout;
    window.addEventListener("pagehide", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      flush();
    };
  }, [keepLayout, root, rootProp]);
  Object.assign(scope, { setTab, latest });
}
