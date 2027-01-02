import { formatPlain } from "./format.js";
import { prefixCurrency } from "./money.js";

// A position's class costs (what a failure and a planned replacement cost, a failure's time out
// of use and an hour's cost), set where people look for them: beside the position's class on its
// Summary and on a model's details (components/ClassCosts.jsx). They're the class's, so every
// position of the class shares them; a failure mode's own figures (RCM) win over them.

const FIELDS = ["planned_cost", "failure_cost", "downtime_hours", "downtime_rate"];
const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));
// Typed figures shown as typed (not rounded to three figures), in the workspace's currency.
const money = (v) => prefixCurrency(formatPlain(Number(v), { sig: 12 }));

// The class a position's costs are kept under: its design position's ("design:<id>") when it's
// a product's design row or built from one, else its free-text class; "" with none.
export function costsClassKey(position, { designRowId = null } = {}) {
  if (designRowId) return `design:${designRowId}`;
  return position?.class?.class_key || (position?.position_class || "").trim();
}

// The folded line: "Failure $14,000 · planned $3,000 · 8 h out of use", "" with nothing set.
export function costsSummary(costs) {
  const c = costs || {};
  const parts = [
    num(c.failure_cost) != null && `failure ${money(c.failure_cost)}`,
    num(c.planned_cost) != null && `planned ${money(c.planned_cost)}`,
    num(c.downtime_hours) != null && `${formatPlain(Number(c.downtime_hours), { sig: 12 })} h out of use`,
  ].filter(Boolean).join(" · ");
  return parts ? parts[0].toUpperCase() + parts.slice(1) : "";
}

// What Save sends: each figure typed, "" left as it is.
export function costsBody(key, form) {
  const out = { position_class: key };
  for (const k of FIELDS) {
    if (String(form[k] ?? "").trim() !== "") out[k] = Number(form[k]);
  }
  return out;
}

// A check before sending, in words (null: fine): the server's rule, said as you type.
export function costsProblem(form) {
  for (const k of FIELDS) {
    const v = String(form[k] ?? "").trim();
    if (v !== "" && (Number.isNaN(Number(v)) || Number(v) < 0)) return "Enter amounts of 0 or more.";
  }
  const p = num(form.planned_cost);
  const f = num(form.failure_cost);
  if (p != null && f != null && f <= p) return "A failure must cost more than a planned replacement.";
  return null;
}
