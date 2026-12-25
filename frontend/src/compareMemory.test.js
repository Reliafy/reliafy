import test from "node:test";
import assert from "node:assert/strict";
import { askedCompare, compareParams, keepCompare, lastCompare } from "./compareMemory.js";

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

test("a comparison's address opens on the same comparison in anybody's browser", () => {
  const q = new URLSearchParams(Object.entries(compareParams(asked)).filter(([, v]) => v != null));
  assert.equal(q.toString(), "compare=supplier&run=1&time=months&status=failed&unit=months&window=24&against=A&read=%7B%22invert%22%3Atrue%7D");
  assert.deepEqual(askedCompare(`?${q}`, COLS), { endCol: "", entryCol: "", countCol: "", ...asked });
  // What each status word means goes with it.
  const words = { ...asked, status: { c_invert: false, c_map: { "changed at shutdown": 1, failed: 0 } } };
  const back = askedCompare(`?${new URLSearchParams(Object.entries(compareParams(words)).filter(([, v]) => v != null))}`, COLS);
  assert.deepEqual(back.status, words.status);
});

test("an address that names no time column, or a column that has gone, starts from the data's own reading", () => {
  assert.equal(askedCompare("?compare=supplier&run=1", COLS), null);
  assert.equal(askedCompare("?compare=", COLS), null);
  assert.equal(askedCompare("?compare=supplier&time=hours", COLS), null);
  assert.equal(askedCompare("?compare=supplier&time=months&read=nonsense", COLS), null);
});
