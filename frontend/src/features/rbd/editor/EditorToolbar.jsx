// One toolbar row above the RBD canvas (docs/design-system/components/RbdToolbar.md): the
// building tools on the left (+ Add block, the one primary; Undo, Redo; the diagram's settings),
// what it's doing in the middle, and its state and the rest on the right (saved, the check, Full
// screen, ⋯). One row at every width: as space runs short Full screen, then Undo and Redo, move
// into ⋯ and the status and check show their icon alone.
import { useCallback, useRef } from "react";
import useMenuDismiss from "../../../components/useMenuDismiss.js";
import { CloseIcon } from "../../../components/icons.jsx";
import { groupSummary } from "../../../ccfModels.js";
import { unitInText } from "../../../components/unitText.js";
import Chip from "../../../components/ui/Chip.jsx";
import Toast from "../../../components/ui/Toast.jsx";
import { readingTime } from "../../../components/ui/toast.js";
import FullScreenButton from "../../../components/FullScreenButton.jsx";
import IconButton from "../../../components/ui/IconButton.jsx";
import { formatPercent } from "../../../format.js";
import { canRedo, canUndo } from "../../../rbdHistory.js";
import { SAMPLE_SUFFIX, TIME_UNITS, crewLimit } from "./constants.js";
import DiagramSettings from "./DiagramSettings.jsx";
import { RedoIcon, SaveIcon, UndoIcon } from "./icons.jsx";
import ValidationStatus from "./ValidationStatus.jsx";

// ``addMenu`` and ``moreMenu``: the + Add block and ⋯ menus (AddBlockMenu.jsx, MoreMenu.jsx).
export default function EditorToolbar({
  addMenu, moreMenu, history, undo, redo, dirtySinceStep, rbdUnit, setRbdUnit, repairable, network, setMode, policies,
  setSafety, setModal, diagramCosts, planOpen, togglePlan, ccfGroups, ccfListOpen, setCcfListOpen, labelFor, editCcf, removeCcf,
  connectHint, setConnectHint, full, savedRbdName, savedRbdId, savedRbdReadOnly, saveStatus, saverRef, validation,
  validationStale, validating, runValidate, openBlockModel, makeRepeatOf, keepSeparate, keepAllNeeded, autosave,
  quickSave, fullBtnRef, toggleFull, pane,
}) {
  // The common-cause list closes like every menu here: a click outside, Escape, or the mouse moved away.
  const ccfMenu = useRef(null);
  const closeCcfList = useCallback(() => setCcfListOpen(false), [setCcfListOpen]);
  useMenuDismiss(ccfListOpen, closeCcfList, ccfMenu);
  return (
    <div className="rbd-toolbar">
      <div className="rbd-tb-tools">
      {addMenu}
      <div className="rbd-tb-history rbd-tb-history-bar" role="group" aria-label="Undo and redo" data-steps={`${history.past.length}/${history.future.length}`}>
        <button type="button" className="ghost sm rbd-icon-btn" onClick={undo} disabled={!canUndo(history) && !dirtySinceStep}
                aria-label="Undo" title="Undo (Ctrl+Z, ⌘Z on a Mac)"><UndoIcon /></button>
        <button type="button" className="ghost sm rbd-icon-btn" onClick={redo} disabled={!canRedo(history)}
                aria-label="Redo" title="Redo (Ctrl+Shift+Z, ⌘⇧Z on a Mac)"><RedoIcon /></button>
      </div>
      <DiagramSettings
        unit={rbdUnit}
        onUnit={setRbdUnit}
        kind={repairable ? "repairable" : network ? "network" : "non"}
        onKind={setMode}
        network={network}
        safety={repairable && !!policies.safety_function}
        onSafety={setSafety}
        sil={policies.target_sil}
        onSil={() => setModal("safety")}
        repairable={repairable}
        planOpen={planOpen}
        onPlan={togglePlan}
        downtimeRate={diagramCosts?.downtime_rate ?? null}
        onCosts={() => setModal("costs")}
        crews={repairable ? crewLimit(policies) : 0}
        onCrews={() => setModal("crews")}
      />
        {/* Common-cause groups: a chip that drops the list beneath it. */}
        {ccfGroups.length > 0 && (
          <div className="rbd-ccf-menu" ref={ccfMenu}>
            <Chip
              className={ccfListOpen ? "open" : ""}
              onClick={() => setCcfListOpen((o) => !o)}
              title="Common-cause groups in this diagram"
            >
              ⚭ {ccfGroups.length}<span className="rbd-ccf-text"> common-cause group{ccfGroups.length === 1 ? "" : "s"}</span>
            </Chip>
            {ccfListOpen && (
              <div className="rbd-ccf-list">
                <div className="rbd-ccf-list-h">Common-cause groups</div>
                {ccfGroups.map((g) => (
                  <div className="rbd-ccf-row" key={g.id}>
                    <button type="button" className="rbd-ccf-row-members" onClick={() => editCcf(g)} title={(g.members || []).map(labelFor).join(", ")}>
                      {(g.members || []).map(labelFor).join(" · ")}
                    </button>
                    <button className="rbd-ccf-row-beta" onClick={() => editCcf(g)} title="Edit the group's model">{groupSummary(g, unitInText(rbdUnit || ""), formatPercent)}</button>
                    <button className="rbd-ccf-row-x" onClick={() => removeCcf(g.id)} title="Ungroup" aria-label="Ungroup">×</button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
      <datalist id="rbd-time-units">
        {TIME_UNITS.map((u) => (
          <option value={u} key={u} />
        ))}
      </datalist>
      {/* What an action just did: the toolbar's Toast, gone after a moment. */}
      <Toast placement="toolbar" message={connectHint} duration={readingTime(connectHint, /^(Saved|Phases set)\. /.test(connectHint) ? 8000 : 2600)} onClose={() => setConnectHint("")} />
      <div className="rbd-toolbar-actions">
        {/* In full screen the page's title is out of sight: the diagram's name shows here. */}
        {full && <span className="rbd-full-name">{(savedRbdName || "").replace(SAMPLE_SUFFIX, "") || "Untitled RBD"}</span>}
        <span className={`rbd-save-status is-${saveStatus.tone}`} title={saveStatus.title} role="status">
          <SaveIcon kind={saveStatus.icon} />
          <span className="rbd-save-text">{saveStatus.text}</span>
        </span>
        {saveStatus.action === "retry" && (
          <button type="button" className="link rbd-save-retry" onClick={() => saverRef.current.retry()}>Retry</button>
        )}
        {saveStatus.action === "copy" && (
          <button type="button" className="link rbd-save-retry rbd-save-copy" onClick={() => setModal("saveasnew")}>Save a copy…</button>
        )}
        <ValidationStatus
          validation={validation}
          stale={validationStale}
          validating={validating}
          onValidate={runValidate}
          onOpenBlock={openBlockModel}
          onMakeRepeat={savedRbdReadOnly || repairable || network ? null : makeRepeatOf}
          onSeparate={savedRbdReadOnly || repairable || network ? null : keepSeparate}
          onAllNeeded={savedRbdReadOnly || network ? null : keepAllNeeded}
        />
        {/* The explicit Save: a diagram not saved yet, a sample (a copy), or autosave turned off. */}
        {!autosave && saveStatus.action !== "view" && (
          <button type="button" className="secondary sm rbd-save-main" onClick={quickSave}>
            {savedRbdId && !savedRbdReadOnly && savedRbdName.trim() ? "Save" : savedRbdReadOnly ? "Save a copy…" : "Save…"}
          </button>
        )}
        <FullScreenButton ref={fullBtnRef} full={full} onClick={toggleFull} base="ghost sm"
                          className={full ? "" : "rbd-icon-btn is-icon rbd-tb-full"} />
        {moreMenu}
        {pane?.onClose && (
          <IconButton onClick={pane.onClose} label={pane.closeLabel || "Close"} title="Back to the table (Esc)"><CloseIcon /></IconButton>
        )}
      </div>
      {/* In full screen, Exit is the toolbar's last button, always on show.
          (The way in is on the canvas's corner: the toolbar is full.) */}
    </div>
  );
}
