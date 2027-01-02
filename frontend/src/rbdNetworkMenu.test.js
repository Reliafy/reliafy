import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// A network's + Add block menu offers what its calculation takes. A junction is a point
// where lines meet (the network analysis joins every line wired to it); a voting node is refused there, so
// it isn't offered, and the guide says the same.
const ROOT = new URL(".", import.meta.url).pathname;
// The editor's + Add block menu and its right-click menus (features/rbd/editor/).
const toolbar = readFileSync(`${ROOT}features/rbd/editor/AddBlockMenu.jsx`, "utf8");
const menus = readFileSync(`${ROOT}features/rbd/editor/useCanvasMenu.js`, "utf8");
const guide = readFileSync(`${ROOT}content/guides/network-reliability.md`, "utf8");

test("the toolbar's Voting node is hidden in a network; Junction stays", () => {
  const vote = toolbar.indexOf('"Voting node (MooN)…"');
  const guard = toolbar.lastIndexOf("{!network && <button", vote);
  assert.ok(vote > 0 && guard > 0 && vote - guard < 800, "the Voting node button sits inside {!network && …}");
  const junction = toolbar.indexOf('`Junction joining the ${gathering.length} selected` : "Junction"');
  assert.ok(junction > 0 && toolbar.lastIndexOf("{!network &&", junction) < toolbar.lastIndexOf("placeNew(makeKNode(1", junction),
    "Junction isn't behind a network guard");
});

test("the right-click menu offers a junction but no vote in a network", () => {
  const start = menus.indexOf('id: "add-junction"');
  const guard = menus.indexOf("...(network ? [] : [", menus.indexOf('id: "add-component"'));
  assert.ok(start > 0 && guard > start, "add-junction comes before the network-only block");
  assert.ok(menus.indexOf('id: "add-vote"') > guard, "add-vote is inside the network-only block");
});

test("the network guide says junctions are offered and voting nodes aren't", () => {
  assert.match(guide, /add a\s+\*\*Junction\*\* from \*\*\+ Add block\*\*/);
  assert.match(guide, /\*\*Voting node\*\* isn't\s+offered in a network/);
  assert.doesNotMatch(guide, /Junctions and\s+voting nodes aren't offered/);
});
