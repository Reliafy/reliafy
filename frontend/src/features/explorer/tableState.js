// The state the Explorer's tree-tables share, and the RCM's read.
import { useLeaveGuard } from "../../useLeaveGuard.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { TABLE_PANES, TASK_DISCARD } from "../../tablePane.js";
import { getRcmOptions } from "../../api.js";
import { useAskText, useConfirm } from "../../components/ConfirmProvider.jsx";
import { useTaskChange } from "../../components/TaskChange.jsx";
import useTreeRcm from "../../components/useTreeRcm.js";
import { loadPrefs, savePrefs } from "../../rcmWorksheet.js";
import { loadPrefs as loadFmeaPrefs, savePrefs as saveFmeaPrefs } from "../../fmeaWorksheet.js";
import { readFmeaOptions } from "../../fmea.js";
import { useDeleteRcm, useDeleteTree } from "../../components/DeleteTree.jsx";

// The longest message the panel's heading shows whole beside the row's name, in characters.
const HEADING_LINE = 80;

// The RCM's read and the state the tree-tables share: the row in focus, the details beside the table, prefs, the message and the toast.
export function useTableState(scope) {
  const { params, root, phone, rcmOn, data, setQuery_, paneDirty, taskDirty, paneKindRef, load } = scope;

  // The RCM tab: the RCM read into the tree, and what's being worked on.
  const askText = useAskText();
  const confirm = useConfirm();
  const taskChange = useTaskChange();
  const deleteTree = useDeleteTree();
  const deleteRcm = useDeleteRcm();
  // Leaving the Explorer (the menu, a link to another page, closing the tab) with the pane's changes
  // unsaved asks first, as picking another row does (persona runs, Dec 2026: a phase of 50 landings
  // was lost on the way to another page, with no warning).
  // Missions only: the other panes keep their place in the address and come back on a reload.
  useLeaveGuard(() => paneDirty.current && paneKindRef.current === "mission", async () => {
    const ok = await confirm(TABLE_PANES[paneKindRef.current].discard);
    if (ok) paneDirty.current = false;
    return ok;
  });
  // The task form's own (Maintenance), asked too by another tab and another row: resolves true to leave it.
  const leaveTask = async () => {
    if (!taskDirty.current) return true;
    if (!(await confirm(TASK_DISCARD))) return false;
    taskDirty.current = false;
    return true;
  };
  useLeaveGuard(() => taskDirty.current, leaveTask);
  // Read a moment after the tree is in, on the Summary tab too, so the first
  // switch to the RCM tab draws its rows at once.
  const { rcm, error: rcmError, ops, load: loadRcm } = useTreeRcm({ on: rcmOn, prefetch: !!data, onTreeChanged: load, askText, within: root });
  // A position an FMEA / RCM worksheet (or a maintenance plan) is being imported onto ({id, name, mode}):
  // Import worksheet… (RCM, FME(C)A) or Import maintenance plan… (Maintenance): open in the table
  // area, the tree beside it (RcmImportPane). `sheetDirty`: a file chosen, so leaving asks first.
  const [sheetFor, setSheetFor] = useState(null);
  const sheetDirty = useRef(false);
  const [rcmFocus, setRcmFocus] = useState(null); // a function, failure or mode picked (its position is selected)
  // A row's Focus here / Focus › on now, by arrangement ({key, name, before}: what was open before,
  // for Clear focus; treeIsolate.js focusFrom). The tree pane and the tab's tree-table are one tree,
  // so a focus shows on every tab of that arrangement. It never pins.
  const [focusBy, setFocusBy] = useState({});
  const [notesAt, setNotesAt] = useState(null); // a function's notes asked for in full: {key, at}
  const [panel, setPanel] = useState(false); // its details beside the table
  const [missionJump, setMissionJump] = useState(null); // the Missions tab: the open mission's panel switched to a phase (or back)
  const [missionAddRule, setMissionAddRule] = useState(null); // a phase row whose details open on Add node status rule
  const [editing, setEditing] = useState(null); // {key, col}: a cell being edited
  const [deciding, setDeciding] = useState(null); // a failure mode in the decision dialog
  // The details filling the table's room, the tree column kept beside them
  // (a double-click on a row's name, Open…, Expand). Picking another row
  // keeps it; once the details close it ends, so the next click on a row
  // shows them beside the table again.
  const [expanded, setExpanded] = useState(false);
  useEffect(() => { if (!panel && expanded) setExpanded(false); }, [panel, expanded]);
  // Back and Forward come back to the same details (Derryn, 23 Nov 2026): across the table is in
  // the address (?wide=1), as the row open is (?fm= on the RCM tab, ?mtask= on Maintenance).
  const wantWide = useRef(params.get("wide") === "1");
  useEffect(() => {
    if (!panel || !wantWide.current) return;
    wantWide.current = false;
    if (!phone) setExpanded(true);
  }, [panel]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (wantWide.current) return;
    setQuery_((q) => { if (expanded) q.set("wide", "1"); else q.delete("wide"); });
  }, [expanded]); // eslint-disable-line react-hooks/exhaustive-deps
  const [addStart, setAddStart] = useState(null); // {key, list, at}: a row's list in its details opened on its add row (a row menu's Add …)
  const [linking, setLinking] = useState(null); // {row, direction}: the picker that links functional failures
  const [addingFn, setAddingFn] = useState(null); // {id, name}: the position Add function… is open for
  const [options, setOptions] = useState(null);
  const [rprefs, setRprefs] = useState(() => loadPrefs());
  const [message, setMessage] = useState(null);
  useEffect(() => {
    if (rcmOn && !options) getRcmOptions().then(setOptions).catch(() => {});
  }, [rcmOn, options]);
  useEffect(() => {
    const t = setTimeout(() => savePrefs(rprefs), 200);
    return () => clearTimeout(t);
  }, [rprefs]);
  // The FME(C)A tab's own: its columns (remembered apart from the RCM's), the
  // action priority table from the options, the column sorted by, and
  // whether the server offers the Excel export (asked once per position picked).
  const [fprefs, setFprefs] = useState(() => loadFmeaPrefs());
  useEffect(() => {
    const t = setTimeout(() => saveFmeaPrefs(fprefs), 200);
    return () => clearTimeout(t);
  }, [fprefs]);
  const fopts = useMemo(() => readFmeaOptions(options?.fmea), [options]);
  const [fsort, setFsort] = useState(null); // {col, dir}
  // The Maintenance tab's sort (its Next due header clicked): {col, dir}, or null (the tree's order).
  const [tsort, setTsort] = useState(null);
  const [excel, setExcel] = useState(null); // null: not asked yet
  const [assigning, setAssigning] = useState(null); // a "No functional failure yet" row: Assign to a functional failure…
  const rowOpen = params.get("sel"), tabOpen = params.get("tab");
  // `action` {label, onSelect}: one next step offered with the message (a link after it).
  // It's read in the heading's one line; one too long for it (an import's list of what it added) is cut
  // short there with Show all, which opens it whole as a toast until it's dismissed: a toast nobody
  // asked for covered the rows just added.
  const say = (text, tone = "ok", { fade = false, action = null } = {}) => {
    const long = !phone && tone === "ok" && !action && String(text || "").length > HEADING_LINE;
    setMessage({ text, tone, at: Date.now(), fade, long,
      action: long ? { label: "Show all", onSelect: () => setToast({ text, at: Date.now(), stay: true }) } : action });
  };
  scope.say = say;
  // A message about a change made from the Summary tab's row menu goes after a while.
  useEffect(() => {
    if (!message?.fade) return undefined;
    const t = setTimeout(() => setMessage((m) => (m === message ? null : m)), 6000);
    return () => clearTimeout(t);
  }, [message]);
  // What was done goes once another row or tab is opened: it's about the one left ("Saved … and attached it
  // to Impeller" over the pump). Not one just said (the change itself picked the row), nor an error.
  useEffect(() => {
    setMessage((m) => (m && m.tone === "ok" && Date.now() - m.at > 2000 ? null : m));
  }, [rowOpen, tabOpen]);
  // Rearranging the RCM by drag and drop (or a row menu's Move to…): the
  // failure modes picked to move together, the toast with Undo after a move,
  // the Move to… dialog, and the words said to screen readers.
  const [picked, setPicked] = useState(() => new Set());
  // The Maintenance tab: its column filters ({facet: [values]}), the task rows picked together
  // (Shift- and Ctrl/⌘-click, their boxes) and the Package… or Add to package… open in the table area.
  const [tfilters, setTfilters] = useState({});
  const [tpicked, setTpicked] = useState(() => new Set());
  const tanchor = useRef(null);
  // A phone: Select on a task's menu starts picking by tap, until Done or Clear.
  const [tmode, setTmode] = useState(false);
  const [pkgPane, setPkgPane] = useState(null);
  // Package the tasks… open in the table area: the level it drafts for ({key, n}).
  const [draftAt, setDraftAt] = useState(null);
  // A delete's toast has restore ({kind, id, name}) in place of undo.
  const [toast, setToast] = useState(null); // {text, undo, extra, show, at, busy, restore, stay}
  scope.setToast = setToast;
  const [moving, setMoving] = useState(null); // {src} or {taskFrom}: the Move to… dialog
  // A move asking what its tasks by use count there: {need, choose, cancel}.
  const [measuring, setMeasuring] = useState(null);
  const [spoken, setSpoken] = useState("");
  const announce = useCallback((text) => setSpoken((was) => (was === text ? `${text}\u00a0` : text)), []);
  scope.announce = announce;
  Object.assign(scope, {
    confirm, taskChange, leaveTask, deleteTree, deleteRcm, loadRcm, ops, rcm, rcmError, setSheetFor, sheetFor, sheetDirty, rcmFocus, setRcmFocus, focusBy, setFocusBy,
    notesAt, setNotesAt, panel, setPanel, missionJump, setMissionJump, missionAddRule, setMissionAddRule, editing, setEditing, deciding, setDeciding,
    expanded, setExpanded, addStart, setAddStart, linking, setLinking, addingFn, setAddingFn, options, rprefs, setRprefs, message, setMessage, fprefs, setFprefs, fopts,
    fsort, setFsort, setTsort, tsort, excel, setExcel, assigning, setAssigning, picked, setPicked, setTfilters, tfilters, setTpicked, tpicked,
    tanchor, setTmode, tmode, pkgPane, setPkgPane, draftAt, setDraftAt, toast, moving, setMoving, measuring, setMeasuring, spoken,
  });
}
