// Run with: node --test src/
// Whether an RBD has changes to save, as the Explorer's pane is told.
import { test } from "node:test";
import assert from "node:assert/strict";
import { autosaveActive, editedOf, lastEditedText, rbdDirty, rbdSaveSnapshot, rbdStepSnapshot, rbdSaveStatus } from "./rbdSaveState.js";
import { setWorkspaceTimeZone } from "./workspaceDate.js";

const io = [
  { id: "in", type: "input", position: { x: 0, y: 0 }, data: {} },
  { id: "out", type: "output", position: { x: 400, y: 0 }, data: {} },
];
const empty = { nodes: io, edges: [], unit: "", repairable: false };
const loaded = {
  nodes: [...io, { id: "p1", type: "component", position: { x: 200, y: 0 }, data: { label: "Pump A" } }],
  edges: [{ source: "in", target: "p1" }, { source: "p1", target: "out" }],
  unit: "Hours",
  repairable: false,
};

test("rbdDirty: the render after a diagram loads, before its snapshot is taken, is not a change", () => {
  // The bad input: the snapshot is still the empty canvas's, the graph the one just loaded.
  const stale = rbdSaveSnapshot(empty);
  assert.equal(rbdDirty({ graph: loaded, savedSnap: stale, rebasing: true }), false);
  // Once the snapshot is taken, the same diagram is unchanged, and an edit is a change.
  const snap = rbdSaveSnapshot(loaded);
  assert.equal(rbdDirty({ graph: loaded, savedSnap: snap }), false);
  const moved = { ...loaded, nodes: loaded.nodes.map((n) => (n.id === "p1" ? { ...n, position: { x: 260, y: 0 } } : n)) };
  assert.equal(rbdDirty({ graph: moved, savedSnap: snap }), true);
});

test("rbdDirty: untracked, or no snapshot yet, is never a change", () => {
  assert.equal(rbdDirty({ graph: loaded, savedSnap: null }), false);
  assert.equal(rbdDirty({ tracked: false, graph: loaded, savedSnap: rbdSaveSnapshot(empty) }), false);
});

test("Apply to diagram holds autosave: the saved diagram stays until the user saves", () => {
  const saved = { pref: true, savedId: "r1", readOnly: false, name: "Rev A" };
  assert.equal(autosaveActive(saved), true);
  // A design applied from the Design tab: no autosave over the saved diagram.
  assert.equal(autosaveActive({ ...saved, held: true }), false);
  // Off, unsaved, unnamed or read only: never on.
  assert.equal(autosaveActive({ ...saved, pref: false }), false);
  assert.equal(autosaveActive({ ...saved, savedId: null }), false);
  assert.equal(autosaveActive({ ...saved, name: "  " }), false);
  assert.equal(autosaveActive({ ...saved, readOnly: true }), false);
  // The status says it isn't saved, and how to keep it.
  const held = rbdSaveStatus({ savedId: "r1", readOnly: false, dirty: true, autosave: false, held: true });
  assert.equal(held.text, "Not saved");
  assert.match(held.title, /Save as new keeps it as a copy/);
  // Back to the saved diagram (Undo): plain "Saved".
  assert.equal(rbdSaveStatus({ savedId: "r1", readOnly: false, dirty: false, autosave: false, held: true }).text, "Saved");
});

test("the diagram says when it was last edited and by whom, as fleets and RCM do", () => {
  setWorkspaceTimeZone("Australia/Brisbane");
  try {
    assert.equal(lastEditedText("2026-12-10T23:30:00+00:00", "Sam"), "Last edited 11 Dec 2026, 09:30 by Sam");
    assert.equal(lastEditedText("2026-12-10T23:30:00+00:00"), "Last edited 11 Dec 2026, 09:30");
    assert.equal(lastEditedText(null, null), "");
  } finally {
    setWorkspaceTimeZone(null);
  }
});

test("a save that only kept the Design tab's prices isn't the diagram's last edit", () => {
  const row = { updated_at: "2026-12-10T10:00:00+00:00", updated_by: "Sam" };
  assert.deepEqual(editedOf(row), { at: row.updated_at, by: "Sam" });
  assert.deepEqual(editedOf({ ...row, edited_at: "2026-12-09T10:00:00+00:00", edited_by: "Ann" }),
    { at: "2026-12-09T10:00:00+00:00", by: "Ann" });
  assert.deepEqual(editedOf(null), { at: null, by: null });
});

test("the Design and Targets tabs' settings are saved, and no step for Undo", () => {
  const g = { nodes: [], edges: [], unit: "Hours" };
  const priced = { ...g, tab_settings: { design: { t: "500" } } };
  assert.notEqual(rbdSaveSnapshot(priced), rbdSaveSnapshot(g));
  assert.equal(rbdStepSnapshot(priced), rbdStepSnapshot(g));
});

test("in a workspace this person can only view, the diagram says so before anything is changed", () => {
  const viewOnly = "View only: editing this team needs a Pro plan.";
  for (const savedId of [null, "d1"]) {
    const s = rbdSaveStatus({ savedId, readOnly: !!savedId, dirty: false, viewOnly });
    assert.equal(s.text, "View only");
    assert.equal(s.action, "view"); // no Save to press
    assert.match(s.title, /needs a Pro plan\. You can try changes here; they aren't saved\./);
    assert.equal(rbdSaveStatus({ savedId, readOnly: !!savedId, dirty: true, viewOnly }).text, "View only: changes aren't saved");
  }
});
