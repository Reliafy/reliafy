import { test } from "node:test";
import assert from "node:assert/strict";
import { averagedOver, blocksAfter, chanceText, chanceTitle, costBasis, downPerYear, runningCost, firstFailureStartsText, headlineMethod, noDowntimeText, routeLine, simulatedWindow, startChanceText, weakestLink, crewsTaken, crewWork, windowDownUp, windowWords, downInWindow, simulatedAnswer, downText, plainWhy, setBlocksText } from "./availabilityText.js";

test("down per year comes from the long-run availability, not a short window (#1139)", () => {
  // ANA-CVR-08: a from-now week at 99.8676% read "≈ 11.6 h down per year"; the long run is
  // 99.94600%, so (1 − 0.99946) × 8,760 = 4.73 h a year.
  const hours = downPerYear({ steady: 0.99946, hpu: 1 });
  assert.ok(Math.abs(hours - 4.7304) < 1e-9);
  assert.ok(Math.abs((1 - 0.998676) * 8760 - 11.6) < 0.01); // the old figure, for the record
});

test("with no long-run value there's no year: a window says its own hours down", () => {
  assert.equal(downPerYear({ steady: null, hpu: 1 }), null);
  assert.equal(downPerYear({ steady: 0.99, hpu: null }), null);
  // 32.16% of 20 days: 325.6 h down in them, never 5,940 h a year.
  assert.ok(Math.abs(downInWindow({ availability: 0.3216, window: 20, hpu: 24 }) - 325.632) < 1e-9);
  assert.equal(downInWindow({ availability: 0.3216, window: 20, hpu: null }), null);
});

test("a simulated long run is the mean past its start, or there's no long-run figure", () => {
  const precision = { window_availability: 0.026, lower: 0.02, upper: 0.03, confidence: 0.9 };
  const run = { t_simulation: 250, precision };
  const settled = { settled: true, availability: 0.6424, lower: 0.6162, upper: 0.6687, confidence: 0.9, from: 125, to: 250 };
  const long = simulatedAnswer({ ...run, simulated_long_run: settled }, "Days");
  assert.deepEqual([long.a, long.over, long.longRun, long.window, long.missing],
    [0.6424, "in the long run, from 125 to 250 days of the simulation", true, null, null]);
  assert.match(long.range, /61\.62%.*66\.87%/);
  // Not settled, or a run from before it was worked out: the window's own figure, and why there's no other.
  const moving = simulatedAnswer({ ...run, simulated_long_run: { settled: false, earlier: 0.41, later: 0.35, from: 125, to: 250 } }, "Days");
  assert.deepEqual([moving.a, moving.over, moving.longRun, moving.window], [0.026, "over the first 250 days", false, 250]);
  assert.equal(moving.missing, "No figure: it was still changing, 41.00% from 125 to 188 days of the simulation and 35.00% from there to 250 days");
  assert.equal(simulatedAnswer(run, "Days").missing, "No figure from this simulation, which covers the start only");
  // A window asked for is answered by itself.
  const year = simulatedAnswer({ ...run, t_simulation: 365, simulated_long_run: settled }, "Days", "1 year");
  assert.deepEqual([year.a, year.over, year.missing], [0.026, "over the first year", null]);
  assert.equal(simulatedAnswer({ ...run, has_simulation: false }, "Days").a, null);
});

test("the weakest link counts a block of identical units as the block (#1137)", () => {
  const ctrl = { id: "ctrl", label: "Controller", units: 2, unavailability_criticality: 0.9174 };
  const w = weakestLink({
    importance: {
      "ctrl/1": { label: "Controller 1", unavailability_criticality: 0.4585, block: ctrl },
      "ctrl/2": { label: "Controller 2", unavailability_criticality: 0.4585, block: ctrl },
      pump: { label: "Pump", unavailability_criticality: 0.6 },
    },
  });
  assert.deepEqual(w, { id: "ctrl", label: "Controller (2 units)", share: 0.9174 });
});

const starts = {
  blocks: [
    { id: "a", label: "Set A", chance: 0.98, applies: true },
    { id: "b", label: "Set B", chance: 0.5, applies: false, note: "down at the start (in repair), so it doesn't apply" },
  ],
};

test("start chances in words list only the blocks they apply to", () => {
  assert.equal(startChanceText(starts).blocks, "Set A 98%");
  assert.equal(startChanceText({ blocks: [] }), null);
  assert.equal(startChanceText(null), null);
});

test("the Reliability result says a failed start is a failure at 0 (#1138)", () => {
  assert.equal(firstFailureStartsText(starts),
    "Set A 98%, counted once, at the start: a block that fails to start is down from 0, and where that stops the system its first failure is at 0");
  assert.equal(firstFailureStartsText(undefined), null);
});

test("the headline says how it was found: exact, numerical or simulated", () => {
  assert.equal(headlineMethod({ long_run_method: { route: "exact" } }), "exact");
  assert.equal(headlineMethod({ long_run_method: { route: "numerical" } }), "numerical");
  assert.equal(headlineMethod({ long_run_method: { route: "exact" } }, { simulatedOnly: true }), "simulated");
  assert.equal(headlineMethod({ availability_basis: "simulation" }), "simulated");
  // Over a horizon, the horizon's own figure is the headline.
  assert.equal(headlineMethod({ long_run_method: { route: "exact" }, exact: { method: { mission_availability: "numerical" } } }, { horizonOn: true }), "numerical");
});

test("a short window keeps its number and a small downtime its unit (\"6.25e-4 hours down\")", () => {
  assert.equal(windowWords(1, "Hours", "1 hour"), "hour");
  assert.equal(windowWords(8760, "Hours"), "year");
  assert.equal(windowWords(17520, "Hours"), "2 years");
  assert.deepEqual(windowDownUp(1, 6.25e-4, "Hours"), { down: "2.25 s", up: "0.9994 hours" });
  assert.deepEqual(windowDownUp(8760, 153, "Hours"), { down: "153 hours", up: "8,607 hours" });
  assert.deepEqual(windowDownUp(1000, 0.5, "Cycles"), { down: "0.5 cycles", up: "999.5 cycles" });
});

test("the simulation's own estimate is a figure beside the exact one, with its range", () => {
  const precision = { simulated_window_availability: 0.98282, lower: 0.98255, upper: 0.98309, confidence: 0.9 };
  const s = simulatedWindow({ has_simulation: true, n_simulations: 2000, precision });
  assert.equal(s.value, "98.28%");
  assert.match(s.range, /^\(98\.2\d% to 98\.31%, 90% two-sided\)$/);
  assert.equal(s.runs, "2,000 simulated windows");
  assert.equal(simulatedWindow({ has_simulation: false, precision }), null);
  assert.equal(simulatedWindow({ precision: {} }), null);
});

test("windows with no downtime are counted, and none is said as none", () => {
  assert.deepEqual(noDowntimeText({ n_simulations: 2000, none: { probability: 0, count: 0, lower: 0, level: 0.9 } }),
    { value: "None", detail: "of 2,000 simulated windows" });
  const some = noDowntimeText({ n_simulations: 8000, none: { probability: 0.9048, count: 7238, lower: 0.9, level: 0.9 } });
  assert.equal(some.value, "90.48%");
  assert.equal(some.detail, "of 8,000 simulated windows (at least 90%, 90% one-sided)");
  assert.equal(noDowntimeText({ n_simulations: 10 }), null); // a run from before it was counted
});

test("runningCost: per unit and a year of it, with what an hour down costs", () => {
  assert.deepEqual(runningCost({ priced: true, cost_rate: 11.9, downtime_cost_rate: 1200 }, 1), { rate: 11.9, year: 11.9 * 8760, lost: 1200 });
  // Nothing set for lost production: said, as the engineer read a first cost without it.
  assert.equal(runningCost({ priced: true, cost_rate: 5.96, downtime_cost_rate: 0 }, 1).lost, null);
  assert.equal(runningCost({ priced: true, cost_rate: 100 }, 8760).year, null); // already per year
  assert.equal(runningCost({ priced: true, cost_rate: 100 }, null).year, null); // cycles
  // Only simulated: the window's own mean, start included, with no year made of it.
  assert.deepEqual(runningCost({ priced: true, cost_rate: 100, cost_rate_basis: "simulation" }, 24, 250), { rate: 100, over: 250, year: null, lost: null });
  assert.equal(runningCost({ priced: false, cost_rate: 0 }, 1), null);
  assert.equal(runningCost(null, 1), null);
});

test("the costs name their method in the headline's word", () => {
  const result = { long_run_method: { route: "numerical" }, exact: { method: { mission_availability: "exact" } } };
  assert.equal(costBasis("exact", result), "numerical");
  assert.equal(costBasis("exact", result, "window"), "exact");
  assert.equal(costBasis("exact", { long_run_method: { route: "exact" } }), "exact");
  assert.equal(costBasis("simulation", result), "simulated");
  assert.equal(costBasis("exact", {}), "exact");
});

test("how each figure is computed names the figure and the method in the reader's words", () => {
  const exact = routeLine("mean_availability", { route: "exact",
    reason: "The structure function over the components' long-run availabilities, exactly." });
  assert.deepEqual(exact, { figure: "Long-run availability", how: "exact",
    why: "The diagram worked out from each block's long-run availability." });
  const spread = routeLine("availability", { route: "simulated",
    reason: "A discrete-event simulation of the components' failures, repairs and maintenance. Its expected values over the window need none: mission_availability." });
  assert.equal(spread.figure, "Spread from run to run");
  assert.ok(!/mission_availability|component/.test(spread.why));
  // With a common-cause group, two reasons joined: both in plain words.
  const both = routeLine("point_availability", { route: "numerical",
    reason: "Each component's renewal equation solved on a grid (to about 1e-7), and the system exactly at its components' availabilities at each time. "
      + "Each common-cause group's members' joint states come from its Markov chain followed from every member up at 0 (by uniformization)." });
  assert.match(both.why, /^Each block's failures and repairs followed through time .* at each time\. Each common-cause group's blocks are followed together/);
  assert.ok(!/renewal|Markov|1e-7/.test(both.why));
  // A reason not seen before keeps its own words, with blocks for components.
  assert.equal(routeLine("first_failure_sf", { route: "refused", reason: "A component wears out. Estimate it with method='simulate', or first_failure_bounds(t)." }).why, "A block wears out.");
});

test("a proof-tested diagram's long run is said to be averaged over the test cycle, not worked out from the blocks' averages", () => {
  // A valve tested every 8,760 h beside its twin: the average of their chances multiplied is about (λT)²/3, and the
  // averages multiplied (λT/2)², so a reader who took the averages would not get the figure shown.
  const reason = "The structure function over the components' long-run availabilities, exactly, and over each common-cause group's members' joint states (a Markov chain).";
  const tested = averagedOver({ long_run_method: { averaged_over: "tests" } });
  assert.equal(plainWhy(reason, tested), "The diagram worked out from each block's chance of being up at each moment of the proof-test cycle, "
    + "then averaged over the cycle, with each common-cause group's blocks also failing together.");
  assert.equal(routeLine("mean_availability", { route: "exact", reason }, tested).why, plainWhy(reason, tested));
  assert.equal(averagedOver({ safety: { proof_tested_blocks: 4 } }), "tests"); // saved before it was kept
  assert.match(plainWhy(reason, "calendar"), /at each moment of the replacement calendar, then averaged over it, with/);
  assert.equal(averagedOver({ long_run_method: { route: "exact" }, safety: { proof_tested_blocks: 0 } }), null);
  assert.match(plainWhy(reason, null), /^The diagram worked out from each block's long-run availability, with/);
});

test("the blocks a reason is about follow it only when it doesn't name them", () => {
  assert.equal(blocksAfter("Saw A and Saw B wait for a crew.", ["Saw A", "Saw B"]), "");
  assert.equal(blocksAfter("Some blocks wait for a crew.", ["Saw A", "Saw B"]), " (Saw A, Saw B)");
  assert.equal(blocksAfter("Saw A waits for a crew.", ["Saw A", "Saw B"]), " (Saw A, Saw B)"); // one is missing: all of them
  assert.equal(blocksAfter("Pump 12 waits.", ["Pump 1"]), " (Pump 1)"); // not the start of another's name
  assert.equal(blocksAfter("P-101 (A) waits.", ["P-101 (A)"]), "");
  assert.equal(blocksAfter("Exact.", []), "");
  assert.equal(blocksAfter(undefined, undefined), "");
});

test("units drawn one by one, all alike, aren't told apart by name", () => {
  const units = (n) => Object.fromEntries(Array.from({ length: n }, (_, i) => [`u${i}`, { label: `Unit ${i + 1}`, unavailability_criticality: 0.1 + (i % 2) * 1e-12 }]));
  assert.deepEqual(weakestLink({ importance: { ...units(32), ctrl: { label: "Controller", unavailability_criticality: 0.02 } } }),
    { id: null, share: 0.1 + 1e-12, alike: 32, label: "32 blocks alike" });
  assert.equal(weakestLink({ importance: units(2) }).label, "Unit 1, Unit 2");
  assert.equal(weakestLink({ importance: { ...units(32), ctrl: { label: "Controller", unavailability_criticality: 0.2 } } }).label, "Controller");
});

test("where every block is in the one group none of them is the weakest", () => {
  const importance = Object.fromEntries(Array.from({ length: 32 }, (_, i) => [`u${i + 1}`, { label: `Unit ${i + 1}`, unavailability_criticality: 0.1 }]));
  const group = { ids: Object.keys(importance), labels: Object.values(importance).map((i) => i.label) };
  const groups = new Map(group.ids.map((id) => [id, group]));
  assert.equal(weakestLink({ importance }, groups), null); // 32 blocks, 10% each: 320% said nothing
  assert.equal(weakestLink({ importance }), null); // on a shared page too, which has no diagram beside the result
  assert.equal(weakestLink({ importance: { ...importance, ctrl: { label: "Controller", unavailability_criticality: 0.02 } } }, groups).alike, 32);
  // Simulated shares differ by chance; the blocks don't.
  const per_node = group.ids.map((id, i) => ({ id, label: group.labels[i], share: 0.1 + i / 1000 }));
  assert.equal(weakestLink({ importance: {}, per_node }, groups), null);
  assert.equal(weakestLink({ importance: {}, per_node: [...per_node, { id: "ctrl", share: 0.01 }] }, groups).alike, 32);
});

test("downtime is said in the diagram's unit where it is two of them or more", () => {
  assert.equal(downText(950.4, "Days"), "39.6 days");
  assert.equal(downText(47, "Days"), "47 h");
  assert.equal(downText(48, "Days"), "2 days");
  assert.equal(downText(0.5, "Weeks"), "30 min");
  assert.equal(downText(950.4, "Hours"), "950 h");
  assert.equal(downText(950.4, "Cycles"), "950 h"); // no hours in a cycle: never reached from the page
  assert.equal(downText(null, "Days"), null);
});

test("too many combinations of blocks for an exact chance is said without the name of the method", () => {
  assert.equal(plainWhy("Its Markov chain has more than the 15,000 states it is solved for."),
    "There are more than 15,000 combinations of blocks up and down, too many for the exact chance. The simulation gives it.");
  assert.equal(plainWhy("A structure that is not a series follows the lives and repairs that are not exponential as phases, and the chain of "
    + "components [“Compressor A”, “Compressor B”] would have more than the 400,000 states it is followed over (about 20,796,875)."),
    "“Compressor A”, “Compressor B” back each other up, and following their lives and repairs exactly takes more than 400,000 combinations, too many to work out. The simulation gives it.");
  assert.equal(plainWhy("With 1 repair crew for 32 repair jobs, a component can wait for a crew, and the exact long-run values come from a Markov chain "
    + "of the components' states and the repair queue: here it has more than the 15,000 states it can be solved for. Simulate the system."),
    "With 1 repair crew for 32 repair jobs, a block can wait for a crew, and the exact long-run figures need every combination of blocks up, down "
    + "and waiting: here there are more than 15,000, too many to work out. The simulation gives them.");
  const many = Array.from({ length: 36 }, (_, i) => `“Unit ${i + 1}”`).join(", ");
  assert.match(plainWhy(`A structure that is not a series follows them as phases, and the chain of components [${many}] would have more than the 400,000 states it is followed over.`),
    /^“Unit 1”, “Unit 2”, “Unit 3” and 33 more back each other up/);
});

test("the repair work that comes in, against the crews there are", () => {
  // 47 units failing 1.39 a day, each repaired in 2 days: 2.78 crews' work.
  assert.deepEqual(crewWork({ crews: 1, limited: true, failures: 1.39, work: 2.78 }, "Days"),
    { value: "2.78 crews kept busy", note: "with every block running (1.39 failures a day)" });
  assert.equal(crewWork({ crews: 1, limited: true, failures: 0.5, work: 1 }, "Hours").value, "1 crew kept busy");
  assert.match(crewWork({ crews: 1, limited: true, failures: 0.058, work: 4 }, "Hours").note, /0\.058 failures an hour/);
  assert.equal(crewWork({ crews: 1, limited: true }, "Days"), null); // not known
  assert.equal(crewWork({ crews: 60, limited: false, work: 2.78 }, "Days"), null); // no repair waits
  assert.equal(crewWork(null), null);
  // What the figure takes the crews to be, said for any diagram of several blocks.
  assert.deepEqual(crewsTaken(null, 20), { value: "No limit", note: "no block waits for another's repair" });
  assert.deepEqual(crewsTaken({ crews: 2, limited: true, blocks: 20 }, 20), { value: "2", note: "shared by the 20 blocks" });
  assert.deepEqual(crewsTaken({ crews: 30, limited: false, blocks: 20 }, 20), { value: "30", note: "enough that no repair waits" });
  assert.equal(crewsTaken(null, 1), null);
});

test("a chance of no stoppage too small to write in figures says so, with its value in the title", () => {
  const year = Math.exp(-73); // a year at 73 failures expected
  assert.deepEqual([chanceText(year), chanceTitle(year)], ["< 0.0001%", "1.98 × 10⁻³⁰%"]);
  assert.deepEqual([chanceText(0.002454), chanceTitle(0.002454)], ["0.2454%", undefined]);
  assert.equal(chanceText(0), "0.0000%");
});

test("blocks set as failed or working are said beside the answer", () => {
  const b = (label, pinned) => ({ label, pinned });
  assert.equal(setBlocksText([b("Pump A", "failed"), b("Pump B", null)]), "with Pump A set as failed");
  assert.equal(setBlocksText([b("Pump B", "working"), b("Pump A", "failed"), b("Fan", "failed")]), "with Pump A and Fan set as failed and Pump B set as working");
  assert.equal(setBlocksText(["A", "B", "C"].map((x) => b(x, "failed"))), "with 3 blocks set as failed");
  assert.equal(setBlocksText([b("Pump A", undefined)]), null);
  assert.equal(setBlocksText(undefined), null);
});
