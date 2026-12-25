// What the Explorer's tree opens when a tab opens.
import { useLayoutEffect, useRef } from "react";
import { openForMeasurements } from "../../explorerMeasurements.js";
import { isMissionRow, openForMissions } from "../../explorerMissions.js";
import { openForTasks } from "../../explorerTasks.js";
import { isModelRow, openForModels } from "../../explorerModels.js";
import { newStandardRows, openFor, standardKeys } from "../../explorerRcm.js";
import { firstSight, openDown } from "../../explorerOpenDown.js";
import { levelSet } from "../../assetTree.js";

// What opens in the tree when a tab opens: the position picked, down to that tab's rows.
export function useOpenOnTab(scope) {
  const {
    root, tab, byHand, rcmOn, measOn, modelsOn, missionsOn, tasksOn, mode, openBy, setOpenBy, selected, rcm, meas, pmodels, strategyList, pmissions, ptasks, whole,
    display, defaultOpen, selPos, pending,
  } = scope;
  // The row the page shows picked: a product's page, or an asset just opened, shows its first row picked
  // before anything has been. A row the address asks for is waited for instead: it's picked in a moment.
  const at = display.rows.has(selected[mode]) || pending.current != null ? selected[mode] : selPos;

  // Seen for the first time: remembered on this device where the open rows are (the whole Explorer's), and
  // for as long as the page is open where they aren't (one asset's or a product's tree, tabSwitch.js). Never
  // once rows have been opened or closed by hand on the page.
  const sights = useRef(new Set());
  const first = (key) => {
    if (byHand.current) return false;
    if (!root) return firstSight(tab, key);
    const id = `${tab}:${key}`;
    if (sights.current.has(id)) return false;
    sights.current.add(id);
    return true;
  };

  // Opening the RCM tab opens the position picked down to its failure modes
  // (once each time the tab opens; what's open after that is yours). Before the
  // tab is drawn, so its rows don't appear closed for a frame and then open.
  const openedRcm = useRef(false);
  useLayoutEffect(() => {
    if (!rcmOn) {
      openedRcm.current = false;
      return;
    }
    if (!rcm || openedRcm.current || !display.rows.has(at)) return;
    openedRcm.current = true;
    // Seen for the first time and with few rows below: open all the way down (explorerOpenDown.js).
    const down = openDown(display, at, "modes");
    const more = down && first(at) ? [...openFor(display, at), ...down] : openFor(display, at);
    setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [rcmOn, rcm, display, whole, at, setOpenBy, tab, root]); // eslint-disable-line react-hooks/exhaustive-deps

  // A standard row (or a "No standard" row) that arrives with a read under a
  // function that is open opens too, so the functional failures on show stay
  // on show when they move under it (the one text split into a list, a first
  // standard added, a failure re-pointed). The rows known from the read
  // before are remembered; the first read is the baseline (openFor opens the
  // position picked).
  const stdSeen = useRef(null);
  useLayoutEffect(() => {
    if (!rcmOn || !rcm) {
      if (!rcmOn) stdSeen.current = null;
      return;
    }
    if (stdSeen.current === null) {
      stdSeen.current = standardKeys(whole);
      return;
    }
    const now = standardKeys(whole);
    const fresh = newStandardRows(whole, stdSeen.current, openBy.positions || defaultOpen);
    stdSeen.current = now;
    if (fresh.length) setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...fresh]) }));
  }, [rcmOn, rcm, whole, setOpenBy]); // eslint-disable-line react-hooks/exhaustive-deps

  // After a worksheet is imported onto a position: that position opens down to
  // its failure modes once the RCM is read again.
  // Opening the Measurements tab opens the position picked, so its rows show
  // (once each time the tab opens, once its measurements are in).
  const openedMeas = useRef(false);
  useLayoutEffect(() => {
    if (!measOn) { openedMeas.current = false; return; }
    if (!meas.data || openedMeas.current || !display.rows.has(selected.positions)) return;
    openedMeas.current = true;
    const more = openForMeasurements(display, selected.positions);
    setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [measOn, meas.data, display, whole, selected.positions, setOpenBy]);
  // Opening the Modelling tab opens the position picked, so its models show.
  const openedModels = useRef(false);
  useLayoutEffect(() => {
    if (!modelsOn) { openedModels.current = false; return; }
    if (!pmodels.links || openedModels.current || !display.rows.has(selected.positions)) return;
    openedModels.current = true;
    const more = openForModels(display, selected.positions);
    setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [modelsOn, pmodels.links, display, whole, selected.positions, setOpenBy]);
  // A model with a Strategy (one saved for it here) shows it: the picked position's model rows that
  // have one open when the strategies are read (and again after a save).
  useLayoutEffect(() => {
    if (!modelsOn || !strategyList) return;
    const p = display.rows.get(selected.positions);
    const more = (p?.kids || []).filter((k) => isModelRow(display.rows.get(k)) && (display.rows.get(k)?.kids || []).length);
    if (more.length) setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [modelsOn, strategyList, pmodels.links, selected.positions, setOpenBy]); // eslint-disable-line react-hooks/exhaustive-deps
  // The missions read (the Models tab): the way down to the position picked opens, and so do its
  // model rows with missions under them, so its missions show.
  const openedMissions = useRef(false);
  useLayoutEffect(() => {
    if (!missionsOn) { openedMissions.current = false; return; }
    if (!pmissions.links || openedMissions.current || !display.rows.has(selected.positions)) return;
    openedMissions.current = true;
    const hosts = (display.rows.get(selected.positions)?.kids || [])
      .filter((k) => isModelRow(display.rows.get(k)) && (display.rows.get(k)?.kids || []).some((c) => isMissionRow(display.rows.get(c))));
    const more = [...openForMissions(display, selected.positions), ...hosts];
    setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [missionsOn, pmissions.links, display, whole, selected.positions, setOpenBy]);
  // Opening the Maintenance tab opens the position picked, so its tasks show.
  const openedTasks = useRef(false);
  useLayoutEffect(() => {
    if (!tasksOn) { openedTasks.current = false; return; }
    if (!ptasks.tasks || openedTasks.current || !display.rows.has(at)) return;
    openedTasks.current = true;
    const down = openDown(display, at, "tasks");
    const more = down && first(at) ? [...openForTasks(display, at), ...down] : openForTasks(display, at);
    setOpenBy((o) => ({ ...o, [mode]: new Set([...(o[mode] || levelSet(whole, 2)), ...more]) }));
  }, [tasksOn, ptasks.tasks, display, whole, at, mode, setOpenBy, tab, root]); // eslint-disable-line react-hooks/exhaustive-deps
}
