// The simulation's actions beside an availability answer (run, quick run, cancel, the job's
// status) and the Pro offer shown where a simulation is asked for without Pro.
import { forwardRef, useEffect, useRef, useState } from "react";
import RbdRunsQuote from "../../../components/RbdRunsQuote.jsx";
import Chip from "../../../components/ui/Chip.jsx";
import ProTag from "../../../components/ProTag.jsx";
import ProPrompt from "../../../components/ui/ProPrompt.jsx";
import { jobStatusText, quickSeconds } from "./availabilityText.js";

// The way to run the simulation (Pro) — for a user without Pro, a
// free quick run (#147) a few times a day. While a simulation is queued or
// running on the calculation service (#146), its place in the queue.
// ``primary``: the simulation is this view's next step (no exact figures).
export function SimulationActions({ canSimulate, onSimulate, simulating, graph, quick = null, capMessage = null,
                             onQuick = null, job = null, primary = false, tMax = null, currentState = null,
                             rbdId = null, onCancel = null }) {
  const [upgrade, setUpgrade] = useState(false);
  // At the foot of a long page the offer opened with its buttons under the screen's edge.
  const offerRef = useRef(null);
  useEffect(() => { if (upgrade) offerRef.current?.scrollIntoView?.({ block: "nearest" }); }, [upgrade]);
  if (!onSimulate) return null;
  const canQuick = !canSimulate && !!onQuick && quick && quick.remaining_today > 0 && !capMessage;
  const seconds = quickSeconds(quick);
  return (
    <div className="rbd-sim-actions stack gap-1">
      {capMessage && !canSimulate && <p className="rbd-quick-cap">{capMessage}</p>}
      {!capMessage && !canSimulate && onQuick && quick && quick.remaining_today <= 0 && (
        <p className="rbd-quick-cap">
          You've used today's {quick.per_day} free quick simulations. They reset at 00:00 UTC.
        </p>
      )}
      {job ? (
        <div className="rbd-upgrade-actions">
          <p className="rbd-job-status text-muted sm" role="status" aria-live="polite">{jobStatusText(job)}</p>
          {onCancel && (
            <button type="button" className="secondary" onClick={onCancel}>
              Cancel
            </button>
          )}
        </div>
      ) : (
        <div className="rbd-upgrade-actions">
          {canQuick && (
            <button type="button" className={primary ? "" : "secondary"} onClick={onQuick} disabled={simulating}>
              {simulating ? "Simulating…" : `Run quick simulation (free, ~${seconds} s)`}
            </button>
          )}
          <button
            type="button"
            className={canSimulate && primary ? "" : "secondary"}
            disabled={simulating}
            onClick={() => (canSimulate ? onSimulate() : setUpgrade(true))}
          >
            {simulating && canSimulate ? "Simulating…" : canSimulate ? "Run simulation" : <>Run full simulation<ProTag always /></>}
          </button>
          {canSimulate && !simulating && (
            <RbdRunsQuote graph={graph} tMax={tMax} currentState={currentState} rbdId={rbdId} />
          )}
          {canQuick && (
            <span className="text-muted sm">{quick.remaining_today} of {quick.per_day} free runs left today</span>
          )}
        </div>
      )}
      {upgrade && !canSimulate && <AvailabilityUpgrade graph={graph} ref={offerRef} />}
    </div>
  );
}

// "Quick estimate": a free, time-capped simulation's result (#147).
export function QuickTag() {
  return (
    <Chip tone="warning" style={{ marginLeft: 8 }} title="A free, time-capped simulation: fewer replications than a full run">
      Quick estimate
    </Chip>
  );
}

// The Pro offer: shown when a free user asks for the simulation, and instead
// of an error for a diagram whose figures need it (no exact ones). The full
// simulation is a paid feature; a quick, time-capped one is free a few times
// a day (#147) — offered here when ``offer`` (the 402's) says so.
export const AvailabilityUpgrade = forwardRef(function AvailabilityUpgrade({ graph, offer = null, capMessage = null, onQuick = null, running = false, what = "availability estimate" }, ref) {
  const exportDiagram = () => {
    // RbdBuilder listens for this event and downloads the saved diagram as a
    // standalone SurPyval + RePyability script (free for every viewer).
    window.dispatchEvent(new CustomEvent("reliafy:rbd-export", { detail: { graph } }));
  };
  const canQuick = !!onQuick && offer && offer.remaining_today > 0 && !capMessage;
  const seconds = quickSeconds(offer);
  return (
    <ProPrompt
      ref={ref}
      title={canQuick ? <>Run a quick {what} — free.</> : capMessage ? null
        : "The full simulation is part of Pro."}
      actions={(
        <>
          {canQuick && (
            <button type="button" onClick={onQuick} disabled={running}>
              {running ? "Simulating…" : `Run quick simulation (free, ~${seconds} s)`}
            </button>
          )}
          <button type="button" className="secondary" onClick={exportDiagram}>
            Download and run it yourself
          </button>
        </>
      )}
    >
      {canQuick ? (
        <>
          This diagram's figures need the simulation. A quick one runs for about {seconds} s and reports how many
          replications it ran and how precise the estimate is. {offer.remaining_today} of {offer.per_day} free runs
          left today. Pro runs the full simulation for a tighter estimate.
        </>
      ) : capMessage || "It runs to a precision target, for as long as its time budget allows; a quick run stops after a few seconds. You can also download the diagram and run it yourself."}
    </ProPrompt>
  );
});
