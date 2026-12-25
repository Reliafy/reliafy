// Spares stock levels (#31): how the hold, reorder point and stock-out risk read,
// the risk at a stock the user types (from the answer's risk curve), and the
// stocking plan as CSV, for a position class's spares and a fleet's part.
import { formatNumber, formatPercent, formatPercentDecimals } from "./format.js";
import { csvNumber, sheetCsv, toCsv } from "./csv.js";
import { saveBlob as save } from "./download.js";
import { levelPct } from "./levels.js";
import { formatCost } from "./money.js";
import { periodStart } from "./fleetPeriods.js";

export const SERVICE_LEVELS = [0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999];

// "95%", "99.5%".
export function levelText(level) {
  if (level == null) return "";
  return formatPercentDecimals(level, { decimals: 1, trim: true });
}

// A chance of running out: "31%", "1.2%", "0.15%", or "under 0.1%" (a simulation's 0 is a small
// chance, not none). Small ones are shown: they are what tells one more spare from the next.
export function riskText(p) {
  if (p == null) return "—";
  return p < 0.001 ? "under 0.1%" : formatPercent(p);
}

// The what-if's answer after its field: the number held said again in the words (SPC-J02: read
// without the field's value, "If we hold , the chance…" had no number). "" before a number is typed.
export function whatIfText(stock, p, over, unit = null) {
  if (p == null || stock === "" || stock == null) return "";
  const held = `${formatNumber(Number(stock), { sig: 6 })}${unit && unit !== "each" ? ` ${unit}` : ""}`;
  return `: with ${held} held, the chance of running out over ${over} is `;
}

// Expected use over the window, as the card shows it: "≈ 1.3", "≈ 0.25", or
// "< 0.01" for a tiny value (never "2.5e-4"), "0" for none.
export function demandText(v) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  if (n === 0) return "0";
  if (n < 0.01) return "< 0.01";
  return `≈ ${formatNumber(n, { sig: 2 })}`;
}

// A lead time typed in the forecast's periods, read back in days, weeks or
// months so "0.1 years" can be checked against a supplier's "5 weeks":
// "0.1 years ≈ 5.2 weeks". Before anything is typed, an example in the
// period: "5 weeks would be 0.096 years".
// Empty for a period that isn't a calendar unit ("shifts").
const PERIOD_DAYS = { day: 1, week: 7, month: 30.4375, quarter: 91.3125, year: 365.25 };

export function leadTimeHint(value, periodLabel) {
  const key = String(periodLabel || "").trim().toLowerCase();
  const per = PERIOD_DAYS[key] ?? (key.endsWith("s") ? PERIOD_DAYS[key.slice(0, -1)] : undefined);
  if (!per) return "";
  const plural = key.endsWith("s") ? key : `${key}s`;
  if (value === "" || value == null) {
    return per === 7 ? "" : `5 weeks would be ${formatNumber(35 / per, { sig: 2 })} ${plural}`;
  }
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return "";
  const days = n * per;
  const [size, word] = days < 14 ? [1, "day"] : days < 90 ? [7, "week"] : [PERIOD_DAYS.month, "month"];
  if (size === per) return "";
  const shown = formatNumber(days / size, { sig: 2 });
  return `${formatNumber(n, { sig: 6 })} ${n === 1 ? key.replace(/s$/, "") : plural} ≈ ${shown} ${word}${shown === "1" ? "" : "s"}`;
}

// The quick tool's lengths of time (lead time, review, repair turnaround) each have a unit of their own, kept
// beside the number as `<key>_unit` whatever the forecast's window is counted in: 26 weeks stays 26 weeks,
// and "20" is never read as months. The server converts them (quick_forecast.spares_in_periods).
export const LENGTH_UNITS = ["days", "weeks", "months"];
export const lengthUnit = (sp, key) => sp?.[`${key}_unit`] || sp?.time_unit || (key === "turnaround" ? "days" : "weeks");

// The chance a stock runs out, read off a risk curve ([[stock, chance], ...],
// ascending): the level at or below it. Past the curve's end it's under 0.1%.
export function riskAt(curve, stock) {
  if (!curve?.length || stock === "" || stock == null || !Number.isFinite(Number(stock))) return null;
  const s = Number(stock);
  if (s < curve[0][0]) return 1;
  let p = curve[0][1];
  for (const [level, chance] of curve) {
    if (level > s + 1e-9) break;
    p = chance;
  }
  return p;
}

// The risk curve as a chart shows it: [{stock, risk}] from the last stock that's all but sure to run out (0 for
// a small part) to the first with under a 0.1% chance, one level past the stock to hold where there is one,
// and always the stock in hand.
export function riskBars(curve, { hold = null, stock = null } = {}) {
  const at = (curve || []).filter(([s]) => Number.isInteger(s)).map(([s, risk]) => ({ stock: s, risk }));
  if (!at.length) return [];
  const sure = at.filter((b) => b.risk > 0.995).length;
  const first = at.length <= 14 ? 0 : Math.max(0, sure - 1);
  const small = at.findIndex((b) => b.risk < 0.001);
  const held = at.findIndex((b) => b.stock >= (hold ?? 0));
  const last = Math.max(small < 0 ? at.length - 1 : small, Math.min(at.length - 1, held + 1));
  return at.filter((b, i) => (i >= first && i <= last) || b.stock === stock);
}

// "60 days", "30 days (assumed)", "1 day".
export function daysText(days, basis) {
  if (days == null) return "—";
  const text = `${formatNumber(days)} day${Number(days) === 1 ? "" : "s"}`;
  return basis === "assumed" ? `${text} (assumed)` : text;
}

// What a part's hold covers: its lead time (and review), or a repairable part's
// repair turnaround.
export function windowText(st) {
  if (!st) return "";
  if (st.repairable) return `repair turnaround ${daysText(st.turnaround_days)}`;
  const lead = daysText(st.lead_time_days, st.lead_time_basis);
  return st.review_days ? `${lead} lead time + ${daysText(st.review_days)} review` : `${lead} lead time`;
}

// The window a hold covers, in words: "the lead time", "the lead time and review
// period", "the repair turnaround".
export function overText(repairable, review) {
  if (repairable) return "the repair turnaround";
  return review ? "the lead time and review period" : "the lead time";
}

// The class's stocking plan, one row per part and period: the stock to hold and
// the reorder point for a window starting then, with that period's expected use.
export function stockingCsv(spares = [], { positionClass = "", period = "month" } = {}) {
  const header = ["position_class", "part_number", "part", "unit", "period_start", `expected_use_this_${period}`,
    `likely_up_to_this_${period}_p90`, "hold", "reorder_at", "service_level", "lead_time_days", "review_days",
    "repairable", "turnaround_days", "usable_now", "stock_out_risk_at_usable_now", "unit_cost", "hold_cost"];
  const rows = [header];
  for (const s of spares) {
    const st = s.stocking;
    if (!st) continue;
    (st.per_period || []).forEach((p, i) => {
      const use = s.per_period?.[i] || {};
      rows.push([positionClass, s.part.part_number, s.part.name, s.unit || "each", p.start, csvNumber(use.mean) ?? "",
        csvNumber(use.p90) ?? "", p.hold, p.reorder_at ?? "", st.service_level, st.repairable ? "" : st.lead_time_days,
        st.repairable ? "" : st.review_days, st.repairable ? "yes" : "no", st.turnaround_days ?? "",
        i === 0 ? s.usable_on_hand : "", i === 0 ? csvNumber(st.risk_at_stock) : "", st.unit_cost ?? "",
        st.unit_cost != null ? csvNumber(p.hold * st.unit_cost) : ""]);
    });
  }
  return sheetCsv(rows);
}

// When to reorder, as the tile and the table by period say it: "one for one" where the stock is reordered as
// each is used (a reorder level equal to the hold would read as always ordering), else the level. "—" unknown.
export function reorderText(hold, reorderAt, review) {
  if (reorderAt == null) return "—";
  return !review && hold > 0 && reorderAt >= hold ? "one for one" : formatNumber(reorderAt);
}
// The same as a rule beside the number, in the plan's file.
const reorderRule = (p, sp) => (sp.repairable ? "each failed one goes for repair" : p.reorder_at == null || !(p.hold > 0) ? ""
  : reorderText(p.hold, p.reorder_at, sp.review) === "one for one" ? "one for one: order each as it's used" : "order when stock falls to reorder_at");

// The periods where the stock to hold or when to reorder changes, the first always: five years by month is
// sixty rows, most the same as the one above.
export const stockSteps = (rows = []) => rows.filter((p, i) => !i || p.hold !== rows[i - 1].hold || p.reorder_at !== rows[i - 1].reorder_at);

// The fleet's headline hold: "2", or "2 → 3" when a later period needs more
// (the server's hold_rising), so the card agrees with the table by period.
export function holdText(sp) {
  if (!sp || sp.hold == null) return "—";
  const now = formatNumber(sp.hold);
  return sp.hold_rising ? `${now} → ${formatNumber(sp.hold_rising.hold)}` : now;
}

// What a shared answer was worked out for, as nobody there can see the settings: "Lead time 1 month",
// "Repaired and returned in 2 months", with the review, the parts a failure takes and the price each.
export function sparesTermsText(sp, periodLabel = "periods") {
  const word = String(periodLabel || "periods").replace(/s$/i, "");
  const span = (v) => `${formatNumber(v, { sig: 6 })} ${word}${Number(v) === 1 ? "" : "s"}`;
  return [
    sp.repairable ? (sp.turnaround != null ? `Failed ones are repaired and come back in ${span(sp.turnaround)}` : "Failed ones are repaired and come back")
      : sp.lead_time != null ? `Lead time ${span(sp.lead_time)}` : null,
    sp.review > 0 ? `stock reviewed every ${span(sp.review)}` : null,
    sp.per_failure > 1 ? `${formatNumber(sp.per_failure)} parts a failure` : null,
    sp.unit_cost != null ? `${formatCost(sp.unit_cost, undefined, { sig: 6 })} each` : null,
  ].filter(Boolean).join(" · ");
}

// What the hold costs, at the cost each: "$840", or "$0 → $1,680" when a later period needs more
// (beside "0 → 4", "$0" alone read as the price of the four).
export function holdCostText(sp) {
  if (sp?.unit_cost == null || sp.hold == null) return "";
  const cost = (n) => formatCost(n * sp.unit_cost, undefined, { sig: 6 });
  return sp.hold_rising ? `${cost(sp.hold)} → ${cost(sp.hold_rising.hold)}` : cost(sp.hold);
}

// Under the hold: "3 from quarter 2" (one step up) or "3 by quarter 5" (more
// than one; the table by period has each). Empty when the need doesn't rise.
export function risingText(sp, periodLabel = "periods") {
  const r = sp?.hold_rising;
  if (!r) return "";
  const word = String(periodLabel || "periods").replace(/s$/i, "");
  const how = r.peak_period === r.from_period ? "from" : "by";
  return `${formatNumber(r.hold)} ${how} ${word} ${r.peak_period}`;
}

// A fleet's replacement-part plan: one row per period, and on the first the
// answer for the whole forecast (its demand, what to order now and to buy).
// today (ISO): each period's first day, last, for a plan to be read by date.
export function fleetSparesCsv(sp, { fleet = "", periodLabel = "periods", today = "" } = {}) {
  if (!sp || sp.status !== "ok") return "";
  const y = sp.year || {};
  const rows = [["fleet", "period", "hold", "reorder_at", "expected_demand", "service_level",
    `lead_time_${periodLabel}`, `review_${periodLabel}`, "per_failure", "repairable", `turnaround_${periodLabel}`,
    "unit_cost", "hold_cost", "horizon_demand_mean", "horizon_demand_p95", "horizon_planned", "order_now",
    "buy_for_horizon", "buy_high_case", "period_start", "reorder_rule"]];
  (sp.per_period || []).forEach((p, i) => {
    const first = i === 0;
    rows.push([fleet, p.period, p.hold, p.reorder_at ?? "", csvNumber(p.expected_demand), sp.service_level,
      sp.lead_time ?? "", sp.review ?? "", sp.per_failure, sp.repairable ? "yes" : "no", sp.turnaround ?? "",
      sp.unit_cost ?? "", sp.unit_cost != null ? csvNumber(p.hold * sp.unit_cost) : "",
      first ? csvNumber(y.mean) ?? "" : "", first ? y.high ?? y.p90 ?? "" : "", first ? csvNumber(y.planned) ?? "" : "",
      first ? y.order_now ?? "" : "", first ? y.buy ?? "" : "", first ? y.buy_high_case ?? "" : "",
      periodStart(today, periodLabel, i)?.toISOString().slice(0, 10) ?? "", reorderRule(p, sp)]);
  });
  return toCsv(rows);
}

// The demand over the whole forecast, as a figure and what goes under it: "≈ 2.4", and "over 12
// months · 1–4 · 90% two-sided · 1.4 failures + 1 planned". The range is the 5th to the 95th
// percentile, its level said beside it like every other range. chanceOnly: said when the forecast's
// own range allows for the fit too, so two 90% ranges on one page aren't taken for the same one.
// fromToday: the forecast starts later and this counts from today, so its 98 isn't the forecast's 98.7.
export function yearParts(y, { chanceOnly = false, fromToday = false } = {}) {
  if (!y || y.mean == null) return { value: "—", detail: "" };
  const span = `over ${y.periods} ${String(y.period_label || "periods").replace(/s$/i, "")}${y.periods === 1 ? "" : "s"}${fromToday ? " from today" : ""}`;
  const range = `${formatNumber(y.low ?? y.p10)}–${formatNumber(y.high ?? y.p90)} · ${y.low != null ? levelPct(y.level) : "80%"} two-sided${chanceOnly ? ", chance only" : ""}`;
  const split = y.planned > 0 ? `${formatNumber(y.failures, { sig: 3 })} failures + ${formatNumber(y.planned, { sig: 3 })} planned` : null;
  return { value: demandText(y.mean), detail: [span, range, split].filter(Boolean).join(" · ") };
}

// Save text as a file (CSV exports).
export function saveText(text, filename, type = "text/csv;charset=utf-8") {
  saveBlob(new Blob([text], { type }), filename);
}
// Save a blob the server sent as a file (an Excel export).
export function saveBlob(blob, filename) {
  save(blob, filename, { append: false, revokeAfterMs: null });
}
