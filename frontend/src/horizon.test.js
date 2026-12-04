import { test } from "node:test";
import assert from "node:assert/strict";
import {
  checkHorizon, convertHorizon, horizonDays, horizonText, rememberHorizon, rememberedHorizon, sameHorizon, typedHorizon,
  validHorizon, wholeDays,
} from "./horizon.js";

test("calendar horizons convert through the app's one convention", () => {
  assert.equal(horizonDays({ value: 6, unit: "weeks" }), 42);
  assert.equal(horizonDays({ value: 1, unit: "years" }), 365.25);
  assert.equal(horizonDays({ value: 12, unit: "months" }), 365.25);
  assert.equal(convertHorizon({ value: 2, unit: "days" }, "hours"), 48);
  assert.equal(convertHorizon({ value: 30, unit: "days" }, "days"), 30);
  // Operating hours aren't on the calendar: the caller reads them.
  assert.equal(convertHorizon({ value: 500, unit: "operating hours" }, "days"), null);
  assert.equal(horizonDays(null), null);
  // Whole days round up, never fewer than asked.
  assert.equal(wholeDays({ value: 1.5, unit: "weeks" }), 11);
  assert.equal(wholeDays({ value: 6, unit: "weeks" }), 42);
});

test("horizonText says a horizon in words, singular for one", () => {
  assert.equal(horizonText({ value: 30, unit: "days" }), "30 days");
  assert.equal(horizonText({ value: 1, unit: "weeks" }), "1 week");
  assert.equal(horizonText({ value: 2.5, unit: "years" }), "2.5 years");
  assert.equal(horizonText({ value: 1000, unit: "days" }), "1,000 days");
  assert.equal(horizonText({ value: 1, unit: "op" }, [{ value: "op", label: "operating hours" }]), "1 operating hour");
  assert.equal(horizonText(null), "");
});

test("checkHorizon refuses what isn't a horizon, as you type, with what to do", () => {
  assert.equal(checkHorizon("", "days"), "Enter how many days.");
  assert.equal(checkHorizon("abc", "days"), "Enter a number, such as 30.");
  assert.equal(checkHorizon("0", "days"), "Enter a number above 0.");
  assert.equal(checkHorizon("-3", "weeks"), "Enter a number above 0.");
  assert.equal(checkHorizon("2.5", "days", { whole: true }), "Enter a whole number of days.");
  assert.equal(checkHorizon("2.5", "days"), null);
  assert.equal(checkHorizon("1,000", "days"), null);
});

test("checkHorizon says the caller's limit in words, in the unit typed too", () => {
  const max = { value: 366, unit: "days" };
  assert.equal(checkHorizon("366", "days", { max }), null);
  assert.equal(checkHorizon("367", "days", { max, maxWhy: "the longest the due list looks ahead" }),
    "At most 366 days: the longest the due list looks ahead.");
  assert.equal(checkHorizon("52", "weeks", { max }), null);
  assert.equal(checkHorizon("53", "weeks", { max }), "At most 366 days (about 52.2 weeks).");
});

test("typedHorizon and validHorizon give a horizon only when it's one the caller takes", () => {
  assert.deepEqual(typedHorizon("45", "days"), { value: 45, unit: "days" });
  assert.equal(typedHorizon("0", "days"), null);
  const opts = { units: ["days", "weeks"], whole: true, max: { value: 366, unit: "days" }, fallback: { value: 30, unit: "days" } };
  assert.deepEqual(validHorizon({ value: 6, unit: "weeks" }, opts), { value: 6, unit: "weeks" });
  assert.deepEqual(validHorizon({ value: 6, unit: "months" }, opts), opts.fallback);
  assert.deepEqual(validHorizon({ value: 400, unit: "days" }, opts), opts.fallback);
  assert.deepEqual(validHorizon("30", opts), opts.fallback);
  assert.ok(sameHorizon({ value: "30", unit: "days" }, { value: 30, unit: "days" }));
  assert.ok(!sameHorizon({ value: 30, unit: "days" }, { value: 30, unit: "weeks" }));
});

test("a remembered horizon is a per-viewer convenience: any storage failure is ignored", () => {
  const box = new Map();
  const storage = { getItem: (k) => box.get(k) ?? null, setItem: (k, v) => box.set(k, v), removeItem: (k) => box.delete(k) };
  const opts = { units: ["days", "weeks"], fallback: { value: 30, unit: "days" } };
  assert.deepEqual(rememberedHorizon("k", opts, storage), opts.fallback);
  rememberHorizon("k", { value: 6, unit: "weeks" }, storage);
  assert.deepEqual(rememberedHorizon("k", opts, storage), { value: 6, unit: "weeks" });
  box.set("k", "{not json");
  assert.deepEqual(rememberedHorizon("k", opts, storage), opts.fallback);
  const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  assert.deepEqual(rememberedHorizon("k", opts, broken), opts.fallback);
  assert.doesNotThrow(() => rememberHorizon("k", { value: 7, unit: "days" }, broken));
});
