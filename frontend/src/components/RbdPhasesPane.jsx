import { useEffect, useMemo, useRef, useState } from "react";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import Fold from "./ui/Fold.jsx";
import { getPhaseCovariates } from "../api.js";
import { cleanPhases, oneShotBlocks, phaseBlocks, phasesCcfNote, twoClockBlocks, usageUnits, voteNodes } from "../rbdMission.js";
import { clockWords } from "../twoClocks.js";
import { BLOCK_STATES, STATE_SHORT, blockState, covValueText, isSchedule, withBlockState } from "../explorerMissions.js";
import PhaseCovValue from "./PhaseCovValue.jsx";
import "./RbdMission.css";
import { Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";

// The phased-mission editor (#160), from the builder's ⋯ menu (and the Calculator's Edit phases): a
// pane beside the canvas, the diagram kept in view while each phase's blocks are picked (Derryn,
// 3 Dec 2026: table pane, not modals). On a phone it takes the screen, with ‹ Back. The mission's
// phases in order, each with a name and a duration, and — folded under each phase — each block's
// state in it (working, standby, guaranteed working, not needed), its covariate values (one per
// covariate the diagram's life models leave open: the same list, and the same stored values, as
// the Explorer's mission tree) and any vote node that needs a different number of its inputs in
// it. Stored as graph.phases (a mission's own RBD: that mission's phases); Save with no phases
// clears it. The diagram stays editable while it's open: the block and vote lists follow it.
//
//   initial   the diagram's phases (or none)
//   nodes, edges, unit   the live diagram, for the block and vote lists
//   ccfGroups the common-cause groups, which a mission can't take in
//   name      the diagram's name, for the heading      phone   a phone: the pane is a sheet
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

export default function RbdPhasesPane({ initial, nodes, edges, unit, conditions = [], ccfGroups = [], name = "", phone = false, onClose, onSubmit }) {
  const [rows, setRowsRaw] = useState(() => (initial?.length ? initial.map(fromStored) : [newRow(0)]));
  // Any change to the phases: closing then asks first, so the edits aren't lost by a stray × or Esc.
  const [touched, setTouched] = useState(false);
  const setRows = (fn) => { setTouched(true); setRowsRaw(fn); };
  const [tried, setTried] = useState(false);
  const confirm = useConfirm();
  const headingRef = useRef(null);
  // Focus goes to the heading when it opens.
  useEffect(() => { headingRef.current?.focus({ preventScroll: true }); }, []);
  const blocks = useMemo(() => phaseBlocks(nodes), [nodes]);
  const votes = useMemo(() => voteNodes(nodes, edges), [nodes, edges]);
  const labelOf = useMemo(() => new Map(blocks.map((b) => [b.id, b.label])), [blocks]);
  // One-shot blocks: how many times each is called on in a phase (blank: its own count, in the
  // first phase that needs it).
  const shots = useMemo(() => blocks.filter((b) => oneShotBlocks(nodes).has(b.id)), [blocks, nodes]);
  // The measures besides time the blocks are counted in (landings, starts): each phase can count them.
  const measures = useMemo(() => usageUnits(nodes), [nodes]);
  // Blocks on a life on two clocks (hours and starts): each phase counts their starts in its box for
  // that measure, like landings (usage counts are phase behaviour); their own rate only fills in a
  // phase that counts none.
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

  // Taking the phases off asks first, naming what goes with them.
  const removeAll = async () => {
    const n = initial?.length || 0;
    const ok = await confirm({
      title: "Remove the phases?",
      body: "The diagram goes back to one mission with no phases. Save the diagram to keep the change.",
      lines: [`${n} phase${n === 1 ? "" : "s"}, with each one's block states, covariate values and vote settings`],
      confirmLabel: "Remove the phases",
    });
    if (ok) onSubmit(null);
  };
  const blocked = tried && errors.length > 0;

  // Cancel, ×, ‹ Back and Esc: with changes made, ask before they go.
  const close = async () => {
    if (touched) {
      const ok = await confirm({
        title: "Discard your changes to the phases?",
        body: "The phases go back to how they were when you opened them.",
        confirmLabel: "Discard changes",
        cancelLabel: "Keep editing",
      });
      if (!ok) return;
    }
    onClose();
  };
  const ccfNote = phasesCcfNote(ccfGroups);
  const title = `Phased mission${name ? ` · ${name}` : ""}`;

  return (
    <Panel mode={phone ? "sheet" : "side"} className="rbd-phases-pane" legacyClass="" ariaLabel="Phased mission"
           title={title} titleTip={title} headingRef={headingRef} onClose={close} closeLabel="Close the phased mission"
           bodyClassName="rbd-phases-body"
           footer={(
             <Panel.Footer status={blocked ? "Fix the phases listed above to save them." : null}
                           danger={initial?.length ? { label: "Remove the phases", onClick: removeAll } : null}>
               <Button variant="secondary" onClick={close}>Cancel</Button>
               <Button onClick={submit} disabled={blocked}>Save phases</Button>
             </Panel.Footer>
           )}>
      {ccfNote && <Callout tone="warning">{ccfNote}</Callout>}
      <p className="text-muted m-0">
        The mission runs through its phases in order. A block that fails in one phase stays failed for
        the rest of the mission, even through phases that don't need it.
      </p>
      {measures.length > 0 && (
        <p className="text-muted m-0">
          Blocks with a life in {measures.join(" or ").toLowerCase()} wear by what each phase counts (none where it
          counts none); the others by its duration. A phase of {measures[0].toLowerCase()} only can last no time.
          {twoClocks.length > 0 && ` ${twoClocks.map((b) => b.label).join(", ")} ${twoClocks.length === 1 ? "wears" : "wear"} by each phase's duration plus its ${clockWords(twoClocks[0].model.clocks, twoClocks[0].model.unit, twoClocks[0].model.second_unit).second_word}; a block's own rate only fills in a phase that counts none.`}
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
                <span className="rbd-phase-n text-muted sm" aria-hidden="true">{i + 1}</span>
                <Field label="Name" size="compact" className="rbd-phase-name">
                  <TextInput value={row.name} placeholder="Name" maxLength={80}
                             onChange={(e) => update(row.key, { name: e.target.value })} />
                </Field>
                <Field label="Duration" size="compact">
                  <QuantityInput label={`Duration${u}`} unit={unit || null} min="0" chars={7} value={row.duration} placeholder="—"
                                 onChange={(text) => update(row.key, { duration: text })} />
                </Field>
                {measures.map((m) => (
                  <Field key={m} label={m} size="compact">
                    <TextInput type="number" inputMode="decimal" min="0" step="any" value={row.usage?.[m] ?? ""} placeholder="0"
                               className="rbd-phase-usage" aria-label={`${m} in ${row.name || `phase ${i + 1}`}`}
                               onChange={(e) => update(row.key, { usage: { ...(row.usage || {}), [m]: e.target.value } })} />
                  </Field>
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
              {(blocks.length > 0 || votes.length > 0 || covs.length > 0 || shots.length > 0) && (
                <Fold className="rbd-phase-needs" title="In this phase" summary={summary}>
                  {blocks.length > 0 && (
                    <div className="rbd-phase-blocks stack gap-1-5">
                      <span className="text-muted xs">Each block in this phase</span>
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
                                <div className="rbd-phase-standby cluster items-stretch justify-end">
                                  {/* The Explorer mission's own words (MissionSide, MissionBlockGrid): one name per control. */}
                                  <Field label="Chance it starts" size="compact">
                                    <QuantityInput label={`${where}: chance it starts`} suffix="%" chars={4} min="0" max="100"
                                                   placeholder="100" value={asPct(row.start_probability?.[b.id], "")}
                                                   title="The chance it starts when called on (blank: it always starts)"
                                                   onChange={(x) => setPct("start_probability", x)} />
                                  </Field>
                                  <Field label="Ages while idle" size="compact">
                                    <QuantityInput label={`${where}: ages while idle`} suffix="%" chars={4} min="0" max="100"
                                                   placeholder="0" value={asPct(row.dormancy?.[b.id], "")}
                                                   title="How fast it ages while idle, as a share of running: 0 cold standby, 100 hot"
                                                   onChange={(x) => setPct("dormancy", x)} />
                                  </Field>
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {covs.length > 0 && (
                    <div className="rbd-phase-blocks stack gap-1-5">
                      <span className="text-muted xs">Covariate values in this phase</span>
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
                                <TextInput size="compact" type="number" inputMode="decimal" step="any" aria-label={`${c.name}${c.unit ? ` (${c.unit})` : ""}`} value={isSchedule(v) ? "" : v}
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
                    <div className="rbd-phase-blocks stack gap-1-5">
                      <span className="text-muted xs">One-shot blocks: times called on in this phase</span>
                      <div className="rbd-phase-states">
                        {shots.map((b) => (
                          <label key={b.id} className="rbd-phase-state">
                            <span title={b.label}>{b.label}</span>
                            <TextInput size="compact" type="number" inputMode="numeric" min="0" step="1" value={row.demands?.[b.id] ?? ""}
                                       placeholder="its own" aria-label={`${b.label}: times called on in ${row.name || `phase ${i + 1}`}`}
                                       onChange={(e) => update(row.key, { demands: { ...(row.demands || {}), [b.id]: e.target.value } })} />
                          </label>
                        ))}
                      </div>
                      <small className="text-muted xs">Blank in every phase: called on its own number of times in the first phase that needs it.</small>
                    </div>
                  )}
                  {votes.map((v) => (
                    <Field key={v.id} label={`${v.label}: working inputs needed`} size="compact" className="rbd-phase-vote">
                      <QuantityInput inputMode="numeric" min="1" max={v.inputs || undefined} step="1" chars={3} unit={`of ${v.inputs}`}
                                     value={row.votes[v.id] ?? ""} placeholder={String(v.n)}
                                     onChange={(text) => update(row.key, { votes: { ...row.votes, [v.id]: text } })} />
                    </Field>
                  ))}
                </Fold>
              )}
            </li>
          );
        })}
      </ol>
      <button type="button" className="secondary sm rbd-phase-add" onClick={() => setRows((rs) => [...rs, newRow(rs.length)])}
              disabled={rows.length >= 50}>
        Add phase
      </button>
      {tried && errors.length > 0 && (
        <InlineError as="ul">
          {errors.map((e) => <li key={e}>{e}</li>)}
        </InlineError>
      )}
    </Panel>
  );
}
