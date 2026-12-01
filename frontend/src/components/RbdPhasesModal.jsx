import { useEffect, useMemo, useState } from "react";
import Modal from "./Modal.jsx";
import { getPhaseCovariates } from "../api.js";
import { cleanPhases, oneShotBlocks, phaseBlocks, twoClockBlocks, usageUnits, voteNodes } from "../rbdMission.js";
import { clockWords, rateLabel, rateText } from "../twoClocks.js";
import { BLOCK_STATES, STATE_SHORT, blockState, covValueText, isSchedule, withBlockState } from "../explorerMissions.js";
import PhaseCovValue from "./PhaseCovValue.jsx";
import "./RbdMission.css";
import { Select } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// The phased-mission editor (#160), from the builder's ⋯ menu: the mission's
// phases in order, each with a name and a duration, and — folded under each
// phase — each block's state in it (working, standby, guaranteed working, not
// needed), its covariate values (one per covariate the diagram's life models
// leave open: the same list, and the same stored values, as the Explorer's
// mission tree) and any vote node that needs a different number of its inputs
// in it. Stored as graph.phases (a mission's own RBD: that mission's phases);
// Save with no phases clears it.
//
//   initial   the diagram's phases (or none)
//   nodes, edges, unit   the live diagram, for the block and vote lists
//   onSubmit(phases | null), onClose

let rowKey = 0;
const newRow = (i) => ({ key: ++rowKey, name: `Phase ${i + 1}`, duration: "", not_needed: [], standby: [], guaranteed: [], dormancy: {}, votes: {}, values: {}, demands: {}, usage: {}, usage_rates: {} });
const fromStored = (p) => ({
  key: ++rowKey,
  name: p.name || "",
  duration: p.duration ?? "",
  not_needed: [...(p.not_needed || [])],
  votes: { ...(p.votes || {}) },
  // The same settings the Explorer's mission tree edits: each block's state, the covariate values.
  values: { ...(p.values || {}) },
  block_values: p.block_values || null,
  standby: [...(p.standby || [])],
  guaranteed: [...(p.guaranteed || [])],
  dormancy: { ...(p.dormancy || {}) },
  start_probability: { ...(p.start_probability || {}) },
  models: p.models || null,
  demands: { ...(p.demands || {}) },
  usage: { ...(p.usage || {}) },
  usage_rates: { ...(p.usage_rates || {}) },
});

export default function RbdPhasesModal({ initial, nodes, edges, unit, conditions = [], onClose, onSubmit }) {
  const [rows, setRows] = useState(() => (initial?.length ? initial.map(fromStored) : [newRow(0)]));
  const [tried, setTried] = useState(false);
  const blocks = useMemo(() => phaseBlocks(nodes), [nodes]);
  const votes = useMemo(() => voteNodes(nodes, edges), [nodes, edges]);
  const labelOf = useMemo(() => new Map(blocks.map((b) => [b.id, b.label])), [blocks]);
  // One-shot blocks: how many times each is called on in a phase (blank: its own count, in the
  // first phase that needs it).
  const shots = useMemo(() => blocks.filter((b) => oneShotBlocks(nodes).has(b.id)), [blocks, nodes]);
  // The measures besides time the blocks are counted in (landings, starts): each phase can count them.
  const measures = useMemo(() => usageUnits(nodes), [nodes]);
  // Blocks on a life on two clocks: each phase can set their starts (or landings) per hour.
  const twoClocks = useMemo(() => twoClockBlocks(nodes), [nodes]);
  const { phases, errors } = cleanPhases(rows, nodes);
  const u = unit ? ` (${unit})` : "";
  // The covariates a phase can set: worked out from the diagram's life models by the server (one
  // list for the builder and the Explorer's tree).
  const [covs, setCovs] = useState([]);
  useEffect(() => {
    let live = true;
    getPhaseCovariates({ nodes, edges, unit, conditions }).then((d) => live && setCovs(d.rows || []), () => {});
    return () => { live = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const setValue = (row, name, v) => {
    const values = { ...(row.values || {}) };
    if (v == null || (typeof v !== "object" && String(v).trim() === "")) delete values[name];
    else values[name] = v;
    update(row.key, { values });
  };

  const update = (key, patch) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const move = (i, dir) =>
    setRows((rs) => {
      const j = i + dir;
      if (j < 0 || j >= rs.length) return rs;
      const out = [...rs];
      [out[i], out[j]] = [out[j], out[i]];
      return out;
    });

  const submit = () => {
    setTried(true);
    if (errors.length) return;
    onSubmit(phases.length ? phases : null);
  };

  const footer = (
    <>
      {initial?.length ? (
        <button type="button" className="secondary danger sm" onClick={() => onSubmit(null)}>
          Remove the phases
        </button>
      ) : (
        <span />
      )}
      <div className="row m-0">
        <button className="secondary" onClick={onClose}>Cancel</button>
        <button onClick={submit} disabled={tried && errors.length > 0}>Save phases</button>
      </div>
    </>
  );

  return (
    <Modal title="Phased mission" onClose={onClose} footer={footer} className="rbd-phases-modal">
      <p className="muted-line mt-0">
        The mission runs through its phases in order. A block that fails in one phase stays failed for
        the rest of the mission, even through phases that don't need it.
      </p>
      {measures.length > 0 && (
        <p className="muted-line">
          Blocks with a life in {measures.join(" or ").toLowerCase()} wear by what each phase counts (none where it
          counts none); the others by its duration. A phase of {measures[0].toLowerCase()} only can last no time.
        </p>
      )}
      <ol className="rbd-phase-list">
        {rows.map((row, i) => {
          const skipped = row.not_needed.filter((id) => labelOf.has(id));
          const standing = (row.standby || []).filter((id) => labelOf.has(id));
          const sure = (row.guaranteed || []).filter((id) => labelOf.has(id));
          const held = [...standing, ...sure];
          const named = (ids) => (ids.length === 1 ? labelOf.get(ids[0]) : `${ids.length} blocks`);
          const changed = votes.filter((v) => String(row.votes[v.id] ?? "").trim() !== "");
          const counted = shots.filter((b) => String(row.demands?.[b.id] ?? "").trim() !== "");
          const setCount = covs.filter((c) => String(row.values?.[c.name] ?? "").trim() !== "").length;
          const summary = [
            skipped.length
              ? `Doesn't need ${skipped.length === 1 ? labelOf.get(skipped[0]) : `${skipped.length} blocks`}`
              : held.length ? "Every block in use" : "Every block in use, wired as in the RBD",
            ...(standing.length ? [`${named(standing)} on standby`] : []),
            ...(sure.length ? [`${named(sure)} guaranteed working`] : []),
            ...changed.map((v) => `${v.label}: ${row.votes[v.id]} of ${v.inputs}`),
            ...counted.map((b) => `${b.label} called on ${row.demands[b.id]}×`),
            ...(covs.length ? [`${setCount} of ${covs.length} covariate${covs.length === 1 ? "" : "s"} set`] : []),
          ].join(" · ");
          return (
            <li key={row.key} className="rbd-phase">
              <div className="rbd-phase-head">
                <span className="rbd-phase-n" aria-hidden="true">{i + 1}</span>
                <label className="rbd-phase-name">
                  <span>Name</span>
                  <input value={row.name} placeholder="Name" maxLength={80}
                         onChange={(e) => update(row.key, { name: e.target.value })} />
                </label>
                <label className="rbd-phase-duration">
                  <span>Duration{u}</span>
                  <input type="number" inputMode="decimal" min="0" step="any" value={row.duration} placeholder="—"
                         onChange={(e) => update(row.key, { duration: e.target.value })} />
                </label>
                {measures.map((m) => (
                  <label key={m} className="rbd-phase-duration">
                    <span>{m}</span>
                    <input type="number" inputMode="decimal" min="0" step="any" value={row.usage?.[m] ?? ""} placeholder="0"
                           aria-label={`${m} in ${row.name || `phase ${i + 1}`}`}
                           onChange={(e) => update(row.key, { usage: { ...(row.usage || {}), [m]: e.target.value } })} />
                  </label>
                ))}
                <div className="rbd-phase-tools">
                  <button type="button" className="ghost sm" onClick={() => move(i, -1)} disabled={i === 0}
                          aria-label={`Move phase ${i + 1} earlier`} title="Earlier">↑</button>
                  <button type="button" className="ghost sm" onClick={() => move(i, 1)} disabled={i === rows.length - 1}
                          aria-label={`Move phase ${i + 1} later`} title="Later">↓</button>
                  <button type="button" className="ghost sm" onClick={() => setRows((rs) => rs.filter((r) => r.key !== row.key))}
                          disabled={rows.length === 1} aria-label={`Remove phase ${i + 1}`} title="Remove">×</button>
                </div>
              </div>
              {(blocks.length > 0 || votes.length > 0 || covs.length > 0 || shots.length > 0 || twoClocks.length > 0) && (
                <details className="rbd-phase-needs">
                  <summary>{summary}</summary>
                  {blocks.length > 0 && (
                    <div className="rbd-phase-blocks">
                      <span className="rbd-phase-k">Each block in this phase</span>
                      <div className="rbd-phase-states">
                        {blocks.map((b) => {
                          const state = blockState(row, b.id);
                          const where = `${b.label} in ${row.name || `phase ${i + 1}`}`;
                          // A standby block: the chance it starts when called on, and how fast it ages idle
                          // (its dormancy), as the Explorer's mission sets them (#990). Kept as fractions.
                          const asPct = (f, fallback) => (f == null || f === "" ? fallback : String(Math.round(Number(f) * 10000) / 100));
                          const setPct = (key, text) => {
                            const all = { ...(row[key] || {}) };
                            const x = Number(text);
                            if (String(text).trim() === "" || !Number.isFinite(x)) delete all[b.id];
                            else all[b.id] = Math.min(Math.max(x, 0), 100) / 100;
                            update(row.key, { [key]: all });
                          };
                          return (
                            <div key={b.id} className={`rbd-phase-state rbd-phase-block is-${state}`}>
                              <label className="rbd-phase-state-row">
                                <span title={b.label}>{b.label}</span>
                                <Select value={state} aria-label={where}
                                        title={BLOCK_STATES.find((x) => x.id === state)?.title}
                                        onChange={(e) => update(row.key, withBlockState(row, b.id, e.target.value))}>
                                  {BLOCK_STATES.map((x) => <option key={x.id} value={x.id}>{STATE_SHORT[x.id]}</option>)}
                                </Select>
                              </label>
                              {state === "standby" && (
                                <div className="rbd-phase-standby">
                                  <QuantityInput label={`${where}: chance it starts`} suffix="% starts" chars={4} min="0" max="100"
                                                 placeholder="100" value={asPct(row.start_probability?.[b.id], "")}
                                                 title="The chance it starts when called on (blank: it always starts)"
                                                 onChange={(x) => setPct("start_probability", x)} />
                                  <QuantityInput label={`${where}: dormancy`} suffix="% ageing idle" chars={4} min="0" max="100"
                                                 placeholder="0" value={asPct(row.dormancy?.[b.id], "")}
                                                 title="How fast it ages while idle, as a share of running: 0 cold standby, 100 hot"
                                                 onChange={(x) => setPct("dormancy", x)} />
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {covs.length > 0 && (
                    <div className="rbd-phase-blocks">
                      <span className="rbd-phase-k">Covariate values in this phase</span>
                      <div className="rbd-phase-states">
                        {covs.map((c) => {
                          const choice = c.kind === "choice" && (c.choices || []).length;
                          const v = row.values?.[c.name] ?? "";
                          const fallback = c.diagram != null && c.diagram !== "" ? c.diagram : c.blocks?.[0]?.default;
                          return (
                            <div key={c.name} className="rbd-phase-state rbd-phase-cov" title={`Feeds ${(c.blocks || []).map((b) => b.label).join(", ")}`}>
                              <span title={`${c.name}${c.unit ? ` (${c.unit})` : ""}`}>{c.name}{c.unit ? ` (${c.unit})` : ""}</span>
                              <PhaseCovValue cov={c} value={v} onChange={(x) => setValue(row, c.name, x)} unit={unit} duration={row.duration}
                                             constant={choice ? (
                                <Select aria-label={`${c.name}${c.unit ? ` (${c.unit})` : ""}`} value={isSchedule(v) ? "" : v} onChange={(e) => setValue(row, c.name, e.target.value)}>
                                  <option value="">Not set</option>
                                  {c.choices.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
                                </Select>
                              ) : (
                                <input type="number" inputMode="decimal" step="any" aria-label={`${c.name}${c.unit ? ` (${c.unit})` : ""}`} value={isSchedule(v) ? "" : v}
                                       placeholder={fallback != null ? covValueText(fallback, "") : "needs a value"}
                                       onChange={(e) => setValue(row, c.name, e.target.value === "" ? "" : Number(e.target.value))} />
                              )} />
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {shots.length > 0 && (
                    <div className="rbd-phase-blocks">
                      <span className="rbd-phase-k">One-shot blocks: times called on in this phase</span>
                      <div className="rbd-phase-states">
                        {shots.map((b) => (
                          <label key={b.id} className="rbd-phase-state">
                            <span title={b.label}>{b.label}</span>
                            <input type="number" inputMode="numeric" min="0" step="1" value={row.demands?.[b.id] ?? ""}
                                   placeholder="its own" aria-label={`${b.label}: times called on in ${row.name || `phase ${i + 1}`}`}
                                   onChange={(e) => update(row.key, { demands: { ...(row.demands || {}), [b.id]: e.target.value } })} />
                          </label>
                        ))}
                      </div>
                      <small className="muted">Blank in every phase: called on its own number of times in the first phase that needs it.</small>
                    </div>
                  )}
                  {twoClocks.length > 0 && (
                    <div className="rbd-phase-blocks">
                      <span className="rbd-phase-k">Two-clock blocks: their rate in this phase</span>
                      <div className="rbd-phase-states">
                        {twoClocks.map((b) => {
                          const w = clockWords(b.model.clocks, b.model.unit, b.model.second_unit);
                          return (
                            <label key={b.id} className="rbd-phase-state">
                              <span title={`${b.label}: ${rateLabel(w).toLowerCase()}`}>{b.label} ({w.rate_unit})</span>
                              <input type="number" inputMode="decimal" min="0" step="any" value={row.usage_rates?.[b.id] ?? ""}
                                     placeholder={rateText(b.model.usage_rate) || "its own"}
                                     aria-label={`${b.label}: ${w.rate_unit} in ${row.name || `phase ${i + 1}`}`}
                                     onChange={(e) => update(row.key, { usage_rates: { ...(row.usage_rates || {}), [b.id]: e.target.value } })} />
                            </label>
                          );
                        })}
                      </div>
                      <small className="muted">Blank: the block's own rate. The wear of each phase's starts is carried into the next.</small>
                    </div>
                  )}
                  {votes.map((v) => (
                    <label key={v.id} className="rbd-phase-vote">
                      <span>{v.label}: working inputs needed</span>
                      <input type="number" inputMode="numeric" min="1" max={v.inputs || undefined} step="1" value={row.votes[v.id] ?? ""}
                             placeholder={String(v.n)}
                             onChange={(e) => update(row.key, { votes: { ...row.votes, [v.id]: e.target.value } })} />
                      <small>of {v.inputs}</small>
                    </label>
                  ))}
                </details>
              )}
            </li>
          );
        })}
      </ol>
      <button type="button" className="secondary sm" onClick={() => setRows((rs) => [...rs, newRow(rs.length)])}
              disabled={rows.length >= 50}>
        Add phase
      </button>
      {tried && errors.length > 0 && (
        <ul className="rbd-costs-errors">
          {errors.map((e) => <li key={e}>{e}</li>)}
        </ul>
      )}
    </Modal>
  );
}
