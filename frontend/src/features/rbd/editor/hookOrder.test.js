import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The top component calls the editor's hooks in the order their effects must run: a diagram just
// loaded is rebased (useDiagramHistory) before it is checked, saved or opened again, and a save
// waiting is set up before the route's diagram is loaded. A hook moved up or down this list
// changes that order, so a new hook is added here where it is called.
const ORDER = [
  "useCanvasView", "useDiagramState", "useUnits", "useFoldedUnits", "useBlockOps", "useBlockDialogs", "useTreePlan", "useDiagramHistory",
  "useValidation", "useConnectBlocks", "useExport", "useSaving", "useOpenDiagram", "useCanvasMenu", "useEditorKeys",
  "useAddBlock", "useCcfGroups",
];

test("the RBD editor calls its hooks in the order their effects run", () => {
  const src = readFileSync(new URL("./RbdEditor.jsx", import.meta.url), "utf8");
  const body = src.slice(src.indexOf("function Builder("));
  const called = [...body.matchAll(/\b(use[A-Z]\w+)\(\{/g)].map((m) => m[1]);
  assert.deepEqual(called, ORDER);
});

test("components/RbdEditor.jsx is the editor's import path, and holds no code", () => {
  const src = readFileSync(new URL("../../../components/RbdEditor.jsx", import.meta.url), "utf8");
  assert.match(src, /export \{ default, CCF_TIP, SAMPLE_SUFFIX \} from "\.\.\/features\/rbd\/editor\/RbdEditor\.jsx";/);
  assert.ok(src.split("\n").length < 10);
});
