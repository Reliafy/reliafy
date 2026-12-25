import { useEffect, useRef, useState } from "react";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Field from "./ui/Field.jsx";
import Section from "./ui/Section.jsx";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import { PanelField } from "./PanelField.jsx";
import { Field as FormField } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import {
  AP_LABEL, AP_TONE, CLASS_LABEL, RATE_FROM_LABEL, SCORES, SCORE_ENDS, SOURCE_LABEL, STATUS_LABEL, apOf, bandOf, bandWords, cmOf, cmWords, fmt3, rateOf, rateWords, rpnOf,
} from "../fmea.js";
import "./FmeaPanels.css";
import { explorerCmms } from "../explorerTabs.js";
import { Select } from "./ui/Controls.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Legend from "./ui/Legend.jsx";

// The FME(C)A's parts of the Explorer's details panel (RcmWorksheet.jsx
// Details draws them on a failure mode; AssetExplorer draws the position's):
// the FME(C)A group (cause, the three effects, detection method, S, O and D
// with the RPN and action priority previewed as they're typed, the
// recommended action with its owner, due date and status); the Criticality
// group (λ, its unit and source, α, β, t, Cm and the severity class); a
// position's panel with its criticality matrix, Cr and the modes ranked by
// Cm; and the dialog that puts a function's direct failure modes under one of
// its functional failures. Every field is kept as you go (PanelField).

const SCORE_LABEL = { severity: "Severity (S)", occurrence: "Occurrence (O)", detection: "Detection (D)" };
const SCORE_RANGE = { min: 1, max: 10, integer: true };

// A scale's ten hints from the server (opts.scales), one per line, as the
// field's tooltip; the ends of the scale under it.
const hintsOf = (opts, scale) => {
  const lines = opts?.scales?.[scale];
  return Array.isArray(lines) && lines.length ? lines.map((t, i) => `${i + 1}: ${t}`).join("\n") : null;
};

//   r          the failure mode's row; opts the action priority table (fmea.js readFmeaOptions)
//   saved      {col: n} the "✓ Saved" counters (the panel's); onCommit(col, raw) keeps a field
//   consequence the Consequence field (on the FME(C)A tab the end effect's partner), or null
export function FmeaGroup({ r, opts, readOnly, saved = {}, onCommit, consequence = null }) {
  const m = r.ref;
  // The scores as typed, for the live RPN and action priority; back to the
  // saved ones when the row changes or a save comes back.
  const fromRef = () => Object.fromEntries(SCORES.map((k) => [k, m[k] ?? ""]));
  const [drafts, setDrafts] = useState(fromRef);
  useEffect(() => setDrafts(fromRef()), [r.key, m.severity, m.occurrence, m.detection]); // eslint-disable-line react-hooks/exhaustive-deps
  const rpn = rpnOf(drafts.severity, drafts.occurrence, drafts.detection);
  const typed = SCORES.some((k) => String(drafts[k]) !== String(m[k] ?? ""));
  // The table from the server when it's here; else the server's own answer
  // for the saved scores (none while a different score is being typed).
  const ap = opts?.table ? apOf(opts, drafts.severity, drafts.occurrence, drafts.detection) : typed ? null : m.ap || null;
  const bands = rpn != null && opts?.bands
    ? SCORES.map((k) => bandWords(k, bandOf(opts, k, drafts[k]))).filter(Boolean).join(", ") : "";
  const text = (label, col, { area = false, help = null } = {}) => (
    <PanelField key={`${r.key}:${col}`} label={label} value={m[col] ?? ""} area={area} help={help} readOnly={readOnly} optional
                saved={saved[col]} onCommit={(raw) => onCommit(col, raw)} />
  );
  return (
    <Section title="FME(C)A" label="FME(C)A" className="rw-fmea">
      <div className="rw-fields">
        {/* The scores first: they rank the row, and on a phone they were under five boxes of words. */}
        <div className="fm-scores">
          {SCORES.map((k) => (
            <PanelField key={`${r.key}:${k}`} label={SCORE_LABEL[k]} type="number" range={SCORE_RANGE} value={m[k] ?? ""} readOnly={readOnly}
                        help={SCORE_ENDS[k]} title={hintsOf(opts, k)} saved={saved[k]}
                        onDraft={(v) => setDrafts((d) => ({ ...d, [k]: v }))} onCommit={(raw) => onCommit(k, raw)} />
          ))}
        </div>
        {/* The two answers from the three scores, as typed: said in words as well as the chip's tone. */}
        <p className="fm-preview" role="status" aria-live="polite">
          <span>RPN <b>{rpn ?? "—"}</b></span>
          <span>Action priority {ap ? <Chip tone={AP_TONE[ap]} className="rw-ap">{AP_LABEL[ap]}</Chip> : <b>—</b>}</span>
          {bands && <span className="rw-fhelp text-muted xs">Looked up at {bands}</span>}
          {rpn == null && <span className="rw-fhelp text-muted xs">Score all three to get them.</span>}
        </p>
        {text("Cause", "cause", { area: true })}
        {text("Local effect", "effect_local", { area: true })}
        {text("Next higher effect", "effect_next", { area: true })}
        {text("End effect", "effects", { area: true, help: explorerCmms() ? "The RCM tab's Failure effects: the same field" : "What happens to the whole system or mission" })}
        {consequence}
        {text("Detection method", "detection_method", { area: true, help: "The current controls: how the failure or its cause would be noticed first" })}
        {text("Recommended action", "action", { area: true })}
        {text("Owner", "action_owner")}
        <PanelField key={`${r.key}:action_due`} label="Due" type="date" value={m.action_due ?? ""} readOnly={readOnly} optional
                    saved={saved.action_due} onCommit={(raw) => onCommit("action_due", raw)} />
        <Field label="Status" saved={saved.action_status} optional>
          {readOnly ? <span className="rw-fval">{STATUS_LABEL[m.action_status] || "—"}</span> : (
            <ChoiceChips label="Status" clearable value={m.action_status || ""}
                         options={Object.entries(STATUS_LABEL).map(([value, label]) => ({ value, label }))}
                         onChange={(v) => onCommit("action_status", v)} />
          )}
        </Field>
      </div>
    </Section>
  );
}

export function CriticalityGroup({ r, readOnly, saved = {}, onCommit }) {
  const m = r.ref;
  const unit = m.time_unit || "hours";
  const cm = m.cm ?? cmOf({ ...m, failure_rate: rateOf(m) });
  const num = (label, col, range, { help = null, suffix = null, placeholder = null } = {}) => (
    <PanelField key={`${r.key}:${col}`} label={label} type="number" range={range} value={m[col] ?? ""} readOnly={readOnly} optional
                help={help} suffix={suffix} placeholder={placeholder} saved={saved[col]} onCommit={(raw) => onCommit(col, raw)} />
  );
  // Where the rate comes from: typed here (an override), else the position's own (W3).
  const fromWords = rateWords(m);
  const inherited = m.failure_rate == null && m.rate_from && m.rate_from.source !== "typed" ? m.rate_from : null;
  return (
    <Section title="Criticality" label="Criticality" className="rw-crit"
             tip="Mode criticality Cm = β × α × λ × t: the loss probability, the mode's share of the item's failures, the item's failure rate and the operating time. Item criticality Cr is the sum of Cm over the position's failure modes.">
      <div className="rw-fields">
        {num("Failure rate (λ)", "failure_rate", { min: 0 }, {
          suffix: `/${unit}`, help: fromWords || "The item's failure rate, failures per unit of time",
          placeholder: inherited ? fmt3(inherited.value) : null,
        })}
        <PanelField key={`${r.key}:time_unit`} label="Time unit" value={m.time_unit ?? ""} placeholder="hours" readOnly={readOnly} optional
                    help="The unit the failure rate and operating time are in" saved={saved.time_unit} onCommit={(raw) => onCommit("time_unit", raw)} />
        <Field label="Rate source" saved={saved.rate_source} optional>
          {inherited ? <span className="rw-fval">{RATE_FROM_LABEL[inherited.source] || "The position's"}</span> : readOnly ? <span className="rw-fval">{SOURCE_LABEL[m.rate_source] || "—"}</span> : (
            <ChoiceChips label="Rate source" clearable value={m.rate_source || ""}
                         options={Object.entries(SOURCE_LABEL).map(([value, label]) => ({ value, label }))}
                         onChange={(v) => onCommit("rate_source", v)} />
          )}
        </Field>
        {num("Mode ratio (α)", "mode_ratio", { min: 0, max: 1 }, { help: "The share of the item's failures that are this mode, 0 to 1" })}
        {num("Loss probability (β)", "loss_probability", { min: 0, max: 1 }, { help: "The chance this mode's effect is the loss named by the severity class, 0 to 1" })}
        {num("Operating time (t)", "operating_time", { min: 0, exclusiveMin: true }, { suffix: unit, help: "The time the criticality is figured over" })}
        <div className="field">
          <span className="field-label">Mode criticality (Cm)</span>
          <span className="rw-fval"><b>{cm != null ? fmt3(cm) : "—"}</b></span>
          <p className="rw-fhelp text-muted xs">{cm != null ? cmWords(m) : "Needs the failure rate, mode ratio, loss probability and operating time."}</p>
        </div>
        <Field label="Severity class" saved={saved.severity_class} optional>
          {readOnly ? <span className="rw-fval">{CLASS_LABEL[m.severity_class] || "—"}</span> : (
            <ChoiceChips label="Severity class" clearable value={m.severity_class || ""}
                         options={Object.entries(CLASS_LABEL).map(([value, label]) => ({ value, label }))}
                         onChange={(v) => onCommit("severity_class", v)} />
          )}
        </Field>
      </div>
    </Section>
  );
}

// The figures behind a mode's criticality, in the order they multiply: the record's field, its
// sign and what it is (the column's tooltip, and what a screen reader says for it).
const RANK_COLS = [
  ["failure_rate", "λ", "Failure rate"], ["mode_ratio", "α", "Mode ratio"], ["loss_probability", "β", "Loss probability"],
  ["operating_time", "t", "Operating time"], ["cm", "Cm", "Mode criticality"],
];

// How many of a position's failure modes its details list, highest first, before "Show all".
const FIRST_SHOWN = 10;

// A matrix cell's failure modes by name, for its tooltip: three, then how many more.
const namesIn = (modes) => {
  const names = modes.map((m) => m.text || "(no description)");
  return names.length > 4 ? `${names.slice(0, 3).join("; ")}; and ${names.length - 3} more` : names.join("; ");
};

// A position picked on the FME(C)A tab: its criticality matrix (severity
// across, occurrence down; each cell the count of failure modes there, toned
// by the worst action priority among them, which the tooltip says too), the
// counts, the item criticality and the modes ranked by Cm.
//   summary   explorerFmea.js positionSummary
export function FmeaPositionPanel({ row, summary, phone, headingRef, onClose, onSelect, expanded = false, onExpand = null, onCollapse = null }) {
  const canExpand = !phone && onExpand && onCollapse;
  const name = row.ref.name || "(no name)";
  const { matrix, first, ranked, counts, own, cr, inside } = summary;
  const [allFirst, setAllFirst] = useState(false);
  const where = inside ? "here and in the positions inside" : "here";
  return (
    <Panel mode={panelMode({ phone, expanded })} className="fm-pos" ariaLabel="Details" escIgnore=""
           kind="Position · FME(C)A" title={name} headingRef={headingRef}
           onExpand={canExpand ? onExpand : null} onCollapse={canExpand ? onCollapse : null} onClose={onClose}
           status={<>
             <Chip tone={counts.modes && counts.scored === counts.modes ? "success" : counts.modes ? "warning" : "neutral"}>
               {counts.modes ? `${counts.scored} of ${counts.modes} scored` : "No failure modes yet"}
             </Chip>
             {counts.high > 0 && <Chip tone="danger">{counts.high} high</Chip>}
             {counts.medium > 0 && <Chip tone="warning">{counts.medium} medium</Chip>}
             {counts.low > 0 && <Chip tone="neutral">{counts.low} low</Chip>}
           </>}>
        {!counts.modes && !explorerCmms() && (
          <p className="text-muted m-0">
            Add a function from the position's ⋯, then its failure modes under it. A worksheet can't be imported here; cells
            copied from one of its rows paste across a failure mode's row.
          </p>
        )}
        <Panel.Section title="Criticality matrix" label="Criticality matrix"
                 tip={`Severity across, low to high (the severity classes when every scored mode has one); occurrence down, high at the top. Each cell counts the failure modes ${where}, toned by the worst action priority among them.`}>
          {matrix.scored ? (
            <div className="maint-scroll">
              <table className="fm-matrix" aria-label="Criticality matrix: occurrence down, severity across">
                <thead>
                  <tr>
                    <th scope="col" className="fm-corner"><span className="fm-axis-o">O ↓</span><span className="fm-axis-s">S →</span></th>
                    {matrix.cols.map((c) => <th key={c.id} scope="col" title={c.title}>{c.label}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {matrix.rows.map((o, i) => (
                    <tr key={o.id}>
                      <th scope="row" title={o.title}>{o.label}</th>
                      {matrix.cols.map((c, j) => {
                        const cell = matrix.cells[i][j];
                        const words = cell.n ? `${cell.n} failure mode${cell.n === 1 ? "" : "s"}: ${c.title.toLowerCase()}, ${o.title.toLowerCase()}${cell.worst ? `; worst action priority ${AP_LABEL[cell.worst]}` : ""}. ${namesIn(cell.modes)}` : "";
                        return (
                          <td key={c.id} className={"fm-cell" + (cell.worst ? ` ap-${cell.worst}` : "") + (cell.n ? " has" : "")} title={words || undefined}>
                            {cell.n ? <span>{cell.n}<span className="sr-only">, {words}</span></span> : ""}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="rw-fhelp text-muted xs">No failure mode {where} has both a severity and an occurrence score yet.</p>
          )}
          {/* The cells' tones, the same tokens as .fm-matrix td.ap-*. Hidden: each cell says its tone in words. */}
          <Legend className="fm-legend" aria-hidden="true" items={[
            { label: "High", shape: "square", size: "lg", color: "var(--danger-bg)", border: "var(--danger)" },
            { label: "Medium", shape: "square", size: "lg", color: "var(--warning-bg)", border: "var(--warning-border)" },
            { label: "Low", shape: "square", size: "lg", color: "var(--bg-surface)", border: "var(--border)" },
          ]} note={matrix.byClass ? "Columns are severity classes." : null} />
        </Panel.Section>
        {first.length > 1 && (
          <Panel.Section title="Highest first" label="Failure modes, highest first" tip={`The scored failure modes ${where}, by action priority, then RPN (S × O × D). Action priority goes by severity first, then occurrence, then detection, so a High can have a lower RPN than a Medium.`}>
            <div className="maint-scroll">
              <table className="table table-numbers table-compact" aria-label="Failure modes by action priority, then RPN">
                <thead><tr><th scope="col">Failure mode</th><th scope="col" className="num" abbr="Risk priority number">RPN</th><th scope="col">Priority</th></tr></thead>
                <tbody>
                  {(allFirst ? first : first.slice(0, FIRST_SHOWN)).map((m) => (
                    <tr key={m.id}>
                      <td>
                        {onSelect ? <button type="button" className="link fm-first-nm" onClick={() => onSelect(m.id)}>{m.text || "(no description)"}</button> : m.text}
                        <span className="text-muted xs td-sub">{[m.at, `S ${m.severity} · O ${m.occurrence} · D ${m.detection}`].filter(Boolean).join(" · ")}</span>
                      </td>
                      <td className="num">{m.rpn}</td>
                      <td>{m.ap ? <Chip tone={AP_TONE[m.ap]}>{AP_LABEL[m.ap]}</Chip> : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {first.length > FIRST_SHOWN && !allFirst && (
              <button type="button" className="link sm" onClick={() => setAllFirst(true)}>Show all {first.length}</button>
            )}
          </Panel.Section>
        )}
        <Panel.Section title="Item criticality (Cr)" label="Item criticality">
          <Panel.Facts label="Item criticality" className="fm-cr" facts={[
            { label: "This position", value: own.cr != null ? fmt3(own.cr) : "—", bound: own.modes ? `${own.scored} of ${own.modes} scored` : null },
            own.ratioTotal != null && { label: "Mode ratios (α), total", value: fmt3(own.ratioTotal), bound: own.ratioNote },
            inside && { label: "With what's inside", value: cr ? fmt3(cr.cr) : "—" },
            cr && Object.keys(cr.byClass).length > 0 && {
              label: "By class", value: ["I", "II", "III", "IV"].filter((c) => cr.byClass[c] != null).map((c) => `${c} ${fmt3(cr.byClass[c])}`).join(" · "),
            },
          ]} />
          {ranked.length ? (
            <div className="maint-scroll fm-rank-box">
              {/* Two lines a failure mode, its name over its figures: seven columns side by side
                  left the name a few characters a line in the panel beside the table. */}
              <table className="table table-numbers table-compact" aria-label="Failure modes by criticality, highest first">
                <thead>
                  <tr>
                    <th scope="col">Class</th>
                    {RANK_COLS.map(([col, sign, words]) => <th key={col} scope="col" className="num" abbr={words} title={`${words} (${sign})`}>{sign}</th>)}
                  </tr>
                </thead>
                {ranked.map((m) => (
                  <tbody key={m.id}>
                    <tr className="fm-rank-nm">
                      <th scope="rowgroup" colSpan={RANK_COLS.length + 1}>
                        {onSelect ? <button type="button" className="link" onClick={() => onSelect(m.id)} title={cmWords(m)}>{m.text || "(no description)"}</button> : m.text}
                      </th>
                    </tr>
                    <tr>
                      <td>{m.severity_class || "—"}</td>
                      {RANK_COLS.map(([col]) => <td key={col} className="num">{col === "cm" ? <b>{fmt3(m.cm)}</b> : fmt3(m[col])}</td>)}
                    </tr>
                  </tbody>
                ))}
              </table>
            </div>
          ) : <p className="rw-fhelp text-muted xs">No failure mode {where} has the four criticality figures (λ, α, β, t) yet.</p>}
        </Panel.Section>
    </Panel>
  );
}

// "Assign to a functional failure…" on a "No functional failure yet" row:
// every failure mode in it goes under the functional failure chosen (the
// same records: their scores and effects stay). `failures`: the function's
// functional failures [{id, text}]; none: how to add one.
export function AssignFailureModal({ row, failures, onClose, onAssign }) {
  const [to, setTo] = useState(failures[0]?.id || "");
  const n = (row.ref.mode_ids || []).length;
  const first = useRef(null);
  useEffect(() => { first.current?.focus(); }, []);
  return (
    <FormModal title="Assign to a functional failure" submitLabel="Assign" pendingLabel="Assigning…" onClose={onClose}
               canSubmit={!!to} missing={to ? null : failures.length ? "Pick the functional failure they go under." : "Add a functional failure to this function first."}
               onSubmit={async () => { await onAssign(to); }}>
      <p className="text-muted">
        {n === 1 ? "The failure mode" : `The ${n} failure modes`} under “{row.ref.function_text || "this function"}” with no functional failure yet
        {n === 1 ? " goes" : " go"} under the one you choose. Scores, effects and decisions stay with {n === 1 ? "it" : "them"}.
      </p>
      {failures.length ? (
        <FormField label="Functional failure">
          <Select ref={first} value={to} onChange={(e) => setTo(e.target.value)}>
            {failures.map((f) => <option key={f.id} value={f.id}>{f.text}</option>)}
          </Select>
        </FormField>
      ) : (
        <EmptyState inline>This function has no functional failure yet. Add one first (the row's menu: Add a functional failure…).</EmptyState>
      )}
    </FormModal>
  );
}
