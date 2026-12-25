import test from "node:test";
import assert from "node:assert/strict";
import { dropFigure, keepFigure, keptFigure } from "./missionFigures.js";

const pct = (v) => `${(v * 100).toFixed(2)}%`;
const at = new Date(2026, 11, 23, 9, 5);

test("a mission flown as today keeps the figure it was opened with, for today", () => {
  assert.equal(keptFigure("r", "m", pct, at), null);
  keepFigure("r", "m", { chance: 0.91167 }, at);
  assert.deepEqual(keptFigure("r", "m", pct, at), { text: "91.17%", title: "The chance the mission completes, from today's ages at 09:05" });
  assert.equal(keptFigure("r", "m", pct, new Date(2026, 11, 24, 9, 0)), null);
  dropFigure("r", "m");
  assert.equal(keptFigure("r", "m", pct, at), null);
});

test("a design's mission: the range over the items built from it", () => {
  keepFigure("r", "d", { chance: 0.998, items: [{ chance: 0.9117 }, { chance: 0.9757 }, { chance: null }] }, at);
  assert.equal(keptFigure("r", "d", pct, at).text, "91.17% to 97.57%");
  assert.match(keptFigure("r", "d", pct, at).title, /each of the 2 items built from it, from their own ages at 09:05/);
  keepFigure("r", "e", { items: [{ chance: null }] }, at);
  assert.equal(keptFigure("r", "e", pct, at), null);
});
