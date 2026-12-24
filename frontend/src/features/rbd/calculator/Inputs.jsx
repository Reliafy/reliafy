// The calculator's inputs: the reliability inputs row, the "As of now" tick and each block's state now.
import usePhone from "../../../usePhone.js";
import { Fragment } from "react";
import JointBlockSource from "../../../components/JointBlockSource.jsx";
import { BandControls } from "../../../components/RbdBand.jsx";
import ScrollCue from "../../../components/ui/ScrollCue.jsx";
import PercentField from "../../../components/PercentField.jsx";
import { Checkbox, Select, TextInput } from "../../../components/ui/Controls.jsx";
import Field from "../../../components/ui/Field.jsx";
import QuantityInput from "../../../components/ui/QuantityInput.jsx";
import Reason from "../../../components/ui/Reason.jsx";
import SegmentedControl from "../../../components/ui/SegmentedControl.jsx";
import { roundSig } from "../../../format.js";
import { jobStatusText } from "./availabilityText.js";
import { WINDOW_PRESETS, presetChip } from "./calcInputs.js";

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

// Enter pressed in a number box (not on a button, a tick or a menu, which have their own Enter).
export const entersInBox = (e) => e.key === "Enter" && !e.defaultPrevented && !e.nativeEvent?.isComposing
  && e.target?.tagName === "INPUT" && !["checkbox", "radio", "button", "submit"].includes(e.target.type);

// The reliability view's settings: one component for both kinds of diagram, a non-repairable
// diagram's reliability and a repairable one's Reliability view (the time to its first system
// failure). A repairable diagram's presets and Custom (``horizon``), the time the answer is read at,
// the system's age (non-repairable only: ``ageNow``), the design life, the confidence band, how far
// a non-repairable diagram's chart runs (``chartTo``) and "As of now"; then the action. ``anyTime``
// (one-shot blocks alone): nothing about time is asked. ``onEnter``: Enter in a box calculates.
export function ReliabilityInputs({ horizon = null, chartTo = null, unitLabel, unitWords = null, evalT, onEvalT, evalLabel, tMax, ageNow = null, targetPct, onTargetPct,
                             targetCheck, band, onBand, asOf, onAsOf, action, className = "", anyTime = false, onEnter = null }) {
  return (
    <div className={"calc-controls rbd-calc-inputs" + (className ? ` ${className}` : "")}
         onKeyDown={onEnter ? (e) => { if (entersInBox(e)) onEnter(); } : undefined}>
      {horizon}
      {!anyTime && <Field label={evalLabel}>
        <QuantityInput label={`${evalLabel}${unitLabel}`} unit={unitWords} chars={8} min="0" max={tMax || undefined}
                       value={evalT} onChange={onEvalT} />
      </Field>}
      {ageNow && !anyTime && (
        <Field label="Age now">
          <QuantityInput label={`Age now${unitLabel}`} unit={unitWords} chars={8} min="0" placeholder="0"
                         value={ageNow.value} onChange={ageNow.onChange} />
        </Field>
      )}
      {!anyTime && <PercentField label="Design life at reliability" title="The design life: how long system reliability stays at or above this"
        value={targetPct} onChange={onTargetPct} check={targetCheck} placeholder="90" />}
      <BandControls value={band} onChange={onBand} />
      {!anyTime && chartTo}
      <AsOfToggle checked={asOf} onChange={onAsOf} />
      {!asOf && action}
    </div>
  );
}

// The action comes after the settings it uses: settings, then Calculate,
// then the answer. Beside it: why it can't be pressed, Cancel for a simulation computing in the
// request, and a queued job's status.
export function CalculateAction({ result, stale, dirty, blocked, countedOnly, off, checking, phase, busy, job, onCalculate, onCancel }) {
  return (
    <div className="rbd-calc-actions">
      <button
        data-wt="rbd-calculate"
        // The next step until there's a current result; then the results'
        // own action (a simulation, say) is the primary one.
        className={result && !stale && !dirty ? "secondary" : ""}
        onClick={onCalculate}
        disabled={off}
        title={blocked || countedOnly ? undefined : "Check the diagram and calculate"}
      >
        {checking
          ? "Checking…"
          : phase === "calculating"
          ? "Calculating…"
          : result && (stale || dirty)
          ? "Calculate again"
          : "Calculate"}
      </button>
      <Reason>
        {blocked ? "Fix the diagram's problems first (below)"
          : countedOnly ? `Some blocks count ${countedOnly}, which only the phased mission below counts: its answer is this diagram's.`
          : null}
      </Reason>
      {phase === "calculating" && busy === "simulate" && !job && (
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
      )}
      {dirty && (
        <span className="text-muted">Calculate again to apply your changes.</span>
      )}
      {job && (
        <span className="rbd-job-status text-muted sm" role="status" aria-live="polite">
          {jobStatusText(job)}
        </span>
      )}
    </div>
  );
}

// The horizon of a repairable diagram (#311): the presets, the long run (Auto in the Reliability
// view: no long run there) or Custom with one number. The values are the calculator's state;
// ``answerAtHorizon`` also reads the answer at a horizon picked in the Reliability view.
export function WindowControl({ asOf, relView, windowPreset, hpu, unitLabel, unitWords, autoWindow, tMax, tMaxAuto,
                                setCustomWindow, setTMax, setTMaxAuto, answerAtHorizon }) {
  // On a phone the hours go in the title: with them the five options broke in the middle of "Custom".
  const phone = usePhone();
  return (
    <>
      <SegmentedControl
        label={asOf ? "Out to (from now)" : "Out to (the horizon)"}
        showLabel
        value={windowPreset}
        onChange={(v) => {
          if (v === "custom") {
            setCustomWindow(true);
            return;
          }
          setCustomWindow(false);
          const p = WINDOW_PRESETS.find((w) => w.id === v);
          const value = p ? String(roundSig(p.hours / hpu, 6)) : "";
          setTMax(value);
          setTMaxAuto(!p);
          if (p) answerAtHorizon(value);
        }}
        options={[
          ...(hpu ? WINDOW_PRESETS.map((w) => {
            const chip = presetChip(w, hpu, unitWords);
            return { value: w.id, label: phone ? w.short : chip, title: phone ? chip : undefined };
          }) : []),
          relView
            ? { value: "long", label: "Auto", title: "An automatic horizon, sized to the system" }
            : { value: "long", label: "Long run", title: "The long-run (steady-state) availability; figures over time use an automatic horizon" },
          { value: "custom", label: "Custom", title: "A horizon of your own length" },
        ]}
      />
      {windowPreset === "custom" && (
        <QuantityInput
          chars={10}
          min="0"
          label={`Horizon${unitLabel}`} unit={unitWords}
          placeholder={autoWindow ? `auto (${autoWindow})` : "length"}
          value={tMax === "" || tMaxAuto ? "" : tMax}
          onChange={(v) => {
            setTMax(v);
            setTMaxAuto(v === "");
            answerAtHorizon(v);
          }}
        />
      )}
    </>
  );
}
