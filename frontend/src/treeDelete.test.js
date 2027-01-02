import test from "node:test";
import assert from "node:assert/strict";
import {
  DELETE_KIND, deleteButton, deleteLines, deleteTitle, deletedText, isDeleteKey, isUndoKey, undoneText,
} from "./treeDelete.js";

const propulsion = {
  kind: "position", name: "Propulsion", positions: 13, positions_inside: 12, locations: 0, locations_inside: 0,
  items_unfitted: 4, positions_on_unfitted_items: 0, items_placed: 0, stock_lines: 0, tasks: 9, work_packages: 0,
  open_work_orders: 3, functions: 2, failure_modes: 5,
};

test("a position's dialog counts what goes, in plain words", () => {
  assert.equal(deleteTitle(propulsion), "Delete “Propulsion” and everything inside it?");
  assert.deepEqual(deleteLines(propulsion), [
    "12 positions inside it",
    "4 fitted items kept, unfitted: they stay on the Assets list",
    "9 scheduled tasks: no longer scheduled",
    "3 open work orders: cancelled",
    "2 functions and 5 failure modes (its RCM)",
  ]);
  assert.equal(deleteButton(propulsion), "Delete 13 positions");
  assert.equal(deletedText(propulsion), "Deleted Propulsion and 12 positions inside it.");
});

test("the dialog names the fitted items a delete retires", () => {
  const motor = { kind: "position", name: "Mill motor", positions: 3, positions_inside: 2, items_retired: 2,
    retired_items: [{ id: "a", name: "Pump P-101-A" }, { id: "b", name: "Motor M-7" }], items_unfitted: 1,
    positions_on_unfitted_items: 1 };
  assert.deepEqual(deleteLines(motor), [
    "2 positions inside it",
    "Also retires 2 fitted items: Pump P-101-A, Motor M-7",
    "1 fitted item kept, unfitted: it stays on the Assets list (with the 1 position on it)",
  ]);
  const many = { kind: "position", name: "Line", positions: 1, items_retired: 5,
    retired_items: ["A", "B", "C", "D", "E"].map((name) => ({ id: name, name })) };
  assert.deepEqual(deleteLines(many), ["Also retires 5 fitted items: A, B, C and 2 more"]);
});

test("a location delete that retires an item kept there says items, not fitted items", () => {
  const depot = { kind: "location", name: "Depot", locations: 1, positions: 1, items_retired: 2, assemblies_retired: 1,
    retired_items: [{ id: "a", name: "Engine SN3" }, { id: "b", name: "Truck 7" }] };
  assert.deepEqual(deleteLines(depot), ["1 position there, with everything inside them", "Also retires 2 items: Engine SN3, Truck 7"]);
});

test("a leaf says just itself", () => {
  const leaf = { kind: "position", name: "Bearing", positions: 1, positions_inside: 0 };
  assert.equal(deleteTitle(leaf), "Delete “Bearing”?");
  assert.deepEqual(deleteLines(leaf), []);
  assert.equal(deleteButton(leaf), "Delete the position");
  assert.equal(deletedText(leaf), "Deleted Bearing.");
});

test("a location counts the places inside and the positions there", () => {
  const site = { kind: "location", name: "Site", locations: 3, locations_inside: 2, positions: 4, items_placed: 1,
    stock_lines: 2, items_unfitted: 1, positions_on_unfitted_items: 2 };
  assert.equal(deleteTitle(site), "Delete “Site” and everything inside it?");
  assert.deepEqual(deleteLines(site), [
    "2 locations inside it",
    "4 positions there, with everything inside them",
    "1 fitted item kept, unfitted: it stays on the Assets list (with the 2 positions on it)",
    "1 item stored there kept, with no place now: it stays on the Assets list",
    "Stock recorded there: kept",
  ]);
  assert.equal(deleteButton(site), "Delete 3 locations and 4 positions");
  assert.equal(deletedText(site), "Deleted Site, 2 locations and 4 positions in it.");
  assert.equal(deleteButton({ kind: "location", locations: 1, positions: 0 }), "Delete the location");
});

test("items are never deleted: there's no item kind", () => {
  assert.deepEqual(Object.values(DELETE_KIND), ["position", "location"]);
});

test("undo says what came back and what didn't", () => {
  assert.equal(undoneText({ name: "Propulsion", skipped: [] }), "Undone: Propulsion and everything inside it are back.");
  assert.match(undoneText({ name: "P", skipped: ["M1 wasn't refitted."] }), /back\. M1 wasn't refitted\.$/);
});

test("Delete and Backspace open it, not while typing or with a modifier", () => {
  const row = { closest: () => null };
  const input = { closest: () => ({}) };
  assert.equal(isDeleteKey({ key: "Delete", target: row }), true);
  assert.equal(isDeleteKey({ key: "Backspace", target: row }), true);
  assert.equal(isDeleteKey({ key: "Backspace", target: input }), false);
  assert.equal(isDeleteKey({ key: "Backspace", metaKey: true, target: row }), false);
  assert.equal(isDeleteKey({ key: "x", target: row }), false);
  assert.equal(isUndoKey({ key: "z", ctrlKey: true, target: row }), true);
  assert.equal(isUndoKey({ key: "Z", metaKey: true, target: row }), true);
  assert.equal(isUndoKey({ key: "z", metaKey: true, shiftKey: true, target: row }), false);
  assert.equal(isUndoKey({ key: "z", ctrlKey: true, target: input }), false);
});

test("a product's design location: the positions placed there stay, with no place", () => {
  const arm = {
    kind: "location", name: "Forward left arm", positions: 0, positions_inside: 0, locations: 2, locations_inside: 1,
    items_unfitted: 0, positions_on_unfitted_items: 0, items_placed: 0, stock_lines: 0, tasks: 0, work_packages: 0,
    open_work_orders: 0, functions: 0, failure_modes: 0, positions_unplaced: 3,
  };
  assert.deepEqual(deleteLines(arm), ["1 location inside it", "3 positions placed there kept, with no place in the layout"]);
  assert.equal(deleteButton(arm), "Delete 2 locations");
});

test("rbdsNote: the RBDs that keep blocks for what's deleted, by name", async () => {
  const { rbdsNote } = await import("./treeDelete.js");
  assert.equal(rbdsNote([]), "");
  assert.equal(rbdsNote(undefined), "");
  assert.equal(rbdsNote([{ name: "Station", blocks: 2 }]),
    "Used in 1 RBD: “Station”. It keeps the blocks for it: rebuild or edit the diagram to take them out.");
  assert.match(rbdsNote([{ name: "A" }, { name: "B" }, { name: "C" }, { name: "D" }]), /^Used in 4 RBDs: “A”, “B”, “C” and 1 more\. They keep/);
});

test("a product's missions are named in the delete, with their RBDs (SYS-RED-01)", () => {
  const skid = { kind: "position", name: "CB-2", positions: 5, positions_inside: 4,
    missions: [{ id: "r1", name: "2000 h mission" }] };
  assert.deepEqual(deleteLines(skid), ["4 positions inside it", "1 mission with its RBD: “2000 h mission”"]);
});
