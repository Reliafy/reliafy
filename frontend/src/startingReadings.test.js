import test from "node:test";
import assert from "node:assert/strict";
import { noAgeParts, noAgeWords, readingBoxes, typedReadings } from "./startingReadings.js";

const row = (label, more = {}) => ({ block: label, label, unit: "hours", age: null, position: { id: `p-${label}`, name: label }, ...more });
const meter = { id: "c1", name: "Hour meter", reading: 2000, read_on: "2026-12-23" };

test("a box for each part with no counter, one shared by the parts on one meter", () => {
  assert.deepEqual(readingBoxes([row("Engine"), row("Pump")]).map((b) => [b.label, b.counterId, b.positionId, b.name, b.last]),
    [["Engine", null, "p-Engine", "Hour meter", null], ["Pump", null, "p-Pump", "Hour meter", null]]);
  const shared = readingBoxes([row("Engine", { age: 2000, counter: meter }), row("Pump", { age: 2000, counter: meter }), row("Final drive")]);
  assert.deepEqual(shared.map((b) => [b.label, b.counterId]), [["Final drive", null], ["Engine and Pump", "c1"]]);
  assert.deepEqual(shared[1].last, { value: 2000, on: "2026-12-23" });
});

test("a counter never read takes the reading; calendar lives and constant rates have no box", () => {
  assert.equal(readingBoxes([row("Engine", { counter: { ...meter, reading: null, read_on: null } })])[0].last, null);
  assert.deepEqual(readingBoxes([row("Seal", { unit: "days" }), row("Radio", { constant_rate: true }), row("Loose", { position: undefined })]), []);
  assert.equal(readingBoxes([row("Axle", { unit: "km" })])[0].name, "Km counter");
});

test("one meter on the whole asset, offered where two or more parts have no counter", () => {
  const whole = { id: "top", name: "HT-03" };
  const [first, ...rest] = readingBoxes([row("Engine", { age: 2000, counter: meter }), row("Pump"), row("Gearbox")], whole);
  assert.deepEqual([first.label, first.positionId, first.whole, first.counterId], ["HT-03", "top", true, null]);
  // Those with no reading yet come before those with one.
  assert.deepEqual(rest.map((b) => b.label), ["Pump", "Gearbox", "Engine"]);
  assert.equal(readingBoxes([row("Engine", { age: 1, counter: meter }), row("Pump")], whole).some((b) => b.whole), false);
  assert.equal(readingBoxes([row("Engine"), row("Axle", { unit: "km" })], whole).some((b) => b.whole), false);
});

test("readings as people type them; a wrong one is held back", () => {
  const boxes = readingBoxes([row("Engine"), row("Pump"), row("Gearbox")]);
  const { ready, bad } = typedReadings(boxes, { "p-Engine:hours": "11,800", "p-Pump:hours": "6.500,1" });
  assert.deepEqual(ready.map((r) => [r.box.label, r.value]), [["Engine", 11800]]);
  assert.deepEqual([...bad], ["p-Pump:hours"]);
});

test("the parts with no age, beside the figure", () => {
  const ages = [row("Engine"), row("Pump", { age: 6500 }), row("Radio", { constant_rate: true }), row("Seal", { renewed: true })];
  assert.deepEqual(noAgeParts({ setup: { from: "today" }, start_ages: ages }), ["Engine"]);
  assert.deepEqual(noAgeParts({ setup: { from: "new" }, start_ages: ages }), []);
  assert.equal(noAgeWords(1, 4), "No age recorded for 1 of 4 parts, taken as new");
  assert.equal(noAgeWords(5, 5), "No ages recorded: worked out from new");
  assert.equal(noAgeWords(0, 5), "");
});
