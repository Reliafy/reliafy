import { test } from "node:test";
import assert from "node:assert/strict";
import { fleetForecastCsv } from "./fleetCsv.js";

// 12 Nov review: the forecast's Export CSV held "0.9999999999999997".
test("the forecast CSV has no floating-point noise: 4 significant figures", () => {
  const text = fleetForecastCsv({
    items: [{ id: "a", name: "Genset 1 belt", current_use: 0 }, { id: "b", name: "Genset 8 belt", current_use: 14000, rate: 2190 }],
    perItem: { a: { prob_any: 0.12345678, expected: 0.1234567 }, b: { prob_any: 0.9999999999999997, expected: 1.0000000000000002 } },
    defaultRate: 2190,
    forecast: { expected: 3.8812345, interval: [2, 6], per_period: [0.80123456, 0.9234567], per_period_interval: [[0, 2], [0, 3]] },
  });
  assert.ok(!/\d\.\d{5,}/.test(text), text);
  const lines = text.split("\n");
  assert.equal(lines[1], "Genset 1 belt,0,2190,0.1235,0.1235");
  assert.equal(lines[2], "Genset 8 belt,14000,2190,1,1");
  assert.ok(lines.includes("fleet_expected,3.881"));
  assert.ok(lines.includes("1,0.8012,0,2"));
});

test("a first-failures forecast's CSV has its years: failures and cost, with ranges", () => {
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

test("items with a count get a units column", () => {
  const text = fleetForecastCsv({
    items: [{ id: "a", name: "Shipped Jan", current_use: 6, count: 450 }, { id: "b", name: "Spare", current_use: 0 }],
    perItem: { a: { prob_any: 0.25, expected: 112.5 } }, defaultRate: 1, forecast: {},
  });
  const lines = text.split("\n");
  assert.equal(lines[0], "item,units,current_use,rate_per_period,prob_any_failure,expected_failures");
  assert.equal(lines[1], "Shipped Jan,450,6,1,0.25,112.5");
  assert.equal(lines[2], "Spare,1,0,1,,");
});

test("the export says how each item's expected failures were worked out", () => {
  const items = [{ id: "a", name: "A", current_use: 1 }];
  const sim = fleetForecastCsv({ items, perItem: {}, forecast: { expected: 1, interval: [0, 2], per_item_method: "simulated", per_item_sims: 2000 } });
  assert.match(sim, /expected_failures_method,simulated,runs,2000/);
  const exact = fleetForecastCsv({ items, perItem: {}, forecast: { expected: 1, interval: [0, 2], per_item_method: "exact" } });
  assert.match(exact, /expected_failures_method,exact($|\r?\n)/);
});

test("the export stands on its own: start, period dates, model and when it was made", () => {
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

test("a warranty forecast's CSV says the limit its failures were counted up to", () => {
  const forecast = { expected: 6.5, interval: [3, 11], period_label: "months" };
  const lines = fleetForecastCsv({ forecast, warranty: { periods: 12, use: "", unit: "Months" } }).split("\n");
  assert.ok(lines.includes("warranty_limit,12,months"));
  assert.ok(!lines.some((l) => l.startsWith("warranty_limit_use")));
  assert.ok(fleetForecastCsv({ forecast, warranty: { periods: null, use: 20000, unit: "km" } }).split("\n").includes("warranty_limit_use,20000,km"));
  assert.ok(!fleetForecastCsv({ forecast }).includes("warranty"));
});

test("the export says what its use, rates and costs are in", () => {
  const cost = { failures: { expected: 1, interval: [0, 3] }, cost: { expected: 100, interval: [0, 300] } };
  const forecast = { expected: 1, interval: [0, 3], period_label: "months", strategy: { kind: "first_failures", total: cost, per_period: [] } };
  const lines = fleetForecastCsv({ forecast, unit: "Hours", currency: "€" }).split("\n");
  assert.ok(lines.includes("use_unit,Hours,rate_unit,Hours per month"));
  assert.ok(lines.includes("cost_unit,€"));
  const bare = fleetForecastCsv({ forecast: { expected: 1, interval: [0, 3] } });
  assert.ok(!/use_unit|cost_unit/.test(bare));
});
