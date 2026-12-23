// A repairable model's count over a stretch, as the Calculator shows it: the
// range of how many failures there will be (chance and the fit's own
// uncertainty), the expected number's own narrower range, the stock to hold
// for a chosen chance of not running out (spares in parts; the dollars are
// worked out elsewhere), and the same stretch at the record's average rate.
import { formatCount, formatNumber, formatPercent } from "./format.js";
import { riskText } from "./sparesPlan.js";

const n3 = (v) => formatNumber(v, { sig: 3 });
const whole = (v) => (v == null || !Number.isFinite(Number(v)) ? "—" : formatCount(Number(v)));

// "4–15", or null when the range is missing.
export function countRange(ci) {
  if (!ci || !Number.isFinite(ci[0]) || !Number.isFinite(ci[1])) return null;
  return `${whole(ci[0])}–${whole(ci[1])}`;
}

// "5.97–11.9", or null.
export function meanRange(ci) {
  if (!ci || !Number.isFinite(ci[0]) || !Number.isFinite(ci[1])) return null;
  return `${n3(ci[0])}–${n3(ci[1])}`;
}

// Two chances to enough digits that they read differently (0.0996 and 0.1004
// are "9.96%" and "10.04%", not both "10%"); as riskText when they already differ. ``most``: the chance the
// service level allows, which ``b`` is over and has to read as over (5.04% at 95%, not "5%").
export function distinctRisks(a, b, most = null) {
  let ra = riskText(a);
  let rb = riskText(b);
  if (a == null || b == null || a === b) return [ra, rb];
  const under = () => most != null && b > most && parseFloat(rb) <= most * 100 + 1e-9;
  for (let sig = 3; (ra === rb || under()) && sig <= 6; sig += 1) {
    ra = formatPercent(a, { sig });
    rb = formatPercent(b, { sig });
  }
  return [ra, rb];
}

// The chance a stock runs out, and one fewer's: "9.4% chance of running out
// (12 would be 14%)".
export function runoutText(stock) {
  if (!stock || stock.hold == null) return null;
  const withLess = stock.hold >= 1 && stock.runout_one_less != null;
  const [risk, less] = withLess ? distinctRisks(stock.runout, stock.runout_one_less, stock.level != null ? 1 - stock.level : null) : [riskText(stock.runout)];
  let text = `${risk} chance of running out`;
  if (withLess) text += ` (${whole(stock.hold - 1)} would be ${less})`;
  return text;
}

// The record's average rate over the same stretch: "16 (48 failures in
// 216,000 hours)".
export function constantRateText(cr, unit = "") {
  if (!cr || cr.expected == null) return null;
  const u = unit ? ` ${unit}` : "";
  return `${n3(cr.expected)} (${whole(cr.failures)} failure${cr.failures === 1 ? "" : "s"} in ${whole(Math.round(cr.exposure))}${u})`;
}

// The service levels to choose from, as Select options.
export function levelOptions(levels) {
  return levels.map((l) => ({ value: String(l), label: `${Math.round(l * 1000) / 10}%` }));
}
