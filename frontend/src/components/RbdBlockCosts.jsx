import { useState } from "react";
import { unitInText } from "./unitText.js";
import Panel from "./Panel.jsx";
import { unitAbbr } from "./rbdModelText.js";
import { costLabel, workspaceCurrency } from "../money.js";
import { intervalBasis, withTaskBasis } from "../rbdMaintenancePlan.js";
import { formatChanceSig, formatNumber } from "../format.js";
import { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// A repairable block's costs and maintenance (#99, #100, #156, #157). The block
// dialog edits its costs and crew priority here; its planned work (schedule,
// group, duty) is edited in the diagram's Maintenance plan
// (RbdMaintenancePlan.jsx, rbdMaintenancePlan.js) and passes through untouched.
// Stored on the node as
//   data.costs      = {repair, replace, downtime, acquisition}   (numbers, optional)
//   data.preventive = {policy: "age"|"block", interval, duration, cost,
//                      opportunity, basis}        (age: renewed early at a group stop;
//                                                  basis "operating": in running hours)
//                   | {policy: "condition", interval, threshold, inspection_cost,
//                      duration, cost}             (replaced on condition at inspections)
//   data.inspection = {interval, duration, cost,   (hidden failures, proof-tested)
//                      offset, coverage, full_test} (staggered / imperfect tests)
//   data.maintenance_group = "name"                 (shares the group's set-up cost)
//   data.crew_priority = 2                          (place in the repair-crew queue)
//   data.instant_repair = true                      (no repair-time model needed)
// A standby group (mode "standby") takes only costs and a crew priority.
// A duration of 0/blank is instant. A block has scheduled replacement or proof
// tests, not both (as in RePyability). A cost charged per action (repair,
// parts, each replacement or test) may be a range {min, max}: RePyability
// draws it uniformly at every action, so the simulated cost spreads while the
// exact cost rate takes its mean.

const COSTS = [
  { key: "repair", label: "Repair cost", per: "per failure", ranged: true, help: "Labour, call-out: charged at every failure." },
  { key: "replace", label: "Parts cost", per: "per failure", ranged: true, help: "The spare part or replacement unit, charged at every failure." },
  { key: "downtime", label: "Block downtime", per: "per {u}", help: "Charged while this block is down, even if the system is up (a degraded-mode penalty). System-wide lost production is set on the diagram." },
  { key: "acquisition", label: "Purchase price", per: "once", perGroup: "once, for all its units", help: "Buying the unit: counted in the total cost of ownership and the cheapest design, not the running cost." },
];

const str = (v) => (v == null ? "" : String(v));
const isBlank = (v) => v == null || String(v).trim() === "";
const nonNeg = (v) => isBlank(v) || (Number.isFinite(Number(v)) && Number(v) >= 0);
const positive = (v) => !isBlank(v) && Number.isFinite(Number(v)) && Number(v) > 0;
const numOrNull = (v) => (isBlank(v) ? null : Number(v));

// A cost's editing state: a single value, or a min–max range.
const isRange = (v) => v != null && typeof v === "object";
const costState = (v) =>
  isRange(v) ? { range: true, value: "", min: str(v.min), max: str(v.max) } : { range: false, value: str(v), min: "", max: "" };
const costBlank = (c) => (c.range ? isBlank(c.min) && isBlank(c.max) : isBlank(c.value));
function costValue(c) {
  if (!c.range) return numOrNull(c.value);
  if (costBlank(c)) return null;
  const lo = numOrNull(c.min);
  const hi = numOrNull(c.max);
  return lo != null && lo === hi ? lo : { min: lo, max: hi };
}
function costProblem(c, name) {
  if (!c.range) return nonNeg(c.value) ? null : `${name} must be a non-negative number.`;
  if (costBlank(c)) return null;
  if (isBlank(c.min) || isBlank(c.max)) return `${name}: give both ends of the range.`;
  if (!nonNeg(c.min) || !nonNeg(c.max)) return `${name}: the range must be non-negative numbers.`;
  if (Number(c.min) > Number(c.max)) return `${name}: the range's min is above its max.`;
  return null;
}
// Switch between a single value and a range, keeping what was typed.
function toggleRange(c) {
  if (c.range) {
    const both = !isBlank(c.min) && !isBlank(c.max) && nonNeg(c.min) && nonNeg(c.max);
    const value = both ? String((Number(c.min) + Number(c.max)) / 2) : isBlank(c.min) ? c.max : c.min;
    return { range: false, value, min: "", max: "" };
  }
  return { range: true, value: "", min: c.value, max: c.value };
}

function initialState(data = {}) {
  const sched = data.preventive || data.inspection || {};
  // A duration given as a distribution (e.g. by the assistant) is kept as is.
  const isModel = sched.duration != null && typeof sched.duration === "object";
  const test = data.inspection || {};
  return {
    costs: Object.fromEntries(COSTS.map((c) => [c.key, costState(data.costs?.[c.key])])),
    kind: data.preventive ? "preventive" : data.inspection ? "inspection" : "none",
    policy: data.preventive?.policy || "age",
    interval: str(sched.interval),
    duration: isModel ? "" : str(sched.duration),
    durationModel: isModel ? sched.duration : null,
    cost: costState(sched.cost),
    // Condition-based replacement (#157).
    threshold: str(data.preventive?.threshold),
    inspectionCost: costState(data.preventive?.inspection_cost),
    // Opportunistic renewal in a maintenance group (#157).
    group: data.maintenance_group || "",
    opportunity: str(data.preventive?.opportunity),
    // Staggered and imperfect proof tests (#136).
    offset: str(test.offset),
    coverage: str(test.coverage),
    fullTest: str(test.full_test),
    priority: str(data.crew_priority),
  };
}

const prob = (v) => !isBlank(v) && Number.isFinite(Number(v)) && Number(v) >= 0 && Number(v) <= 1;
const partialCoverage = (s) => !isBlank(s.coverage) && prob(s.coverage) && Number(s.coverage) < 1;

// The node-data patch for the section's state: every key present, null to remove.
function toExtras(s, mode = "component") {
  const costs = {};
  for (const c of COSTS) if (!costBlank(s.costs[c.key])) costs[c.key] = costValue(s.costs[c.key]);
  const priority = numOrNull(s.priority);
  // "costs": a block whose planned work is edited in the Maintenance plan, not here (D5): only its
  // costs and crew priority, so its schedule, group and duty stay exactly as they are.
  if (mode === "standby" || mode === "costs") {
    return { costs: Object.keys(costs).length ? costs : null, crew_priority: priority };
  }
  const schedule = {
    interval: numOrNull(s.interval),
    duration: s.durationModel && isBlank(s.duration) ? s.durationModel : numOrNull(s.duration),
    cost: costValue(s.cost),
  };
  const group = s.kind !== "inspection" && s.group.trim() ? s.group.trim() : null;
  const preventive = { policy: s.policy, ...schedule };
  if (s.policy === "condition") {
    preventive.threshold = numOrNull(s.threshold);
    const ic = costValue(s.inspectionCost);
    if (ic != null) preventive.inspection_cost = ic;
  } else if (s.policy === "age" && group && !isBlank(s.opportunity)) {
    preventive.opportunity = numOrNull(s.opportunity);
  }
  const inspection = { ...schedule };
  if (!isBlank(s.offset) && Number(s.offset) > 0) inspection.offset = numOrNull(s.offset);
  if (partialCoverage(s)) {
    inspection.coverage = numOrNull(s.coverage);
    inspection.full_test = numOrNull(s.fullTest);
  }
  return {
    costs: Object.keys(costs).length ? costs : null,
    preventive: s.kind === "preventive" ? preventive : null,
    inspection: s.kind === "inspection" ? inspection : null,
    maintenance_group: group,
    crew_priority: priority,
  };
}

function problems(s, mode = "component") {
  const out = [];
  for (const c of COSTS) {
    const p = costProblem(s.costs[c.key], c.label);
    if (p) out.push(p);
  }
  if (!isBlank(s.priority) && !Number.isFinite(Number(s.priority))) out.push("The crew priority must be a number.");
  if (mode === "standby" || mode === "costs") return out;
  if (s.kind !== "none") {
    const condition = s.kind === "preventive" && s.policy === "condition";
    const what = s.kind === "inspection" ? "test" : condition ? "inspection" : "replacement";
    if (!positive(s.interval)) out.push(`Set the ${what} interval (a positive number).`);
    if (!nonNeg(s.duration)) out.push(`The ${condition ? "replacement" : what} duration must be a non-negative number.`);
    const p = costProblem(s.cost, `The ${condition ? "replacement" : what} cost`);
    if (p) out.push(p);
  }
  if (s.kind === "preventive" && s.policy === "condition") {
    if (!prob(s.threshold)) out.push("Set the replacement threshold: a probability from 0 to 1 (e.g. 0.05).");
    const p = costProblem(s.inspectionCost, "The inspection cost");
    if (p) out.push(p);
  }
  if (s.kind === "preventive" && s.policy === "age" && s.group.trim() && !isBlank(s.opportunity)) {
    if (!nonNeg(s.opportunity) || (positive(s.interval) && Number(s.opportunity) > Number(s.interval))) {
      out.push("The early-renewal age must be from 0 to the replacement interval.");
    }
  }
  if (s.kind === "inspection") {
    if (!nonNeg(s.offset) || (positive(s.interval) && Number(s.offset) >= Number(s.interval))) {
      out.push("The first test must fall within the first interval (0 to less than the interval).");
    }
    if (!isBlank(s.coverage) && !prob(s.coverage)) out.push("The coverage must be a fraction from 0 to 1.");
    if (partialCoverage(s)) {
      const ratio = Number(s.fullTest) / Number(s.interval);
      if (!positive(s.fullTest)) out.push("A test that misses failures needs a full-test interval.");
      else if (positive(s.interval) && (Math.round(ratio) < 1 || Math.abs(ratio - Math.round(ratio)) > 1e-9 * ratio)) {
        out.push("The full-test interval must be a whole multiple of the test interval.");
      }
    }
  }
  return out;
}

// Apply a patch from the dialog to a node's data (null removes a key).
export function applyBlockExtras(data, extras) {
  if (!extras) return data;
  const out = { ...data };
  for (const [k, v] of Object.entries(extras)) {
    if (v == null || v === false) delete out[k];
    else out[k] = v;
  }
  return out;
}

function NumberField({ label, hint, value, onChange, title, min = "0", max }) {
  return (
    <Field label={label} title={title} help={hint || null} size="compact">
      <TextInput type="number" step="any" min={min} max={max} value={value} placeholder="—" aria-label={label}
                 onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

// A cost that may be a single value or a min–max range (drawn uniformly). A group: the
// legend carries the single/range switch, and each box names itself.
function CostField({ label, hint, cost, onChange, title }) {
  const mean = cost.range && !costProblem(cost, label) && !costBlank(cost)
    ? (Number(cost.min) + Number(cost.max)) / 2 : null;
  const help = [hint, mean != null ? `uniform, mean ${formatNumber(mean, { sig: 4 })}` : null].filter(Boolean).join(" · ");
  return (
    <Field as="fieldset" title={title} size="compact" help={help || null}
           label={(
             <span className="cluster flex-nowrap items-baseline gap-1-5">
               {label}
               <button type="button" className="plain rbd-range-toggle" onClick={() => onChange(toggleRange(cost))}
                       title={cost.range ? "Enter a single amount" : "Enter a range (min–max): drawn uniformly at each action"}>
                 {cost.range ? "single" : "range"}
               </button>
             </span>
           )}>
      {cost.range ? (
        <span className="rbd-range-inputs cluster flex-nowrap gap-1">
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={cost.min} placeholder="min" aria-label={`${label} minimum`}
                     onChange={(e) => onChange({ ...cost, min: e.target.value })} />
          <span className="text-muted" aria-hidden="true">–</span>
          <TextInput type="number" inputMode="decimal" step="any" min="0" value={cost.max} placeholder="max" aria-label={`${label} maximum`}
                     onChange={(e) => onChange({ ...cost, max: e.target.value })} />
        </span>
      ) : (
        <TextInput type="number" inputMode="decimal" step="any" min="0" value={cost.value} placeholder="—" aria-label={label}
                   onChange={(e) => onChange({ ...cost, value: e.target.value })} />
      )}
    </Field>
  );
}

// The block dialog's costs and maintenance (#314): one shared state, drawn as
// separate sections (Proof test / Maintenance, Costs, the crew priority) so
// the dialog can order and fold them. ``useBlockExtras`` reports
// {extras, valid} through onChange; ``mode="standby"``: a standby group,
// which takes only costs and a priority.
export function useBlockExtras(initial, onChange, mode = "component") {
  const [s, setS] = useState(() => initialState(initial));
  const update = (patch) => {
    const next = { ...s, ...patch };
    setS(next);
    onChange?.({ extras: toExtras(next, mode), valid: problems(next, mode).length === 0 });
  };
  return { s, update, errs: problems(s, mode), mode };
}

// What's set, in words, for a folded section's summary.
export function costsSummary({ s }) {
  const set = COSTS.filter((c) => !costBlank(s.costs[c.key])).map((c) => c.label.toLowerCase());
  return set.length ? set.join(", ") : "optional";
}
// The block's costs (all optional; per-failure costs can be a range).
export function CostFields({ ctl, unit = "" }) {
  const { s, update } = ctl;
  const u = unit ? unitInText(unit).replace(/s$/, "") : "time unit";
  const setCost = (key, v) => update({ costs: { ...s.costs, [key]: v } });
  return (
    <>
      <p className="text-muted">In {workspaceCurrency()} (Settings › Currency), all optional. A per-failure cost can be a range.</p>
      <div className="param-fields">
        {COSTS.map((c) =>
          c.ranged ? (
            <CostField key={c.key} label={costLabel(c.label, workspaceCurrency())} hint={c.per} title={c.help}
                       cost={s.costs[c.key]} onChange={(v) => setCost(c.key, v)} />
          ) : (
            <NumberField key={c.key} label={costLabel(c.label, workspaceCurrency())} hint={(ctl.mode === "standby" && c.perGroup) || c.per.replace("{u}", u)} title={c.help}
                   value={s.costs[c.key].value} onChange={(v) => setCost(c.key, { ...s.costs[c.key], value: v })} />
          )
        )}
      </div>
    </>
  );
}

// The block's place in the repair-crew queue (a diagram with limited crews).
export function PriorityField({ ctl }) {
  const { s, update } = ctl;
  return (
    <div className="param-fields">
      <NumberField label="Repair-crew priority" hint="higher is repaired first · blank = 0" min={undefined}
             title="When every repair crew is busy, waiting jobs are taken highest priority first, then in the order they fell due."
             value={s.priority} onChange={(v) => update({ priority: v })} />
    </div>
  );
}

export function ExtrasErrors({ ctl }) {
  if (!ctl.errs.length) return null;
  return (
    <InlineError as="ul">
      {ctl.errs.map((e) => <li key={e}>{e}</li>)}
    </InlineError>
  );
}

// A standby group's "Costs" section: costs and (limited crews) its priority,
// folded unless something is set.
export function BlockCostSection({ initial, onChange, unit = "", crews = false, mode = "standby" }) {
  const ctl = useBlockExtras(initial, onChange, mode);
  const [open, setOpen] = useState(
    () => !!(Object.keys(initial?.costs || {}).length || initial?.crew_priority != null)
  );
  return (
    <Panel.Section title="Costs" summary={costsSummary(ctl)} open={open} onToggle={setOpen}>
      <CostFields ctl={ctl} unit={unit} />
      {crews && <PriorityField ctl={ctl} />}
      <ExtrasErrors ctl={ctl} />
    </Panel.Section>
  );
}

// A repairable block's maintenance as chips (#314): one neutral style, an icon
// each — proof test ⏱, scheduled replacement ↻, condition-based ◎, group ⧉.
export function maintenanceChips(raw, unit) {
  const data = withTaskBasis(raw);
  const abbr = unitAbbr(unit) ? ` ${unitAbbr(unit)}` : "";
  // A task counted in running hours says so on its chip (#365).
  const u = intervalBasis(data) === "operating" ? ` running${abbr || " time"}` : abbr;
  const out = [];
  const pm = data.preventive;
  const test = data.inspection;
  const cbm = pm?.policy === "condition";
  if (pm) {
    out.push({
      key: "pm",
      text: `${cbm ? "◎" : "↻"} ${formatNumber(pm.interval, { sig: 4 })}${u}`,
      title: cbm
        ? `Inspected every ${formatNumber(pm.interval, { sig: 4 })}${u}, replaced when P(failing before the next inspection) > ${pm.threshold}`
        : `Scheduled ${pm.policy === "block" ? "block" : "age"} replacement every ${formatNumber(pm.interval, { sig: 4 })}${u}`
          + (pm.opportunity != null ? `, renewed early from age ${formatNumber(pm.opportunity, { sig: 4 })}${u} at a group stop` : ""),
    });
  }
  if (test) {
    const notes = [
      test.offset ? `first test at ${formatNumber(test.offset, { sig: 4 })}${u}` : null,
      test.coverage != null && Number(test.coverage) < 1
        ? `${Math.round(Number(test.coverage) * 100)}% coverage, full test every ${formatNumber(test.full_test, { sig: 4 })}${u}` : null,
    ].filter(Boolean);
    out.push({
      key: "test",
      text: `⏱ ${formatNumber(test.interval, { sig: 4 })}${u}${notes.length ? " *" : ""}`,
      title: `Hidden failures, proof-tested every ${formatNumber(test.interval, { sig: 4 })}${u}${notes.length ? ` (${notes.join("; ")})` : ""}`,
    });
  }
  if (data.duty != null && Number(data.duty) > 0 && Number(data.duty) < 1) {
    const pct = formatChanceSig(Number(data.duty));
    out.push({
      key: "duty",
      text: `▷ ${pct}`,
      title: `Duty: runs ${pct} of the time. Its life is in running time, stretched onto the calendar.`,
    });
  }
  if (data.start_chance != null && Number(data.start_chance) >= 0 && Number(data.start_chance) < 1) {
    const pct = formatChanceSig(Number(data.start_chance), { sig: 4 });
    out.push({
      key: "start",
      text: `⏻ ${pct}`,
      title: `Starts on demand ${pct} of the time: counted once, at the start of the window. After a repair it's taken to start.`,
    });
  }
  if (data.maintenance_group) {
    out.push({
      key: "group",
      text: `⧉ ${data.maintenance_group}`,
      title: `Maintenance group “${data.maintenance_group}”: shares its set-up cost`,
    });
  }
  return out;
}
