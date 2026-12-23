// The Explorer's table-area pane: opening, leaving and closing it.
import { useEffect, useRef } from "react";
import { NEW_RBD } from "../../components/RbdPane.jsx";
import { isMissionRow, missionParam } from "../../explorerMissions.js";
import { isExtraRow, isPackageExtra, isPackageRow, isTaskRow } from "../../explorerTasks.js";
import { isStrategyRow } from "../../positionStrategy.js";
import { bindingParam } from "../../covariate.js";
import { PANE_PARAMS, TABLE_PANES, paneFromQuery, setPaneQuery } from "../../tablePane.js";
import { builtRbdLink, inUseWords } from "../../explorerModels.js";
import { linkPositionModel, updateMaintenanceLocation, updateMaintenancePosition } from "../../api.js";
import { separateChange, separateConfirm } from "../../assetMerge.js";
import { saveErrorText } from "../../confirm.js";
import { assetOpenMode, opensAsset, explorerPath } from "../../assetTree.js";
import { classFields } from "../../positionClass.js";

// The pane in the table area (a fit, a prediction, an RBD, a mission…): which one the address names, opening and leaving it; and `pickRow`.
export function usePane(scope) {
  const {
    tabKey, navigate, params, root, phone, tab, measOn, modelsOn, missionTabOn, missionsOn, tasksOn, opsOn, tableOn, data, mode, setQuery_, setSheet,
    mergeHeading, sheetHeading, setPaneSeed, paneDirty, paneKindRef, setUnsavedMission, paneSaving, paneHeading, confirm, setPanel, setMissionJump,
    say, pmodels, reloadModels, whole, display, focus, selPos, setTab, reveal, pick,
  } = scope;

  // The fit or the prediction in the table area: which, and the position it's for (from the
  // address), opened and closed.
  // An operating plan opens the same way from the Measurements and Summary tabs (?plan=).
  const paneQuery = paneFromQuery(params);
  scope.paneQuery = paneQuery;
  const paneAt = modelsOn || missionTabOn ? paneQuery
    : (measOn || opsOn || tab === "summary") && paneQuery?.kind === "plan" ? paneQuery
      : tab === "summary" && (paneQuery?.kind === "backup" || paneQuery?.kind === "apply") ? paneQuery
      : tasksOn && paneQuery?.kind === "optimise" ? paneQuery : null;
  const paneRow = paneAt && whole.rows.has(paneAt.id) ? whole.rows.get(paneAt.id) : null;
  const panePosition = paneRow?.type === "pos"
    ? { id: paneRow.key, name: paneRow.ref.name || "(no name)", type: paneRow.type, ...classFields(paneRow.ref) } : null;
  const paneKind = panePosition ? paneAt.kind : null;
  scope.paneKind = paneKind;
  paneKindRef.current = paneKind;
  // Another mission opened, or the pane shut: no mission row is marked unsaved any more.
  const openMissionParam = paneKind === "mission" ? paneAt.mission : null;
  useEffect(() => { setUnsavedMission(null); }, [openMissionParam, setUnsavedMission]);
  // An operating plan belongs to the Operations tab (Derryn, 23 Nov 2026: the duty moved out of
  // Summary): an old ?plan= address on the Summary or Measurements tab moves there, with the
  // position picked, so the tabs show where it is.
  useEffect(() => {
    if ((tab === "summary" || tab === "measurements") && paneQuery?.kind === "plan") {
      setQuery_((q) => { q.set(tabKey, "operations"); q.set("arrange", "positions"); q.delete("mview"); q.set("sel", paneQuery.id); });
    }
  }, [tab, paneQuery?.kind]); // eslint-disable-line react-hooks/exhaustive-deps
  // An address for a position that isn't in the tree (deleted, or another tree): the table as usual.
  useEffect(() => {
    if (paneAt && data && !panePosition) setQuery_((q) => { for (const k of PANE_PARAMS) q.delete(k); });
  }, [paneAt?.id, data, !!panePosition]); // eslint-disable-line react-hooks/exhaustive-deps
  const openPane = (kind, position, { start = {}, link = null, query = null, rbd = null, built = null, from = null, how = null } = {}) => {
    paneDirty.current = false;
    setPaneSeed((s) => ({ kind, id: position.id, start, link, built, n: (s?.n || 0) + 1 }));
    setPanel(false);
    if (selPos !== position.id && display.rows.has(position.id)) reveal(position.id);
    setQuery_((q) => {
      setPaneQuery(q, kind, position.id, { rbd, from, how });
      query?.(q);
    });
    setTimeout(() => paneHeading.current?.focus({ preventScroll: true }), 0);
  };
  scope.openPane = openPane;
  const openFit = (position, opts) => openPane("fit", position, opts);
  // Excel import and export beside the tree, on the Summary tab (the plain tree).
  // Merge into another asset… (the asset's top row, or ?merge=1 from the Assets list's row menu): in the
  // table area on the Summary tab, the address saying so, so a reload keeps it open.
  const openMerge = () => {
    setQuery_((q) => { q.set("merge", "1"); q.delete(tabKey); q.delete("mview"); });
    setTimeout(() => mergeHeading.current?.focus({ preventScroll: true }), 0);
  };
  const closeMerge = () => setQuery_((q) => q.delete("merge"));
  // Make this its own asset…: the row leaves this asset (its parent, and a position's own place,
  // cleared: the tree's own moves), then the Explorer opens on it, its own asset now.
  const separateRow = async (r) => {
    const change = separateChange(r);
    if (!change) return;
    const ok = await confirm({
      ...separateConfirm(r, data?.scope?.name),
      pendingLabel: "Moving…", failedWhat: "make it its own asset",
      run: () => (change.kind === "location" ? updateMaintenanceLocation(change.id, change.body) : updateMaintenancePosition(change.id, change.body)),
    });
    if (!ok) return;
    const links = ok?.links_removed ? ` ${ok.note || ""}` : "";
    navigate(explorerPath(r.type === "loc" ? "locations" : "positions", { root: r.key, sel: r.key }),
             { state: { note: { text: `${r.ref.name || "(no name)"} is its own asset now.${links}`.trim(), fade: !links } } });
  };
  const openSheet = async (start, branch = null) => {
    if (tableOn && (await setTab("summary")) === false) return;
    setSheet((x) => ({ start, branch, n: (x?.n || 0) + 1 }));
    setTimeout(() => sheetHeading.current?.focus({ preventScroll: true }), 0);
  };
  const openPredict = (position, link = null) => openPane("predict", position, { link });
  // Redundancy inside… (Modelling and Missions): which positions inside back each other up.
  const openRedundancy = async (position) => {
    if (!(await leavePane())) return;
    openPane("redundancy", position);
  };
  // The Summary's Redundancy… (#1013: a parent with like parts inside): the Models tab first, then
  // its pane, once the tab is up (both change the address, so one after the other).
  const redundancyNext = useRef(null);
  useEffect(() => {
    if (!modelsOn || !redundancyNext.current || !data) return;
    const position = redundancyNext.current;
    redundancyNext.current = null;
    openRedundancy(position);
  }, [modelsOn, data]); // eslint-disable-line react-hooks/exhaustive-deps
  // A covariate model with covariates fixed at the position (?bind=<source>:<ref>&on=<position>).
  const openBind = (position, binding, { link = null, name = "" } = {}) =>
    openPane("bind", position, { link, start: { name }, rbd: bindingParam(binding.source, binding.ref) });
  // Leaving the pane for other work: asks first only if something in it was changed.
  const leavePane = async () => {
    if (!panePosition || !paneDirty.current) return true;
    if (!(await confirm(TABLE_PANES[paneKind].discard))) return false;
    paneDirty.current = false;
    return true;
  };
  scope.leavePane = leavePane;
  // × or Esc on an RBD: the builder keeps what it has until saved, so it asks first when changed.
  const closeRbd = async () => {
    if (await leavePane()) closePane();
  };
  // A position's RBD in the table area: the RBD builder itself (RbdPane). `built`: what Build from
  // what's inside… just made, shown over it.
  const openRbd = async (position, rbdId, { built = null } = {}) => {
    if (!rbdId || !(await leavePane())) return;
    openPane("rbd", position, { rbd: rbdId, built });
  };
  // The positions one level inside, each with the model its block will take (or none: a placeholder).
  const insideOf = (pid) => (whole.rows.get(pid)?.kids || []).map((k) => whole.rows.get(k))
    .filter((k) => k?.type === "pos").map((k) => {
      const used = (pmodels.links || []).find((l) => l.position_id === k.key && l.in_use);
      return { id: k.key, name: k.ref.name || "(no name)", model: used ? `${used.model?.name || used.name} (${inUseWords(used)})` : null };
    });
  // Build from what's inside… (and Rebuild, `link` its RBD row): the backend derives the diagram
  // from the positions inside (rbd_derive: placeholders flagged, never a made-up figure), saves it
  // and links it here; it then opens in the table area. A position has one built diagram: where
  // it has one already, Build opens that one (here when its rows are read, else by the backend,
  // which answers `existing`), so using the menu again never leaves a second. The Modelling and
  // Missions tabs both build through here. A new one is named first, once, in the table pane
  // (NewRbdPane: `name` undefined opens it), and nothing is saved until it's named.
  const building = useRef(false);
  const buildRbd = async (position, link = null, name = undefined, arrangements = null) => {
    if (building.current) return;
    const had = link ? null : builtRbdLink(pmodels.links, position.id);
    if (had) return openRbd(position, had.model_id);
    const kidsNow = insideOf(position.id);
    if (!kidsNow.length) {
      say(`There are no positions inside ${position.name} to make blocks from.`, "error");
      return;
    }
    if (!link && name === undefined) {
      if (!(await leavePane())) return;
      openPane("rbd", position, { rbd: NEW_RBD });
      return;
    }
    if (!(await leavePane())) return;
    building.current = true;
    say(`${link ? "Rebuilding" : "Building"} an RBD from what's inside ${position.name}…`);
    try {
      const made = await linkPositionModel(position.id, { build_rbd: true, ...(link ? { replace_link_id: link.id } : {}),
                                                          ...(name ? { name } : {}),
                                                          ...(arrangements?.length ? { arrangements } : {}) });
      say(made.existing ? `Opened ${made.name}: ${position.name} already has an RBD built from what's inside.`
        : `${link ? "Rebuilt" : "Built"} ${made.name}.`);
      reloadModels();
      paneDirty.current = false;
      openPane("rbd", position, { rbd: made.model_id, built: { name: made.name, rebuilt: !!link, kids: kidsNow, notes: made.notes || [] } });
    } catch (e) {
      say(saveErrorText(e, { offline: navigator.onLine === false }), "error");
    } finally {
      building.current = false;
    }
  };
  // Rebuild from what's inside…: the diagram opens in the table area with the question over it
  // (RbdPane: what a rebuild does, Rebuild or Cancel), so nothing changes on the menu click alone.
  const askRebuild = async (position, link) => {
    if (!link || !(await leavePane())) return;
    openPane("rbd", position, { rbd: link.model_id, link, start: { rebuild: true } });
  };
  // Back to the table, the row picked as it was (focus on it); `focusRow`: false when another row is being picked.
  const closePane = ({ focusRow = true } = {}) => {
    paneDirty.current = false;
    setUnsavedMission(null);
    paneSaving.current = false;
    setPaneSeed(null);
    setQuery_((q) => { for (const k of PANE_PARAMS) q.delete(k); });
    if (focusRow) setTimeout(() => document.getElementById(`tp-${focus}`)?.focus({ preventScroll: true }), 0);
  };
  // Picking another row with the pane open closes it, asking first only if something was changed.
  const pickRow = async (key, opts = {}) => {
    const r = display.rows.get(key);
    // A task's form with changes not saved: another row asks first (its own row, or a part of it, doesn't).
    if (tasksOn && opts.go && !((isTaskRow(r) || isExtraRow(r)) && r.ref.task.id === params.get("mtask")) && !(await scope.leaveTask())) return;
    // The RCM tab's task details, with what it needs typed and not saved: the same question.
    if (!tasksOn && opts.go && key !== focus && !(await scope.leaveTask())) return;
    // The Maintenance tab: the task opened is in the address (?mtask=), so a reload or a link keeps it.
    if (tasksOn && opts.go) {
      setQuery_((q) => {
        if (isTaskRow(r) || isExtraRow(r)) q.set("mtask", r.ref.task.id);
        else q.delete("mtask");
        // A task's extra (Labour, Part, Cost under it): the task, opened at that fold-out (?msec=).
        if (isExtraRow(r)) q.set("msec", r.ref.section);
        else q.delete("msec");
        // A package's row: its details (?mpkg=); any other row closes them, and What it needs.
        if (isPackageRow(r) || isPackageExtra(r)) q.set("mpkg", r.ref.pkg.id);
        else q.delete("mpkg");
        if (!isTaskRow(r) || q.get("mtask") !== r.ref.task.id) q.delete("needs");
        for (const k of ["addtask", "rates", "respond", "fm"]) q.delete(k);
      });
    }
    // On the whole register, an asset's own top row opens that asset on its own (?root=), where
    // nothing of another asset shows; Back returns to the whole register. Not on a tree-table's
    // tab (RCM, Measurements, Modelling, Missions): a row picked there is the table's row.
    if (!root && opts.go && !tableOn && opensAsset(data, r, mode)) {
      // On a phone its details open, as a row's do there.
      navigate(explorerPath(assetOpenMode(r, mode), { root: key, sel: key, tab: tab === "summary" ? null : tab }),
               phone ? { state: { treeDetail: key } } : undefined);
      return;
    }
    // The Missions tab: a click on a mission, phase, covariate or rule row shows its details beside
    // the tree (Derryn, 15 Nov 2026), as a model row's do on the Modelling tab; a double-click or
    // Enter opens the mission editor. The editor open already on that mission: left as it is.
    if (missionsOn && opts.go && isMissionRow(r) && paneKind === "mission" && paneAt?.mission === missionParam(r.ref.rbd.id, r.ref.mission.id)) {
      pick(key, opts);
      // The Missions tab: the panel switches in place to the row's phase (a covariate's or rule's
      // too), or back to the mission.
      if (missionTabOn) setMissionJump((j) => ({ phase: r.ref.phase ? r.ref.phase.index : null, n: (j?.n || 0) + 1 }));
      return;
    }
    if (panePosition && key !== panePosition.id) {
      if (paneDirty.current && !(await confirm(TABLE_PANES[paneKind].discard))) return;
      closePane({ focusRow: false });
    }
    pick(key, opts);
    // A model's Strategy row: a click opens its pane (it has no details of its own).
    if (modelsOn && opts.go && isStrategyRow(r) && !(paneKind === "strategy" && paneAt?.strategy === r.ref.link.id)) {
      scope.openStrategy(r.ref.link);
    }
    // The Missions tab (Derryn, 23 Nov 2026: a mission and a phase have their own details, a panel
    // filling the table area): a click on a mission, phase, covariate or rule row opens it there.
    if (missionTabOn && opts.go && isMissionRow(r)) scope.openMissionRow(r);
  };
  Object.assign(scope, {
    paneAt, panePosition, openFit, openMerge, closeMerge, separateRow, openSheet, openPredict, openRedundancy, redundancyNext, openBind, closeRbd,
    openRbd, insideOf, buildRbd, askRebuild, closePane, pickRow,
  });
}
