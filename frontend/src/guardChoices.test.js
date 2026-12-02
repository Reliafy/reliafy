import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

// A switch between a few views is SegmentedControl, a short saved value
// ChoiceChips, an on/off setting Switch, and a large choice with a line of
// explanation ChoiceTile (docs/design-system/consolidation.md, job 20). The
// hand-built groups and tile styles they replaced must not come back.
const ROOT = new URL(".", import.meta.url).pathname;

function* files(dir, re) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* files(p, re);
    else if (re.test(name) && !/\.test\.js$/.test(name)) yield p;
  }
}

const hits = (re, test) => {
  const found = [];
  for (const p of files(ROOT, re)) {
    readFileSync(p, "utf8").split("\n").forEach((line, i) => {
      if (test(line)) found.push(`${p.slice(ROOT.length)}:${i + 1}`);
    });
  }
  return found;
};

// The retired classes, in the components and the CSS alike.
const RETIRED = ["option-tile", "ds-choice", "ds-choose", "new-model-choose", "role-option", "redundancy-choice",
  "evidence-option", "evidence-name", "evidence-meta", "tm-seg-btn", "tp-arrange-btn", "tp-arrange-ico", "sg-seg", "lib-view"];

test("the old choice tiles and hand-built button groups are gone", () => {
  const re = new RegExp(`(^|[^\\w-])(${RETIRED.join("|")})(?![\\w-])`);
  const found = hits(/\.(jsx?|css)$/, (line) => re.test(line));
  assert.deepEqual(found, [], `Use ChoiceTile, ChoiceChips or SegmentedControl instead:\n${found.join("\n")}`);
});

// The segmented look (.seg / .seg-btn) comes from SegmentedControl. Left on
// purpose, each with why:
const SEG_ALLOWED = new Map([
  ["components/ui/SegmentedControl.jsx", "the component itself"],
  // Its levels are menu radios (role="menuitemradio") inside the tree's ⋯ menu,
  // moved by the menu's own arrow keys; they share the .seg look only.
  ["components/TreeControlsMenu.jsx", "levels inside a role=menu"],
]);

test("no hand-built segmented groups: use SegmentedControl", () => {
  const found = hits(/\.jsx?$/, (line) => /["'`]seg(-btn)?(["'`]|\s)/.test(line))
    .filter((f) => !SEG_ALLOWED.has(f.split(":")[0]));
  assert.deepEqual(found, [], `Use components/ui/SegmentedControl.jsx:\n${found.join("\n")}`);
});

// Radio buttons built by hand. Left on purpose, each with why:
const RADIO_ALLOWED = new Map([
  // A list picker whose rows carry a name, row count, tags, date and the reason a
  // dataset can't be used; it belongs with the list and table jobs, not the tiles.
  ["components/DatasetPicker.jsx", "rich list rows (the list job)"],
]);

test("no hand-built radio buttons outside the shared components", () => {
  const found = hits(/\.jsx?$/, (line) => /role[=:]\s*\{?\s*["'`]radio["'`]/.test(line))
    .filter((f) => !f.startsWith("components/ui/") && !RADIO_ALLOWED.has(f.split(":")[0]));
  assert.deepEqual(found, [], `Use ChoiceTile, ChoiceChips or SegmentedControl:\n${found.join("\n")}`);
});
