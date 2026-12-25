// The Calculator's "Next failure" card: a system at a given age, the chance
// of a failure within a time ahead and the time to its next failure, from the
// server's answer (backend.recurrent.next_failure, the same numbers as the
// analyse next_failure tool). Each line is { label, value, bound?, title? }.
import { expectedTitle, formatBound, formatExpected, formatNumber } from "./format.js";

// A chance as a percentage with enough figures to read a small one
// ("1.16%", "98.8%", "99.96%").
export function chanceText(p) {
  if (p == null || !Number.isFinite(p)) return "—";
  const pct = p * 100;
  if (pct > 99 && pct < 100) return `${formatNumber(pct, { sig: Math.max(3, 2 - Math.floor(Math.log10(100 - pct)) + 1) })}%`;
  return `${formatNumber(pct, { sig: 3 })}%`;
}

export function nextFailureLines(res, unit = "") {
  if (!res) return [];
  const u = unit ? ` ${unit}` : "";
  const level = res.level ?? 0.9;
  // Each bound in the row form under its value (format.md): "≤ 99.63% · 90% one-sided".
  const chanceBound = (side, b) => (b != null ? formatBound(null, { [side]: chanceText(b) }, { side, level }) : null);
  const timeBound = (lo) => (lo != null ? formatBound(null, { lower: lo }, { side: "lower", level, unit, fmt: (n) => formatNumber(n, { sig: 3 }) }) : null);
  // A quantile past the share that can still fail (the model's failures
  // level off) is never reached: no time, not a number.
  const timeText = (q) => (q.reached === false || q.time_ahead == null ? "not reached" : `${formatNumber(q.time_ahead, { sig: 4 })}${u}`);
  const lines = [];
  const w = res.within?.[0];
  if (w) {
    const up = w.prob_failure_upper;
    lines.push({
      label: `Chance of a failure in the next ${formatNumber(w.time_ahead)}${u}`,
      value: chanceText(w.prob_failure),
      bound: chanceBound("upper", up),
    });
    lines.push({
      label: "Chance of none",
      value: chanceText(1 - w.prob_failure),
      bound: chanceBound("lower", up != null ? 1 - up : null),
    });
    if (w.expected_failures != null) {
      lines.push({ label: "Expected failures in that time", value: formatExpected(w.expected_failures, { sig: 4 }), title: expectedTitle(w.expected_failures, { sig: 4 }) });
    }
  }
  const med = (res.quantiles || []).find((q) => q.q === 0.5);
  if (med) {
    lines.push({
      label: "Median time to the next failure",
      value: timeText(med),
      bound: timeBound(med.time_ahead_lower),
      title: "Half the chance of a failure by then",
    });
  }
  const b10 = (res.quantiles || []).find((q) => q.q === 0.1);
  if (b10) {
    lines.push({
      label: "1-in-10 chance of a failure by",
      value: timeText(b10),
      bound: timeBound(b10.time_ahead_lower),
    });
  }
  if (res.mean_finite === false) {
    // The cumulative intensity levels off: a chance of no further failure, so the mean is infinite.
    lines.push({ label: "Mean time to the next failure", value: "not finite" });
    if (res.prob_no_further_failure != null) {
      lines.push({
        label: "Chance of no further failure",
        value: chanceText(res.prob_no_further_failure),
        bound: chanceBound("lower", res.prob_no_further_failure_lower),
      });
    }
  } else if (res.mean_time_to_next_failure != null) {
    lines.push({ label: "Mean time to the next failure", value: `${formatNumber(res.mean_time_to_next_failure, { sig: 4 })}${u}` });
  }
  return lines;
}
