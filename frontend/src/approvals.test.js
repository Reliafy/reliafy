import test from "node:test";
import assert from "node:assert/strict";
import {
  answerAs, approvalPath, blankRule, blankTry, changeIsTo, conditionsOf, groupLabel, joinNames, needText, noCostNote, personText, placeOptions, requestLine, whatText,
  ruleForm, ruleMissing, ruleSent, standInText, stepText, subjectLink, trySent, waitingRows, whoOptions, withdrawText,
} from "./approvals.js";

const KINDS = [
  { id: "plan_change", label: "Changing a plan", conditions: ["at", "by_law", "safety", "cost_from"] },
  { id: "defer_visit", label: "Deferring a visit", conditions: ["at", "by_law", "safety", "deferred_days_from"] },
  { id: "close_job", label: "Closing a job", conditions: ["at", "by_law", "safety", "cost_from", "job_types"] },
];

test("a new rule says what it still needs, one thing at a time", () => {
  let form = blankRule();
  assert.equal(ruleMissing(form, KINDS), "Choose what waits.");
  form = { ...form, what: ["plan_change"] };
  assert.equal(ruleMissing(form, KINDS), "Choose who step 1 asks.");
  form = { ...form, steps: [{ who: "people", people: [], need: "any", count: "2" }] };
  assert.equal(ruleMissing(form, KINDS), "Choose the people step 1 asks.");
  form = { ...form, steps: [{ who: "group:g1", people: [], need: "some", count: "" }] };
  assert.equal(ruleMissing(form, KINDS), "Enter how many must approve at step 1.");
  form = { ...form, steps: [{ who: "group:g1", people: [], need: "any", count: "2" }], cost: "nought" };
  assert.equal(ruleMissing(form, KINDS), "Enter a cost above 0, or leave it empty.");
  form = { ...form, cost: "", remind: "2.5" };
  assert.equal(ruleMissing(form, KINDS), "Enter the days before a reminder, from 1 to 90.");
  assert.equal(ruleMissing({ ...form, remind: "" }, KINDS), "");
});

test("the form sends what the server stores, and reads it back", () => {
  const form = {
    ...blankRule(), what: ["plan_change"], places: [{ id: "n", name: "North Plant" }], safety: true, cost: "1,500",
    steps: [{ who: "group:rel", people: [], need: "any", count: "2" }, { who: "people", people: ["sam", "ana", "jo"], need: "some", count: "2" }],
    second: { who: "group:mgr", people: [] },
  };
  const sent = ruleSent(form, KINDS);
  assert.deepEqual(sent, {
    name: "", what: ["plan_change"], when: { at: ["n"], safety: true, cost_from: 1500 }, own: false, after: false, remind_days: 3,
    steps: [{ group_id: "rel", need: "any" }, { people: ["sam", "ana", "jo"], need: 2 }], then_ask: { group_id: "mgr" },
  });
  // Saved, the server gives each step's name and the places' names too.
  const back = ruleForm({ ...sent, places: [{ id: "n", name: "North Plant", label: "Location" }],
    steps: sent.steps.map((s) => ({ ...s, name: "x" })) });
  assert.deepEqual(ruleSent(back, KINDS), sent);
});

test("a condition a kind of change doesn't have is neither asked nor sent", () => {
  const both = conditionsOf(["plan_change", "defer_visit"], KINDS);
  assert.equal(both("cost_from"), false);
  assert.equal(both("safety"), true);
  assert.equal(conditionsOf([], KINDS)("safety"), false);
  // Typed while only deferring was covered, then another kind was ticked too.
  const form = { ...blankRule(), what: ["plan_change", "defer_visit"], deferred: "14", cost: "x", jobTypes: ["repair"],
    steps: [{ who: "group:g", people: [], need: "all", count: "2" }] };
  assert.deepEqual(ruleSent(form, KINDS).when, {});
  assert.equal(ruleMissing(form, KINDS), "");
});

test("no reminder, no second group", () => {
  const form = { ...blankRule(), what: ["close_job"], remind: "", second: { who: "group:mgr", people: [] } };
  const sent = ruleSent(form, KINDS);
  assert.equal(sent.remind_days, null);
  assert.equal(sent.then_ask, null);
});

test("a made-up change says what a real one would", () => {
  const form = { ...blankTry({ ...blankRule(), what: ["defer_visit"] }), place: { id: "n", name: "North", kind: "location" }, byLaw: true, deferred: "21", pastLimit: true, cost: "9" };
  assert.deepEqual(trySent(form, KINDS), { kind: "defer_visit", author: undefined,
    context: { location_ids: ["n"], sources: ["statutory"], deferred_days: 21, past_limit: true } });
  assert.deepEqual(trySent({ ...blankTry(), safety: true, cost: "50", author: "sam", pastLimit: true }, KINDS), { kind: "plan_change",
    author: "sam", context: { consequences: ["safety"], cost: 50 } });
  // Beside a rule being written, it starts as a change that rule covers.
  const rule = { ...blankRule(), what: ["close_job"], places: [{ id: "k", name: "Pump skid", kind: "position" }], cost: "5000", jobTypes: ["corrective"], byLaw: true };
  assert.deepEqual(trySent(blankTry(rule), KINDS), { kind: "close_job", author: undefined,
    context: { position_ids: ["k"], sources: ["statutory"], cost: 5000, job_type: "corrective" } });
});

test("a made-up change with no cost says which rules it doesn't meet for that", () => {
  assert.equal(noCostNote([{ title: "Plan changes", this: true }]),
    "This rule starts at a cost, and this change has none, so it doesn't hold it. Give it a cost to see who would be asked.");
  assert.match(noCostNote([{ title: "Plan changes, everywhere, costing $1,000 or more", this: false }, { title: "x", this: true }]),
    /^This rule and “Plan changes, everywhere, costing \$1,000 or more” start at a cost, and this change has none, so they don't hold it/);
});

test("places and assets are found by name, with the way down to each", () => {
  const options = placeOptions({
    locations: [{ id: "s", name: "Site" }, { id: "n", name: "North Plant", parent: { id: "s", name: "Site" } }],
    positions: [{ id: "k", name: "Pump skid", parent_id: null }, { id: "p", name: "Feed pump", tag: "P-101", parent_id: "k" }],
  });
  assert.deepEqual(options.map((o) => o.heading || [o.label, o.hint, o.kind]), [
    "Places", ["North Plant", "Site", "location"], ["Site", undefined, "location"],
    "Assets and positions", ["P-101 · Feed pump", "Pump skid", "position"], ["Pump skid", undefined, "position"]]);
  assert.deepEqual(placeOptions({}), []);
});

test("a request in one line: waiting, answered, and approved but not made", () => {
  const r = { status: "waiting", waiting_for: "Operations supervisors", on: "2027-01-03", asked_by: { name: "Alex" }, status_label: "Waiting" };
  assert.equal(requestLine(r), "Waiting for Operations supervisors, sent 3 Jan 2027 by Alex");
  assert.equal(requestLine(r, { sent: false }), "Waiting for Operations supervisors");
  assert.equal(requestLine({ ...r, after: true }), "Done already, waiting for Operations supervisors, sent 3 Jan 2027 by Alex");
  const done = { ...r, status: "approved", status_label: "Approved", decided: { by: { name: "Eli" }, on: "2027-01-05" } };
  assert.equal(requestLine(done), "Approved by Eli, 5 Jan 2027");
  assert.equal(requestLine({ ...done, why_not_done: "The task has changed since." }),
    "Approved by Eli, 5 Jan 2027, and not done yet: The task has changed since.");
  const back = { ...r, status: "withdrawn", status_label: "Withdrawn", decided: null };
  assert.equal(requestLine(back), "Withdrawn");
  const withdrawn = { by: { name: "Sam" }, on: "2027-01-05", reason: "request #12 was declined" };
  assert.equal(requestLine({ ...back, withdrawn }), "Withdrawn", "one somebody took back");
  const itself = { ...back, withdrawn: { ...withdrawn, itself: true } };
  assert.equal(requestLine(itself, { sent: false }), "Withdrawn: request #12 was declined by Sam, 5 Jan 2027");
  assert.equal(requestLine(itself), "Approval withdrawn: request #12 was declined by Sam, 5 Jan 2027", "on the request's own page");
  assert.equal(stepText({ step: 1, of: 2 }), "Step 1 of 2");
  assert.equal(stepText({ step: 1, of: 1 }), "");
});

test("withdrawing says whether the change goes with it", () => {
  assert.equal(withdrawText({ goes_with_it: true }), "Nobody is asked any more, and the change isn't made. If it's still wanted after that, make the change again.");
  assert.equal(withdrawText({ goes_with_it: false }), "Nobody is asked any more, and the change isn't made. You can send it again.");
});

test("how each person asked stands", () => {
  assert.equal(personText({ name: "Sam", state: "asked" }), "Sam");
  assert.equal(personText({ name: "Alex", state: "asked", stand_in: "Sam" }), "Alex (away: Sam stands in)");
  assert.equal(personText({ name: "Alex", by: "Sam", state: "approve", on: "2027-01-03" }), "Sam for Alex approved, 3 Jan 2027");
  assert.equal(personText({ name: "Jo", state: "author" }), "Jo made the change, so isn't asked");
  assert.equal(personText({ name: "Ana", state: "left" }), "Ana can't answer now");
  assert.deepEqual(["any", "all", 2].map((need) => needText({ need })), ["any one of them", "all of them", "any 2 of them"]);
  assert.deepEqual(answerAs([{ for: null }, { for: { uid: "a", name: "Alex" } }]),
    [{ value: "", label: "As myself" }, { value: "a", label: "For Alex" }]);
});

test("Home lists what waits for you, then what nobody can answer", () => {
  assert.deepEqual(waitingRows(null), []);
  const r = { id: "r 1", subject: { name: "Feed pump" }, kind_label: "Changing a plan", on: "2027-01-03", asked_by: { name: "Alex" } };
  const rows = waitingRows({ requests: [r], problems: [{ ...r, id: "r2", stuck: ["Nobody in Compliance can answer."] }] });
  assert.deepEqual(rows.map((x) => [x.kind, x.tone, x.detail]), [
    ["Approve", null, "Changing a plan, sent 3 Jan 2027 by Alex"], ["Nobody can answer", "warning", "Nobody in Compliance can answer."]]);
  assert.equal(rows[0].url, "/maintenance/approvals?id=r%201");
  assert.equal(approvalPath("x"), "/maintenance/approvals?id=x");
});

test("what a request's change is to: its plan, or what it's on", () => {
  const says = ["New task “Flush the line”: every 6 months"];
  assert.deepEqual(changeIsTo({ says, to: [{ id: "p", name: "Feed pump", label: "Plan" }] }),
    { label: "Plan", things: [{ id: "p", name: "Feed pump", to: "/maintenance/plans/p" }], more: 0 });
  const many = Array.from({ length: 6 }, (_, i) => ({ id: `${i}`, name: `Pump ${i}`, label: "Position" }));
  const to = changeIsTo({ says, to: many });
  assert.deepEqual([to.label, to.things.length, to.more, to.things[0].to], ["To", 4, 2, "/asset-register/positions/0"]);
  // A task has no page of its own; something new has no record yet, and is titled by what changes.
  assert.deepEqual(changeIsTo({ says, to: [{ id: "t", name: "Grease the bearings", label: "Task" }] }).things, [{ id: "t", name: "Grease the bearings", to: "" }]);
  assert.equal(changeIsTo({ says, to: [{ id: "d", name: `${says[0]} and 1 more`, label: "Task" }] }), null);
  assert.equal(changeIsTo({ says }), null);
});

test("names, groups and stand-ins", () => {
  assert.deepEqual([[], ["A"], ["A", "B"], ["A", "B", "C"]].map(joinNames), ["", "A", "A and B", "A, B and C"]);
  const g = { id: "g", name: "Compliance", people: [{}, {}] };
  assert.equal(groupLabel(g), "Compliance (2)");
  assert.deepEqual(whoOptions([g], "Nobody else").map((o) => [o.value, o.label]),
    [["", "Nobody else"], ["group:g", "Compliance (2)"], ["people", "People by name…"]]);
  const x = { stand_in: { name: "Sam" }, person: { name: "Alex" }, from: "2027-01-03", to: "2027-01-10" };
  assert.equal(standInText(x), "Sam stands in for Alex, 3 Jan 2027 to 10 Jan 2027");
  assert.equal(standInText({ ...x, to: x.from }), "Sam stands in for Alex, 3 Jan 2027");
  assert.equal(subjectLink({ label: "WorkOrder", id: "w" }), "/maintenance/work-orders/w");
  assert.equal(subjectLink({ label: "Task", id: "t" }), "");
});

test("what a request changes, in one line", () => {
  assert.equal(whatText({ what: "“Walk round”: every 3 months", whats: 1 }), "“Walk round”: every 3 months");
  assert.equal(whatText({ what: "“Walk round”: every 3 months", whats: 3 }), "“Walk round”: every 3 months, and 2 more");
  assert.equal(whatText({ what: null, whats: 0 }), "");
});
