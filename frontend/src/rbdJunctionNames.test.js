// NET-J01 / NET-J03: unnamed junctions are told apart wherever one is picked (Connect to ›, a
// network's From and To), never by an internal id; junctions can be a network's terminals; and a
// junction can be renamed on the canvas.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { STEP_X, blockName, connectTargets, junctionLabels } from "./rbdBuilderOps.js";
import { networkPoints, terminalOptions } from "./rbdMission.js";

const node = (id, x, y = 0, extra = {}) => ({ id, type: "component", data: { label: id.toUpperCase() }, position: { x, y }, ...extra });
const junction = (id, x, y = 0, label) => ({ id, type: "knode", data: { n: 1, ...(label !== undefined ? { label } : {}) }, position: { x, y } });
const e = (source, target) => ({ id: `${source}-${target}`, source, target });

// The hospital feed: S-A, S-B, A-B, A-C, B-C, A-H, C-H, with junctions A, B and C unnamed.
const feed = () => ({
  nodes: [
    { id: "input", type: "input", data: { label: "Input" }, position: { x: 0, y: 0 } },
    { id: "output", type: "output", data: { label: "Output" }, position: { x: 6 * STEP_X, y: 0 } },
    { ...node("sa", STEP_X), data: { label: "S-A" } }, { ...node("sb", STEP_X, 150), data: { label: "S-B" } },
    junction("k9", 2 * STEP_X), junction("k3", 2 * STEP_X, 150), junction("k5", 4 * STEP_X, 0, "k5"),
    { ...node("ab", 3 * STEP_X, 75), data: { label: "A-B" } }, { ...node("bc", 3 * STEP_X, 150), data: { label: "B-C" } },
    { ...node("ac", 3 * STEP_X), data: { label: "A-C" } }, { ...node("ah", 5 * STEP_X), data: { label: "A-H" } },
    { ...node("ch", 5 * STEP_X, 150), data: { label: "C-H" } },
  ],
  edges: [e("input", "sa"), e("input", "sb"), e("sa", "k9"), e("sb", "k3"), e("k9", "ab"), e("ab", "k3"),
    e("k9", "ac"), e("ac", "k5"), e("k3", "bc"), e("bc", "k5"), e("k9", "ah"), e("k5", "ch"),
    e("ah", "output"), e("ch", "output")],
});

test("unnamed junctions get distinct labels naming the blocks wired to them, never an id", () => {
  const { nodes, edges } = feed();
  const labels = junctionLabels(nodes, edges);
  assert.equal(labels.get("k9"), "Junction 1, joining S-A, A-B, A-C and 1 more");
  assert.equal(labels.get("k3"), "Junction 2, joining S-B, A-B, B-C");
  // A label that is only the server's id ("k5") is unnamed too.
  assert.equal(labels.get("k5"), "Junction 3, joining A-C, B-C, C-H");
  assert.equal(new Set(labels.values()).size, 3);
  for (const l of labels.values()) assert.doesNotMatch(l, /\bk\d+\b/);
  // A sheet's own id ("Z5") is its name, though it equals the id.
  assert.equal(blockName(junction("Z5", 0, 0, "Z5")), "Z5");
  assert.equal(blockName(junction("A", 0, 0, "A")), "A");
  // A named junction keeps its own name and isn't renumbered.
  nodes[4].data.label = "A";
  const named = junctionLabels(nodes, edges);
  assert.equal(named.has("k9"), false);
  assert.equal(named.get("k3"), "Junction 1, joining S-B, A-B, B-C");
  assert.equal(blockName(nodes[4]), "A");
  assert.equal(junctionLabels([junction("k1", 0)], []).get("k1"), "Junction 1, not connected yet");
});

test("Connect to › lists the junctions apart", () => {
  const { nodes, edges } = feed();
  const labels = connectTargets(nodes, edges, "bc").map((t) => t.label);
  const junctions = labels.filter((l) => l.startsWith("Junction"));
  assert.equal(junctions.length, 2); // it already feeds k5
  assert.equal(new Set(junctions).size, 2);
  assert.ok(!labels.includes("Junction"));
});

test("a network's From and To offer the junctions (they never fail, like Input and Output), not vote nodes", () => {
  const { nodes, edges } = feed();
  const withVote = [...nodes, { id: "k7", type: "knode", data: { n: 2 }, position: { x: 0, y: 300 } }];
  const options = terminalOptions(withVote, edges);
  const ids = options.map((o) => o.value);
  assert.ok(ids.includes("k9") && ids.includes("k3") && ids.includes("k5"));
  assert.ok(!ids.includes("k7"));
  assert.equal(options.find((o) => o.value === "k3").label, "Junction 2, joining S-B, A-B, B-C");
  assert.equal(options.find((o) => o.value === "input").label, "Input");
});

test("a junction draws its name and takes the rename field (Rename… used to do nothing)", () => {
  const src = readFileSync(new URL("./components/RbdNodes.jsx", import.meta.url), "utf8");
  const branch = src.slice(src.indexOf("if (state === \"ok\" && need === 1)"), src.indexOf("const moon = moonText"));
  assert.match(branch, /rbd-junction-name/);
  assert.match(branch, /<NodeTitle nodeId=\{id\}/);
});

test("a network's ends keep the names they're given", () => {
  const named = (type, label) => ({ id: type, type, data: { label } });
  assert.equal(blockName(named("input", "Plant")), "Plant");
  assert.equal(blockName(named("output", "Output")), "Output");
  assert.equal(blockName(named("input", "IN")), "Input");
  const options = terminalOptions([named("input", "Plant"), named("output", "")], []);
  assert.deepEqual(options.map((o) => o.label), ["Plant", "Output"]);
});

test("every point: an end wired straight to a junction is that junction, counted once", () => {
  const nodes = [{ id: "input", type: "input" }, { id: "output", type: "output" }, junction("z1", 0), junction("z2", 1), node("l", 2)];
  const edges = [e("z1", "l"), e("l", "z2"), e("input", "z1")];
  const every = (more = []) => networkPoints({ nodes, edges: [...edges, ...more], network: { terminals: "all" } });
  assert.deepEqual(every(), ["z1", "z2"]);
  assert.deepEqual(every([e("l", "output")]), ["output", "z1", "z2"]); // on a line of its own: a point too
  // Nothing but one junction left: the ends count, so there's something to ask about.
  assert.deepEqual(networkPoints({ nodes, edges: [e("input", "z1"), e("z1", "output")], network: { terminals: "all" } })
    .filter((id) => id !== "z2"), ["z1"]);
});
