// The Calculator's "Next failure" card: a system at a given age, the chance
// of a failure within a time ahead and the time to its next failure, from the
// server's answer (backend.recurrent.next_failure, the same numbers as the
// analyse next_failure tool). Each line is { label, value, bound?, title? }.
import { formatNumber } from "./format.js";
import { levelPct } from "./levels.js";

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
  const level = levelPct(res.level ?? 0.9);
  const lines = [];
  const w = res.within?.[0];
  if (w) {
    const up = w.prob_failure_upper;
    lines.push({
      label: `Chance of a failure in the next ${formatNumber(w.time_ahead)}${u}`,
      value: chanceText(w.prob_failure),
      bound: up != null ? `at most ${chanceText(up)} (${level} one-sided)` : null,
    });
    lines.push({
      label: "Chance of none",
      value: chanceText(1 - w.prob_failure),
      bound: up != null ? `at least ${chanceText(1 - up)} (${level} one-sided)` : null,
    });
    if (w.expected_failures != null) {
      lines.push({ label: "Expected failures in that time", value: formatNumber(w.expected_failures, { sig: 4 }) });
    }
  }
  const med = (res.quantiles || []).find((q) => q.q === 0.5);
  if (med) {
    lines.push({
      label: "Median time to the next failure",
      value: `${formatNumber(med.time_ahead, { sig: 4 })}${u}`,
      bound: med.time_ahead_lower != null ? `at least ${formatNumber(med.time_ahead_lower, { sig: 3 })}${u} (${level} one-sided)` : null,
      title: "Half the chance of a failure by then",
    });
  }
  const b10 = (res.quantiles || []).find((q) => q.q === 0.1);
  if (b10) {
    lines.push({
      label: "1-in-10 chance of a failure by",
      value: `${formatNumber(b10.time_ahead, { sig: 4 })}${u}`,
      bound: b10.time_ahead_lower != null ? `at least ${formatNumber(b10.time_ahead_lower, { sig: 3 })}${u} (${level} one-sided)` : null,
    });
  }
  if (res.mean_time_to_next_failure != null) {
    lines.push({ label: "Mean time to the next failure", value: `${formatNumber(res.mean_time_to_next_failure, { sig: 4 })}${u}` });
  }
  return lines;
}
