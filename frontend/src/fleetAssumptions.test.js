import { test } from "node:test";
import assert from "node:assert/strict";
import { countingText, forecastAssumptions, itemChanceText, modelDataText, notListedText, enteredUseText, equalUseText, carriedUseText, plannedFromText,
  usageText, warrantyLeftOutText, warrantyText } from "./fleetAssumptions.js";

const today = "2026-12-22";
const settings = { periods: 12, period_label: "months", default_rate: 1, method: "single", warranty_periods: 12, warranty_use: 20000 };

test("a forecast's assumptions, in the words its page and its shared copy use", () => {
  assert.deepEqual(forecastAssumptions({ settings, items: [{}], unit: "Months", today }),
    ["1 month of use a month per item", "12 months", "first failures only", "warranty 12 months in service or 20,000 months"]);
  assert.deepEqual(forecastAssumptions({ settings: { ...settings, method: "renewals", warranty_periods: null, warranty_use: "", start_date: "2027-01-01" }, items: [{}], unit: "km", today }),
    ["1 km of use a month per item", "12 months", "starting 1 Jan 2027", "failed items replaced"]);
});

test("the use says each item's own rate, not the fleet's for all", () => {
  const month = { default_rate: 125, period_label: "months" };
  const own = (...rates) => rates.map((rate) => ({ rate }));
  assert.equal(usageText({ settings: month, items: own(null, null), unit: "Hours" }), "125 hours of use a month per item");
  assert.equal(usageText({ settings: month, items: own(null, 93.75, 62.5, 31.25), unit: "Hours" }), "31.25 to 125 hours of use a month, by item (4 rates)");
  assert.equal(usageText({ settings: month, items: own(60, 60), unit: "Hours" }), "60 hours of use a month per item"); // none takes the fleet's
  assert.equal(usageText({ settings: { ...month, default_rate: 0 }, items: own(60, 0), unit: "Hours" }), "0 to 60 hours of use a month, by item (2 rates)");
  assert.equal(usageText({ settings: { ...month, default_rate: 0 }, items: own(60, null), unit: "Hours" }), "no usage per month yet");
  assert.equal(usageText({ settings: { ...month, default_rate: 0 }, items: [], unit: "Hours" }), "no usage per month yet");
  const read = [{ rate: 10, estimated_rate: 40, estimated_rate_n: 3 }, { rate: 10, estimated_rate_n: 0 }];
  assert.equal(usageText({ settings: { ...month, rate_source: "estimated" }, items: read, unit: "km" }), "10 to 40 km of use a month, by item (2 rates)");
  assert.equal(usageText({ settings: month, items: read, unit: "km" }), "10 km of use a month per item");
});

test("use in years, month by month, is said by the year", () => {
  const use = (default_rate, unit, period_label = "months") => forecastAssumptions({ settings: { ...settings, default_rate, period_label }, items: [{}], unit, today })[0];
  assert.equal(use(1 / 12, "Years"), "1 year of use a year per item");
  assert.equal(use(0.083333, "Years"), "1 year of use a year per item");
  assert.equal(use(0.125, "Years", "quarters"), "0.5 years of use a year per item");
  assert.equal(use(1, "Years", "years"), "1 year of use a year per item");
  assert.equal(use(600, "Hours"), "600 hours of use a month per item");
  assert.equal(forecastAssumptions({ settings: { ...settings, default_rate: 1 / 12, period_label: "months" }, items: [{}, { rate: 1 / 24 }], unit: "Years", today })[0], "0.5 to 1 year of use a year, by item (2 rates)");
});

test("a repairable forecast counts every failure, not first failures", () => {
  assert.equal(countingText({ settings: { method: "single" }, repairable: true }), "every failure counted (repairable)");
  assert.equal(countingText({ settings: { strategy: "age", replace_at: 4500 }, unit: "Hours" }), "replaced at 4,500 hours or on failure");
});

test("the life a forecast was worked out from is said with its data", () => {
  assert.equal(modelDataText({ failed: 31, running: 29, other: 0 }), " · 31 failed, 29 running");
  assert.equal(modelDataText({ failed: 1200, running: 0, other: 3 }), " · 1,200 failed, 3 other censored");
  assert.equal(modelDataText(null), "");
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

test("an item's chance says the window it covers and how it's worked out", () => {
  const f = { periods: 12, period_label: "months", start_date: today, method: "renewals" };
  assert.equal(itemChanceText(f, today),
    "The chance a unit fails at least once in the next 12 months, from its use today. Exact, given the model.");
  assert.equal(itemChanceText({ ...f, start_date: "2027-07-01" }, today),
    "The chance a unit fails at least once in the 12 months from 1 Jul 2027, from its use today."
    + " An item that fails before then is replaced, and its replacement is counted. Exact, given the model.");
  assert.match(itemChanceText({ ...f, method: "single", start_date: "2027-07-01" }, today), /before then isn’t counted\./);
  assert.match(itemChanceText({ ...f, model_kind: "recurrent" }, today), /from its use today\.$/);
  assert.match(itemChanceText({ ...f, prob_any_method: "simulated", per_item_sims: 2000 }, today), /Simulated \(2,000 runs\)\.$/);
});

test("the day the items' use is as at is said when the forecast starts later", () => {
  assert.equal(carriedUseText({ start: "2027-07-01", today }),
    "Each item’s use is as it is today: the forecast carries it on to 1 Jul 2027 at its usage rate.");
  for (const start of [null, today, "2026-01-01"]) assert.equal(carriedUseText({ start, today }), null);
  assert.equal(enteredUseText({ start: null, today }), "Give each item’s use as it is today.");
  assert.match(enteredUseText({ start: "2027-07-01", today }), /as it is today, not at 1 Jul 2027/);
});

test("a dated month is said to count as the same use as any other", () => {
  assert.equal(equalUseText("months"), "Every month counts as the same use, however many days it has.");
  assert.match(equalUseText("Quarters"), /^Every quarter /);
  for (const label of ["years", "weeks", "cycles", "", null]) assert.equal(equalUseText(label), null);
});

test("planned replacement starts with the forecast", () => {
  assert.equal(plannedFromText({ start: null, today }), "Items already past the age are replaced in the first period.");
  assert.equal(plannedFromText({ start: "2026-01-01", today }), plannedFromText({ start: null, today }));
  assert.equal(plannedFromText({ start: "2027-07-01", today }),
    "Until 1 Jul 2027 items run to failure, not counted here; those still running and past the age then are replaced in the first period.");
});
