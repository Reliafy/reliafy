import { test } from "node:test";
import assert from "node:assert/strict";
import { assumes24hText, byPeriodCsv, cells, countText, headline, holdAt, holdGap, holdRows, holdSpan, hourColumns, metaLine, notCountedLines, percentText, planCompareRows, RANGE_NOTE, runningWords, spanToDay, tableRows, windowLastDay, windowNote, windowProblem, hoursCount, countedColumns, countedText, enoughText } from "./forecastLines.js";

// The conveyor gearbox (planning values): one shift as now against two shifts from 1 March.
test("an unsaved what-if plan beside the plan as it is: hours, failures, the chance of none, costs, services", () => {
  const side = {
    as_is: { hours: 2088, failures: 0.2053, failures_range: [0, 1], no_failure: 0.7996, failure_cost: 4515.77, planned_cost: 0, cost: 4515.77,
      services: [{ id: "t1", name: "Oil and inspection service", dates: ["2027-05-07", "2027-10-29"], moments: ["2027-05-07T15:00", "2027-10-29T15:00"] }] },
    whatif: { hours: 3664, failures: 0.3864, failures_range: [0, 1], no_failure: 0.6374, failure_cost: 8500.4, planned_cost: 0, cost: 8500.4,
      services: [{ id: "t1", name: "Oil and inspection service", dates: ["2027-04-02", "2027-06-30", "2027-09-24"],
        moments: ["2027-04-02T22:00", "2027-06-30T14:00", "2027-09-24T22:00"] }] },
  };
  const money = (v) => `$${Math.round(v).toLocaleString("en-GB")}`;
  const rows = Object.fromEntries(planCompareRows(side, money).map((r) => [r.key, r]));
  assert.equal(rows.hours.now, "2,088 h");
  assert.equal(rows.hours.alt, "3,664 h");
  assert.equal(rows.hours.change, "+1,576 h");
  assert.equal(rows.failures.alt, "0.386 (0 to 1)");
  assert.equal(rows.none.change, "−16 points");
  assert.equal(rows.unplanned.change, "+$3,985");
  assert.equal(rows["task:t1"].now, "7 May 2027, 15:00; 29 Oct 2027, 15:00");
  assert.equal(rows["task:t1"].alt, "2 Apr 2027, 22:00; 30 Jun 2027, 14:00; 24 Sep 2027, 22:00");
  assert.equal(rows["task:t1"].change, "+1");
  assert.equal(rows.planned.change, "no change");
  // #993: the service has no cost recorded, so the planned cost can't show the extra one: said, not "no change".
  const unpriced = (x) => ({ ...x, services: x.services.map((t) => ({ ...t, cost_known: false })) });
  const said = Object.fromEntries(planCompareRows({ as_is: unpriced(side.as_is), whatif: unpriced(side.whatif) }, money).map((r) => [r.key, r]));
  assert.equal(said.planned.change, "+1 service, cost unknown");
});

// The mower deck of the forecast plan (3.4), as the server answers it before a follow-on is recorded.
const OUT = {
  of: { kind: "position", months: 12 }, hours_basis: "Hours from the operating plan (About 12 hours a week)",
  lines: {
    lines: [
      { id: "task:g", kind: "planned", owner: "Grease deck spindles", number: "certain", how_often: "Every 50 hours",
        times: { expected: 12, interval: null }, hours: { expected: 2.4 }, cost: { expected: 216 }, spares: [], gaps: [],
        does: { kind: "supports", text: "Keeps it on its life: its whole life · failure rate × 3 if not done (Assumed)",
          marker: { assumed: true, title: "x" } } },
      { id: "task:i", kind: "planned", owner: "Inspect bearings for play", number: "certain", times: { expected: 6 },
        hours: { expected: 1.8 }, cost: { expected: 135 }, spares: [], gaps: [] },
      { id: "mode:0", kind: "failures", owner: "Spindle bearing worn out", number: "worked out", on: "3 positions",
        life: "Spindle bearing life", ages: [900, 900, 900], unit: "hours", found_share: 0.918,
        times: { expected: 1.65, interval: [0, 3] }, lines: ["mode:0:corrective", "mode:0:follow_on"], gaps: [] },
      { id: "mode:0:corrective", kind: "corrective", owner: "Spindle bearing worn out", number: "worked out",
        times: { expected: 0.135, interval: [0, 1] }, hours: null, cost: { expected: 121.7 },
        spares: [{ name: "a like item", expected: 0.135 }], gaps: [{ view: "hours", text: "no corrective response recorded" }] },
      { id: "mode:0:follow_on", kind: "follow_on", owner: "Spindle bearing worn out", number: "worked out",
        times: { expected: 1.51, interval: [0, 3] }, hours: null, cost: null, spares: [],
        gaps: [{ view: "cost", text: "nothing recorded for when an inspection finds it" }] },
    ],
    totals: {
      hours: { expected: 4.2, interval: [4.2, 4.2], known: false, leaves_out: ["hours to put failures right"] },
      cost: { expected: 472.7, interval: [351, 1251], known: false, leaves_out: ["found at an inspection"],
        by_kind: { planned: 351, follow_on: 0, corrective: 121.7 } },
      spares: { items: [], like_items: { expected: 1.65, interval: [0, 3] }, known: true, leaves_out: [] },
    },
  },
};
const money = (v) => `$${Math.round(v).toLocaleString("en-GB")}`;

test("rows: tasks first, then each failure mode with its follow-on and corrective lines under it", () => {
  const rows = tableRows(OUT.lines);
  assert.deepEqual(rows.map((r) => [r.owner, r.depth]), [
    ["Grease deck spindles", 0], ["Inspect bearings for play", 0], ["Spindle bearing worn out", 0],
    ["Corrective: after a failure", 1], ["Follow-on: found at an inspection", 1]]);
  assert.match(rows[0].meta, /Keeps it on its life/);
  assert.doesNotMatch(rows[0].meta, /restores/);
  assert.equal(rows[2].meta, "3 positions · Spindle bearing life · finds 92% in time");
});

test("cells: certain counts have no range; a gap is said, never filled", () => {
  const [g, , mode, corr, follow] = tableRows(OUT.lines).map((r) => cells(r.line, money));
  assert.equal(g.times, "12");
  assert.equal(g.number, "From the schedule");
  assert.equal(mode.times, "1.65 (0 to 3)");
  assert.equal(corr.cost.text, "$122");
  assert.equal(corr.hours.text, null);
  assert.equal(corr.hours.gap, "no corrective response recorded");
  assert.equal(follow.cost.gap, "nothing recorded for when an inspection finds it");
});

test("the headline: labelled tiles, the total with its 90% two-sided range, then the split by kind", () => {
  const h = headline(OUT, "costs", money);
  assert.equal(h.lead, undefined);
  assert.deepEqual(h.tiles, [{ label: "Cost", value: "$473", hint: "$351–$1,251 · 90% two-sided; known costs only" },
    { label: "Failures expected", value: "0.135", hint: "0–1 · 90% two-sided; the ones a check doesn't catch first" },
    { label: "Planned", value: "$351" }, { label: "Follow-on", value: "not known" }]);
  assert.deepEqual(h.more, [{ label: "Corrective", value: "$122" }]);
  assert.deepEqual(headline(OUT, "hours", money).tiles[0], { label: "Labour hours", value: "4.2 h", hint: "known labour hours only" });
  const sp = headline(OUT, "spares", money).tiles[0];
  assert.equal(sp.label, "Like items to replace failures");
  assert.equal(sp.value, "1.65");
  assert.match(sp.hint, /^0–3 · 90% two-sided$/);
  assert.equal(metaLine(OUT), "3 lives (age now 900 h each) · Hours from the operating plan (About 12 hours a week)");
  // Each life in its own line's unit: a model in days beside one in hours (they read "221, 234, 900 h").
  const mixed = { lines: { lines: [{ kind: "failures", unit: "days", ages: [221, 234] }, { kind: "failures", unit: "hours", ages: [900] }] } };
  assert.equal(metaLine(mixed), "3 lives (ages now 221 days, 234 days, 900 h)");
  const days = { lines: { lines: [{ kind: "failures", unit: "days", ages: [221, 234] }] } };
  assert.equal(metaLine(days), "2 lives (ages now 221, 234 days)");
  // One part is named, and the figure said to be its age.
  const one = { lines: { lines: [{ kind: "failures", unit: "hours", ages: [2986], where: "Impeller" }] } };
  assert.equal(metaLine(one), "Impeller, age now 2,986 h");
});

test("the failures figure says when it assumes running 24 h a day (#1010)", () => {
  const out = { ...OUT, totals: { ...(OUT.totals || {}), assumes_24h: true } };
  const tile = headline(out, "costs", money).tiles.find((t) => t.label === "Failures expected");
  assert.match(tile.hint, /assuming it runs 24 h a day: no duty or hours counter set$/);
  assert.doesNotMatch(headline(OUT, "costs", money).tiles.find((t) => t.label === "Failures expected").hint, /24 h/);
});

test("counts: three figures, a very small count reads \"≈ 0.002\", never a long float", () => {
  assert.equal(countText(0.00213456789012), "≈ 0.002");
  assert.equal(countText(0.0004), "≈ 0");
  assert.equal(countText(0.0006), "≈ 0.001");
  assert.equal(countText(6.79e-12), "≈ 0");
  assert.equal(countText(0), "0");
  assert.equal(countText(1.78214309), "1.78");
  assert.equal(countText(1234.5678), "1,230");
  assert.equal(countText(null), "—");
  const line = { id: "x", kind: "corrective", number: "worked out", times: { expected: 0.00213456789012, interval: [0, 0.00987654321098] },
    spares: [{ name: "a like item", expected: 0.00213456789012 }], gaps: [] };
  const c = cells(line, money);
  assert.equal(c.times, "≈ 0.002 (0 to ≈ 0.01)");
  assert.equal(c.spares, "≈ 0.002 × a like item");
  for (const text of [c.times, c.spares]) assert.doesNotMatch(text, /\d\.\d{4,}/);
});

test("a line so unlikely it's almost nothing: every number reads \"≈ 0\", never 6.79e-12", () => {
  const tiny = 6.79e-12;
  const line = { id: "x", kind: "follow_on", number: "worked out", times: { expected: tiny, interval: [0, tiny] },
    hours: { expected: tiny * 2 }, cost: { expected: tiny * 300 }, spares: [{ name: "a like item", expected: tiny }], gaps: [] };
  const c = cells(line, money);
  assert.equal(c.times, "≈ 0 (0 to ≈ 0)");
  assert.equal(c.hours.text, "≈ 0 h");
  assert.equal(c.cost.text, "≈ $0");
  assert.equal(c.spares, "≈ 0 × a like item");
  for (const text of [c.times, c.hours.text, c.cost.text, c.spares]) assert.doesNotMatch(text, /e-|0\.0{4,}/);
});

test("the headline's failures expected: the corrective lines added up, to the same figures", () => {
  const out = { of: { months: 12 }, lines: { lines: [
    { id: "a", kind: "corrective", times: { expected: 0.00198 } },
    { id: "b", kind: "corrective", times: { expected: 6.79e-12 } },
    { id: "c", kind: "follow_on", times: { expected: 0.271 } },
  ], totals: { cost: { expected: 2741, by_kind: { planned: 2741 } }, hours: { expected: 28.8 } } } };
  const tile = (h) => h.tiles.find((t) => t.label === "Failures expected");
  assert.deepEqual(tile(headline(out, "costs", money)), { label: "Failures expected", value: "≈ 0.002", hint: "the ones a check doesn't catch first" });
  assert.equal(tile(headline(out, "hours", money)).value, "≈ 0.002");
  assert.equal(tile(headline({ ...out, lines: { ...out.lines, lines: [] } }, "costs", money)), undefined);
});

// The dredge pump on its plan (a fortnight's campaign of set runs, then day shifts): its own hours by
// month, as RePyability's by_period gives them (planning values: Dec 488 = 64 + 280 + 144 h).
test("hours by month: the opened position's own, a total, and the CSV with every column", () => {
  const hours = [488, 336, 320, 368, 352, 336, 352, 352, 352, 352, 336, 352];
  const out = { totals: { hours: 4296 }, rows: hours.map((h, k) => ({ start: `p${k}`, end: `q${k}`, hours: h, tasks: 0,
    labour_hours: 0, planned_cost: 0, failures: 0.0646, unplanned_cost: 904.6 })) };
  const cols = hourColumns(out);
  assert.equal(cols.length, 1);
  assert.equal(cols[0].label, "Operating hours");
  assert.equal(cols[0].total, 4296);
  const csv = byPeriodCsv(out);
  assert.deepEqual(csv[0], ["from", "to", "operating_hours", "tasks", "labour_hours", "planned_cost", "failures", "unplanned_cost"]);
  assert.deepEqual(csv[1], ["p0", "q0", 488, 0, 0, 0, 0.0646, 904.6]);
});

// A class of units whose door engines wear by the kilometre: 460 km a day each, on the fleet's own plan.
test("a life in km: its distance by month in place of the hours, in the table and the CSV", () => {
  const out = { use_only: true, tasks: [], totals: { hours: 1416 }, use_basis: ["kilometres from the operating plan"],
    use_by_period: [{ unit: "kilometres", amounts: [14260, 12880], total: 27140, items: 512, positions: [{ id: "a", name: "D01" }] }],
    rows: [{ start: "2027-01-01", end: "2027-01-31", hours: 744, tasks: 0, labour_hours: 0, planned_cost: 0, failures: 8.03, unplanned_cost: null },
      { start: "2027-02-01", end: "2027-02-28", hours: 672, tasks: 0, labour_hours: 0, planned_cost: 0, failures: 7.32, unplanned_cost: null }] };
  assert.equal(hoursCount(out), false);
  const [km] = countedColumns(out);
  assert.deepEqual([km.label, km.unit, km.total], ["Distance, each", "km", 27140]);
  assert.equal(countedText(km.amounts[0], km.unit), "14,260 km");
  const csv = byPeriodCsv(out);
  assert.deepEqual(csv[0].slice(0, 4), ["from", "to", "Distance, each (km)", "tasks"]);
  assert.equal(csv[2][2], 12880);
  // A task by hours here: the hours are in it too. Two kinds of use: each says whose.
  assert.equal(hoursCount({ ...out, tasks: [{ by_use: true }] }), true);
  const two = countedColumns({ use_by_period: [out.use_by_period[0], { unit: "landings", amounts: [80, 72], total: 152, items: 1, positions: [{ id: "g", name: "Nose gear" }] }] });
  assert.deepEqual(two.map((u) => u.label), ["Distance: 512 positions, each", "Landings: Nose gear"]);
  assert.deepEqual(countedColumns({ rows: [] }), []);
});

test("a what-if in km sets the distance beside the plan's", () => {
  const side = { position: { id: "f", name: "Class fleet" }, as_is: { use: [{ unit: "km", total: 167900, items: 512 }], failures: 98.2, target_hours: 8760 },
    whatif: { use: [{ unit: "km", total: 200000, items: 512 }], failures: 118, target_hours: 8760 } };
  const [use] = planCompareRows(side);
  assert.deepEqual([use.key, use.label, use.now, use.alt, use.change], ["use", "Distance, each", "167,900 km", "200,000 km", "+32,100 km"]);
});

test("hours by month for a fleet with no plan of its own: one column per position with its own hours", () => {
  const out = { totals: { hours: null }, rows: [{ start: "a", end: "b", hours: null }],
    hours_by_position: [{ position: { id: "r1", name: "Rig 1" }, hours: [744], total: 8760 },
      { position: { id: "r2", name: "Rig 2" }, hours: [180], total: 2196 }] };
  const cols = hourColumns(out);
  assert.deepEqual(cols.map((c) => c.label), ["Rig 1: hours", "Rig 2: hours"]);
  assert.deepEqual(byPeriodCsv(out)[0].slice(2, 4), ["Rig 1: hours", "Rig 2: hours"]);
  assert.deepEqual(hourColumns({ rows: [{ hours: null }] }), []);
});

test("the headline's total tile carries its range; the window stays on the card's controls", () => {
  const out = { of: { starts_later: true, span_text: "7 Dec 2026 to 20 Dec 2026" },
    lines: { lines: [], totals: { cost: { expected: 616, interval: [0, 14000], known: true, by_kind: { planned: 0 } } } } };
  const tile = headline(out, "costs").tiles[0];
  assert.equal(tile.label, "Cost");
  assert.equal(tile.value, "$616");
  assert.match(tile.hint, /\$0–\$14,000 · 90% two-sided/);
  const now = { of: { months: 12 }, lines: { lines: [], totals: { cost: { expected: 10, known: true } } } };
  assert.equal(headline(now, "costs").tiles[0].hint, undefined);
});

test("the chance of no failure at all: a tile, and no sentence", () => {
  const out = { of: { months: 1 }, totals: { no_failure: { probability: 0.9046, lives: 2, independent: true,
    text: "90.5% chance of no failure at all from 1 Dec 2026 to 31 Dec 2026 across the 2 lives here (Pump set PS-1), assuming they fail independently (each life's chance of none, multiplied)." } },
  lines: { lines: [{ kind: "corrective", times: { expected: 0.0977 } }], totals: { cost: { expected: 1038, known: true, by_kind: { planned: 0, corrective: 1038 } } } } };
  const h = headline(out, "costs");
  const tile = h.tiles.find((t) => t.label === "No failure at all");
  assert.equal(tile.value, "90.5%");
  assert.equal(tile.hint, "2 lives, independent");
  assert.equal(h.chance, undefined);
  assert.equal(percentText(0.03225), "3.23%");
  assert.equal(percentText(0.0004), "under 0.1%");
  assert.equal(percentText(0.99995), "over 99.9%");
  // Beside a service level, each chance reads on its own side of it.
  assert.deepEqual([0.9604, 0.9536].map((p) => enoughText(p, 0.95)), ["96.0%", "95.4%"]);
  assert.deepEqual([0.95, 0.9496, 0.94996].map((p) => enoughText(p, 0.95)), ["95.0%", "94.96%", "94.996%"]);
  assert.deepEqual([0.99902, 0.99896, 0.0004, 1].map((p) => enoughText(p, 0.999)), ["over 99.9%", "99.896%", "under 0.1%", "100%"]);
  assert.equal(enoughText(null, 0.95), "\u2014");
});

test("the headline's failures carry their 90% two-sided range; one rounding for the chance of none", () => {
  // The dredge impeller (ANA-OPS-01): 0.803 failures (0 to 2); the chance of none 27.3% in the sentence and the tile.
  const out = { of: { months: 12 }, totals: { failures: 0.8031, failures_range: [0, 2],
    no_failure: { probability: 0.2735, percent: "27.3%", lives: 1, text: "27.3% chance of no failure at all from 1 Dec 2026 to 30 Nov 2027." } },
  lines: { lines: [{ id: "c", kind: "corrective", times: { expected: 0.8031, interval: [0, 2] } }],
    totals: { cost: { expected: 11242, known: true, by_kind: { planned: 0, corrective: 11242 } },
      hours: { expected: 0, interval: [0, 0], known: false, leaves_out: ["hours to put failures right"] } } } };
  const h = headline(out, "costs");
  const tile = (label) => h.tiles.find((t) => t.label === label);
  assert.equal(tile("Failures expected").value, "0.803");
  assert.match(tile("Failures expected").hint, /90% two-sided/);
  assert.equal(tile("No failure at all").value, "27.3%");
  // Two lives on separate lines: the forecast's own range on all its failures, when it's the same figure.
  const two = { ...out, totals: { ...out.totals, failures: 0.07, failures_range: [0, 1] },
    lines: { ...out.lines, lines: [{ kind: "corrective", times: { expected: 0.05, interval: [0, 1] } }, { kind: "corrective", times: { expected: 0.02, interval: [0, 1] } }] } };
  assert.equal(headline(two, "costs").tiles.find((t) => t.label === "Failures expected").hint, "0–1 · 90% two-sided");
  // Hours with none known: the failures lead, and that the hours aren't recorded is said under it (#993),
  // never "0 h known hours" nor "Hours not known" as the answer.
  const hrs = headline(out, "hours");
  assert.equal(hrs.tiles[0].label, "Failures expected");
  assert.equal(hrs.tiles[0].value, "0.803");
  assert.match(hrs.gap, /^The labour hours aren't recorded for this work/);
  assert.ok(!hrs.tiles.some((t) => /0 h|not known/.test(t.value)));
  assert.deepEqual(headline({ ...out, lines: { ...out.lines, lines: [] } }, "hours").tiles[0], { label: "Labour hours", value: "Not recorded" });
});

test("the Hours forecast leads with the hours it runs, where they're its own", () => {
  const out = { of: { months: 12 }, hours_source: "plan", totals: { failures: 0.827, hours: 4176 }, rows: [{ hours: 112 }, { hours: 4064 }],
    lines: { lines: [{ id: "c", kind: "corrective", times: { expected: 0.827, interval: [0, 2] } }],
      totals: { hours: { expected: 0, known: false }, cost: { expected: 11582, known: true } } } };
  assert.deepEqual(headline(out, "hours").tiles[0], { label: "Operating hours", value: "4,176 h", hint: "From its operating plan" });
  assert.equal(headline({ ...out, hours_source: "rate" }, "hours").tiles[0].hint, "At its readings' rate");
  assert.equal(headline(out, "costs").tiles[0].label, "Cost");
  // Nothing in it to forecast: the hours it runs are still there to read.
  const bare = { ...out, totals: { hours: 4176 }, lines: { lines: [], totals: { hours: { expected: 0 }, cost: { expected: 0 } } } };
  assert.deepEqual(headline(bare, "hours").tiles.map((t) => t.label), ["Operating hours"]);
  // Positions with hours of their own and none here: no one figure for them all.
  const many = { ...out, rows: [{ hours: null }], hours_by_position: [{ position: { id: "a", name: "A" }, hours: [10], total: 10 }] };
  assert.equal(headline(many, "hours").tiles[0].label, "Failures expected");
});

test("nothing to forecast from is said, never a bare 0 h (a rig with no duty and nothing fitted)", () => {
  const out = { of: { months: 12 }, totals: { failures: null },
    lines: { lines: [], not_counted: [{ kind: "not_forecast", text: "Hydraulic pump: nothing fitted here" }],
      totals: { hours: { expected: 0, interval: [0, 0], known: true }, cost: { expected: 0, interval: [0, 0], known: true } } } };
  for (const view of ["hours", "costs"]) {
    const h = headline(out, view);
    assert.deepEqual(h.tiles, []);
    assert.match(h.gap, /^Nothing here has a task, or an item fitted with a life model/);
    assert.match(h.gap, /See Not counted for what's missing\.$/);
  }
});

test("hours worked out from the hour meter's readings are said on the number (no duty set)", () => {
  const out = { of: { months: 12 }, hours_source: "rate", hours_rate_per_day: 23.684,
    totals: { failures: 1.269, failures_range: [0, 3], hours: 8645 },
    rows: [{ hours: 720 }, { hours: 7925 }],
    lines: { lines: [{ id: "c", kind: "corrective", times: { expected: 1.269, interval: [0, 3] } }],
      totals: { hours: { expected: 0, known: false }, cost: { expected: 11425, known: true } } } };
  assert.match(headline(out, "hours").tiles.find((t) => t.label === "Failures expected").hint, /at about 23\.7 h a day, worked out from its hour-meter readings \(no duty set\)$/);
  assert.match(headline(out, "costs").tiles.find((t) => t.label === "Failures expected").hint, /23\.7 h a day, worked out from its hour-meter readings/);
  assert.equal(hourColumns(out)[0].label, "Operating hours (about 23.7 h a day from its readings)");
  // A duty set: nothing to add.
  assert.doesNotMatch(headline({ ...out, hours_source: "plan" }, "hours").tiles.find((t) => t.label === "Failures expected").hint, /readings/);
});

test("how many to hold: per part at a service level, read off its count distribution", () => {
  // The drill fleet's pumps (SUP-OPS-01): P(<=4) 0.917, P(<=5) 0.979, so hold 5 at 95% and 4 at 90%.
  const cdf = [0.0323, 0.17, 0.42, 0.68, 0.917, 0.979, 0.996, 0.99999];
  const sp = { parts: [{ name: "Hydraulic pump fails", positions: 4, expected: 2.65, cdf }], like_items: { expected: 2.65, cdf } };
  const [row] = holdRows(sp, 0.95);
  assert.deepEqual([row.name, row.where, row.hold, row.enough, row.oneLess], ["Hydraulic pump fails", "4 positions", 5, 0.979, 0.917]);
  assert.equal(holdRows(sp, 0.9)[0].hold, 4);
  assert.equal(holdRows(sp, 0.95).length, 1); // one part: no "all like items" row
  const two = { ...sp, parts: [...sp.parts, { name: "Seal leaks", positions: 1, expected: 0.2, cdf: [0.82, 0.98, 0.99999] }] };
  assert.deepEqual(holdRows(two, 0.95).map((r) => [r.name, r.hold]), [["Hydraulic pump fails", 5], ["Seal leaks", 1], ["All like items", 5]]);
  assert.equal(holdAt([], 0.95), null);
});

test("the stock to hold says the time it covers", () => {
  assert.equal(holdSpan({ months: 12, window: null }), "12 months");
  assert.equal(holdSpan({ months: null, window: { value: 10, unit: "weeks" } }), "10 weeks");
  assert.equal(holdSpan({ window: { value: 1, unit: "months" } }), "1 month");
  assert.equal(holdSpan({ window: { value: 2000, unit: "operating hours" } }), "2,000 operating hours");
  assert.equal(holdSpan({ starts_later: true, span_text: "14 Dec 2026 to 24 Dec 2026", window: { value: 11, unit: "days" } }), "14 Dec 2026 to 24 Dec 2026");
});

test("how many to hold: which positions, by name or by their class", () => {
  const cdf = [0.7, 0.96, 1];
  const sp = { parts: [{ name: "PB-220 life", positions: 24, where: "24 positions: Pulley bearing", expected: 0.4, cdf },
    { name: "Motor life", positions: 1, where: "Motor 2", expected: 0.4, cdf }] };
  assert.deepEqual(holdRows(sp).map((r) => r.where), ["24 positions: Pulley bearing", "Motor 2"]);
});

test("a part to hold is named as the storeroom would, with its life model under it", () => {
  const cdf = [0.7, 0.96, 1];
  const part = (name, more) => ({ name, positions: 12, where: "12 positions: Drive bearing", expected: 0.4, cdf, ...more });
  const [row] = holdRows({ parts: [part("Bearing life", { part: "Drive bearing", part_number: "BRG-26K" })] });
  assert.deepEqual([row.name, row.where], ["Drive bearing (BRG-26K)", "12 positions · Bearing life"]);
  assert.deepEqual(row.cdf, cdf);
  // Two failure modes of one part: each row says its own.
  const two = holdRows({ parts: [part("Seizes", { part: "Drive bearing" }), part("Cage breaks", { part: "Drive bearing" })] });
  assert.deepEqual(two.map((r) => [r.name, r.where]), [["Seizes", "12 positions: Drive bearing"], ["Cage breaks", "12 positions: Drive bearing"]]);
});

test("24 h a day is said once, with how many lives rest on it", () => {
  assert.equal(assumes24hText(null), null);
  assert.equal(assumes24hText({ lives: 12, of: 12 }), "All 12 lives here are counted at 24 h a day: no duty is set, and no hours counter has the two readings a rate needs.");
  assert.equal(assumes24hText({ lives: 1, of: 12 }), "1 of the 12 lives here is counted at 24 h a day: no duty is set, and no hours counter has the two readings a rate needs.");
  assert.equal(assumes24hText({ lives: 1, of: 1 }), "The life here is counted at 24 h a day: no duty is set, and no hours counter has the two readings a rate needs.");
});

test("the window's last day, and a window to a last day (a campaign of 14 to 24 Dec)", () => {
  assert.equal(windowLastDay("2026-12-14", { value: "11", unit: "days" }), "2026-12-24");
  assert.equal(windowLastDay("2026-12-01", { value: "2", unit: "weeks" }), "2026-12-14");
  assert.equal(windowLastDay("2026-12-01", { value: "12", unit: "months" }), "2027-11-30");
  assert.equal(windowLastDay("2027-01-31", { value: "1", unit: "months" }), "2027-02-27");
  assert.equal(windowLastDay("2026-12-01", { value: "2000", unit: "operating hours" }), null);
  assert.equal(windowLastDay("2026-12-01", { value: "", unit: "days" }), null);
  assert.deepEqual(spanToDay("2026-12-14", "2026-12-24"), { value: "11", unit: "days" });
  assert.deepEqual(spanToDay("2026-12-14", "2026-12-14"), { value: "1", unit: "days" });
  assert.equal(spanToDay("2026-12-14", "2026-12-01"), null);
});

// #991: a window in operating hours is found without opening the unit list, and its sum is said where the
// window is set; a refusal says why instead, in its own box.
test("the line under the window: offers operating hours, says an hours window's sum, quiet on a refusal", () => {
  assert.match(windowNote({ value: "12", unit: "months" }, {}, null), /operating hours/);
  // Doors that wear by the km, with no task or life by hours: nothing about hours.
  assert.equal(windowNote({ value: "12", unit: "months" }, { use_only: true, tasks: [] }, null), "");
  const conv = "2,000 h ≈ 547 days at 3.66 h a day, so the window runs to the end of Tue 30 May 2028";
  assert.equal(windowNote({ value: "2000", unit: "operating hours" }, { of: { window: { conversion: conv } } }, null), conv);
  assert.match(windowNote({ value: "2000", unit: "operating hours" }, null, null), /operating plan/);
  assert.equal(windowNote({ value: "2000", unit: "operating hours" }, {}, "BP-2 has no duty and no hours readings"), "");
});

// #992: a date typed into the window's length is refused as you type, with what to do instead.
test("the window as typed: a date, a word, nothing or a part month is said; a number is fine", () => {
  assert.match(windowProblem({ value: "29 Dec", unit: "months" }), /"29 Dec" is a date, not a length.*"to"/);
  assert.match(windowProblem({ value: "29/12", unit: "days" }), /is a date/);
  assert.match(windowProblem({ value: "soon", unit: "days" }), /isn't a number/);
  assert.match(windowProblem({ value: "", unit: "days" }), /Type how long/);
  assert.match(windowProblem({ value: "0", unit: "days" }), /more than 0/);
  assert.match(windowProblem({ value: "1.5", unit: "months" }), /whole number/);
  assert.match(windowProblem({ value: "200", unit: "months" }), /at most 10 years/);
  for (const ok of [{ value: "12", unit: "months" }, { value: "16", unit: "days" }, { value: "2,000", unit: "operating hours" }]) {
    assert.equal(windowProblem(ok), null);
  }
});

test("a window that starts before today is refused, so its dates never sit over another window's figures", () => {
  const year = { value: "12", unit: "months" };
  assert.equal(windowProblem(year, { firstDay: "2026-12-01", today: "2026-12-23" }),
    "A forecast starts today (23 Dec 2026) or later: 1 Dec 2026 has passed. Change From.");
  assert.equal(windowProblem(year, { firstDay: "2026-12-23", today: "2026-12-23" }), null);
  assert.equal(windowProblem(year, { firstDay: "2027-02-01", today: "2026-12-23" }), null);
});

test("the range note says what a count's whole-number range means (#993)", () => {
  assert.match(RANGE_NOTE, /90% two-sided/);
  assert.match(RANGE_NOTE, /whole numbers/);
});

// FLT-J04: the truck has no hours of its own as planned (its five parts each have a meter, about
// 121 h each in the window); the what-if runs the truck 600 h. The hours row compared 606.84 h (the
// parts added up) with 600 h; now it is the truck's own hours on both sides, and each part's failures.
test("a plan what-if compares the position's own hours on both sides, and each part's failures", () => {
  const part = (id, f) => ({ position: { id, name: id }, failures: f });
  const side = {
    position: { id: "ht", name: "HT-02" },
    as_is: { hours: null, target_hours: null, failures: 0.2, hours_by_position: [1, 2, 3, 4, 5].map((k) => ({ position: { id: `p${k}` }, total: 121.368 })),
      parts: [part("Engine", 0.05), part("Pump", 0.15)], services: [] },
    whatif: { hours: 600, target_hours: 600, failures: 0.39, hours_by_position: [{ position: { id: "ht" }, total: 600 }],
      parts: [part("Engine", 0.09), part("Pump", 0.3)], services: [] },
  };
  const rows = Object.fromEntries(planCompareRows(side).map((r) => [r.key, r]));
  assert.equal(rows.hours.label, "Operating hours: HT-02");
  assert.equal(rows.hours.now, "—");
  assert.equal(rows.hours.alt, "600 h");
  assert.equal(rows.hours.change, "");
  assert.equal(rows["part:Pump"].label, "Pump: failures expected");
  assert.equal(rows["part:Pump"].change, "+0.15");
});

test("lives in km: the line under the header says what lays them on dates, not the hours; a fleet's ages as a range", () => {
  const km = "km from the operating plan (All the time; about 3,220 km a week, from Class fleet)";
  const group = (ages) => ({ kind: "failures", unit: "km", ages });
  const out = { use_basis: [km], use_only: true, hours_basis: "All the time (24 h a day)", lines: { lines: [group([357900, 189300])] } };
  assert.equal(metaLine(out), "2 lives (ages now 357,900, 189,300 km) · Km from the operating plan (All the time; about 3,220 km a week, from Class fleet)");
  assert.match(metaLine({ ...out, use_only: false }), / · All the time \(24 h a day\)$/);
  assert.match(metaLine({ ...out, tasks: [{ by_use: true }] }), / · All the time \(24 h a day\)$/);
  const fleet = { ...out, lines: { lines: [group([45000, 1, 2, 3, 4, 5, 512000].map((x) => x + 1000))] } };
  assert.match(metaLine(fleet), /^7 lives \(ages now 1,001 to 513,000 km\) · Km from/);
});

test("not counted: over three positions left out for one reason are one line, and the rest stay their own", () => {
  const engine = (n, reason = "this life is in km: nothing gives its km a day") => (
    { kind: "not_forecast", position: { id: `e${n}`, name: `Door engine D0${n}` }, text: `Door engine D0${n}: ${reason}`, link: `/maintenance/explorer?id=e${n}`, fix: "Open" });
  const pump = { kind: "no_response", position: { id: "p", name: "Pump" }, text: "Seal worn: no response if it fails", fix: "Add", link: "/p" };
  const got = notCountedLines([engine(1), pump, engine(2), engine(3), engine(4)]);
  assert.deepEqual(got[0].items[3], { name: "Door engine D04", link: "/maintenance/explorer?id=e4", fix: "Open" });
  delete got[0].items;
  assert.deepEqual(got, [
    { text: "4 positions (Door engine D01 and 3 more): this life is in km: nothing gives its km a day", link: "/maintenance/explorer?id=e1", fix: "Open the first", n: 4 },
    { text: pump.text, link: "/p", fix: "Add", n: 1 }]);
  // Three or fewer are listed, and another reason is another line.
  assert.equal(notCountedLines([engine(1), engine(2), engine(3)]).length, 3);
  assert.equal(notCountedLines([engine(1), engine(2), engine(3), engine(4, "nothing fitted here")]).length, 4);
  assert.deepEqual(notCountedLines(undefined), []);
});

test("spares: a life that couldn't be forecast is not known, never none recorded", () => {
  const out = (notCounted) => ({ of: { months: 12 }, totals: {}, lines: { lines: [], not_counted: notCounted, totals: { spares: { items: [], like_items: null } } } });
  const tile = (o) => headline(o, "spares").tiles.find((t) => t.label === "Spares");
  assert.equal(tile(out([{ kind: "not_forecast", text: "Engine: this life is in km" }])).value, "Not known");
  assert.equal(tile(out([])).value, "None recorded");
});

test("nothing to hold: which positions have a life and nothing fitted, and where to fit an item", () => {
  const link = (id) => `/asset-register/explorer?arrange=positions&root=r&sel=${id}&tab=models`;
  const slot = (id, name) => ({ kind: "not_forecast", position: { id, name }, text: `${name}: nothing fitted here`, fix: "Open", link: link(id) });
  const bare = (id, name) => ({ kind: "no_life_model", position: { id, name }, text: `${name}: no life model, so its failures are not forecast`, fix: "Link a model", link: link(id) });
  const out = (...rows) => ({ lines: { not_counted: rows } });
  // A built item: its couplings carry the design's life, and nothing says what is in them.
  assert.deepEqual(holdGap(out(bare("s", "Pump set"), slot("c", "Coupling"))), {
    text: "Nothing to hold for yet: Coupling has a life model and no item fitted, so there's no age to count failures from.",
    link: "/asset-register/explorer?arrange=positions&root=r&sel=c&tab=summary", fix: "Fit an item" });
  assert.equal(holdGap(out(slot("c", "Coupling 1"), slot("d", "Coupling 2"))).text,
    "Nothing to hold for yet: 2 positions have a life model and no item fitted, so there's no age to count failures from.");
  assert.equal(holdGap(out(slot("c", "Coupling 1"), slot("d", "Coupling 2"))).fix, "Fit an item at Coupling 1");
  assert.equal(holdGap(out(bare("s", "Pump set"))).text, "Nothing to hold for yet: Pump set has no life model, so no failures are counted.");
  assert.equal(holdGap(out()).link, null);
  // Nothing fitted and no life on it or in it (the server lists neither): where a life goes on.
  const from = { kind: "position", name: "Drive tyre 1", link: "/asset-register/explorer?arrange=positions&tab=maintenance&sel=c&root=r" };
  assert.deepEqual(holdGap({ ...out(), from }), {
    text: "Nothing to hold for yet: Drive tyre 1 has no life model on it or on anything inside it, so no failures are counted.",
    link: "/asset-register/explorer?arrange=positions&tab=models&sel=c&root=r", fix: "Add a life model" });
  // Lives that count failures but give no stock are another matter: not said to have none.
  assert.equal(holdGap({ from, lines: { not_counted: [], lines: [{ kind: "failures" }] } }).link, null);
  // The list below it goes to the same place, not to the life model that's already there.
  assert.equal(notCountedLines([slot("c", "Coupling")])[0].fix, "Fit an item");
  assert.match(notCountedLines([slot("c", "Coupling")])[0].link, /tab=summary$/);
});

test("a task every one week reads 1 week", () => {
  const line = (how_often) => ({ id: "t", kind: "planned", owner_kind: "task", owner: "Leak check", number: "certain", how_often, position: { name: "Pump set 1" }, times: { expected: 53 } });
  const meta = (how) => tableRows({ lines: [line(how)] })[0].meta;
  assert.equal(meta("1 weeks"), "1 week · Pump set 1");
  assert.equal(meta("3 months"), "3 months · Pump set 1");
  assert.equal(meta("the first Saturday of every month"), "the first Saturday of every month · Pump set 1");
});

test("how the lives run, beside the stock to hold: one way as it is, several with how many each", () => {
  const way = (text, lives) => ({ text, lives });
  assert.deepEqual(runningWords(null), []);
  assert.deepEqual(runningWords({ ways: [way("About 5,200 hours a year", 4)] }), ["About 5,200 hours a year"]);
  assert.deepEqual(runningWords({ ways: [way("All the time, 24 h a day (no duty set)", 3), way("About 5,200 hours a year", 1)] }),
    ["3 lives: all the time, 24 h a day (no duty set)", "1 life: about 5,200 hours a year"]);
  const five = runningWords({ ways: ["A", "B", "C", "D", "E"].map((t) => way(t, 2)) });
  assert.deepEqual([five.length, five[3]], [4, "and 2 other ways of running"]);
});
