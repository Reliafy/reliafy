// A fleet forecast as CSV: one row per item, the fleet's totals, then one row
// per period. Numbers are rounded like the screen (csvNumber: 4 significant
// figures); the inputs the user typed (current use, rates) are kept as typed.
import { csvNumber, toCsv } from "./csv.js";
import { periodBounds } from "./fleetPeriods.js";

export function fleetForecastCsv({ items = [], perItem = {}, fields = [], defaultRate, covariateDefault = () => "",
                                   forecast = {}, repairable = false, name = "", unit = "", currency = "", warranty = null, exportedAt = new Date() }) {
  const n = csvNumber;
  // A Units column only when an item stands for many identical units.
  const counted = items.some((it) => Number(it.count) > 1);
  const header = ["item", ...(counted ? ["units"] : []), "current_use", "rate_per_period", ...fields.map((f) => f.name),
                  "prob_any_failure", "expected_failures"];
  if (repairable) header.push("next_service_at", "prob_failure_before_service");
  const rows = [header, ...items.map((it) => {
    const r = perItem[it.id] || {};
    const row = [it.name, ...(counted ? [it.count ?? 1] : []), it.current_use, it.rate ?? defaultRate,
                 ...fields.map((f) => r.covariates?.[f.name] ?? it.covariates?.[f.name] ?? covariateDefault(f) ?? ""),
                 n(r.prob_any) ?? "", n(r.expected) ?? ""];
    if (repairable) row.push(it.next_service_at ?? "", n(r.prob_before_service) ?? "");
    return row;
  })];
  rows.push([]);
  rows.push(["fleet_expected", n(forecast.expected) ?? ""]);
  rows.push(["interval_p5", n(forecast.interval?.[0]) ?? "", "interval_p95", n(forecast.interval?.[1]) ?? ""]);
  // The warranty limit the failures were counted up to: 6.5 within a 12-month warranty isn't 6.5 at any age.
  const set = (v) => v != null && v !== "";
  if (set(warranty?.periods)) rows.push(["warranty_limit", warranty.periods, forecast.period_label || "periods"]);
  if (set(warranty?.use)) rows.push(["warranty_limit_use", warranty.use, warranty.unit || ""]);
  // How each item's expected_failures was worked out: exact, or simulated with its runs.
  if (forecast.per_item_method) {
    rows.push(["expected_failures_method", forecast.per_item_method,
               ...(forecast.per_item_method === "simulated" && forecast.per_item_sims ? ["runs", forecast.per_item_sims] : [])]);
  }
  // Each period's first and last day, from the forecast's start (none for a period
  // with no calendar length, such as cycles).
  const label = forecast.period_label || "periods";
  const dates = (from, to = from) => periodBounds(forecast.start_date, label, from, to) || ["", ""];
  const dated = !!periodBounds(forecast.start_date, label, 1);
  const dateHead = dated ? ["from", "to"] : [];
  const dateCells = (from, to) => (dated ? dates(from, to) : []);
  if (forecast.per_period_interval) {
    rows.push([]);
    rows.push(["period", "expected", "p5", "p95", ...dateHead]);
    (forecast.per_period || []).forEach((v, i) =>
      rows.push([i + 1, n(v), n(forecast.per_period_interval[i]?.[0]) ?? "", n(forecast.per_period_interval[i]?.[1]) ?? "",
                 ...dateCells(i + 1)]));
  }
  // The strategy: failures (renewals forecasts: also planned replacements and
  // parts) and cost, per period and per year, each with its 90% range, for a
  // budget sheet. First-failures and repairable forecasts count failures only.
  const st = forecast.strategy;
  if (st && Array.isArray(st.per_period)) {
    const counts = st.kind === "first_failures" || st.kind === "repairable";
    const keys = [...(counts ? ["failures"] : ["failures", "planned", "parts"]), ...(st.total?.cost ? ["cost"] : [])];
    const head = keys.flatMap((k) => [k, `${k}_p5`, `${k}_p95`]);
    const cells = (r) => keys.flatMap((k) => [n(r[k]?.expected) ?? "", n(r[k]?.interval?.[0]) ?? "",
                                               n(r[k]?.interval?.[1]) ?? ""]);
    rows.push([]);
    rows.push(["strategy", st.kind, ...(st.kind === "age" ? ["replace_at", st.replace_at] : [])]);
    rows.push(["period", ...head, ...dateHead]);
    st.per_period.forEach((r) => rows.push([r.period, ...cells(r), ...dateCells(r.period)]));
    if (Array.isArray(st.yearly) && st.yearly.length) {
      rows.push([]);
      rows.push(["year", "from_period", "to_period", ...head, ...dateHead]);
      st.yearly.forEach((y) => rows.push([y.year, y.from_period, y.to_period, ...cells(y), ...dateCells(y.from_period, y.to_period)]));
    }
  }
  // What the file is, so it stands on its own: the forecast, its model, its window and when it was made.
  rows.push([]);
  rows.push(["forecast", name || ""]);
  rows.push(["model", forecast.model_name || "", "model_id", forecast.model_id || ""]);
  rows.push(["start_date", forecast.start_date || "", "periods", forecast.periods ?? "", "period", label]);
  // What the figures above are in: use, the rate it builds up at, and money.
  if (unit) rows.push(["use_unit", unit, "rate_unit", `${unit} per ${label.replace(/s$/i, "")}`]);
  if (st?.total?.cost && currency) rows.push(["cost_unit", currency]);
  if (dated) rows.push(["horizon", ...dates(1, forecast.periods || 1)]);
  rows.push(["counting", forecast.method || (repairable ? "repairable" : ""), "interval_level", forecast.interval_level ?? ""]);
  rows.push(["exported_at", exportedAt instanceof Date ? exportedAt.toISOString() : String(exportedAt)]);
  return toCsv(rows);
}
