import test from "node:test";
import assert from "node:assert/strict";
import {
  assignedText, canStart, handedText, isPersons, isPriority, labourToSend, leadText, leftText, myWorkText, peopleText, peopleToSend,
  personFilter, plannedOnText, plannedText, priorityText, rateFor, samePeople, stillTicked, usesPeople, usesPriority, usualText,
} from "./maintenancePeople.js";

const SAM = { uid: "u-sam", name: "Sam Lee" };
const ROBIN = { uid: "u-robin", name: "Robin Hart" };
const ACME = { uid: null, name: "Acme Pumps" };
const MEMBERS = [{ ...SAM, me: true, has_rate: true, rate: 80 }, { ...ROBIN, has_rate: false, rate: null }];

test("people are said with the lead first, and who has left", () => {
  assert.equal(peopleText([]), "");
  assert.equal(peopleText([SAM]), "Sam Lee");
  assert.equal(peopleText([SAM, ROBIN, ACME]), "Sam Lee, Robin Hart and Acme Pumps");
  assert.equal(peopleText([{ ...SAM, left: true }]), "Sam Lee (left the team)");
  assert.equal(leadText([SAM, ROBIN, ACME]), "Sam Lee +2");
  assert.equal(leadText([]), "");
});

test("a form's people are sent by id, or by the name typed", () => {
  assert.deepEqual(peopleToSend([SAM, { name: "  Acme Pumps ", uid: null }, { name: " ", uid: null }]), [{ uid: "u-sam" }, { name: "Acme Pumps" }]);
  assert.ok(samePeople([SAM, ACME], [{ ...SAM, lead: true }, { ...ACME, lead: false }, { name: "", uid: null }]));
  assert.ok(!samePeople([SAM, ROBIN], [ROBIN, SAM])); // another lead
  assert.ok(!samePeople([SAM], [{ uid: null, name: "Sam Lee" }])); // a typed name isn't the member
});

test("who usually does it, in a line", () => {
  assert.equal(usualText({ people: [SAM, ACME], priority: "high" }), "Usually done by Sam Lee and Acme Pumps. Its jobs are high priority.");
  assert.equal(usualText({ people: [], priority: null }), "Nobody in particular: its jobs start with nobody.");
});

test("somebody who has left, and what a hand-over did", () => {
  assert.equal(leftText({ name: "Ben Okafor", work_orders: 2, tasks: 1, packages: 0 }),
    "Ben Okafor has left the team, with 2 open work orders and 1 task still in their name.");
  assert.equal(handedText({ work_orders: 1, tasks: 2, packages: 1 }, "Sam Lee"), "1 work order, 2 tasks and 1 package given to Sam Lee.");
  assert.equal(handedText({ work_orders: 3, tasks: 0, packages: 0 }, ""), "3 work orders left with nobody.");
});

const ROWS = [
  { id: "a", people: [SAM, ROBIN], priority: "urgent" }, { id: "b", people: [ACME], priority: null }, { id: "c", people: [], priority: "low" },
  { id: "d", people: [{ uid: "u-ben", name: "Ben Okafor", left: true }], priority: null },
];

test("the list is narrowed by person and priority, as the server does it", () => {
  const ids = (person, priority) => ROWS.filter((w) => isPersons(w, person, "u-robin") && isPriority(w, priority)).map((w) => w.id);
  assert.deepEqual(ids(""), ["a", "b", "c", "d"]);
  assert.deepEqual(ids("me"), ["a"]); // on it, not leading it
  assert.deepEqual(ids("u-sam"), ["a"]);
  assert.deepEqual(ids("nobody"), ["c"]);
  assert.deepEqual(ids("name:acme pumps"), ["b"]);
  assert.deepEqual(ids("name:Sam Lee"), []); // a member isn't their name
  assert.deepEqual(ids("", "none"), ["b", "d"]);
  assert.deepEqual(ids("nobody", "low"), ["c"]);
  assert.ok(!isPersons(ROWS[1], "me", null));
});

test("the person filter offers me, nobody, the team, then everyone else on the list", () => {
  const labels = (...a) => personFilter(...a).map((o) => o.label);
  assert.deepEqual(labels(ROWS, MEMBERS), ["Everyone", "Me", "Nobody", "Sam Lee", "Robin Hart", "Acme Pumps", "Ben Okafor (left the team)"]);
  assert.deepEqual(labels(ROWS.slice(1, 3), null), ["Everyone", "Nobody", "Acme Pumps"]); // a workspace of one's own
  assert.deepEqual(labels([], MEMBERS, "name:Gone Ltd").at(-1), "Gone Ltd");
  assert.ok(usesPeople(ROWS) && usesPriority(ROWS));
  assert.ok(!usesPeople([{ people: [] }]) && !usesPriority([{ priority: null }]));
});

test("only ticked rows still on the list are changed", () => {
  assert.deepEqual(stillTicked(new Set(["a", "gone"]), ROWS).map((w) => w.id), ["a"]);
  assert.equal(assignedText(3, [SAM, ROBIN]), "3 work orders now assigned to Sam Lee and Robin Hart.");
  assert.equal(assignedText(1, []), "1 work order now assigned to nobody.");
  assert.equal(priorityText(2, "high"), "2 work orders set to high priority.");
  assert.equal(priorityText(1, ""), "No priority on 1 work order now.");
  assert.equal(plannedOnText(2, "13 Nov 2026"), "2 work orders planned for 13 Nov 2026.");
  assert.equal(plannedOnText(1, ""), "No planned date on 1 work order now.");
});

test("my work in a line", () => {
  assert.equal(myWorkText({ late: [1, 2], this_week: [1], later: [] }), "2 late, 1 more this week.");
  assert.equal(myWorkText({ late: [], this_week: [1], later: [1, 2] }), "1 this week, 2 later.");
  assert.equal(myWorkText({ late: [], this_week: [], later: [] }), "Nothing is assigned to you.");
  assert.equal(plannedText({ due: "2026-11-18", planned_for: "2026-11-13" }, (d) => d), "planned for 2026-11-13");
  assert.equal(plannedText({ due: "2026-11-18", planned_for: "2026-11-18" }, (d) => d), "");
  assert.ok(canStart({ status: "waiting" }) && !canStart({ status: "in_progress" }) && !canStart({ status: "closed" }));
});

test("hours take the usual rate, unless whoever runs the workspace says otherwise", () => {
  assert.deepEqual(rateFor(MEMBERS, "u-sam"), { usual: 80, hidden: false });
  assert.deepEqual(rateFor([{ ...SAM, has_rate: true }], "u-sam"), { usual: null, hidden: true });
  assert.deepEqual(rateFor(MEMBERS, "u-robin"), { usual: null, hidden: false });
  assert.deepEqual(labourToSend({ hours: "2", who: SAM, rate: "80" }, MEMBERS), { hours: 2, uid: "u-sam", rate: null });
  assert.deepEqual(labourToSend({ hours: "2", who: SAM, rate: "95" }, MEMBERS), { hours: 2, uid: "u-sam", rate: 95 });
  assert.deepEqual(labourToSend({ hours: "2", who: SAM, rate: "95" }, [{ ...SAM, has_rate: true }]), { hours: 2, uid: "u-sam", rate: null });
  assert.deepEqual(labourToSend({ hours: "1.5", who: { name: " Priya ", uid: null }, rate: "60" }, MEMBERS), { hours: 1.5, who: "Priya", rate: 60 });
  assert.deepEqual(labourToSend({ hours: "1" }, null), { hours: 1, who: "", rate: null });
});
