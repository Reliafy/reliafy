import test from "node:test";
import assert from "node:assert/strict";
import { backText, choosable, outText, returnBody, returnChoices, returnRows, rowChoices } from "./serviceReturn.js";

// Out 5 Jan to 1 Jun 2027: a monthly check due 23 Jan, a yearly service due 1 Sep, a statutory test and one by use.
const VIEW = {
  id: "p", name: "Pump 1", from: "2027-01-05", until: null, reason: "Rebuild", back: "2027-06-01", days: 147, due_now: 2, later: 2,
  tasks: [
    { task_id: "check", name: "Check", subject: { name: "Pump 1" }, due: "2027-01-23", due_now: true, only_keep: null,
      choices: { keep: "2027-01-23", carry_on: "2027-06-19", restart: "2027-06-01" } },
    { task_id: "law", name: "Pressure test", subject: { name: "Pump 1" }, due: "2027-02-01", due_now: true, choices: { keep: "2027-02-01" },
      only_keep: "Required by law, a regulation or a standard: it keeps its date." },
    { task_id: "yearly", name: "Service", subject: { name: "Pump 1" }, due: "2027-09-01", due_now: false, only_keep: null,
      choices: { keep: "2027-09-01", carry_on: "2028-01-26", restart: "2027-06-01" } },
    { task_id: "oil", name: "Oil", subject: { name: "Pump 1" }, due: "2027-08-10", due_now: false, choices: { keep: "2027-08-10" },
      only_keep: "By use: its meter wasn't running." },
  ],
};
const dates = (choice, own) => Object.fromEntries(returnRows(VIEW, choice, own).map((r) => [r.task_id, r.date]));

test("one choice for all: the monthly check on 23 Jan, 19 Jun or 1 Jun", () => {
  assert.equal(dates("keep").check, "2027-01-23");
  assert.equal(dates("carry_on").check, "2027-06-19");
  assert.equal(dates("restart").check, "2027-06-01");
});

test("by law and by use keep their dates; start again is only for what came due", () => {
  for (const choice of ["keep", "carry_on", "restart"]) {
    assert.equal(dates(choice).law, "2027-02-01");
    assert.equal(dates(choice).oil, "2027-08-10");
  }
  assert.equal(dates("carry_on").yearly, "2028-01-26");
  assert.equal(dates("restart").yearly, "2027-09-01");
  assert.equal(dates("restart", { yearly: "restart" }).yearly, "2027-06-01"); // asked for by itself
  assert.equal(dates("carry_on", { law: "carry_on" }).law, "2027-02-01");
  assert.equal(choosable(VIEW), 2);
});

test("only the tasks that differ from the choice for all are sent", () => {
  assert.deepEqual(returnBody(VIEW, "keep"), { choice: "keep" });
  assert.deepEqual(returnBody(VIEW, "carry_on", { check: "restart", yearly: "carry_on" }), { choice: "carry_on", tasks: { check: "restart" } });
});

test("the words", () => {
  assert.equal(outText(VIEW), "Out of service since 5 Jan 2027, 147 days: Rebuild.");
  assert.match(returnChoices(VIEW)[0].body, /^2 tasks came due while it was out\. They're due now/);
  assert.match(returnChoices({ ...VIEW, due_now: 0 })[0].body, /^None came due/);
  assert.equal(returnChoices(VIEW)[1].body, "The time out doesn't count: each date moves on by 147 days.");
  assert.deepEqual(rowChoices(VIEW.tasks[0]).map((o) => o.label), ["Keep the date: 23 Jan 2027", "Carry on: 19 Jun 2027", "Start again: 1 Jun 2027"]);
  assert.equal(backText("Pump 1", returnRows(VIEW, "keep"), VIEW.back), "Pump 1 is back in service. 2 tasks are due now.");
  assert.equal(backText("Pump 1", returnRows(VIEW, "carry_on"), VIEW.back), "Pump 1 is back in service. 1 task is due now.");
  assert.equal(backText("Pump 1", [], VIEW.back), "Pump 1 is back in service.");
});
