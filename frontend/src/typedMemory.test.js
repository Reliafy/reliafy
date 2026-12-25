import { test } from "node:test";
import assert from "node:assert/strict";
import { keepTyped, lastTyped } from "./typedMemory.js";

const box = () => { const m = {}; return { getItem: (k) => m[k] ?? null, setItem: (k, v) => { m[k] = String(v); }, m }; };

test("what was typed in a tool comes back, one per tool and thing, newest 30", () => {
  const s = box();
  assert.deepEqual(lastTyped("overhaul:m1", s), {});
  keepTyped("overhaul:m1", { cr: "16500" }, s);
  keepTyped("overhaul:m2", { cr: "9" }, s);
  keepTyped("overhaul:m1", { cr: "16500", co: "78000" }, s);
  assert.deepEqual(lastTyped("overhaul:m1", s), { cr: "16500", co: "78000" });
  assert.deepEqual(lastTyped("overhaul:m2", s), { cr: "9" });
  for (let i = 0; i < 40; i += 1) keepTyped(`t${i}`, { i }, s);
  assert.equal(JSON.parse(s.m["reliafy.tools.typed"]).length, 30);
  assert.deepEqual(lastTyped("overhaul:m1", s), {});
});

test("no storage, or something else in it: nothing, never a throw", () => {
  assert.deepEqual(lastTyped("a", null), {});
  keepTyped("a", {}, null);
  assert.deepEqual(lastTyped("a", { getItem: () => "{not json" }), {});
  assert.deepEqual(lastTyped("a", { getItem: () => '[{"key":"a","value":"x"}]' }), {});
  keepTyped("a", {}, { getItem: () => null, setItem: () => { throw new Error("full"); } });
});
