import { test } from "node:test";
import assert from "node:assert/strict";
import { dailyRuns, dayAfter, dayRuns, formFromPlan, hoursByDay, hoursByMonth, hoursWords, parseRuns, planFromForm, planWords, runsBefore, stripStart, typicalWeek, otherUseWords, onlyByUse, ratesOfUse, monthsOfUse } from "./operatingPlan.js";

const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} ≠ ${b}`);

test("specific runs hand over to the background with no extra hours (the server gives the same)", () => {
  // Runs end Tue 03:30; the background is 3 h a day: Tue = 3.5 h of runs + 3 × 20.5 / 24.
  const form = { ...formFromPlan(null, "2026-11-14"), kind: "rate", rate: { amount: "3", per: "day" },
    specific: "2026-11-14 12:31, 2026-11-15 03:27\n2026-11-16 12:30\t2026-11-17 03:30" };
  const { plan, problem } = planFromForm(form);
  assert.equal(problem, undefined);
  assert.deepEqual(plan.specific[0].covers, ["2026-11-14T00:00", "2026-11-17T03:30"]);
  assert.match(planWords(plan), /; 2 set runs on top$/); // not "first": the usual running may come before them
  const days = Object.fromEntries(hoursByDay(plan, "2026-11-13", 6).map((d) => [d.date, d]));
  close(days["2026-11-13"].hours, 3);
  close(days["2026-11-14"].hours, 11 + 29 / 60);
  close(days["2026-11-15"].hours, 3 + 27 / 60);
  close(days["2026-11-17"].hours, 3.5 + 3 * 20.5 / 24);
  close(days["2026-11-18"].hours, 3);
  for (const d of Object.values(days)) close(d.hours, d.runs.reduce((t, r) => t + r.to - r.from, 0) + d.spread);
});

// Two shifts a day, Monday to Friday: 80 hours a week.
const LONG_DAYS = [{ days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], start: "06:00", stop: "22:00" }];

test("a week starts from 06:00 to 22:00, Monday to Friday", () => {
  assert.equal(planWords(planFromForm({ ...formFromPlan(null, "2026-11-14"), kind: "shifts" }).plan), "Monday to Friday, 06:00 to 22:00");
});

test("a repeating week: 80 hours, clipped where set runs cover, overnight shifts carry over", () => {
  const form = { ...formFromPlan(null, "2026-11-14"), kind: "shifts", shifts: LONG_DAYS };
  const { plan } = planFromForm(form);
  assert.equal(typicalWeek(plan), 80);
  assert.equal(hoursWords(typicalWeek(plan)), "about 80 hours a week");
  assert.equal(planWords(plan), "Monday to Friday, 06:00 to 22:00");
  const night = planFromForm({ ...form, shifts: [{ days: ["Friday"], start: "22:00", stop: "06:00" }] }).plan;
  assert.deepEqual(dayRuns(night, "2026-11-21").runs, [{ from: 0, to: 6, layer: "background" }]); // Saturday
  assert.equal(dayRuns(night, "2026-11-20").hours, 2); // Friday 22:00 to midnight
});

test("rosters, all the time, and runs only", () => {
  const base = formFromPlan(null, "2026-11-16");
  const roster = planFromForm({ ...base, kind: "roster" }).plan;
  close(typicalWeek(roster), 42);
  assert.equal(dayRuns(roster, "2026-11-19").hours, 12); // the 4th day on
  assert.equal(dayRuns(roster, "2026-11-20").hours, 0); // the 1st day off
  assert.equal(typicalWeek(planFromForm({ ...base, kind: "continuous" }).plan), 168);
  const runs = planFromForm({ ...base, kind: "runs", runs: "On,Off\n14/11/2026 12:31,15/11/2026 03:27" }).plan;
  assert.deepEqual(runs.background.runs, [["2026-11-14T12:31", "2026-11-15T03:27"]]);
  assert.equal(typicalWeek(runs), null);
  close(dayRuns(runs, "2026-11-15").hours, 3.45);
});

test("problems are said in words", () => {
  const base = formFromPlan(null, "2026-11-16");
  assert.match(planFromForm({ ...base, kind: "rate", rate: { amount: "30", per: "day" } }).problem, /only 24 hours/);
  assert.match(planFromForm({ ...base, kind: "shifts", shifts: [{ days: [], start: "06:00", stop: "22:00" }] }).problem, /tick the days/);
  assert.match(planFromForm({ ...base, kind: "shifts", shifts: [{ days: ["Monday"], start: "06:00", stop: "14:00" },
    { days: ["Monday"], start: "12:00", stop: "20:00" }] }).problem, /overlap/);
  assert.match(planFromForm({ ...base, kind: "runs", runs: "" }).problem, /at least one run/);
  // A roster day on that starts when it stops has no length (the library refuses it).
  assert.match(planFromForm({ ...base, kind: "roster", roster: { ...base.roster, start: "00:00", stop: "00:00" } }).problem,
    /start and stop are the same/);
  assert.match(parseRuns("2026-11-14 10:00, 2026-11-14 09:00").problems[0], /after the on time/);
  assert.match(parseRuns("2026-11-14 10:00, 2026-11-14 12:00\n2026-11-14 11:00, 2026-11-14 13:00").problems[0], /overlap/);
});

test("a saved plan reads back into the same form", () => {
  const { plan } = planFromForm({ ...formFromPlan(null, "2026-11-16"), kind: "rate", specific: "2026-11-16 08:00, 2026-11-16 12:00" });
  const again = planFromForm(formFromPlan({ plan, name: "x" }, "2026-11-16")).plan;
  assert.deepEqual(again, plan);
});

test("a plan keeps its utilisation through the form and says it", () => {
  const form = formFromPlan({ plan: { version: 1, background: { kind: "rate", amount: 3, per: "day" }, specific: [], utilisation: 0.82 } }, "2026-11-14");
  assert.equal(form.utilisation, 0.82);
  const { plan } = planFromForm(form);
  assert.equal(plan.utilisation, 0.82);
  assert.equal(planWords(plan), "About 3 hours a day, 82% utilisation");
  assert.equal(planFromForm({ ...form, utilisation: null }).plan.utilisation, undefined);
});

test("other use at a rate (400 km a day) goes with the plan and back", () => {
  const form = { ...formFromPlan(null, "2026-11-23"), kind: "shifts", shifts: LONG_DAYS, use: { amount: "400", meter: "km", per: "day" } };
  const { plan, problem } = planFromForm(form);
  assert.equal(problem, undefined);
  assert.deepEqual(plan.meters, [{ meter: "km", amount: 400, per: "day" }]);
  assert.equal(planWords(plan), "Monday to Friday, 06:00 to 22:00; about 400 km a day");
  // Where the people count in km, the km leads and when it runs follows.
  assert.equal(otherUseWords(plan), "About 400 km a day");
  assert.equal(planWords(plan, { use: false }), "Monday to Friday, 06:00 to 22:00");
  assert.equal(otherUseWords({ meters: [{ meter: "km", amount: 3220, per: "week" }, { meter: "landings", amount: 40, per: "day" }] }), "About 3,220 km a week, 40 landings a day");
  assert.equal(otherUseWords({}), "");
  assert.deepEqual(formFromPlan({ plan }, "2026-11-23").use, { amount: "400", meter: "km", per: "day" });
  assert.match(planFromForm({ ...form, use: { amount: "400", meter: "", per: "day" } }).problem, /what the other use counts/);
  assert.match(planFromForm({ ...form, use: { amount: "5", meter: "starts", per: "day" } }).problem, /come from how it runs/);
  assert.equal(planFromForm({ ...formFromPlan(null, "2026-11-23"), kind: "shifts" }).plan.meters, undefined);
});

test("the plan's words say what's entered: every day, and only real overnight times", async () => {
  const { overnightTimes, PLAN_KINDS } = await import("./operatingPlan.js");
  const form = { ...formFromPlan(null, "2026-11-22"), kind: "shifts", shifts: [{ days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], start: "08:00", stop: "16:00" }] };
  assert.equal(planWords(planFromForm(form).plan), "Every day, 08:00 to 16:00");
  assert.deepEqual(overnightTimes(form), []);
  assert.deepEqual(overnightTimes({ ...form, shifts: [{ days: ["Friday"], start: "22:00", stop: "06:00" }, { days: ["Saturday"], start: "22:00", stop: "06:00" }] }), [["22:00", "06:00"]]);
  assert.deepEqual(overnightTimes({ ...form, kind: "roster", roster: { ...form.roster, start: "19:00", stop: "07:00" } }), [["19:00", "07:00"]]);
  // No kind's description quotes clock times or amounts that could be read as the user's.
  for (const [, , hint] of PLAN_KINDS) assert.doesNotMatch(hint, /\d/);
});

test("with no plan the form opens empty: nothing picked, nothing to save, no hours to preview", () => {
  const form = formFromPlan(null, "2026-12-01");
  assert.equal(form.kind, "");
  const built = planFromForm(form);
  assert.equal(built.plan, undefined);
  assert.equal(built.empty, true);
  assert.equal(built.problem, "Pick how it runs.");
  // A saved plan opens as it is.
  const saved = { plan: { background: { kind: "rate", amount: 4000, per: "year", meter: "hours" } } };
  assert.equal(formFromPlan(saved, "2026-12-01").kind, "rate");
});

import { bookedRuns } from "./operatingPlan.js";

test("booked runs: how many, first and last day, hours added up", () => {
  const plan = { background: { kind: "continuous" }, specific: [
    { kind: "runs", runs: [["2027-01-05T06:00", "2027-01-05T22:00"], ["2027-01-04T06:00", "2027-01-04T22:00"]], covers: ["2027-01-04T00:00", "2027-01-05T22:00"] },
    { kind: "runs", runs: [["2027-01-17T20:00", "2027-01-18T02:30"]], covers: ["2027-01-17T00:00", "2027-01-18T02:30"] },
  ] };
  assert.deepEqual(bookedRuns(plan), { count: 3, from: "2027-01-04", to: "2027-01-18", hours: 38.5 });
  assert.equal(bookedRuns({ background: { kind: "continuous" } }), null);
  assert.equal(bookedRuns(null), null);
});

test("a campaign of the same run every day fills the runs box, one line a day", () => {
  // The dredge's 14 runs, 7 to 20 Dec, 06:00 to 02:00 the next morning: 20 h each, 280 h in all.
  const got = dailyRuns({ from: "2026-12-07", to: "2026-12-20", start: "06:00", stop: "02:00" });
  assert.equal(got.n, 14);
  assert.equal(got.lines[0], "2026-12-07 06:00, 2026-12-08 02:00");
  assert.equal(got.lines[13], "2026-12-20 06:00, 2026-12-21 02:00");
  const { runs, problems } = parseRuns(got.lines.join("\n"));
  assert.deepEqual(problems, []);
  assert.equal(runs.length, 14);
  const hours = runs.reduce((t, [a, b]) => t + (Date.parse(`${b}Z`) - Date.parse(`${a}Z`)) / 3600000, 0);
  assert.equal(hours, 280);
  // A day shift stays on its day; mistakes are said.
  assert.equal(dailyRuns({ from: "2026-12-07", to: "2026-12-07", start: "07:00", stop: "15:30" }).lines[0], "2026-12-07 07:00, 2026-12-07 15:30");
  assert.match(dailyRuns({ from: "2026-12-08", to: "2026-12-07", start: "06:00", stop: "02:00" }).problem, /before the first/);
  assert.match(dailyRuns({ from: "2026-12-07", to: "2026-12-20", start: "06:00", stop: "06:00" }).problem, /length/);
  assert.match(dailyRuns({ from: "", to: "2026-12-20", start: "06:00", stop: "02:00" }).problem, /first and last days/);
});

test("km or cycles alone: entered without saying when it runs, saved in the same shape, and read back the same", () => {
  const blank = { ...formFromPlan(null, "2026-12-23"), kind: "use" };
  assert.equal(planFromForm(blank).empty, true);
  assert.match(planFromForm(blank).problem, /how many km, cycles or landings/);
  assert.equal(planFromForm({ ...blank, use: { amount: "0", meter: "km", per: "week" } }).empty, false);
  assert.equal(planFromForm({ ...blank, use: { amount: "3220", meter: "", per: "week" } }).problem, "Say what it counts: km, cycles, landings.");
  // Runs and a utilisation entered for another way of running aren't carried into it.
  const { plan } = planFromForm({ ...blank, specific: "2026-12-24 06:00, 2026-12-24 08:00", utilisation: 0.5, use: { amount: "3220", meter: "km", per: "week" } });
  assert.deepEqual(plan, { version: 1, background: { kind: "continuous" }, specific: [], meters: [{ meter: "km", amount: 3220, per: "week" }] });
  assert.equal(onlyByUse(plan), true);
  const back = formFromPlan({ plan }, "2026-12-23");
  assert.equal(back.kind, "use");
  assert.deepEqual(planFromForm(back).plan, plan);
  // With hours of its own (shifts, set runs or a utilisation) it's a duty that also counts km.
  assert.equal(onlyByUse({ ...plan, background: { kind: "shifts", shifts: [] } }), false);
  assert.equal(onlyByUse({ ...plan, utilisation: 0.8 }), false);
  assert.equal(onlyByUse({ ...plan, meters: [] }), false);
});

test("a rate at other lengths of time, and month by month as the forecast counts it", () => {
  const km = { meter: "km", amount: 3220, per: "week" };
  assert.equal(ratesOfUse(km), "460 km a day · 3,220 km a week · 14,000 km a month · 168,000 km a year");
  const months = monthsOfUse(km, "2026-12-23");
  assert.deepEqual([months.length, months[0], months[1], months[11].month],
    [12, { month: "2027-01-01", amount: 14260 }, { month: "2027-02-01", amount: 12880 }, "2027-12-01"]);
});

test("hours by month: this month whole, a campaign that has passed still in it; a plan that starts later from its own day", () => {
  const { lines } = dailyRuns({ from: "2026-12-07", to: "2026-12-20", start: "06:00", stop: "02:00" });
  const form = { ...formFromPlan(null, "2026-12-23"), kind: "shifts", shifts: LONG_DAYS, specific: lines.join("\n") };
  const { plan } = planFromForm(form);
  const months = hoursByMonth(plan, { from: "2026-12-01", today: "2026-12-23" });
  assert.equal(months.length, 12);
  assert.deepEqual(months[0], { start: "2026-12-01", hours: 488 });
  assert.deepEqual(months.slice(1).map((m) => Math.round(m.hours)), [336, 320, 368, 352, 336, 352, 352, 352, 352, 336, 352]);
  // From today: only what's left of the month. From a later month: that month first.
  assert.deepEqual(hoursByMonth(plan, { from: "2026-12-23", today: "2026-12-23" })[0], { start: "2026-12-23", hours: 112 });
  assert.equal(hoursByMonth(plan, { from: "2027-02-15", today: "2026-12-23" })[0].start, "2027-02-15");
  assert.equal(hoursByMonth(plan, { from: "2027-02-15", today: "2026-12-23" })[1].start, "2027-03-01");
  assert.equal(hoursByMonth(plan, { from: "2025-01-01", today: "2026-12-23" })[0].start, "2026-12-01");
});

test("the preview's two weeks start at the first set run, a later start, or today", () => {
  const shifts = planFromForm({ ...formFromPlan(null, "2026-12-23"), kind: "shifts" }).plan;
  assert.equal(stripStart(shifts, { from: "2026-12-01", today: "2026-12-23" }), "2026-12-23");
  assert.equal(stripStart(shifts, { from: "2027-01-04", today: "2026-12-23" }), "2027-01-04");
  const { lines } = dailyRuns({ from: "2026-12-07", to: "2026-12-08", start: "06:00", stop: "02:00" });
  const campaign = planFromForm({ ...formFromPlan(null, "2026-12-23"), kind: "shifts", specific: lines.join("\n") }).plan;
  assert.equal(stripStart(campaign, { from: "2026-12-01", today: "2026-12-23" }), "2026-12-07");
  assert.equal(dayAfter("2026-12-23", 14), "2027-01-06");
  assert.equal(dayAfter("2027-01-06", -14), "2026-12-23");
});

test("set runs that start before the plan does are counted, so the page can say they're left out", () => {
  const runs = [["2026-12-07T06:00", "2026-12-08T02:00"], ["2026-12-22T06:00", "2026-12-23T02:00"], ["2026-12-23T06:00", "2026-12-24T02:00"]];
  const plan = { background: { kind: "continuous" }, specific: [{ runs }] };
  assert.deepEqual(runsBefore(plan, "2026-12-23"), { n: 2, of: 3, first: "2026-12-07" });
  assert.equal(runsBefore(plan, "2026-12-07"), null);
  assert.equal(runsBefore({ background: { kind: "continuous" } }, "2026-12-23"), null);
});
