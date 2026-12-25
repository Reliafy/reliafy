import { test } from "node:test";
import assert from "node:assert/strict";
import { atTimeLabel, AT_TIME_NOTE, peakPastLimit, peakPfdText, pfdStats } from "./rbdAtTime.js";

test("the label says the time and where it starts", () => {
  assert.equal(atTimeLabel({ t: 50 }, "hours", false), "Availability at 50 hours from new");
  assert.equal(atTimeLabel({ t: 720 }, "", true), "Availability at 720 from now");
});

test("the note says exact, and names the 90% two-sided range elsewhere", () => {
  assert.match(AT_TIME_NOTE, /^Exact/);
  assert.match(AT_TIME_NOTE, /90% two-sided/);
});

test("a safety function labels PFD(t) and its peak before a test", async () => {
  const { pfdAtLabel, peakPfdText } = await import("./rbdAtTime.js");
  assert.equal(pfdAtLabel({ t: 8759 }, "hours", false), "PFD at 8,759 hours from new");
  assert.deepEqual(peakPfdText({ value: 0.006029042933, t: 8760 }, "hours"),
    { pfd: 0.006029042933, value: "0.006029", where: "just before the test at 8,760 hours" });
  assert.equal(peakPfdText(null, "hours"), null);
  assert.equal(peakPfdText({ value: null, t: 1 }, "hours"), null);
});

test("a peak PFD past the SIL's limit says by how much", () => {
  const peak = peakPfdText({ value: 0.0137, t: 8760 }, "hours");
  assert.deepEqual(peak, { pfd: 0.0137, value: "0.0137", where: "just before the test at 8,760 hours" });
  assert.equal(peakPastLimit(peak.pfd, 2), "1.4× the SIL 2 limit (0.01), which the average is held to");
  assert.equal(peakPastLimit(peak.pfd, 1), null);
  assert.equal(peakPastLimit(peak.pfd, null), null);
});

test("a safety function's uncertainty is its PFDavg and the SIL at each end", () => {
  const stats = pfdStats({ nominal: 0.00612, lower: 0.0021, upper: 0.0143, sil_nominal: 2, sil_lower: 2, sil_upper: 1 }, "90%");
  assert.deepEqual(stats, [{ label: "PFDavg", value: "0.00612", hint: "90%: 0.0021 – 0.0143" },
    { label: "SIL", value: "SIL 2", hint: "90%: SIL 2 – SIL 1" }]);
  assert.equal(pfdStats({ nominal: 0.2, lower: 0.15, upper: 0.3, sil_nominal: null, sil_lower: null, sil_upper: null }, "90%")[1].hint,
    "90%: No SIL at both ends");
});
