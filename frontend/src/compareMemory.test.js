import test from "node:test";
import assert from "node:assert/strict";
import { keepCompare, lastCompare } from "./compareMemory.js";

const store = () => { const m = new Map(); return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) }; };
const COLS = [{ name: "months" }, { name: "supplier" }, { name: "site" }, { name: "failed" }];
const asked = { timeCol: "months", groupCol: "supplier", censorCol: "failed", causeCol: "", status: { c_invert: true, c_map: null }, unit: "months", tau: "24", reference: "A" };

test("the comparison last made of a dataset is there on coming back, settings and all", () => {
  const s = store();
  assert.equal(lastCompare("d1", COLS, null, s), null);
  keepCompare("d1", asked, s);
  keepCompare("d2", { ...asked, groupCol: "site" }, s);
  assert.deepEqual(lastCompare("d1", COLS, null, s), { ...asked, id: "d1" });
  assert.equal(lastCompare("d2", COLS, null, s).groupCol, "site");
  keepCompare("d1", { ...asked, tau: "12" }, s); // the newest wins
  assert.equal(lastCompare("d1", COLS, null, s).tau, "12");
});

test("not when a column has gone, or a link asks for another split", () => {
  const s = store();
  keepCompare("d1", asked, s);
  assert.equal(lastCompare("d1", COLS.filter((c) => c.name !== "failed"), null, s), null);
  assert.equal(lastCompare("d1", COLS, "site", s), null);
  assert.equal(lastCompare("d1", COLS, "supplier", s).tau, "24");
});

test("a browser that keeps nothing is no error", () => {
  const closed = { getItem: () => { throw new Error("no"); }, setItem: () => { throw new Error("no"); } };
  assert.doesNotThrow(() => keepCompare("d1", asked, closed));
  assert.equal(lastCompare("d1", COLS, null, closed), null);
});
