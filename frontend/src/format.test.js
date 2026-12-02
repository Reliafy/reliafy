import test from "node:test";
import assert from "node:assert/strict";
import { formatCell, formatChance, formatChanceSig, formatNumber, formatPercent, formatWithUnit, singularUnit } from "./format.js";

test("formatNumber: three significant figures with separators", () => {
  assert.equal(formatNumber(4573.2), "4,570");
  assert.equal(formatNumber(580.28), "580");
  assert.equal(formatNumber(1273.2), "1,270");
  assert.equal(formatNumber(0.58371), "0.584");
  assert.equal(formatNumber(12), "12");
  assert.equal(formatNumber(1234567), "1,230,000");
  assert.equal(formatNumber(-42.678), "-42.7");
  assert.equal(formatNumber(0), "0");
});

test("formatNumber: sig sets the significant figures", () => {
  assert.equal(formatNumber(4573.2, { sig: 4 }), "4,573");
  assert.equal(formatNumber(3.14159, { sig: 4 }), "3.142");
  assert.equal(formatNumber(0.0012345, { sig: 2 }), "0.0012");
});

test("formatNumber: scientific only outside 0.001 to 10 million", () => {
  assert.equal(formatNumber(0.001), "0.001");
  assert.equal(formatNumber(0.000123), "1.23e-4");
  assert.equal(formatNumber(9876543), "9,880,000");
  assert.equal(formatNumber(2.5e8), "2.5e8");
});

test("formatNumber: missing values", () => {
  assert.equal(formatNumber(null), "—");
  assert.equal(formatNumber(undefined), "—");
  assert.equal(formatNumber(NaN), "—");
  assert.equal(formatNumber(Infinity), "—");
});

test("formatPercent", () => {
  assert.equal(formatPercent(0.5714), "57%");
  assert.equal(formatPercent(0.0532), "5.3%");
  assert.equal(formatPercent(0.00123), "0.12%");
  assert.equal(formatPercent(0), "0%");
  assert.equal(formatPercent(null), "—");
});

test("formatWithUnit", () => {
  assert.equal(formatWithUnit(4573.2, "hours"), "4,570 hours");
  assert.equal(formatWithUnit(12, ""), "12");
  assert.equal(formatWithUnit(null, "hours"), "—");
});

test("formatWithUnit: one of a unit reads singular", () => {
  assert.equal(formatWithUnit(1, "hours"), "1 hour");
  assert.equal(formatWithUnit(1, "cycles"), "1 cycle");
  assert.equal(formatWithUnit(1, "flight hours"), "1 flight hour");
  assert.equal(formatWithUnit(1, "Kilometres"), "1 Kilometre");
  assert.equal(formatWithUnit(0.9996, "hours"), "1 hour"); // shown as 1, read as 1
  assert.equal(formatWithUnit(1.5, "hours"), "1.5 hours");
  assert.equal(formatWithUnit(0, "hours"), "0 hours");
  assert.equal(formatWithUnit(2, "hours"), "2 hours");
  assert.equal(formatWithUnit(1.04, "hours"), "1.04 hours");
  assert.equal(formatWithUnit(1, "hour"), "1 hour");
});

test("singularUnit leaves anything that isn't a plain plural alone", () => {
  for (const u of ["kWh", "km", "ms", "hrs", "MPa", "Celsius", "batteries", "boxes", "starts/day", "%", ""]) {
    assert.equal(singularUnit(u), u, u);
  }
  assert.equal(singularUnit("Flights"), "Flight");
  assert.equal(singularUnit("miles"), "mile");
});

test("formatCell: long fractions read at four figures; ids and text untouched", () => {
  assert.equal(formatCell(3.438740588637919), "3.439");
  assert.equal(formatCell("3.438740588637919"), "3.439");
  assert.equal(formatCell(0.000123456789), "1.235e-4");
  assert.equal(formatCell(1.5), "1.5");
  assert.equal(formatCell("0.25"), "0.25");
  assert.equal(formatCell(1200), "1200");
  assert.equal(formatCell("HT-12"), "HT-12");
  assert.equal(formatCell("2024-03-01"), "2024-03-01");
  assert.equal(formatCell(null), "");
  assert.equal(formatCell(0), "0");
});

test("formatReadable: tiny constants as a power of ten", async () => {
  const { formatReadable } = await import("./format.js");
  assert.equal(formatReadable(5.159e-26), "5.16 × 10⁻²⁶");
  assert.equal(formatReadable(1234.5, { sig: 4 }), "1,235");
});

test("formatChance: never 100% or 0% unless exactly so", () => {
  assert.equal(formatChance(0.9993), ">99%");
  assert.equal(formatChance(1), "100%");
  assert.equal(formatChance(0.004), "<1%");
  assert.equal(formatChance(0), "0%");
  assert.equal(formatChance(0.42), "42%");
});

test("formatPlain never uses scientific notation", async () => {
  const { formatPlain, formatWithUnit } = await import("./format.js");
  assert.equal(formatPlain(2.01e-7), "0.000000201");
  assert.equal(formatPlain(2.5e8), "250,000,000");
  assert.equal(formatPlain(0.00025), "0.00025");
  assert.equal(formatWithUnit(4.03e-7, "hours", { plain: true }), "0.000000403 hours");
  assert.equal(formatWithUnit(4.03e-7, "hours"), "4.03e-7 hours");
});

test("formatChanceSig: three significant figures of the smaller side, never rounding up to 100%", () => {
  assert.equal(formatChanceSig(0.9995), "99.95%");
  assert.equal(formatChanceSig(0.99973), "99.973%");
  assert.equal(formatChanceSig(0.9991512), "99.9151%");
  assert.equal(formatChanceSig(0.0005), "0.05%");
  assert.equal(formatChanceSig(0.00027), "0.027%");
  assert.equal(formatChanceSig(0.98), "98%");
  assert.equal(formatChanceSig(0.64612), "64.6%");
  assert.equal(formatChanceSig(0.9999999), "99.99999%");
  assert.equal(formatChanceSig(1), "100%");
  assert.equal(formatChanceSig(0), "0%");
  assert.equal(formatChanceSig(null), "—");
});

test("formatCount: whole counts in full with separators, one locale", async () => {
  const { formatCount } = await import("./format.js");
  assert.equal(formatCount(12345), "12,345");
  assert.equal(formatCount(1234567), "1,234,567");
  assert.equal(formatCount(7), "7");
  assert.equal(formatCount(0), "0");
  assert.equal(formatCount("48"), "48");
  assert.equal(formatCount(2.6), "3");
  assert.equal(formatCount(null), "—");
  assert.equal(formatCount(""), "—");
  assert.equal(formatCount(NaN), "—");
});
