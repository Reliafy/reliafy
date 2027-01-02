import test from "node:test";
import assert from "node:assert/strict";
import {
  assetText, beforeOf, byDay, factsOf, isRecord, jobAddress, leftOutText, lineOnPaper, needOf, partRows, photosText, picksJobs,
  pileTitle, readingsOf, relatedOnPaper, sheetName, sheetPath, sheetsAsked, sheetsPath, workOf,
} from "./jobSheet.js";

const job = {
  id: "w1", number: 12, title: "Replace the seal", status: "open", checklist: [], lines: [], people: [], needs: null,
  subject: { kind: "position", id: "p1", name: "Feed pump" }, within: ["Water plant"], tag: "P-101", related: [], parts: [],
};
const fact = (s, label) => factsOf(s, "2026-11-21").find((r) => r.label === label)?.text;

test("a sheet's address, and several's from the ticked ones or a calendar's days", () => {
  assert.equal(sheetPath("w1"), "/maintenance/work-orders/w1/print");
  assert.equal(sheetsPath({ ids: ["a", "b"] }), "/maintenance/work-orders/print?ids=a%2Cb");
  const days = sheetsPath({ start: "2026-11-09", end: "2026-11-15", trade: "Fitter", person: "" });
  assert.equal(days, "/maintenance/work-orders/print?start=2026-11-09&end=2026-11-15&trade=Fitter");
  assert.deepEqual(sheetsAsked(undefined, new URLSearchParams(days.split("?")[1])), { start: "2026-11-09", end: "2026-11-15", trade: "Fitter" });
  assert.deepEqual(sheetsAsked("w1", new URLSearchParams("start=2026-11-09")), { ids: "w1" });
  assert.deepEqual([{ ids: "w1" }, { start: "2026-11-09", end: "2026-11-15" }, {}, { trade: "Fitter" }].map(picksJobs), [true, true, false, false]);
});

test("the code on a sheet is the job's address and says nothing of the job", () => {
  assert.equal(jobAddress("w1", "https://app.example"), "https://app.example/maintenance/work-orders/w1");
});

test("a job with photos says so beside its code, and one with none says nothing", () => {
  assert.equal(photosText({ ...job, photos: 2 }), "2 photos: open the job to see them");
  assert.equal(photosText({ ...job, photos: 1 }), "1 photo: open the job to see it");
  assert.deepEqual([photosText({ ...job, photos: 0 }), photosText(job)], ["", ""]);
});

test("the facts say what it's on, who it's for and its day, and leave out what's not known", () => {
  assert.equal(sheetName(job), "#12 Replace the seal");
  assert.equal(assetText(job), "Water plant › Feed pump (P-101)");
  assert.equal(fact(job, "For"), "Nobody yet");
  assert.equal(fact(job, "Due"), "No date");
  assert.equal(fact(job, "Trade"), undefined);
  const full = { ...job, people: [{ name: "Ben" }, { name: "Acme" }], planned_for: "2026-11-12", due: "2026-11-10", overdue: true,
    item: { name: "KSB 65", serial: "SN1" }, priority: "urgent" };
  assert.equal(fact(full, "For"), "Ben, Acme");
  assert.equal(fact(full, "Planned for"), "Thu 12 Nov 2026");
  assert.equal(fact(full, "Due"), "Tue 10 Nov 2026 (11 days late)");
  // A visit's own count, by days or by its hour meter, wins, as it does on Orders.
  assert.equal(fact({ ...full, days_late: 3 }, "Due"), "Tue 10 Nov 2026 (3 days late)");
  assert.equal(fact({ ...full, by_meter: { over: 10 } }, "Due"), "Tue 10 Nov 2026 (10 h late)");
  assert.equal(fact({ ...full, overdue: false }, "Due"), "Tue 10 Nov 2026");
  assert.equal(fact(full, "Fitted now"), "KSB 65, serial SN1");
  assert.equal(fact(full, "Priority"), "Urgent");
  // Planned and with no due date: "No date" would be wrong.
  assert.equal(fact({ ...job, planned_for: "2026-11-12" }, "Due"), undefined);
});

test("what must be in place first: safety, the law, what it waits for, and nothing when there's nothing", () => {
  assert.equal(beforeOf(job), null);
  const law = beforeOf({ ...job, needs: { tasks: [{ name: "Seal", why: { source: "statutory", reference: "AS 1" } }] } });
  assert.deepEqual(law.law, ["AS 1"]);
  // Required by law with no reference still says so.
  assert.deepEqual(beforeOf({ ...job, needs: { tasks: [{ name: "Seal", why: { source: "statutory" } }] } }).law, []);
  assert.deepEqual(beforeOf({ ...job, waits_for: [{ number: 9, title: "Isolate" }] }).waits, ["#9 Isolate"]);
});

test("a checklist line is a box, two boxes, a blank with its limits, or its choices", () => {
  assert.deepEqual(lineOnPaper({ text: "Drain", done: false }).boxes, [{ label: "", on: false }]);
  assert.deepEqual(lineOnPaper({ text: "Leak", ask: { kind: "pass_fail" }, answer: { value: "fail" } }).boxes, [{ label: "Pass", on: false }, { label: "Fail", on: true }]);
  const n = lineOnPaper({ text: "Vibration", ask: { kind: "number", unit: "mm/s", highest: 4.5 } });
  assert.equal(n.unit, "mm/s");
  assert.match(n.limits, /4\.5/);
  assert.equal(n.answer, "");
  assert.deepEqual(lineOnPaper({ text: "Face", ask: { kind: "choice", choices: ["Clean", "Scored"] } }).boxes.map((b) => b.label), ["Clean", "Scored"]);
});

test("what to do: a job's checklist, or a package's lines by place with their own steps and needs", () => {
  assert.equal(workOf({ ...job, instructions: "Drain first", checklist: [{ text: "Drain" }] }).lines.length, 1);
  const pack = {
    ...job, package: { id: "k", name: "Weekly" }, checklist: [{ text: "Look" }, { text: "Clean the strainer", task_id: "t2", step: true }],
    lines: [
      { task_id: "t1", name: "Grease", position: { id: "p1", name: "Motor" }, subject: { kind: "position", id: "p1", name: "Motor" }, state: "done", steps: [] },
      { task_id: "t2", name: "Strainer", position: { id: "p2", name: "Pump" }, subject: { kind: "position", id: "p2", name: "Pump" }, state: null, steps: [1] },
    ],
    needs: { tasks: [{ task_id: "t1", name: "Grease" }, { task_id: "t2", name: "Strainer", isolation: "Lock MCC 4", permits: ["Hot work"], method: "By hand" }] },
  };
  const { groups } = workOf(pack);
  const all = groups.flatMap((g) => g.lines);
  assert.deepEqual(all.map((l) => l.name).sort(), ["Grease", "Strainer"]);
  const strainer = all.find((l) => l.name === "Strainer");
  assert.equal(strainer.steps[0].text, "Clean the strainer");
  assert.equal(strainer.isolation, "Lock MCC 4");
  assert.equal(strainer.permits, "Hot work");
  assert.ok(all.find((l) => l.name === "Grease").boxes[0].on);
});

test("needs leave the parts to their own table, and parts say how many and from where", () => {
  assert.deepEqual(needOf(job), []);
  const needs = { tasks: [{ name: "Seal", tools: [{ name: "Puller" }], spares: [{ name: "Seal", qty: 1 }] }] };
  assert.ok(!needOf({ ...job, needs }).some((r) => r.label === "Parts"));
  assert.deepEqual(partRows({ parts: [{ part_number: "S-1", name: "Seal", quantity: 2, unit: "each", store: "Main", shelf: "R4" },
    { part_number: "", name: "Hose", quantity: 1.5, unit: "m", store: "", shelf: "", used: true }] }), [
    { number: "S-1", name: "Seal", quantity: "2", from: "Main, R4", used: false },
    { number: "", name: "Hose", quantity: "1.5 m", from: "", used: true }]);
});

test("a job with no readings asks for none", () => assert.deepEqual(readingsOf(job), []));

test("related jobs are said once: one it waits for is in the box, not again", () => {
  const related = [{ how: "waits_for", id: "w2", number: 13, title: "Isolate" }, { how: "same_cause", id: "w3", number: 14, title: "Bearing" }];
  assert.deepEqual(relatedOnPaper({ ...job, related, waits_for: [{ id: "w2" }] }), ["Same cause as #14 Bearing"]);
  // Done since: it's a job it waited for, and still said.
  assert.deepEqual(relatedOnPaper({ ...job, related }), ["Waits for #13 Isolate", "Same cause as #14 Bearing"]);
});

test("a closed or cancelled job prints as a record", () => {
  assert.equal(isRecord(job), false);
  assert.equal(isRecord({ ...job, status: "closed" }), true);
  assert.equal(isRecord({ ...job, status: "cancelled" }), true);
});

test("a finished job's record says who closed it and who did each line", () => {
  const by = { done_by_name: "Sam Lee", done_on: "2026-11-20" };
  const done = { ...job, status: "closed", closed: "2026-11-20", closed_by_name: "Sam Lee",
    checklist: [{ text: "Isolate it", done: true, ...by }, { text: "Look", done: false }] };
  assert.equal(fact(done, "Closed"), "Fri 20 Nov 2026, by Sam Lee");
  assert.equal(fact({ ...done, closed_by_name: "" }, "Closed"), "Fri 20 Nov 2026");
  assert.deepEqual(done.checklist.map((c) => lineOnPaper(c).by), ["Sam Lee, 20 Nov 2026", ""]);
  const line = { task_id: "t", name: "Grease", subject: job.subject, position: job.subject, state: "done", by_name: "Sam Lee", on: "2026-11-20", steps: [] };
  const lines = workOf({ ...job, package: { id: "k", name: "Weekly" }, needs: { tasks: [] }, lines: [line, { ...line, task_id: "u", state: "todo" }] }).groups.flatMap((g) => g.lines);
  assert.deepEqual(lines.map((x) => x.by), ["Sam Lee, 20 Nov 2026", ""]);
});

test("the page in front lists the jobs by day: late first, no date last", () => {
  const s = (id, day, passed = false) => ({ id, day, passed });
  const groups = byDay([s("a", "2026-11-01", true), s("b", "2026-11-05", true), s("c", "2026-11-09"), s("d", "2026-11-09"), s("e", null)]);
  assert.deepEqual(groups.map((g) => [g.title, g.sheets.length]), [["Late", 2], ["Mon 9 Nov 2026", 2], ["No date", 1]]);
});

test("its title and what it leaves out, in words", () => {
  assert.equal(pileTitle({ sheets: [1, 2, 3] }), "3 jobs");
  assert.equal(pileTitle({ sheets: [1] }), "1 job");
  assert.equal(pileTitle({ sheets: [], from: "2026-11-09", to: "2026-11-15" }), "Work for Mon 9 Nov 2026 to Sun 15 Nov 2026");
  assert.equal(pileTitle({ sheets: [], from: "2026-11-09", to: "2026-11-09" }), "Work for Mon 9 Nov 2026");
  assert.equal(leftOutText({ more: 0, visits: 0 }), "");
  assert.match(leftOutText({ more: 0, visits: 1 }), /^1 visit on these days has no job yet, so it has no sheet\.$/);
  assert.match(leftOutText({ more: 4, visits: 0 }), /^4 more jobs on these days aren't here/);
});
