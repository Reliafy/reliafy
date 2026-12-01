import test from "node:test";
import assert from "node:assert/strict";
import { ageText, countedFrom } from "./ageNow.js";

const ac = { id: "ac", name: "Survey aircraft", kind: "location" };
const hours = { link_id: "l1", unit: "flight hours", age: 1850, basis: "counter", counter: { id: "c1", name: "Airframe flight hours", on: ac } };
const lands = { link_id: "l2", unit: "landings", age: 60, basis: "counter", counter: { id: "c2", name: "Landings", on: ac } };

test("an age from the asset's counter says the counter and where it is", () => {
  assert.equal(ageText(hours, "e1"), "1,850 flight hours, from Airframe flight hours on Survey aircraft");
  assert.equal(ageText(lands, "b2"), "60 landings, from Landings on Survey aircraft");
});

test("its own counter isn't said to be elsewhere; no age says why", () => {
  assert.equal(ageText({ ...lands, counter: { ...lands.counter, on: { id: "b2", name: "Brake 2" } } }, "b2"), "60 landings, from Landings");
  assert.equal(ageText({ unit: "landings", age: null, reason: "no landings counter on this position" }),
    "No age yet: no landings counter on this position.");
  assert.equal(ageText({ unit: "days", age: 212, basis: "calendar" }), "212 days since it was fitted");
});

test("the counters elsewhere that count it, once each", () => {
  assert.deepEqual(countedFrom([hours, lands, { ...hours, link_id: "l3" }], "e1").map((c) => c.name),
    ["Airframe flight hours", "Landings"]);
  assert.deepEqual(countedFrom([{ ...hours, counter: { ...hours.counter, on: { id: "e1" } } }], "e1"), []);
});

test("an age read days ago says it's projected from the reading, and how", () => {
  const row = { age: 2626, unit: "hours", basis: "plan", counter: { id: "c", name: "Hours", on: { id: "imp", name: "Impeller" }, reading: 2610, read_on: "2026-12-01" },
    projected: { added: 16, by: "plan" } };
  assert.equal(ageText(row, "imp"), "2,626 hours, projected by its operating plan from Hours (2,610 hours on 1 Dec 2026)");
  assert.equal(ageText({ ...row, projected: { added: 9, by: "rate" } }, "pump"),
    "2,626 hours, projected at its usual rate from Hours on Impeller (2,610 hours on 1 Dec 2026)");
});
