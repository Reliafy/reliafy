import test from "node:test";
import assert from "node:assert/strict";
import { paramLabel } from "./paramLabels.js";

test("paramLabel: plain names with the diagram's unit (#299)", () => {
  assert.equal(paramLabel("exponential", "failure_rate", "Hours"), "Failure rate λ (per hour)");
  assert.equal(paramLabel("weibull", "alpha", "Hours"), "Scale η (hours)");
  assert.equal(paramLabel("weibull", "beta", "Hours"), "Shape β");
  assert.equal(paramLabel("lognormal", "mu"), "Log-mean μ");
  assert.equal(paramLabel("normal", "sigma", "Cycles"), "Std dev σ (cycles)");
  assert.equal(paramLabel("weibull", "alpha"), "Scale η");
  assert.equal(paramLabel("mystery", "theta", "Hours"), "theta");
});

test("extraParamView: fit options' extras in plain words", async () => {
  const { extraParamView } = await import("./paramLabels.js");
  const fmt = (v) => String(Math.round(Number(v) * 1000) / 1000);
  assert.deepEqual(extraParamView("gamma (offset)", 100, "Hours", fmt), { label: "Offset γ: no failures before", value: "100 hours" });
  assert.deepEqual(extraParamView("f0 (failed at t=0)", 3.83e-9, "Hours", fmt), { label: "Share failed at time 0, f₀", value: "about 0%" });
  assert.deepEqual(extraParamView("p (max fraction failing)", 0.42, "", fmt), { label: "Share that can ever fail, p", value: "42%" });
  assert.deepEqual(extraParamView("hr (hazard ratio)", 1.5, "Hours", fmt), { label: "Hazard ratio (times the original's hazard)", value: "×1.5" });
  assert.deepEqual(extraParamView("Spline terms", 3, "", fmt), { label: "Spline terms", value: "3" });
  // With its interval (an LFP fit's share, c1207 WQA-J06), in percent like the value.
  assert.deepEqual(extraParamView("p (max fraction failing)", 0.0834, "", fmt, [0.052, 0.131]),
    { label: "Share that can ever fail, p", value: "8.34%", ci: "5.2%–13.1%" });
});

test("wearBlockRows: a wear block's keys by meaning, with units, never raw", async () => {
  const { wearBlockRows } = await import("./paramLabels.js");
  const fmt = (v) => String(v);
  const gamma = wearBlockRows({ kind: "wear", process: "gamma", alpha: 1.2, beta: 4, threshold: 12, unit: "Hours", level_unit: "mm" }, fmt);
  assert.deepEqual(gamma.map((r) => [r.label, r.value]), [
    ["How it wears", "Only grows (gamma)"],
    ["Shape α (per hour)", "1.2"],
    ["Rate β (per mm)", "4"],
    ["Wear limit", "12 mm"],
    ["Time unit", "hours"],
    ["Wear unit", "mm"],
  ]);
  const wiener = wearBlockRows({ kind: "wear", process: "wiener", mu: 0.3, sigma: 0.2, threshold: 12, y0: 2, unit: "Days" }, fmt);
  assert.deepEqual(wiener.map((r) => [r.label, r.value]), [
    ["How it wears", "Can dip (Wiener)"],
    ["Drift μ (per day)", "0.3"],
    ["Spread σ (per √day)", "0.2"],
    ["Wear limit", "12"],
    ["A new part’s wear", "2"],
    ["Time unit", "days"],
  ]);
  const labels = wearBlockRows({ kind: "wear", process: "wiener", mu: 1, sigma: 1, threshold: 3, unit: "Days", level_unit: "mm" }, fmt).map((r) => r.label);
  assert.ok(labels.includes("Drift μ (mm per day)") && labels.includes("Spread σ (mm per √day)"));
  for (const r of [...gamma, ...wiener]) assert.ok(!/^(process|alpha|beta|mu|sigma|threshold|y0|unit|level_unit|kind)$/.test(r.label));
  assert.equal(wearBlockRows({ kind: "wear", someNewKey: 2 }, fmt)[0].label, "Some new key");
});

test("jointParamLabel: a condition and life model's parameters in plain words", async () => {
  const { jointParamLabel } = await import("./paramLabels.js");
  const L = (part, name) => jointParamLabel({ part, name }, { unit: "Days" });
  assert.equal(L("path", "a"), "Starting level a");
  assert.equal(L("path", "b"), "Rate b");
  assert.equal(L("path", "c"), "Curvature c");
  assert.equal(L("path", "a_load"), "Shift in starting level a per unit of load");
  assert.equal(L("path", "b_ambient_temp"), "Shift in rate b per unit of ambient_temp");
  assert.equal(L("spread", "sd_a"), "Spread in starting level a");
  assert.equal(L("spread", "corr_a_b"), "Correlation of starting level a and rate b");
  assert.equal(L("noise", "sd_noise"), "Reading scatter about its own path");
  assert.equal(L("survival", "alpha"), "Scale η (days)");
  assert.equal(L("survival", "beta"), "Shape β");
  assert.equal(L("survival", "load"), "Effect of load");
  assert.equal(L("link", "marker_effect"), "Effect of the reading’s level");
  assert.equal(L("link", "slope_effect"), "Effect of the reading’s rate of change");
  assert.equal(L("link", "cumulative_effect"), "Effect of the reading’s accumulated exposure");
  assert.equal(L("survival", "Bearing: alpha"), "Bearing: scale η (days)");
});
