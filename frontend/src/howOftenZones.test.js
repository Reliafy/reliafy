// PLN-SCH-02: a plain date is a calendar day, never an instant. The task previews must give the same
// days in a browser east of UTC (Brisbane) and west of it (Los Angeles) as in UTC.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { previewFor, previewStart } from "./howOften.js";
import { formatDate } from "./dates.js";

const ZONES = ["Australia/Brisbane", "America/Los_Angeles", "UTC"];
const every4weeks = { type: "interval", every: "4", unit: "weeks", also: "", alsoUnit: "months" };

for (const zone of ZONES) {
  test(`TZ=${zone}: a typed Last done of Mon 7 Dec counts from that day, and its dates read as written`, () => {
    const was = process.env.TZ;
    process.env.TZ = zone;
    try {
      assert.deepEqual(previewStart("2026-12-07", "2026-12-06"), { from: "2026-12-07", after: true });
      assert.deepEqual(previewStart("", "2026-12-06"), { from: "2026-12-06", after: false });
      const { request } = previewFor(every4weeks, previewStart("2026-12-07", "2026-12-06"));
      assert.equal(request.start, "2026-12-07");
      assert.equal(request.after, true);
      assert.deepEqual(request.rule, { kind: "every", every: 4, unit: "weeks" });
      // The server's next date, Mon 4 Jan 2027, is shown on its own day in every zone.
      assert.equal(formatDate("2027-01-04", { weekday: true }), "Mon 4 Jan 2027");
      assert.equal(formatDate("2026-12-07", { weekday: true }), "Mon 7 Dec 2026");
    } finally {
      if (was === undefined) delete process.env.TZ; else process.env.TZ = was;
    }
  });
}

test("the Add task form's preview counts from the Last done typed in it, not from today (PLN-SCH-02)", () => {
  const src = readFileSync(new URL("./components/MaintenanceTasks.jsx", import.meta.url), "utf8");
  assert.match(src, /\.\.\.preview\(how, null, subject, f\.last_done\)/);
});
