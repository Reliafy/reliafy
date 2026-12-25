// The Explorer's row menu, on every tab.
import { measRowActions } from "../../components/MeasurementTable.jsx";
import { isMeasRow, measAddActions } from "../../explorerMeasurements.js";
import { modelRowActions } from "../../components/ModelTable.jsx";
import { isMissionRow, missionRowActions, positionMissionActions, modelMissionActions } from "../../explorerMissions.js";
import {
  PKG_OPEN, PKG_RETIRE, REF_GO, REF_REMOVE, TASK_RETIRE, TASK_ADD_TO, TASK_CLEAR, TASK_DRAFT, TASK_OPEN, TASK_OPTIMISE, TASK_PACKAGE, TASK_SELECT,
  isExtraRow, isPackageExtra, isOpenIn, openInItem, openInLink, isPackageRef, isPackageRow, isTaskRow, packageRowActions, refRowActions,
  taskRowActions,
} from "../../explorerTasks.js";
import { MODEL_POSITION_ITEMS, isModelRow } from "../../explorerModels.js";
import { requestFitting } from "../../fittingRequest.js";
import { dragSource, moveItems } from "../../rcmDrag.js";
import { rowActions } from "../../explorerRcm.js";
import { rowActions as fmeaRowActions } from "../../explorerFmea.js";
import { saveErrorText } from "../../confirm.js";
import { isDesignRow, shownTab } from "../../explorerTabs.js";
import { panelRow } from "../../assetTree.js";
import { canPin } from "../../treePin.js";
import { COPY_LINK, OPEN } from "../../menuStandard.js";
import {
  addsFirst, lsaLead, maintenanceImport, maintenanceLead, summaryActions, tabMenu as menuOnTab, withAssetMoves, withPin,
} from "../../treeRowMenu.js";
import { canIsolate, isolateIncompleteItem } from "../../treeIsolate.js";
import { removeTaskFromMode } from "../../components/RcmModeTasks.jsx";
import { labelsPath } from "../../labels.js";
import { buildItems, designActions } from "../../products.js";
import { classKey } from "../../positionClass.js";
import { TOP } from "./pieces.js";

// A row's menu on every tab: what it offers (`rowMenu`) and doing it (`rowAction`).
export function rowMenus(scope) {
  const {
    tabKey, navigate, root, phone, tab, fmeaOn, measOn, modelsOn, missionTabOn, missionsOn, tasksOn, opsOn, tableOn, assetTree, mode, setSelected,
    setModal, setNewParent, setNewAt, setRowModal, setReportFor, setEventFor, ops, rcm, setSheetFor, setRcmFocus, setPanel, setEditing,
    setDeciding, setAssigning, say, picked, setTpicked, tanchor, setTmode, setMoving, whole, display, setTab, reveal, openPane, openMerge,
    separateRow, openSheet, leavePane, runAdd, removeRow, deleteTreeRow, openLink, unlinkPair, pinTo, unpin, pinItem, isolateItem, clearFocus,
    isolateIncomplete, isolateKindAt, isolateAt, stepMove, viewOnly, designScope, kids, measAction, modelGroups, missionGroup, attachAt, modelAction,
    missionAction, packageAt, addTaskAt, addResponseAt, openTaskRow, openOptimise, tasksFor, openPackaging, openPackageView, openDraft, draftItem,
    standardOf, openRow, copyRowLink, retireTaskRow, retirePackageRow, removeRefRow,
  } = scope;
  // A position shown above a place's positions (a via row) is a position at every depth: the
  // same menu, and the same actions, as every other position (Derryn, 23 Nov 2026).
  const rowMenu = {
    actions: (r, opts = {}) => standardOf(r, tabActions(panelRow(r), opts)),
    onAction: (r, id) => rowAction(panelRow(r), id),
  };
  const tabRowMenu = {
    // The moves a drag does: on a phone, or from the keyboard (no dragging there).
    actions: (r, { keyboard = false } = {}) => {
      // The plain tree's tabs: the Summary menu; on a tab with something of its own for the row (Failure
      // reports' add, the LSA tab's Package the tasks here…), that first; on one with nothing for it, the
      // changes to the tree go after Focus and Pin (treeRowMenu.js tabMenu). A row the tab doesn't have
      // (an item on the LSA tab) shows Summary, so it gets the Summary menu.
      if (!tableOn) {
        const at = shownTab(tab, r);
        const own = withAssetMoves(summaryActions(r, { mode, viewOnly, kidsOf: (k) => kids.get(k) || 0 }), r, { root: assetTree ? root : null, viewOnly });
        return menuOnTab(at, designActions(own, designScope, { row: r, viewOnly }), {
          lead: at === "lsa" ? lsaLead(r, { design: isDesignRow(r), viewOnly })
            : at === "maintenance" ? maintenanceLead(r, { viewOnly }) : [],
          pin: [...isolateItem(r), ...pinItem(r)],
        });
      }
      // The Measurements tab: a measurement row's own (Open, Record…, Edit…, Move…, Retire…);
      // a position's: its adds (a measuring point, a setting, a consumable, a sensor channel), a
      // line, then the Summary menu, with isolating and pinning.
      // A model row's own, Add a mission… first where a mission can be flown on it (an RBD, or the
      // model in use as the one block), then Focus here.
      if (modelsOn && isModelRow(r)) {
        const adds = modelMissionActions(r, display.rows.get(r.ref.position_id), { viewOnly });
        return withPin([...adds, ...(adds.length ? [{ separator: true }] : []), ...modelRowActions(r, { viewOnly })], isolateItem(r));
      }
      // A mission's own (Add a phase, Open, Show the RBD, Delete…), a phase's (Open…, Move earlier /
      // later, Delete…), a covariate's or a node status rule's, under its model on the Models tab.
      if (missionsOn && isMissionRow(r)) {
        const acts = missionRowActions(r, { viewOnly });
        // The Missions tab: Rename… beside Open on a mission's own row (its name is the pane's first field).
        const at = acts.findIndex((it) => it.id === "mission-open") + 1;
        const named = missionTabOn && r.type === "mission" && at > 0
          ? [...acts.slice(0, at), { id: "mission-rename", label: "Rename…", ...(viewOnly ? { disabled: true, reason: viewOnly, title: viewOnly } : {}) }, ...acts.slice(at)]
          : acts;
        return withPin(named, isolateItem(r));
      }
      // A position's own on the Missions tab: New mission… (the form in the table area), the RBDs it
      // has, then the position items that make sense here, Focus and Pin.
      if (missionTabOn && r.type === "pos") {
        const own = summaryActions(r, { mode, viewOnly }).filter((it) => MODEL_POSITION_ITEMS.includes(it.id));
        return [...positionMissionActions(display.rows.get(r.key) || r, { viewOnly }).map((it) => (it.id === "mission-new" || it.id === "mission-none" ? { ...it, label: "New mission…" } : it)),
          { separator: true }, ...buildItems(designScope, { row: r, viewOnly }), ...own, ...isolateItem(r), ...pinItem(r)];
      }
      // The Maintenance tab: a task's own (Open…); a level's: Add task…, then Rename…, Focus ›, Pin
      // this branch. No Forecast… (Derryn, 23 Nov 2026: it's the left menu's Spares forecast).
      if (tasksOn && isTaskRow(r)) {
        const acts = taskRowActions(r, { tasks: tasksFor(r).map((x) => x.ref.task), canPackage: !designScope && !viewOnly, canSelect: phone && !designScope && !viewOnly, viewOnly });
        // Open in › right after Optimise… (the menu folds its tail into More ›, never this).
        // Several tasks picked: the menu acts on them all, and Open in › works on one row: left out.
        const one = tasksFor(r).length <= 1;
        // After Open, Optimise… and (a phone) Select, so Select never folds under More ›.
        const at = acts.findIndex((it) => it.id === TASK_SELECT) + 1 || 2;
        return [...acts.slice(0, at), ...(one ? openInItem(r, { design: !!designScope }) : []), ...acts.slice(at)];
      }
      // A package (at the meeting point of its tasks): Open…; a task listed under it: Show the task
      // (under its own position).
      if (tasksOn && isPackageRow(r)) {
        const acts = packageRowActions(r, { viewOnly });
        return [...acts.slice(0, 1), ...openInItem(r), ...acts.slice(1)];
      }
      if (tasksOn && isPackageRef(r)) return refRowActions(r, { viewOnly });
      // A task's extra: Open (the task, at that fold-out).
      if (tasksOn && isExtraRow(r)) return [{ id: TASK_OPEN, label: "Open", title: `Open ${r.ref.task.name} at its ${r.ref.section}` }];
      if (tasksOn && isPackageExtra(r)) return [{ id: PKG_OPEN, label: "Open", title: `Open ${r.ref.pkg.name}` }];
      if (tasksOn && (r.type === "pos" || r.type === "loc")) {
        const own = summaryActions(r, { mode, viewOnly }).filter((it) => MODEL_POSITION_ITEMS.includes(it.id));
        // Import maintenance plan…: the plan the position has, as tasks on it (the RCM tab's Import
        // worksheet… is the FMEA / RCM worksheet's).
        return [...maintenanceLead(r, { viewOnly }), ...openInItem(r, { design: !!designScope }), ...draftItem(r), ...maintenanceImport(r, { viewOnly }), { separator: true }, ...buildItems(designScope, { row: r, viewOnly }), ...own, ...isolateItem(r), ...pinItem(r)];
      }
      // The Operations tab: a position's operating plan (its details), then the position items that
      // make sense here, Focus and Pin. An item runs as its position: Focus and Pin only.
      if (opsOn) {
        const own = r.type === "pos" ? summaryActions(r, { mode, viewOnly }).filter((it) => MODEL_POSITION_ITEMS.includes(it.id)) : [];
        const lead = r.type === "pos" ? [{ id: "plan-open", label: "Operating plan…" }, { separator: true }] : [];
        return [...lead, ...own, ...isolateItem(r), ...pinItem(r)];
      }
      // A position's own on the Models tab: attach a model (the heading's "…" isn't there on a phone).
      if (modelsOn && r.type === "pos") {
        // Two levels (Derryn, 9 Nov 2026): Life model ›, RBD ›, Prediction ›, Mission ›, a line, then
        // only the position items that make sense here (Rename…, Focus ›, Pin this branch).
        const own = summaryActions(r, { mode, viewOnly }).filter((it) => MODEL_POSITION_ITEMS.includes(it.id));
        return [...modelGroups(r.key, classKey(r.ref)), ...missionGroup(display.rows.get(r.key) || r), { separator: true }, ...buildItems(designScope, { row: r, viewOnly }), ...own, ...isolateItem(r), ...pinItem(r)];
      }
      if (measOn || modelsOn) {
        if (isMeasRow(r)) return measRowActions(r);
        if (measOn) {
          // How it runs (its operating plan), in the table area: what its hour counters will be forecast from.
          const plan = r.type === "pos" && !designScope ? [{ id: "plan-open", label: "Operating plan…" }] : [];
          return withPin(addsFirst([...measAddActions(r, { viewOnly }), ...plan], designActions(summaryActions(r, { mode, viewOnly, kidsOf: (k) => kids.get(k) || 0 }), designScope, { row: r, viewOnly })),
            [...isolateItem(r), ...pinItem(r)]);
        }
        return withPin(designActions(summaryActions(r, { mode, viewOnly, kidsOf: (k) => kids.get(k) || 0 }), designScope, { row: r, viewOnly }), [...isolateItem(r), ...pinItem(r)]);
      }
      if (!rcm) return [...isolateItem(r), ...pinItem(r)];
      // The FME(C)A tab: its own rows' actions (no moving: that's the RCM tab's).
      // Delete… stays last (pin and isolate go before it).
      if (fmeaOn) return withPin(fmeaRowActions(r, { canRename: !phone, viewOnly }), [...isolateItem(r), ...pinItem(r)]);
      const moves = phone || keyboard;
      // Move to… always (the picker: no dragging needed, and a long way); Move up / down only where there's no dragging.
      const own = withPin(rowActions(r, { canRename: !phone, moves, viewOnly }), moveItems(whole, whole.rows.get(r.key) || r, { picked, steps: moves }));
      return withPin(own, [...isolateItem(r), ...isolateIncompleteItem(display.rows.get(r.key) || r, { can: canIsolate(display.rows.get(r.key) || r, mode, canPin) }), ...pinItem(r)]);
    },
    onAction: (r, id) => {
      if (id === OPEN) return openRow(r.key);
      if (id === COPY_LINK) return copyRowLink(r);
      if (id === TASK_RETIRE) return retireTaskRow(r);
      if (id === PKG_RETIRE) return retirePackageRow(r);
      if (id === REF_REMOVE) return removeRefRow(r);
      if (id.startsWith("meas-")) return measAction(r, id.slice(5));
      if (id.startsWith("model-attach-") || id === "model-refresh-predict") return attachAt(r.key, id);
      if (id.startsWith("model-")) return modelAction(r, id);
      if (id.startsWith("mission-")) return missionAction(r, id);
      if (id === "lsa-package") return packageAt(r);
      if (id === "plan-open") {
        return leavePane().then((ok) => ok && openPane("plan", { id: r.key, name: r.ref.name || "(no name)" },
          { query: opsOn ? null : (q) => { q.set(tabKey, "operations"); q.set("arrange", "positions"); } }));
      }
      if (id === "maint-add-task") return addTaskAt(r);
      if (id === "maint-import-plan") return setSheetFor({ id: r.key, name: r.ref.name, mode: "plan" });
      if (id === "maint-add-response") return addResponseAt(r.key, "failure");
      if (id === "maint-add-follow-on") return addResponseAt(r.key, "found");
      if (id === TASK_OPEN) return openTaskRow(r);
      // Open in ›: a left-menu tool, filled in from this row (nothing in the Explorer changes).
      if (isOpenIn(id)) {
        // Only the asset opened (?root=) isolates: with the whole register open, a row of any asset opens.
        const to = openInLink(r, id, root, { design: !!designScope, tab });
        if (to) navigate(to);
        return;
      }
      if (id === TASK_OPTIMISE) return openOptimise(r.ref.task.id, r.ref.position_id);
      if (id === TASK_PACKAGE) return openPackaging("new", r);
      if (id === TASK_ADD_TO) return openPackaging("add", r);
      if (id === TASK_CLEAR) return setTpicked(new Set());
      if (id === TASK_SELECT) {
        setTmode(true);
        setTpicked((s) => new Set([...s, r.key]));
        tanchor.current = r.key;
        return;
      }
      if (id === TASK_DRAFT) return openDraft(r);
      if (id === PKG_OPEN) return openPackageView(r.ref.pkg);
      if (id === REF_GO) return reveal(r.ref.task_key);
      if (id === "pos-here") {
        setNewParent(TOP);
        setNewAt(r.key);
        setModal("position");
      } else if (id === "tree-new") {
        setNewParent(r.key);
        setModal(r.type === "loc" ? "location" : "position");
      } else if (id === "tree-backup") {
        // Add a backup…: its pane beside the tree, on the Summary tab.
        leavePane().then((ok) => ok && openPane("backup", { id: r.key, name: r.ref.name || "(no name)" },
          { query: tab === "summary" ? null : (q) => { q.delete(tabKey); q.delete("mview"); } }));
      } else if (id === "tree-delete") deleteTreeRow(r);
      else if (id === "tree-rename" || id === "tree-move") setRowModal({ kind: id.slice(5), row: r });
      else if (id === "report-new") setReportFor({ id: r.key, name: r.ref.name, select: r.key });
      else if (id === "event-log") setEventFor({ id: r.key, name: r.ref.name });
      else if (id === "fit-change") {
        // Replace… / Fit an item…: the position picked, its Summary open with the form under its facts.
        setSelected((s) => ({ ...s, [mode]: r.key }));
        setPanel(true);
        if (tab !== "summary") setTab("summary");
        requestFitting(r.key, r.ref.item ? "replace" : "fit");
      }
      else if (id === "tree-export") openSheet("export", { id: r.key, name: r.ref.name || "(no name)" });
      else if (id === "tree-labels") leavePane().then((ok) => ok && navigate(labelsPath(r.type === "item" ? { item: r.key } : { inside: r.key })));
      else if (id === "build-item") scope.buildFrom(r.key);
      else if (id === "design-apply" || id === "design-revise") {
        // Apply to built items… / New revision…: its pane beside the tree, on the Summary tab.
        leavePane().then((ok) => ok && openPane("apply", { id: r.key, name: r.ref.name || "(no name)" }, {
          query: (q) => { if (tab !== "summary") { q.delete(tabKey); q.delete("mview"); } if (id === "design-revise") q.set("applyrev", "1"); } }));
      }
      else if (id === "asset-merge") openMerge();
      else if (id === "asset-separate") separateRow(r);
      else if (id === "pin") pinTo(r.key, { select: true });
      else if (id.startsWith("isolate-kind:")) isolateKindAt(r, id.slice(13));
      else if (id.startsWith("isolate:")) isolateAt(r, id === "isolate:all" ? "all" : Number(id.slice(8)));
      else if (id === "isolate-incomplete") isolateIncomplete(r);
      else if (id === "focus-clear") clearFocus();
      else if (id === "unpin") unpin();
      else if (id === "add-fn") runAdd({ ref: { add: "fn", position_id: r.key } });
      // Adding inside a row: its details open on that list's add row (a new row typed in place).
      else if (id === "add-std") scope.openItem(r.key, { add: "std" });
      // A "No functional failure yet" row: the functional failure goes on its function.
      else if (id === "add-fail" && r.type === "nofail") scope.openItem(r.ref.function_id, { add: "inside" });
      else if (id === "assign-fail") setAssigning(r);
      else if (id === "add-fail" || id === "add-mode") scope.openItem(r.key, { add: "inside" });
      else if (id === "score") scope.openItem(r.key);
      else if (id === "print") scope.openPrint(r.key);
      else if (id === "export-excel") scope.exportExcel(r);
      else if (id === "move-to") setMoving({ src: dragSource(whole, r.key, { picked }) });
      // A task's row: the picker, to link it to another failure mode as well (the keyboard's drag).
      else if (id === "link-task") setMoving({ src: dragSource(whole, r.key) });
      else if (id === "move-task") setMoving({ taskFrom: r.key });
      else if (id === "step-up" || id === "step-down") stepMove(r, id === "step-up" ? -1 : 1);
      else if (id === "move-up" || id === "move-down") {
        setRcmFocus(r.key);
        ops.moveStandard(r, id === "move-up" ? -1 : 1).then((did) => did && say("Moved."), (e) => say(saveErrorText(e, { offline: navigator.onLine === false }), "error"));
      } else if (id === "rename" && r.type === "fn") {
        // A function's description: in a dialog with its counter.
        setRcmFocus(r.key);
        ops.editFunction(r).then((ok) => ok && say("Saved."));
      } else if (id === "rename") { setRcmFocus(r.key); setEditing({ key: r.key, col: "name" }); }
      else if (id === "decide") setDeciding(r);
      else if (id === "add-response" || id === "add-follow-on") addResponseAt(r.ref.position_id, id === "add-response" ? "failure" : "found", r.ref.id);
      else if (id === "open") scope.openItem(r.key);
      // No decision yet: the task is its decision (Decide…); else another task joins it.
      else if (id === "add-task") { if (r.ref.decision) scope.openItem(r.key, { add: "task" }); else setDeciding(r); }
      // A task's row: off this failure mode (a shared task stays with the others), or retired.
      else if (id === "remove-task") {
        const m = whole.rows.get(r.ref.mode_id);
        if (m) removeTaskFromMode({ ops, mode: m, task: r.ref.task, onSaid: say }).then((ok) => { if (ok) setRcmFocus(m.key); });
      } else if (id === "link-cause") openLink(r, "cause");
      else if (id === "link-effect") openLink(r, "effect");
      else if (id === "go") reveal(r.ref.cause_id);
      else if (id === "unlink") unlinkPair(r.ref.effect_id, r.ref.cause_id);
      // A function, standard, failure or mode goes with everything under it (a counted dialog, then Undo).
      else if (id === "delete") removeRow(r);
      else if (id === "import-sheet") setSheetFor({ id: r.key, name: r.ref.name });
      else if (id === "export-csv") scope.exportRcm(r);
    },
  };
  const tabActions = tabRowMenu.actions;
  const rowAction = tabRowMenu.onAction;
  Object.assign(scope, { rowMenu, tabActions, rowAction });
}
