// A finished demonstration test's figures, worded for its tiles (FinishedTestResult.jsx). Bounds round down,
// so a page never claims more than the test shows. Tested in finishedTest.test.js.
import { formatCount, formatPercentDecimals, formatWithUnit, roundSigToward } from "./format.js";
import { levelPct } from "./levels.js";
import { unitInText } from "./components/unitText.js";

const pctIn = (p) => formatPercentDecimals(p, { decimals: 4, trim: true });

// 0.91628 → "≥ 91.6%"; near 100% it keeps the figures that matter (0.99936 → "≥ 99.936%").
export function shownText(p) {
  const d = p < 0.99 ? 1 : 3;
  const scale = 10 ** (d + 2);
  return `≥ ${formatPercentDecimals(Math.floor(p * scale + 1e-9) / scale, { decimals: d })}`;
}

export function targetText(result) {
  return result.method === "mtbf"
    ? `MTBF ≥ ${formatWithUnit(result.mtbf, unitInText(result.unit || ""))}`
    : `${pctIn(result.reliability)} reliability`;
}

// The four tiles: what it shows, the best estimate, the confidence in the target, and met or not met.
export function finishedTiles(result) {
  const mtbf = result.method === "mtbf";
  const unit = unitInText(result.unit || "");
  const at = `${levelPct(result.confidence)} one-sided`;
  const target = mtbf ? result.mtbf : result.reliability;
  return [
    mtbf
      ? { label: `MTBF shown (${at})`, value: `≥ ${formatWithUnit(roundSigToward(result.demonstrated_mtbf, 3, "down"), unit)}` }
      : { label: `Reliability shown (${at})`, value: shownText(result.demonstrated_reliability) },
    result.best_estimate == null
      ? { label: "Best estimate", value: "—", hint: "No failures yet" }
      : { label: "Best estimate", value: mtbf ? formatWithUnit(result.best_estimate, unit, { sig: 4 }) : formatPercentDecimals(result.best_estimate, { decimals: 1 }) },
    target != null && result.confidence_in_target != null
      && { label: "Confidence in the target", value: formatPercentDecimals(Math.floor(result.confidence_in_target * 1000 + 1e-9) / 1000, { decimals: 1 }) },
    target != null && { label: `Target at ${levelPct(result.confidence)} confidence`, value: result.met ? "Met" : "Not met" },
  ].filter(Boolean);
}

// What reaches a missed target with no more failures: "32 (77 in all)". Null when it's met, or none was set.
export function moreNeeded(result) {
  const more = result.more_needed;
  if (!more) return null;
  if (more.units != null) return { label: "More units to reach it, none failing", value: `${formatCount(more.units)} (${formatCount(more.in_all)} in all)` };
  const unit = unitInText(result.unit || "");
  const up = (v) => formatWithUnit(Math.ceil(v), unit, { sig: 7 });
  return { label: "More test time to reach it, no more failures", value: `${up(more.test_time)} (${up(more.in_all)} in all)` };
}

// The name a reading is saved under unless the user types one: "Test result: 1 of 45 failed".
export function finishedName(result) {
  return result.method === "mtbf"
    ? `Test result: ${result.failures} ${result.failures === 1 ? "failure" : "failures"} in ${formatWithUnit(result.total_test_time, unitInText(result.unit || ""), { sig: 7 })}`
    : `Test result: ${result.failures} of ${result.units} failed`;
}
