import { test } from "node:test";
import assert from "node:assert/strict";
import { contractAnswer, contractBars, contractNote, contractStats, downtimeRiskNote, downtimeRiskStats, periodName, windowWord } from "./rbdDowntimeRisk.js";

const RISK = {
  window: 100, n_simulations: 8000, level: 0.9, basis: "simulation",
  downtime: { mean: 4.84, median: 0, lower: 0, upper: 48.7 },
  downtime_rate: 200, cost: { mean: 968, median: 0, lower: 0, upper: 9740 },
  threshold: 10, above: { probability: 0.0861, upper: 0.0901, side: "upper", level: 0.9 }, threshold_cost: 2000,
};

test("downtime risk: median with its 90% band, mean, cost and the chance above the threshold", () => {
  const s = downtimeRiskStats(RISK, "Hours");
  assert.deepEqual(s.map((t) => t.label), [
    "Downtime per window, median", "Downtime per window, mean", "Downtime cost per window, mean",
    "Chance of more than 10 hours down",
  ]);
  assert.equal(s[0].hint, "0–48.7 hours · 90% two-sided");
  assert.equal(s[1].value, "4.84 hours");
  assert.equal(s[2].value, "$968");
  assert.equal(s[2].hint, "$0–$9,740 · 90% two-sided");
  assert.equal(s[3].value, "8.61%");
  assert.equal(s[3].hint, "≤ 9.01% · 90% one-sided");
  const note = downtimeRiskNote(RISK, "Hours");
  assert.match(note, /8,000 windows of 100 hours/);
  assert.match(note, /\$200 per hour/);
  assert.match(note, /threshold costs \$2,000/);
  assert.deepEqual(downtimeRiskStats(null, "Hours"), []);
});

test("downtime risk without a price or threshold: the downtime only", () => {
  const s = downtimeRiskStats({ ...RISK, cost: undefined, above: undefined }, "Hours");
  assert.equal(s.length, 2);
});

const CONTRACT = {
  target: 95, penalty_per_point: 1000, bonus_per_point: 0, cap: null, period: 100, period_basis: "window",
  n_simulations: 8000, level: 0.9, availability: { mean: 0.95, median: 1, lower: 0.5, upper: 1 },
  met: { probability: 0.9094, lower: 0.9050, side: "lower", level: 0.9 },
  expected_penalty: 4373, penalty_upper: 45000, expected_payment: -4373,
};

test("contract: the chance of meeting the target with its one-sided lower bound, and the penalty", () => {
  const s = contractStats(CONTRACT);
  assert.deepEqual(s.map((t) => t.label), ["Chance a period meets 95%", "Chance a period falls below 95%",
    "Expected penalty per period", "Availability per period, median"]);
  assert.equal(s[0].value, "90.94%");
  assert.equal(s[0].hint, "≥ 90.5% · 90% one-sided");
  assert.equal(s[1].value, "9.06%");
  assert.equal(s[1].hint, "≤ 9.5% · 90% one-sided");
  assert.equal(s[2].value, "$4,373");
  assert.equal(s[2].hint, "95th percentile $45,000");
  const withBonus = contractStats({ ...CONTRACT, bonus_per_point: 100, expected_bonus: 905 });
  assert.equal(withBonus[3].label, "Expected bonus per period");
  // A target with no penalty (FLT-J07): no penalty tile, and the note says so.
  const plain = contractStats({ ...CONTRACT, penalty_per_point: 0, expected_penalty: 0 });
  assert.ok(!plain.some((t) => t.label.startsWith("Expected penalty")));
  assert.match(contractNote({ ...CONTRACT, penalty_per_point: 0 }, "Hours"), /95% over 100 hours \(the window\), no penalty/);
  const note = contractNote({ ...CONTRACT, cap: 10000 }, "Hours");
  assert.match(note, /95% over 100 hours \(the window\), \$1,000 a point short, at most \$10,000 a period/);
  assert.match(note, /−\$4,373/);
});

test("the planned vs unplanned split says each share in hours a year too (ANA-RBD-31)", async () => {
  const { shareWithYearly } = await import("./rbdDowntimeRisk.js");
  // The pump replaced at 1,000 h: 0.338% unplanned and 0.350% planned, long run; 8,760 h a year.
  assert.equal(shareWithYearly(0.003381, 8760, "hours"), "0.338% · 29.6 hours a year");
  assert.equal(shareWithYearly(0.003497, 8760, "hours"), "0.35% · 30.6 hours a year");
  assert.equal(shareWithYearly(0.003381, null, "cycles"), "0.338%");
});

// MGR-J14: the spread a simulation promises: the worst 1 year (or window) in 10, its 90th percentile.
test("the worst 1 year in 10: the 90th percentile of the simulated windows", () => {
  const year = { window: 8760, n_simulations: 500, downtime: { mean: 200, median: 190, lower: 120, upper: 302, p90: 277 } };
  const s = downtimeRiskStats(year, "Hours");
  const worst = s.find((t) => t.label.startsWith("Downtime in the worst"));
  assert.equal(worst.label, "Downtime in the worst 1 year in 10");
  assert.equal(worst.value, "277 hours");
  assert.equal(worst.hint, "90th percentile of the simulated windows");
  assert.equal(downtimeRiskStats({ ...year, window: 1000 }, "Hours").find((t) => t.label.startsWith("Downtime in the worst")).label,
    "Downtime in the worst 1 window in 10");
  assert.equal(windowWord(365, "days"), "year");
  assert.equal(windowWord(1, "Years"), "year");
  assert.equal(windowWord(8760, "cycles"), "window");
  // A run saved before p90 existed: no tile.
  assert.equal(downtimeRiskStats(RISK, "Hours").length, 4);
});

test("a contract's period is called a month, a week or a quarter where it is one", () => {
  assert.deepEqual(periodName(720, 1), { one: "month", many: "months", year: 12 });
  assert.deepEqual(periodName(30, 24), { one: "month", many: "months", year: 12 });
  assert.equal(periodName(168, 1).one, "week");
  assert.deepEqual(periodName(8760, 1), { one: "year", many: "years", year: null });
  assert.deepEqual(periodName(876, 1), { one: "period", many: "periods", year: 10 });
  assert.deepEqual(periodName(100, null), { one: "period", many: "periods", year: null });
});

test("a guarantee's answer: the chance a month falls below it, and the months a year", () => {
  const month = { ...CONTRACT, target: 92, penalty_per_point: 0, period: 720, period_basis: "set", met: { probability: 0.739, lower: 0.723, level: 0.9 } };
  const a = contractAnswer(month, "Hours", 1);
  assert.equal(a.label, "Chance a month falls below 92%");
  assert.equal(a.value, "26.1%");
  assert.equal(a.detail, "≤ 27.7% · 90% one-sided · ≈ 3.1 months a year · a month of 720 hours");
  assert.equal(contractAnswer({ target: 92 }, "Hours", 1), null);
  assert.equal(contractStats(month, 1)[1].label, "Chance a month falls below 92%");
  const note = contractNote(month, "Hours", 1);
  assert.match(note, /takes all 12 months as like this one/);
  assert.doesNotMatch(note, /payment|RePyability/);
});

test("the simulated periods are drawn either side of the target", () => {
  const c = { target: 92, periods: { edges: [0.88, 0.9, 0.92, 0.96, 1], shares: [0.1, 0.15, 0.35, 0.4] } };
  const bars = contractBars(c);
  assert.deepEqual(bars.map((b) => b.name), ["Below 92%", "92% or more"]);
  assert.deepEqual(bars.map((b) => Math.round(b.y.reduce((s, v) => s + v, 0))), [25, 75]);
  assert.equal(contractBars({ target: 92 }), null);
});
