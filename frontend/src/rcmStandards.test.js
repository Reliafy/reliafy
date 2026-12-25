import { test } from "node:test";
import assert from "node:assert/strict";
import { addedFailureText, canSplit, limitReads, limitWords, onlyStandard, proposeSplit, splitLines, standardsShown, unbreachedWords } from "./rcmStandards.js";
import { rowText } from "./rcmWorksheet.js";
import { EXPORT_HEADER, positionRcmRows } from "./rcmImport.js";

test("a function shows its list, or its one text as the first item", () => {
  assert.deepEqual(standardsShown({ standard: "pH 7.2-7.8", standards: [] }), [{ id: null, text: "pH 7.2-7.8", order: 1, legacy: true, failures: 0 }]);
  assert.deepEqual(standardsShown({ standard: "  ", standards: [] }), []);
  const listed = standardsShown({ standard: "pH 7.2-7.8; TA 80-120", standards: [{ id: "s1", text: "pH 7.2-7.8", failures: 1 }, { id: "s2", text: "TA 80-120", failures: 0 }] });
  assert.deepEqual(listed.map((st) => [st.id, st.legacy]), [["s1", false], ["s2", false]]);
});

test("the split helper is offered for a single text that reads as several, and proposes its lines", () => {
  assert.equal(canSplit({ standard: "pH 7.2-7.8; TA 80-120", standards: [] }), true);
  assert.equal(canSplit({ standard: "pH 7.2-7.8", standards: [] }), false);
  assert.equal(canSplit({ standard: "a; b", standards: [{ id: "s1", text: "a" }] }), false);
  assert.deepEqual(proposeSplit("pH 7.4-7.6 (7.2-7.8 limits); total alkalinity 80-120 ppm;\nLSI -0.3 to +0.3; "),
    ["pH 7.4-7.6 (7.2-7.8 limits)", "total alkalinity 80-120 ppm", "LSI -0.3 to +0.3"]);
  assert.deepEqual(splitLines([{ text: "FC 1-3 ppm" }, { text: "given the pump runs", kind: "when" }, { text: "CC < 0.5 ppm" }, { text: "old", drop: true }, { text: " " }]),
    [{ text: "FC 1-3 ppm", when: "given the pump runs" }, { text: "CC < 0.5 ppm" }]);
  assert.equal(splitLines([{ text: "x", drop: true }]), null);
  assert.deepEqual(splitLines([{ text: "lonely", kind: "when" }]), null); // a condition with nothing before it
});

test("the limit in words, and the hint for standards with no failure", () => {
  assert.equal(limitWords({ parameter: "TA", comparator: "between", value: "80-120", unit: "ppm", when: "in summer", source: "E25 manual" }), "TA between 80-120 ppm · in summer · E25 manual");
  assert.equal(limitWords({ when: "the pool is in use" }), "when the pool is in use");
  assert.equal(limitWords({ when: "while the filter pump runs" }), "while the filter pump runs");
  assert.equal(limitWords({ text: "pH 7.2-7.8" }), "");
  assert.equal(unbreachedWords({ standards: [{ id: "a" }, { id: "b" }], standards_without_failure: 2 }), "2 performance standards have no functional failure yet.");
  assert.equal(unbreachedWords({ standards: [{ id: "a" }], standards_without_failure: 1 }), "1 performance standard has no functional failure yet.");
  assert.equal(unbreachedWords({ standards: [], standards_without_failure: 0 }), "");
});

test("the search reaches a function's list of performance standards", () => {
  assert.match(rowText({ ref: { text: "Keep", standard: "pH 7.2-7.8; TA", standards: [{ id: "s", text: "TA", parameter: "alkalinity", source: "E25 manual" }] } }), /alkalinity e25 manual/);
});

test("the CSV writes a function's standards as rows, and each failure's breach", () => {
  const rows = positionRcmRows({ positions: [{ id: "p", name: "Pool", depth: 0, unassigned: [], functions: [
    { id: "f", text: "Keep the water balanced", standard: "pH 7.2-7.8; TA 80-120", standard_basis: "## Sums", standards: [{ id: "s1", text: "pH 7.2-7.8" }, { id: "s2", text: "TA 80-120" }], failures: [
      { id: "x1", text: "pH above 7.8", standard: { id: "s1", text: "pH 7.2-7.8" }, modes: [{ id: "m1", text: "Acid under-dosed", decision: null }] },
      { id: "x2", text: "Water unusable", standard: null, modes: [] },
    ] },
    { id: "g", text: "Contain the water", standard: "No leak", standards: [], failures: [{ id: "x3", text: "Leaks", standard: null, modes: [] }] },
  ] }] });
  const at = (r, h) => r[EXPORT_HEADER.indexOf(h)];
  assert.deepEqual(rows.slice(1).map((r) => [at(r, "Function"), at(r, "Performance standard"), at(r, "Functional failure"), at(r, "Failure mode")]), [
    ["Keep the water balanced", "pH 7.2-7.8", "", ""],
    ["Keep the water balanced", "TA 80-120", "", ""],
    ["Keep the water balanced", "pH 7.2-7.8", "pH above 7.8", "Acid under-dosed"],
    ["Keep the water balanced", "", "Water unusable", ""],
    ["Contain the water", "No leak", "Leaks", ""],
  ]);
  assert.equal(at(rows[1], "Standard working"), ""); // a function's notes hold the working now
  assert.equal(at(rows[3], "Standard working"), "");
});

test("limitReads says a limit in words: a range, a single limit, a condition", () => {
  assert.equal(limitReads({ parameter: "total alkalinity", comparator: "between", value: "80-120", unit: "ppm" }), "total alkalinity between 80 and 120 ppm");
  assert.equal(limitReads({ parameter: "pH", comparator: ">=", value: 7.2 }), "pH at least 7.2");
  assert.equal(limitReads({ parameter: "Pressure", comparator: "<", value: "3", unit: "bar", when: "while the pump runs" }), "Pressure below 3 bar while the pump runs");
  assert.equal(limitReads({ parameter: "Flow", comparator: ">", value: "50", unit: "L/s", when: "in use" }), "Flow above 50 L/s in use");
  assert.equal(limitReads({ parameter: "Noise", comparator: "<=", value: "80", when: "running" }), "Noise at most 80 when running");
  assert.equal(limitReads({ comparator: "between" }), "it between …");
  assert.equal(limitReads({ parameter: "pH" }), "");
});

test("a functional failure added from its function goes under its one standard, and says where it went", () => {
  const one = { type: "fn", ref: { standards: [{ id: "s1", text: "180 L/s at 55 m" }] } };
  const two = { type: "fn", ref: { standards: [{ id: "s1", text: "180 L/s" }, { id: "s2", text: "55 m head" }] } };
  assert.equal(onlyStandard(one.ref).id, "s1");
  assert.equal(addedFailureText(one), "Added the functional failure under “180 L/s at 55 m”.");
  assert.equal(onlyStandard(two.ref), null); // which it breaches is for the reader to say
  assert.match(addedFailureText(two), /under No performance standard: drag it onto the one it breaches/);
  assert.equal(onlyStandard({ standard: "180 L/s", standards: [] }), null); // its one text: every failure is under it already
  assert.equal(addedFailureText({ type: "std", ref: {} }), "Added the functional failure.");
});
