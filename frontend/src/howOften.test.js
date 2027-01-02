import { test } from "node:test";
import assert from "node:assert/strict";
import {
  formFromPackage, formFromTask, howOftenProblem, newTaskHow, packageBody, previewFor, ruleOf, stepChoices, taskAnchor, taskBody, typesFor,
} from "./howOften.js";

const TODAY = "2026-12-01";

test("the types offered: running hours only with a unit of use, a rule only with patterns, shutdowns on a position", () => {
  const all = ["days", "weeks", "months", "years", "hours", "km"];
  assert.deepEqual(typesFor(all, { shutdowns: true }).map((t) => t.value), ["hours", "interval", "rule", "shutdowns"]);
  assert.deepEqual(typesFor(["days", "weeks", "months", "years"]).map((t) => t.value), ["interval", "rule"]);
  assert.deepEqual(typesFor(["weeks", "months"], { patterns: false }).map((t) => t.value), ["interval"]);
});

test("a task on the first Saturday of every month: its form, its rule and its body", () => {
  const form = formFromTask({ interval: 1, unit: "months", rule: { kind: "monthly", every: 1, weekday: "Saturday", nth: 1 } });
  assert.equal(form.type, "rule");
  assert.equal(form.step, "months:1");
  assert.deepEqual(ruleOf(form), { kind: "monthly", every: 1, weekday: "Saturday", nth: 1 });
  assert.deepEqual(taskBody(form, TODAY), { interval: 1, unit: "months", also_interval: 0, also_unit: null,
    rule: { kind: "monthly", every: 1, weekday: "Saturday", nth: 1, anchor: TODAY }, start: "" });
});

test("a first due date: sent as the start, and a rule counts from it (PLN-SCH-02)", () => {
  const form = { ...formFromTask({ interval: 4, unit: "weeks", rule: { kind: "weekly", every: 4, weekdays: ["Monday"] } }),
    firstDue: "2027-01-04" };
  const body = taskBody(form, "2026-12-06");
  assert.equal(body.start, "2027-01-04");
  assert.deepEqual(body.rule, { kind: "weekly", every: 4, weekdays: ["Monday"], anchor: "2027-01-04" });
  assert.equal(taskAnchor(null, "2026-12-06", form), "2027-01-04");
  assert.match(moreScheduleSummary(form), /first due 4 Jan 2027/i);
  // Read back from a task with one set; a task by use takes none.
  assert.equal(formFromTask({ interval: 3, unit: "months", first_due: "2027-02-01" }).firstDue, "2027-02-01");
  assert.equal("start" in taskBody({ ...formFromTask({ interval: 500, unit: "hours" }), firstDue: "2027-01-04" }), false);
});

test("1 March and 1 September; the last day of each quarter; every second Tuesday", () => {
  const base = formFromTask({ interval: 1, unit: "months" });
  const marSep = { ...base, type: "rule", step: "months:6", pattern: "day", day: "1", startMonth: "3" };
  assert.deepEqual(ruleOf(marSep, TODAY), { kind: "monthly", every: 6, day: 1, anchor: "2026-03-01" });
  const quarter = { ...base, type: "rule", step: "months:3", pattern: "lastday", startMonth: "3" };
  assert.deepEqual(ruleOf(quarter, TODAY), { kind: "monthly", every: 3, day: 31, anchor: "2026-03-01" });
  const tuesdays = { ...base, type: "rule", step: "weeks:2", pattern: "weekday", weekday: "Tuesday" };
  assert.deepEqual(ruleOf(tuesdays, TODAY), { kind: "weekly", every: 2, weekdays: ["Tuesday"], anchor: TODAY });
  // A saved rule reads back the same.
  assert.equal(formFromTask({ interval: 3, unit: "months", rule: { kind: "monthly", every: 3, day: 31, anchor: "2026-03-01" } }).pattern, "lastday");
  assert.equal(formFromTask({ interval: 6, unit: "months", rule: { kind: "monthly", every: 6, day: 1, anchor: "2026-03-01" } }).startMonth, "3");
  // The last day of February each year is the 29th (a leap year's; the 28th in others).
  assert.equal(ruleOf({ ...base, type: "rule", step: "years:1", pattern: "lastday", month: "2" }).day, 29);
});

test("at shutdowns: its rule, its body and its preview needs the position", () => {
  const form = formFromTask({ interval: 12, unit: "months", rule: { kind: "shutdowns", every: 12, unit: "months" } });
  assert.equal(form.type, "shutdowns");
  assert.deepEqual(taskBody(form).rule, { kind: "shutdowns", every: 12, unit: "months" });
  assert.equal(previewFor(form, { from: TODAY }).request, null);
  assert.deepEqual(previewFor(form, { from: TODAY, positionId: "p1" }).request,
    { start: TODAY, after: false, count: 5, rule: { kind: "shutdowns", every: 12, unit: "months" }, position_id: "p1" });
  assert.equal(howOftenProblem({ ...form, every: "1.5" }), "Give a whole number here.");
});

test("by use, with a calendar limit too: the preview asks for the calendar limit's dates", () => {
  const form = { ...formFromTask({ interval: 2000, unit: "hours" }), also: "12", alsoUnit: "months" };
  assert.equal(form.type, "hours");
  assert.deepEqual(taskBody(form), { interval: 2000, unit: "hours", also_interval: 12, also_unit: "months", rule: null });
  const p = previewFor(form, { from: TODAY });
  assert.deepEqual(p.request.rule, { kind: "every", every: 12, unit: "months" });
  assert.equal(p.lead, "By the 12-month limit");
  assert.match(previewFor({ ...form, also: "" }, { from: TODAY }).note, /^By operating hours/);
  // A plain interval with a second calendar limit: both go to the server, the sooner each time.
  const both = { ...formFromTask({ interval: 6, unit: "months" }), also: "20", alsoUnit: "weeks" };
  assert.deepEqual(previewFor(both, { from: TODAY, after: true }).request,
    { start: TODAY, after: true, count: 5, rule: { kind: "every", every: 6, unit: "months" }, also: { every: 20, unit: "weeks" } });
  // A part month goes as days.
  assert.deepEqual(previewFor({ ...both, every: "1.5", also: "" }, { from: TODAY }).request.rule, { kind: "every", every: 46, unit: "days" });
});

test("problems are said in words", () => {
  const form = formFromTask({ interval: 1, unit: "months" });
  assert.equal(howOftenProblem({ ...form, every: "" }), "Say how often: a number more than 0.");
  assert.equal(howOftenProblem({ ...form, type: "rule", pattern: "day", day: "32" }), "The day of the month is 1 to 31.");
  assert.equal(howOftenProblem({ ...form, also: "3", alsoUnit: "months" }).startsWith("The second limit needs"), true);
  assert.equal(howOftenProblem(form), null);
  assert.equal(previewFor({ ...form, every: "" }, { from: TODAY }).request, null);
});

test("a package's cadence round-trips through the form", () => {
  const pkg = { cadence: { every: 1, unit: "years", weekday: "tuesday", nth: 1, month: 11, anchor: TODAY } };
  const form = formFromPackage(pkg);
  assert.deepEqual(packageBody(form), { every: 1, unit: "years", weekday: "tuesday", nth: 1, month: 11 });
  const plain = formFromPackage({ cadence: { every: 2, unit: "weeks", anchor: "2026-11-02" } });
  assert.deepEqual(packageBody(plain), { every: 2, unit: "weeks", clear_pattern: true });
  // On set dates, a plain interval counts from its anchor.
  assert.deepEqual(previewFor(plain, { from: TODAY, anchor: "2026-11-02", fixed: true }).request.rule,
    { kind: "every", every: 2, unit: "weeks", anchor: "2026-11-02" });
});

test("a rule's step not in the list (every 9 weeks, from Optimise) is still offered", () => {
  assert.equal(stepChoices("weeks:9").at(-1)[1], "every 9 weeks");
  assert.equal(stepChoices("months:1").length, stepChoices(null).length);
});

// #993: a new task on a position with an hours counter starts by running hours; otherwise by months.
test("a new task's How often: hours where there's an hours counter, else months", () => {
  assert.deepEqual([newTaskHow(["hours"]).type, newTaskHow(["hours"]).unit], ["hours", "hours"]);
  assert.equal(newTaskHow(["h", "km"]).unit, "hours");
  assert.deepEqual([newTaskHow([]).type, newTaskHow([]).unit], ["interval", "months"]);
  assert.equal(newTaskHow(["km"]).unit, "months");
  assert.equal(newTaskHow(["hours"]).every, "");
});

// ---- a season and excluded dates (gap 2.7) ----
import { excludedRows, monthsBetween, moreScheduleSummary, seasonBody, seasonEnds, seasonProblem, takesSeason } from "./howOften.js";

test("a season runs from one month to another, across the new year", () => {
  assert.deepEqual(monthsBetween(10, 3), [10, 11, 12, 1, 2, 3]);
  assert.deepEqual(monthsBetween(4, 4), [4]);
  assert.equal(monthsBetween(5, 4), null); // all twelve: no season
  assert.deepEqual(seasonEnds({ months: [1, 2, 3, 10, 11, 12] }), { from: "10", to: "3" });
  assert.equal(seasonEnds({ months: [1, 3] }), null);
  assert.equal(seasonEnds({ start: "10-01", end: "03-31" }), null);
});

test("a saved task's season and excluded dates round-trip through the form", () => {
  const form = formFromTask({ interval: 1, unit: "months", season: { months: [10, 11, 12, 1, 2, 3] },
    excluding: ["2026-12-25", ["2026-12-24", "2027-01-02"]] });
  assert.ok(takesSeason(form));
  assert.deepEqual(excludedRows(["2026-12-25"]), [{ from: "2026-12-25", to: "" }]);
  assert.deepEqual(seasonBody(form), { season: { months: [10, 11, 12, 1, 2, 3] }, excluding: ["2026-12-25", ["2026-12-24", "2027-01-02"]] });
  const body = taskBody(form);
  assert.deepEqual([body.season, body.excluding.length], [{ months: [10, 11, 12, 1, 2, 3] }, 2]);
  // By hours: nothing to send but clears.
  assert.deepEqual([taskBody({ ...form, type: "hours", unit: "hours" }).season], [null]);
  assert.equal(seasonProblem({ excluding: [{ from: "2027-01-02", to: "2026-12-24" }] }), "An excluded range's last day comes after its first.");
  assert.equal(moreScheduleSummary(form), "October to March only · 2 excluded dates");
});

test("a season can start and end on a day (SUP-SCH-01: 12 June to 4 October)", async () => {
  const { daysInMonth, seasonFrom, seasonSpan, seasonWords } = await import("./howOften.js");
  assert.deepEqual(seasonFrom({ from: "6", fromDay: "12", to: "10", toDay: "4" }), { start: "06-12", end: "10-04" });
  // A day left blank is the month's first or last.
  assert.deepEqual(seasonFrom({ from: "6", fromDay: "12", to: "10", toDay: "" }), { start: "06-12", end: "10-31" });
  assert.deepEqual(seasonFrom({ from: "12", fromDay: "", to: "2", toDay: "10" }), { start: "12-01", end: "02-10" });
  // Whole months stay months; a day past the month's end is its last.
  assert.deepEqual(seasonFrom({ from: "10", fromDay: "", to: "3", toDay: "" }), { months: [10, 11, 12, 1, 2, 3] });
  assert.deepEqual(seasonFrom({ from: "4", fromDay: "31", to: "4", toDay: "" }), { start: "04-30", end: "04-30" });
  assert.equal(seasonFrom({ from: "" }), null);
  assert.equal(daysInMonth(2), 29);
  // Back into the boxes, and in words.
  assert.deepEqual(seasonSpan({ start: "06-12", end: "10-04" }), { from: "6", fromDay: "12", to: "10", toDay: "4" });
  assert.deepEqual(seasonSpan({ start: "06-01", end: "10-31" }), { from: "6", fromDay: "", to: "10", toDay: "" });
  assert.deepEqual(seasonSpan({ months: [6, 7, 8] }), { from: "6", to: "8", fromDay: "", toDay: "" });
  assert.equal(seasonWords({ start: "06-12", end: "10-04" }), "12 June to 4 October");
  assert.equal(moreScheduleSummary({ type: "interval", unit: "weeks", season: { start: "06-12", end: "10-04" } }),
    "12 June to 4 October only");
});

test("every date in a window: the preview's request until the window's last day, and a CSV", async () => {
  const { WINDOW_MONTHS, datesCsv, windowEnd, windowRequest } = await import("./howOften.js");
  assert.ok(WINDOW_MONTHS.includes(12));
  assert.equal(windowEnd("2027-01-01", 12), "2027-12-31");
  assert.equal(windowEnd("2027-06-12", 3), "2027-09-11");
  assert.equal(windowEnd("2028-02-29", 12), "2029-02-28");
  const req = { rule: { kind: "weekly", weekdays: ["Monday"] }, start: "2027-01-01", after: false, count: 5,
    season: { start: "06-12", end: "10-04" }, excluding: ["2027-06-14"] };
  assert.deepEqual(windowRequest(req, 12), { rule: req.rule, start: "2027-01-01", after: false,
    season: req.season, excluding: req.excluding, until: "2027-12-31" });
  assert.equal(windowRequest(null, 12), null);
  assert.equal(datesCsv(["2027-06-21", "2027-10-04"]), "date,weekday\n2027-06-21,Monday\n2027-10-04,Monday\n");
});

// PLN-HND-01: "last done 15 Oct 2026" can be said on a task from the task pane.
import { lastDoneChange } from "./howOften.js";
test("a task's Last done box sends only a change", () => {
  assert.equal(lastDoneChange({ last_done: null }, "2026-10-15"), "2026-10-15");
  assert.equal(lastDoneChange({ last_done: "2026-10-15" }, "2026-10-15"), null);
  assert.equal(lastDoneChange({ last_done: "2026-10-15" }, ""), "none");
  assert.equal(lastDoneChange({}, ""), null);
});
