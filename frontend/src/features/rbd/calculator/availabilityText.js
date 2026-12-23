// The words and small figures of a repairable diagram's availability answer: percentages, downtime,
// the method line, the window in words, the weakest link, the saved-result line.
import { availabilityPct, downPct, HIGH_AVAILABILITY, pctAt, pctDigits } from "../../../components/availabilityPrecision.js";
import { jobStatusLine } from "../../../rbdRuns.js";
import { unitInText } from "../../../components/unitText.js";
import { formatBound, formatChanceSig, formatCount, formatNumber, formatReadable, roundSig } from "../../../format.js";
import { formatDate } from "../../../dates.js";
import { hoursPerUnit } from "../../../components/rbdModelText.js";
import { downtimeText, upDownSplit } from "../../../rbdCalcText.js";

// "95.12%", "99.97% (down 0.0314%)": an availability to about four significant
// figures, with the downtime above 99.9%; more decimals only when `spread` (a
// difference to show) needs them.
export const pctOf = (v, spread = null) => {
  if (v == null || !Number.isFinite(v)) return "—";
  if (spread != null) return pctAt(v, Math.max(3, pctDigits(spread)));
  return v > HIGH_AVAILABILITY ? `${availabilityPct(v)} (down ${downPct(v)})` : availabilityPct(v);
};

// The chance of no stoppage: as pctOf, and one under 0.0001% reads "< 0.0001%", as an expected count under
// 0.0001 does (format.js, formatExpected), its value in the title (chanceTitle): a year at 73 failures
// expected gave "0.000000000000%".
export const chanceText = (v) => (v > 0 && v < 1e-6 ? "< 0.0001%" : pctOf(v));
export const chanceTitle = (v) => (v > 0 && v < 1e-6 ? `${formatReadable(100 * v)}%` : undefined);

// "106 h", "17.3 min": downtime in hours, small values in minutes (rbdCalcText).
export const hoursText = downtimeText;

// The block with the largest share of system downtime (the failure-oriented
// criticality, exact at the long-run availabilities) — the one "weakest link"
// view kept (#313).
export function weakestLink(result) {
  let best = null;
  const shares = new Map(); // a block's units counted once
  for (const [id, i] of Object.entries(result.importance || {})) {
    // A unit of an n-identical block counts as the block, with the block's share (#1137).
    const block = i?.block?.units > 1 ? i.block : null;
    const share = block ? block.unavailability_criticality : i?.unavailability_criticality;
    if (share == null || !Number.isFinite(share) || share <= 0) continue;
    shares.set(block ? block.id : id, { share, label: block ? block.label : i.label || id });
    if (!best || share > best.share) {
      best = block ? { id: block.id, label: `${block.label} (${block.units} units)`, share } : { id, label: i.label || id, share };
    }
  }
  // Units drawn one by one, all alike: none is weaker than the rest, so no one of them is named alone.
  if (best) {
    const alike = [...shares.values()].filter((x) => Math.abs(x.share - best.share) <= 1e-6 * best.share);
    if (alike.length < 2) return best;
    return { id: null, share: best.share, alike: alike.length,
             label: alike.length <= 3 ? alike.map((x) => x.label).join(", ") : `${formatCount(alike.length)} blocks alike` };
  }
  if (result.has_simulation === false) return best;
  // No exact importance (a simulation-only diagram): the block with the
  // largest simulated share of the system's downtime.
  for (const n of result.per_node || []) {
    const share = n?.share;
    if (share == null || !Number.isFinite(share) || share <= 0) continue;
    if (!best || share > best.share) best = { id: n.id, label: n.label || n.id, share, simulated: true };
  }
  return best;
}

// How the headline availability was found, for the tag beside it: "exact", "numerical" or "simulated".
export function headlineMethod(result, { simulatedOnly = false, horizonOn = false } = {}) {
  const route = horizonOn ? result.exact?.method?.mission_availability : result.long_run_method?.route;
  if (simulatedOnly || result.availability_basis === "simulation" || ["simulated", "simulation", "refused"].includes(route)) return "simulated";
  return route === "numerical" ? "numerical" : "exact";
}

// The word beside a cost or a downtime split: "simulated", or what the headline says of the same route
// ("numerical" or "exact"), long-run or over the window from new.
export function costBasis(basis, result, over = "long_run") {
  if (basis === "simulation") return "simulated";
  const route = over === "window" ? result?.exact?.method?.mission_availability : result?.long_run_method?.route;
  return route === "numerical" ? "numerical" : "exact";
}

// The method, said once (#313): how the figures on the page were found.
export function methodLine(result, exactOk, hasSim) {
  const exact = result.exact || {};
  const m = exact.method || {};
  const word = (r) => (r === "simulated" || r === "simulation" || r === "refused" ? "simulated" : r || null);
  const parts = [];
  const longRun = result.availability_basis === "simulation" ? "simulated" : word(result.long_run_method?.route) || "exact";
  parts.push(`long-run figures ${longRun === "numerical" ? "numerical" : longRun}`);
  if (exactOk) {
    const overTime = [m.curve, m.mission_availability, m.expected_failures, m.downtime].map(word).filter(Boolean);
    const same = overTime.every((r) => r === overTime[0]);
    if (overTime.length) {
      parts.push(same
        ? `A(t), expected failures and downtime ${overTime[0]}`
        : `A(t) ${word(m.curve) || "—"}, expected failures ${word(m.expected_failures) || "—"}, downtime ${word(m.downtime) || "—"}`);
    }
  }
  let tail = "";
  if (hasSim) {
    tail = ` The spread comes from ${result.n_simulations ? formatCount(result.n_simulations) : "the"} Monte-Carlo replications` +
      `${result.quick ? " (a quick estimate)" : ""}.`;
  } else if (!parts.some((p) => p.includes("simulated"))) {
    tail = " No simulation.";
  }
  const s = parts.join("; ");
  return `Method: ${s}.${tail}`;
}

// "Queued — 2 ahead of you, starts in about 40 s. Then about 15 s, up to
// 40 s." / "Running…" while a simulation job is in flight (#286's quote).
export const jobStatusText = jobStatusLine;

// "~3 s" from a quick-run offer's seconds.
export const quickSeconds = (offer) => (offer ? roundSig(Number(offer.seconds), 2) : 3);

// "year", "5 years", "730 hours": the window, in words, after "the first" or "the simulated".
export function windowWords(window, unit, label = null) {
  if (label) return label.replace(/^1 /, "");
  const hpu = hoursPerUnit(unit);
  if (hpu) {
    const years = (window * hpu) / 8760;
    if (years === 1) return "year";
    if (years > 1) return `${formatNumber(years, { sig: 2 })} years`;
  }
  return `${formatNumber(window)}${unit ? ` ${unitInText(unit)}` : ""}`;
}

// A window's downtime and up time: "153 hours" and "8,607 hours", or, for a downtime under an hour,
// "3.75 min" (the 1-hour window once read "6.25e-4 hours down").
export function windowDownUp(window, downtime, unit) {
  const split = upDownSplit(window, downtime);
  const hpu = hoursPerUnit(unit);
  const u = unit ? ` ${unitInText(unit)}` : "";
  const h = hpu ? downtime * hpu : null;
  return { down: h != null && h > 0 && h < 1 ? downtimeText(h) : `${split.down}${u}`, up: `${split.up}${u}` };
}

// The simulation beside an exact headline: its own estimate of the window's availability with its range.
// Null without one (a simulated-only diagram leads with it already).
export function simulatedWindow(result) {
  const p = result?.has_simulation === false ? null : result?.precision;
  const a = p?.simulated_window_availability;
  if (a == null || !Number.isFinite(a)) return null;
  const range = p.lower != null && p.upper != null
    ? formatBound(null, { lower: p.lower, upper: p.upper }, { level: p.confidence || 0.9, fmt: availabilityPct, form: "bracket" }) || null : null;
  return { value: pctOf(a), range, runs: result.n_simulations ? `${formatCount(result.n_simulations)} simulated windows` : null };
}

// How often a simulated window had no downtime at all: "12.4% of 2,000 simulated windows" with its
// lower bound, "none of 2,000 simulated windows"; null for a result from before this was counted.
export function noDowntimeText(risk) {
  const none = risk?.none;
  if (none?.probability == null) return null;
  const of = `of ${formatCount(risk.n_simulations)} simulated windows`;
  if (!none.count) return { value: "None", detail: of };
  const pct = (v) => formatChanceSig(v, { sig: 3 });
  return { value: pct(none.probability), detail: `${of} ${formatBound(null, { lower: none.lower }, { side: "lower", level: none.level, fmt: pct, form: "bracket" })}` };
}

// The blocks' start chances in words (rbd_start_chance on the server): "A 98%" and when they count.
export function startChanceText(sc) {
  const rows = (sc?.blocks || []).filter((b) => b.applies);
  if (!rows.length) return null;
  return {
    blocks: rows.map((b) => `${b.label} ${formatNumber(b.chance * 100, { sig: 4 })}%`).join(", "),
    rule: "counted once, at the start of the window: a block that fails to start goes straight into repair, and after a repair it\u2019s taken to start. The long-run figure doesn\u2019t change.",
  };
}

// The same for the time to the first system failure (Reliability mode): a failed start is a failure at 0.
export function firstFailureStartsText(sc) {
  const found = startChanceText(sc);
  if (!found) return null;
  return `${found.blocks}, counted once, at the start: a block that fails to start is down from 0, and where that stops the system its first failure is at 0`;
}

// "Saved result from 3 Oct 2026" for a cached availability result.
export function savedOn(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Saved result";
  return `Saved result from ${formatDate(d)}`;
}

// The hours down a year (#1139), from the long-run availability: a short window's availability
// (from now, or the first weeks from new) isn't a year's. With no long-run value (a
// simulation-only diagram) the simulated window from new stands in, and from now there's none.
// Null when the unit isn't a time.
// The running cost in the answer: per unit of time and a year of it, and whether an hour of the
// system down is in it. Null when nothing is priced.
export function runningCost(costs, hpu) {
  if (!costs?.priced || costs.cost_rate == null) return null;
  return {
    rate: costs.cost_rate,
    year: hpu && hpu !== 8760 ? (costs.cost_rate * 8760) / hpu : null,
    lost: costs.downtime_cost_rate > 0 ? costs.downtime_cost_rate : null,
  };
}

export function downPerYear({ steady, windowAvailability = null, simulatedOnly = false, fromNow = false, hpu }) {
  if (!hpu) return null;
  let a = steady;
  if (a == null && simulatedOnly && !fromNow) a = windowAvailability;
  if (a == null || !Number.isFinite(a)) return null;
  return Math.max(0, 1 - a) * 8760;
}

// "How each figure is computed": each figure by the name the page gives it, how it was worked out, and
// RePyability's reason in the reader's words where it's one of the usual ones.
const FIGURES = {
  mean_availability: "Long-run availability", point_availability: "Availability at a time",
  mission_availability: "Average availability over the window", expected_failures: "Expected failures",
  expected_events: "Each block's failures, repairs and maintenance", expected_cost: "Expected cost",
  first_failure_sf: "Chance of no failure to a time", availability: "Spread from run to run",
};
const HOW = { exact: "exact", numerical: "calculated, not simulated", simulated: "simulated", refused: "not available" };
// The library's usual phrases, each in the reader's words; a reason may join several.
const PHRASES = [
  [/The structure function over the components' long-run availabilities, exactly/,
    "The diagram worked out from each block's long-run availability"],
  [/, and over each common-cause group's members' joint states \(a Markov chain\)/,
    ", with each common-cause group's blocks also failing together"],
  [/Each component's renewal equation solved on a grid \(to about 1e-7\), and the system exactly at its components' availabilities at each time/,
    "Each block's failures and repairs followed through time (to about 1 part in 10 million), and the diagram worked out from them at each time"],
  [/Each component's expected events from its renewal equation, solved on a grid \(to about 1e-7\), and the system's failures by the time-dependent Birnbaum\/Vesely formula/,
    "Each block's expected failures followed through time (to about 1 part in 10 million). The system's are the failures that come while that block is the one keeping it up (the Birnbaum/Vesely formula)"],
  [/Each common-cause group's members' joint states come from its Markov chain.*$/s,
    "Each common-cause group's blocks are followed together, failing one at a time and by the shared cause."],
  [/A discrete-event simulation of the components' failures, repairs and maintenance\..*$/s,
    "Each run plays out the blocks' failures, repairs and maintenance. The averages don't need it; it gives how much they vary from run to run."],
];
// A sentence that names a Python call ("Estimate it with method='simulate'.") says nothing here.
const CALLS = /\w\([^)\s]*\)|\w='/;
const said = (text) => text.split(/(?<=\.)\s+/).filter((s) => !CALLS.test(s)).join(" ");
export function plainWhy(reason) {
  const plain = PHRASES.reduce((text, [re, words]) => text.replace(re, words), reason || "");
  return said(plain).replace(/\bcomponent(s?)\b/g, "block$1").replace(/\bComponent(s?)\b/g, "Block$1");
}

// The answer card's crews row, where a failed block can wait for one: the repair work that comes in with
// every block running, in crews kept busy, beside the crews there are. Null when no repair waits, or the
// work isn't known.
export function crewWork(crews, unit) {
  if (!crews?.limited || !(crews.work > 0)) return null;
  const per = unit ? ` a ${unitInText(unit).replace(/s$/, "")}` : "";
  const work = formatNumber(crews.work, { sig: 3 });
  return {
    value: `${work} crew${Number(work) === 1 ? "" : "s"} kept busy`,
    note: `with every block running (${formatNumber(crews.failures, { sig: 3 })} failures${per}) · ${formatCount(crews.crews)} ${crews.crews === 1 ? "crew" : "crews"} set`,
  };
}

export function routeLine(key, r = {}) {
  return { figure: FIGURES[key] || key.replace(/_/g, " "), how: HOW[r.route] || r.route, why: plainWhy(r.reason) };
}
