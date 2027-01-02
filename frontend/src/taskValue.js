// The value of a scheduled task and a package's layered visits (TaskValue.jsx, PackageLayers.jsx; the
// server's task_value.py, RePyability's numbers). Labelled numbers only: no reading of them.
// Pure functions, tested beside it.

import { formatBound, formatExpected, expectedTitle, formatNumber } from "./format.js";
import { formatCost } from "./money.js";
import { formatDate } from "./dates.js";
import { every } from "./taskOptimise.js";

// The tiles for one failure mode's value (at most four, ResultSummary).
export function valueTiles(row, symbol) {
  if (!row || row.value == null) return [];
  const cost = (v) => formatCost(v, symbol);
  const range = row.range ? formatBound(row.value, { lower: row.range.lower, upper: row.range.upper },
    { side: "two", level: row.range.level, fmt: (v) => cost(v) }) : null;
  return [
    { label: "Value against not doing it", value: cost(row.value), hint: range || "No range: the model has no parameter bounds" },
    { label: "Failures avoided", value: formatExpected(row.failures_avoided), title: expectedTitle(row.failures_avoided),
      hint: `${formatExpected(row.failures_with)} with it, ${formatExpected(row.failures_without)} without` },
    { label: "Task's own cost", value: cost(row.task_cost), hint: `${formatNumber(row.count, { sig: 6 })} times` },
    { label: "Cost of failures without it", value: cost(row.cost_without), hint: `with it, all in: ${cost(row.cost_with)}` },
  ];
}

// The window the value is for, in words: "1 Dec 2026 to 30 Nov 2027".
export function windowText(w) {
  if (!w) return "";
  return `${formatDate(w.start)} to ${formatDate(w.end)}`;
}

// The note under the tiles: method, money basis and the range's basis. Never a reading.
export function valueNote(row, data) {
  const bits = [`Exact. ${data?.against || ""}`.trim(), `${data?.money || ""} ${windowText(data?.window)}.`.trim()];
  if (row?.range?.note) bits.push(row.range.note);
  return bits.filter(Boolean).join(" ");
}

// The details rows: costs used, the part's age and clock, each assumption.
export function valueDetails(row, symbol) {
  if (!row) return [];
  return [
    { label: "Planned replacement", value: formatCost(row.costs?.planned, symbol) },
    { label: "A failure", value: formatCost(row.costs?.unplanned, symbol) },
    { label: "Part's age today", value: `${formatNumber(row.age)} ${row.unit || ""}`.trim() },
    { label: "Clock", value: row.clock || "" },
    row.dates?.length ? { label: "First dates", value: row.dates.slice(0, 4).map((d) => formatDate(d)).join(", ") } : null,
  ].filter(Boolean);
}

// The body for /tasks/{id}/value: Optimise's body (bodyFor) and the window.
export function valueBody(optimiseBody, months) {
  const out = {};
  for (const k of ["failure_mode_id", "planned_cost", "unplanned_cost", "model_type", "model_id"]) {
    if (optimiseBody?.[k] !== undefined) out[k] = optimiseBody[k];
  }
  const n = Number(months);
  if (Number.isInteger(n) && n >= 1 && n <= 120) out.months = n;
  return out;
}

// ---- layered visits -------------------------------------------------------------------------------

// "every 2 months, the deep task every 4th visit"
export function patternText(interval, unit, ratio) {
  if (interval == null) return "No visits";
  const nth = Number(ratio) === 1 ? "every visit" : `every ${ratio}${ordinal(ratio)} visit`;
  return `${every(interval, unit)}, deep task ${nth}`;
}

function ordinal(n) {
  const k = Number(n);
  if (k % 100 >= 11 && k % 100 <= 13) return "th";
  return { 1: "st", 2: "nd", 3: "rd" }[k % 10] || "th";
}

// The tiles for a package's layered visits (at most four).
export function layerTiles(d, symbol) {
  if (!d?.best) return [];
  const cost = (v) => (v == null ? "—" : `${formatCost(v, symbol)} a year`);
  return [
    { label: "Now", value: cost(d.now?.cost_a_year), hint: patternText(d.now?.interval, d.unit, d.now?.ratio) + (d.now?.ratio_exact === false ? " (about)" : "") },
    { label: "Lowest long-run cost", value: cost(d.best.cost_a_year), hint: patternText(d.best.interval, d.unit, d.best.ratio) },
    { label: "Run both to failure", value: cost(d.run_to_failure_a_year), hint: "No visits" },
    { label: "Visit's own cost", value: formatCost(d.visit_cost, symbol), hint: "Charged once a visit" },
  ];
}

// The by-ratio table's rows: [k, interval text, cost a year text].
export function ratioRows(d, symbol) {
  return (d?.by_ratio || []).map((r) => ({
    ratio: r.ratio,
    interval: r.interval == null ? "No visits" : every(r.interval, d.unit),
    cost: r.cost_a_year == null ? "—" : `${formatCost(r.cost_a_year, symbol)} a year`,
    best: r.ratio === d.best?.ratio,
  }));
}
