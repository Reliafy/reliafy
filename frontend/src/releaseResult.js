// The best release time's figures, as the page, a saved analysis and a report show them. Pure, tested in
// releaseResult.test.js.
import { formatNumber, formatRange, formatWithUnit } from "./format.js";
import { ciPct } from "./levels.js";

// The figures' names in a model page's address, so a reload, Back or a link shows the same answer.
export const RELEASE_ASKS = Object.freeze({
  test_cost: "testing", fix_cost: "fixing", field_cost: "in_use", life: "until", reliability: "target", mission: "mission",
  per_week: "week",
});

// The address's query (without "?") that opens a model's release time worked out from these inputs.
export function releaseAsk(inputs) {
  const q = new URLSearchParams({ tab: "release" });
  for (const [key, name] of Object.entries(RELEASE_ASKS)) {
    if (inputs?.[key] != null && inputs[key] !== "") q.set(name, String(inputs[key]));
  }
  return String(q);
}

// The headline: when to release and how much more testing that is. Once the least-cost time has passed it is
// labelled as that, beside the testing already done: "Release at 0 hours" after 800 hours of testing read as
// something to do.
export function releaseStats(result, { ut = "", money = String, range = null } = {}) {
  const past = result.reached === true;
  // The testing still to do: in weeks when the testing done in a week was given, else its range.
  const w = result.weeks;
  const ends = (ci) => (ci ? formatRange(ci[0], ci[1]) : null);
  const still = w
    ? `${formatNumber(w.more)} weeks${w.ci ? ` (${ends(w.ci)})` : ""}, at ${formatWithUnit(w.per_week, ut)} a week`
    : result.more_ci ? `${ends(result.more_ci)}${ut ? ` ${ut}` : ""}` : undefined;
  const near = result.band ? `within 1% from ${formatNumber(result.band[0])} to ${formatWithUnit(result.band[1], ut)}` : undefined;
  return [
    past
      ? { label: "Least-cost time", value: formatWithUnit(result.time, ut), hint: `before the ${formatWithUnit(result.data_end, ut)} already tested` }
      : { label: "Release at", value: formatWithUnit(result.time, ut), hint: "testing time from the start" },
    { label: past ? "Least-cost time range" : "Release time range", value: range || "—",
      hint: result.ci ? `${ciPct(result)} two-sided · ${result.ci_method}` : result.ci_reason },
    result.more != null && { label: past ? "More testing that pays" : "More testing than the data", value: formatWithUnit(result.more, ut), hint: still },
    past && result.now
      ? { label: "Expected total cost, released now", value: money(result.now.cost) }
      : { label: "Expected total cost", value: money(result.cost), hint: near },
  ].filter(Boolean);
}

// Releasing now against releasing at the least cost: { heads, rows: [{ label, as, values }] }; now alone once the
// least-cost time has passed; null on a result with no end of testing (or one kept before this was worked out).
export function releaseTable(result) {
  const { now, at_release: best, spent } = result || {};
  if (!now) return null;
  const at = result.reached || !best ? [now] : [now, best];
  const row = (label, as, f) => ({ label, as, values: at.map(f) });
  return {
    heads: at.length > 1 ? ["Release now", "At the least cost"] : ["Release now"],
    rows: [
      row("Testing time", "time", (p) => p.time),
      row("Expected total cost", "money", (p) => p.cost),
      spent != null && row("Of it, still to come", "money", (p) => p.cost - spent),
      at.length > 1 && row("Less than releasing now", "money", (p) => (p === now ? null : now.cost - p.cost)),
      row("Faults left for use", "count", (p) => p.left),
      row("Failure rate then", "rate", (p) => p.rate),
    ].filter(Boolean),
  };
}
