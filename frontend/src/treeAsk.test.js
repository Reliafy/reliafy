import { test } from "node:test";
import assert from "node:assert/strict";
import { askBody, askChoices, askText, treeAsk } from "./treeAsk.js";

const rows = {
  drone: { id: "drone", name: "Drone" },
  c: { id: "c", name: "Controller", parent: "drone" },
  c2: { id: "c2", name: "Controller 2", parent: "drone" },
  f: { id: "f", name: "Frame", parent: "drone" },
  p: { id: "p", name: "Pump A", parent: "drone", redundancy: { id: "g" } },
  p2: { id: "p2", name: "Pump B", parent: "drone" },
};
const rowOf = (k) => rows[k] || null;
const siblingsOf = (r) => Object.values(rows).filter((x) => x.parent === r.parent);

test("a new position next to a look-alike is asked about; one in a set, dismissed or alone isn't", () => {
  assert.deepEqual(treeAsk(["c2"], new Set(), rowOf, siblingsOf), { key: "c2", others: [rows.c] });
  assert.equal(treeAsk(["c2"], new Set(["c2"]), rowOf, siblingsOf), null);
  assert.equal(treeAsk(["f"], new Set(), rowOf, siblingsOf), null);
  assert.equal(treeAsk(["p2"], new Set(), rowOf, siblingsOf), null); // its look-alike is in a set already
  // The newest first.
  assert.equal(treeAsk(["c2", "f"], new Set(), rowOf, siblingsOf).key, "c2");
});

test("the words and the set an answer saves", () => {
  assert.equal(askText([{ name: "Controller" }]), "Backs up Controller?");
  assert.equal(askText([{ name: "Motor 1" }, { name: "Motor 2" }, { name: "Motor 3" }]), "Backs up Motor 1 and 2 more?");
  assert.deepEqual(askChoices(2).map((c) => c.label), ["Either will do", "Standby", "No, both needed"]);
  assert.deepEqual(askChoices(3).map((c) => c.label), ["Any one will do", "Standby", "No, all needed"]);
  assert.deepEqual(askBody("any", ["c2", "c"]), { name: "", member_ids: ["c2", "c"], k: 1, mode: "active", standby: "cold" });
  assert.deepEqual(askBody("standby", ["c2", "c"]).mode, "standby");
  assert.deepEqual(askBody("all", ["c2", "c"]).k, 2);
});
