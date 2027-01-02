import { test } from "node:test";
import assert from "node:assert/strict";
import {
  acceptedText, addedNote, askTitle, leftOffText, limitAttention, limitRows, nothingToSay, oftenBody, oftenTitle, taskNamed, taskPlace,
} from "./packageLimits.js";
import { attentionRest, attentionRows } from "./home.js";
import { daysLate } from "./lsaTab.js";
import { onTimeText } from "./packagePage.js";

const OIL = { task_id: "oil", name: "Oil", own_limit: { text: "Due 23 Jun 2027, before its next visit on 7 May 2028",
  why: "Its own limit is 6 months; its visits come every 500 hours, about 500 days apart.", late: true, accepted: null } };
const SEAL = { task_id: "seal", name: "Seal", own_limit: { ...OIL.own_limit, accepted: { reason: "Little use this year", on: "2026-12-23" } } };
const BELT = { task_id: "belt", name: "Belt", own_limit: { text: "Due 23 Jun 2027; its next visit is at 500 hours, and no operating plan or readings say when that is", late: false, accepted: null } };
const GREASE = { task_id: "grease", name: "Grease", own_limit: null, visited_often: {
  text: "It's due every 1,000 hours, and visited every 500 hours", every_nth: 2, offer: "every 2nd visit",
  setting: { task_id: "grease", visit_rule: "nth", every_nth: 2, suppresses: ["look"] } } };

test("a package's tasks by what there is to say", () => {
  const rows = limitRows([OIL, SEAL, BELT, GREASE, { task_id: "x", name: "Check", own_limit: null, visited_often: null }]);
  assert.deepEqual(Object.fromEntries(Object.entries(rows).map(([k, v]) => [k, v.map((t) => t.task_id)])),
    { ask: ["oil"], accepted: ["seal"], unknown: ["belt"], often: ["grease"] });
  assert.equal(nothingToSay(rows), false);
  assert.equal(nothingToSay(limitRows([])), true);
  // A retired task needs no answer; an older server's rows have neither field.
  assert.equal(nothingToSay(limitRows([{ ...OIL, retired: true }, { task_id: "y" }])), true);
});

test("the words count the tasks, and an acceptance says when and why", () => {
  assert.equal(askTitle(1), "1 task comes due before the package visits it");
  assert.equal(askTitle(3), "3 tasks come due before the package visits them");
  assert.equal(oftenTitle(1), "1 task is visited more often than it needs");
  assert.equal(oftenTitle(2), "2 tasks are visited more often than they need");
  assert.equal(acceptedText(SEAL.own_limit), "Accepted 23 Dec 2026: Little use this year");
  assert.equal(acceptedText(OIL.own_limit), "");
});

test("a task on a part of the package's position is named with it, so two of one name can be told apart", () => {
  const pkg = { subject: { id: "line", name: "Bottling line" } };
  const on = (subject) => ({ name: "Grease the bearings", subject });
  assert.equal(taskNamed(on({ id: "fan", name: "Cooling fan", within: "Bottling line" }), pkg), "Grease the bearings on Cooling fan");
  assert.equal(taskNamed(on({ id: "motor", name: "Motor", within: "Cooling fan" }), pkg), "Grease the bearings on Cooling fan › Motor");
  assert.equal(taskPlace(on({ id: "line", name: "Bottling line" }), pkg), ""); // the package's own position: said already
  assert.equal(taskNamed({ name: "Oil" }, pkg), "Oil");
});

test("every 2nd visit is sent as the server gave it, what it covers kept", () => {
  assert.deepEqual(oftenBody(GREASE), { tasks: [{ task_id: "grease", visit_rule: "nth", every_nth: 2, suppresses: ["look"] }] });
});

test("adding tasks says which of them come due first", () => {
  const pkg = { tasks: [OIL, { ...OIL, task_id: "b", name: "Filter" }, SEAL] };
  assert.equal(addedNote(pkg, ["oil"]), "Oil comes due before its next visit: the package shows the choices.");
  assert.equal(addedNote(pkg, new Set(["oil", "b"])), "2 of them come due before their next visit: the package shows the choices.");
  assert.equal(addedNote(pkg, ["seal", "other"]), "");
  assert.equal(addedNote(null, ["oil"]), "");
});

test("Home lists each one that needs an answer, opening its package", () => {
  const maintenance = { package_limits: [{ task: { id: "oil", name: "Oil" }, package: { id: "p 1", name: "500 h service" },
    text: OIL.own_limit.text, due: "2027-06-23" }] };
  const [row] = limitAttention(maintenance);
  assert.equal(row.name, "Oil");
  assert.equal(row.url, "/maintenance/packages/p%201");
  assert.equal(row.detail, "Due 23 Jun 2027, before its next visit on 7 May 2028 · 500 h service");
  assert.deepEqual(attentionRows({ maintenance }).map((r) => r.key), ["limit-oil"]);
  assert.equal(attentionRest([row], 0)[0].label, "Packages");
  assert.deepEqual(limitAttention(null), []);
});

test("a task left off its visit says which visit, why, and that it's still to do", () => {
  assert.equal(leftOffText({ left_off: { visit_on: "2027-01-15", reason: "no access" } }),
    "Not done on the visit of 15 Jan 2027: no access. It goes on the next one.");
  assert.equal(leftOffText({ left_off: { visit_on: "2027-01-15", reason: "" } }), "Not done on the visit of 15 Jan 2027. It goes on the next one.");
  assert.equal(leftOffText({}), "");
});

test("a window in hours is said on the meter, and never counted as days", () => {
  const tolerance = { amount: 50, unit: "hours", enforced: true };
  assert.equal(onTimeText({ tolerance }), "50 hours after the visit is due, on its hour meter");
  assert.equal(onTimeText({ tolerance: { ...tolerance, enforced: false } }), "50 hours after the visit date (not counted: its visits are on dates)");
  assert.equal(onTimeText({ tolerance: { amount: 1, unit: "days", enforced: true } }), "1 day after the visit date");
  assert.equal(onTimeText({}), "");
  assert.equal(daysLate({ next_visit: "2026-11-14", tolerance }, "2027-02-14"), 0);
});
