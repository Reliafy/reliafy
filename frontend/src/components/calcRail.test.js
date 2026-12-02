import { test } from "node:test";
import assert from "node:assert/strict";
import { missionPlaceholder, paramBound } from "./calcRail.js";

test("a confidence interval reads in the Panel's bound form", () => {
  assert.equal(paramBound("1.20", "3.40", "90%"), "1.20–3.40 · 90% two-sided");
  assert.equal(paramBound("1.2", "3.4", "95%"), "1.2–3.4 · 95% two-sided");
  assert.equal(paramBound("1.2", "3.4", "95.5%"), "1.2–3.4 · 95.5% two-sided");
  assert.equal(paramBound("1.2", "3.4"), "1.2–3.4 · 90% two-sided");
});

test("a credible or a source's interval says what it is", () => {
  assert.equal(paramBound("1", "2", "90% credible"), "1–2 · 90% two-sided credible");
  assert.equal(paramBound("1", "2", "Source's 5–95%"), "1–2 · Source's 5–95%");
});

test("no interval, no bound", () => {
  assert.equal(paramBound(null, "2", "90%"), null);
  assert.equal(paramBound("1", undefined, "90%"), null);
});

test("a mission-time hint is a year in the model's unit, or nothing", () => {
  assert.equal(missionPlaceholder("hours"), "e.g. 8760 (a year)");
  assert.equal(missionPlaceholder("Hours"), "e.g. 8760 (a year)");
  assert.equal(missionPlaceholder("Days"), "e.g. 365 (a year)");
  assert.equal(missionPlaceholder("months"), "e.g. 12 (a year)");
  assert.equal(missionPlaceholder("years"), "e.g. 1 (a year)");
  assert.equal(missionPlaceholder("Minutes"), "e.g. 525600 (a year)");
  assert.equal(missionPlaceholder("weeks"), "e.g. 52 (a year)");
  assert.equal(missionPlaceholder("cycles"), "");
  assert.equal(missionPlaceholder(""), "");
});
