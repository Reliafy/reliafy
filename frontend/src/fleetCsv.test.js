import { test } from "node:test";
import assert from "node:assert/strict";
import { toCsv } from "./csv.js";
import { fleetForecastCsv, fleetForecastTableRows, fleetForecastTables } from "./fleetCsv.js";

const table = (args, title) => fleetForecastTables(args).find((t) => t.title === title)?.rows;
const about = (args, name) => table(args, "About this forecast").find((r) => r[0] === name)?.[1];
const block = (e, lo, hi) => ({ expected: e, interval: [lo, hi] });

// 12 Nov review: the forecast's Export CSV held "0.9999999999999997".
test("the forecast CSV has no floating-point noise: 4 significant figures", () => {
  const args = {
    items: [{ id: "a", name: "Genset 1 belt", current_use: 0 }, { id: "b", name: "Genset 8 belt", current_use: 14000, rate: 2190 }],
    perItem: { a: { prob_any: 0.12345678, expected: 0.1234567 }, b: { prob_any: 0.9999999999999997, expected: 1.0000000000000002 } },
    defaultRate: 2190,
    forecast: { expected: 3.8812345, interval: [2, 6], per_period: [0.80123456, 0.9234567], per_period_interval: [[0, 2], [0, 3]] },
  };
  assert.ok(!/\d\.\d{5,}/.test(fleetForecastCsv(args)));
  // The chance as a number, and beside it as the page says it: a rounded 1 isn't certain.
  assert.deepEqual(table(args, "Items").slice(1), [
    ["Genset 1 belt", 0, 2190, 0.1235, "12%", 0.1235],
    ["Genset 8 belt", 14000, 2190, 1, ">99%", 1],
  ]);
  assert.deepEqual(table(args, "Whole horizon"), [["Failures, expected", "Failures, 5% (low)", "Failures, 95% (high)"], [3.881, 2, 6]]);
});

test("the file starts as scripts know it, then has the tables under plain headings", () => {
  const forecast = { expected: 3, interval: [1, 5], periods: 2, period_label: "months", start_date: "2027-07-01",
    per_period: [1, 2], per_period_interval: [[0, 2], [0, 4]], interval_level: 0.9 };
  const lines = fleetForecastCsv({ items: [{ id: "a", name: "A", current_use: 0 }], perItem: { a: { prob_any: 0.5, expected: 0.7 } }, defaultRate: 5, forecast }).split("\n");
  assert.deepEqual(lines.slice(0, 8), [
    "item,current_use,rate_per_period,prob_any_failure,expected_failures", "A,0,5,0.5,0.7", "",
    "fleet_expected,3", "interval_p5,1,interval_p95,5", "", "period,expected,p5,p95,from,to", "1,1,0,2,2027-07-01,2027-07-31",
  ]);
  const plain = lines.indexOf('"The same forecast under plain headings, with units"');
  assert.ok(plain > lines.findIndex((l) => l.startsWith("exported_at,")));
  assert.deepEqual(lines.slice(plain + 1, plain + 5), [
    "", "Month by month", 'Month,First day,Last day,"Failures, expected","Failures, 5% (low)","Failures, 95% (high)"', "1,2027-07-01,2027-07-31,1,0,2",
  ]);
  // The file for a spreadsheet is those tables alone.
  const alone = toCsv(fleetForecastTableRows({ items: [{ id: "a", name: "A", current_use: 0 }], perItem: { a: { prob_any: 0.5, expected: 0.7 } }, defaultRate: 5, forecast })).split("\n");
  assert.equal(alone[0], "Month by month");
  assert.deepEqual(alone.slice(0, 8), lines.slice(plain + 2, plain + 10));
  assert.ok(!alone.some((l) => /_p5|per_period|fleet_expected/.test(l)));
  // Each table: an empty line, its name, then its headings.
  const at = lines.indexOf("Items");
  assert.equal(lines[at - 1], "");
  assert.match(lines[at + 1], /^Item,Current use,Use per month,/);
  for (const { rows, title } of fleetForecastTables({ forecast })) {
    assert.ok(rows.every((r) => r.length === rows[0].length), title);
  }
});

test("a forecast at 80% names its ends 10% and 90%, and one within a warranty counts returns", () => {
  const heads = (f) => table({ forecast: { expected: 1, interval: [0, 3], ...f } }, "Whole horizon")[0];
  assert.deepEqual(heads({ interval_level: 0.8 }), ["Failures, expected", "Failures, 10% (low)", "Failures, 90% (high)"]);
  assert.deepEqual(heads({ interval_level: "P10–P90" }), ["Failures, expected", "Failures, 10% (low)", "Failures, 90% (high)"]);
  assert.deepEqual(heads({ out_of_warranty: 2 }), ["Returns, expected", "Returns, 5% (low)", "Returns, 95% (high)"]);
});

test("a first-failures forecast's CSV has its years: failures and cost, with ranges", () => {
  const row = (e, lo, hi) => ({ failures: block(e, lo, hi), planned: block(0, 0, 0), parts: block(e, lo, hi),
                                cost: block(e * 100, lo * 100, hi * 100) });
  const args = {
    currency: "€", forecast: {
      expected: 9.5, interval: [7, 12], period_label: "months", method: "single",
      strategy: { kind: "first_failures", total: row(9.5, 7, 12), per_period: [{ period: 1, ...row(1, 0, 3) }],
                  yearly: [{ year: 1, from_period: 1, to_period: 12, ...row(6.2, 4, 8) },
                           { year: 2, from_period: 13, to_period: 24, ...row(3.3, 1, 6) }] },
    },
  };
  assert.equal(about(args, "Counting"), "First failures only");
  assert.deepEqual(table(args, "Year by year"), [
    ["Year", "First month", "Last month", "Failures, expected", "Failures, 5% (low)", "Failures, 95% (high)",
     "Cost (€), expected", "Cost (€), 5% (low)", "Cost (€), 95% (high)"],
    [1, 1, 12, 6.2, 4, 8, 620, 400, 800],
    [2, 13, 24, 3.3, 1, 6, 330, 100, 600],
  ]);
  assert.deepEqual(table(args, "Whole horizon")[1], [9.5, 7, 12, 950, 700, 1200]);
});

test("items with a count get a units column, and use carries its unit", () => {
  const rows = table({
    items: [{ id: "a", name: "Shipped Jan", current_use: 6, count: 450 }, { id: "b", name: "Spare", current_use: 0 }],
    perItem: { a: { prob_any: 0.25, expected: 112.5 } }, defaultRate: 1, unit: "Months", forecast: { period_label: "months" },
  }, "Items");
  assert.deepEqual(rows, [
    ["Item", "Units", "Current use (Months)", "Use per month (Months)", "Chance of failure (0 to 1)", "Chance of failure, as shown", "Failures, expected"],
    ["Shipped Jan", 450, 6, 1, 0.25, "25%", 112.5],
    ["Spare", 1, 0, 1, "", "", ""],
  ]);
});

test("a repairable forecast's items carry their next service and the chance of failing before it", () => {
  const rows = table({ repairable: true, unit: "km", fields: [{ name: "load", label: "Load (t)" }], covariateDefault: () => 4,
    items: [{ id: "a", name: "A", current_use: 6, next_service_at: 900 }], perItem: { a: { prob_before_service: 0.123456 } } }, "Items");
  assert.deepEqual(rows[0].slice(3), ["Load (t)", "Chance of failure (0 to 1)", "Chance of failure, as shown", "Failures, expected",
    "Next service at (km)", "Chance of failure before service (0 to 1)"]);
  assert.deepEqual(rows[1].slice(3), [4, "", "", "", 900, 0.1235]);
});

test("the export says how each item's figures were worked out", () => {
  const forecast = { expected: 1, interval: [0, 2], per_item_method: "simulated", per_item_sims: 2000 };
  assert.equal(about({ forecast }, "Each item's figures"), "Simulated");
  assert.equal(about({ forecast }, "Simulated runs"), 2000);
  const exact = { forecast: { ...forecast, per_item_method: "exact" } };
  assert.equal(about(exact, "Each item's figures"), "Exact, given the model");
  assert.equal(about(exact, "Simulated runs"), undefined);
});

test("the export stands on its own: start, period dates, model and when it was made", () => {
  const forecast = {
    expected: 5.63, interval: [2.95, 9], periods: 4, period_label: "quarters", start_date: "2027-07-01",
    model_name: "Network pump", model_id: "m1", method: "renewals", interval_level: 0.9,
    per_period: [1.4, 1.4, 1.4, 1.43], per_period_interval: [[0, 3], [0, 3], [0, 3], [0, 3]],
    strategy: { kind: "first_failures", total: {}, per_period: [{ period: 1, failures: block(1.4, 0, 3) }],
                yearly: [{ year: 1, from_period: 1, to_period: 4, failures: block(5.63, 3, 9) }] },
  };
  const args = { forecast, name: "Pump budget", exportedAt: new Date(Date.UTC(2026, 11, 6, 3, 0)) };
  assert.deepEqual(table(args, "Quarter by quarter")[1], [1, "2027-07-01", "2027-09-30", 1.4, 0, 3]);
  assert.deepEqual(table(args, "Year by year")[1], [1, 1, 4, "2027-07-01", "2028-06-30", 5.63, 3, 9]);
  assert.deepEqual(table(args, "About this forecast"), [
    ["Forecast", "Pump budget"], ["Model", "Network pump"], ["Model id", "m1"], ["First day", "2027-07-01"], ["Last day", "2028-06-30"],
    ["Length (quarters)", 4], ["Counting", "Failed items are replaced"], ["Low to high range", "90% two-sided"],
    ["Exported at", "2026-12-06T03:00:00.000Z"],
  ]);
});

test("a warranty forecast's CSV says the limit its failures were counted up to", () => {
  const forecast = { expected: 6.5, interval: [3, 11], period_label: "months", out_of_warranty: 1 };
  const months = { forecast, warranty: { periods: 12, use: "", unit: "Months" } };
  assert.equal(about(months, "Warranty limit (months)"), 12);
  assert.equal(table(months, "About this forecast").filter((r) => r[0].startsWith("Warranty")).length, 1);
  assert.equal(about({ forecast, warranty: { periods: null, use: 20000, unit: "km" } }, "Warranty limit (km)"), 20000);
  assert.ok(!fleetForecastCsv({ forecast }).includes("Warranty"));
});

test("the export says what its use and costs are in", () => {
  const cost = { failures: block(1, 0, 3), cost: block(100, 0, 300) };
  const forecast = { expected: 1, interval: [0, 3], period_label: "months", strategy: { kind: "first_failures", total: cost, per_period: [] } };
  assert.equal(about({ forecast, unit: "Hours", currency: "€" }, "Use is in"), "Hours");
  assert.equal(about({ forecast, unit: "Hours", currency: "€" }, "Cost is in"), "€");
  assert.ok(!/Use is in|Cost is in/.test(fleetForecastCsv({ forecast: { expected: 1, interval: [0, 3] } })));
});

// The same facts where a script reads them: the headings and their order have to stay.

test("as scripts read it: a first-failures forecast's CSV has its years: failures and cost, with ranges", () => {
  const block = (e, lo, hi) => ({ expected: e, interval: [lo, hi] });
  const row = (e, lo, hi) => ({ failures: block(e, lo, hi), planned: block(0, 0, 0), parts: block(e, lo, hi),
                                cost: block(e * 100, lo * 100, hi * 100) });
  const text = fleetForecastCsv({
    items: [], forecast: {
      expected: 9.5, interval: [7, 12],
      strategy: { kind: "first_failures", total: row(9.5, 7, 12), per_period: [{ period: 1, ...row(1, 0, 3) }],
                  yearly: [{ year: 1, from_period: 1, to_period: 12, ...row(6.2, 4, 8) },
                           { year: 2, from_period: 13, to_period: 24, ...row(3.3, 1, 6) }] },
    },
  });
  const lines = text.split("\n");
  assert.ok(lines.includes("strategy,first_failures"));
  assert.ok(lines.includes("year,from_period,to_period,failures,failures_p5,failures_p95,cost,cost_p5,cost_p95"));
  assert.ok(lines.includes("1,1,12,6.2,4,8,620,400,800"));
  assert.ok(lines.includes("2,13,24,3.3,1,6,330,100,600"));
});

test("as scripts read it: items with a count get a units column", () => {
  const text = fleetForecastCsv({
    items: [{ id: "a", name: "Shipped Jan", current_use: 6, count: 450 }, { id: "b", name: "Spare", current_use: 0 }],
    perItem: { a: { prob_any: 0.25, expected: 112.5 } }, defaultRate: 1, forecast: {},
  });
  const lines = text.split("\n");
  assert.equal(lines[0], "item,units,current_use,rate_per_period,prob_any_failure,expected_failures");
  assert.equal(lines[1], "Shipped Jan,450,6,1,0.25,112.5");
  assert.equal(lines[2], "Spare,1,0,1,,");
});

test("as scripts read it: the export says how each item's expected failures were worked out", () => {
  const items = [{ id: "a", name: "A", current_use: 1 }];
  const sim = fleetForecastCsv({ items, perItem: {}, forecast: { expected: 1, interval: [0, 2], per_item_method: "simulated", per_item_sims: 2000 } });
  assert.match(sim, /expected_failures_method,simulated,runs,2000/);
  const exact = fleetForecastCsv({ items, perItem: {}, forecast: { expected: 1, interval: [0, 2], per_item_method: "exact" } });
  assert.match(exact, /expected_failures_method,exact($|\r?\n)/);
});

test("as scripts read it: the export stands on its own: start, period dates, model and when it was made", () => {
  const forecast = {
    expected: 5.63, interval: [2.95, 9], periods: 4, period_label: "quarters", start_date: "2027-07-01",
    model_name: "Network pump", model_id: "m1", method: "renewals", interval_level: 0.9,
    per_period: [1.4, 1.4, 1.4, 1.43], per_period_interval: [[0, 3], [0, 3], [0, 3], [0, 3]],
    strategy: { kind: "first_failures", total: {}, per_period: [{ period: 1, failures: { expected: 1.4, interval: [0, 3] } }],
                yearly: [{ year: 1, from_period: 1, to_period: 4, failures: { expected: 5.63, interval: [3, 9] } }] },
  };
  const text = fleetForecastCsv({ items: [], forecast, name: "Pump budget", exportedAt: new Date(Date.UTC(2026, 11, 6, 3, 0)) });
  assert.match(text, /period,expected,p5,p95,from,to\n1,1\.4,0,3,2027-07-01,2027-09-30/);
  assert.match(text, /\n1,1\.4,0,3,2027-07-01,2027-09-30\n/);
  assert.match(text, /year,from_period,to_period,failures,failures_p5,failures_p95,from,to\n1,1,4,5\.63,3,9,2027-07-01,2028-06-30/);
  assert.match(text, /forecast,Pump budget/);
  assert.match(text, /model,Network pump,model_id,m1/);
  assert.match(text, /start_date,2027-07-01,periods,4,period,quarters/);
  assert.match(text, /horizon,2027-07-01,2028-06-30/);
  assert.match(text, /exported_at,2026-12-06T03:00:00\.000Z/);
});

test("as scripts read it: a warranty forecast's CSV says the limit its failures were counted up to", () => {
  const forecast = { expected: 6.5, interval: [3, 11], period_label: "months" };
  const lines = fleetForecastCsv({ forecast, warranty: { periods: 12, use: "", unit: "Months" } }).split("\n");
  assert.ok(lines.includes("warranty_limit,12,months"));
  assert.ok(!lines.some((l) => l.startsWith("warranty_limit_use")));
  assert.ok(fleetForecastCsv({ forecast, warranty: { periods: null, use: 20000, unit: "km" } }).split("\n").includes("warranty_limit_use,20000,km"));
  assert.ok(!fleetForecastCsv({ forecast }).includes("warranty_limit"));
});

test("as scripts read it: the export says what its use, rates and costs are in", () => {
  const cost = { failures: { expected: 1, interval: [0, 3] }, cost: { expected: 100, interval: [0, 300] } };
  const forecast = { expected: 1, interval: [0, 3], period_label: "months", strategy: { kind: "first_failures", total: cost, per_period: [] } };
  const lines = fleetForecastCsv({ forecast, unit: "Hours", currency: "€" }).split("\n");
  assert.ok(lines.includes("use_unit,Hours,rate_unit,Hours per month"));
  assert.ok(lines.includes("cost_unit,€"));
  const bare = fleetForecastCsv({ forecast: { expected: 1, interval: [0, 3] } });
  assert.ok(!/use_unit|cost_unit/.test(bare));
});
