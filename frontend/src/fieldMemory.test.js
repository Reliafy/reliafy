import test from "node:test";
import assert from "node:assert/strict";
import { keepField, lastField } from "./fieldMemory.js";

const store = () => { const m = new Map(); return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) }; };

test("a prediction's field figures come back in the same tab, the newest twenty", () => {
  const s = store();
  assert.equal(lastField("a", s), null);
  keepField("a", { failures: "11", hours: "9100000" }, s);
  assert.deepEqual(lastField("a", s), { failures: "11", hours: "9100000" });
  keepField("a", { failures: "0", hours: "5" }, s);
  assert.deepEqual(lastField("a", s), { failures: "0", hours: "5" });
  for (let i = 0; i < 20; i += 1) keepField(`p${i}`, { failures: "1", hours: "2" }, s);
  assert.equal(lastField("a", s), null);
  assert.equal(lastField("a", null), null);
  assert.equal(lastField("p1", { getItem: () => "not json" }), null);
});
