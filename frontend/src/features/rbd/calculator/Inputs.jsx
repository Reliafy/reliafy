// The calculator's inputs: the reliability inputs row, the "As of now" tick and each block's state now.
import { Fragment } from "react";
import JointBlockSource from "../../../components/JointBlockSource.jsx";
import { BandControls } from "../../../components/RbdBand.jsx";
import ScrollCue from "../../../components/ui/ScrollCue.jsx";
import PercentField from "../../../components/PercentField.jsx";
import { Checkbox, Select, TextInput } from "../../../components/ui/Controls.jsx";
import Field from "../../../components/ui/Field.jsx";
import QuantityInput from "../../../components/ui/QuantityInput.jsx";

// "As of now", said in words beside the box: tick it to give each block its
// state today (its age, or that it has failed) and run the results from now
// rather than from new.
const AS_OF_HINT = "Start from today: give each block its age now (or mark it failed), and the results run from now instead of from new.";
export function AsOfToggle({ checked, onChange }) {
  return (
    <Checkbox className="rbd-asof-toggle" title={AS_OF_HINT} checked={checked} onChange={(e) => onChange(e.target.checked)}
              label={<span>As of now <small className="rbd-asof-sub text-muted xs">from today's ages</small></span>} />
  );
}

// "As of now": each block's state now. A repairable block can be down (with
// how long it has been in repair, #155); a non-repairable one has failed for
// good (#173). Either can have run some time since new.
export function AsOfPanel({ blocks, states, onChange, unitLabel, repairable, sources = {}, agesNote = null }) {
  const outMode = repairable ? "down" : "failed";
  return (
    <div className="rbd-asof-panel">
      <p className="text-muted m-0">
        {repairable
          ? "Mark blocks that are down now (with how long they've been in repair) or set how long " +
            "they've been running since new or their last renewal. Blocks left as New start new."
          : "Mark blocks that have failed, or set how long they've been running. Results then run " +
            "from now: the remaining life. Blocks left as New start new."}
      </p>
      {agesNote && <p className="text-muted m-0">{agesNote}</p>}
      <ScrollCue className="rbd-avail-imp-scroll rbd-asof-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Block</th>
              <th className="lbl">State now</th>
              <th>{repairable ? "Time" : "Running for"}{unitLabel}</th>
            </tr>
          </thead>
          <tbody>
            {blocks.map((b) => {
              const st = states[b.id] || { mode: "new", value: "" };
              // A state set before the diagram changed kind reads as this kind's.
              const mode = st.mode === "down" || st.mode === "failed" ? outMode : st.mode;
              const timed = mode === "age" || mode === "level" || (repairable && mode === "down");
              const byCondition = repairable && mode === "joint" && b.jointNow;
              return (
                <Fragment key={b.id}>
                <tr className={mode === outMode ? "is-down" : ""}>
                  <td>
                    {b.label}
                    {sources[b.id] && (
                      <small className={"rbd-asof-source" + (sources[b.id].missing || sources[b.id].guessed ? " is-caveat" : " text-muted xs")}>
                        {sources[b.id].text}
                      </small>
                    )}
                  </td>
                  <td className="lbl">
                    <Select
                      value={mode}
                      aria-label={`${b.label} state now`}
                      onChange={(e) => onChange(b.id, { mode: e.target.value })}
                    >
                      <option value="new">New</option>
                      <option value="age">Running</option>
                      {b.wear && !repairable && <option value="level">Measured wear</option>}
                      {repairable && b.jointNow && <option value="joint">By condition</option>}
                      <option value={outMode}>{repairable ? "Down" : "Failed"}</option>
                    </Select>
                  </td>
                  <td>
                    {!timed ? (
                      <span className="text-muted sm">—</span>
                    ) : (
                      <TextInput
                        size="compact" type="number" inputMode="decimal"
                        min="0"
                        step="any"
                        value={st.value}
                        placeholder={mode === "down" ? "in repair for" : mode === "level" ? "wear now" : "age"}
                        aria-label={mode === "down" ? `${b.label}: time into its repair` : mode === "level" ? `${b.label}: wear measured now` : `${b.label}: age`}
                        onChange={(e) => onChange(b.id, { value: e.target.value })}
                      />
                    )}
                    {mode === "level" && b.wear && (
                      <small className="text-muted xs"> {b.wear.unit} (limit {b.wear.limit}{b.wear.unit ? ` ${b.wear.unit}` : ""})</small>
                    )}
                    {timed && mode !== "level" && b.own && (
                      <small className="text-muted xs"> {String(b.own).toLowerCase()}</small>
                    )}
                    {byCondition && <span className="text-muted sm">{st.joint ? "from its readings" : "pick below"}</span>}
                  </td>
                </tr>
                {byCondition && (
                  <tr className="rbd-asof-joint">
                    <td colSpan={3}>
                      {/* The unit in service now, from a condition and life model; the block's own model
                          stays the life of the units that replace it. */}
                      <JointBlockSource value={st.joint} onChange={(m) => onChange(b.id, { joint: m })} />
                      <p className="text-muted xs m-0">Replacements: the block's own life model.</p>
                    </td>
                  </tr>
                )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
    </div>
  );
}

// The reliability view's settings: one component for both kinds of diagram, a non-repairable
// diagram's reliability and a repairable one's Reliability view (the time to its first system
// failure). The horizon (``horizon``: the x-axis limit, or a repairable diagram's presets and
// Custom), the time the answer is read at, the system's age (non-repairable only: ``ageNow``),
// the design life, the confidence band and "As of now"; then the action.
export function ReliabilityInputs({ horizon, unitLabel, unitWords = null, evalT, onEvalT, evalLabel, tMax, ageNow = null, targetPct, onTargetPct,
                             targetCheck, band, onBand, asOf, onAsOf, action, className = "" }) {
  return (
    <div className={"calc-controls rbd-calc-inputs" + (className ? ` ${className}` : "")}>
      {horizon}
      <Field label={evalLabel}>
        <QuantityInput label={`${evalLabel}${unitLabel}`} unit={unitWords} chars={8} min="0" max={tMax || undefined}
                       value={evalT} onChange={onEvalT} />
      </Field>
      {ageNow && (
        <Field label="Age now">
          <QuantityInput label={`Age now${unitLabel}`} unit={unitWords} chars={8} min="0" placeholder="0"
                         value={ageNow.value} onChange={ageNow.onChange} />
        </Field>
      )}
      <PercentField label="Design life at R" title="The design life: how long system reliability stays at or above this"
        value={targetPct} onChange={onTargetPct} check={targetCheck} placeholder="90" />
      <BandControls value={band} onChange={onBand} />
      <AsOfToggle checked={asOf} onChange={onAsOf} />
      {!asOf && action}
    </div>
  );
}
