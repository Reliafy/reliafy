// The Explorer's RCM and FME(C)A tabs: a row's actions and the details beside the table.
import { onlyStandard } from "../../rcmStandards.js";
import { useMemo } from "react";
import { rememberChange, usePosition } from "../../components/TreeDetail.jsx";
import { dragSource } from "../../rcmDrag.js";
import { Details } from "../../components/RcmWorksheet.jsx";
import Panel from "../../components/Panel.jsx";
import { functionSummary, isRcmRow, unlinkEmptiesFailure, workingsFor } from "../../explorerRcm.js";
import { LEVEL_OF } from "../../rcmWorksheet.js";
import { positionSummary } from "../../explorerFmea.js";
import RcmPositionPanel from "../../components/RcmPositionPanel.jsx";
import { FmeaPositionPanel } from "../../components/FmeaPanels.jsx";
import { saveErrorText } from "../../confirm.js";
import { rowKind } from "../../explorerTabs.js";
import { ASSETS_LIST_PATH } from "../../maintenanceAssets.js";
import { DELETE_KIND } from "../../treeDelete.js";
import { RCM_DELETE_KIND, deletesWithCascade, rcmDeleteId } from "../../rcmDelete.js";
import { PRODUCTS_PATH } from "../../products.js";

// An RCM row added, removed, deleted, linked and unlinked.
export function rcmRowActions(scope) {
  const {
    rootProp, navigate, root, rcmOn, pending, load, confirm, deleteTree, deleteRcm, loadRcm, ops, setRcmFocus, setPanel, setLinking, setAddingFn, say, setToast,
    announce, whole, display,
  } = scope;

  // Adding from a row's menu, the heading or the details: the new row is
  // picked, the way down to it opened and brought into view once the RCM is
  // read again.
  const runAdd = (r) => {
    const kind = r.ref.add;
    if (kind === "fn") { setAddingFn({ id: r.ref.position_id, name: display.rows.get(r.ref.position_id)?.ref?.name || "" }); return; }
    ops.add(kind, {
      positionId: r.ref.position_id, functionId: r.ref.function_id, failureId: r.ref.functional_failure_id ?? null,
      standardId: r.ref.standard_id ?? null,
    })
      .then((id) => {
        if (!id) return;
        pending.current = id;
        setPanel(true);
        say(`Added the ${kind === "std" ? "performance standard" : kind === "fail" ? "functional failure" : "failure mode"}.`);
      }, (e) => say(saveErrorText(e, { offline: navigator.onLine === false }), "error"));
  };
  // Add function…: the dialog's fields written together, then the row to go on from
  // opened (ops.addFunction says which).
  const functionAdded = async (positionId, values, made) => {
    const id = await ops.addFunction(positionId, values, made);
    pending.current = id;
    setAddingFn(null);
    setPanel(true);
    const with_ = [values.standard && "performance standard", values.failure && "functional failure", values.mode && "failure mode"].filter(Boolean);
    say(`Added the function${with_.length ? ` and its ${with_.join(", ").replace(/, ([^,]*)$/, " and $1")}` : ""}.`);
  };
  // Inside a function: a functional failure (under its one standard, else under none); inside a
  // standard's row: one that breaches it; inside the "No standard" row: one
  // under none; inside a functional failure: a failure mode.
  const addInside = (r) => runAdd({ ref: {
    add: r.type === "fn" || r.type === "std" || r.type === "nostd" ? "fail" : "mode", position_id: r.ref.position_id,
    function_id: r.type === "fn" ? r.ref.id : r.type === "std" || r.type === "nostd" ? r.ref.function_id : null,
    standard_id: r.type === "std" ? r.ref.standard_id : r.type === "fn" ? onlyStandard(r.ref)?.id ?? null : null,
    functional_failure_id: r.type === "fail" ? r.ref.id : null,
  } });
  // The confirm stays open (its button saying "Deleting…") until the server
  // has done it, so it's sent once; a refusal shows in the confirm.
  const remove = async (r) => {
    const level = LEVEL_OF[r.type].label.toLowerCase();
    // A standard comes off its function (its failures stay); the rest are deleted.
    const verb = r.type === "std" ? "Remove" : "Delete";
    const ok = await confirm({
      title: `${verb} this ${level}?`, body: ops.removeText(r), confirmLabel: `${verb} ${level}`,
      pendingLabel: `${verb === "Remove" ? "Removing" : "Deleting"}…`, failedWhat: `${verb.toLowerCase()} it`,
      run: () => ops.remove(r).then(() => true),
    });
    if (!ok) return;
    setRcmFocus(isRcmRow(display.rows.get(r.parent)) ? r.parent : null);
    say(`${verb === "Remove" ? "Removed" : "Deleted"} the ${level}.`);
  };
  // Delete on an RCM row (its menu, or the foot of its details): a function,
  // standard, failure or mode goes with everything under it, in a dialog that
  // counts it first, then a toast with Undo; the old single standard text is
  // cleared as before.
  const removeRow = (r) => (deletesWithCascade(r) ? deleteRcmRow(r) : remove(r));
  const deleteRcmRow = async (row) => {
    const done = await deleteRcm({ kind: RCM_DELETE_KIND[row.type], id: rcmDeleteId(row), name: row.ref.text });
    if (!done) return;
    // The RCM and the tree read again, the row it was under picked, and the toast with Undo.
    const t = done.toast;
    setRcmFocus(isRcmRow(display.rows.get(row.parent)) ? row.parent : null);
    Promise.resolve(loadRcm()).then(() => load());
    setToast({ text: t.text, restore: { rcm: true, id: t.id, name: t.name, focus: row.key }, at: Date.now() });
    announce(`${t.text} Press Control Z to undo.`);
  };
  // Delete… on a position or location row: the confirm counts what goes first.
  const deleteTreeRow = async (row) => {
    const done = await deleteTree({ kind: DELETE_KIND[row.type], id: row.key, name: row.ref.name });
    if (!done) return;
    const t = done.toast;
    // The tree's own top (a product's design, or a tree opened on its own): nothing left
    // to show here, so Products (or the Assets list) shows the toast.
    if (root && row.key === root) {
      navigate(rootProp ? PRODUCTS_PATH : ASSETS_LIST_PATH, { state: { deleted: t } });
      return;
    }
    // The tree read again, the row it was inside picked, and the toast with Undo.
    const up = row.ref.parent_id && display.rows.has(row.ref.parent_id) ? row.ref.parent_id : null;
    if (up != null) pending.current = up;
    if (rcmOn) loadRcm();
    load();
    setToast({ text: t.text, restore: { kind: t.kind, id: t.id, name: t.name }, at: Date.now() });
    announce(`${t.text} Press Control Z to undo.`);
    if (up != null) setTimeout(() => document.getElementById(`tp-${up}`)?.focus({ preventScroll: true }), 300);
  };
  // Linking functional failures (from a row's menu or the panel): the picker,
  // and taking a link off, with one confirm when it would leave the higher
  // failure with nothing explaining it.
  const openLink = (r, direction) => setLinking({ row: r, direction });
  const unlinkPair = async (effectId, causeId) => {
    if (unlinkEmptiesFailure(whole, effectId, causeId)) {
      const e = whole.rows.get(effectId);
      const ok = await confirm({
        title: "Unlink this cause?",
        body: `This was the only explanation of “${(e.ref.text || "").slice(0, 80)}”. It will have no cause or failure mode, so its position is no longer analysed.`,
        confirmLabel: "Unlink anyway", pendingLabel: "Unlinking…", failedWhat: "unlink it",
        run: () => ops.unlink(effectId, causeId).then(() => true),
      });
      if (ok) say("Unlinked.");
      return;
    }
    ops.unlink(effectId, causeId).then(() => say("Unlinked."), (e) => say(saveErrorText(e, { what: "unlink it", offline: navigator.onLine === false }), "error"));
  };
  Object.assign(scope, { runAdd, functionAdded, addInside, removeRow, deleteTreeRow, openLink, unlinkPair });
}

// The RCM and FME(C)A tabs' details beside the table.
export function useRcmSide(scope) {
  const {
    phone, fmeaOn, rcmOn, version, detailsHeading, ops, rcm, notesAt, setNotesAt, panel, setPanel, setDeciding, addStart, options, fopts, say,
    setMoving, whole, display, focus, focusRow, reveal, openNew, setNewTick, pick, runAdd, addInside, removeRow, openLink, unlinkPair, commit,
    expandDetails, collapseDetails, wideDetails, detailsRow, taskDirty, leaveTask, viewOnly,
  } = scope;
  // The FME(C)A tab with a position picked: its criticality matrix beside the table.
  const fmeaPosRow = fmeaOn && panel && !detailsRow && focusRow?.type === "pos" ? focusRow : null;
  // The RCM tab with a position picked: its operating context and functions beside the table.
  const rcmPosRow = rcmOn && !fmeaOn && panel && !detailsRow && focusRow?.type === "pos" ? focusRow : null;
  const rcmPosition = usePosition(rcmPosRow ? rcmPosRow.key : null, version);
  const rcmPosFns = useMemo(() => (rcmPosRow ? functionSummary(whole, rcmPosRow) : []), [rcmPosRow, whole]);
  const fmeaPos = useMemo(() => (fmeaPosRow ? positionSummary(whole, fmeaPosRow.key, fopts) : null), [fmeaPosRow, whole, fopts]);
  // A failure mode moved under another functional failure from the panel: a
  // refusal is said in the heading, in plain words.
  // A function's notes and rationale opened (a decision's linked notes): the function picked, its
  // details shown with the notes in full.
  const openNotes = (fnKey) => {
    pick(fnKey, { go: true });
    setNotesAt({ key: fnKey, at: Date.now() });
  };
  scope.openNotes = openNotes;
  const panelOps = {
    ...ops,
    create: (kind, where, text) => ops.create(kind, where, text).then((id) => { openNew.current = id; setNewTick((t) => t + 1); return id; }),
    notesView: { token: (r) => (notesAt?.key === r.key ? notesAt.at : null) },
    assign: (r, ffId, fnId = null) => ops.assign(r, ffId, fnId).catch((e) => say(saveErrorText(e, { offline: navigator.onLine === false }), "error")),
  };
  // The FME(C)A's groups in a failure mode's details (both tabs; first on
  // the FME(C)A tab), with the action priority table and the RCM read for the
  // "Under" choice.
  const fmeaPanel = rcm ? { on: fmeaOn, opts: fopts, rcm } : null;
  // What a task needs, typed in its details and not saved: leaving them asks first.
  const closeDetails = async () => {
    if (!(await leaveTask())) return;
    setPanel(false);
    document.getElementById(`tp-${focus}`)?.focus({ preventScroll: true });
  };
  const rcmSide = detailsRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <Details r={detailsRow} display={display} whole={whole} readOnly={!!viewOnly} phone={phone} headingRef={detailsHeading} ops={panelOps}
               links={{ onLink: openLink, onUnlink: unlinkPair }}
               onCommit={commit} onAdd={addInside} onDelete={removeRow} onDecision={(r) => setDeciding(r)}
               expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
               addStart={addStart} onSaid={say}
               onMove={fmeaOn ? null : (r, { task = false } = {}) => (task ? setMoving({ taskFrom: r.key }) : setMoving({ src: dragSource(whole, r.key) }))}
               onClose={closeDetails} fmea={fmeaPanel} dirtyRef={taskDirty}
               options={options} workings={detailsRow.type === "mode" ? workingsFor(rcm, detailsRow.ref.id) : []}
               onSelect={async (k, o) => { if (await leaveTask()) { if (o?.notes) openNotes(k); else reveal(k); } }} />
    </div>
  ) : fmeaPosRow && fmeaPos ? (
    // The FME(C)A tab with a position picked: its criticality matrix, Cr and
    // the modes ranked by Cm (a sheet on a phone).
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <FmeaPositionPanel row={fmeaPosRow} summary={fmeaPos} phone={phone} headingRef={detailsHeading} onClose={closeDetails}
                         expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                         onSelect={(k) => { reveal(k); setPanel(true); }} />
    </div>
  ) : rcmPosRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <RcmPositionPanel row={rcmPosRow} kind={rowKind(rcmPosRow) || "Position"} functions={rcmPosFns} position={rcmPosition}
                        phone={phone} headingRef={detailsHeading} onClose={closeDetails} canAdd={!viewOnly}
                        expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                        onSelect={(k) => { reveal(k); setPanel(true); }}
                        onAdd={() => runAdd({ ref: { add: "fn", position_id: rcmPosRow.key } })}
                        onContextSaved={(text) => rememberChange(rcmPosRow.key, version, { operating_context: text })} />
    </div>
  ) : wideDetails && (
    // Expanded with a position picked: the room says what to pick (the tree beside it).
    <div className="rw tt-side">
      {/* Only "Back to table" (and Esc): there's nothing to close. (onExpand is never offered here.) */}
      <Panel mode="wide" className="rw-panel-pick" ariaLabel="Details" kind="Details" onExpand={() => {}} onCollapse={collapseDetails}>
        <p className="rw-inside text-muted sm">{fmeaOn ? "Pick a function or failure mode in the tree to see it here." : "Pick a function, performance standard, functional failure or failure mode in the tree to see it here."}</p>
      </Panel>
    </div>
  );
  Object.assign(scope, { closeDetails, rcmSide });
}
