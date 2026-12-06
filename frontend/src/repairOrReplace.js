// Strategy › Overhaul and replace › Repair or replace (fleet), gap 4.6: what the tool still needs
// before Calculate, the request and the result's labelled figures. Pure, tested in
// repairOrReplace.test.js. The maths is RePyability's RepairOrReplace (backend/services/repair_or_replace.py).
import { formatNumber, formatWithUnit } from "./format.js";
import { formatCostRate } from "./money.js";
import { unitInText } from "./components/unitText.js";

const blank = (v) => v === null || v === undefined || String(v).trim() === "";
const NUMBERS = ["recurrent_scale", "recurrent_shape", "write_off_scale", "write_off_shape", "frailty_variance",
  "frailty_power", "cost_repair", "cost_replace", "cost_failure", "cost_write_off", "max_failures"];

// Why Calculate is greyed out, or null when ready.
export function repairOrReplaceMissing(f = {}) {
  const pos = (k) => Number(f[k]) > 0;
  if (!pos("recurrent_scale") || !pos("recurrent_shape")) return "Enter the repeat failures' scale and shape, both above 0.";
  if (!pos("write_off_scale") || !pos("write_off_shape")) return "Enter the write-offs' scale and shape, both above 0.";
  if (blank(f.frailty_variance) || !(Number(f.frailty_variance) >= 0)) return "Enter the frailty variance (0 if units are alike).";
  if (blank(f.cost_repair) || !(Number(f.cost_repair) >= 0)) return "Enter the cost of a repair.";
  if (!pos("cost_replace")) return "Enter the replacement cost.";
  if (blank(f.unit)) return "Enter the unit of the model's times (e.g. operating hours).";
  return null;
}

// The request: the numbers typed, blanks left out, and the unit.
export function repairOrReplaceBody(f = {}) {
  const out = { unit: String(f.unit || "").trim() };
  for (const k of NUMBERS) if (!blank(f[k])) out[k] = Number(f[k]);
  return out;
}

// "costs 23% more", "the same": a rule against the lowest one.
export function vsLowestWords(pct) {
  if (pct == null || !Number.isFinite(pct)) return "—";
  if (Math.abs(pct) < 0.05) return "lowest";
  return `costs ${pct >= 10 ? Math.round(pct) : formatNumber(pct, { sig: 2, keepZeros: true })}% more`;
}

// The tiles: the rule with the lowest cost rate, its cost rate, the best age and failure count.
export function repairOrReplaceStats(result, currency) {
  if (!result?.rules) return [];
  const u = unitInText(result.unit || "");
  const rule = (id) => result.rules.find((r) => r.id === id) || {};
  const lowest = rule(result.lowest?.id);
  const age = rule("replace_at_age");
  const fail = rule("replace_at_failure");
  return [
    { label: "Lowest cost rate", value: lowest.label || "—" },
    { label: "Its cost rate", value: formatCostRate(result.lowest?.cost_rate, currency, result.unit, { sig: 4 }) },
    { label: "Best replacement age", value: age.age != null ? formatWithUnit(age.age, u) : "None",
      hint: age.cost_rate != null ? formatCostRate(age.cost_rate, currency, result.unit, { sig: 4 }) : undefined },
    { label: "Best failure to replace at", value: fail.failure_count ? `${ordinal(fail.failure_count)} failure` : "—",
      hint: fail.cost_rate != null ? formatCostRate(fail.cost_rate, currency, result.unit, { sig: 4 }) : undefined },
  ];
}

export const ordinal = (n) => {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return `${n}${s[(v - 20) % 10] || s[v] || s[0]}`;
};
