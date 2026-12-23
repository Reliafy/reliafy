import { test } from "node:test";
import assert from "node:assert/strict";
import { contractAnswers, contractBars, contractNote, contractRoutes, contractStats, downtimeRiskNote, downtimeRiskStats, outputContract, periodName, windowWord } from "./rbdDowntimeRisk.js";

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
  const [a, ...none] = contractAnswers(month, "Hours", 1);
  assert.equal(none.length, 0);
  assert.equal(a.label, "Chance a month falls below 92%");
  assert.equal(a.value, "26.1%");
  assert.equal(a.detail, "≤ 27.7% · 90% one-sided · ≈ 3.1 months a year · a month of 720 hours");
  assert.deepEqual(contractAnswers({ target: 92 }, "Hours", 1), []);
  assert.equal(contractStats(month, 1)[1].label, "Chance a month falls below 92%");
  const note = contractNote(month, "Hours", 1);
  assert.match(note, /^Counts the hours the system is up\. Terms: 92% over 720 hours/);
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

// Four inverters of 25 and a transformer, 97% of a year: 8.26% of years fall short on output and 1.14%
// on hours, so each figure says which it is.
const YEAR = { target: 97, penalty_per_point: 1000, bonus_per_point: 0, expected_penalty: 40, penalty_upper: 0, expected_payment: -40, period: 8760,
  period_basis: "window", n_simulations: 14000, met: { probability: 0.98857, lower: 0.98682, level: 0.9 },
  availability: { median: 1, lower: 0.989, upper: 1 },
  output: { against: 100, of: "full_output", unit: "MW", n_simulations: 14000, met: { probability: 0.91743, lower: 0.91311, level: 0.9 },
            share: { median: 0.98486, lower: 0.9656, upper: 0.9952 }, periods: { edges: [0.9, 0.97, 1], shares: [0.0826, 0.9174] } } };

test("with capacities the target has two answers, on output and then on hours, each named", () => {
  const rows = contractAnswers(YEAR, "Hours", 1);
  assert.deepEqual(rows.map((r) => [r.label, r.value]), [
    ["Chance a year falls below 97%, by output", "8.26%"],
    ["Chance a year falls below 97%, by hours", "1.14%"],
  ]);
  assert.equal(rows[0].detail, "≤ 8.69% · 90% one-sided · a year of 8,760 hours · a share of its 100 MW full output");
  assert.equal(rows[1].detail, "≤ 1.32% · 90% one-sided · a year of 8,760 hours · any output counts as up");
  const made = outputContract(YEAR);
  assert.deepEqual(contractStats(made, 1, "output").map((t) => t.label),
    ["Chance a year meets 97%, by output", "Chance a year falls below 97%, by output", "Output per year, median"]);
  // The penalty is priced on the hours, and says so.
  assert.deepEqual(contractStats(YEAR, 1, "hours").map((t) => t.label), ["Chance a year meets 97%, by hours", "Chance a year falls below 97%, by hours",
    "Expected penalty per year, by hours", "Availability per year, any output, median"]);
  assert.match(contractNote(made, "Hours", 1, "output"), /^Counts what each year delivers, as a share of its 100 MW full output: an hour at half output counts as half\. Simulated: 14,000 years/);
  assert.match(contractNote(YEAR, "Hours", 1, "hours"), /^Counts the hours with any output: an hour at half output counts in full\. Terms: 97%/);
  assert.equal(contractBars(made).length, 2);
});

test("a run saved before the output was counted still says its figure is by hours", () => {
  const { output, ...old } = YEAR;
  assert.ok(output);
  assert.deepEqual(contractAnswers(old, "Hours", 1, { capacities: true }).map((r) => r.label), ["Chance a year falls below 97%, by hours"]);
  assert.deepEqual(contractAnswers(old, "Hours", 1).map((r) => r.label), ["Chance a year falls below 97%"]);
  assert.equal(outputContract(old), null);
});

test("output that can't be counted says why in its own row", () => {
  const rows = contractAnswers({ ...YEAR, output: { note: "Set a demand." } }, "Hours", 1);
  assert.deepEqual(rows[0], { by: "output", label: "Chance a year falls below 97%, by output", note: "Set a demand." });
  assert.equal(rows[1].label, "Chance a year falls below 97%, by hours");
});

test("how each chance is computed says what it counts", () => {
  const lines = contractRoutes(YEAR, "Hours", 1);
  assert.deepEqual(lines.map((l) => [l.figure, l.how]), [["Chance a year falls below 97%, by output", "simulated"], ["Chance a year falls below 97%, by hours", "simulated"]]);
  assert.match(lines[0].why, /as a share of its 100 MW full output.*The share of 14,000 simulated years below the target\.$/);
  assert.match(lines[1].why, /^Counts the hours with any output/);
  assert.deepEqual(contractRoutes(undefined, "Hours", 1), []);
});
