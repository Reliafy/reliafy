import test from "node:test";
import assert from "node:assert/strict";
import { coveredBy, tipToClose } from "./openTips.js";

// Stand-ins for the page: words at a height, in a layer or not; layers in the page's order.
const layer = (at) => ({ at, compareDocumentPosition: (o) => (o.at > at ? 4 : 2), contains(w) { return w.own === this; } });
const words = ({ own = null, top = 100, height = 32 } = {}) => ({ own, closest: () => own, getBoundingClientRect: () => ({ top, height, bottom: top + height }) });
const page = (tips, layers = []) => ({ getElementById: (id) => tips[id] || null, querySelectorAll: () => layers });
const esc = { key: "Escape", defaultPrevented: false };

test("Escape closes the tip last opened, and only Escape does", () => {
  const doc = page({ a: words(), b: words() });
  assert.equal(tipToClose(esc, ["a", "b"], doc, 900), "b");
  assert.equal(tipToClose({ key: "Enter" }, ["a"], doc, 900), null);
  assert.equal(tipToClose({ ...esc, defaultPrevented: true }, ["a"], doc, 900), null);
  assert.equal(tipToClose(esc, [], doc, 900), null);
});

test("a tip nobody can see doesn't take the press", () => {
  const doc = page({ above: words({ top: -80 }), below: words({ top: 950 }), hidden: words({ top: 0, height: 0 }) });
  assert.equal(tipToClose(esc, ["above", "below", "hidden", "gone"], doc, 900), null);
});

test("a dialog or a list over the tip closes first; the dialog it's in doesn't", () => {
  const under = layer(1);
  const over = layer(2);
  assert.equal(coveredBy(words(), [over]), true);
  assert.equal(coveredBy(words({ own: over }), [under, over]), false);
  assert.equal(coveredBy(words({ own: under }), [under, over]), true);
  assert.equal(tipToClose(esc, ["a"], page({ a: words() }, [over]), 900), null);
});
