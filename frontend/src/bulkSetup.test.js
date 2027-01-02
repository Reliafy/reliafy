import { test } from "node:test";
import assert from "node:assert/strict";
import { fitAllMissing, namesLine, offersFitAll, severalDoneText, severalMissing, severalNames } from "./bulkSetup.js";

test("names from a pattern, as the server makes them", () => {
  assert.deepEqual(severalNames("Motor {n}", 3), ["Motor 1", "Motor 2", "Motor 3"]);
  assert.deepEqual(severalNames("Leg", 2, 0), ["Leg 0", "Leg 1"]);
  assert.deepEqual(severalNames("", 3), []);
  assert.deepEqual(severalNames("X", 0), []);
  assert.equal(namesLine(severalNames("Motor {n}", 8)), "Motor 1, Motor 2 … Motor 8");
  assert.equal(namesLine(["A", "B"]), "A, B");
});

test("a greyed button names what's missing", () => {
  assert.match(severalMissing("", 8), /names/);
  assert.match(severalMissing("Motor {n}", ""), /how many/);
  assert.equal(severalMissing("Motor {n}", 8), null);
  assert.match(fitAllMissing(""), /date/);
  assert.equal(fitAllMissing("2025-06-02"), null);
  assert.equal(severalDoneText(1, "IN-8"), "Added 1 position inside IN-8.");
});

test("fit every empty position: on a position or place with something inside, never a design", () => {
  assert.equal(offersFitAll({ type: "pos", kids: ["a"] }), true);
  assert.equal(offersFitAll({ type: "loc", kids: ["a"] }), true);
  assert.equal(offersFitAll({ type: "pos", kids: [] }), false);
  assert.equal(offersFitAll({ type: "pos", kids: ["a"] }, { design: true }), false);
  assert.equal(offersFitAll({ type: "item", kids: ["a"] }), false);
});
