// The Explorer's page layout.
import { MeasDialogs } from "../../components/MeasurementTable.jsx";
import { isMeasRow } from "../../explorerMeasurements.js";
import { LibraryAttachModal, ModelDialogs, NewRbdModal, ParamsModal, RbdLinkModal } from "../../components/ModelTable.jsx";
import { AddToLibraryDialog } from "../../components/LibraryParts.jsx";
import { isMissionRow } from "../../explorerMissions.js";
import { isExtraRow, isPackageExtra, isPackageRef, isPackageRow, isTaskRow } from "../../explorerTasks.js";
import { bindingForRecord } from "../../covariate.js";
import { isModelRow } from "../../explorerModels.js";
import TreePane from "../../components/TreePane.jsx";
import DecisionModal from "../../components/DecisionModal.jsx";
import AddFunctionModal from "../../components/AddFunctionModal.jsx";
import LinkFailurePicker from "../../components/FailureLinks.jsx";
import RcmMoveModal from "../../components/RcmMoveModal.jsx";
import { MeasurementMoveModal } from "../../components/TaskMeasurement.jsx";
import { isRcmRow, looseModes, workingsFor } from "../../explorerRcm.js";
import { failuresOn as fmeaFailuresOn } from "../../explorerFmea.js";
import { RPN_MAX, rpnCount } from "../../fmeaWorksheet.js";
import { AssignFailureModal } from "../../components/FmeaPanels.jsx";
import { NewLocationModal } from "../../views/MaintenanceLists.jsx";
import { ImportModal, NewPositionModal } from "../../views/MaintenanceHome.jsx";
import { scopedArrangements } from "../../assetTree.js";
import { pinPath } from "../../treePin.js";
import { MoveModal, RenameModal } from "../../components/TreeRowModals.jsx";
import NewFailureReportModal from "../../components/NewFailureReportModal.jsx";
import { positionsInScope } from "../../failureReports.js";
import LogEventModal from "../../components/LogEventModal.jsx";
import { BuildItemModal } from "../../components/ProductPanels.jsx";
import Toast from "../../components/ui/Toast.jsx";
import { TOP, pickerList, aboveOf } from "./pieces.js";

// The page: the tree pane, the panel beside it, and the dialogs.
export function explorerLayout(scope) {
  const {
    root, phone, tab, fmeaOn, rcmOn, measOn, modelsOn, missionTabOn, tasksOn, opsOn, tableOn, arrangeLock, data, scopedClasses, assetTree, unitBranch,
    mode, title, heading, treeLabel, error, onWidth, collapsed, setCollapsed, query, setQuery, chips, setChips, rpnRaw, setRpnRaw, setLevelBy,
    scrollTo, modal, setModal, newParent, newAt, rowModal, setRowModal, reportFor, setReportFor, eventFor, setEventFor, buildFor, setBuildFor,
    headingRef, detailsHeading, frame, measModal, setMeasModal, modelModal, setModelModal, full, load, ops, rcm, setRcmFocus, setPanel, deciding,
    setDeciding, linking, setLinking, addingFn, setAddingFn, functionAdded, options, assigning, setAssigning, say, message, setMessage, setToast, toast, moving, setMoving, measuring, spoken, meas, pmodels,
    pops, pmissions, reloadModels, ptasks, whole, pinKey, display, pinNote, fmeaChipCount, rpnMin, filter, open, index, list, shownWidth, focus,
    selPos, setOpenSet, detailKey, pick, paneKind, openSheet, openBind, openRbd, pickRow, unpin, focusOn, dropFocus, clearFocus, checkMove, applyMove,
    undoMove, drag, designScope, openMeas, openModel, openMissionRow, openTaskRow, rowMenu, saveDecision, loadDecisionTasks, toggle, setLevel, onMode,
    level, changed, resetView, created, closeModal, rowChanged, built, eventLogged, reportFiled, targetsFor, nothing, emptyDetail, paneEmpty,
    statusText, notice, table, head, headTabs, phoneTabs, summary, savedLife, paneSide, mergeSide, sheetSide, side, treeAskLine, freshHere, addRow,
  } = scope;

  return (
    <div ref={frame} className={"tx" + (phone ? " phone" : "") + (phone && (detailKey || sheetSide || mergeSide) && !tableOn ? " show-detail" : "")
      + (full ? " is-full" : "") + (tableOn ? " tx-table" : "")}>
      <TreePane
        pane={{
          title,
          // On a phone the tree is the page until a row's details take its place: its title is
          // the page's h1 then (on a wide screen the picked row's name in the panel is).
          titleLevel: phone && heading === 1 && !(detailKey && !tableOn) ? 1 : 2,
          treeLabel,
          phone,
          width: shownWidth,
          onWidth,
          collapsed,
          onCollapse: setCollapsed,
          notice,
          statusText,
          empty: phone && (error || nothing) ? emptyDetail : paneEmpty,
          fullScreenKey: !phone,
          // The row picked stays where it is on screen when the tab changes, and
          // when the RCM's rows first arrive.
          layoutKey: `${tab}:${opsOn && pops.data ? "ops" : rcmOn && rcm ? "rcm" : measOn && meas.data ? "meas" : modelsOn && pmodels.links ? "models" : missionTabOn && pmissions.links ? "missions" : tasksOn && ptasks.tasks ? "tasks" : ""}`,
          anchorKey: selPos,
        }}
        tree={{
          display,
          list,
          index,
          open,
          filter,
          focus,
          addRow,
          ask: treeAskLine,
          fresh: freshHere,
          scrollTo,
          // The ○ "not analysed" markers are the RCM's: on its tab (or with the
          // Not analysed chip on), never beside the FME(C)A's scores.
          rcmMarks: tab === "rcm" || chips.includes("unanalysed"),
          table,
        }}
        rows={{
          onPick: pickRow,
          onToggle: toggle,
          onEnter: (key) => {
            const r = display.rows.get(key);
            if (isMeasRow(r)) return openMeas(key);
            if (isModelRow(r)) return openModel(key);
            if (isMissionRow(r)) return openMissionRow(r);
            if (isTaskRow(r) || isExtraRow(r)) return openTaskRow(r);
            if (isPackageRow(r) || isPackageRef(r) || isPackageExtra(r)) return openTaskRow(r);
            if (isRcmRow(r)) {
              setPanel(true);
              return setTimeout(() => detailsHeading.current?.focus(), 0);
            }
            return phone ? pick(key, { go: true }) : headingRef.current?.focus();
          },
          rowMenu,
        }}
        tools={{
          query,
          onQuery: setQuery,
          chips,
          onChips: setChips,
          chipCounts: fmeaOn ? fmeaChipCount : null,
          floor: fmeaOn ? {
            label: "RPN at least", value: rpnRaw, max: RPN_MAX, count: rpnMin != null ? rpnCount(display, rpnMin) : null,
            onChange: setRpnRaw,
          } : null,
          onLevel: setLevel,
          onCloseAll: () => {
            dropFocus();
            setLevelBy((l) => ({ ...l, [mode]: 0 }));
            setOpenSet(new Set());
          },
          level,
          changed,
          onReset: resetView,
          // Excel in and out: the asset opened (never a product's design). An asset that's a
          // position exports as its branch; one that's a place exports a branch from a row's ⋯ menu.
          menuActions: [...(data && (!root || assetTree) && mode !== "locations" ? [
            { id: "tree-import", label: fmeaOn ? "Import assets from Excel…" : "Import from Excel…", onSelect: () => openSheet("import") },
            ...(!root || unitBranch ? [{ id: "tree-export", label: "Export to Excel…", onSelect: () => openSheet("export", unitBranch) }] : []),
            { id: "import", label: "Import a fitment history…", onSelect: () => setModal("import") },
          ] : []), ],
        }}
        arrange={{
          design: designScope,
          mode,
          onMode,
          canArrange: !root || !!data?.scope,
          // One tree on show: an asset's has all three; a product's design, Positions and Locations.
          arrangements: root ? scopedArrangements(scopedClasses) : null,
          arrangeLocked: arrangeLock,
        }}
        pin={{
          branch: pinKey ? {
            key: pinKey, name: whole.rows.get(pinKey).ref.name || "(no name)", path: pinPath(whole, pinKey), onUnpin: () => unpin(),
          } : null,
          branchNote: pinNote,
          focused: focusOn ? { name: focusOn.name, onClear: clearFocus } : null,
        }}
        slots={{
          sideWide: paneKind === "apply",
          head,
          headTabs,
          side,
          phoneTabs,
        }}
      />
      {phone && (mergeSide || sheetSide || (paneSide ? null : summary))}
      <div className="sr-only" role="status" aria-live="polite">{spoken}</div>
      {drag && (
        <div className={"rcm-ghost" + (drag.verdict ? ` is-${drag.verdict.state}` : "")} aria-hidden="true"
             style={{ left: Math.min(drag.x + 16, window.innerWidth - 320), top: drag.y + 18 }}>
          <span className="rcm-ghost-what">
            {drag.src.kind === "modes" && drag.src.keys.length > 1 && <span className="rcm-ghost-n">{drag.src.keys.length}</span>}
            {/* A task's row is copied (linked to another failure mode too): a + badge, and "Link here". */}
            {drag.src.kind === "copy" && <span className="rcm-ghost-n rcm-ghost-plus" aria-hidden="true">+</span>}
            {/* "The performance standard “…” and its 3 functional failures": a label, so a capital first. */}
            {String(drag.words || "").replace(/^\p{Ll}/u, (c) => c.toUpperCase())}
          </span>
          {drag.verdict && (
            <span className="rcm-ghost-say">
              {drag.verdict.state === "no" ? `Can't go here: ${drag.verdict.text}` : String(drag.verdict.text || "").replace(/\.?$/, ".")}
              {drag.verdict.state === "checking" ? " Checking…" : ""}
              {drag.verdict.notes?.length ? ` ${drag.verdict.notes.join(" ")}` : ""}
            </span>
          )}
        </div>
      )}
      {toast && (
        // The page's own live region (spoken) says what happened, so the toast stays quiet.
        // Busy, or with more to read (stay), it stays until dismissed; one with Undo stays longer.
        <Toast key={toast.at} message={toast.text} live={false} onClose={() => setToast(null)}
               tone={toast.tone === "error" ? "danger" : null}
               duration={toast.busy || toast.stay ? null : toast.duration || (toast.undo || toast.restore || toast.undoFn ? 12000 : 5000)}
               action={(toast.undo?.length > 0 || (toast.restore && !toast.undo) || toast.undoFn)
                 ? { label: "Undo", busyLabel: "Undoing…", busy: toast.busy, onSelect: undoMove, title: "Undo (Ctrl+Z or Cmd+Z)" }
                 : null} />
      )}
      {phone && message && !toast && (
        // A phone has no panel heading, where a wide screen says what was done ("Saved.") or what wasn't: here instead.
        <Toast key={message.at} message={message.text} onClose={() => setMessage(null)}
               tone={message.tone === "error" ? "danger" : null} duration={message.tone === "error" ? null : message.action ? 12000 : 5000}
               action={message.action ? { label: message.action.label, onSelect: () => { setMessage(null); message.action.onSelect(); } } : null} />
      )}
      {modelModal?.kind === "library" && (
        <LibraryAttachModal position={modelModal.position} onClose={() => setModelModal(null)}
                            onDone={(made, text) => { const at = made?.position_id || modelModal?.position?.id; setModelModal(null); say(text); reloadModels(at); }}
                            onBind={(rec) => {
                              // A record with covariates (NSWC-11's conditions, a pipe's length, the clock,
                              // the demands a year, a handbook part's environment...): which are fixed
                              // here, in the table area; the rest are set in the RBD.
                              const p = modelModal.position;
                              setModelModal(null);
                              openBind(p, bindingForRecord(rec), { name: rec.label });
                            }} />
      )}
      {modelModal?.kind === "to-library" && modelModal.link && (
        <AddToLibraryDialog modelId={modelModal.link.model_id} modelName={modelModal.link.model?.name || modelModal.link.name || "this model"}
                            onClose={() => setModelModal(null)} />
      )}
      {modelModal?.kind === "params" && (
        <ParamsModal position={{ ...modelModal.position, above: aboveOf(whole.rows, modelModal.position.id) }} link={modelModal.link || null} onClose={() => setModelModal(null)}
                     onDone={(made, text) => {
                       const position = modelModal.position;
                       setModelModal(null); savedLife(made, text, position); reloadModels(made?.position_id || position.id);
                     }} />
      )}
      {modelModal?.kind === "rbd-link" && (
        <RbdLinkModal position={modelModal.position} onClose={() => setModelModal(null)}
                      onDone={(made, text) => {
                        const position = modelModal.position;
                        setModelModal(null);
                        say(text);
                        reloadModels();
                        // Linked: it opens in the table area.
                        openRbd(position, made.model_id);
                      }} />
      )}
      {modelModal?.kind === "rbd-new" && (
        <NewRbdModal position={modelModal.position} hasInside={modelModal.hasInside} hasModel={modelModal.hasModel}
                     onClose={() => setModelModal(null)}
                     onDone={(made, text) => {
                       const position = modelModal.position;
                       setModelModal(null);
                       say(text);
                       reloadModels();
                       openRbd(position, made.model_id);
                     }} />
      )}
      <ModelDialogs modal={["rbd-link", "rbd-new", "params", "library", "to-library"].includes(modelModal?.kind) ? null : modelModal} onClose={() => setModelModal(null)}
                    onDone={(made, text) => {
                      const { position, link, kind } = modelModal || {};
                      setModelModal(null);
                      // A saved life put on one position: the others are offered at once, as when it's typed in.
                      if (position && !link && kind === "assign" && made?.model_type !== "rbd") savedLife(made, text, position); else say(text);
                      reloadModels(made?.position_id || position?.id);
                    }} />
      <MeasDialogs modal={measModal} onClose={() => setMeasModal(null)} onSaid={(text) => say(text)}
                   onDone={() => { setMeasModal(null); meas.load(); }} />
      {moving && (moving.src || moving.taskFrom) && (
        <RcmMoveModal whole={whole} src={moving.src || null} taskFrom={moving.taskFrom || null} check={checkMove}
                      onApply={applyMove} onClose={() => setMoving(null)} />
      )}
      {measuring && <MeasurementMoveModal key={`${measuring.need.op_index}:${(measuring.need.tasks || []).map((t) => t.task_id).join(",")}`} need={measuring.need} onChoose={measuring.choose} onCancel={measuring.cancel} />}

      {modal === "position" && (
        <NewPositionModal positions={pickerList(data)}
                          parentId={newParent === TOP ? null : newParent ?? (selPos && display.rows.get(selPos)?.type === "pos" ? selPos : null)}
                          locations={data?.scope?.kind === "design" ? null : data?.locations || null}
                          locationId={newAt ?? (newParent == null && mode === "locations" && display.rows.get(selPos)?.type === "loc" ? selPos
                            // One place open on its own: a new position with no parent is at that place (else it'd be in no asset on show).
                            : (newParent == null || newParent === TOP) && data?.scope?.kind === "place" ? data.scope.id : null)}
                          onClose={closeModal} onCreated={(p, sent) => created("position", p, sent)} />
      )}
      {modal === "location" && (
        <NewLocationModal
          designOf={data?.scope?.kind === "design" ? data.scope.id : null} layoutName={data?.scope?.name}
          locations={(data?.locations || []).map((l) => ({ ...l, parent: l.parent_id ? { name: data.locations.find((x) => x.id === l.parent_id)?.name } : null }))}
          parentId={newParent === TOP ? (data?.scope?.kind === "place" ? data.scope.id : null)
            : newParent ?? (focus && display.rows.get(focus)?.type === "loc" ? focus : data?.scope?.kind === "place" ? data.scope.id : null)}
          onClose={closeModal} onDone={(l, sent) => created("location", l, sent)} />
      )}
      {modal === "import" && <ImportModal onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
      {rowModal?.kind === "rename" && (
        <RenameModal row={rowModal.row} onClose={() => setRowModal(null)}
                     onDone={(name) => rowChanged(rowModal.row, { text: `Renamed it “${name}”.` })} />
      )}
      {rowModal?.kind === "move" && (
        <MoveModal row={rowModal.row} targets={targetsFor(rowModal.row)} parentId={rowModal.row.ref.parent_id || null}
                   topLabel={rowModal.row.type === "loc" && data?.scope ? `Top of ${data.scope.name || "its"} layout` : null}
                   onClose={() => setRowModal(null)}
                   onDone={(to) => rowChanged(rowModal.row, { text: to ? `Moved it inside “${to}”.` : "Moved it to the top level." })} />
      )}
      {reportFor && (
        <NewFailureReportModal positionId={reportFor.id} positionName={reportFor.name} today={data?.today || ""} known={reportFor.known}
                               inside={positionsInScope(display, display?.rows.get(reportFor.id))}
                               onClose={() => setReportFor(null)} onDone={reportFiled} />
      )}
      {eventFor && (
        <LogEventModal positionId={eventFor.id} positionName={eventFor.name} today={data?.today || ""}
                       onClose={() => setEventFor(null)} onDone={eventLogged} />
      )}
      {buildFor && <BuildItemModal product={buildFor} onClose={() => setBuildFor(null)} onDone={built} />}
      {assigning && (
        // A "No functional failure yet" row's modes, under one of the function's functional failures.
        <AssignFailureModal row={assigning} failures={fmeaFailuresOn(rcm, assigning.ref.position_id).filter((f) => f.function_id === assigning.ref.function_id)}
                            onClose={() => setAssigning(null)}
                            onAssign={async (ffId) => {
                              const ids = assigning.ref.mode_ids || [];
                              await ops.assignMany(ids, ffId);
                              setAssigning(null);
                              setRcmFocus(ffId);
                              say(`Assigned ${ids.length === 1 ? "the failure mode" : `${ids.length} failure modes`} to the functional failure.`);
                            }} />
      )}
      {addingFn && (
        <AddFunctionModal position={addingFn} loose={looseModes(whole, addingFn.id)} onClose={() => setAddingFn(null)}
                          onAdd={(values, made) => functionAdded(addingFn.id, values, made)} />
      )}
      {linking && (
        <LinkFailurePicker direction={linking.direction} row={linking.row} whole={whole} onLink={ops.linkMany}
                           onClose={(n) => {
                             setLinking(null);
                             if (n) say(`Linked ${n} ${linking.direction === "cause" ? (n === 1 ? "cause" : "causes") : (n === 1 ? "effect" : "effects")}.`);
                           }} />
      )}
      {deciding && options && (
        <DecisionModal options={options} mode={deciding.ref} onSave={saveDecision} onClose={() => setDeciding(null)} limits
                       workings={workingsFor(rcm, deciding.ref.id)} loadTasks={loadDecisionTasks} />
      )}
    </div>
  );
}
