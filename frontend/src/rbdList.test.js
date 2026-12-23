import { test } from "node:test";
import assert from "node:assert/strict";
import { blocksIn, nestRbds, rbdNames } from "./rbdList.js";

test("a sub-diagram and a mission's copy are listed under their diagram, not at the top", () => {
  const rows = [
    { id: "drone", name: "Drone RBD" },
    { id: "prop", name: "Propulsion", parent_id: "drone" },
    { id: "esc", name: "ESC pack", parent_id: "prop" },
    { id: "sortie", name: "Drone — Sortie", parent_id: "drone", mission: { name: "Sortie" } },
    { id: "pump", name: "Pump" },
  ];
  const out = nestRbds(rows);
  assert.deepEqual(out.map((r) => r.id), ["drone", "pump"]);
  assert.deepEqual(out[0].children.map((r) => [r.id, r.depth]), [["prop", 1], ["sortie", 1]]);
  assert.deepEqual(out[0].children[0].children.map((r) => [r.id, r.depth]), [["esc", 2]]);
  assert.deepEqual(rbdNames(out[0]), ["Drone RBD", "Propulsion", "ESC pack", "Drone — Sortie"]);
});

test("a parent not in the list, or a loop, leaves the rows at the top: none is lost", () => {
  const out = nestRbds([
    { id: "a", name: "A", parent_id: "gone" },
    { id: "b", name: "B", parent_id: "c" },
    { id: "c", name: "C", parent_id: "b" },
  ]);
  assert.deepEqual(out.map((r) => r.id).sort(), ["a", "b"]);
  const all = (r) => [r.id, ...r.children.flatMap(all)];
  assert.deepEqual(out.flatMap(all).sort(), ["a", "b", "c"]);
});

test("the sub-system picker filters by every word typed and sorts by name or last change", async () => {
  const { subsystemRows } = await import("./rbdList.js");
  const rows = [
    { id: "a", name: "Feed pumps", updated_at: "2026-11-01T00:00:00" },
    { id: "b", name: "air compressor", updated_at: "2026-11-20T00:00:00" },
    { id: "c", name: "Pump skid B", created_at: "2026-11-10T00:00:00" },
  ];
  assert.deepEqual(subsystemRows(rows).map((r) => r.id), ["b", "c", "a"]);
  assert.deepEqual(subsystemRows(rows, { sort: "name" }).map((r) => r.id), ["b", "a", "c"]);
  assert.deepEqual(subsystemRows(rows, { query: "pump" }).map((r) => r.id), ["c", "a"]);
  assert.deepEqual(subsystemRows(rows, { query: "skid pump" }).map((r) => r.id), ["c"]);
  assert.deepEqual(subsystemRows(rows, { exclude: "b" }).map((r) => r.id), ["c", "a"]);
});

test("the sub-system picker says each diagram's kind and greys out what a repairable one can't use (ANA-RBD-34)", async () => {
  const { subsystemRows, SUBSYSTEM_NOT_REPAIRABLE } = await import("./rbdList.js");
  const rows = [
    { id: "a", name: "Pump line", repairable: true, updated_at: "2026-11-02T00:00:00" },
    { id: "b", name: "Pump line (last year)", repairable: false, updated_at: "2026-11-01T00:00:00" },
  ];
  const inRepairable = subsystemRows(rows, { repairable: true });
  assert.deepEqual(inRepairable.map((r) => [r.kind, r.reason]), [
    ["Repairable", null], ["Non-repairable", SUBSYSTEM_NOT_REPAIRABLE]]);
  // In a non-repairable diagram either kind can be picked.
  assert.ok(subsystemRows(rows).every((r) => r.reason === null));
});

test("a diagram's blocks leave out Input, Output and its votes", () => {
  const graph = { nodes: ["input", "component", "standby", "knode", "output"].map((type, i) => ({ id: String(i), type })) };
  assert.equal(blocksIn(graph), 2);
  assert.equal(blocksIn(null), 0);
});
