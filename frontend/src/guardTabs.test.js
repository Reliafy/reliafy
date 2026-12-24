import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

// Tab rows come from the shared Tabs (components/ui/Tabs.jsx) and switches
// between a few views from SegmentedControl: never a hand-rolled role="tab"
// or role="tablist" (docs/design-system/components/Tabs.md).
const ROOT = new URL(".", import.meta.url).pathname;
const ALLOWED = new Set([join(ROOT, "components/ui/Tabs.jsx")]);

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* files(p);
    else if (/\.jsx?$/.test(name) && !/\.test\.js$/.test(name)) yield p;
  }
}

test("no hand-rolled tab rows: use the shared Tabs or SegmentedControl", () => {
  const found = [];
  for (const p of files(ROOT)) {
    if (ALLOWED.has(p)) continue;
    readFileSync(p, "utf8").split("\n").forEach((line, i) => {
      if (/role[=:]\s*\{?\s*["'`]tab(list)?["'`]/.test(line)) found.push(`${p.slice(ROOT.length)}:${i + 1}`);
    });
  }
  assert.deepEqual(found, [], `Use components/ui/Tabs.jsx (or SegmentedControl) instead of role="tab":\n${found.join("\n")}`);
});

// No <Tabs> inside a tab panel (Tabs.md, "Where tabs go"): a tab row belongs to
// a page (under its PageHeader) or sits at the top of a panel (the Explorer's
// detail panel, a pane in its table area), and a few views inside a tab are a
// SegmentedControl. Every file that renders <Tabs> is listed here with where
// its row sits; a new one fails until it's checked against that rule and added.
const TAB_FRAMES = {
  "components/model/ModelFrame.jsx": "page: the model pages' tabs, under the header",
  "features/rbd/editor/RbdEditor.jsx": "page: the RBD's tabs, under the header (the top of the pane in the Explorer)",
  "views/SettingsPage.jsx": "page",
  "views/MaintenanceOrders.jsx": "page",
  "views/MaintenancePlans.jsx": "page",
  "views/MaintenanceCalendar.jsx": "page",
  "views/MaintenanceStores.jsx": "page",
  "views/MaintenancePlan.jsx": "page",
  "views/RcmStudyPage.jsx": "page",
  "views/StrategyTestPlanning.jsx": "page",
  "views/DatasetPage.jsx": "page: the dataset's parts, at the top of its main column",
  "components/ApiReference.jsx": "page: the API docs' example language",
  "features/explorer/summary.jsx": "panel: the Explorer's detail panel and table area",
  "components/TreeDetail.jsx": "panel: the Explorer's detail panel",
  "components/StrategyPane.jsx": "panel: a pane in the Explorer's table area, its own frame",
};

test("no <Tabs> inside a tab panel: only the listed pages and panels render a tab row", () => {
  const found = [];
  for (const p of files(ROOT)) {
    if (ALLOWED.has(p)) continue;
    const rel = p.slice(ROOT.length);
    if (/<Tabs\b/.test(readFileSync(p, "utf8")) && !TAB_FRAMES[rel]) found.push(rel);
  }
  assert.deepEqual(found, [],
    `A tab row goes on a page under its header or at the top of a panel, never inside a tab panel; views inside a tab are a SegmentedControl (Tabs.md). If this row is a page's or a panel's, add it to TAB_FRAMES with where it sits:\n${found.join("\n")}`);
  for (const rel of Object.keys(TAB_FRAMES)) {
    assert.ok(/<Tabs\b/.test(readFileSync(join(ROOT, rel), "utf8")), `${rel} no longer renders <Tabs>: take it off TAB_FRAMES`);
  }
});
