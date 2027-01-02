import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { boundText, escapeAction, panelMode, panelTools, sectionSummary, visibleFacts } from "./panel.js";

test("the mode: a phone is the sheet, expanded is wide, else beside", () => {
  assert.equal(panelMode({}), "side");
  assert.equal(panelMode({ expanded: true }), "wide");
  assert.equal(panelMode({ phone: true, expanded: true }), "sheet");
  assert.equal(panelMode({ inline: true, phone: true }), "inline");
});

test("the kind line's buttons: Expand or Back to table, ⋯, then × (‹ Back on a sheet)", () => {
  assert.deepEqual(panelTools({ mode: "side", canExpand: true, more: true, canClose: true }), ["expand", "more", "close"]);
  assert.deepEqual(panelTools({ mode: "wide", canExpand: true, canClose: true }), ["collapse", "close"]);
  // Never an Expand on a phone; the close is ‹ Back.
  assert.deepEqual(panelTools({ mode: "sheet", canExpand: true, canClose: true }), ["back"]);
  // Inline: no Expand and no ×.
  assert.deepEqual(panelTools({ mode: "inline", canExpand: true, more: true, canClose: true }), ["more"]);
  assert.deepEqual(panelTools({ mode: "side", canClose: true }), ["close"]);
});

test("Esc collapses a wide panel first, then closes; never from a field, a dialog or once handled", () => {
  const base = { key: "Escape", canCollapse: true, canClose: true };
  assert.equal(escapeAction({ ...base, mode: "wide" }), "collapse");
  assert.equal(escapeAction({ ...base, mode: "side" }), "close");
  assert.equal(escapeAction({ ...base, mode: "wide", canCollapse: false }), "close");
  assert.equal(escapeAction({ ...base, mode: "sheet" }), "close");
  assert.equal(escapeAction({ ...base, inField: true }), null);
  assert.equal(escapeAction({ ...base, inside: false }), null);
  assert.equal(escapeAction({ ...base, defaultPrevented: true }), null);
  assert.equal(escapeAction({ ...base, key: "Enter" }), null);
  assert.equal(escapeAction({ key: "Escape", mode: "side" }), null);
});

test("key facts: blanks and conditionals drop out", () => {
  const f = visibleFacts([{ label: "A", value: 1 }, null, false, { label: "B", value: "" }, { label: "C", value: 0 }, { label: "D", value: null }]);
  assert.deepEqual(f.map((x) => x.label), ["A", "C"]);
  assert.deepEqual(visibleFacts(undefined), []);
});

test("bounds read one way everywhere: two-sided, or a one-sided lower bound on life", () => {
  assert.equal(boundText({ lo: "7,150", hi: "9,870", unit: "h" }), "7,150–9,870 h · 90% two-sided");
  assert.equal(boundText({ lo: "1,640", unit: "h", side: "lower" }), "≥ 1,640 h · 90% one-sided");
  assert.equal(boundText({ hi: "4%", side: "upper", level: 95 }), "≤ 4% · 95% one-sided");
  assert.equal(boundText({ lo: "1.38", hi: "2.00", level: 0.8 }), "1.38–2.00 · 80% two-sided");
  assert.equal(boundText({}), "");
  // Written by format.js's formatBound since it came in: a level with a decimal keeps it, a
  // level that isn't one reads the app's 90%, and a stand-in for a missing end shows nothing.
  assert.equal(boundText({ lo: "1", hi: "2", level: 0.955 }), "1–2 · 95.5% two-sided");
  assert.equal(boundText({ lo: "1", hi: "2", level: Number.NaN }), "1–2 · 90% two-sided");
  assert.equal(boundText({ lo: "—", side: "lower" }), "");
  assert.equal(boundText({ lo: "1", unit: "hours", side: "lower" }), "≥ 1 hour · 90% one-sided");
});

test("a folded section says what's inside; open, it doesn't", () => {
  assert.equal(sectionSummary({ open: false, summary: "2 positions · 1 RBD" }), "2 positions · 1 RBD");
  assert.equal(sectionSummary({ open: true, summary: "2 positions · 1 RBD" }), null);
  assert.equal(sectionSummary({ open: false, summary: "" }), null);
});

// The Explorer's row panels and the model page's side column are drawn by the one Panel: no head
// copied by hand any more.
const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");
const MIGRATED = ["FmeaPanels.jsx", "MissionSide.jsx", "ModelTable.jsx", "TaskTreeTable.jsx", "RcmPositionPanel.jsx",
  "RcmWorksheet.jsx", "MeasurementTable.jsx", "MaintenanceTask.jsx", "../features/explorer/rcm.jsx"];

test("no hand-copied panel head left: each Explorer panel uses Panel", () => {
  for (const f of MIGRATED) {
    const src = read(f);
    assert.doesNotMatch(src, /rw-panel-(head|btns|kind|top|title|acts)\b/, f);
    assert.doesNotMatch(src, /className="ghost sm rw-x"/, f);
    assert.match(src, /from "((\.\.\/)+components|\.)\/Panel\.jsx"/, f);
  }
});

test("the model page's side column is a compact inline Panel with its facts as rows", () => {
  const src = read("LifeSummary.jsx");
  assert.match(src, /<Panel mode="inline" compact/);
  assert.doesNotMatch(src, /className="gofr/);
  assert.doesNotMatch(src, /life-card-head/);
});

test("every other model page card is a compact inline Panel, and ResultDetails is the shared Fold", () => {
  const CARDS = ["RecurrentAside.jsx", "ModelCharacteristics.jsx", "model/Diagnostics.jsx", "model/Effects.jsx",
    "model/DataTab.jsx", "model/ModelLayouts.jsx", "DegradationResultView.jsx", "DegradationInducedLife.jsx",
    "AltResultView.jsx", "alt/AltLifeStress.jsx", "alt/AltData.jsx", "WearProcessView.jsx", "CompetingRisksResult.jsx",
    "RecurrentData.jsx", "RecurrentProjection.jsx", "RecurrentOverhaul.jsx", "GoodnessOfFit.jsx",
    "RecurrentCharts.jsx", "JointResultView.jsx", "RegressionChecks.jsx"];
  for (const f of CARDS) {
    const src = read(f);
    assert.doesNotMatch(src, /className="gof-card/, f);
    assert.doesNotMatch(src, /className="gofr/, f);
    assert.match(src, /<Panel mode="inline" compact/, f);
  }
  const details = read("ui/ResultSummary.jsx");
  assert.doesNotMatch(details, /<details/);
  assert.match(details, /<Fold /);
});

test("the old card family (gof-card, gofh, gofr, gk, gv) is gone from every component and its CSS", async () => {
  const { readdirSync, statSync } = await import("node:fs");
  const { join } = await import("node:path");
  const root = new URL("..", import.meta.url).pathname;
  const files = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const p = join(dir, name);
      if (statSync(p).isDirectory()) walk(p);
      else if (/\.(jsx|js|css)$/.test(name) && !/\.test\.js$/.test(name)) files.push(p);
    }
  };
  walk(root);
  for (const f of files) {
    const src = readFileSync(f, "utf8");
    assert.doesNotMatch(src, /\bgof-card\b|\bgofh\b|\bgofr\b|\.gk\b|\.gv\b|\.gv-col\b|className="g[kv]"|className="gv-col"/, f);
  }
});
