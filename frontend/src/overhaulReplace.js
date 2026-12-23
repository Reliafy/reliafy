// Strategy › Overhaul and replace: what the tool still needs before Compute, the request it
// sends and the saved inputs. Pure functions, tested in overhaulReplace.test.js.
import { formatNumber, formatRange } from "./format.js";

const blank = (v) => v === null || v === undefined || String(v).trim() === "";
const num = (v) => (blank(v) ? null : Number(v));

// The repairable model forms the policy takes: minimal repair only (failures from any age).
export const MINIMAL_REPAIR_FORMS = ["crow_amsaa", "duane", "hpp", "cox_lewis"];
// The forms typed in as two parameters (scale alpha, shape beta).
export const TYPED_FORMS = [
  { value: "crow_amsaa", label: "Crow-AMSAA (power law)" },
  { value: "duane", label: "Duane" },
];

// A saved repairable model the tool can use: a minimal-repair one ({family: "nhpp"} in the list).
export const usableRepairable = (m) => !!m && (m.family || "nhpp") === "nhpp";

// The model's time unit: a saved model's own, else the one typed (no default: a model in days
// read as hours gives an answer 24 times too short).
export const modelUnit = (model, typed) => String(model?.unit || "").trim() || String(typed || "").trim() || null;

// Why Compute is greyed out ("Enter the replacement cost."), or null when ready.
export function overhaulReplaceMissing({ model, f, unit }) {
  if (!model) return "Choose a repairable model, or enter its parameters.";
  if (model.source === "params" && (model.params || []).some((p) => !(Number(p) > 0))) return "Enter the model's parameters, both above 0.";
  if (blank(f.cost_repair)) return "Enter the cost of a repair.";
  if (!f.replace_only && blank(f.cost_overhaul)) return "Enter the cost of an overhaul.";
  if (blank(f.cost_replace)) return "Enter the replacement cost.";
  if (f.replace_only) {
    if (Number(f.cost_replace) <= Number(f.cost_repair)) return "A replacement must cost more than a repair.";
  } else {
    if (Number(f.cost_overhaul) <= Number(f.cost_repair)) return "An overhaul must cost more than a repair.";
    if (blank(f.overhaul_restores)) return "Enter how much of its age an overhaul takes off.";
    const r = Number(f.overhaul_restores);
    if (!(r > 0 && r <= 100)) return "An overhaul takes off more than 0% and up to 100% of the unit's age.";
  }
  const down = ["downtime_repair", "downtime_overhaul", "downtime_replace"].some((k) => Number(f[k]) > 0);
  if (down && !(Number(f.downtime_cost) > 0)) return "Enter the cost of an hour down, or leave the downtimes blank.";
  if (!modelUnit(model, unit)) return "Enter the unit of the model's times (e.g. flight hours).";
  return null;
}

const FIELDS = ["cost_repair", "cost_overhaul", "cost_replace", "overhaul_restores", "downtime_repair",
  "downtime_overhaul", "downtime_replace", "downtime_cost", "max_overhauls", "current_interval", "use_per_year"];
// What only a plan with overhauls takes: left out of a replace-only plan, whatever the form still holds.
const OVERHAUL_FIELDS = ["cost_overhaul", "overhaul_restores", "downtime_overhaul", "max_overhauls"];

// A unit that's only repaired and replaced: the starting figures (an address, a saved analysis) have a
// replacement cost and nothing about overhauls.
export const startsReplaceOnly = (f) => !blank(f?.cost_repair) && !blank(f?.cost_replace) && blank(f?.cost_overhaul) && blank(f?.overhaul_restores);

// The inputs as the server takes them (and a saved analysis keeps): the model as form + params
// (so a saved analysis can be worked out again), plus the saved model's id and name to show and
// reopen it. `extra`: more to keep with it (a position's model row, from the Explorer).
export function overhaulReplaceInputs(model, f, unit, extra = {}) {
  const out = { form: model.form, params: (model.params || []).map((p) => (typeof p === "object" ? p : Number(p))),
    unit: modelUnit(model, unit) };
  for (const k of FIELDS) {
    if (f.replace_only && OVERHAUL_FIELDS.includes(k)) continue;
    const v = num(f[k]);
    if (v !== null) out[k] = v;
  }
  if (model.source === "saved" && model.modelId) Object.assign(out, { model_id: model.modelId, model_name: model.name || "" });
  return { ...out, ...extra };
}

// The request: a saved model is read on the server (its live fit and its unit).
export function overhaulReplaceBody(model, f, unit) {
  const inputs = overhaulReplaceInputs(model, f, unit);
  return model.source === "saved" && model.modelId ? { ...inputs, recurrent_model_id: model.modelId } : inputs;
}

// Another plan's cost rate against the best plan's, as a % of the best plan's: 37.34 against
// 39.31 is -5.0 (5.0% less). null when either is missing.
export function vsBestPct(other, best) {
  if (other == null || best == null || !Number.isFinite(other) || !(best > 0)) return null;
  return ((other - best) / best) * 100;
}

const pctText = (a) => (a >= 10 ? String(Math.round(a)) : formatNumber(a, { sig: 2, keepZeros: true }));

// "costs 5.0% less", "costs 12% more", "the same": another plan against the best plan.
export function vsBestWords(pct) {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return "—";
  if (Math.abs(pct) < 0.05) return "the same";
  return `costs ${pctText(Math.abs(pct))}% ${pct < 0 ? "less" : "more"}`;
}

// Another plan's cost a year beside the best plan's: "$9,870 more", "$950 less" (`money` formats an amount).
export function vsBestAYear(other, best, perYear, money) {
  if (other == null || best == null || !(perYear > 0)) return null;
  const d = (other - best) * perYear;
  return Math.abs(d) < 0.0005 * best * perYear ? "the same" : `${money(Math.abs(d))} ${d < 0 ? "less" : "more"}`;
}

// "13,500–18,200 h": the intervals within a small % of the lowest cost rate (`near_best`), or null.
export function nearBestText(near, unit) {
  if (near?.from == null || near?.to == null) return null;
  return `${formatRange(near.from, near.to)}${unit ? ` ${unit}` : ""}`;
}

// The best plan's saving against another, as a % of the other: "That costs 12% less than …".
export function savingPctText(pct) {
  return pctText(Math.abs(pct));
}
