import assert from "node:assert/strict";
import { test } from "node:test";

import { READABLE, readableStart } from "./rbdFit.js";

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
