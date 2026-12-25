import assert from "node:assert/strict";
import { test } from "node:test";
import {
  FILTERS, canMove, canStepBack, carriedTo, carryText, cellText, countLine, dayNote, entryHint, entryMeta, entryName, entryPath, entryWhen, hoursBody, hoursForm,
  hoursProblem, leftOutText, listedDays, loadText, moreText, notComparedText, overText, plusDays, rangeOf, rangeTitle, readCalendar, stepOf, stripsOf,
  stuckText, weekCell, weekText, weeksOf, withJobOn,
} from "./maintenanceCalendar.js";

const TODAY = "2027-01-14";
const job = { kind: "job", id: "w1", number: 12, name: "Fix the guard", on: "2027-01-20", due: "2027-01-20", planned_for: null, late: false,
  trade: "Fitter", hours: 3, subject: { kind: "position", id: "p1", name: "Motor", within: "Feed pump A" }, movable: true };
const visit = { kind: "visit", id: "k1", name: "Quarterly visit", on: "2027-02-01", package: true, tasks: 2, late: false, trade: "", hours: null,
  subject: { kind: "position", id: "p1", name: "Feed pump A", within: "" }, movable: true };
const box = (entries, on) => ({ ...(on ? { on, off: null, shutdowns: [] } : {}), entries, count: entries.length });

test("a month is whole weeks from Monday, its own days as a list, and a week is seven", () => {
  assert.deepEqual(rangeOf("month", "2027-01-14"), { start: "2026-12-28", end: "2027-01-31" });
  assert.deepEqual(rangeOf("month", "2027-02-28"), { start: "2027-02-01", end: "2027-02-28" });
  assert.deepEqual(rangeOf("month", "2027-05-31"), { start: "2027-04-26", end: "2027-06-06" }); // six weeks
  assert.deepEqual(rangeOf("month", "2027-01-14", { list: true }), { start: "2027-01-01", end: "2027-01-31" });
  // This month starts at this week (a list, at today): the weeks before hold nothing.
  assert.deepEqual(rangeOf("month", "2027-01-14", { today: TODAY }), { start: "2027-01-11", end: "2027-01-31" });
  assert.deepEqual(rangeOf("month", "2027-01-14", { today: TODAY, list: true }), { start: TODAY, end: "2027-01-31" });
  assert.deepEqual(rangeOf("month", "2027-02-01", { today: TODAY }), { start: "2027-02-01", end: "2027-02-28" });
  assert.deepEqual(rangeOf("month", "2027-02-01", { today: "2027-02-01" }), { start: "2027-02-01", end: "2027-02-28" });
  assert.deepEqual(rangeOf("week", "2027-01-17"), { start: "2027-01-11", end: "2027-01-17" }); // a Sunday
  assert.equal(weeksOf(Array(35).fill(0)).length, 5);
});

test("stepping goes to the month or week beside it, from any day in this one", () => {
  assert.equal(stepOf("month", "2027-01-31", 1), "2027-02-01");
  assert.equal(stepOf("month", "2027-01-31", -1), "2026-12-01");
  assert.equal(stepOf("week", "2027-01-14", 1), "2027-01-18");
  assert.equal(stepOf("week", "2027-01-14", -1), "2027-01-04");
  assert.deepEqual([["month", TODAY], ["month", "2027-02-01"], ["week", "2027-01-17"], ["week", "2027-01-18"]].map(([v, d]) => canStepBack(v, d, TODAY)),
    [false, true, false, true]);
});

test("what's shown has a title in words", () => {
  assert.equal(rangeTitle("month", "2027-01-14"), "January 2027");
  assert.equal(rangeTitle("week", "2027-01-14"), "11 Jan to 17 Jan 2027");
  assert.equal(rangeTitle("week", "2026-12-31"), "28 Dec 2026 to 3 Jan 2027");
});

test("the address says what's shown; nonsense in it is left out", () => {
  const read = readCalendar(new URLSearchParams("view=week&day=2027-03-02&on=p1&trade=Fitter"), TODAY);
  assert.deepEqual(read, { tab: "calendar", view: "week", day: "2027-03-02", narrow: { on: "p1", trade: "Fitter", person: "", priority: "" } });
  assert.deepEqual(readCalendar(new URLSearchParams("view=year&day=2027-02-31&tab=x"), TODAY),
    { tab: "calendar", view: "month", day: TODAY, narrow: { on: "", trade: "", person: "", priority: "" } });
  assert.equal(readCalendar(new URLSearchParams("day=2026-11-30"), TODAY).day, TODAY); // a day that's gone
});

test("a filter with nothing to choose isn't shown, and each has an everything choice first", () => {
  for (const f of FILTERS) {
    assert.deepEqual(f.choices({}), []);
    assert.equal(f.choices({ subjects: [{ value: "p1", label: "Feed pump A" }], trades: ["Fitter"],
      people: [{ uid: null, name: "Acme Pumps" }], priorities: ["urgent"] })[0].value, "");
  }
});

test("who it's assigned to and its priority are asked for as on the Orders list", () => {
  const read = readCalendar(new URLSearchParams("person=group:g1&priority=none"), TODAY);
  assert.deepEqual([read.narrow.person, read.narrow.priority], ["group:g1", "none"]);
  const [person, priority] = ["person", "priority"].map((k) => FILTERS.find((f) => f.key === k));
  const people = [{ uid: "u2", name: "Robin Hart" }, { uid: null, name: "Acme Pumps" }];
  const team = { members: [{ uid: "u1", name: "Sam Lee" }, { uid: "u2", name: "Robin Hart" }], groups: [{ id: "g1", name: "Fitters" }] };
  assert.deepEqual(person.choices({ people, team }).map((o) => o.value), ["", "me", "nobody", "u1", "u2", "group:g1", "name:Acme Pumps"]);
  assert.deepEqual(person.choices({ people: people.slice(1), team: { members: null, groups: [] } }).map((o) => o.value), ["", "nobody", "name:Acme Pumps"]);
  // The address's own choice can always be taken off, with nobody on anything now.
  assert.deepEqual(person.choices({ people: [] }, "name:Jo").at(-1), { value: "name:Jo", label: "Jo" });
  assert.deepEqual(priority.choices({ priorities: ["high"] }).map((o) => o.value), ["", "urgent", "high", "normal", "low", "none"]);
  assert.equal(priority.choices({ priorities: [] }, "urgent").length, 6);
});

test("an entry says what it's on, who does it and how long", () => {
  assert.equal(entryName(job), "#12 Fix the guard");
  assert.equal(entryMeta(job), "Motor in Feed pump A · Fitter · 3\u00a0h");
  assert.equal(entryMeta(visit), "Feed pump A · 2 tasks");
  const people = [{ uid: "u1", name: "Sam Lee" }, { uid: null, name: "Acme Pumps" }];
  assert.equal(entryMeta({ ...job, people }), "Motor in Feed pump A · Sam Lee +1 · Fitter · 3\u00a0h");
  assert.equal(entryMeta({ ...visit, people: [{ group_id: "g1", name: "Fitters" }] }), "Feed pump A · Anyone in Fitters · 2 tasks");
  assert.equal(entryPath(job), "/maintenance/work-orders/w1");
  assert.equal(entryPath(visit), "/maintenance/packages/k1");
  assert.match(entryPath({ ...visit, package: false, id: "t1" }), /sel=p1.*mtask=t1/);
  assert.equal(entryPath({ ...visit, package: false, subject: { kind: "item", id: "i1" } }), "/asset-register/items/i1");
});

test("what the stores won't have in time is said on it, and in full where it's cut short", () => {
  const part = (part_number, short, unit = "each") => ({ part: { part_number, unit }, short, lands: null });
  const short = { ...visit, priority: "high", short_parts: [part("S-100", 1), part("O-1", 2.5, "l"), part("F-20", 4), part("F-21", 4)] };
  assert.equal(entryMeta({ ...job, short_parts: short.short_parts.slice(0, 1) }), "Motor in Feed pump A · Fitter · 3\u00a0h · S-100 short by 1");
  assert.match(entryMeta(short), /^Feed pump A · 2 tasks · S-100 short by 1, O-1 short by 2\.5.* and 2 more parts$/);
  assert.deepEqual(entryHint(short).split("\n"), [entryName(short), entryMeta(short), "High", "Short of parts"]);
  assert.deepEqual(entryHint(job).split("\n"), [entryName(job), entryMeta(job)]);
  assert.deepEqual(entryHint({ ...job, by_law: true }).split("\n"), [entryName(job), entryMeta(job), "Required by law"]);
  assert.equal(entryMeta({ ...job, short_parts: [] }), entryMeta(job));
});

test("its date is said where it isn't the day it's on, or that day has gone", () => {
  assert.equal(entryWhen(job, TODAY), "");
  assert.equal(entryWhen({ ...job, planned_for: "2027-01-18", on: "2027-01-18" }, TODAY), "Due 20 Jan 2027");
  assert.equal(entryWhen({ ...job, due: "2027-01-03", on: "2027-01-03", late: true }, TODAY), "Late, due 3 Jan 2027");
  assert.equal(entryWhen({ ...visit, on: "2027-01-12" }, TODAY), "Due 12 Jan 2027, still on time");
  assert.equal(entryWhen({ ...visit, on: "2027-01-12", due: "2027-01-10", late: true }, TODAY), "Late, due 10 Jan 2027");
  assert.equal(entryWhen({ ...visit, due: "2027-01-10", late: true }, TODAY), "Late work in it, due 10 Jan 2027");
});

test("a job goes on any day from today; a visit only later, and only the next one", () => {
  assert.deepEqual(canMove(job, "2027-01-15", TODAY), { ok: true });
  assert.equal(canMove(job, "2027-01-13", TODAY).ok, false);
  assert.deepEqual(canMove(visit, "2027-02-03", TODAY), { ok: true });
  assert.match(canMove(visit, "2027-01-30", TODAY).why, /only move later/);
  assert.match(canMove({ ...visit, on: "2027-01-10" }, "2027-01-12", TODAY).why, /today or a later/);
  assert.match(canMove({ ...visit, movable: false }, "2027-02-03", TODAY).why, /Only the next visit/);
  assert.equal(stuckText(job), null);
  assert.match(stuckText({ ...visit, movable: false }), /Only the next visit can be deferred/);
  assert.match(stuckText({ ...visit, movable: false }, "skipped"), /can be skipped/);
});

test("the arrow keys carry it by days and weeks, inside the days shown", () => {
  const range = { start: "2026-12-28", end: "2027-01-31" };
  assert.equal(carriedTo("2027-01-20", "ArrowRight", range), "2027-01-21");
  assert.equal(carriedTo("2027-01-20", "ArrowUp", range), "2027-01-13");
  assert.equal(carriedTo("2027-01-31", "ArrowDown", range), null);
  assert.equal(carriedTo("2027-01-20", "Tab", range), null);
  assert.equal(carryText(job, "2027-01-21", TODAY), "#12 Fix the guard: Thu 21 Jan 2027.");
  assert.match(carryText(visit, "2027-01-20", TODAY), /Wed 20 Jan 2027\. A visit can only move later/);
});

test("a job dropped on a day is on it at once, and nowhere else", () => {
  const read = { late: box([]), no_date: box([]), days: [box([], "2027-01-19"), box([job], "2027-01-20"), box([visit], "2027-01-21")] };
  const after = withJobOn(read, job, "2027-01-21");
  assert.deepEqual(after.days.map((d) => [d.count, d.entries.map((e) => e.id)]), [[0, []], [0, []], [2, ["w1", "k1"]]]);
  assert.equal(after.days[2].entries[0].planned_for, "2027-01-21");
  const late = { ...job, on: "2027-01-03", late: true };
  const planned = withJobOn({ ...read, late: box([late]), days: [box([], "2027-01-19")] }, late, "2027-01-19");
  assert.equal(planned.late.count, 0);
  assert.equal(planned.days[0].entries[0].late, true); // planned, and late still
  assert.deepEqual(withJobOn(read, job, "2027-01-20").days[1].entries.length, 1);
});

test("the strips are what's on no day, and say when some of it is still on time", () => {
  const late = { ...job, on: "2027-01-03", late: true };
  const due = { ...visit, on: "2027-01-12" };
  assert.deepEqual(stripsOf(null), []);
  assert.deepEqual(stripsOf({ late: box([]), no_date: box([]) }), []);
  assert.deepEqual(stripsOf({ late: box([late]), no_date: box([job]) }).map((s) => [s.id, s.title, s.count]), [["late", "Late", 1], ["no_date", "No date yet", 1]]);
  assert.equal(stripsOf({ late: box([late, due]), no_date: box([]) })[0].title, "Late, or past its day");
  assert.equal(stripsOf({ late: box([due]), no_date: box([]) })[0].title, "Past its day");
});

test("a list leaves out the empty days and those gone, and keeps the ones that say something", () => {
  const days = [{ ...box([job], "2027-01-13") }, box([], TODAY), box([], "2027-01-15"), { ...box([], "2027-01-16"), off: { name: "" } },
    { ...box([], "2027-01-26"), off: { name: "Australia Day" } }, box([job], "2027-01-20")];
  assert.deepEqual(listedDays(days, TODAY).map((d) => d.on), [TODAY, "2027-01-26", "2027-01-20"]);
  assert.equal(dayNote(days[4], TODAY), "Australia Day");
  assert.equal(dayNote({ on: TODAY, off: { name: "" } }, TODAY), "Today · Not worked");
});

test("counts are in words", () => {
  assert.equal(moreText(84, 4), "80 more");
  assert.equal(moreText(4, 4), "");
  assert.equal(countLine(null), "Loading…");
  assert.equal(countLine({ visits: true, days: [{ count: 1 }] }), "1 job or visit");
  assert.equal(countLine({ visits: false, days: [{ count: 2 }] }), "2 jobs. Working out the visits…");
});

test("a week's hours are beside what each trade has, and say how far over", () => {
  const week = { from: "2027-01-14", to: "2027-01-17", jobs: 1, visits: 12, hours: { Fitter: 42.5, Rigger: 3 }, has: { Fitter: 38 }, over: ["Fitter"] };
  const fitter = weekCell(week, "Fitter");
  assert.equal(cellText(fitter), "42.5 of 38 h");
  assert.equal(overText(fitter), "4.5 h over");
  assert.equal(cellText(weekCell(week, "Rigger")), "3 h");
  assert.equal(weekCell(week, "Rigger").over, 0);
  assert.equal(loadText(week), "1 job, 12 visits");
  assert.equal(loadText({ jobs: 0, visits: 0 }), "Nothing");
  assert.equal(weekText(week), "14 Jan to 17 Jan 2027");
  assert.equal(leftOutText({ late: { jobs: 1, visits: 2 }, no_date: { jobs: 1 } }),
    "3 late jobs and visits aren't counted in a week until planned for one. 1 job with no date isn't counted.");
  assert.equal(leftOutText({ late: { jobs: 0, visits: 0 }, no_date: { jobs: 0 } }), "");
  assert.match(notComparedText({ trades: [{ trade: "Fitter", hours: 38 }] }, { on: "p1" }), /aren't compared with part of it/);
  assert.match(notComparedText({ trades: [{ trade: "Fitter", hours: 38 }] }, { person: "me" }), /for all your work/);
  assert.equal(notComparedText({ trades: [{ trade: "Fitter", hours: 38 }] }, { on: "", trade: "Fitter", person: "", priority: "" }), "");
  assert.equal(notComparedText({ trades: [{ trade: "Fitter", hours: null }] }, { on: "p1" }), "");
});

test("the hours form sends only what changed, and clears with a blank", () => {
  const trades = [{ trade: "Fitter", hours: 76 }, { trade: "Rigger", hours: null }, { trade: "", hours: null }];
  const form = hoursForm(trades);
  assert.deepEqual(form, { Fitter: "76", Rigger: "" });
  assert.equal(hoursProblem(form, trades), "Nothing has changed.");
  assert.deepEqual(hoursBody({ Fitter: "", Rigger: "38" }, trades), { Fitter: null, Rigger: 38 });
  assert.equal(hoursProblem({ Fitter: "", Rigger: "38" }, trades), null);
  assert.match(hoursProblem({ Fitter: "lots", Rigger: "" }, trades), /Enter Fitter's hours/);
});

test("days are added across a month's and a year's end", () => {
  assert.equal(plusDays("2026-12-31", 1), "2027-01-01");
  assert.equal(plusDays("2027-03-01", -1), "2027-02-28");
});
