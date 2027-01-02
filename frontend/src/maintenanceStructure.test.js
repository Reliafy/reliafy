import { test } from "node:test";
import assert from "node:assert/strict";
import { holdWay,
  bomFormatText, bomImportSummary, bomIsIndented, levelsIn, partsForest, positionsPlanSummary, qtyNumber, qtyText,
} from "./maintenanceStructure.js";

test("the BOM format the import detected, in words", () => {
  const indented = { format: { id: "outline", label: "Indented, by outline number (1, 1.1, 1.1.2)", column: "Level" } };
  assert.equal(bomFormatText(indented), "Indented, by outline number (1, 1.1, 1.1.2) (column “Level”).");
  assert.equal(bomIsIndented(indented), true);
  const flat = { format: { id: "list", label: "A list of parts", column: null } };
  assert.equal(bomFormatText(flat), "A list of parts.");
  assert.equal(bomIsIndented(flat), false);
  assert.equal(bomIsIndented({ format: { id: "parent" } }), false);
  assert.equal(bomFormatText({}), "");
  assert.equal(bomIsIndented(null), false);
});

test("a line's quantity reads without float noise", () => {
  assert.equal(qtyText(2), "× 2");
  assert.equal(qtyText(0.1 + 0.2), "× 0.3");
  assert.equal(qtyText(null), "");
  assert.equal(qtyNumber("1.50"), "1.5");
  assert.equal(qtyNumber("x"), "");
});

const parts = [
  { id: "sys", part_number: "SYS", name: "System", level: "System", used_in: 0, components: [{ id: "pu", qty: 2, ref: "P1, P2" }] },
  { id: "pu", part_number: "PU", name: "Pump unit", level: "Subsystem", used_in: 1,
    components: [{ id: "brg", qty: 2, ref: "" }, { id: "mtr", qty: 1, ref: "M1" }] },
  { id: "mtr", part_number: "MTR", name: "Motor", level: "LRU", used_in: 1, components: [{ id: "brg", qty: 2, ref: "" }] },
  { id: "brg", part_number: "BRG", name: "Bearing", level: "Component", used_in: 2, components: [] },
  { id: "pad", part_number: "PAD", name: "Brake pad", used_in: 0, components: [] },
];

test("the catalogue reads as structures, a shared part under each assembly", () => {
  const { roots, loose } = partsForest(parts);
  assert.deepEqual(roots.map((r) => r.part_number), ["SYS"]);
  assert.deepEqual(loose.map((p) => p.part_number), ["PAD"]);
  const pu = roots[0].children[0];
  assert.equal(pu.qty, 2);
  assert.equal(pu.ref, "P1, P2");
  assert.deepEqual(pu.children.map((c) => c.part_number), ["BRG", "MTR"]);
  assert.deepEqual(pu.children[1].children.map((c) => c.part_number), ["BRG"]);
  assert.equal(pu.children[1].children[0].key, "sys/pu/mtr/brg");
  // A loop in the data (never written, but never trusted) stops instead of running forever.
  const looped = partsForest([{ id: "a", part_number: "A", used_in: 0, components: [{ id: "b", qty: 1 }] },
    { id: "b", part_number: "B", used_in: 1, components: [{ id: "c", qty: 1 }] },
    { id: "c", part_number: "C", used_in: 1, components: [{ id: "b", qty: 1 }] }]);
  assert.deepEqual(looped.roots.map((r) => r.part_number), ["A"]);
  assert.deepEqual(looped.roots[0].children[0].children[0].children, []);
});

test("the levels found in a tree", () => {
  const tree = { id: "sys", level: "System", children: [{ id: "pu", level: "Subsystem", children: [
    { id: "brg", level: "Component", children: [] }, { id: "x", level: "Widget", children: [] }, { id: "y", level: "", children: [] }] }] };
  assert.deepEqual(levelsIn(tree, ["System", "Subsystem", "Assembly", "Component"]), ["System", "Subsystem", "Component", "Widget"]);
  assert.deepEqual(levelsIn(null), []);
});

test("a BOM import and positions from a structure, each in a sentence", () => {
  assert.equal(bomImportSummary({ dry_run: true, counts: { parts_created: 6, lines_added: 6 } }),
    "It would add 6 parts, add 6 structure lines.");
  assert.equal(bomImportSummary({ dry_run: false, counts: { unchanged: 6 } }), "Nothing changed; 6 lines already as the file says.");
  assert.equal(bomImportSummary({ dry_run: true, counts: { errors: 1 } }), "1 error: nothing would be imported.");
  assert.equal(bomImportSummary({ dry_run: false, counts: { lines_changed: 1, conflicts: 2, levels_added: 1 } }),
    "Changed 1 line, added 1 indenture level; 2 differences left as they are.");
  assert.equal(bomImportSummary(null), "");
  assert.equal(positionsPlanSummary({ dry_run: true, counts: { create: 5, reuse: 0, parts_list: 5, skipped: 0 } }),
    "It would make 5 positions, put the part on 5 parts lists.");
  assert.equal(positionsPlanSummary({ dry_run: false, counts: { create: 0, reuse: 5, parts_list: 0, skipped: 2 } }),
    "Made 0 positions, used 5 positions already there; 2 lines with part quantities (a consumable?) left off.");
});

test("a part with a lead time says where its stock to hold is worked out", () => {
  const used = (...ps) => ({ positions: ps.map((name) => ({ position: { id: name, name, path: ["Tractor 1"] } })) });
  assert.equal(holdWay({}, used("Tyre 1")), null); // nothing asked of its stock yet
  const none = holdWay({ lead_time_days: 30 }, used());
  assert.match(none.text, /on no position's parts list, and no item of it is fitted/);
  assert.equal(none.links[0].to, "/forecasts?new=1");
  // Listed at a position and fitted there: one link.
  assert.deepEqual(holdWay({ service_level: 0.95 }, used("Tyre 1", "Tyre 1")).links,
    [{ to: "/forecasts/spares?from=position%3ATyre%201", label: "Tractor 1 \u203a Tyre 1" }]);
  assert.equal(holdWay({ turnaround_days: 60 }, used("a", "b", "c", "d")).links.at(-1).label, "Size all 4 as a fleet");
});
