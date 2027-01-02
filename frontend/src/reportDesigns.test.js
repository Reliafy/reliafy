import assert from "node:assert/strict";
import { test } from "node:test";

import { againstTarget, designAxis, designOf, designRows, reportDesigns, targetRow, typedTarget } from "./reportDesigns.js";

const skid = (name, sf, mttf, b10, b50, more = {}) => ({ collection: "rbds", name, artifact: { evaluated_at: 2000, ...more.artifact,
  analysis: { unit: "Hours", time: [0, 2000, 50000], system: { sf: [1, sf, 0] }, mttf, blife: { b10, b50 }, ...more.analysis } } });
const handbook = skid("Handbook seal", 0.8283, 10620, 1119, 7361);
const field = skid("Field seal", 0.8802, 8594, 1691, 7600, { analysis: { band: { level: 0.9, sf_lower: [1, 0.84, 0], sf_upper: [1, 0.92, 0.1], sf_bound: [1, 0.8478, 0] } } });

test("a report's diagrams side by side: the figures their sections lead with, a design a column", () => {
  const designs = reportDesigns([{ collection: "models", name: "Seal", artifact: {} }, handbook, field]);
  assert.deepEqual(designs.map((d) => [d.index, d.name]), [[1, "Handbook seal"], [2, "Field seal"]]);
  const rows = designRows(designs);
  assert.deepEqual(rows.map((r) => r.label), ["Reliability over the first 2,000 hours", "Mean life (MTTF)", "B10 life", "B50 life"]);
  assert.deepEqual(rows[0].cells, [{ value: "82.83%", hint: "" }, { value: "88.02%", hint: "≥ 84.78% · 90% one-sided" }]);
  assert.deepEqual(rows[1].cells.map((c) => c.value), ["10,620 hours", "8,594 hours"]);
});

test("the reliabilities in a row have the same decimals, and one very near 1 keeps its own", () => {
  const values = (...r) => designRows(reportDesigns(r.map((x, i) => skid(`Rev ${i}`, x, 10000, 1000, 7000))))[0].cells.map((c) => c.value);
  assert.deepEqual(values(0.8283358, 0.8920234, 0.9070198), ["82.834%", "89.202%", "90.702%"]);
  assert.deepEqual(values(0.8283358, 0.8802), ["82.83%", "88.02%"]);
  assert.deepEqual(values(0.9, 0.9999994), ["90.000%", "99.99994%"]);
});

test("designs read at different times say which each one is", () => {
  const later = skid("Later", 0.7, 9000, 1500, 7000, { artifact: { evaluated_at: 50000 } });
  const [reliability] = designRows(reportDesigns([handbook, later]));
  assert.equal(reliability.label, "Reliability");
  assert.deepEqual(reliability.cells.map((c) => c.hint), ["over the first 2,000 hours", "over the first 50,000 hours"]);
});

test("one diagram, or one that works for availability, has nothing beside it", () => {
  assert.deepEqual(reportDesigns([handbook]), []);
  assert.deepEqual(reportDesigns([handbook, skid("Plant", 0, 0, 0, 0, { analysis: { kind: "repairable" } })]), []);
  assert.deepEqual(reportDesigns([handbook, { collection: "rbds", name: "Gone", artifact: null }]), []);
  assert.deepEqual(reportDesigns(undefined), []);
});

test("the chart runs to where half have failed, past the time asked, and only where units agree", () => {
  assert.deepEqual(designAxis(reportDesigns([handbook, field])), { unit: "Hours", to: 7600 });
  assert.equal(designAxis(reportDesigns([handbook, skid("Later", 0.7, 9000, 1500, 7000, { artifact: { evaluated_at: 50000 } })])).to, 50000);
  assert.equal(designAxis(reportDesigns([handbook, skid("In days", 0.8, 400, 40, 300, { analysis: { unit: "Days" } })])), null);
});

test("designs against a target: met or not, and by how many points", () => {
  const designs = reportDesigns([handbook, field]);
  const row = targetRow(designs, 0.85);
  assert.equal(row.label, "Target 85%");
  assert.deepEqual(row.cells, [{ value: "✕ Not met", hint: "2.17 points short" }, { value: "✓ Met", hint: "3.02 points over" }]);
  assert.equal(targetRow(designs, null), null);
  // Nobody chose a time: there's no reliability to set against it.
  const unread = designs.map((d) => ({ ...d, r: null }));
  assert.equal(targetRow(unread, 0.85), null);
});

test("a reliability against a target, met exactly at it", () => {
  assert.deepEqual(againstTarget(0.9, 0.9), { value: "✓ Met", hint: "0 points over" });
  assert.deepEqual(againstTarget(null, 0.9), { value: "—", hint: "" });
});

test("the target typed on a diagram's own tabs, for the time it's asked at", () => {
  assert.equal(typedTarget({ targets: { target: "90", t: "2000" } }, 2000), 0.9);
  assert.equal(typedTarget({ design: { target: "95" } }, 2000), 0.95);
  assert.equal(typedTarget({ targets: { target: "90", t: "2000" } }, 5000), null, "typed for another time");
  assert.equal(typedTarget({ targets: { t: "2000" } }, 2000), null);
  assert.equal(typedTarget(null, 2000), null);
});

test("a design with every key figure, and none for a diagram with no result", () => {
  const d = designOf(handbook.artifact, "This diagram", 0);
  assert.deepEqual(d.figures.map((f) => f.key), ["answer", "mttf", "b10", "b50"]);
  assert.equal(designOf({ analysis: null }, "Empty", 1), null);
});
