import test from "node:test";
import assert from "node:assert/strict";
import { checkFigure, checkRows, ownHazardsTest, pBelowText, pText } from "./modelChecks.js";

const mc = {
  available: true,
  rows: [
    { check: "a", title: "A", covariates: ["z"], verdict: "ok", statistic: 1.2345, p: 0.4, detail: "fine" },
    { check: "b", title: "B", covariates: [], verdict: "fail", p: 0.0001, detail: "bad" },
    { check: "c", title: "C", covariates: ["z", "w"], verdict: "warn", p: null, detail: "hmm" },
  ],
};

test("rows put problems first, as figures only (no verdict words)", () => {
  const rows = checkRows(mc);
  assert.deepEqual(rows.map((r) => r.title), ["B", "C", "A"]);
  assert.ok(rows.every((r) => !("verdict" in r) && !("verdictLabel" in r)));
  assert.equal(rows[2].statistic, "1.23");
  assert.equal(rows[0].statistic, "");
  assert.equal(rows[1].covariates, "z, w");
  assert.equal(rows[0].p, "p < 0.001");
  assert.equal(rows[1].p, "");
});

test("p-values", () => {
  assert.equal(pText(0.0123), "p = 0.012");
  assert.equal(pText(0.004), "p = 0.0040");
  assert.equal(pText(undefined), "");
});

test("checkRows: category terms in plain words", () => {
  const rows = checkRows({ available: true, rows: [{ check: "influence", covariates: ["site[T.North]"], verdict: "ok" }] });
  assert.equal(rows[0].covariates, "site = North");
});


test("checkFigure: the statistic and the p-value only", () => {
  assert.equal(checkFigure({ symbol: "χ²", statistic: 3.2109, p: 0.2013 }), "χ² 3.21 · p = 0.201");
  assert.equal(checkFigure({ p: 0.0004 }), "p < 0.001");
  assert.equal(checkFigure({ statistic: 0.5 }), "0.5");
  assert.equal(checkFigure({}), null);
});

test("pBelowText: a test level reads as a sensible threshold", () => {
  assert.equal(pBelowText(1 - 0.9), "p < 0.1");
  assert.equal(pBelowText(0.05), "p < 0.05");
  assert.equal(pBelowText(null), "");
});

test("the model's own test of proportional hazards, for data the usual one can't take", () => {
  const row = (test, p, name = "route[T.inland]") => ({ check: "proportional_hazards", test, covariates: [name], p });
  const step = "likelihood-ratio test of a step at the median";
  assert.deepEqual(ownHazardsTest({ alpha: 0.05, rows: [row(step, 0.4), row(step, 0.01, "load"), row(`${step} (GLOBAL)`, 0.03)] }),
    { available: true, alpha: 0.05, global: { p: 0.03 }, test: "likelihood-ratio test", flagged: ["load"] });
  assert.equal(ownHazardsTest({ rows: [row(step, 0.27)] }).global.p, 0.27);
  assert.equal(ownHazardsTest({ rows: [{ check: "outliers", p: null }] }), null);
  assert.equal(ownHazardsTest(undefined), null);
});
