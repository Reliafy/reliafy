// The parts worked out on the quick Spares forecast, side by side: each Calculate with a lead time keeps that
// part's answer as a row, for this browser tab only (typedMemory.js), beside what was typed for it, so any row
// opens again in the form. Nothing here is saved to the workspace.
import { lengthUnit } from "./sparesPlan.js";
import { typedNumber } from "./typedNumber.js";
import { formatDecimals } from "./format.js";

export const PARTS_KEY = "forecast-quick:parts";
export const MOST_PARTS = 100;

// "8 weeks", as typed.
function spanOf(spares, key) {
  const v = typedNumber(spares?.[key]);
  const unit = lengthUnit(spares, key);
  return v == null ? "" : `${formatDecimals(v)} ${v === 1 ? unit.replace(/s$/, "") : unit}`;
}

// One part's row from its answer and what was typed: null where the answer has no stock to hold.
export function partRow(out, { form, model }) {
  const a = out?.part?.spares;
  if (a?.status !== "ok") return null;
  const stocked = a.stock != null;
  return {
    name: String(form.partName || "").trim(),
    units: out.units, repairable: !!a.repairable,
    wait: spanOf(form.spares, a.repairable ? "turnaround" : "lead_time"),
    expected: a.expected_demand, hold: a.hold,
    stock: stocked ? a.stock : null, short: stocked ? a.to_order : null, risk: stocked ? a.risk_at_stock : null,
    typed: { form, model },
  };
}

// A row in the list: a part worked out again (the same name) takes its own row's place.
export function keepPart(list, row) {
  if (!row) return list;
  const at = list.findIndex((r) => r.name.toLowerCase() === row.name.toLowerCase());
  if (at >= 0) return list.map((r, i) => (i === at ? row : r));
  return [...list, row].slice(-MOST_PARTS);
}

// Highest chance of running out first; the parts with no stock typed after them, as they came.
export const byRisk = (list) => list.map((r, i) => [r, i])
  .sort(([a, i], [b, j]) => (b.risk ?? -1) - (a.risk ?? -1) || i - j).map(([r]) => r);

export const partName = (r) => r.name || "Not named";

// How many of the parts the stock in hand falls short for, over the table: {short, of (the parts with a stock typed),
// unknown (with none)}; null where no part has a stock.
export function shortCount(list) {
  const stocked = list.filter((r) => r.short != null);
  return stocked.length ? { short: stocked.filter((r) => r.short > 0).length, of: stocked.length, unknown: list.length - stocked.length } : null;
}

export function partsCsv(list) {
  return [["part", "short by", "chance of running out with the stock", "hold", "in stock", "expected use", "units", "lead time"],
    ...byRisk(list).map((r) => [partName(r), r.short ?? "", r.risk ?? "", r.hold, r.stock ?? "", r.expected, r.units, r.repairable ? `${r.wait} (repair)` : r.wait])];
}
