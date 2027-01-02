// Revealing and picking a row in the Explorer's tree.
import { useCallback, useEffect, useRef, useState } from "react";
import { isMeasRow } from "../../explorerMeasurements.js";
import { isMissionRow } from "../../explorerMissions.js";
import { isMaintRow, isPackageRef, taskKey } from "../../explorerTasks.js";
import { isModelRow } from "../../explorerModels.js";
import { isRcmRow, positionOf } from "../../explorerRcm.js";
import { ancestorsOf, filterOpen } from "../../assetTree.js";

const DOUBLE_CLICK = 300; // ms between a double-click's two clicks

// Bringing a row into view (`reveal`) and picking one (`pick`).
export function useReveal(scope) {
  const {
    navigate, location, params, phone, fmeaOn, rcmOn, tasksOn, opsOn, tableOn, data, mode, setQuery_, byHand, setOpenBy, selected, setSelected, setFopen,
    setScrollTo, pending, setRcmFocus, panel, setPanel, ptasks, whole, pinKey, display, setPinNote, filter, showToo, defaultOpen,
  } = scope;

  const setOpenSet = (next) => {
    byHand.current = true;
    if (filter) setFopen(next);
    else setOpenBy((o) => ({ ...o, [mode]: next }));
  };

  // Open the way down to a row, pick it and bring it into view.
  const reveal = useCallback((key) => {
    if (!display.rows.has(key)) return;
    const up = ancestorsOf(display, key);
    if (filter) { showToo(key); setFopen((s) => new Set([...(s || filterOpen(filter)), ...up])); }
    else setOpenBy((o) => ({ ...o, [mode]: new Set([...(o[mode] || defaultOpen), ...up]) }));
    const r = display.rows.get(key);
    if (isRcmRow(r) || isMeasRow(r) || isModelRow(r) || isMissionRow(r) || isMaintRow(r)) {
      setRcmFocus(key);
      setSelected((s) => ({ ...s, [mode]: positionOf(r) }));
    } else {
      setRcmFocus(null);
      setSelected((s) => ({ ...s, [mode]: key }));
    }
    setScrollTo({ key, at: Date.now() });
  }, [display, filter, mode, defaultOpen, setOpenBy, setSelected, setFopen, setScrollTo, setRcmFocus, showToo]);
  scope.reveal = reveal;
  // A link to a task (?mtask=): its row picked and brought into view once the tasks are in.
  const mtaskShown = useRef(null);
  useEffect(() => {
    const id = tasksOn ? params.get("mtask") : null;
    if (!id || mtaskShown.current === id || !display.rows.has(taskKey(id))) return;
    mtaskShown.current = id;
    reveal(taskKey(id));
    setPanel(true); // its details open (so Expand, and ?wide=1 on Back, take them across the table)
  }, [tasksOn, params, display, reveal, setPanel]);
  // A response asked for (?respond=&fm=) that's there already: it opens, rather than a second one.
  useEffect(() => {
    const kind = tasksOn ? params.get("respond") : null;
    const fm = params.get("fm");
    if (!kind || !fm || !ptasks.tasks) return;
    const hit = ptasks.tasks.find((t) => t.trigger?.kind === kind && t.trigger?.failure_mode_id === fm);
    if (hit) setQuery_((q) => { q.set("mtask", hit.id); for (const k of ["addtask", "respond", "fm"]) q.delete(k); });
  }, [tasksOn, params, ptasks.tasks]); // eslint-disable-line react-hooks/exhaustive-deps

  // Something added in place in the details (a new row of one of its lists):
  // the way down to it opened in the tree, once the RCM is read again, the
  // pick staying where it is (the details keep adding to the same list).
  const openNew = useRef(null);
  const [newTick, setNewTick] = useState(0);
  useEffect(() => {
    const id = openNew.current;
    if (!id || !display.rows.has(id)) return;
    openNew.current = null;
    const up = ancestorsOf(display, id);
    if (filter) { showToo(id); setFopen((s) => new Set([...(s || filterOpen(filter)), ...up])); }
    else setOpenBy((o) => ({ ...o, [mode]: new Set([...(o[mode] || defaultOpen), ...up]) }));
  }, [display, filter, mode, defaultOpen, newTick, setOpenBy, setFopen, showToo]);

  // A row asked for by the address, or carried over from another arrangement;
  // else the one remembered, brought into view once the tree is drawn.
  const shown = useRef(null);
  useEffect(() => {
    if (!data) return;
    // Asked for a row outside the pinned branch: the whole tree again, and say so.
    const want = pending.current;
    if (want && pinKey && !display.rows.has(want) && whole.rows.has(want)) {
      setPinNote("Showing the whole tree again");
      setQuery_((q) => q.delete("pin"));
      return;
    }
    if (pending.current && display.rows.has(pending.current)) {
      const key = pending.current;
      pending.current = null;
      shown.current = mode;
      reveal(key);
    } else if (shown.current !== mode) {
      // Once per arrangement, as soon as the tree is in, whether or not a row
      // was remembered: else, with none remembered, the first row picked by a
      // click would be "revealed" here as the position it's on, taking the
      // pick off a function, failure or mode just clicked.
      shown.current = mode;
      if (display.rows.has(selected[mode])) reveal(selected[mode]);
    }
  }, [data, display, whole, pinKey, reveal, mode, selected, setQuery_, pending, setPinNote]);

  const detailKey = phone ? location.state?.treeDetail : null;
  // A click on a cell that a double-click edits: the details wait for the second click, or their opening
  // would move the columns under the pointer (the RCM's give way to them). A double-click only edits.
  const waiting = useRef(null);
  const holdPanel = () => clearTimeout(waiting.current);
  useEffect(() => () => clearTimeout(waiting.current), []);
  const showPanel = (cell) => {
    holdPanel();
    if (cell && rcmOn && !panel && !phone) waiting.current = setTimeout(() => setPanel(true), DOUBLE_CLICK);
    else setPanel(true);
  };
  const pick = (key, opts = {}) => {
    const r = display.rows.get(key);
    // A reference row (a failure below that causes one above) goes to the real row.
    if (r?.type === "cause" && opts.go) return reveal(r.ref.cause_id);
    // A package's task (listed under it) goes to the task under its own position.
    if (isPackageRef(r) && opts.go) return reveal(r.ref.task_key);
    if (isRcmRow(r) || isMeasRow(r) || isModelRow(r) || isMissionRow(r) || isMaintRow(r)) {
      setRcmFocus(key);
      setSelected((s) => ({ ...s, [mode]: positionOf(r) }));
      if (opts.go) showPanel(opts.cell);
      return;
    }
    setRcmFocus(null);
    setSelected((s) => ({ ...s, [mode]: key }));
    // On the FME(C)A tab a position's own details (its criticality matrix) are beside the table.
    if ((fmeaOn || rcmOn) && r?.type === "pos" && opts.go) setPanel(true);
    // The Operations tab: a position's details are its operating plan, beside the table.
    if (opsOn && r?.type === "pos" && opts.go && scope.paneQuery?.id !== key) {
      scope.leavePane().then((ok) => ok && scope.openPane("plan", { id: key, name: r.ref.name || "(no name)" }));
      return;
    }
    if (phone && opts.go && !tableOn) navigate(location.pathname + location.search, { state: { treeDetail: key, fromTree: true } });
  };
  Object.assign(scope, { setOpenSet, openNew, setNewTick, detailKey, pick, holdPanel });
}
