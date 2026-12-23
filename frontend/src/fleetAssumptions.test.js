import { test } from "node:test";
import assert from "node:assert/strict";
import { countingText, forecastAssumptions, notListedText, warrantyLeftOutText, warrantyText } from "./fleetAssumptions.js";

const today = "2026-12-22";
const settings = { periods: 12, period_label: "months", default_rate: 1, method: "single", warranty_periods: 12, warranty_use: 20000 };

test("a forecast's assumptions, in the words its page and its shared copy use", () => {
  assert.deepEqual(forecastAssumptions({ settings, items: [{}], unit: "Months", today }),
    ["1 month of use a month per item", "12 months", "first failures only", "warranty 12 months in service or 20,000 months"]);
  assert.deepEqual(forecastAssumptions({ settings: { ...settings, method: "renewals", warranty_periods: null, warranty_use: "", start_date: "2027-01-01" }, items: [{}], unit: "km", today }),
    ["1 km of use a month per item", "12 months", "starting 1 Jan 2027", "failed items replaced"]);
});

test("a repairable forecast counts every failure, not first failures", () => {
  assert.equal(countingText({ settings: { method: "single" }, repairable: true }), "every failure counted (repairable)");
  assert.equal(countingText({ settings: { strategy: "age", replace_at: 4500 }, unit: "Hours" }), "replaced at 4,500 hours or on failure");
});

test("a warranty limit is said only where the forecast applies it", () => {
  assert.equal(warrantyText({ settings: { warranty_periods: 24, period_label: "months" }, today }), "warranty 24 months in service");
  assert.equal(warrantyText({ settings: { warranty_periods: 24, period_label: "months", strategy: "age" }, today }), null);
  assert.equal(warrantyText({ settings: { warranty_periods: 24, period_label: "months" }, repairable: true, today }), null);
  assert.equal(warrantyText({ settings: {}, today }), null);
});

test("a new forecast says which saved models it can't use, and why", () => {
  assert.equal(notListedText([{ kind: "distribution" }, { kind: "regression" }]), "");
  assert.match(notListedText([{ kind: "competing_risks" }, { kind: "nonparametric" }, { kind: "nonparametric" }]),
    /^Not listed: 1 fitted by failure mode, 2 with no distribution/);
});

test("what a warranty limit leaves out is said, nothing included", () => {
  assert.equal(warrantyLeftOutText({ out_of_warranty: 0, warranty_ends: 0 }),
    "Already out of warranty: 0 units. Warranty ends during the forecast: 0 units.");
  assert.equal(warrantyLeftOutText({ out_of_warranty: 1, warranty_ends: 1200 }),
    "Already out of warranty: 1 unit. Warranty ends during the forecast: 1,200 units.");
  assert.equal(warrantyLeftOutText({}), null);
});
