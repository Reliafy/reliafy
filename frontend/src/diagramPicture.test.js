import { test } from "node:test";
import assert from "node:assert/strict";
import { diagramSvg, pictureWords } from "./diagramPicture.js";

const SHAPES = [
  { kind: "path", d: "M 0 40 L 60 40", stroke: "#888888", width: 2, arrow: true },
  { kind: "box", x: 60, y: 10, w: 160, h: 60, r: 8, fill: "rgb(255, 255, 255)", stroke: "rgb(1, 2, 3)", line: 1 },
  { kind: "text", x: 70, y: 30, w: 80, text: "Valve <A> & seat", size: 14, weight: 600, fill: "rgb(0, 0, 0)" },
  { kind: "text", x: 70, y: 50, w: 6, text: "1", size: 12, fill: "rgb(0, 0, 0)" },
];
const BOX = { x: 0, y: 10, w: 220, h: 60 };

test("the picture holds the blocks, their words made safe, and the diagram's name", () => {
  const { svg, width, height } = diagramSvg(SHAPES, BOX, { title: "Pumps & valves", sub: "Network · times in hours" });
  for (const words of ["Pumps &amp; valves", "Network · times in hours", "Valve &lt;A&gt; &amp; seat", 'marker-end="url(#to)"']) {
    assert.ok(svg.includes(words), words);
  }
  assert.ok(!svg.includes("<A>") && !/NaN|undefined|null/.test(svg));
  assert.ok(width >= 220 + 48 && height >= 60 + 48);
});

test("words keep the width they took on the page, so they stay inside their block", () => {
  const { svg } = diagramSvg(SHAPES, BOX, { title: "Pumps" });
  assert.match(svg, /textLength="80"[^>]*>Valve/);
  assert.ok(!/textLength[^>]*>1</.test(svg)); // one character has no gaps to stretch
});

test("a diagram drawn far from the origin starts at the margin", () => {
  const { svg } = diagramSvg(SHAPES, { ...BOX, x: 4000, y: -900 }, { title: "Pumps" });
  assert.ok(svg.includes("translate(-3976 980)"));
});

test("nothing drawn, no picture", () => {
  assert.equal(diagramSvg([], null, { title: "Empty" }), null);
});

test("the line under the name says what kind of diagram it is and its unit", () => {
  assert.equal(pictureWords({ unit: "Hours" }), "Reliability block diagram, not repaired · times in hours");
  assert.equal(pictureWords({ repairable: true, unit: "Days" }), "Reliability block diagram, repairable · times in days");
  assert.equal(pictureWords({ repairable: true, safety: true, unit: "Hours" }), "Safety function · times in hours");
  assert.equal(pictureWords({ network: true }), "Network");
});
