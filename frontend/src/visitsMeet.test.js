import test from "node:test";
import assert from "node:assert/strict";
import { coveredText, keptText, metRows, metText, withCovered, withItText } from "./visitsMeet.js";

const row = (over = {}) => ({ due: "2027-11-15", on: "2027-11-15", how: "held", number: 4, with: null, none_in_time: [], kept_for: null, ...over });
const annual = { id: "a", name: "Annual overhaul" };

test("a covered visit says whose visit covers it, and when", () => {
  assert.equal(coveredText({ name: "Annual overhaul", on: "2027-11-02" }, "2027-11-15"), "covered by Annual overhaul on 2 Nov 2027");
  assert.equal(coveredText({ name: "Annual overhaul", on: "2027-11-15" }, "2027-11-15"), "covered by Annual overhaul that day");
  assert.equal(metText(row({ how: "covered", on: "2027-11-02", with: annual })), "covered by Annual overhaul on 2 Nov 2027");
});

test("one done with another's says so; one on its own date says nothing, unless something kept it there", () => {
  assert.equal(metText(row({ how: "joined", on: "2027-11-02", with: annual })), "done with Annual overhaul on 2 Nov 2027");
  assert.equal(metText(row({ how: "needs", with: annual })), "done with Annual overhaul that day");
  assert.equal(metText(row()), "");
  assert.equal(metText(row({ none_in_time: [annual, { id: "s", name: "Shutdown" }] })),
    "on its own date: Annual overhaul or Shutdown has no visit before it's due");
  assert.equal(keptText({ kept_for: { text: "Held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027" } }),
    "held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027");
  assert.equal(keptText(null), "");
});

test("the jobs raised with a visit are named after it", () => {
  assert.equal(withItText({ with_it: [{ number: 13, title: "Oil change" }, { number: 14, title: "Greasing" }] }), ", and #13 Oil change, #14 Greasing with it");
  assert.equal(withItText({ with_it: [] }), "");
  assert.equal(withItText({}), "");
});

test("the rows of a list: each with its own date, and whether it's held", () => {
  const visits = [row({ due: "2027-08-15", on: "2027-08-15", number: 3 }), row({ how: "covered", on: "2027-11-02", with: annual }), row({ due: "2028-02-02", number: 5 })];
  assert.deepEqual(metRows(visits, 2), [
    { key: "2027-08-15:3", due: "2027-08-15", held: true, text: "" },
    { key: "2027-11-15:4", due: "2027-11-15", held: false, text: "covered by Annual overhaul on 2 Nov 2027" },
  ]);
  assert.deepEqual(metRows(undefined), []);
});

test("the covered visits go among the next ones, by their own dates; one with no date comes last", () => {
  const pkg = {
    next_visits: [{ on: "2027-08-15" }, { on: "2027-11-02", visit: { original_due: "2027-12-01" } }, { on: null, due_at: "at 500 h" }],
    covered_visits: [{ on: "2027-11-15", covered: annual }],
  };
  assert.deepEqual(withCovered(pkg).map((v) => v.on), ["2027-08-15", "2027-11-15", "2027-11-02", null]);
  assert.deepEqual(withCovered(null), []);
});
