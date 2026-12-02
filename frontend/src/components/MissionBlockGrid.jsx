import { useState } from "react";
import Chip from "./ui/Chip.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { BLOCK_STATES, STATE_SHORT, blockState, startPctOf, withBlockState, withStartChance } from "../explorerMissions.js";
import { Select } from "./ui/Controls.jsx";

// Each block's state in each phase of a mission (MissionPane.jsx): a grid with a row per block of
// the mission's RBD and a column per phase, each cell Working (the default), Standby, Guaranteed
// working or Not needed, changed in place (a warm standby's dormancy is set on its rule in the tree).
// A Standby cell has "Chance it starts" beside it (100% unless set), so the start chance the result
// counts is never a hidden default. Wide missions scroll inside the grid's own box, never the page.
//
// A block with no model (a placeholder stands in) says so beside its name.
//
//   blocks: [{id, label, placeholder}]   phases: the pane's editable phases ({key, name, standby, not_needed})
//   readOnly                onChange(phaseKey, {standby, not_needed})
//   title                   the heading (a phase's own details: "What runs in this phase")


export default function MissionBlockGrid({ blocks = [], phases = [], readOnly = false, onChange, title = "Blocks in each phase" }) {
  if (!blocks.length) return null;
  return (
    <section className="mission-grid" aria-labelledby="mission-grid-h">
      <h3 className="mission-k" id="mission-grid-h">{title}</h3>
      {phases.length === 0 ? (
        <p className="text-muted sm wrap-anywhere m-0">Add a phase to set which blocks run, stand by, are guaranteed or aren't needed in it.</p>
      ) : (
        <div className="maint-scroll mission-grid-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Block</th>
                {phases.map((p, i) => (
                  <th key={p.key} scope="col" title={p.name || `Phase ${i + 1}`}>
                    <span className="mission-grid-n">{i + 1}</span> {p.name || <span className="rw-blank">no name</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {blocks.map((b) => (
                <tr key={b.id}>
                  <th scope="row">
                    {b.label}
                    {b.placeholder && <> <Chip tone="warning" title="No life model: the mission has no answer while a phase needs this block">No model</Chip></>}
                  </th>
                  {phases.map((p, i) => {
                    const state = blockState(p, b.id);
                    return (
                      <td key={p.key} className={`is-${state}`}>
                        <Select value={state} disabled={readOnly}
                                aria-label={`${b.label} in ${p.name || `phase ${i + 1}`}`}
                                title={BLOCK_STATES.find((s) => s.id === state)?.title}
                                onChange={(e) => onChange?.(p.key, withBlockState(p, b.id, e.target.value))}>
                          {BLOCK_STATES.map((s) => <option key={s.id} value={s.id}>{STATE_SHORT[s.id]}</option>)}
                        </Select>
                        {state === "standby" && (
                          <StartChance key={`${p.key}:${b.id}`} phase={p} id={b.id} disabled={readOnly}
                                       label={`Chance ${b.label} starts in ${p.name || `phase ${i + 1}`} (%)`}
                                       onChange={(patch) => onChange?.(p.key, patch)} />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <dl className="mission-grid-key text-muted xs">
        {BLOCK_STATES.map((s) => (
          <div key={s.id}><dt>{s.label}</dt><dd>{s.title}.</dd></div>
        ))}
      </dl>
    </section>
  );
}

// A standby cell's "Chance it starts": the percentage as typed, saved into the phase while it's
// 0–100 (blank is 100%: a perfect start).
function StartChance({ phase, id, label, disabled, onChange }) {
  const [text, setText] = useState(() => startPctOf(phase, id));
  const bad = withStartChance(phase, id, text) == null;
  return (
    <div className="mission-grid-start" title="How often it starts when called on. One that fails to start has failed for the rest of the mission.">
      <span className="text-muted xs" aria-hidden="true">Chance it starts</span>
      <QuantityInput label={label} suffix="%" chars={4} min="0" max="100" value={text} disabled={disabled} invalid={bad}
                     onChange={(t) => {
                       setText(t);
                       const patch = withStartChance(phase, id, t);
                       if (patch) onChange(patch);
                     }} />
    </div>
  );
}
