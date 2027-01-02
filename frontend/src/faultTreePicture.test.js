import { test } from "node:test";
import assert from "node:assert/strict";
import { buildTree, gateText, layout, treeShape, wrapWords } from "./faultTreeLayout.js";
import { faultTreeSvg, pngScale } from "./faultTreePicture.js";

const event = (id, probability) => ({ id, label: id === "a" ? "Valve <A> & seat" : `Pump ${id}`, probability });
const result = {
  top: "G1",
  gates: [
    { id: "G1", kind: "or", role: "top", probability: 0.0298, inputs: [{ kind: "event", id: "a" }, { kind: "gate", id: "G2" }] },
    { id: "G2", kind: "vote", role: "gate", k: 2, probability: 0.01, inputs: ["b", "c", "d"].map((id) => ({ kind: "event", id })) },
  ],
  events: [event("a", 0.02), event("b", 0.1), event("c", 0.1), event("d", 0.1)],
};
const picture = (collapsed = new Set()) => {
  const tree = buildTree(result, collapsed, new Set());
  return faultTreeSvg(layout(tree.root), { textOf: (g) => gateText(g, tree.events, tree.gates, "Loop"), heading: "Loop fault tree", answer: "Top event: probability 0.0298" });
};

test("the picture holds every box, its probability and the answer, with names made safe", () => {
  const { svg, width, height } = picture();
  for (const words of ["Loop fault tree", "Top event: probability 0.0298", "Loop fails", "2 of Pump b,", "P = 0.02", "2/3", "Pump b", "Pump d"]) {
    assert.ok(svg.includes(words), words);
  }
  assert.ok(svg.includes("Valve &lt;A&gt; &amp;") && !svg.includes("<A>"));
  assert.equal((svg.match(/<rect x=/g) || []).length, 6); // two gates and four events
  // Everything is drawn inside the picture.
  for (const [, x, y] of svg.matchAll(/<rect x="([\d.]+)" y="([\d.]+)"/g)) assert.ok(Number(x) + 184 <= width && Number(y) + 62 <= height);
  assert.ok(!/NaN|undefined|null/.test(svg));
});

test("the drawing is framed again when a gate or event is added, not when the figures change", () => {
  const changed = (edit) => { const r = structuredClone(result); edit(r); return treeShape(r) !== treeShape(result); };
  assert.ok(changed((r) => r.gates[1].inputs.push({ kind: "event", id: "a" })));
  assert.ok(changed((r) => r.gates[0].inputs.pop()));
  assert.ok(!changed((r) => { r.gates[0].probability = 0.5; r.events[0].probability = 0.4; r.t = 9; }));
  assert.equal(treeShape(null), "");
});

test("a folded gate stays folded in the picture and says what's under it", () => {
  const { svg } = picture(new Set(["TOP/gate:G2"]));
  assert.ok(svg.includes("+3 below"));
  assert.equal((svg.match(/<rect x=/g) || []).length, 3); // the two gates and the valve
});

test("names wrap over up to three lines, and a longer one says there's more", () => {
  assert.deepEqual(wrapWords("Main feed pump", 18), ["Main feed pump"]);
  assert.deepEqual(wrapWords("Raw water pumping lost", 18), ["Raw water pumping", "lost"]);
  assert.deepEqual(wrapWords("A".repeat(20), 18), ["A".repeat(18), "AA"]);
  const long = wrapWords("one two three four five six seven eight nine ten eleven twelve", 10);
  assert.equal(long.length, 3);
  assert.ok(long[2].endsWith("…"));
});

test("a PNG is drawn at twice the size, less for a tree a browser couldn't hold", () => {
  assert.equal(pngScale(1000, 600), 2);
  assert.ok(pngScale(20000, 800) <= 0.8);
  const s = pngScale(12000, 12000);
  assert.ok(12000 * s * 12000 * s <= 1.0001e8);
});

test("a long diagram name shows whole in the top event and pushes the rest of the tree down", () => {
  const tree = buildTree(result, new Set(), new Set());
  const at = (name) => {
    const placed = layout(tree.root, (g) => gateText(g, tree.events, tree.gates, name));
    return (key) => placed.find((p) => p.n.key === key).y;
  };
  const long = "Cooling water supply to the main condenser, unit 2";
  assert.ok(at(long)("TOP/gate:G2") > at("Loop")("TOP/gate:G2"));
  assert.equal(at(long)("TOP"), 0);
  const textOf = (g) => gateText(g, tree.events, tree.gates, long);
  const { svg, height } = faultTreeSvg(layout(tree.root, textOf), { textOf, heading: "h", answer: "a" });
  const drawn = [...svg.matchAll(/font-weight="600"[^>]*>([^<]*)</g)].map((m) => m[1]).join(" ");
  assert.ok(drawn.includes(`${long} fails`) && !svg.includes("…"), drawn);
  for (const [, y] of svg.matchAll(/<rect x="[\d.]+" y="([\d.]+)"/g)) assert.ok(Number(y) + 62 <= height);
});

test("a vote gate names the blocks that vote, where the names fit its box", () => {
  const events = { a: { label: "Pump A" }, b: { label: "Pump B" }, c: { label: "Pump C" }, d: { label: "The third circulating water pump and its motor" } };
  const vote = (ids) => ({ id: "G2", kind: "vote", k: 2, inputs: ids.map((id) => ({ kind: "event", id })) });
  assert.equal(gateText(vote(["a", "b", "c"]), events, {}).title, "2 of Pump A, Pump B and Pump C fail");
  assert.equal(gateText(vote(["a", "b", "d"]), events, {}).title, "2 of 3 inputs fail");
});
