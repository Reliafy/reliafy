import { test } from "node:test";
import assert from "node:assert/strict";
import { COUNT_AXIS_FLOOR, chartBars, countAxisRange, firstPeriodsParts, firstYear, periodBands, periodRows, rangeText } from "./fleetStrategy.js";
import { fleetForecastCsv } from "./fleetCsv.js";

const st = { per_period: [9, 8, 10, 7].map((p) => ({ parts: { expected: p } })) };

test("the first quarter's parts, in the forecast's periods", () => {
  assert.deepEqual(firstPeriodsParts(st, "months"), { periods: 3, parts: 27 });
  assert.deepEqual(firstPeriodsParts(st, "quarters"), { periods: 1, parts: 9 });
  assert.equal(firstPeriodsParts(st, "years"), null);
  assert.equal(firstPeriodsParts({ per_period: st.per_period.slice(0, 2) }, "months"), null);
});

test("rangeText formats both ends", () => {
  assert.equal(rangeText({ interval: [44, 54] }), "44–54");
  assert.equal(rangeText({ interval: [1000, 2000] }, (v) => `$${v}`), "$1000–$2000");
  assert.equal(rangeText({}), null);
});

test("the forecast CSV carries the strategy's periods and years, with ranges", () => {
  const b = (e, lo, hi) => ({ expected: e, interval: [lo, hi] });
  const row = { failures: b(1, 0, 3), planned: b(8, 7, 9), parts: b(9, 7, 11), cost: b(34000, 20000, 50000) };
  const csv = fleetForecastCsv({
    items: [], forecast: { expected: 9.2, interval: [5, 14], strategy: {
      kind: "age", replace_at: 2000, per_period: [{ period: 1, ...row }],
      yearly: [{ year: 1, from_period: 1, to_period: 12, complete: true, ...row }], total: row,
    } },
  });
  const lines = csv.split("\n");
  // As a script reads it, then under plain headings.
  assert.ok(lines.includes("strategy,age,replace_at,2000"));
  assert.ok(lines.includes("period,failures,failures_p5,failures_p95,planned,planned_p5,planned_p95,parts,parts_p5,parts_p95,cost,cost_p5,cost_p95"));
  assert.ok(lines.includes("year,from_period,to_period,failures,failures_p5,failures_p95,planned,planned_p5,planned_p95,parts,parts_p5,parts_p95,cost,cost_p5,cost_p95"));
  const head = ["Failures", "Planned replacements", "Parts", "Cost"].map((k) => `"${k}, expected","${k}, 5% (low)","${k}, 95% (high)"`).join(",");
  assert.ok(lines.includes(`Period,${head}`));
  assert.ok(lines.includes("Strategy,Replace at an age"));
  assert.ok(lines.includes("Replace at age,2000"));
  assert.ok(lines.includes("1,1,0,3,8,7,9,9,7,11,34000,20000,50000"));
  assert.ok(lines.includes(`Year,First period,Last period,${head}`));
  assert.ok(lines.includes("1,1,12,1,0,3,8,7,9,9,7,11,34000,20000,50000"));
});

test("the forecast month by month: its dates, range and running total", () => {
  const f = { start_date: "2027-07-01", period_label: "months", per_period: [78.4, 82.6], interval_level: 0.9,
    strategy: { per_period: [{ failures: { interval: [65, 93] } }, { failures: { interval: [68, 98] } }] } };
  assert.deepEqual(periodRows(f), [
    { period: 1, dates: "Jul 2027", expected: 78.4, range: [65, 93], total: 78.4 },
    { period: 2, dates: "Aug 2027", expected: 82.6, range: [68, 98], total: 161 },
  ]);
  // The forecast's own ranges win; without any, none.
  assert.deepEqual(periodBands({ ...f, per_period_interval: [[1, 2], [3, 4]] }), [[1, 2], [3, 4]]);
  assert.equal(periodBands({ per_period: [1, 2] }), null);
  assert.equal(periodRows({ per_period: [1, 2], period_label: "cycles" })[1].dates, null);
});

test("a chart of almost no failures keeps an axis tall enough that they look like it", () => {
  assert.deepEqual(countAxisRange([2e-6, 6e-5], [[0, 0], [0, 0]]), { range: [0, COUNT_AXIS_FLOOR] });
  assert.deepEqual(countAxisRange([0.02, null], null), { range: [0, COUNT_AXIS_FLOOR] });
  // A bar or a range end past the floor: the chart's own fit.
  assert.deepEqual(countAxisRange([0.02, 0.3], null), {});
  assert.deepEqual(countAxisRange([0.02], [[0, 1]]), {});
});

test("a long horizon's chart is drawn by year, a short one by period", () => {
  const ten = { start_date: "2027-07-01", period_label: "months", per_period: Array(120).fill(0.25), per_period_interval: Array(120).fill([0, 1]) };
  const year = (k) => ({ from_period: 12 * k + 1, to_period: 12 * k + 12, failures: { expected: 3 - k / 10, interval: [0, 7] } });
  const own = chartBars({ ...ten, strategy: { yearly: Array.from({ length: 10 }, (_, k) => year(k)) } });
  assert.equal(own.byYear, true);
  assert.deepEqual([own.word, own.values.length, own.values[1], own.ranges[1]], ["year", 10, 2.9, [0, 7]]);
  assert.deepEqual(own.xaxis.ticktext.slice(0, 2), ["2027–28", "2028–29"]);
  assert.equal(own.xaxis.title.text, "Year, Jul to Jun");
  // A shared copy without the by-year answer: its months added up.
  const shared = chartBars(ten);
  assert.deepEqual([shared.values.length, shared.values[9], shared.ranges], [10, 3, null]);
  assert.deepEqual(shared.x, own.x);
  // Not from the 1st: each year by the day it starts, and a last one cut short says so.
  const mid = chartBars({ ...ten, start_date: "2026-12-06", per_period: Array(42).fill(0.25) });
  assert.deepEqual([mid.x[0], mid.x[3], mid.xaxis.title.text], ["6 Dec 2026", "6 Dec 2029, part year", "Year from"]);
  assert.equal(mid.values[3], 1.5);
  // Two years by month, and a period with no calendar length, as they were.
  const two = chartBars({ ...ten, per_period: Array(24).fill(0.25) });
  assert.deepEqual([two.byYear, two.word, two.x[0], two.xaxis.title.text], [false, "month", "Jul 2027", "Months"]);
  const cycles = chartBars({ period_label: "cycles", per_period: Array(50).fill(1) });
  assert.deepEqual([cycles.byYear, cycles.x[0], cycles.xaxis.title.text], [false, 1, "Cycles"]);
});

test("planned replacements have their own bars, by period and by year", () => {
  const block = (failures, planned) => ({ failures: { expected: failures, interval: [0, 2] }, planned: { expected: planned } });
  const strategy = { kind: "age", per_period: Array.from({ length: 12 }, (_, k) => block(0.01, k ? 0 : 14.1)) };
  const f = { period_label: "months", start_date: "2027-07-01", per_period: Array(12).fill(0.01), strategy };
  assert.deepEqual(chartBars(f).planned.slice(0, 2), [14.1, 0]);
  // Run to failure has none, and a copy that doesn't carry them draws the failures alone.
  assert.equal(chartBars({ ...f, strategy: { ...strategy, kind: "run_to_failure" } }).planned, null);
  assert.equal(chartBars({ ...f, strategy: { kind: "age" } }).planned, null);
  const yearly = Array.from({ length: 4 }, (_, k) => ({ year: k + 1, from_period: k * 12 + 1, to_period: k * 12 + 12, ...block(0.1, k ? 0 : 15) }));
  const four = { ...f, per_period: Array(48).fill(0.01), strategy: { ...strategy, yearly } };
  assert.deepEqual(chartBars(four).planned, [15, 0, 0, 0]);
  assert.deepEqual(firstYear(four).planned, { expected: 15 });
  assert.ok(!("planned" in firstYear({ ...four, strategy: { ...four.strategy, kind: "run_to_failure" } })));
});

test("the first year, as a budget reads it: only where the horizon has more than one", () => {
  const cost = { expected: 307000, interval: [0, 714000] };
  const yearly = [{ year: 1, from_period: 1, to_period: 12, complete: true, failures: { expected: 3.01 }, cost },
    { year: 2, from_period: 13, to_period: 24, complete: true, failures: { expected: 3 }, cost }];
  const f = { period_label: "months", start_date: "2027-07-01", strategy: { kind: "run_to_failure", yearly } };
  assert.deepEqual(firstYear(f), { when: "2027–28 (Jul to Jun)", failures: { expected: 3.01 }, cost });
  assert.equal(firstYear({ ...f, start_date: null }).when, "year 1 (months 1–12)");
  assert.equal(firstYear({ ...f, strategy: { yearly: yearly.slice(0, 1) } }), null);
  assert.equal(firstYear({}), null);
});
