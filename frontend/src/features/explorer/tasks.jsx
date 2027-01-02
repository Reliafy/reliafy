// The Explorer's Maintenance tab: its actions, table, heading menu and details.
import { isMeasRow } from "../../explorerMeasurements.js";
import { isMissionRow } from "../../explorerMissions.js";
import {
  PackageCell, PackageSide, TASK_COLUMNS, TASK_TREE_HEAD, TaskCell, TaskSide, levelDue, taskPhoneRow,
} from "../../components/TaskTreeTable.jsx";
import {
  TASK_DRAFT, facetValues, facetsOf, filterWords, nextDueSort, isExtraRow, isMaintRow, isPackageExtra, isPackageRef, isPackageRow, isTaskRow,
  packageKey, packageWhere, pickTasks, rollupText as taskRollup, taskKey,
} from "../../explorerTasks.js";
import { PANE_PARAMS } from "../../tablePane.js";
import { isModelRow } from "../../explorerModels.js";
import { changePackage, listTradeRates, removePackageTask, retireMaintenanceTask } from "../../api.js";
import { exportFilename } from "../../rcmImport.js";
import { saveText } from "../../sparesPlan.js";
import { lsaCsv } from "../../lsaTab.js";
import { needsCsv, toolsCsv } from "../../lsaExports.js";
import { whereFromTree } from "../../exportWhere.js";
import { isRcmRow, opensItem, positionOf } from "../../explorerRcm.js";
import { panelRow } from "../../assetTree.js";
import { explorerRowMenu } from "../../explorerMenu.js";
import { copyLink, rowLink } from "../../menuStandard.js";
import { maintenanceLead, maintenanceResponses, summaryActions } from "../../treeRowMenu.js";
import { designActions } from "../../products.js";
import { RESPONSE_KINDS } from "./pieces.js";

// What the Maintenance tab's menus do: add a task, package tasks, open a task or a package, retire.
export function taskActions(scope) {
  const {
    tabKey, navigate, location, params, phone, mode, setQuery_, setSelected, headingRef, detailsHeading, setPaneSeed, paneHeading, confirm, taskChange,
    setRcmFocus, setPanel, setExpanded, say, tpicked, setPkgPane, setDraftAt, ptasks, whole, display, focus, reveal, pick, openPane, leavePane,
    viewOnly, designScope, openMeas, openModel, openMissionRow,
  } = scope;
  // The LSA tab's Package the tasks here…: the row picked, and its drafts open in the panel beside
  // the tree (?packaging=<the row>, read by LsaPanel; a task or a package open there closes). On a
  // phone the panel is its own screen, so Back returns to the tree.
  const packageAt = (r) => {
    setRcmFocus(null);
    setSelected((s) => ({ ...s, [mode]: r.key }));
    const q = new URLSearchParams(params);
    q.set("sel", r.key);
    q.set("packaging", r.key);
    q.delete("task");
    q.delete("package");
    navigate(`${location.pathname}?${q}${location.hash}`, phone ? { state: { treeDetail: r.key } } : { replace: true, state: location.state });
  };
  // The Maintenance tab's Add task…: the row picked, and the form opens in the panel beside the tree
  // (?addtask=<the row>, read by LsaPanel's maintenance variant). On a phone the panel is its own screen.
  const addTaskAt = (r) => {
    setRcmFocus(null);
    setSelected((s) => ({ ...s, [mode]: r.key }));
    const q = new URLSearchParams(params);
    q.set("sel", r.key);
    q.set("addtask", r.key);
    q.delete("mtask");
    q.delete("rates");
    navigate(`${location.pathname}?${q}${location.hash}`, phone ? { state: { treeDetail: r.key } } : { replace: true, state: location.state });
  };
  // A failure mode's response (kind "failure": if it fails; "found": a follow-on), added on the
  // Maintenance tab beside the tree: ?respond=<kind>&fm=<mode>&addtask=<its position>. One there already
  // opens instead (below). From the RCM tab (a failure mode's menu) it switches to Maintenance.
  const addResponseAt = (posKey, kind, modeId = "") => {
    setRcmFocus(null);
    setSelected((s) => ({ ...s, [mode]: posKey }));
    const q = new URLSearchParams(params);
    q.set("sel", posKey);
    q.set(tabKey, "maintenance");
    q.set("addtask", posKey);
    q.set("respond", kind);
    if (modeId) q.set("fm", modeId); else q.delete("fm");
    for (const k of ["mtask", "rates", "msec", "mpkg", "needs"]) q.delete(k);
    navigate(`${location.pathname}?${q}${location.hash}`, phone ? { state: { treeDetail: posKey } } : { state: location.state });
  };
  // The Maintenance tab: a task row opened (its details beside the table).
  const openTaskRow = (r) => {
    // A package's row opens the package; a task listed under it goes to the task itself.
    if (isPackageRow(r) || isPackageExtra(r)) return openPackageView(r.ref.pkg, { wide: true });
    if (isPackageRef(r)) return reveal(r.ref.task_key);
    if (!isTaskRow(r) && !isExtraRow(r)) return;
    setQuery_((q) => {
      q.set("mtask", r.ref.task.id);
      if (isExtraRow(r)) q.set("msec", r.ref.section); else q.delete("msec");
      for (const k of ["addtask", "rates", "needs", "mpkg", "respond", "fm"]) q.delete(k);
    });
    pick(r.key, { go: true });
    if (!phone) setExpanded(true); // a double-click or Enter: the details across the table
    setTimeout(() => detailsHeading.current?.focus({ preventScroll: true }), 0);
  };
  // Optimise… on a task (its row's ⋯, or its panel): how often to do it, in the table area beside the
  // tree (?optimise=<task id>&on=<its position>).
  const openOptimise = (taskId, positionId) => leavePane().then((ok) => {
    const at = whole.rows.get(positionId);
    if (!ok || !at) return;
    setPkgPane(null);
    openPane("optimise", { id: positionId, name: at.ref?.name || "(no name)" }, {
      rbd: taskId, query: (q) => { for (const k of ["mtask", "addtask", "rates"]) q.delete(k); },
    });
  });
  // The tasks a task row's menu acts on: the ones picked together when it's one of them, else itself.
  const tasksFor = (r) => (tpicked.has(r.key) && tpicked.size > 1 ? [...tpicked] : [r.key])
    .map((k) => display.rows.get(k)).filter(isTaskRow);
  // Package… and Add to package…: in the table area, the tree kept beside it (any other pane closes).
  const openPackaging = async (kind, r) => {
    if (!(await leavePane())) return;
    const keys = tasksFor(r).map((x) => x.key);
    setPanel(false);
    setPaneSeed(null);
    setQuery_((q) => { for (const k of [...PANE_PARAMS, "mtask", "addtask", "rates"]) q.delete(k); });
    setPkgPane({ kind, keys, n: Date.now() });
    setTimeout(() => paneHeading.current?.focus({ preventScroll: true }), 0);
  };
  const closePkgPane = () => {
    setPkgPane(null);
    setTimeout(() => document.getElementById(`tp-${focus}`)?.focus({ preventScroll: true }), 0);
  };
  // A package opened (its row, or a task's Packaged cell): its details beside the table (?mpkg=),
  // its row (at the meeting point of its tasks) picked and shown.
  // `wide` (a double-click, Enter or Open on its row): the details across the table, as a task's.
  const openPackageView = (pkg, { wide = false } = {}) => {
    const key = packageKey(pkg.id);
    setPkgPane(null);
    setDraftAt(null);
    setQuery_((q) => {
      q.set("mpkg", pkg.id);
      for (const k of ["mtask", "addtask", "rates", "needs", "forecast", "optimise", "on"]) q.delete(k);
    });
    if (display.rows.has(key)) reveal(key);
    setPanel(true);
    if (wide && !phone) setExpanded(true);
    setTimeout(() => detailsHeading.current?.focus({ preventScroll: true }), 0);
  };
  // Package the tasks… on a level: the drafts in the table area (the tree kept beside it).
  const openDraft = async (r) => {
    if (!(await leavePane())) return;
    setPanel(false);
    setPkgPane(null);
    setQuery_((q) => { for (const k of [...PANE_PARAMS, "mtask", "addtask", "rates", "mpkg", "needs"]) q.delete(k); });
    setDraftAt({ key: r.key, n: Date.now() });
    setTimeout(() => paneHeading.current?.focus({ preventScroll: true }), 0);
  };
  // Package the tasks… on a level (what was the LSA tab's): not a design's, nor view only.
  const draftItem = (r) => (!designScope && !viewOnly && (r.type === "pos" || r.type === "loc")
    ? [{ id: TASK_DRAFT, label: "Package the tasks…", title: "Drafts packages from every task here and below in none, by how often and by trade" }] : []);
  // Each tab's own list for a row (below), to the standard (explorerMenu.js): Open, Rename…, Move
  // to…, Focus ›, Pin this branch, Copy link; the tab's adds and the row's own; one red item last.
  const treeChangesOf = (r) => (r.type === "pos" || r.type === "loc"
    ? designActions(summaryActions(r, { mode, viewOnly }), designScope, { row: r, viewOnly }) : []);
  const standardOf = (r, items) => explorerRowMenu(r, items, { tree: treeChangesOf(panelRow(r)) });
  // Open: what Enter on the row does (its details beside or across the table; on the Summary tab its page).
  const openRow = (key) => {
    const r = display.rows.get(key);
    if (!r) return undefined;
    if (isMeasRow(r)) return openMeas(key);
    if (isModelRow(r)) return openModel(key);
    if (isMissionRow(r)) return openMissionRow(r);
    if (isTaskRow(r) || isExtraRow(r)) return openTaskRow(r);
    if (isPackageRow(r) || isPackageRef(r) || isPackageExtra(r)) return openTaskRow(r);
    if (isRcmRow(r) && opensItem(r)) return scope.openItem(key);
    pick(key, { go: true });
    if (!phone) setTimeout(() => headingRef.current?.focus({ preventScroll: true }), 0);
    return undefined;
  };
  // Copy link: this page's address with the row picked (and a task or package open).
  const copyRowLink = (r) => {
    const sel = isRcmRow(r) || isModelRow(r) || isMissionRow(r) || isMaintRow(r) ? positionOf(r) ?? r.ref.position_id ?? r.key : r.key;
    const url = rowLink(window.location.href, sel, {
      mtask: isTaskRow(r) ? r.ref.task.id : undefined, mpkg: isPackageRow(r) ? r.ref.pkg.id : undefined,
    });
    copyLink(url).then((ok) => say(ok ? "Link copied." : `Couldn't copy the link: ${url}`, ok ? "ok" : "error", { fade: ok }));
  };
  const retireTaskRow = async (r) => {
    const task = r.ref.task;
    // One question, with what to do about an open work order it's on (TaskChange.jsx).
    const ask = {
      title: "Retire this task?", body: `“${task.name}” stops falling due and raising work orders. It stays in the history.`,
      confirmLabel: "Retire the task", pendingLabel: "Retiring…", failedWhat: "retire it",
    };
    try {
      await taskChange({ change: { task_id: task.id, retire: true }, ask, run: () => retireMaintenanceTask(task.id, "") });
    } catch (e) { if (e.cancelled) return; throw e; }
    say(`Retired ${task.name}.`);
    ptasks.load();
  };
  // A package's Retire…: its tasks go back to being raised on their own (it stays in the history).
  const retirePackageRow = async (r) => {
    const pkg = r.ref.pkg;
    const ok = await confirm({
      title: `Retire ${pkg.name}?`, body: "Its tasks go back to being raised on their own. It stays in the history and can be restored.",
      confirmLabel: "Retire the package", pendingLabel: "Retiring…", failedWhat: "retire it",
      run: () => changePackage(pkg.id, "retire", { reason: "" }).then(() => true),
    });
    if (ok) {
      say(`Retired ${pkg.name}.`);
      ptasks.load();
    }
  };
  const removeRefRow = async (r) => {
    const ok = await confirm({
      title: "Take this task out?", body: `“${r.ref.name}” is raised on its own again, by its own interval.`,
      confirmLabel: "Take it out", pendingLabel: "Taking out…", failedWhat: "take it out",
      run: () => removePackageTask(r.ref.package_id, r.ref.task.id).then(() => true),
    });
    if (ok) {
      say(`Took ${r.ref.name} out.`);
      ptasks.load();
    }
  };
  Object.assign(scope, {
    packageAt, addTaskAt, addResponseAt, openTaskRow, openOptimise, tasksFor, openPackaging, closePkgPane, openPackageView, openDraft, draftItem,
    treeChangesOf, standardOf, openRow, copyRowLink, retireTaskRow, retirePackageRow, removeRefRow,
  });
}

// The Maintenance tab's table.
export function buildTaskTable(scope) {
  const {
    phone, setTsort, tsort, setTfilters, tfilters, setTpicked, tpicked, tanchor, setTmode, tmode, display, list, tasksShown, shownWidth, focus,
    focusRow, reveal, viewOnly, designScope, openTaskRow, openPackageView, wideDetails,
  } = scope;
  // The Maintenance tab's table: the tree, then Interval, Next due, Cost each time, Package, From and
  // Kind; each level's roll-up counts the tasks at and below it.
  // A product's design: no Next due or Package (they belong to the items built from it).
  const tcols = wideDetails ? [] : TASK_COLUMNS.filter((c) => !designScope || (c.id !== "due" && c.id !== "package"));
  const taskTable = {
    cols: tcols, widths: Object.fromEntries(tcols.map((c) => [c.id, c.width])), treeW: shownWidth,
    total: shownWidth + tcols.reduce((t, c) => t + c.width, 0), expanded: wideDetails,
    tab: "maintenance", what: "maintenance tasks", treeHead: TASK_TREE_HEAD, readOnly: true,
    canEditName: () => false, onEdit: () => {}, onCommit: () => {}, onCancel: () => {}, onGoto: (key) => reveal(key),
    renderCell: (r, c) => (isTaskRow(r) ? <TaskCell r={r} col={c} onPackage={designScope ? null : openPackageView} />
      : isPackageRow(r) || isPackageRef(r) ? <PackageCell r={r} col={c} /> : null),
    // Rows picked together (Derryn, 22 Nov 2026: "select multiple rows in the table and right click
    // and 'package'"): not on a product's design (its tasks are packaged on the built items).
    multi: designScope || viewOnly ? null : {
      picked: tpicked, can: isTaskRow, mode: phone && tmode,
      hint: phone ? "Long-press a task, then Select, to pick several" : "Shift/Ctrl-click: select several",
      onClear: () => { setTpicked(new Set()); setTmode(false); },
      onDone: () => setTmode(false),
      onToggle: (key) => {
        const o = pickTasks(tpicked, list, display, key, { toggle: true });
        setTpicked(o.picked);
        tanchor.current = o.anchor;
      },
      onClick: (key, e) => {
        const o = pickTasks(tpicked, list, display, key, {
          shift: e.shiftKey, toggle: e.ctrlKey || e.metaKey, anchor: tanchor.current ?? (isTaskRow(focusRow) ? focus : null),
        });
        setTpicked(o.picked);
        tanchor.current = o.anchor;
      },
      onMenu: (key) => {
        if (!isTaskRow(display.rows.get(key)) || tpicked.has(key)) return;
        setTpicked(new Set([key]));
        tanchor.current = key;
      },
    },
    // Each column's filter, from the tasks on show in the open part of the tree.
    filter: {
      chosen: tfilters,
      facetsFor: (col) => facetsOf(col).map((f) => ({ id: f.id, label: f.label, values: facetValues(f.id, tasksShown, tfilters) })),
      facetsAll: () => TASK_COLUMNS.filter((c) => !designScope || (c.id !== "due" && c.id !== "package"))
        .flatMap((c) => facetsOf(c.id).map((f) => ({ id: f.id, label: facetsOf(c.id).length > 1 ? `${c.label}: ${f.label.toLowerCase()}` : c.label,
          values: facetValues(f.id, tasksShown, tfilters) }))),
      onChange: (id, values) => setTfilters((f) => ({ ...f, [id]: values })),
      onClearCol: (col) => setTfilters((f) => {
        const n = { ...f };
        for (const x of facetsOf(col)) delete n[x.id];
        return n;
      }),
      onClear: () => setTfilters({}),
      words: filterWords(tfilters),
    },
    onOpen: (key) => {
      const r = display.rows.get(key);
      return openTaskRow(r);
    },
    // A level's roll-up across the columns after its soonest Next due (rollupLead: drawn as a cell).
    rollupOf: (r, isOpen) => (r.tsum ? taskRollup(r, isOpen) : null),
    rollupLead: tcols[0]?.id === "due" ? ["due"] : [],
    renderLead: (r, c) => (c.id === "due" ? levelDue(r) : null),
    // Next due sorts (soonest first, then latest, then the tree's order; blanks last).
    sort: tsort, onSort: (col) => setTsort((s) => nextDueSort(s, col)),
    phoneRow: (r, isOpen) => taskPhoneRow(r, r.tsum ? taskRollup(r, isOpen) : ""),
    hint: null, drag: null,
  };
  Object.assign(scope, { taskTable });
}

// The Maintenance tab's heading menu.
export function buildTaskMenu(scope) {
  const { tasksOn, setQuery_, setPanel, ptasks, whole, display, viewOnly, say, addTaskAt, addResponseAt, openDraft, draftItem, posRow } = scope;
  // The Maintenance tab's "…": the row's own (Add task…, Open in ›, Package the tasks…, Import maintenance
  // plan…), then Add response…, Export CSV, Trade rates….
  const taskHolder = tasksOn && posRow && (posRow.type === "pos" || posRow.type === "loc") ? (display.rows.get(posRow.key) || posRow) : null;
  const taskMenu = taskHolder ? [
    ...maintenanceLead(taskHolder, { viewOnly }).map((it) => ({ ...it, onSelect: () => addTaskAt(taskHolder) })),
    ...maintenanceResponses(taskHolder, { viewOnly }).map((it) => ({ ...it, onSelect: () => addResponseAt(taskHolder.key, it.id === "maint-add-response" ? "failure" : "found") })),
    ...draftItem(taskHolder).map((it) => ({ ...it, onSelect: () => openDraft(taskHolder) })),
    { separator: true },
    // What the LSA tab's Export CSV gave: every task here and below with what each needs.
    ...[
      { id: "mt-csv", label: "Export CSV", what: "Maintenance", csv: lsaCsv,
        title: "Every task here and below, one row each, with what it needs (labour, tools, spares, method), for Excel" },
      { id: "mt-needs", label: "Export needs, one per row", what: "Maintenance needs", csv: needsCsv, priced: true,
        title: "One row for each trade, tool, spare and consumable each task needs, with its quantity, unit and part number in their own columns" },
      { id: "mt-tools", label: "Export support equipment", what: "Support equipment", csv: toolsCsv,
        title: "Each tool once, with the tasks that use it and how many times a year, and what that's for" },
    ].map(({ what, csv, priced = false, ...it }) => ({ ...it, disabled: !ptasks.tasks?.length, onSelect: () => {
      const at = taskHolder.key;
      const under = (t) => { for (let k = t.subject?.id; k != null; k = whole.rows.get(k)?.parent) if (k === at) return true; return false; };
      const where = whereFromTree(whole.rows, at, !!scope.designScope);
      const save = (rates) => saveText(csv((ptasks.tasks || []).filter(under), rates, where), exportFilename(taskHolder.ref.name, { what, rev: scope.designRev }));
      // The needs price their labour at the trades' rates.
      if (priced) listTradeRates().then((r) => save(r.rates), (e) => say(e.message, "error"));
      else save();
    } })),
    { id: "mt-rates", label: "Trade rates…", title: "The hourly rate of each trade: it prices every task's labour",
      onSelect: () => { setPanel(false); setQuery_((q) => { q.set("rates", "1"); q.delete("addtask"); }); } },
  ] : [];
  Object.assign(scope, { taskHolder, taskMenu });
}

// A task's (or a package's) details.
export function buildTaskSide(scope) {
  const {
    params, phone, tasksOn, data, setQuery_, detailsHeading, panel, setPanel, say, ptasks, whole, display, focus, focusRow, reveal, viewOnly,
    designScope, openTaskRow, openOptimise, openPackageView, expandDetails, collapseDetails, wideDetails, taskDirty,
  } = scope;
  // The Maintenance tab: a task picked (its form), a new task on a level (?addtask=) or the trade
  // rates (?rates=1), beside the table (a sheet on a phone).
  const addingAt = tasksOn ? params.get("addtask") : null;
  // A failure mode's response added here (?respond=failure|found&fm=<mode>&addtask=<its position>):
  // the row menus' "Add response if it fails…" / "Add follow-on…" and the forecast's Not counted · Add.
  const respondAdd = addingAt && RESPONSE_KINDS.includes(params.get("respond")) ? { kind: params.get("respond"), mode: params.get("fm") || "" } : null;
  const ratesOn = tasksOn && params.get("rates") === "1";
  const mtaskRow = tasksOn ? whole.rows.get(taskKey(params.get("mtask") || "")) : null;
  // A package open (?mpkg=, or its row picked): its details beside the table.
  const mpkgId = tasksOn && !addingAt && !ratesOn ? (panel && (isPackageRow(focusRow) || isPackageExtra(focusRow)) ? focusRow.ref.pkg.id : params.get("mpkg")) : null;
  const taskRow = !tasksOn || addingAt || ratesOn || (panel && (isPackageRow(focusRow) || isPackageExtra(focusRow))) ? null
    : panel && isTaskRow(focusRow) ? focusRow : panel && isExtraRow(focusRow) ? (whole.rows.get(focusRow.ref.task_key) || null)
      : !mpkgId && isTaskRow(mtaskRow) ? mtaskRow : null;
  const needsOn = !!taskRow && params.get("needs") === "1" && params.get("mtask") === taskRow.ref.task.id;
  const sideHolder = taskRow ? whole.rows.get(taskRow.ref.position_id) : addingAt ? whole.rows.get(addingAt) : null;
  const closeTaskSide = () => {
    setPanel(false);
    setQuery_((q) => { for (const k of ["addtask", "rates", "mtask", "needs", "mpkg", "msec", "respond", "fm"]) q.delete(k); });
    if (focus) setTimeout(() => document.getElementById(`tp-${focus}`)?.focus({ preventScroll: true }), 0);
  };
  const taskSide = (taskRow && sideHolder) || (addingAt && sideHolder) || ratesOn ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={closeTaskSide} aria-hidden="true" />}
      <TaskSide holder={sideHolder} taskId={taskRow ? taskRow.ref.task.id : null} taskName={taskRow ? taskRow.ref.task.name : ""} rates={ratesOn} phone={phone}
                expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                needs={needsOn} section={taskRow ? params.get("msec") : null} respond={taskRow ? null : respondAdd}
                headingRef={detailsHeading} onClose={closeTaskSide} dirtyRef={taskDirty} rows={whole.rows}
                onOptimise={taskRow && !viewOnly ? () => openOptimise(taskRow.ref.task.id, taskRow.ref.position_id) : null}
                onChanged={() => ptasks.load()}
                onDone={(text) => {
                  if (text) say(text);
                  setPanel(false);
                  setQuery_((q) => { for (const k of ["addtask", "rates", "mtask", "needs", "msec", "respond", "fm"]) q.delete(k); });
                  ptasks.load();
                }} />
    </div>
  ) : mpkgId && !designScope ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={closeTaskSide} aria-hidden="true" />}
      <PackageSide id={mpkgId} name={whole.rows.get(packageKey(mpkgId))?.ref?.name || ""} today={data?.today} phone={phone}
                   expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                   at={whole.rows.get(whole.rows.get(packageKey(mpkgId))?.ref?.position_id)?.ref?.name || null}
                   where={whole.rows.has(packageKey(mpkgId)) ? packageWhere(whole.rows.get(packageKey(mpkgId)), whole) : ""}
                   headingRef={detailsHeading} onClose={closeTaskSide}
                   onOpen={(id) => openPackageView({ id })} onChanged={() => ptasks.load()}
                   onTask={(taskId) => {
                     // A member's name: the task picked in the tree (under its own position), its details open.
                     const tr = display.rows.get(taskKey(taskId));
                     if (!tr) return;
                     reveal(tr.key);
                     openTaskRow(tr);
                   }} />
    </div>
  ) : null;
  Object.assign(scope, { taskSide });
}
