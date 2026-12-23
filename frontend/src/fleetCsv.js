// A fleet forecast as CSV. The first table starts in the first cell, so a spreadsheet or a script can use
// the file as it is: the forecast period by period. The others follow, each under a line with its name: the
// whole horizon, by year, the items, and about this forecast. Every heading carries its unit. Numbers are
// rounded like the screen (csvNumber: 4 significant figures); the inputs the user typed (current use, rates)
// are kept as typed.
import { csvNumber, toCsv } from "./csv.js";
import { formatFailureChance } from "./format.js";
import { rangeLevelText } from "./levels.js";
import { periodBounds } from "./fleetPeriods.js";

const n = (v) => csvNumber(v) ?? "";
const set = (v) => v != null && v !== "";
const COUNTING = { renewals: "Failed items are replaced", single: "First failures only", first_failures: "First failures only", repairable: "Repaired and kept in use" };

// A forecast's own words for its figures: "Failures, expected", "Failures, 5% (low)", "Failures, 95% (high)",
// and the cells under them for one block of the strategy.
function measures(forecast, { returns, currency }) {
  const st = forecast.strategy;
  const countsOnly = !st || ["first_failures", "repairable"].includes(st.kind);
  const tail = csvNumber((100 - parseFloat(rangeLevelText(forecast.interval_level))) / 2);
  const list = [["failures", returns ? "Returns" : "Failures"],
                ...(countsOnly ? [] : [["planned", "Planned replacements"], ["parts", "Parts"]]),
                ...(st?.total?.cost ? [["cost", currency ? `Cost (${currency})` : "Cost"]] : [])];
  return {
    head: list.flatMap(([, name]) => [`${name}, expected`, `${name}, ${tail}% (low)`, `${name}, ${100 - tail}% (high)`]),
    cells: (r) => list.flatMap(([key]) => [n(r[key]?.expected), n(r[key]?.interval?.[0]), n(r[key]?.interval?.[1])]),
  };
}

// The file's tables: [{ title, rows }], rows[0] the headings. The one to use as it is comes first.
export function fleetForecastTables({ items = [], perItem = {}, fields = [], defaultRate, covariateDefault = () => "",
                                      forecast = {}, repairable = false, name = "", unit = "", currency = "", warranty = null, exportedAt = new Date() }) {
  // With a warranty limit applied, the failures counted are the returns under warranty.
  const returns = forecast.out_of_warranty != null;
  const label = forecast.period_label || "periods";
  const word = label.replace(/s$/i, "").toLowerCase();
  const Word = word[0].toUpperCase() + word.slice(1);
  const u = unit ? ` (${unit})` : "";
  const st = forecast.strategy;
  const { head, cells } = measures(forecast, { returns, currency });
  // First and last day, from the forecast's start (none for a period with no calendar length, such as cycles).
  const dated = !!periodBounds(forecast.start_date, label, 1);
  const dateHead = dated ? ["First day", "Last day"] : [];
  const days = (from, to = from) => (dated ? periodBounds(forecast.start_date, label, from, to) || ["", ""] : []);
  const tables = [];

  // The strategy's periods, or the plain counts where a forecast has none. They're the same failures.
  const periods = st?.per_period?.length ? st.per_period
    : (forecast.per_period || []).map((v, i) => ({ period: i + 1, failures: { expected: v, interval: forecast.per_period_interval?.[i] } }));
  if (periods.length) {
    tables.push({ title: `${Word} by ${word}`, rows: [[Word, ...dateHead, ...head], ...periods.map((r) => [r.period, ...days(r.period), ...cells(r)])] });
  }
  if (forecast.expected != null) {
    const whole = { ...st?.total, failures: { expected: forecast.expected, interval: forecast.interval } };
    tables.push({ title: "Whole horizon", rows: [[...dateHead, ...head], [...days(1, forecast.periods || periods.length || 1), ...cells(whole)]] });
  }
  if (st?.yearly?.length) {
    tables.push({ title: "Year by year", rows: [["Year", `First ${word}`, `Last ${word}`, ...dateHead, ...head],
      ...st.yearly.map((y) => [y.year, y.from_period, y.to_period, ...days(y.from_period, y.to_period), ...cells(y)])] });
  }

  if (items.length) {
    // A Units column only when an item stands for many identical units.
    const counted = items.some((it) => Number(it.count) > 1);
    tables.push({ title: "Items", rows: [
      ["Item", ...(counted ? ["Units"] : []), `Current use${u}`, `Use per ${word}${u}`, ...fields.map((f) => f.label || f.name),
       // The chance as a number to calculate with, and as the page writes it: a rounded 1 isn't certain.
       "Chance of failure (0 to 1)", "Chance of failure, as shown", `${returns ? "Returns" : "Failures"}, expected`,
       ...(repairable ? [`Next service at${u}`, "Chance of failure before service (0 to 1)"] : [])],
      ...items.map((it) => {
        const r = perItem[it.id] || {};
        return [it.name, ...(counted ? [it.count ?? 1] : []), it.current_use, it.rate ?? defaultRate,
                ...fields.map((f) => r.covariates?.[f.name] ?? it.covariates?.[f.name] ?? covariateDefault(f) ?? ""),
                n(r.prob_any), r.prob_any == null ? "" : formatFailureChance(r.prob_any), n(r.expected),
                ...(repairable ? [it.next_service_at ?? "", n(r.prob_before_service)] : [])];
      }),
    ] });
  }

  // What the file is, so it stands on its own: the forecast, its model, its window and when it was made.
  const simulated = forecast.per_item_method === "simulated";
  tables.push({ title: "About this forecast", rows: [
    ["Forecast", name || ""],
    ["Model", forecast.model_name || ""],
    ["Model id", forecast.model_id || ""],
    ["First day", forecast.start_date || ""],
    ...(dated ? [["Last day", periodBounds(forecast.start_date, label, 1, forecast.periods || periods.length || 1)[1]]] : []),
    [`Length (${label})`, forecast.periods ?? ""],
    ...(unit ? [["Use is in", unit]] : []),
    ...(st?.total?.cost && currency ? [["Cost is in", currency]] : []),
    ["Counting", COUNTING[forecast.method || (repairable ? "repairable" : "")] || forecast.method || ""],
    ...(st?.kind === "age" ? [["Strategy", "Replace at an age"], [`Replace at age${u}`, st.replace_at]]
      : st?.kind === "run_to_failure" ? [["Strategy", "Run to failure"]] : []),
    ["Low to high range", `${rangeLevelText(forecast.interval_level)} two-sided`],
    // The warranty limit the failures were counted up to: 6.5 within a 12-month warranty isn't 6.5 at any age.
    ...(set(warranty?.periods) ? [[`Warranty limit (${label})`, warranty.periods]] : []),
    ...(set(warranty?.use) ? [[`Warranty limit (${warranty.unit || "use"})`, warranty.use]] : []),
    ...(forecast.per_item_method ? [["Each item's figures", simulated ? "Simulated" : "Exact, given the model"]] : []),
    ...(simulated && forecast.per_item_sims ? [["Simulated runs", forecast.per_item_sims]] : []),
    ["Exported at", exportedAt instanceof Date ? exportedAt.toISOString() : String(exportedAt)],
  ] });
  return tables;
}

// The file's rows: the first table, then each other one after an empty line and its name.
export function fleetForecastRows(args) {
  return fleetForecastTables(args).flatMap(({ title, rows }, i) => (i === 0 ? rows : [[], [title], ...rows]));
}

export function fleetForecastCsv(args) {
  return toCsv(fleetForecastRows(args));
}
