import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { layoutClass, GAPS } from "./layoutClass.js";

test("the defaults say nothing extra", () => {
  assert.equal(layoutClass("stack"), "stack");
  assert.equal(layoutClass("cluster", { align: "center", gap: 2 }), "cluster");
  assert.equal(layoutClass("stack", { align: "stretch" }), "stack");
});

test("modifiers map to the utility classes", () => {
  assert.equal(layoutClass("cluster", { gap: 1.5, align: "baseline", wrap: false }), "cluster flex-nowrap items-baseline gap-1-5");
  assert.equal(layoutClass("actions", { justify: "end", className: "x" }), "actions justify-end x");
  assert.equal(layoutClass("stack", { gap: 3, align: "start", inline: true }), "stack inline-flex items-start gap-3");
});

test("off-scale values are refused", () => {
  assert.throws(() => layoutClass("stack", { gap: 7 }), /space step/);
  assert.throws(() => layoutClass("cluster", { align: "top" }), /align/);
});

test("every class it writes exists in utilities.css", () => {
  const css = readFileSync(new URL("../../utilities.css", import.meta.url), "utf8");
  const names = ["stack", "cluster", "actions", "inline-flex", "flex-nowrap", "items-start", "items-center", "items-end", "items-baseline", "items-stretch", "justify-end", "justify-between", "justify-center", ...GAPS.map((g) => `gap-${String(g).replace(".", "-")}`)];
  for (const n of names) assert.match(css, new RegExp(`^\\.${n} \\{`, "m"), n);
});
