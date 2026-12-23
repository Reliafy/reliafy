import test from "node:test";
import assert from "node:assert/strict";
import { createElement as h, Fragment } from "react";
import { longList, nativeSelected, optionsFromChildren, tellApart, textOf, menuLeft } from "./selectOptions.js";

test("<option> children become rows with string values, like a native list", () => {
  const rows = optionsFromChildren([
    h("option", { key: 1, value: "" }, "— choose —"),
    h("option", { key: 2, value: 3 }, "Three ", "units"),
    false,
    null,
    h("option", { key: 3 }, "No value"),
    h("option", { key: 4, value: "x", disabled: true }, "Off"),
  ]);
  assert.deepEqual(rows, [
    { value: "", label: "— choose —" },
    { value: "3", label: "Three units" },
    { value: "No value", label: "No value" },
    { value: "x", label: "Off", disabled: true },
  ]);
});

test("an optgroup is a heading over its options; fragments and maps are walked", () => {
  const rows = optionsFromChildren([
    h(Fragment, { key: "f" }, ["a", "b"].map((v) => h("option", { key: v, value: v }, v.toUpperCase()))),
    h("optgroup", { key: "g", label: "Later", disabled: true }, h("option", { value: "c" }, "C")),
  ]);
  assert.deepEqual(rows, [
    { value: "a", label: "A" },
    { value: "b", label: "B" },
    { heading: "Later" },
    { value: "c", label: "C", disabled: true },
  ]);
});

test("the shown row: the match by string, else the first that isn't disabled", () => {
  const rows = [{ heading: "H" }, { value: "a", label: "A", disabled: true }, { value: "1", label: "One" }, { value: "2", label: "Two" }];
  assert.equal(nativeSelected(rows, 2).label, "Two");
  assert.equal(nativeSelected(rows, "a").label, "A");
  assert.equal(nativeSelected(rows, "nope").label, "One");
  assert.equal(nativeSelected(rows, undefined).label, "One");
  assert.equal(nativeSelected([], "x"), null);
});

test("text of nested labels, and long lists get the search box", () => {
  assert.equal(textOf(["P-", 101, h("b", null, " pump")]), "P-101 pump");
  assert.equal(longList(Array.from({ length: 15 }, (_, i) => ({ value: String(i) }))), false);
  assert.equal(longList(Array.from({ length: 16 }, (_, i) => ({ value: String(i) }))), true);
});

test("saved things that would read the same say when each was saved, and no others do", () => {
  const seal = (value, savedAt, hint = "Weibull · hours") => ({ value, label: "Seal life", hint, savedAt });
  const rows = tellApart([
    { value: "", label: "— choose —" },
    { heading: "Models", _header: true },
    seal("a", "2026-12-01T10:14:00"), seal("b", "2026-12-03T08:00:00"),
    seal("c", "2026-12-03T09:30:00", "Lognormal · hours"),
  ]);
  assert.equal(rows[0].hint, undefined);
  assert.equal(rows[2].hint, "Weibull · hours · saved 1 Dec 2026");
  assert.equal(rows[3].hint, "Weibull · hours · saved 3 Dec 2026");
  assert.equal(rows[4].hint, "Lognormal · hours");
  // The same day: the time too. No hint of its own: the date alone.
  const same = tellApart([seal("a", "2026-12-03T08:00:00", undefined), seal("b", "2026-12-03T09:30:00", undefined)]);
  assert.match(same[0].hint, /^Weibull · hours · saved 3 Dec 2026, \d\d:\d\d$/);
  assert.notEqual(same[0].hint, same[1].hint);
  // A list that doesn't say when (or a save with no date) is left as it was.
  const bare = [{ value: "a", label: "X" }, { value: "b", label: "X" }];
  assert.deepEqual(tellApart(bare), bare);
});

test("an open list stays on the screen", () => {
  assert.equal(menuLeft(100, 300, 1440), 100);
  assert.equal(menuLeft(1300, 330, 1440), 1094); // the workspace list, at the right end of the bar
  assert.equal(menuLeft(200, 390, 400), 16); // wider than a phone: from its left edge
});
