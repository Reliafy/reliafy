// The Explorer's rows on show: pin, filter, open rows, the flat list.
import { useEffect, useMemo, useState } from "react";
import { anyFilter, dueOrder, graftTasks, keepShown, shownTasks } from "../../explorerTasks.js";
import { chipCounts as fmeaChipCounts, rpnAtLeast, rpnMinOf, siblingOrder as fmeaOrder } from "../../fmeaWorksheet.js";
import { computeFilter, filterOpen, flatten, levelSet } from "../../assetTree.js";
import { pinDisplay, pinTarget } from "../../treePin.js";

// The rows on show: the pinned branch, the filter, what's open, the flat list.
export function useShownRows(scope) {
  const {
    params, phone, fmeaOn, tasksOn, data, mode, notPlaced, setQuery_, openBy, query, chips, rpnRaw, fopen, setFopen, fsort, tsort, tfilters,
    setTpicked, setTmode, setPkgPane, setDraftAt, base, ptasks, whole,
  } = scope;
  // A branch pinned (?pin=): the pane's tree starts at that row, and
  // everything below (open rows, levels, the filter, counts) works on it alone.
  const pinParam = params.get("pin");
  const pinKey = data ? pinTarget(whole, mode, pinParam) : null;
  const display = useMemo(() => (pinKey ? pinDisplay(whole, pinKey) : whole), [whole, pinKey]);
  const [pinNote, setPinNote] = useState(null);
  // A pinned row that isn't in the tree (retired, deleted, or not one this
  // arrangement shows): quietly the whole tree again.
  useEffect(() => {
    if (data && pinParam && !pinKey) setQuery_((q) => q.delete("pin"));
  }, [data, pinParam, pinKey, setQuery_]);
  useEffect(() => {
    if (!pinNote) return undefined;
    const t = setTimeout(() => setPinNote(null), 8000);
    return () => clearTimeout(t);
  }, [pinNote]);
  // How many failure modes each FME(C)A filter keeps (beside it in the ⋯ menu).
  const fmeaChipCount = useMemo(() => (fmeaOn ? fmeaChipCounts(display) : null), [fmeaOn, display]);
  // The FME(C)A's RPN floor: only failure modes at or above it, the tree's order kept.
  const rpnMin = fmeaOn ? rpnMinOf(rpnRaw) : null;
  const filter = useMemo(() => {
    if (!data) return null;
    const placed = notPlaced ? (r) => r.type === "pos" && !r.ref.location : null;
    const floor = rpnAtLeast(rpnMin);
    const extra = placed && floor ? (r) => placed(r) && floor(r) : placed || floor;
    return computeFilter(display, { query, chips, extra });
  }, [data, display, query, chips, notPlaced, rpnMin]);
  useEffect(() => setFopen(filter ? filterOpen(filter) : null), [filter, setFopen]);
  // The Maintenance tab opens its levels, not its tasks', packages' or Forecast rows' insides
  // (a level chosen, Open everything included, too: each Forecast row opened reads a forecast).
  const levelsOnly = (d, set) => {
    if (!d?.tasks && !whole?.tasks) return set;
    const out = new Set(set);
    for (const k of set) if (typeof k === "string" && /^(M[TPF]|mpref):/.test(k)) out.delete(k);
    return out;
  };
  const defaultOpen = useMemo(() => {
    const out = levelSet(whole, 2);
    return levelsOnly(whole, out);
  }, [whole]);
  const baseOpen = openBy[mode] || defaultOpen;
  const open = filter ? fopen || filterOpen(filter) : baseOpen;
  // The FME(C)A tab's sort (a column header clicked): the failure modes under
  // each function in that order; the tree itself stays as it is.
  const order = useMemo(() => (fmeaOn && fsort ? fmeaOrder(display, fsort) : tasksOn && tsort ? dueOrder(display, tsort) : null),
    [fmeaOn, fsort, tasksOn, tsort, display]);
  const { list, index } = useMemo(() => flatten(display, open, filter, order), [display, open, filter, order]);
  // The Maintenance tab's column filters offer the values of the tasks on show in the open part of
  // the tree (Derryn, 22 Nov 2026: "filterable (to what is open in the tree)"), as it is without them.
  const taskFilterOn = tasksOn && anyFilter(tfilters);
  const tasksShown = useMemo(() => {
    if (!tasksOn || !ptasks.tasks) return [];
    if (!taskFilterOn) return shownTasks(display, list);
    const all = graftTasks(base, ptasks.tasks);
    const shown = pinKey && all.rows.has(pinKey) ? pinDisplay(all, pinKey) : all;
    return shownTasks(shown, flatten(shown, open).list);
  }, [tasksOn, ptasks.tasks, taskFilterOn, display, list, base, pinKey, open]);
  // The tasks picked that are still on show (a read, a filter, a branch closed, another tab).
  useEffect(() => setTpicked((s) => (tasksOn ? keepShown(s, index) : s.size ? new Set() : s)), [index, tasksOn, setTpicked]);
  useEffect(() => { if (!tasksOn || !phone) setTmode(false); }, [tasksOn, phone, setTmode]);
  useEffect(() => { if (!tasksOn) { setPkgPane(null); setDraftAt(null); } }, [tasksOn, setPkgPane, setDraftAt]);
  Object.assign(scope, {
    pinKey, display, pinNote, setPinNote, fmeaChipCount, rpnMin, filter, levelsOnly, defaultOpen, open, index, list, tasksShown,
  });
}
