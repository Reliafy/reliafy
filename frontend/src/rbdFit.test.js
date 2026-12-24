import assert from "node:assert/strict";
import { test } from "node:test";

import { READABLE, fitPadding, fittedHeight, readableStart } from "./rbdFit.js";

const wide = { x: 100, y: 40, width: 1400, height: 500 };
const phone = { width: 390, height: 800 };

test("on a phone a wide diagram opens at its start, at a size to read", () => {
  const at = readableStart(wide, phone);
  assert.equal(at.zoom, READABLE);
  assert.equal(at.x + wide.x * at.zoom, 16); // its left edge just inside the screen
  assert.equal(at.y + (wide.y + wide.height / 2) * at.zoom, 400); // centred top to bottom
});

test("a small diagram, a wide screen and an empty diagram are fitted whole", () => {
  assert.equal(readableStart({ x: 0, y: 0, width: 500, height: 200 }, phone), null);
  assert.equal(readableStart(wide, { width: 1440, height: 900 }), null);
  assert.equal(readableStart({ x: 0, y: 0, width: 0, height: 0 }, phone), null);
  assert.equal(readableStart(wide, null), null);
});

test("a canvas is as tall as its blocks need: a short row takes a strip, a tall tree is held to a screen", () => {
  assert.equal(fittedHeight({ width: 960, height: 56 }, 874), 160); // four blocks in a row
  assert.equal(fittedHeight({ width: 800, height: 260 }, 900), 260 + 96); // at full size, with room for the buttons
  assert.equal(fittedHeight({ width: 1600, height: 500 }, 832), 250 + 96); // shrunk to half to fit the width
  assert.equal(fittedHeight({ width: 900, height: 4000 }, 900), 640);
  assert.equal(fittedHeight({ width: 0, height: 0 }, 900), null);
  assert.equal(fittedHeight({ width: 900, height: 100 }, 0), null);
});

test("the blocks stay clear of the frame, whichever side they fill", () => {
  // React Flow's fit: the drawing at the zoom that leaves `padding` of its own size, centred.
  const clear = (b, box) => {
    const p = fitPadding(b, box);
    const zoom = Math.min(1, box.width / (b.width * (1 + p)), box.height / (b.height * (1 + p)));
    return [(box.width - b.width * zoom) / 2, (box.height - b.height * zoom) / 2];
  };
  const tall = clear({ width: 700, height: 420 }, { width: 900, height: 220 }); // two saws, one over the other
  assert.ok(Math.abs(tall[1] - 12) < 1e-9 && tall[0] > 12, `${tall}`);
  const long = clear({ width: 1400, height: 60 }, { width: 420, height: 220 });
  assert.ok(Math.abs(long[0] - 12) < 1e-9 && long[1] > 12, `${long}`);
  // A tall enough box keeps the usual share, and nothing to measure falls back to it.
  assert.equal(fitPadding({ width: 1400, height: 900 }, { width: 1400, height: 900 }), 0.04);
  assert.equal(fitPadding({ width: 0, height: 0 }, { width: 900, height: 220 }), 0.04);
  assert.equal(fitPadding({ width: 10, height: 10 }, undefined), 0.04);
});
