import { test } from "node:test";
import assert from "node:assert/strict";
import { CRITERION_CHOICES, CRITERION_HELP, familyApplies, frailtyFitOptions, groupProblem, pickerGroups,
  withGroup } from "./moreModels.js";

const plain = [
  { id: "best" }, { id: "weibull" }, { id: "geometric", discrete: true },
  { id: "kaplan_meier", nonparametric: true }, { id: "beta", more: true, bounded: true },
  { id: "discretized_gamma", discrete: true, more: true }, { id: "royston_parmar", flexible: true, more: true },
];
const regression = [
  { id: "weibull_ph", effect: "hazard" }, { id: "weibull_aft", effect: "aft" },
  { id: "buckley_james", effect: "aft", more: true }, { id: "weibull_frailty", effect: "hazard", more: true, frailty: true },
];

test("rare models go last, under More models", () => {
  const groups = pickerGroups(plain, false);
  assert.deepEqual(groups.map(([h]) => h), ["Continuous", "Discrete", "Non-parametric", "More models"]);
  assert.deepEqual(groups[3][1].map((d) => d.id), ["beta", "discretized_gamma", "royston_parmar"]);
  assert.deepEqual(groups[1][1].map((d) => d.id), ["geometric"]);
  const reg = pickerGroups(regression, true);
  assert.deepEqual(reg.map(([h]) => h), ["Proportional hazards", "Accelerated failure time", "More models"]);
  assert.deepEqual(reg[2][1].map((d) => d.id), ["buckley_james", "weibull_frailty"]);
});

test("no More models section when nothing is rare", () => {
  assert.deepEqual(pickerGroups([{ id: "weibull" }], false).map(([h]) => h), ["Continuous"]);
});

test("Group by rides on the mapping for frailty models only", () => {
  const m = { x: "t", c: "c", group: "old" };
  assert.deepEqual(withGroup(m, { frailty: true }, "site"), { x: "t", c: "c", group: "site" });
  assert.deepEqual(withGroup(m, { id: "weibull_ph" }, "site"), { x: "t", c: "c" });
  assert.deepEqual(withGroup(m, { frailty: true }, ""), { x: "t", c: "c" });
  assert.match(groupProblem({ frailty: true }, ""), /Group by/);
  assert.equal(groupProblem({ frailty: true }, "site"), null);
  assert.equal(groupProblem({ id: "weibull" }, ""), null);
});

test("the frailty family is sent only for a parametric frailty model, and only when not the default", () => {
  const weibull = { id: "weibull_frailty", frailty: true };
  assert.deepEqual(frailtyFitOptions(weibull, { frailty_family: "lognormal" }), { frailty_family: "lognormal" });
  assert.equal(frailtyFitOptions(weibull, { frailty_family: "gamma" }), null);
  assert.equal(frailtyFitOptions(weibull, {}), null);
  assert.equal(frailtyFitOptions({ id: "cox_frailty", frailty: true }, { frailty_family: "lognormal" }), null);
  assert.equal(frailtyFitOptions({ id: "weibull_ph" }, { frailty_family: "lognormal" }), null);
  assert.equal(familyApplies(null), false);
});

test("Best fit's scores are the four the server knows", () => {
  assert.deepEqual(CRITERION_CHOICES.map((c) => c.value), ["aic", "aic_c", "bic", "neg_ll"]);
  for (const c of CRITERION_CHOICES) assert.ok(CRITERION_HELP[c.value]);
});

test("models that need exact ages are greyed for failures found at inspections, with why", async () => {
  const { WINDOWS_BLOCK, pickerOption } = await import("./moreModels.js");
  const windows = { xl: "last clear", xr: "found" };
  const off = (d, m = windows) => pickerOption(d, m).disabled === true;
  assert.deepEqual(pickerOption({ id: "cox_ph", name: "Cox PH" }, windows), { value: "cox_ph", label: "Cox PH", disabled: true, hint: WINDOWS_BLOCK });
  assert.match(WINDOWS_BLOCK, /use Weibull PH, or Compare groups/); // what does take them
  assert.ok(off({ id: "proportional_odds", semi: true }) && off({ id: "weibull_frailty", frailty: true }));
  assert.ok(!off({ id: "weibull_ph" }) && !off({ id: "weibull_cure", cure: true }));
  assert.ok(!off({ id: "cox_ph" }, { x: "hours" }));
  assert.ok(!off({ id: "cox_ph" }, { ...windows, i: "pump" }), "an item's start and stop rows aren't inspections");
});
