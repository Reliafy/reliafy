// A diagram just opened isn't changed, whenever its answer comes in, and its identical units are drawn as it
// asks: the editor's own hooks, run by React with nothing drawn (a component that shows nothing needs only a bare container).
import test from "node:test";
import assert from "node:assert/strict";
import { createElement, useLayoutEffect } from "react";
import { createRoot } from "react-dom/client";
import useDiagramHistory from "./useDiagramHistory.js";
import useDiagramState from "./useDiagramState.js";
import useFoldedUnits from "./useFoldedUnits.js";

const NO_OP = () => {};
// React's work done: counted in turns of the event loop, not milliseconds, so a busy machine can't
// have the test look before React has finished.
const settled = async () => { for (let turn = 0; turn < 60; turn += 1) await new Promise((done) => setTimeout(() => setImmediate(done), 0)); };
const container = () => {
  const events = { addEventListener: NO_OP, removeEventListener: NO_OP };
  return { nodeType: 1, nodeName: "DIV", tagName: "DIV", namespaceURI: "http://www.w3.org/1999/xhtml", textContent: "",
    ownerDocument: { nodeType: 9, ...events }, ...events };
};
const diagram = (label) => ({ unit: "Hours", edges: [], nodes: [
  { id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
  { id: "c1", type: "component", position: { x: 90, y: 0 }, data: { label } },
] });
const labels = (nodes) => nodes.map((n) => n.data?.label || n.id);

// The editor as it starts, before its diagram's answer. `now()`: the hooks' values. `measured(then)`:
// the canvas measures its blocks, and `then` runs once that's drawn but before its effects have run
// (React lets other work in there when a render takes more than 5 ms).
async function editor(t) {
  const before = globalThis.window;
  globalThis.window = { event: undefined, HTMLIFrameElement: class {} };
  let now = null;
  let drawn = null;
  function Editor() {
    const state = useDiagramState({ startsNew: false, fitWhenMeasured: NO_OP, setAutosaveHeld: NO_OP });
    const units = useFoldedUnits({ ...state, fitWhenMeasured: NO_OP });
    now = { ...state, units, ...useDiagramHistory({ ...state, setConnectHint: NO_OP }) };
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
  root.render(createElement(Editor));
  await settled();
  const measured = async (then) => {
    drawn = then;
    now.onNodesChange(now.nodes.map((n) => ({ id: n.id, type: "dimensions", dimensions: { width: 90, height: 40 } })));
    await settled();
  };
  return { now: () => now, measured };
}

for (const [whose, readOnly] of [["a sample", true], ["the user's own", false]]) {
  test(`${whose}, its answer in just as the canvas is measured: not changed, and nothing to undo`, async (t) => {
    const { now, measured } = await editor(t);
    await measured(() => now().loadGraph(diagram("PLC controller"), "r1", "Pump station", null, readOnly));
    assert.deepEqual(labels(now().nodes), ["input", "PLC controller"]);
    assert.equal(now().dirty, false);
    assert.equal(now().dirtySinceStep, false);
    assert.equal(now().history.past.length, 0); // Undo stops at the diagram as opened
    assert.deepEqual(labels(now().history.present.state.nodes), ["input", "PLC controller"]);

    // An edit is a change, and Undo goes back to the diagram as opened.
    now().setNodes((nodes) => nodes.map((n) => (n.id === "c1" ? { ...n, data: { label: "Spare" } } : n)));
    await settled();
    assert.equal(now().dirty, true);
    now().undo();
    await settled();
    assert.deepEqual(labels(now().nodes), ["input", "PLC controller"]);
    assert.equal(now().dirty, false);
  });
}

test("another diagram opened in its place, at the same moment: not changed either", async (t) => {
  const { now, measured } = await editor(t);
  now().loadGraph(diagram("First"), "r1", "One", null, false);
  await settled();
  assert.equal(now().dirty, false);
  await measured(() => now().loadGraph(diagram("Second"), "r2", "Two", null, true));
  assert.deepEqual(labels(now().nodes), ["input", "Second"]);
  assert.equal(now().dirty, false);
  assert.equal(now().history.past.length, 0);
});

test("a diagram opened with a block just added to it counts as changed, so it's saved", async (t) => {
  const { now, measured } = await editor(t);
  await measured(() => {
    now().changedOnOpenRef.current = true;
    now().loadGraph(diagram("Added"), "r1", "One");
  });
  assert.equal(now().dirty, true);
  assert.equal(now().history.past.length, 0);
});

// Six identical pumps side by side, their ids starting with `id`.
const pumps = (id) => {
  const ids = [1, 2, 3, 4, 5, 6].map((n) => `${id}${n}`);
  return { unit: "Hours", edges: ids.flatMap((c) => [{ id: `i-${c}`, source: "input", target: c }, { id: `${c}-o`, source: c, target: "output" }]),
    nodes: [
      { id: "input", type: "input", position: { x: 0, y: 200 }, data: {} },
      ...ids.map((c, i) => ({ id: c, type: "component", position: { x: 200, y: i * 80 }, data: { label: `Pump ${i + 1}`, distribution: "exponential", params: [0.001] } })),
      { id: "output", type: "output", position: { x: 400, y: 200 }, data: {} },
    ] };
};

test("units shown one by one stay so when the diagram is first saved, and not in the next one opened", async (t) => {
  const { now, measured } = await editor(t);
  const boxes = () => now().units.drawn.boxes.size;
  now().loadGraph(pumps("a"), null, "");
  await settled();
  assert.equal(boxes(), 1);
  now().units.showAll([...now().units.drawn.boxes.values()]);
  await settled();
  assert.equal(boxes(), 0);
  now().setSavedRbdId("r1"); // saved: the same diagram, with an id
  await settled();
  assert.equal(boxes(), 0);
  await measured(() => now().loadGraph(pumps("a"), "r2", "A copy with the same blocks"));
  assert.equal(boxes(), 1);
});
