import test from "node:test";
import assert from "node:assert/strict";
import { costCellText, costChangedText, costLeftOut, needsRate, taskCostLine, workedCostLine } from "./taskCosts.js";
import { TASK_COST_FIELD, taskCostWords } from "./rcmIntervals.js";
import { MAINTENANCE_COLUMNS, TASK_COLUMNS, maintenanceOrder, cellText, costFoot, costWhere, fromText, money, searchTasks, sortTasks, tasksHere } from "./lsaTab.js";

const typed = { amount: 180, source: "typed", typed: 180, lsa: { amount: 120, complete: true, missing_rates: [], missing_prices: [] } };
const lsa = { amount: 449.5, source: "lsa", typed: null, lsa: { amount: 449.5, labour_cost: 325, materials_cost: 124.5, complete: false, missing_rates: [], missing_prices: ["Gasket"] } };
const none = { amount: null, source: null, typed: null, lsa: { amount: null, complete: false, missing_rates: ["Fitter"], missing_prices: [] } };

test("the RCM's line for a task says its cost and where it came from", () => {
  assert.equal(taskCostLine({ name: "Check the seal", cost: { amount: 40, source: "typed", complete: true } }), "Check the seal: $40 each time (typed on the task).");
  assert.equal(taskCostLine({ name: "Grease", cost: { amount: 12, source: "lsa", complete: false } }), "Grease: $12 each time (from its LSA, partly priced).");
  assert.equal(taskCostLine({ name: "Grease", cost: { amount: null, source: null } }), "Grease: no cost yet.");
  // A scheduled replacement whose LSA prices only labour: the class's planned replacement cost.
  assert.equal(taskCostLine({ name: "Replace the seal", cost: { amount: 1900, source: "class", class: "Mechanical seal", complete: true } }),
    "Replace the seal: $1900 each time (a planned replacement in its class, Mechanical seal).");
  assert.match(costChangedText({ task: "Check the seal", now: 65, used: 40 }), /now costs \$65 each time; the saved calculation used \$40\. The decision keeps its figures/);
});

test("each calculator takes the task's own cost in its own input, and says where it came from", () => {
  assert.deepEqual(TASK_COST_FIELD, { pf: "inspection_cost", ff: "test_cost", fixed: "planned_cost" });
  assert.match(taskCostWords({ amount: 40, source: "typed" }), /\$40 \(typed on the task, on its Maintenance tab\)/);
  assert.match(taskCostWords({ amount: 40, source: "lsa" }), /from its LSA/);
  assert.match(taskCostWords({ amount: 1900, source: "class", class: "Mechanical seal" }), /a planned replacement in its class, Mechanical seal/);
  assert.match(taskCostWords(null), /no cost yet\. Set it once on its Maintenance tab/);
});

test("the Maintenance tab's columns: where each task came from and its cost", () => {
  assert.ok(MAINTENANCE_COLUMNS.every((id) => TASK_COLUMNS.some((c) => c.id === id)));
  // Drawn in the Maintenance order, any other column chosen after them.
  assert.deepEqual(maintenanceOrder(TASK_COLUMNS.filter((c) => ["mode", "task", "cost", "kind", "interval"].includes(c.id))).map((c) => c.id),
    ["task", "interval", "cost", "kind", "mode"]);
  const rcm = { name: "Check the seal", modes: [{ text: "Seal leaks" }, { text: "Seal wears" }], cost: typed };
  const direct = { name: "Inspect the guard", source: "statutory", reference: "AS 4024", modes: [], cost: none };
  const both = { name: "Grease", source: "oem", modes: [{ text: "Bearing seizes" }], cost: lsa };
  assert.equal(fromText(rcm), "RCM: Seal leaks +1");
  assert.equal(fromText({ ...rcm, source: "rcm", modes: [] }), "RCM");
  assert.equal(fromText(direct), "Added directly: law, regulation or standard (AS 4024)");
  assert.equal(fromText(both), "Added directly: maker's recommendation · prevents Bearing seizes");
  assert.equal(cellText(rcm, "cost"), "$180");
  assert.equal(cellText(direct, "cost"), "");
  assert.equal(money(1250), "$1,250");
  assert.equal(money(142.5), "$142.50"); // to the cent, as money is written
  assert.equal(money(12345), "$12,345"); // as entered, not rounded
  assert.equal(money(-3.333), "−$3.33");
  // Sorted by cost, the tasks with none go last whichever way.
  assert.deepEqual(sortTasks([direct, both, rcm], [{ col: "cost", dir: 1 }]).map((t) => t.name), ["Check the seal", "Grease", "Inspect the guard"]);
  assert.deepEqual(sortTasks([direct, both, rcm], [{ col: "cost", dir: -1 }]).map((t) => t.name), ["Grease", "Check the seal", "Inspect the guard"]);
  assert.deepEqual(searchTasks([rcm, direct], "added directly").map((t) => t.name), ["Inspect the guard"]);
});

test("a cost says where it came from and what's missing", () => {
  assert.equal(costWhere(typed), "Typed on the task.");
  assert.match(costWhere({ amount: 1900, source: "class", class: "Mechanical seal", lsa: { labour_cost: 570 } }),
    /^A planned replacement in its class, Mechanical seal \(its LSA prices no parts\)/);
  assert.equal(costWhere(lsa), "From its LSA: labour $325, spares and consumables $124.50. Not counted: Gasket (no price).");
  assert.equal(costWhere(none), "Not set yet: type what it costs each time, or price its LSA. Its labour needs a rate for Fitter.");
  assert.equal(costFoot([{ cost: typed }, { cost: lsa }]), "$629.50 each time for them all.");
  assert.equal(costFoot([{ cost: typed }, { cost: none }]), "$180 each time for the 1 with a cost; 1 has no cost yet.");
  assert.equal(costFoot([{ cost: none }]), "No costs yet.");
});

test("the Maintenance tab shows the row's own tasks unless what's inside is included", () => {
  const tasks = [{ id: "a", subject: { id: "pump" } }, { id: "b", subject: { id: "motor" } }];
  assert.deepEqual(tasksHere(tasks, "pump").map((t) => t.id), ["a"]);
  assert.deepEqual(tasksHere(tasks, "pump", true).map((t) => t.id), ["a", "b"]);
});

test("a cost worked out says the hours with no rate it leaves out, wherever it's shown", () => {
  const kit = { amount: 180, source: "lsa", typed: null, lsa: { amount: 180, labour_cost: null, materials_cost: 180, complete: false,
    missing_rates: ["Fitter"], missing_prices: [], unpriced_labour: [{ trade: "Fitter", hours: 1.5 }] } };
  const brief = { amount: 180, source: "lsa", complete: false, unpriced_labour: [{ trade: "Fitter", hours: 1.5 }] }; // as the RCM lists it
  for (const c of [kit, brief]) {
    assert.deepEqual(costLeftOut(c), ["1.5 h Fitter (no rate)"]);
    assert.equal(workedCostLine(c), "$180 each time, without 1.5 h Fitter (no rate)");
    assert.equal(costCellText(c), "$180 + 1.5 h");
    assert.ok(needsRate(c));
    assert.equal(taskCostLine({ name: "Change the seal", cost: c }), "Change the seal: $180 each time (from its LSA, without 1.5 h Fitter (no rate)).");
    assert.match(taskCostWords(c), /Not counted: 1\.5 h Fitter \(no rate\)\. Trade rates… on that tab sets one\.$/);
  }
  assert.match(costWhere(kit), /^From its LSA: spares and consumables \$180\. Not counted: 1\.5 h Fitter \(no rate\)\.$/);
  // Whole, typed over, or the class's figure: nothing left out to say.
  assert.equal(workedCostLine(typed), "$120 each time, from its labour and parts");
  assert.equal(costCellText({ ...kit, amount: 200, source: "typed", typed: 200 }), "$200");
  assert.equal(workedCostLine({ ...kit, amount: 1900, source: "class", class: "Seal" }), "$1900 each time, a planned replacement in its class, Seal");
  assert.equal(costCellText(lsa), "$449.5 + parts");
  assert.ok(!needsRate(lsa) && !needsRate(typed));
  assert.equal(workedCostLine(none), "");
});
