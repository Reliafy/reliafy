import test from "node:test";
import assert from "node:assert/strict";
import { formatCell, formatChance, formatChanceSig, formatDecimals, formatNumber, formatPercent, formatWithUnit, roundSig, singularUnit, formatFailureChance } from "./format.js";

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
  // A sig asked for holds above 10% too: a plot point at 10.083% isn't "10%".
  assert.equal(formatPercent(0.10083, { sig: 3 }), "10.1%");
  assert.equal(formatPercent(0.53975, { sig: 3 }), "54%");
  assert.equal(formatPercent(0.64612, { sig: 3 }), "64.6%");
  assert.equal(formatPercent(0.10083), "10%");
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

test("formatCell: a recorded number as it was typed, a computed one's long fraction rounded; ids and text untouched", () => {
  assert.equal(formatCell(13447.2), "13447.2");
  assert.equal(formatCell("98.1234"), "98.1234");
  assert.equal(formatCell(13447.21234567), "13,447.2");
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

test("formatRange: an en dash between the ends, 'to' when either is negative, '—' when one is missing", async () => {
  const { formatRange } = await import("./format.js");
  assert.equal(formatRange(980, 1450), "980–1,450");
  assert.equal(formatRange(980.4, 1450.2, (n) => formatNumber(n, { sig: 4 })), "980.4–1,450");
  assert.equal(formatRange(-5, 3), "−5 to 3"); // a true minus
  assert.equal(formatRange(-6.48, -1), "−6.48 to −1");
  assert.equal(formatRange("1.38", "2.00"), "1.38–2.00");
  assert.equal(formatRange(null, 3), "—");
  assert.equal(formatRange(1, Infinity), "—");
  assert.equal(formatRange(NaN, 3), "—");
});

test("formatBound row form: the Panel's bound line", async () => {
  const { formatBound } = await import("./format.js");
  assert.equal(formatBound(1200, { lower: 980, upper: 1450 }, { unit: "h" }), "980–1,450 h · 90% two-sided");
  assert.equal(formatBound(1200, { lower: 980 }, { side: "lower", unit: "h" }), "≥ 980 h · 90% one-sided");
  assert.equal(formatBound(0.03, { upper: "4%" }, { side: "upper" }), "≤ 4% · 90% one-sided");
  // #1322's survival bound, four significant figures.
  const sig4 = (n) => formatNumber(n, { sig: 4 });
  assert.equal(formatBound(0.9359, { lower: 0.87109 }, { side: "lower", fmt: sig4 }), "≥ 0.8711 · 90% one-sided");
  // The level: a fraction or a percentage, its text from levels.js; anything else is the app's 90%.
  assert.equal(formatBound(null, { lower: 1, upper: 2 }, { level: 0.95 }), "1–2 · 95% two-sided");
  assert.equal(formatBound(null, { lower: 1, upper: 2 }, { level: 80 }), "1–2 · 80% two-sided");
  assert.equal(formatBound(null, { lower: 1, upper: 2 }, { level: 0.955 }), "1–2 · 95.5% two-sided");
  assert.equal(formatBound(null, { lower: 1, upper: 2 }, { level: "nonsense" }), "1–2 · 90% two-sided");
  // The unit once, singular for exactly one.
  assert.equal(formatBound(null, { lower: 1 }, { side: "lower", unit: "hours" }), "≥ 1 hour · 90% one-sided");
});

test("formatBound row form: a missing, NaN or infinite bound leaves the value alone", async () => {
  const { formatBound } = await import("./format.js");
  assert.equal(formatBound(1200, {}, { unit: "h" }), "");
  assert.equal(formatBound(1200, { lower: 980, upper: Infinity }), "");
  assert.equal(formatBound(1200, { lower: NaN, upper: 3 }), "");
  assert.equal(formatBound(1200, { upper: 3 }, { side: "lower" }), "");
  assert.equal(formatBound(1200, { lower: "—" }, { side: "lower" }), "");
  assert.equal(formatBound(1200, { lower: "NaN" }, { side: "lower" }), "");
  assert.equal(formatBound(1200, { upper: -Infinity }, { side: "upper" }), "");
});

test("formatBound sentence form: value (bound, level side)", async () => {
  const { formatBound } = await import("./format.js");
  const S = { form: "sentence" };
  assert.equal(formatBound(1200, { lower: 980, upper: 1450 }, { ...S, unit: "h" }), "1,200 h (980 to 1,450, 90% two-sided)");
  assert.equal(formatBound(1200, { lower: 980 }, { ...S, side: "lower", unit: "h" }), "1,200 h (at least 980, 90% one-sided)");
  assert.equal(formatBound("2.1%", { upper: "3.4%" }, { ...S, side: "upper" }), "2.1% (at most 3.4%, 90% one-sided)");
  const sig4 = (n) => formatNumber(n, { sig: 4 });
  assert.equal(formatBound(0.9359, { lower: 0.87109 }, { ...S, side: "lower", fmt: sig4 }), "0.9359 (at least 0.8711, 90% one-sided)");
  // Missing bounds: the value alone; a missing value: "—", never NaN or Infinity.
  assert.equal(formatBound(1200, {}, { ...S, unit: "h" }), "1,200 h");
  assert.equal(formatBound(1200, { lower: 980, upper: Infinity }, { ...S, unit: "h" }), "1,200 h");
  assert.equal(formatBound(1, { lower: 0.5 }, { ...S, side: "lower", unit: "hours" }), "1 hour (at least 0.5, 90% one-sided)");
  assert.equal(formatBound(NaN, { lower: 1, upper: 2 }, S), "—");
  assert.equal(formatBound(Infinity, { lower: 1, upper: 2 }, S), "—");
  assert.equal(formatBound(null, { lower: 1, upper: 2 }, S), "—");
});

test("roundSig rounds to significant figures and keeps a number", () => {
  assert.equal(roundSig(0.9999999999999997, 4), 1);
  assert.equal(roundSig(1234.5678, 3), 1230);
  assert.equal(roundSig(99.5 + 1e-12, 10), 99.5);
  assert.equal(roundSig(NaN), NaN);
  assert.equal(roundSig("x"), "x");
  assert.equal(roundSig(null), null);
});

test("formatDecimals keeps every whole digit and up to max decimals, with separators", () => {
  assert.equal(formatDecimals(12345.678), "12,345.678");
  assert.equal(formatDecimals(12345), "12,345");
  assert.equal(formatDecimals(1234.56, { max: 1 }), "1,234.6");
  assert.equal(formatDecimals(12.5, { min: 2, max: 2 }), "12.50");
  assert.equal(formatDecimals(1234.5, { max: 0 }), "1,235");
  assert.equal(formatDecimals(null), "—");
  assert.equal(formatDecimals(Infinity), "—");
});

test("formatNumber keepZeros keeps all the figures", () => {
  assert.equal(formatNumber(1, { keepZeros: true }), "1.00");
  assert.equal(formatNumber(0.5, { sig: 2, keepZeros: true }), "0.50");
  assert.equal(formatNumber(1234.5, { keepZeros: true }), "1,230");
  assert.equal(formatNumber(1, { sig: 3 }), "1");
});

test("formatBound bracket form: the sentence's bracket alone, beside a value shown on its own", async () => {
  const { formatBound } = await import("./format.js");
  assert.equal(formatBound(null, { lower: 5810 }, { side: "lower", form: "bracket" }), "(at least 5,810, 90% one-sided)");
  assert.equal(formatBound(null, { lower: 980, upper: 1450 }, { form: "bracket" }), "(980 to 1,450, 90% two-sided)");
  assert.equal(formatBound(null, { upper: 0.088 }, { side: "upper", form: "bracket", fmt: (n) => formatPercent(n) }), "(at most 8.8%, 90% one-sided)");
  // The unit goes after the bound, since there is no value to carry it.
  assert.equal(formatBound(null, { lower: 1880 }, { side: "lower", form: "bracket", unit: "hours", level: 0.95 }), "(at least 1,880 hours, 95% one-sided)");
  assert.equal(formatBound(null, { lower: 980, upper: 1450 }, { form: "bracket", unit: "h" }), "(980 to 1,450 h, 90% two-sided)");
  // No bound: nothing, so a caller can leave the bracket out.
  assert.equal(formatBound(null, { lower: null }, { side: "lower", form: "bracket" }), "");
  assert.equal(formatBound(null, { lower: 980 }, { form: "bracket" }), "");
});

test("formatBound credible: a Bayesian interval says so after its sides, in every form", async () => {
  const { formatBound } = await import("./format.js");
  assert.equal(formatBound(3.03, { lower: 2.33, upper: 3.93 }, { form: "sentence", credible: true }), "3.03 (2.33 to 3.93, 90% two-sided credible)");
  assert.equal(formatBound(5030, { lower: 3810 }, { side: "lower", form: "sentence", credible: true }), "5,030 (at least 3,810, 90% one-sided credible)");
  assert.equal(formatBound(null, { lower: 1.5, upper: 2.6 }, { credible: true }), "1.5–2.6 · 90% two-sided credible");
  assert.equal(formatBound(null, { lower: 3810 }, { side: "lower", credible: true }), "≥ 3,810 · 90% one-sided credible");
  assert.equal(formatBound(null, { lower: 0.9 }, { side: "lower", form: "bracket", credible: true }), "(at least 0.9, 90% one-sided credible)");
  // No bound: the value alone, with nothing about credibility.
  assert.equal(formatBound(3.03, {}, { form: "sentence", credible: true }), "3.03");
});

test("formatPercentDecimals: a set number of decimals, never rounding a chance to 100% or 0%", async () => {
  const { formatPercentDecimals } = await import("./format.js");
  assert.equal(formatPercentDecimals(0.95123, { decimals: 2 }), "95.12%");
  assert.equal(formatPercentDecimals(0.0731, { decimals: 4 }), "7.3100%");
  assert.equal(formatPercentDecimals(0.125, { decimals: 4, trim: true }), "12.5%");
  assert.equal(formatPercentDecimals(0.97, { decimals: 1, trim: true }), "97%");
  // Short of 1 (or above 0): more decimals rather than "100.00%" ("0.00%").
  assert.equal(formatPercentDecimals(0.999996, { decimals: 2 }), "99.9996%");
  assert.equal(formatPercentDecimals(0.99999, { decimals: 4, trim: true }), "99.999%");
  assert.equal(formatPercentDecimals(0.000004, { decimals: 2 }), "0.0004%");
  assert.equal(formatPercentDecimals(2e-32, { decimals: 2 }), "< 0.0001%");
  assert.equal(formatPercentDecimals(1, { decimals: 2 }), "100.00%");
  // A share summed to a hair under 1 read "100.000000000000%" and ran out of its column.
  assert.equal(formatPercentDecimals(1 - 2 ** -52, { decimals: 1 }), "100.0%");
  assert.equal(formatPercentDecimals(1e-18, { decimals: 1 }), "< 0.0001%");
  assert.equal(formatPercentDecimals(0, { decimals: 1 }), "0.0%");
  // A difference: signed, kept at its decimals.
  assert.equal(formatPercentDecimals(0.0123, { decimals: 1, signed: true }), "+1.2%");
  assert.equal(formatPercentDecimals(-0.0123, { decimals: 1, signed: true }), "−1.2%");
  assert.equal(formatPercentDecimals(-0.0123, { decimals: 1 }), "-1.2%");
  assert.equal(formatPercentDecimals(0, { decimals: 1, signed: true }), "0.0%");
  assert.equal(formatPercentDecimals(null), "—");
  assert.equal(formatPercentDecimals(NaN), "—");
});

test("formatExpected: small expected counts in plain figures, '< 0.0001' under it, never scientific", async () => {
  const { formatExpected, expectedTitle } = await import("./format.js");
  assert.equal(formatExpected(8.3e-6), "< 0.0001");
  assert.equal(formatExpected(1e-6), "< 0.0001");
  assert.equal(formatExpected(1e-12), "< 0.0001");
  assert.equal(formatExpected(0.0001), "0.0001");
  assert.equal(formatExpected(0.000834), "0.000834");
  assert.equal(formatExpected(0.0123456), "0.0123");
  assert.equal(formatExpected(4573.2), "4,570");
  assert.equal(formatExpected(2.5e8), "250,000,000");
  assert.equal(formatExpected(0), "0");
  assert.equal(formatExpected(-0.25), "-0.25");
  assert.equal(formatExpected(-1e-6), "> −0.0001");
  assert.equal(formatExpected(null), "—");
  assert.equal(formatExpected(NaN), "—");
  assert.equal(formatExpected(Infinity), "—");
  assert.equal(formatExpected(3.21, { approx: true }), "≈ 3.21");
  assert.equal(formatExpected(1e-6, { approx: true }), "< 0.0001");
  assert.equal(formatExpected(0, { approx: true }), "0");
  // The exact value for the title, only when the figure is shortened.
  assert.equal(expectedTitle(8.3e-6), "0.0000083");
  assert.equal(expectedTitle(1e-12), "0.000000000001");
  assert.equal(expectedTitle(0.5), undefined);
  assert.equal(expectedTitle(0), undefined);
  assert.equal(expectedTitle(null), undefined);
});

test("formatRange: two different ends never read the same, and never '0–0'", async () => {
  const { formatRange, formatExpected, formatPlain } = await import("./format.js");
  // Widened until the ends differ (formatNumber, formatPlain, formatExpected).
  assert.equal(formatRange(0.012341, 0.012349), "0.01234–0.01235");
  assert.equal(formatRange(1234.4, 1234.9, formatExpected), "1,234–1,235");
  assert.equal(formatRange(0.000101, 0.000102, formatPlain), "0.000101–0.000102");
  // Both ends under 0.0001: "< 0.0001" once; one end under it keeps both.
  assert.equal(formatRange(1e-12, 8e-6, formatExpected), "< 0.0001");
  assert.equal(formatRange(1e-6, 0.002, formatExpected), "< 0.0001–0.002");
  // Equal ends (a range of whole counts from 0 to 0) are written once.
  assert.equal(formatRange(0, 0), "0");
  assert.equal(formatRange(2, 2, formatExpected), "2");
  assert.equal(formatRange(0, 3, formatExpected), "0–3");
  // A custom formatter isn't widened (it's told nothing about figures).
  assert.equal(formatRange(1.001, 1.002, (n) => formatNumber(n, { sig: 2 })), "1");
});

test("formatBound: a two-sided range widened and written once like formatRange", async () => {
  const { formatBound, formatExpected } = await import("./format.js");
  assert.equal(formatBound(8.3e-6, { lower: 0, upper: 0 }, { fmt: formatExpected }), "0 · 90% two-sided");
  assert.equal(formatBound(8.3e-6, { lower: 1e-7, upper: 9e-6 }, { fmt: formatExpected }), "< 0.0001 · 90% two-sided");
  assert.equal(formatBound(0.01234, { lower: 0.012341, upper: 0.012349 }), "0.01234–0.01235 · 90% two-sided");
  assert.equal(formatBound(5e-6, { lower: 1e-7, upper: 9e-6 }, { fmt: formatExpected, form: "sentence" }), "< 0.0001 (< 0.0001, 90% two-sided)");
  assert.equal(formatBound(1200, { lower: 980, upper: 1450 }, { unit: "h", form: "bracket" }), "(980 to 1,450 h, 90% two-sided)");
});

test("formatProbability: decimals, powers of ten below 0.0001, never a near-1 chance rounded to 1", async () => {
  const { formatProbability } = await import("./format.js");
  assert.equal(formatProbability(5.79e-4), "0.000579"); // was "5.79e-4" on a fault tree's cut sets
  assert.equal(formatProbability(1e-9), "1.00 × 10⁻⁹"); // safety-level chances read as powers of ten
  assert.equal(formatProbability(3.456e-5), "3.46 × 10⁻⁵");
  assert.equal(formatProbability(0.1025), "0.103"); // the tile and the canvas's "P =" read the same
  assert.equal(formatProbability(1 - 5.79e-4), "0.999421");
  assert.equal(formatProbability(0.99999), "0.99999");
  assert.equal(formatProbability(2.01e-9), "2.01 × 10⁻⁹");
  assert.equal(formatProbability(0), "0");
  assert.equal(formatProbability(1), "1");
  assert.equal(formatProbability(null), "—");
  assert.equal(formatProbability(Number.NaN), "—");
});

// SYS-AVL-04: a share of downtime near all of it is never rounded up to "100%"
// (the inlet valve's 99.7% once showed as "100% of the system's downtime").
test("a share of downtime never rounds up to 100%", () => {
  assert.equal(formatPercent(0.997), "100%"); // the old form
  assert.equal(formatChanceSig(0.997, { sig: 2 }), "99.7%");
  assert.equal(formatChanceSig(0.99999, { sig: 2 }), "99.999%");
  assert.equal(formatChanceSig(0.579, { sig: 2 }), "58%");
  assert.equal(formatChanceSig(1, { sig: 2 }), "100%");
});

// CMA-J01 and TQE-J09: a figure that must not pass the exact value on one side is rounded that way.
test("formatNumber rounds toward one side when asked", async () => {
  const { roundSigToward } = await import("./format.js");
  // A tracked item's crossing lower bound, 4.447 years: "4.44", never "4" (the old whole-unit card) nor "4.45".
  assert.equal(formatNumber(4.447, { round: "down" }), "4.44");
  assert.equal(formatNumber(16.94, { round: "down" }), "16.9");
  // A demonstration's required test time, 1,944.9 h at 4 figures: "1,945", never "1,940" (3 figures, nearest),
  // which demonstrates only 498.8 h of the 500 h asked for. 1,151.3 → "1,152", never "1,150".
  assert.equal(formatNumber(1944.9, { sig: 4, round: "up" }), "1,945");
  assert.equal(formatNumber(1944.9), "1,940"); // the old form
  assert.equal(formatNumber(1151.3, { sig: 4, round: "up" }), "1,152");
  // A value already at those figures stays (no float creep): 1,945 → "1,945"; 0.3 → "0.3".
  assert.equal(formatNumber(1945, { sig: 4, round: "up" }), "1,945");
  assert.equal(formatNumber(0.1 + 0.2, { round: "down" }), "0.3");
  assert.equal(roundSigToward(-4.447, 3, "down"), -4.45);
  assert.equal(formatNumber(1.23456e-4, { round: "up" }), "1.24e-4");
});

test("the tracked item card and the demonstration plan use the one-sided rounding", async () => {
  const { readFileSync } = await import("node:fs");
  const tracking = readFileSync(new URL("./views/StrategyTracking.jsx", import.meta.url), "utf8");
  assert.doesNotMatch(tracking, /formatDecimals/);
  assert.match(tracking, /fmtLower\(bound\.lower\)/);
  const demo = readFileSync(new URL("./components/DemoTestResult.jsx", import.meta.url), "utf8");
  assert.equal((demo.match(/formatWithUnit\(result\.total_test_time, unit, REQUIRED\)/g) || []).length, 2);
  assert.match(demo, /formatWithUnit\(result\.test_time_per_unit, unit, REQUIRED\)/);
});

test("a chance of failing never reads as certain, whichever item it's for", () => {
  assert.equal(formatFailureChance(0.9999997), ">99%");
  assert.equal(formatFailureChance(1), ">99%"); // 1 only because the rest is too small to store
  assert.equal(formatFailureChance(0.994), "99%");
  assert.equal(formatFailureChance(0.123), "12%");
  assert.equal(formatFailureChance(0.0123), "1.2%");
  assert.equal(formatFailureChance(null), "—");
});
