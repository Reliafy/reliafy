import { test } from "node:test";
import assert from "node:assert/strict";
import { pastFitments } from "./fittedHistory.js";

test("a replacement shows the part that came out, newest first", () => {
  const fitments = [
    { id: "now", from: "2026-03-02", to: null, item: { name: "Latch B" } },
    { id: "a", from: "2025-06-02", to: "2026-03-02", end_reason: "planned", item: { id: "i1", name: "Latch A", serial: "0031-BL" } },
    { id: "b", from: "2024-01-01", to: "2025-06-02", end_reason: "failure", failure_mode: "Spring broken", item: { name: "Latch 0" } },
  ];
  const { rows, more } = pastFitments(fitments, 1);
  assert.equal(more, 1);
  assert.deepEqual(rows[0], { id: "a", item: "Latch A", item_id: "i1", serial: "0031-BL", from: "2025-06-02",
    from_precision: undefined, to: "2026-03-02", to_precision: undefined, ended: "taken out working" });
  assert.equal(pastFitments(fitments).rows[1].ended, "failed: Spring broken");
  assert.deepEqual(pastFitments(null), { rows: [], more: 0 });
});

test("a failure mode as the API sends it ({id, text}) reads as its words, never [object Object]", () => {
  const fitments = [{ id: "b", from: "2024-01-01", to: "2025-06-02", end_reason: "failure",
    failure_mode: { id: "fm1", text: "Bearing seizes" }, item: { name: "Bearing 3" } }];
  assert.equal(pastFitments(fitments).rows[0].ended, "failed: Bearing seizes");
  assert.equal(pastFitments([{ ...fitments[0], failure_mode: { id: "fm1", text: "" } }]).rows[0].ended, "failed");
});
