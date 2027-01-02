import test from "node:test";
import assert from "node:assert/strict";
import { filtersNow, isNarrowed, viewChoices, viewNamed, viewNow, viewPath } from "./orderViews.js";

const month = { value: 30, unit: "days" };
const at = (tab, search, horizon = month) => filtersNow(tab, new URLSearchParams(search), horizon);

test("a tab keeps only its own filters, and Due soon how far it looks", () => {
  assert.deepEqual(at("open", "location=l1&kind=task&q=%20seal%20%20kit&person=me&priority=urgent&days=9"),
    { location: "l1", kind: "task", q: "seal kit", person: "me", priority: "urgent" });
  assert.deepEqual(at("closed", "location=l1&kind=task&q=seal"), { q: "seal" });
  assert.deepEqual(at("due", "location=l1&weeks=6", { value: 6, unit: "weeks" }), { location: "l1", weeks: "6" });
  assert.deepEqual(at("due", ""), { days: "30" });
});

test("a tab as it opens is no view to save", () => {
  assert.equal(isNarrowed("open", {}, month), false);
  assert.equal(isNarrowed("due", { days: "30" }, month), false);
  assert.equal(isNarrowed("due", { weeks: "6" }, { value: 6, unit: "weeks" }), true);
  assert.equal(isNarrowed("closed", { q: "seal" }, month), true);
});

test("the view on show is the one with the same tab and filters, and its address brings it back", () => {
  const views = [{ id: "1", name: "Urgent", tab: "open", filters: { priority: "urgent" }, everyone: true },
    { id: "2", name: "Six weeks", tab: "due", filters: { weeks: "6" }, everyone: false }];
  assert.equal(viewNow(views, "open", { priority: "urgent" }).id, "1");
  assert.equal(viewNow(views, "closed", { priority: "urgent" }), null);
  assert.equal(viewNow(views, "open", { priority: "urgent", q: "x" }), null);
  assert.equal(viewPath(views[1]), "/maintenance/work-orders?tab=due&weeks=6");
  const back = new URLSearchParams(viewPath(views[0]).split("?")[1]);
  assert.equal(viewNow(views, "open", filtersNow("open", back, month)).id, "1");
});

test("two views of one name say whose they are, and a name takes the place of one with the same people", () => {
  const views = [{ id: "1", name: "Late", everyone: true }, { id: "2", name: "late", everyone: false }, { id: "3", name: "Mine", everyone: false }];
  assert.deepEqual(viewChoices(views).map((o) => o.label), ["Saved views", "Late (everyone's)", "late (mine)", "Mine"]);
  assert.equal(viewNamed(views, " LATE ", true).id, "1");
  assert.equal(viewNamed(views, "Mine", true), null);
});
