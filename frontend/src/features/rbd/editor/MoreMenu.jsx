// ⋯ on the RBD toolbar: what a narrow toolbar had no room for, saving, and the diagram's less
// common actions (auto-arrange, phased mission, costs, crews, safety function, downloads).
import { Link } from "react-router-dom";
import { JSON_EXPORT_TIP, PYTHON_EXPORT_TIP } from "../../../api.js";
import { unitInText } from "../../../components/unitText.js";
import { formatNumber } from "../../../format.js";
import { canRedo, canUndo } from "../../../rbdHistory.js";
import { SAVE_AS_NEW_HINT } from "../../../rbdSaveState.js";
import { MoreIcon } from "./icons.jsx";
import ToolbarMenu from "./ToolbarMenu.jsx";

export default function MoreMenu({
  moreBtnRef, full, toggleFull, undo, redo, history, dirtySinceStep, saveStatus, savedRbdId, setModal, autosavePref,
  autosaveHeld, autosave, toggleAutosave, autoLayout, network, repairable, setPhasesOpen, mission, everyInstant,
  toggleAllInstant, diagramCosts, rbdUnit, policies, exportAs, exporting, exportPicture,
  pane, unitsItems = [],
}) {
  return (
    <ToolbarMenu label={<MoreIcon />} title="More for the diagram: costs, crews, phases, auto-arrange" aria="More" caret={false} look="ghost sm" triggerRef={moreBtnRef}>
      {/* What a narrow toolbar had no room for (shown by the builder's width, rbdEditorLayout.js). */}
      {!full && (
        <button className="ovm-item rbd-mi-tight" onClick={toggleFull} aria-keyshortcuts="F" title="Full screen (F)">Full screen</button>
      )}
      <button className="ovm-item rbd-mi-cramped" onClick={undo} disabled={!canUndo(history) && !dirtySinceStep}>Undo</button>
      <button className="ovm-item rbd-mi-cramped" onClick={redo} disabled={!canRedo(history)}>Redo</button>
      {/* A cramped toolbar has no room for the status's "Save a copy…": it is here instead. */}
      {saveStatus.action === "copy" && !savedRbdId && (
        <button className="ovm-item rbd-mi-cramped" onClick={() => setModal("saveasnew")}>Save a copy…</button>
      )}
      <div className="rbd-menu-sep rbd-mi-tight" role="separator" />
      {savedRbdId && saveStatus.action !== "view" && (
        <button className="ovm-item" onClick={() => setModal("saveasnew")}>
          Save as new…
          <span className="ovm-why">{SAVE_AS_NEW_HINT}</span>
        </button>
      )}
      {/* Autosave starts once the diagram has been saved and named: before that the item says so,
          rather than a tick beside "Not saved yet". */}
      <button className="ovm-item" role="menuitemcheckbox" aria-checked={!!autosavePref} onClick={toggleAutosave}
              title="Save each change a moment after you make it. For all your diagrams; also in Settings.">
        {autosavePref && autosaveHeld && !autosave
          ? "Autosave ✓ (waits until you save the applied design)"
          : autosavePref && !autosave
          ? "Autosave ✓ (starts after the first save)"
          : `Autosave${autosavePref ? " ✓" : ""}`}
      </button>
      <div className="rbd-menu-sep" role="separator" />
      <button className="ovm-item" onClick={autoLayout}>Auto-arrange</button>
      {unitsItems.map((it) => <button key={it.id} className="ovm-item" onClick={it.onSelect}>{it.label}</button>)}
      {!network && (
        <button
          className="ovm-item"
          onClick={() => setPhasesOpen(true)}
          title={repairable ? "Its next mission through phases, with no repairs during it: each phase with its own duration and the blocks it needs"
            : "A mission through phases (take-off, cruise, landing), each with its own duration and the blocks it needs"}
        >
          Phased mission…{mission.phases?.length ? " ✓" : ""}
        </button>
      )}
      {repairable && (
        <button
          className="ovm-item"
          role="menuitemcheckbox"
          aria-checked={everyInstant}
          onClick={toggleAllInstant}
          title={everyInstant
            ? "Every block is repaired instantly: it still fails and costs, but is never down. Click to use each block's repair time again."
            : "Repair every block instantly — it still fails and costs, but is never down (e.g. proof-tested channels, or no repair-time data). Each block's repair time is kept for later."}
        >
          Every block repaired instantly{everyInstant ? " ✓" : ""}
        </button>
      )}
      {repairable && (
        <button
          className="ovm-item"
          onClick={() => setModal("costs")}
          title={
            diagramCosts?.downtime_rate != null
              ? `System downtime costs ${formatNumber(diagramCosts.downtime_rate)} per ${(unitInText(rbdUnit) || "time unit").replace(/s$/, "")}`
              : "System downtime cost and ownership horizon (block costs are on each block)"
          }
        >
          Costs…{diagramCosts ? " ✓" : ""}
        </button>
      )}
      {repairable && (
        <button
          className="ovm-item"
          onClick={() => setModal("crews")}
          title="Repair crews shared by the blocks, and maintenance groups' set-up costs"
        >
          Crews and groups…
          {policies.repair_crews?.crews
            ? ` (${policies.repair_crews.crews} crew${policies.repair_crews.crews === 1 ? "" : "s"})`
            : ""}
        </button>
      )}
      <button
        className="ovm-item"
        onClick={() => setModal("safety")}
        title="A safety instrumented function: report PFDavg and the SIL"
      >
        Safety function…{repairable && policies.safety_function ? " ✓" : ""}
      </button>
      {/* The canvas as it's drawn, saved or not. */}
      <button className="ovm-item" onClick={() => exportPicture("png")}>Download picture (PNG)</button>
      <button className="ovm-item" onClick={() => exportPicture("svg")}>Download picture (SVG)</button>
      {/* The saved diagram as a script or a RePyability file. Shown before
          it's saved too, greyed, with the reason under it. */}
      {[
        ["python", "Download as Python", PYTHON_EXPORT_TIP],
        ["json", "Download as RePyability JSON", JSON_EXPORT_TIP],
      ].map(([kind, label, tip]) => (
        <button
          key={kind}
          className="ovm-item"
          onClick={() => exportAs(kind)}
          disabled={!savedRbdId || !!exporting}
          aria-describedby={savedRbdId ? undefined : `rbd-dl-why-${kind}`}
          title={savedRbdId ? tip : undefined}
        >
          {exporting === kind ? "Preparing…" : label}
          {!savedRbdId && <span id={`rbd-dl-why-${kind}`} className="ovm-why">Save first</span>}
        </button>
      ))}
      {pane?.fullPath && (
        <Link className="ovm-item" to={pane.fullPath} onClick={(e) => pane.onOpenFull?.(e, pane.fullPath)}>Open full page</Link>
      )}
    </ToolbarMenu>
  );
}
