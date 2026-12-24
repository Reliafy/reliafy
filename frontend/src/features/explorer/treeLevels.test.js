// A row closed by hand stays closed, whenever more of the tree comes in: the Explorer's own hook,
// run by React with nothing drawn (a component that shows nothing needs only a bare container).
import test from "node:test";
import assert from "node:assert/strict";
import { createElement, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { useTreeLevels } from "./treeLevels.js";

const NO_OP = () => {};
// React's work done, counted in turns of the event loop: a busy machine only takes longer over it.
const settled = async () => { for (let turn = 0; turn < 60; turn += 1) await new Promise((done) => setTimeout(() => setImmediate(done), 0)); };
const container = () => {
  const events = { addEventListener: NO_OP, removeEventListener: NO_OP };
  return { nodeType: 1, nodeName: "DIV", tagName: "DIV", namespaceURI: "http://www.w3.org/1999/xhtml", textContent: "",
    ownerDocument: { nodeType: 9, ...events }, ...events };
};
// A line of rows, each under the one before.
const tree = (...keys) => ({ roots: [keys[0]], rows: new Map(keys.map((key, i) => [key, {
  key, depth: i, parent: keys[i - 1] ?? null, kids: keys[i + 1] ? [keys[i + 1]] : [], ref: {},
}])) });

// `arrives(display, then)`: more of the tree comes in, and `then` runs once that's drawn but before
// its effects have run (React lets other work in there when a render takes more than 5 ms).
async function explorer(t, first) {
  const before = globalThis.window;
  globalThis.window = { event: undefined, HTMLIFrameElement: class {}, addEventListener: NO_OP, removeEventListener: NO_OP };
  let now = null;
  let drawn = null;
  const defaultOpen = new Set();
  function Explorer() {
    const [display, setDisplay] = useState(first);
    const [openBy, setOpenBy] = useState({});
    const [levelBy, setLevelBy] = useState({});
    const open = openBy.positions || defaultOpen;
    const scope = {
      params: new URLSearchParams(), location: {}, mode: "positions", data: {}, whole: display, display, pinKey: null, filter: null, focus: null,
      chips: [], rpnMin: null, selected: {}, latest: { current: {} }, pending: { current: null }, defaultOpen, open, openBy, setOpenBy,
      levelBy, setLevelBy, levelsOnly: (_, set) => set, dropFocus: NO_OP, unpin: NO_OP, setCollapsed: NO_OP, setFopen: NO_OP, setScrollTo: NO_OP,
      setOpenSet: (next) => setOpenBy((o) => ({ ...o, positions: next })),
    };
    useTreeLevels(scope);
    now = { ...scope, setDisplay };
    if (drawn) for (const from = performance.now(); performance.now() - from < 20;);
    useLayoutEffect(() => {
      const then = drawn;
      drawn = null;
      if (then) Promise.resolve().then(then);
    });
    return null;
  }
  const root = createRoot(container());
  t.after(async () => {
    root.unmount();
    await settled();
    globalThis.window = before;
  });
  root.render(createElement(Explorer));
  await settled();
  const arrives = async (display, then = NO_OP) => {
    drawn = then;
    now.setDisplay(display);
    await settled();
  };
  return { now: () => now, arrives };
}

test("rows that arrive after a level is chosen open to it", async (t) => {
  const { now, arrives } = await explorer(t, tree("line", "pump"));
  now().setLevel(Infinity);
  await settled();
  await arrives(tree("line", "pump", "function", "failure"));
  assert.ok(now().open.has("pump") && now().open.has("function"));
});

test("a row closed just as more arrives stays closed", async (t) => {
  const { now, arrives } = await explorer(t, tree("line", "pump", "function", "failure"));
  now().setLevel(Infinity);
  await settled();
  assert.ok(now().open.has("function"));
  await arrives(tree("line", "pump", "function", "failure", "mode"), () => now().toggle("function"));
  assert.equal(now().open.has("function"), false);
  assert.ok(now().open.has("pump"));
  // And with what arrives after that.
  await arrives(tree("line", "pump", "function", "failure", "mode", "effect"));
  assert.equal(now().open.has("function"), false);
});
