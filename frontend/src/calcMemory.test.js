import { test } from "node:test";
import assert from "node:assert/strict";
import { askedOf, askedTimes, keepAsked, keepHeld, copyAsked } from "./calcMemory.js";

const store = () => { const m = new Map(); return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) }; };
const start = { mode: "value", active: "sf", t: 2200, condAge: "", rTarget: 90 };

test("a saved model's calculator opens on the time last asked about", () => {
  const s = store();
  keepAsked("m1", "hours", { ...start, t: "2000", series: ["not kept"] }, start, s);
  assert.deepEqual(askedOf("m1", "hours", s), { ...start, t: "2000" });
  assert.deepEqual(askedOf("m2", "hours", s), {});
  // Another unit since: 2,000 hours isn't 2,000 days.
  assert.deepEqual(askedOf("m1", "days", s), {});
  // Back to where the page starts: nothing to keep.
  keepAsked("m1", "hours", start, start, s);
  assert.deepEqual(askedOf("m1", "hours", s), {});
});

test("an unsaved fit, a shared page and a broken or full store keep nothing", () => {
  const s = store();
  keepAsked(null, "hours", { ...start, t: 5 }, start, s);
  assert.equal(s.getItem("reliafy.calc.asked"), null);
  assert.deepEqual(askedOf("m1", "hours", { getItem: () => "{broken" }), {});
  assert.doesNotThrow(() => keepAsked("m1", "", { t: 1 }, start, { getItem: () => "[]", setItem: () => { throw new Error("full"); } }));
});

test("the time asked of a fit before it's saved is kept with the saved model", () => {
  const s = store();
  keepAsked(null, "hours", { ...start, t: "2000" }, start, s);
  keepHeld("new", s);
  assert.equal(askedOf("new", "hours", s).t, "2000");
  keepHeld("other", s); // only once
  assert.deepEqual(askedOf("other", "hours", s), {});
});

test("a copy opens on what its original was asked, and an original asked nothing leaves it alone", () => {
  const s = store();
  keepAsked("rbd:a", "Hours", { t: "8760" }, {}, s);
  copyAsked("rbd:a", "rbd:b", s);
  assert.equal(askedOf("rbd:b", "Hours", s).t, "8760");
  assert.equal(askedOf("rbd:a", "Hours", s).t, "8760");
  copyAsked("rbd:never", "rbd:c", s);
  assert.deepEqual(askedOf("rbd:c", "Hours", s), {});
});

test("the newest 50 models are kept", () => {
  const s = store();
  for (let i = 0; i < 60; i++) keepAsked(`m${i}`, "", { ...start, t: i }, start, s);
  assert.equal(JSON.parse(s.getItem("reliafy.calc.asked")).length, 50);
  assert.deepEqual(askedOf("m0", "", s), {});
  assert.equal(askedOf("m59", "", s).t, 59);
});

test("the question asked is read as the times a downloaded script answers", () => {
  const s = store();
  const asked = (state) => { keepAsked("m1", "days", { ...start, ...state }, start, s); return askedTimes("m1", "days", s); };
  assert.deepEqual(asked({ t: "2 years" }), { at: 730.5 });
  assert.deepEqual(asked({ t: "100", condAge: "250" }), { at: 100, age: 250 });
  assert.deepEqual(asked({ mode: "remaining", condAge: "250" }), { age: 250 });
  assert.deepEqual(asked({ mode: "time", rTarget: 95 }), {}); // its B-lives are always printed
  assert.deepEqual(asked({ t: "soon" }), {});
  assert.deepEqual(askedTimes("never asked", "days", s), {});
  keepAsked("pair", "days", { t: "4000,3000" }, {}, s); // correlated lives: a time per life
  assert.deepEqual(askedTimes("pair", "days", s), { times: "4000,3000" });
});
