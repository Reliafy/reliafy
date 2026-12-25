// "Interval based on" (Derryn, 23 Nov 2026: Calculate… and Based on are one idea, and "the saved
// result shouldn't be a separate page, it should just be the calculation"): one line in a task's
// panel saying what its interval rests on, from the calculation saved with it (its inputs, from
// GET …/failure-modes/<id>/interval-inputs) or its other evidence. The calculation itself opens in
// place (IntervalCalculator, inline). Pure: tested in intervalBasis.test.js.
import { everyText } from "./rcmWorksheet.js";
import { formatNumber } from "./format.js";
import { taskUnit, withUnit } from "./rcmIntervals.js";

const num = (v) => formatNumber(v, { sig: 4 });
const blank = (v) => v === "" || v == null;
const dollars = (v) => `$${num(v)}`;

// The working a failure mode's notes hold for this interval, when no calculation is linked (a copy from a
// worksheet: the paragraph came with it, the saved calculation didn't): "Interval from the P-F calculator
// (24 Dec 2026): P-F 8 weeks, time to act 7 days → 4 weeks (…)" → "P-F 8 weeks, time to act 7 days". Only the
// latest one of the task's kind that gave its interval as it is now; null for none.
const WORKED_BY = { on_condition: ["P-F calculator", "worksheet"], failure_finding: ["failure-finding calculator"], fixed_interval: ["replacement calculator"] };
export function notesWorking(task, notes, kind = task?.outcome) {
  if (!task?.interval) return null;
  const by = (WORKED_BY[kind] || []).map((x) => `Interval from the ${x}`);
  const to = withUnit(task.interval, task.unit);
  const got = String(notes || "").split("\n").filter((p) => by.some((x) => p.startsWith(x)) && p.includes(" → "))
    .map((p) => ({ from: p.slice(p.indexOf(": ") + 2, p.indexOf(" → ")), gave: p.slice(p.indexOf(" → ") + 3) }))
    .filter(({ gave }) => gave.startsWith(to) && /^(?:[.;,\s]|$)/.test(gave.slice(to.length))).pop();
  return got?.from || null;
}

// The P-F interval and time to act the latest of those paragraphs says, to start the calculator from:
// {pf_interval, pf_unit, act_time} as typed, or null. A time to act in another unit is left to type.
export function notesPf(notes) {
  const said = [...String(notes || "").matchAll(/^Interval from the (?:P-F calculator|worksheet)\b.*?: P-F ([\d.,]+) (.+?)(?:, time to act ([\d.,]+) (.+?))?(?:,.*)? → /gm)].pop();
  if (!said) return null;
  const amount = (t) => String(t || "").replaceAll(",", "");
  const unit = taskUnit(said[2]);
  return { pf_interval: amount(said[1]), pf_unit: unit, act_time: said[3] && taskUnit(said[4]) === unit ? amount(said[3]) : "" };
}

// The line, without the evidence's status: "Every 50 hours · from a P-F interval of 120 hours".
//   task      the task (its interval now)
//   got       the interval inputs read for its failure mode (null while reading)
//   evidence  the decision's (or the member's) evidence: {artifact_name, headline?} or null; a saved
//             calculation's headline ("Check interval: 60 hours") leads, else the task's interval
//   kind      what the task is (its decision's), where the task itself doesn't say
export function basisLine(task, got, evidence = null, kind = task?.outcome) {
  const every = everyText(task);
  const lead = evidence?.headline || (every ? every[0].toUpperCase() + every.slice(1) : "No interval yet");
  const prev = got?.previous;
  if (prev?.kind === "on_condition_interval" && !blank(prev.inputs?.pf_interval)) {
    const i = prev.inputs;
    const act = !blank(i.act_time) && Number(i.act_time) > 0 ? `, ${num(i.act_time)} to act` : "";
    const finds = !blank(i.detection_probability) && Number(i.detection_probability) < 1
      ? `, a check finding ${Math.round(Number(i.detection_probability) * 100)}%` : "";
    const unit = i.pf_unit ? ` ${i.pf_unit}` : "";
    return { text: `${lead} · from a P-F interval of ${num(i.pf_interval)}${unit}${act}${finds}`, worked: true };
  }
  if (prev?.kind === "failure_finding_interval") {
    const i = prev.inputs || {};
    const rate = !blank(i.failure_rate) ? `${num(i.failure_rate)} failures a year` : "the device's life model";
    const target = !blank(i.target_unavailability) ? `, at most ${num(Number(i.target_unavailability) * 100)}% unavailable` : ", the cheapest";
    return { text: `${lead} · from ${rate}${target}`, worked: true };
  }
  if (got?.life_model && !blank(got.costs?.planned_cost) && !blank(got.costs?.unplanned_cost) && evidence?.artifact_name) {
    return {
      text: `${lead} · from ${got.life_model.name || "its life model"}, ${dollars(got.costs.planned_cost)} planned against ${dollars(got.costs.unplanned_cost)} a failure`,
      worked: true,
    };
  }
  if (evidence?.artifact_name) return { text: `${lead} · from ${evidence.artifact_name}`, worked: false };
  const working = notesWorking(task, got?.notes, kind);
  if (working) return { text: `${lead} · from ${working.replace(/^P-F /, "a P-F interval of ")}, in its notes`, worked: false };
  return { text: `${lead} · not worked out yet`, worked: false };
}

// The one action beside it: work it out (nothing yet) or change it.
export const basisAction = (line) => (line.worked ? "Change…" : "Calculate…");
