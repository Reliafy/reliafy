import { test } from "node:test";
import assert from "node:assert/strict";
import { rowOpen } from "./rowLinks.js";

test("a row click navigates; ctrl/cmd or middle click opens a new tab", () => {
  const went = [];
  const opened = [];
  globalThis.window = { open: (...a) => opened.push(a), getSelection: () => "" };
  const click = rowOpen((to) => went.push(to), "/systems/b/x");
  click({});
  assert.deepEqual(went, ["/systems/b/x"]);
  click({ metaKey: true });
  click({ ctrlKey: true });
  click({ button: 1 });
  assert.equal(went.length, 1);
  assert.equal(opened.length, 3);
  assert.equal(opened[0][0], "/systems/b/x");
  assert.equal(opened[0][1], "_blank");
});

test("a row click while selecting text doesn't open it", () => {
  const went = [];
  globalThis.window = { open: () => {}, getSelection: () => "Bearing life" };
  rowOpen((to) => went.push(to), "/models/m/1")({});
  assert.deepEqual(went, []);
  delete globalThis.window;
});

test("rowOpenProps: a double-click or Enter on the row opens it; not on a control inside", async () => {
  const { rowOpenProps } = await import("./rowLinks.js");
  assert.deepEqual(rowOpenProps(null), {});
  let n = 0;
  const p = rowOpenProps(() => { n += 1; });
  assert.equal(p.tabIndex, 0);
  const row = { closest: () => null };
  p.onDoubleClick({ target: row });
  assert.equal(n, 1);
  p.onDoubleClick({ target: { closest: () => ({}) } });
  assert.equal(n, 1, "a double-click on a button in the row is the button's");
  let prevented = false;
  p.onKeyDown({ key: "Enter", target: row, currentTarget: row, preventDefault: () => { prevented = true; } });
  assert.equal(n, 2);
  assert.ok(prevented);
  p.onKeyDown({ key: "Enter", target: {}, currentTarget: row, preventDefault() {} });
  p.onKeyDown({ key: "a", target: row, currentTarget: row, preventDefault() {} });
  assert.equal(n, 2, "Enter on a control inside, or another key, doesn't open the row");
});

test("rowMenuItems: Open, the row's actions, then the one destructive item after a line", async () => {
  const { rowMenuItems } = await import("./rowLinks.js");
  const f = () => {};
  const ids = (xs) => xs.map((x) => (x.separator ? "—" : x.id));
  assert.deepEqual(ids(rowMenuItems({ open: f, actions: [{ id: "edit" }, false], onDelete: f })), ["open", "edit", "—", "delete"]);
  assert.deepEqual(ids(rowMenuItems({ onDelete: f })), ["delete"], "a delete alone has no line above it");
  assert.deepEqual(rowMenuItems({}), []);
  const [del] = rowMenuItems({ onDelete: f, deleteLabel: "Revoke…", deleteReason: "Saving…" });
  assert.equal(del.label, "Revoke…");
  assert.ok(del.danger && del.disabled);
  assert.equal(del.reason, "Saving…");
  assert.equal(rowMenuItems({ onDelete: f })[0].label, "Delete…");
});
