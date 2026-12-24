import { test } from "node:test";
import assert from "node:assert/strict";
import { BLANK, BLANK_WORK, answerOf, lineCells, noFailureTile, missing, requestOf, seriesOf } from "./quickForecast.js";

const WEIBULL = { distribution_id: "weibull", params: [{ name: "alpha", value: 14000 }, { name: "beta", value: 2.2 }], name: "Engine" };

test("schedule only needs no model; the running and horizon are one sentence", () => {
  const f = { ...BLANK, runPer: "week", runHours: "12", work: { ...BLANK_WORK, name: "Grease", every: "50", hoursEach: "0.2" } };
  assert.equal(missing(f, null, ""), null);
  const body = requestOf(f, null, "", "2026-11-24");
  assert.deepEqual(body.running, { hours: 12, per: "week" });
  assert.equal(body.months, 12);
  assert.equal(body.start, "2026-11-24");
  assert.deepEqual(body.work, { name: "Grease", every: 50, unit: "hours", effect: "none", on_replace: "restart", hours_each: 0.2, cost_each: null,
    spares_each: null, spare_name: null });
  assert.equal(body.part, undefined);
});

test("what's missing is said in words", () => {
  assert.match(missing(BLANK, null, ""), /Add work on a schedule/);
  assert.match(missing({ ...BLANK, runPer: "day", runHours: "30", work: { ...BLANK_WORK, every: "5" } }, null, ""), /24 h a day/);
  assert.match(missing({ ...BLANK, work: { ...BLANK_WORK } }, null, ""), /how often/);
  assert.match(missing({ ...BLANK, part: true }, null, ""), /Pick a saved model/);
  assert.match(missing({ ...BLANK, part: true }, WEIBULL, "hours"), /how old it is now/);
  assert.match(missing({ ...BLANK, part: true, ages: "10" }, WEIBULL, "cycles"), /cycles a unit adds a day/);
  // Work that replaces the part needs one.
  assert.match(missing({ ...BLANK, work: { ...BLANK_WORK, every: "100", effect: "replaces" } }, null, ""), /needs a part/);
});

test("every problem names its field, so Calculate can say it there and go to it", async () => {
  const { problems, PART_UNITS } = await import("./quickForecast.js");
  assert.equal(BLANK.partUnit, "hours");
  assert.equal(PART_UNITS[0], "hours");
  // The owner's case: typed Weibull, 23 old, unit not picked.
  assert.deepEqual(problems({ ...BLANK, part: true, ages: "23" }, WEIBULL, "").map((p) => p.field), ["unit"]);
  assert.deepEqual(problems({ ...BLANK, part: true }, null, "").map((p) => p.field), ["life", "age"]);
  // A typed life has no name of its own: "The part", never an auto-name.
  const typed = requestOf({ ...BLANK, part: true, ages: "23" }, { distribution_id: "weibull", params: [] }, "hours");
  assert.equal(typed.part.name, "The part");
  assert.deepEqual(problems({ ...BLANK, runPer: "week", work: { ...BLANK_WORK } }, null, "").map((p) => p.field), ["runHours", "every"]);
  assert.deepEqual(problems({ ...BLANK, part: true, ages: "23" }, WEIBULL, "hours"), []);
});

test("a constant failure rate doesn't ask for an age: it makes no difference", async () => {
  const { problems } = await import("./quickForecast.js");
  const flat = { distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 6000 }] };
  const f = { ...BLANK, part: true };
  assert.deepEqual(problems(f, flat, "hours"), []);
  assert.equal(requestOf(f, flat, "hours").part.age, 0);
  assert.equal(requestOf({ ...f, ages: "500" }, flat, "hours").part.age, 500);
  // A word typed is still said, and a failure-free time makes the age count again.
  assert.deepEqual(problems({ ...f, ages: "old" }, flat, "hours").map((p) => p.field), ["age"]);
  assert.deepEqual(problems(f, { ...flat, extras: { gamma: 1000 } }, "hours").map((p) => p.field), ["age"]);
  assert.equal(problems(f, { ...flat, extras: { gamma: 0 } }, "hours").length, 0);
});

test("a part with a list of ages counts the units; replaces only with a part", () => {
  const f = { ...BLANK, part: true, ages: "120 900 1,450", costIfFails: "900", work: { ...BLANK_WORK, every: "100", effect: "replaces" } };
  const body = requestOf(f, WEIBULL, "hours");
  assert.deepEqual(body.part.ages, [120, 900, 1450]);
  assert.equal(body.units, 3);
  assert.equal(body.part.cost_if_fails, 900);
  assert.equal(body.work.effect, "replaces");
  const noPart = requestOf({ ...f, part: false }, WEIBULL, "hours");
  assert.equal(noPart.work.effect, "none");
});

const OUT = {
  status: "ok", units: 1, months: 12, period_label: "months", running: { text: "20 h a day" },
  no_failure_before: { in_life_unit: 1063, days: 53.2 },
  lines: [
    { id: "work", owner: "Change engine oil", owner_kind: "task", number: "certain", times: { expected: 29 },
      every: { value: 250, unit: "hours" }, hours: { expected: 43.5 }, cost: { expected: 16312.5 }, spares: null,
      gaps: [{ view: "spares", text: "no spares each time" }] },
    { id: "failures", owner: "Engine", owner_kind: "failure", number: "simulated", method: "Simulated: 2,000 seeded runs",
      times: { expected: 0.69, interval: [0, 1], probability: 0.64 }, hours: null, cost: { expected: 124200, interval: [0, 180000] },
      spares: { expected: 0.69, interval: [0, 1] }, gaps: [{ view: "hours", text: "no hours if it fails" }] },
  ],
  totals: { hours: { expected: 43.5, interval: [43.5, 43.5], known: false, leaves_out: ["Engine failures (no hours if it fails)"] },
    cost: { expected: 140512.5, interval: [16312.5, 196312.5], known: true, leaves_out: [] },
    spares: { items: [{ name: "replacement part (Engine)", expected: 0.69, interval: [0, 1], number: "simulated" }], known: false, leaves_out: [] } },
  rows: [{ period: 1, work: 2, failures: 0.05, hours: 3, cost: 10000 }],
  part: { views: { costs: { per_period: [{ cost: { expected: 9000, interval: [0, 0] } }] } }, strategy: { per_period: [{ parts: { expected: 0.05, interval: [0, 0] } }] } },
};
const money = (v) => `$${Math.round(v).toLocaleString("en-GB")}`;

test("the answer is labelled tiles, the view's total first; gaps make it the known total", () => {
  const c = answerOf(OUT, "costs", money);
  assert.equal(c.lead, undefined);
  assert.deepEqual(c.tiles[0], { label: "Expected cost", value: "$140,513", hint: undefined });
  assert.deepEqual(c.tiles[1], { label: "Likely range", value: "$16,313–$196,313 · 90% two-sided" });
  const h = answerOf(OUT, "hours", money);
  assert.equal(h.tiles[0].hint, "Known hours only");
  assert.deepEqual(h.leavesOut, ["Engine failures (no hours if it fails)"]);
  assert.deepEqual(answerOf(OUT, "spares", money).tiles[0], { label: "Expected spares", value: "0.69", hint: "0–1 · 90% two-sided" });
  const many = { ...OUT, totals: { ...OUT.totals, spares: { ...OUT.totals.spares, items: [{ name: "replacement part (The part)", expected: 98.8, interval: [91, 107], number: "worked out" }] } } };
  assert.equal(answerOf(many, "spares", money).tiles[0].value, "99");
  // One unit, a part only: the chance of one or more is a tile.
  const only = { ...OUT, lines: [OUT.lines[1]] };
  assert.deepEqual(answerOf(only, "costs", money).tiles.at(-1), { label: "Chance of one or more", value: "64%" });
  // Schedule only: the total and the times done.
  const sched = { ...OUT, lines: [OUT.lines[0]], totals: { ...OUT.totals, hours: { expected: 43.5, interval: [43.5, 43.5], known: true, leaves_out: [] } } };
  assert.deepEqual(answerOf(sched, "hours").tiles.map((t) => [t.label, t.value]), [["Expected hours", "43.5 h"], ["Times done", "29"]]);
  assert.deepEqual(noFailureTile(OUT), { label: "90% chance of no failure before", value: "month 2", hint: "90% one-sided" });
  assert.equal(noFailureTile({}), null);
});

test("a line's cells: certain has no range; a gap says not given", () => {
  assert.deepEqual(lineCells(OUT.lines[0], "costs", money), { times: "29", amount: "$16,313", gap: null });
  const f = lineCells(OUT.lines[1], "hours", money);
  assert.equal(f.amount, null);
  assert.equal(f.gap, "no hours if it fails");
  assert.equal(lineCells(OUT.lines[1], "costs", money).times, "0.69 expected (0 to 1)");
});

test("by period: the certain work is added to both ends of the part's range", () => {
  const [r] = seriesOf(OUT, "costs");
  assert.equal(r.value, 10000);
  assert.equal(r.low, 1000);
  assert.equal(r.high, 1000);
});

test("by period: server rounding isn't added to the range as if it were certain work (#1178)", () => {
  // Month 1: the row's cost is the engine's mean rounded to 8 figures, so value − mean is 3.24e-6 of
  // float noise, not work. The engine's 90% range is $0 to $0 (a 4.5% chance of a failure): the range
  // must read $0 to $0, never "$3.24e-6" or "$0 to −$1.91e-6".
  const out = {
    lines: [],
    rows: [{ period: 1, work: 0, failures: 0.045, cost: 81.000003 }, { period: 2, work: 1, failures: 0.05, cost: 1890 }],
    part: { views: { costs: { per_period: [
      { cost: { expected: 80.99999976, interval: [0, 0] } },
      { cost: { expected: 90.0000019, interval: [0, 0] } }] } } },
  };
  const [m1, m2] = seriesOf(out, "costs");
  assert.deepEqual([m1.low, m1.high], [0, 0]);
  // Month 2: $1,800 of certain work plus the part's $0 to $0: $1,800 to $1,800.
  assert.ok(Math.abs(m2.low - 1800) < 1e-3 && Math.abs(m2.high - 1800) < 1e-3);
  assert.ok(m2.high >= m2.low && m1.high >= 0);
});

test("a what-if beside the answer: as planned, with the change, and the difference", async () => {
  const { changeText, requestOf: req, BLANK: B, BLANK_WORK: W } = await import("./quickForecast.js");
  const dollars = (v) => `$${Math.round(v).toLocaleString("en-GB")}`;
  assert.deepEqual(changeText({ expected: 140150 }, { expected: 179290 }, "costs", dollars),
    { planned: "$140,150", changed: "$179,290", diff: "+$39,140" });
  assert.equal(changeText({ expected: 2 }, { expected: 2 }, "hours").diff, "no change");
  const f = { ...B, part: true, ages: "9000", work: { ...W, every: "250", effect: "supports", impactK: "2.5", whatif: "stretch", whatifEvery: "500" } };
  const body = req(f, { distribution_id: "weibull", params: [] }, "hours");
  assert.equal(body.work.effect, "supports");
  assert.equal(body.work.impact_k, 2.5);
  assert.deepEqual(body.work.whatif, { interval: 500 });
  assert.equal(req({ ...f, work: { ...f.work, whatif: "drop" } }, { distribution_id: "weibull", params: [] }, "hours").work.whatif.drop, true);
});


test("the window: the month presets as before; days, operating hours or the part's own unit as a window", async () => {
  const { windowOf, windowUnits, windowWords, formWindowWords } = await import("./quickForecast.js");
  assert.deepEqual(windowOf({ horizon: "24", horizonUnit: "months" }), { months: 24 });
  assert.deepEqual(windowOf({ horizon: "18", horizonUnit: "months" }), { window: { value: 18, unit: "months" } });
  assert.deepEqual(windowOf({ horizon: "60", horizonUnit: "days" }), { window: { value: 60, unit: "days" } });
  assert.deepEqual(windowOf({ horizon: "500", horizonUnit: "operating hours" }), { window: { value: 500, unit: "hours" } });
  assert.deepEqual(windowOf({ horizon: "300", horizonUnit: "landings" }), { window: { value: 300, unit: "landings" } });
  // The part's own unit is offered only when it's a use (not hours, not the calendar).
  assert.deepEqual(windowUnits("landings"), ["days", "weeks", "months", "years", "operating hours", "landings"]);
  assert.deepEqual(windowUnits("hours"), ["days", "weeks", "months", "years", "operating hours"]);
  assert.equal(windowWords({ window: { text: "the next 300 landings (60 days)" }, months: null }), "the next 300 landings (60 days)");
  assert.equal(windowWords({ window: null, months: 24 }), "the next 2 years");
  assert.equal(formWindowWords({ horizon: "1", horizonUnit: "weeks" }), "the next 1 week");
  assert.equal(formWindowWords({ horizon: "12", horizonUnit: "months" }), "the next 12 months");
});

test("a window that can't be read, or in a unit the part doesn't have, is said beside it", async () => {
  const { BLANK, problems } = await import("./quickForecast.js");
  const model = { distribution_id: "weibull", params: [] };
  const f = { ...BLANK, part: true, ages: "100", usePerDay: "5" };
  assert.equal(problems({ ...f, horizon: "" }, model, "landings").find((p) => p.field === "horizon").text,
    "Enter how long the window is: so many days, weeks, months or more.");
  assert.ok(!problems({ ...f, horizon: "300", horizonUnit: "landings" }, model, "landings").some((p) => p.field === "horizon"));
  assert.ok(problems({ ...f, horizon: "300", horizonUnit: "landings" }, model, "cycles").some((p) => p.field === "horizon"));
  // A window in landings still needs the landings a unit adds a day.
  assert.ok(problems({ ...f, usePerDay: "", horizon: "300", horizonUnit: "landings" }, model, "landings").some((p) => p.field === "usePerDay"));
});

test("a budget goes with the request, and its chance of being passed is a tile on the cost view", () => {
  const body = requestOf({ ...BLANK, part: true, ages: "9000", budget: "100,000" }, WEIBULL, "hours");
  assert.equal(body.budget, 100000);
  assert.equal(requestOf({ ...BLANK, part: true, ages: "9000" }, WEIBULL, "hours").budget, undefined);
  const withBudget = { ...OUT, totals: { ...OUT.totals, cost: { ...OUT.totals.cost, budget: { amount: 100000, chance_above: 0.64, method: "worked out" } } } };
  const tiles = answerOf(withBudget, "costs", money).tiles;
  assert.deepEqual(tiles[2], { label: "Chance above $100,000", value: "64%", hint: "Worked out exactly" });
  // No chance (a simulated forecast): the reason is the note, no tile.
  const none = { ...OUT, totals: { ...OUT.totals, cost: { ...OUT.totals.cost, budget: { amount: 100000, chance_above: null, note: "No chance of passing the budget." } } } };
  const a = answerOf(none, "costs", money);
  assert.equal(a.note, "No chance of passing the budget.");
  assert.ok(!a.tiles.some((t) => t.label.startsWith("Chance above")));
});

test("the stock question: a time it needs is asked for once it's started, and the price goes with it", async () => {
  const { problems, requestOf, heldFor, BLANK } = await import("./quickForecast.js");
  const model = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 6000 }] };
  const form = (spares, more = {}) => ({ ...BLANK, part: true, units: "4", spares, ...more });
  const said = (f, view = "spares") => problems(f, model, "hours", view).map((p) => p.field);
  assert.deepEqual(said(form({})), []); // nothing typed: the use over the window is answered
  assert.deepEqual(said(form({ stock: "2" })), ["leadTime"]);
  assert.deepEqual(said(form({ repairable: true })), ["turnaround"]);
  assert.deepEqual(said(form({ repairable: true }), "costs"), []); // not asked there
  assert.deepEqual(said(form({ stock: "2", lead_time: "8" })), []);
  const body = requestOf(form({ lead_time: "8" }, { spareCost: "1,400" }), model, "hours", "2026-12-01");
  assert.equal(body.spares.unit_cost, 1400);
  assert.equal(requestOf(form({ lead_time: "8" }), model, "hours", "2026-12-01").spares.unit_cost, undefined);
  assert.equal(heldFor({ lead_time: "8", review: "1", review_unit: "months", per_failure: "2" }, 24), "24 units · lead time 8 weeks · stock checked every 1 month · 2 a failure");
  assert.equal(heldFor({ repairable: true, turnaround: "30", turnaround_unit: "days" }, 1), "1 unit · back from repair in 30 days");
});

test("the window says its last day, and the job due the day after it, which isn't counted", async () => {
  const { nextDueText, windowToWords } = await import("./quickForecast.js");
  const out = { months: 12, end: "2027-11-23", lines: [{ owner_kind: "failure" }, { owner_kind: "task", next_due: "2027-11-24" }] };
  assert.equal(windowToWords(out), "the next 12 months, to 23 Nov 2027");
  assert.equal(nextDueText(out), "The next one falls due on 24 Nov 2027, the day after this forecast ends: it isn\u2019t counted.");
  assert.equal(nextDueText({ ...out, lines: [{ owner_kind: "task" }] }), null);
  assert.equal(windowToWords({ months: 12 }), "the next 12 months");
});
