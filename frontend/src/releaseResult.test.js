import test from "node:test";
import assert from "node:assert/strict";
import { releaseStats, releaseTable } from "./releaseResult.js";

const point = (time, cost, left, rate) => ({ time, cost, left, rate, found: 100 - left });
const ahead = { time: 1190, data_end: 800, more: 390, reached: false, cost: 134400, spent: 91000, ci: [885, 1610], ci_method: "Wald",
  now: point(800, 148544, 18.3, 0.0396), at_release: point(1190, 134400, 7.8, 0.0169) };

test("releasing now stands beside releasing at the least cost", () => {
  const t = releaseTable(ahead);
  assert.deepEqual(t.heads, ["Release now", "At the least cost"]);
  const by = Object.fromEntries(t.rows.map((r) => [r.label, r.values]));
  assert.deepEqual(by["Expected total cost"], [148544, 134400]);
  assert.deepEqual(by["Of it, still to come"], [57544, 43400]);
  assert.deepEqual(by["Faults left for use"], [18.3, 7.8]);
  assert.equal(releaseTable({ time: 5, now: null }), null);
  assert.equal(releaseTable({ time: 5 }), null); // kept before these were worked out
});

test("a least-cost time already passed is never a time to release at", () => {
  const past = { ...ahead, time: 0, more: 0, reached: true, ci: null, ci_reason: "No range: …" };
  const stats = releaseStats(past, { ut: "hours", money: (v) => `$${v}` });
  assert.ok(!stats.some((s) => s.label === "Release at"));
  assert.deepEqual(stats[0], { label: "Least-cost time", value: "0 hours", hint: "before the 800 hours already tested" });
  assert.equal(stats.at(-1).value, "$148544");
  assert.deepEqual(releaseTable(past).heads, ["Release now"]);
  assert.equal(releaseStats(ahead, { ut: "hours" })[0].label, "Release at");
});

test("the testing still to do has its range, or weeks when a week's testing is given", () => {
  const more = (r) => releaseStats(r, { ut: "hours" }).find((s) => s.label === "More testing than the data");
  const ranged = { ...ahead, more_ci: [85, 810], band: [1060, 1340] };
  assert.equal(more(ranged).hint, "85–810 hours");
  assert.equal(more({ ...ranged, weeks: { per_week: 40, more: 9.75, ci: [2.125, 20.25] } }).hint,
    "9.75 weeks (2.13–20.3), at 40 hours a week");
  assert.equal(more(ahead).hint, undefined); // a result kept before the range was worked out
  assert.equal(releaseStats(ranged, { ut: "hours" }).at(-1).hint, "within 1% from 1,060 to 1,340 hours");
});

test("what the least cost saves is a row beside it", () => {
  const row = releaseTable(ahead).rows.find((r) => r.label === "Less than releasing now");
  assert.deepEqual(row.values, [null, 14144]);
  assert.ok(!releaseTable({ ...ahead, reached: true }).rows.some((r) => r.label === "Less than releasing now"));
});
