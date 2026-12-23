// What a task costs each time it's done, as the RCM shows it (Nov 2026). The figure is kept with
// the task on its position (the Explorer's Maintenance tab: typed, or from its LSA at trade
// rates); the RCM reads it and says where it came from, and never asks for it again. Tested in
// taskCosts.test.js.

import { formatNumber } from "./format.js";

// What a cost worked out from a task's labour and parts leaves out, each with why: ["1.5 h Fitter (no
// rate)", "Gasket (no price)"]; [] when it's whole, or typed. `cost`: the task's ({source, lsa}), or as
// the RCM read lists it (the same keys beside its amount).
export function costLeftOut(cost) {
  if (!cost || cost.source === "typed" || cost.source === "class") return [];
  const l = cost.lsa || cost;
  return [...(l.unpriced_labour || []).map((x) => `${formatNumber(x.hours, { sig: 4 })} h${x.trade ? ` ${x.trade}` : ""} (no rate)`),
    ...(l.missing_prices || []).map((x) => `${x} (no price)`)];
}

// Whether hours of its labour have no rate: Trade rates… prices them.
export const needsRate = (cost) => costLeftOut(cost).length > 0 && ((cost.lsa || cost).unpriced_labour || []).length > 0;

// The cost of a task with none typed, in one line: "$205 each time, from its labour and parts", or "$180
// each time, without 1.5 h Fitter (no rate)"; its class's planned replacement where that's in force.
// "" with nothing priced.
export function workedCostLine(cost, money = plainMoney) {
  if (cost?.source === "class") return `${money(cost.amount)} each time, a planned replacement in its class${cost.class ? `, ${cost.class}` : ""}`;
  const amount = cost?.lsa ? cost.lsa.amount : cost?.amount;
  if (amount == null) return "";
  const out = costLeftOut({ ...cost, source: "lsa" });
  return `${money(amount)} each time, ${out.length ? `without ${out.join(", ")}` : "from its labour and parts"}`;
}

// A table cell's amount: "$180", or "$180 + 1.5 h" ("+ parts") where hours or parts aren't in it.
export function costCellText(cost, money = plainMoney) {
  const l = cost?.lsa || cost || {};
  const hours = costLeftOut(cost).length ? (l.unpriced_labour || []).reduce((n, x) => n + Number(x.hours || 0), 0) : 0;
  const parts = costLeftOut(cost).length > 0 && (l.missing_prices || []).length > 0;
  return `${money(cost.amount)}${hours ? ` + ${formatNumber(hours, { sig: 4 })} h` : ""}${parts ? " + parts" : ""}`;
}

const plainMoney = (v) => `$${v}`;

// One task's line on a failure mode's step 3: "Check the seal: $40 each time (typed on the task)."
// or "Replace the seal: no cost yet." `t`: a task as the RCM read lists it ({name, cost}).
export function taskCostLine(t, money = plainMoney) {
  const c = t?.cost;
  const name = t?.name || "This task";
  if (!c || c.amount == null) return `${name}: no cost yet.`;
  const where = c.source === "typed" ? "typed on the task"
    : c.source === "class" ? `a planned replacement in its class${c.class ? `, ${c.class}` : ""}`
      : costLeftOut(c).length ? `from its LSA, without ${costLeftOut(c).join(", ")}` : c.complete ? "from its LSA" : "from its LSA, partly priced";
  return `${name}: ${money(c.amount)} each time (${where}).`;
}

// A saved calculation behind the decision used another cost than the task has now: the decision
// keeps its saved figures until it's calculated again, and says so.
export function costChangedText(c, money = plainMoney) {
  return `“${c.task}” now costs ${money(c.now)} each time; the saved calculation used ${money(c.used)}. `
    + "The decision keeps its figures until you calculate again.";
}
