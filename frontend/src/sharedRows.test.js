import { test } from "node:test";
import assert from "node:assert/strict";
import { figuresDateText, shareExpiryText, sharedRowsHeading } from "./sharedRows.js";

test("a shared dataset with every row says how many, else how many of how many", () => {
  assert.equal(sharedRowsHeading(20, 20), "20 rows");
  assert.equal(sharedRowsHeading(1, 1), "1 row");
  assert.equal(sharedRowsHeading(8, null), "8 rows");
  assert.equal(sharedRowsHeading(1000, 2500), "First 1,000 of 2,500 rows shown");
  assert.equal(sharedRowsHeading(30, 30, "readings"), "30 readings");
});

test("a share page says when its link expires (CMA-J07)", () => {
  assert.equal(shareExpiryText("2026-12-13T09:30:00+00:00"), "Link expires on 13 Dec 2026");
  assert.equal(shareExpiryText(null), null);
});

test("a shared model's page says when its figures last changed, or when it was saved", () => {
  const model = { created_at: "2026-11-03T09:00:00+00:00", updated_at: "2026-12-20T09:00:00+00:00" };
  for (const kind of ["models", "recurrent_models", "degradation_models"]) {
    assert.equal(figuresDateText(kind, { ...model, figures_changed_at: "2026-12-22T09:00:00+00:00" }), "Figures last changed 22 Dec 2026");
    // Saved before that date was kept: the day it was saved, called that, never the last edit (a rename moves it).
    assert.equal(figuresDateText(kind, { ...model, figures_changed_at: null }), "Saved 3 Nov 2026");
  }
  assert.equal(figuresDateText("datasets", { ...model, figures_changed_at: "2026-12-22T09:00:00+00:00" }), null);
  assert.equal(figuresDateText("models", null), null);
  assert.match(figuresDateText("rbds", { edited_at: "2026-12-22T09:00:00+00:00" }), /^Last edited 22 Dec 2026, \d\d:\d\d$/);
  assert.equal(figuresDateText("rbds", {}), null);
});
