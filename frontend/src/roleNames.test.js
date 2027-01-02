import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { roleName, roleNames } from "./roleNames.js";
import { emptyReading, readingIssues, readingText, readingWaiting, valueKind } from "./datasetReading.js";
import { columnFacts } from "./lifeData.js";

test("each column is called by its plain name, its letter after it", () => {
  assert.deepEqual(["x", "c", "n", "xl", "xr", "tl", "tr", "i", "m"].map((r) => roleName(r)), [
    "Time to failure (x)", "Failed or still running (c)", "How many units (n)", "Last seen working (xl)", "Found failed (xr)",
    "Observed from (tl)", "Observed up to (tr)", "Item (i)", "Reading (m)"]);
  assert.equal(roleName("e"), "Failure mode");
  assert.equal(roleNames(["i", "x", "m"], "readings"), "Item (i), When it was read (x) and Reading (m)");
});

test("x is called what it is: never a time to failure where it isn't one", () => {
  const facts = columnFacts({ columns: ["tag", "hours", "MPa"], dtypes: ["str", "float64", "float64"], n_rows: 6, n_unique: [2, 6, 6],
    preview: [["P-1", 10, 300]] });
  const kind = (r, opts) => valueKind({ ...emptyReading(), ...r }, facts, 6, opts);
  assert.equal(kind({ x: "hours", unit: "Hours" }), "life");
  assert.equal(kind({ x: "MPa", unit: "MPa" }), "value");
  assert.equal(kind({ x: "Breaking strength" }), "value");
  // Load cycles are a count of use, not a load.
  assert.equal(kind({ x: "Load cycles", unit: "Cycles" }), "life");
  assert.equal(kind({ x: "hours", m: "wear" }), "readings");
  assert.equal(kind({ x: "hours", i: "tag" }), "items");
  assert.equal(kind({ x: "hours", i: "tag" }, { events: true }), "events");
  assert.equal(kind({ x: "hours", one_stream: true }), "events");
  // The notes, the footer and the summary all use the same name.
  const events = { ...emptyReading(), i: "tag" };
  assert.match(readingWaiting(events, facts, 6, { events: true }), /^Pick a column for Time of each failure \(x\): /);
  assert.match(readingText({ ...emptyReading(), x: "MPa", unit: "MPa", c: "s" }), /^Value at failure \(x\) = MPa/);
  assert.match(readingIssues({ ...events, x: "hours", unit: "Hours", c: "hours" }, facts, 6).map((i) => i.text).join(" "),
    /“hours” is already Time of each row \(x\)/);
});

test("no note or label names a column by its letter alone", () => {
  const bad = [];
  const files = (dir) => readdirSync(new URL(dir, import.meta.url), { withFileTypes: true })
    .filter((f) => /\.jsx?$/.test(f.name) && !/\.test\.js$/.test(f.name)).map((f) => dir + f.name);
  for (const f of [...files("./"), ...files("./components/"), ...files("./views/")]) {
    readFileSync(new URL(f, import.meta.url), "utf8").split("\n").forEach((line, n) => {
      if (/^\s*(\/\/|\*|\{\/\*)/.test(line)) return;
      if (/\bPick (both )?(x|c|n|i|m|xl|tl|tr)\b|\(beside (x|c|n|i|m)\b|\bgive it i\b|\bSet n to\b|<code>(x|c|n|i|m|xl|xr|tl|tr)<\/code>/.test(line)) bad.push(`${f}:${n + 1}`);
    });
  }
  assert.deepEqual(bad, []);
});
