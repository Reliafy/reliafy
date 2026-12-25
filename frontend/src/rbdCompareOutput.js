// What two compared repairable diagrams deliver, for Compare with… where either one's blocks have
// capacities (result.output, backend/services/rbd_compare_output.py): the table's columns, a row a
// design and this one's less the other's (rbdCompareSides.js turns the server's differences), as labelled numbers. Pure, tested in rbdCompareOutput.test.js.
import { formatChanceSig, formatCount, formatNumber } from "./format.js";
import { pctAt, pointsAt } from "./components/availabilityPrecision.js";
import { periodName } from "./rbdDowntimeRisk.js";
import { levelPct } from "./levels.js";

const NONE = "—";
const chance = (v) => formatChanceSig(v, { sig: 3 });
const ofWhat = (d) => (d?.against == null ? null : `of ${formatNumber(d.against)}${d.unit ? ` ${d.unit}` : ""} ${d.of === "demand" ? "demand" : "full output"}`);
const amount = (v, unit) => (v == null ? NONE : `${formatNumber(v, { sig: 4 })}${unit ? ` ${unit}` : ""}`);
const change = (v, unit) => (v == null ? NONE : `${v > 0 ? "+" : v < 0 ? "−" : ""}${amount(Math.abs(v), unit)}`);

// null where neither design has capacities. ``windowText``: "the first 1 year".
export function compareOutput(comparison, { hoursPerUnit = null, windowText = "the window" } = {}) {
  const o = comparison?.output;
  if (!o || !(o.a || o.b)) return null;
  const c = o.chance;
  const name = c ? periodName(c.period, hoursPerUnit) : null;
  const unit = (o.a || o.b).unit || "";
  const columns = [
    { label: "Production availability", tip: "The share of the demand (of the full output with no demand set) delivered in the long run: an hour at half output counts as half. Exact" },
    { label: `Over ${windowText}`, tip: `The same share over ${windowText} from new. Exact` },
    { label: "Average output", tip: "What the long-run share comes to" },
    c && { label: `Chance a ${name.one} falls below ${formatNumber(c.target, { sig: 4 })}%, by output`,
           tip: `The share of ${formatCount(c.n_simulations)} simulated ${name.many} that deliver less than that, with its ${levelPct(c.level)} one-sided bound` },
  ].filter(Boolean);
  const row = (d, p) => [
    { value: d?.long_run == null ? NONE : pctAt(d.long_run, 3), note: ofWhat(d) },
    { value: d?.window == null ? NONE : pctAt(d.window, 3) },
    { value: amount(d?.average_output, d?.unit) },
    c && { value: p ? chance(p.probability) : NONE, note: p ? `≤ ${chance(p.upper)}` : null },
  ].filter(Boolean);
  const points = (v) => (v == null ? NONE : `${pointsAt(v, 3)} points`);
  const d = o.difference || {};
  const gap = c?.difference;
  const both = !!(o.a && o.b);
  return {
    columns,
    a: row(o.a, c?.a),
    b: row(o.b, c?.b),
    diff: [
      { value: points(d.long_run) },
      { value: points(d.window) },
      { value: change(d.average_output, unit) },
      c && { value: gap ? `${pointsAt(gap.estimate, 2)} points` : NONE,
             note: gap && gap.lower != null ? `${pointsAt(gap.lower, 2)} to ${pointsAt(gap.upper, 2)}` : null },
    ].filter(Boolean),
    notes: [
      both && !o.same_basis && o.a.against != null && o.b.against != null
        && "The two shares are of different amounts, so their difference is given as output.",
      !both && `Only design ${o.a ? "A" : "B"} has capacities on its blocks.`,
      o.a?.note && `Design A: ${o.a.note}.`,
      o.b?.note && `Design B: ${o.b.note}.`,
      c && `The chance is counted on ${formatCount(c.n_simulations)} simulated ${name.many} of each design, the same ones for the blocks they share, against ${c.target_from === "a" ? "this diagram’s" : "the other diagram’s"} target`
        + `${gap ? `; its difference has a ${levelPct(gap.confidence)} two-sided range` : ""}.`,
    ].filter(Boolean).map((t) => t.replace(/\.\.$/, ".")),
  };
}
