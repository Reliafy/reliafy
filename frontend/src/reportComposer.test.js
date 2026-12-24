// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MAX_SECTIONS, addSection, applyDraft, duplicateNames, isDuplicate, moveSection, pickerGroups, pickerKinds,
  pickerRows, readAtHint, removeSection, renameItem, reportBody, setAt, setNote,
} from "./reportComposer.js";
import { parseAdd, reportHref } from "./reportComposer.js";
import { boundsOf, diagramFit, printZoom } from "./printFit.js";

const item = (id, extra = {}) => ({ collection: "models", artifact_id: id, name: `M${id}`, kind: "Non-repairable model", ...extra });

test("an item is added once, and not past the limit", () => {
  let s = addSection([], item("a"));
  s = addSection(s, item("a"));
  assert.deepEqual(s.map((x) => x.artifact_id), ["a"]);
  assert.equal(s[0].note, "");
  const full = Array.from({ length: MAX_SECTIONS }, (_, i) => item(String(i)));
  assert.equal(addSection(full, item("x")), full);
});

test("sections move, stop at the ends, and are removed", () => {
  const s = [item("a"), item("b"), item("c")];
  assert.deepEqual(moveSection(s, 0, 1).map((x) => x.artifact_id), ["b", "a", "c"]);
  assert.equal(moveSection(s, 0, -1), s);
  assert.equal(moveSection(s, 2, 1), s);
  assert.deepEqual(removeSection(s, 1).map((x) => x.artifact_id), ["a", "c"]);
  assert.equal(setNote(s, 1, "hi")[1].note, "hi");
});

test("a draft fills the introduction and notes, keeping a note it skips", () => {
  const s = [item("a", { note: "mine" }), item("b", { note: "keep" })];
  const out = applyDraft("old", s, { introduction: " New intro. ", notes: ["Drafted.", ""] });
  assert.equal(out.introduction, "New intro.");
  assert.deepEqual(out.sections.map((x) => x.note), ["Drafted.", "keep"]);
  assert.equal(applyDraft("old", s, { introduction: "", notes: [] }).introduction, "old");
});

test("the API body carries only what the server takes", () => {
  const body = reportBody({ title: " T ", author: " A ", introduction: "I", sections: [item("a", { note: "n" })] });
  assert.deepEqual(body, { title: "T", author: "A", introduction: "I",
    sections: [{ collection: "models", artifact_id: "a", note: "n" }] });
});

test("a section's own time goes with it, and an empty one is left to the diagram", () => {
  const s = setAt([item("a"), item("b")], 1, "2000");
  assert.equal(s[0].at, undefined);
  assert.equal(reportBody({ sections: s }).sections[1].at, 2000);
  assert.equal("at" in reportBody({ sections: setAt(s, 1, "") }).sections[1], false);
  assert.match(readAtHint({ unit: "Hours", t: 28430 }, "hours"), /28,430 hours/);
  assert.match(readAtHint({ unit: "Years", t: null, network: true }, "years"), /about 90% likely to be connected/);
  assert.match(readAtHint({ unit: "Years", t: 1, network: true }, "years"), /Blank: 1 year, /);
  assert.match(readAtHint({ unit: "Hours", t: null }, "hours"), /hasn't been calculated at a time yet, so type the one your reader needs/);
});

test("the picker groups own items by kind, then samples, without chosen items", () => {
  const items = [item("a"), item("s", { is_sample: true }), { ...item("r"), collection: "rbds", kind: "Block diagram" }];
  const groups = pickerGroups(items, [item("a")]);
  assert.deepEqual(groups.map(([label, list]) => [label, list.map((x) => x.artifact_id)]),
    [["Block diagram", ["r"]], ["Samples", ["s"]]]);
});

test("print zoom shrinks a drawing to its room and never enlarges it", () => {
  assert.equal(printZoom(1000, 640), 0.64);
  assert.equal(printZoom(500, 640), 1);
  assert.equal(printZoom(0, 640), 1);
  assert.equal(printZoom(1000, 0), 1);
  assert.ok(printZoom(683, 655) * 683 <= 655);
});

test("a printed diagram takes a landscape page only when its text would be small and gain by it", () => {
  const column = { width: 700, height: 760 };
  const landscape = { width: 960, height: 500 };
  const at = (width, height = 300, room = landscape) => diagramFit({ width, height }, column, room, 18);
  // A few blocks: upright, and not blown up past an easy size.
  assert.deepEqual(at(500), { scale: 0.75, wide: false });
  assert.equal(at(1000).wide, false); // 8.9 pt as it is
  const eight = at(1700);
  assert.equal(eight.wide, true);
  assert.ok(eight.scale * (1700 + 56) <= 960); // all of it, its margins too
  // Tall as well as wide: turning the page would gain nothing.
  assert.equal(at(1700, 1400).wide, false);
  // A browser that can't turn one page alone keeps it upright, whole.
  const upright = at(1700, 300, null);
  assert.equal(upright.wide, false);
  assert.ok(upright.scale * (1700 + 56) <= 700);
});

test("a diagram's bounds hold every block, wherever the screen has panned to", () => {
  assert.deepEqual(boundsOf([{ left: -40, right: 100, top: 200, bottom: 240 }, { left: 60, right: 300, top: 210, bottom: 290 }]),
    { left: -40, top: 200, width: 340, height: 90 });
  assert.equal(boundsOf([]), null);
});

test("the picker finds items by words in their name or kind, of one kind, own first", () => {
  const items = [
    item("a", { name: "Weibull — pasted values" }),
    item("b", { name: "Weibull — pasted values" }),
    item("c", { name: "Bellbird Creek seals", collection: "fleets", kind: "Fleet forecast" }),
    item("s", { name: "Bearings (sample)", is_sample: true }),
    item("t", { name: "Quadcopter UAV (sample)", collection: "fault_trees", kind: "Fault tree", is_sample: true }),
  ];
  assert.deepEqual(pickerKinds(items), ["Non-repairable model", "Fleet forecast", "Fault tree"]);
  const ids = (rows) => rows.map((r) => r.artifact_id);
  assert.deepEqual(ids(pickerRows(items, [])), ["a", "b", "c", "s", "t"]);
  assert.deepEqual(ids(pickerRows(items, [], { query: "weibull PASTED" })), ["a", "b"]);
  assert.deepEqual(ids(pickerRows(items, [], { query: "fault" })), ["t"]); // by kind too
  assert.deepEqual(ids(pickerRows(items, [], { kind: "Non-repairable model" })), ["a", "b", "s"]);
  // Already in the report: not offered again.
  assert.deepEqual(ids(pickerRows(items, [items[0]], { query: "weibull" })), ["b"]);
  // Two items with one name are flagged, so their dates are shown.
  const dupes = duplicateNames(items);
  assert.equal(isDuplicate(dupes, items[0]), true);
  assert.equal(isDuplicate(dupes, items[2]), false);
  // A rename shows wherever the item is listed.
  assert.equal(renameItem(items, items[1], "Pump seals, site A")[1].name, "Pump seals, site A");
  assert.equal(renameItem(items, items[1], "x")[0].name, "Weibull — pasted values");
});

test("a report's address: view, edit, or a new one with an item in it", () => {
  assert.equal(reportHref({ open: "r1" }), "/reports?open=r1");
  assert.equal(reportHref({ open: "r1", edit: true }), "/reports?open=r1&edit=1");
  assert.equal(reportHref({ open: "r1", issue: "i1" }), "/reports?open=r1&issue=i1");
  assert.equal(reportHref({ add: { collection: "models", artifact_id: "m1" } }), "/reports?new=1&add=models%3Am1");
  assert.equal(reportHref(), "/reports?new=1");
});

test("an item to add is read only from a well-formed value", () => {
  assert.deepEqual(parseAdd("models:m1"), { collection: "models", artifact_id: "m1" });
  assert.equal(parseAdd("models"), null);
  assert.equal(parseAdd("<x>:y"), null);
  assert.equal(parseAdd(null), null);
});
