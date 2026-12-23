// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  availabilityText, byText, compareSummary, jobStatusLine, keptLine, runsPath, runtimeText, runtimeVsQuote, statusChip, viaText,
} from "./rbdRuns.js";
import { lastRunText } from "./rbdRuns.js";

test("runtimes read in seconds, then minutes", () => {
  assert.equal(runtimeText(0.42), "0.4 s");
  assert.equal(runtimeText(12.3), "12 s");
  assert.equal(runtimeText(200), "3 min 20 s");
  assert.equal(runtimeText(180), "3 min");
  assert.equal(runtimeText(3725), "1 h 2 min");
  assert.equal(runtimeText(null), "—");
});

test("who and from where, with old runs that didn't record it", () => {
  assert.equal(byText({ by: { you: true } }), "You");
  assert.equal(byText({ by: { you: false, name: "Sam" } }), "Sam");
  assert.equal(byText({ by: { you: false, name: null } }), "A teammate");
  assert.equal(viaText({ via: { label: "Claude (MCP)" } }), "Claude (MCP)");
  assert.equal(viaText({ via: { label: null } }), "—");
});

test("status colour carries meaning only", () => {
  assert.deepEqual(statusChip("done"), { tone: "neutral", label: "Done" });
  assert.deepEqual(statusChip("failed"), { tone: "danger", label: "Failed" });
  assert.equal(statusChip("queued").tone, "accent");
  assert.deepEqual(statusChip("cancelled"), { tone: "neutral", label: "Cancelled" });
});

test("a window availability with its interval, to its precision", () => {
  const a = { value: 0.9512, lower: 0.9480, upper: 0.9544 };
  assert.deepEqual(availabilityText(a), { value: "95.12%", interval: "94.80–95.44% · 90% two-sided" });
  // The level comes with the run (its precision's confidence).
  assert.equal(availabilityText({ ...a, confidence: 0.95 }).interval, "94.80–95.44% · 95% two-sided");
  assert.deepEqual(availabilityText(null), { value: "—", interval: null });
  assert.deepEqual(availabilityText({ value: 0.95 }), { value: "95.00%", interval: null });
});

test("an exact window figure outside the simulation's interval: each figure is named", () => {
  // Run 2768e91e: the exact 91.40% beside the 500-run simulation's 91.33–91.39%.
  const a = { value: 0.913956, lower: 0.913263, upper: 0.913895, confidence: 0.9, basis: "exact", simulated: 0.913579 };
  assert.deepEqual(availabilityText(a),
    { value: "Exact 91.40%", interval: "Simulated 91.36% (91.33 to 91.39%, 90% two-sided)" });
  assert.equal(availabilityText({ ...a, basis: "numerical" }).value, "Numerical 91.40%");
  // A simulated headline is the interval's own centre: no labels.
  assert.deepEqual(availabilityText({ ...a, value: 0.913579, basis: "simulation", simulated: undefined }),
    { value: "91.36%", interval: "91.33–91.39% · 90% two-sided" });
  const high = { value: 0.99969, lower: 0.99966, upper: 0.99972, confidence: 0.9, basis: "exact", simulated: 0.99969 };
  assert.match(availabilityText(high).interval, /^Simulated down /);
});

test("above 99.9% a run's availability is quoted with its downtime, not seven figures", () => {
  // The review's "99.96858% 99.96768–99.96894%".
  const a = { value: 0.9996858, lower: 0.9996768, upper: 0.9996894 };
  assert.deepEqual(availabilityText({ ...a, confidence: 0.9 }),
    { value: "99.97%", interval: "down 0.0314% (0.0311 to 0.0323%, 90% two-sided)" });
});

test("the downtime range is the unavailability's, the availability's ends flipped", () => {
  // The run list's "99.90% down 0.0987% (0.0941–0.103%)": 1 − upper to 1 − lower, so the
  // figures are downtime (unavailability) and right; the range now says its level and sides.
  const a = { value: 0.999013, lower: 0.998970, upper: 0.999059, confidence: 0.9 };
  assert.equal(availabilityText(a).interval, "down 0.0987% (0.0941 to 0.103%, 90% two-sided)");
});

test("runtime beside its quote", () => {
  assert.equal(runtimeVsQuote({ runtime_s: 12.3, quote: { text: "about 15 s, up to 40 s" } }),
    "12 s · quoted about 15 s, up to 40 s");
  assert.equal(runtimeVsQuote({ runtime_s: 1.5 }), "1.5 s");
  assert.equal(runtimeVsQuote({ runtime_s: null, quote: { text: "about 15 s" } }), "Quoted about 15 s");
});

test("compare: the spread, and whether the intervals overlap", () => {
  const run = (value, lower, upper) => ({ availability: { value, lower, upper } });
  const overlapping = compareSummary([run(0.9990, 0.9985, 0.9995), run(0.9992, 0.9988, 0.9996)]);
  assert.equal(overlapping.count, 2);
  assert.equal(overlapping.overlap, true);
  assert.equal(overlapping.low, "99.90%");
  assert.equal(overlapping.high, "99.92%");
  const high = compareSummary([run(0.99968, 0.9996, 0.9998), run(0.99972, 0.9996, 0.9998)]);
  assert.equal(high.low, "99.97% (down 0.032%)");
  assert.equal(high.high, "99.97% (down 0.028%)");
  assert.equal(compareSummary([run(0.99, 0.989, 0.991), run(0.995, 0.994, 0.996)]).overlap, false);
  assert.equal(compareSummary([run(0.99, null, null), run(0.995, 0.994, 0.996)]).overlap, null);
  assert.equal(compareSummary([run(0.99, 0.98, 1)]), null);
});

test("queue status with the quote and the wait", () => {
  assert.equal(jobStatusLine({ status: "queued", queue_position: 0 }), "Queued — you're next…");
  assert.equal(jobStatusLine({ status: "queued", queue_position: 2 }), "Queued — 2 ahead of you…");
  assert.equal(
    jobStatusLine({ status: "queued", queue_position: 2, wait_text: "about 40 s", quote: { text: "about 15 s, up to 40 s" } }),
    "Queued — 2 ahead of you, starts in about 40 s. Then about 15 s, up to 40 s.");
  assert.equal(jobStatusLine({ status: "queued", queue_position: 0, quote: { text: "about 15 s" } }),
    "Queued — you're next. Then about 15 s.");
  assert.equal(jobStatusLine({ status: "running", quote: { text: "about 15 s" } }), "Running the simulation — about 15 s…");
  assert.equal(jobStatusLine({ status: "running" }), "Running the simulation…");
  assert.equal(jobStatusLine(null), "");
});

test("runs paths", () => {
  assert.equal(runsPath(), "/systems/runs");
  assert.equal(runsPath("a b"), "/systems/runs?rbd=a%20b");
});

test("how long runs are kept: free with an upgrade link, Pro plainly", () => {
  assert.equal(keptLine(null), null);
  assert.deepEqual(
    keptLine({ retention: { plan: "free", text: "Runs are kept for 7 days on the free plan. Pro keeps them for 90 days." } }),
    { text: "Runs are kept for 7 days on the free plan. Pro keeps them for 90 days.", upgrade: true },
  );
  assert.deepEqual(keptLine({ retention: { plan: "pro", text: "Runs are kept for 90 days." } }),
    { text: "Runs are kept for 90 days.", upgrade: false });
  // Pro ended: its runs keep their own date, which the list shows.
  const free = { plan: "free", days: 7, text: "Runs are kept for 7 days on the free plan. Pro keeps them for 90 days." };
  const run = (until) => ({ created_at: "2026-12-23T00:00:00Z", kept_until: until });
  assert.equal(keptLine({ retention: free, runs: [run("2027-03-23T00:00:00Z")] }).text, `${free.text} Runs made on Pro keep the date shown.`);
  assert.equal(keptLine({ retention: free, runs: [run("2026-12-30T00:00:00Z")] }).text, free.text);
  // An older server: the days alone.
  assert.deepEqual(keptLine({ kept_days: 7 }), { text: "Runs are kept for 7 days.", upgrade: false });
});

test("a diagram's last run: when and over what, no figure (the diagram may have changed)", () => {
  const run = { status: "done", created_at: new Date().toISOString() };
  assert.equal(lastRunText(run, "1 year"), "Last simulation: just now, over 1 year.");
  assert.equal(lastRunText({ ...run, status: "running" }), "A simulation of this diagram is running.");
  assert.equal(lastRunText({ ...run, status: "failed" }), null);
  assert.equal(lastRunText(null), null);
});
