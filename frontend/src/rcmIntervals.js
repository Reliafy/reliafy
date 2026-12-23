// The interval calculators on an RCM task card (RcmModeTasks' "Calculate…", IntervalCalculator.jsx):
// which one a task's kind opens, and the words they write: the interval in a unit people
// schedule in, and the one paragraph appended to the failure mode's notes and rationale.

import { formatDate } from "./dates.js";
import { formatNumber } from "./format.js";
import { costLeftOut, needsRate } from "./taskCosts.js";

export const TIME_UNITS = ["hours", "days", "weeks", "months", "years"];

// The calculator for a task's kind (its decision member's outcome), or null.
export const CALCULATOR = {
  on_condition: { key: "pf", title: "Calculate the check interval", name: "P-F calculator", word: "check interval" },
  failure_finding: { key: "ff", title: "Calculate the test interval", name: "failure-finding calculator", word: "test interval" },
  fixed_interval: { key: "fixed", title: "Calculate the replacement interval", name: "replacement calculator", word: "replacement interval" },
};
export const calculatorFor = (outcome) => CALCULATOR[outcome] || null;

// The calculator's input that is the task's own cost each time (Nov 2026: one figure, kept with
// the task on its position, never asked for again): a check's, a test's, a planned replacement's.
export const TASK_COST_FIELD = { pf: "inspection_cost", ff: "test_cost", fixed: "planned_cost" };

// What the calculator says under that input: where the task's cost came from, or that it has
// none yet and where it's set (the Explorer's Maintenance tab). `cost`: {amount, source} or null.
export function taskCostWords(cost, money = (v) => `$${v}`) {
  if (!cost || cost.amount == null) {
    return "This task has no cost yet. Set it once on its Maintenance tab (typed, or from its LSA) and every calculation uses it.";
  }
  const where = cost.source === "typed" ? "typed on the task"
    : cost.source === "class" ? `a planned replacement in its class${cost.class ? `, ${cost.class}` : ""}` : "from its LSA";
  const out = costLeftOut(cost);
  return `The task's cost each time, ${money(cost.amount)} (${where}, on its Maintenance tab). Change it there to change it everywhere.`
    + (out.length ? ` Not counted: ${out.join(", ")}.${needsRate(cost) ? " Trade rates… on that tab sets one." : ""}` : "");
}

const ALIASES = {
  h: "hours", hr: "hours", hrs: "hours", hour: "hours", d: "days", day: "days", wk: "weeks", wks: "weeks", week: "weeks",
  mo: "months", month: "months", mth: "months", mths: "months", y: "years", yr: "years", yrs: "years", year: "years",
  cycle: "cycles", kilometres: "km", kilometers: "km", kilometre: "km", kilometer: "km",
};

// A unit as the task card's unit picker spells it ("Hours" → "hours"); anything else as typed, trimmed.
export function taskUnit(unit) {
  const key = String(unit || "").trim().toLowerCase();
  return ALIASES[key] || key;
}

// A number for a sentence: up to 3 significant figures, thousands separated.
export function num(value) {
  const v = Number(value);
  if (!Number.isFinite(v)) return String(value);
  return formatNumber(v);
}

export const money = (value) => (value == null || !Number.isFinite(Number(value)) ? "–" : `$${num(value)}`);

// A small chance as people read it: 0.83%, 0.05%, 12%.
export function pct(p) {
  const v = 100 * Number(p);
  if (!Number.isFinite(v)) return "–";
  if (v >= 10) return `${Math.round(v)}%`;
  return `${formatNumber(v, { sig: 2 })}%`;
}

// "1 month", "2 months", "490 hours".
export function withUnit(value, unit) {
  const u = taskUnit(unit);
  const one = Number(value) === 1 && TIME_UNITS.includes(u);
  return `${num(value)} ${one ? u.slice(0, -1) : u}`.trim();
}

// "15 days (rounded down to 2 weeks)"; "4 weeks" when there was nothing to round.
export function roundedWords(value, unit, use) {
  const said = withUnit(value, unit);
  const to = use ? withUnit(use.value, use.unit) : said;
  return to === said ? said : `${said} (rounded down to ${to})`;
}

// An interval in a model's own unit, rounded down for the task to three significant figures (as
// withUnit shows it, so "Use 14,800 hours" saves 14,800, not 14,885): whole from 10, else to 0.1.
export function roundDown(value) {
  const v = Number(value);
  if (!Number.isFinite(v) || v <= 0) return null;
  if (v >= 1000) {
    const step = 10 ** (Math.floor(Math.log10(v + 1e-9)) - 2);
    return Math.floor(v / step + 1e-9) * step;
  }
  if (v >= 10) return Math.floor(v + 1e-9);
  return Math.max(0.1, Math.floor(v * 10 + 1e-9) / 10);
}

// "9 Nov 2026".
export const dateText = (date = new Date()) => formatDate(date);

// The one paragraph a used calculation adds to the failure mode's notes and rationale.
export function rationale(key, inputs, result, use, date = new Date()) {
  const to = withUnit(use.value, use.unit);
  const when = dateText(date);
  if (key === "pf") {
    // Only the inputs given: the P-F interval alone, or with the time to act and the costs.
    const parts = [`P-F ${withUnit(inputs.pf_interval, inputs.pf_unit)}`];
    if (Number(inputs.act_time) > 0) parts.push(`time to act ${withUnit(inputs.act_time, inputs.pf_unit)}`);
    if (Number(inputs.detection_probability ?? 1) !== 1) parts.push(`detection ${pct(inputs.detection_probability)}`);
    const priced = result.run_to_failure_cost_rate != null;
    if (priced) {
      parts.push(`onset ${num(inputs.onset_rate)}/year`, `inspection ${money(inputs.inspection_cost)}`,
        `found ${money(inputs.found_cost)}`, `failure ${money(inputs.failure_cost)}`);
    }
    const why = use.cheapest ? "the cheapest interval"
      : result.basis === "net_pf" ? "the net P-F interval" : "half the P-F interval";
    let tail = "";
    const at = use.cheapest ? result.cost_optimal?.at_recommended : result.at_recommended;
    const left = Number(inputs.act_time) > 0 && at?.left_to_act
      ? `; ${leftToActLabel(inputs.detection_probability).toLowerCase()}: ${withUnit(at.left_to_act.value, at.left_to_act.unit)}` : "";
    if (priced) {
      const cost = at?.cost_rate;
      tail = `; cost rate ${money(cost)}/year (letting it fail: ${money(result.run_to_failure_cost_rate)}/year)`;
    }
    return `Interval from the P-F calculator (${when}): ${parts.join(", ")} → ${to} (${why}${left})${tail}.`;
  }
  if (key === "ff") {
    const dev = result.device || {};
    const parts = [dev.source === "model" ? `device ${dev.distribution} model (${dev.unit})` : `device ${num(dev.rate)} failures/year`];
    if (result.target_unavailability != null) {
      parts.push(`target unavailability ${pct(result.target_unavailability)}${inputs.target_assumed ? " (assumed)" : ""}`);
    }
    if (Number(inputs.test_cost) > 0) parts.push(`test ${money(inputs.test_cost)}`);
    if (Number(inputs.repair_cost) > 0) parts.push(`repair ${money(inputs.repair_cost)}`);
    if (inputs.demand_rate) parts.push(`demands ${num(inputs.demand_rate)}/year`);
    if (Number(inputs.consequence_cost) > 0) parts.push(`demand on a failed device ${money(inputs.consequence_cost)}`);
    const at = result.at_recommended || {};
    const cost = at.cost_rate != null ? `, cost rate ${money(at.cost_rate)}/year` : "";
    return `Interval from the failure-finding calculator (${when}): ${parts.join(", ")} → ${to}; `
      + `mean unavailability ${pct(at.mean_unavailability)}${cost}.`;
  }
  const unit = taskUnit(result.unit) || "unit";
  const saving = result.savings ? ` (${Math.round(result.savings * 100)}% saving)` : "";
  return `Interval from the replacement calculator (${when}): ${result.distribution || "life"} model`
    + `${inputs.model_name ? ` “${inputs.model_name}”` : ""}, planned ${money(inputs.planned_cost)}, unplanned ${money(inputs.unplanned_cost)} → ${to}; `
    + `cost rate ${money(result.optimal_cost_rate)}/${unit.replace(/s$/, "")} against ${money(result.run_to_failure_cost_rate)}/${unit.replace(/s$/, "")} `
    + `running to failure${saving}.`;
}

// The time from finding the warning to the failure. A check that can miss it leaves less when it does.
export const leftToActLabel = (detection) => (Number(detection ?? 1) < 1 ? "Left to act, if the first check finds it" : "Left to act, at the least");

// The notes with the paragraph added at the end (a blank line between).
export function appendNotes(notes, line) {
  const before = String(notes || "").trimEnd();
  return before ? `${before}\n\n${line}` : line;
}

// The saved analysis's name: the failure mode and what was worked out.
export function analysisName(modeText, key) {
  const word = Object.values(CALCULATOR).find((c) => c.key === key)?.word || "interval";
  const text = String(modeText || "Failure mode").trim();
  const name = `${text}: ${word}`;
  return name.length > 120 ? `${text.slice(0, 120 - word.length - 3)}…: ${word}` : name;
}

// The saved analysis's kind for each calculator.
export const ANALYSIS_KIND = { pf: "on_condition_interval", ff: "failure_finding_interval", fixed: "optimal_replacement" };

// Whether a used calculation should also become the decision's evidence: only when it has none.
export const linksEvidence = (decision) => !(decision?.evidence?.type && decision?.evidence?.id);

// ---- units of use (cycles, flight hours, km) ------------------------------------------
// The P-F and failure-finding calculators also work in a unit of use: a P-F interval in
// cycles halves in cycles, and a device modelled in flight hours meets its target in flight
// hours. The costs and demands are a year, so they need calendar time.
export const isUseUnit = (unit) => {
  const u = taskUnit(unit);
  return !!u && !TIME_UNITS.includes(u);
};

// The P-F interval's units in the dialog: the calendar ones, and the task's own when it's done by use.
// `saved`: the unit a saved calculation was worked out in ("flight hours" on a task kept in hours),
// kept in the list so the dialog opens showing it.
// `meter`: the unit of the counter the task is done by ("flight hours" on a task every 25 hours of
// its Flight hours counter, meterUnit), listed too.
export function pfUnits(task, saved = null, meter = null) {
  const own = taskUnit(task?.unit);
  const units = isUseUnit(own) ? [...TIME_UNITS, own] : [...TIME_UNITS];
  for (const extra of [meter, saved]) {
    const kept = String(extra || "").trim();
    if (kept && !units.includes(kept)) units.push(kept);
  }
  return units;
}

// The unit of the counter a task is done by, from GET /tasks/<id>/measurement, when it names a
// unit of use beyond the task's ("Flight hours" → "flight hours"); null for a task on the calendar
// or a counter called just "Hours".
export function meterUnit(view) {
  if (!view?.by_use) return null;
  const name = String(view.measurement?.name || "").trim().toLowerCase();
  if (!name || !isUseUnit(name) || name === taskUnit(view.unit)) return null;
  return name;
}

// The task's interval now for the P-F calculator to compare, in the P-F interval's unit: a task by
// its hours counter (`meter`, "flight hours") is in that counter's unit; one on the calendar in its
// own; none when they can't meet (cycles against weeks).
export function currentOf(task, pfUnit, meter = null) {
  if (!task?.interval) return {};
  const own = taskUnit(task.unit);
  const pf = taskUnit(pfUnit);
  if (meter && own === "hours" && pf === taskUnit(meter)) return { current_interval: task.interval, current_unit: meter };
  if (TIME_UNITS.includes(own) || own === pf) return { current_interval: task.interval, current_unit: own };
  return {};
}

// The share of warnings found in time, as people read it near 100%: 99.99%, 99.4%, 99%, 72%.
export function foundPct(p) {
  const v = 100 * Number(p);
  if (!Number.isFinite(v)) return "–";
  if (v >= 100) return "100%";
  if (v >= 99.9) return `${Math.floor(v * 100) / 100}%`;
  if (v >= 10) return `${formatNumber(v)}%`;
  return pct(p);
}

// The P-F interval's unit a dialog starts in: the task's own interval unit, else weeks.
export const pfStartUnit = (task) => {
  const own = taskUnit(task?.unit);
  return own && (TIME_UNITS.includes(own) || isUseUnit(own)) ? own : "weeks";
};

// Which unit the answer comes in, in words, under the dialog's inputs.
export function answerUnitWords(key, form) {
  if (key === "pf") {
    return isUseUnit(form?.pf_unit)
      ? `The answer is in ${taskUnit(form.pf_unit)}, the P-F interval's unit (costs need calendar time, so they're left out).`
      : "The answer is in calendar time (hours to years), whichever reads best.";
  }
  if (key === "ff") {
    const unit = form?.device === "model" ? form?.model?.unit : null;
    return isUseUnit(unit)
      ? `The answer is in ${taskUnit(unit)}, the model's unit (a target only: costs and demands need calendar time).`
      : `The answer is in calendar time${unit ? `, from the model's ${taskUnit(unit)}` : ""}.`;
  }
  return null;
}
