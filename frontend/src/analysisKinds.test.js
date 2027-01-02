import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ANALYSIS_KINDS } from "./analysisKinds.js";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("every kind of analysis the server saves has a name, and a result on its own page and a shared one", () => {
  const kinds = read("../../backend/services/strategy_store.py").match(/^KINDS = \(([^)]*)\)/m)[1].match(/"([a-z_]+)"/g)
    .map((k) => k.slice(1, -1));
  assert.deepEqual([...kinds].sort(), Object.keys(ANALYSIS_KINDS).sort());
  for (const page of ["./views/StrategyAnalysisPage.jsx", "./views/PublicArtifact.jsx"]) {
    const source = read(page);
    for (const kind of kinds) assert.ok(source.includes(`kind === "${kind}"`), `${page} doesn't draw ${kind}`);
  }
});
