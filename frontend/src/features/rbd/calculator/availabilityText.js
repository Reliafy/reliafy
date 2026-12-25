// The words and small figures of a repairable diagram's availability answer: percentages, downtime,
// the method line, the window in words, the weakest link, the saved-result line.
import { availabilityPct, downPct, HIGH_AVAILABILITY, pctAt, pctDigits } from "../../../components/availabilityPrecision.js";
import { jobStatusLine } from "../../../rbdRuns.js";
import { unitInText } from "../../../components/unitText.js";
import { formatBound, formatChanceSig, formatCount, formatNumber, formatReadable, roundSig } from "../../../format.js";
import { formatDate } from "../../../dates.js";
import { alikeWords } from "../../../rbdAlike.js";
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

// "39.6 days", "18.2 h": hours down in the diagram's own unit where they are two of it or more, as its lives and
// repairs are read in it; in hours (or minutes) where the unit would make a small fraction of them.
export function downText(hours, unit) {
  const hpu = hoursPerUnit(unit);
  if (!(hpu > 1) || !(hours >= 2 * hpu)) return hoursText(hours);
  return `${formatNumber(hours / hpu, { sig: 3 })} ${unitInText(unit)}`;
}

// The block with the largest share of system downtime (the failure-oriented
// criticality, exact at the long-run availabilities) — the one "weakest link"
// view kept (#313).
// ``groups``: the diagram's alike blocks (rbdAlike.js). A simulation ranks those by chance, so their mean is given.
// Null where every block is in the one group: there is no weakest among them.
export function weakestLink(result, groups = null) {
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
    // Every block in one group: each one's share says nothing of which to look at (32 of them, 10% each).
    // A shared page has no diagram to tell a pair of alike blocks from two that happen to share alike: those are named.
    if (alike.length === shares.size && (alike.length > 3 || groups?.get(String(best.id))?.ids.length === shares.size)) return null;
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
  const group = best && groups?.get(String(best.id));
  if (!group) return best;
  if (group.ids.length === (result.per_node || []).length) return null;
  const share = (result.per_node || []).filter((n) => group.ids.includes(String(n.id))).reduce((a, n) => a + (n.share || 0), 0) / group.ids.length;
  return { id: null, share, simulated: true, alike: group.ids.length, label: alikeWords(group).replace(/^a/, "A") };
}

// How the headline availability was found, for the tag beside it: "exact", "numerical" or "simulated".
export function headlineMethod(result, { simulatedOnly = false, horizonOn = false } = {}) {
  const route = horizonOn ? result.exact?.method?.mission_availability : result.long_run_method?.route;
  if (simulatedOnly || result.availability_basis === "simulation" || ["simulated", "simulation", "refused"].includes(route)) return "simulated";
  return route === "numerical" ? "numerical" : "exact";
}

// The headline availability of a repairable diagram's result and what it's over: { a, over } with how it was
// found (``method``), its simulated range and the simulation's own reading (``played``, simulatedAnswer).
// ``horizonOn``: a horizon was asked for and its figures are exact, so they are the headline.
export function headline(result, unit, windowLabel = null) {
  const exact = result.exact?.status === "ok" ? result.exact : null;
  const fromNow = result.exact?.from === "now" || !!result.current_state;
  const simulatedOnly = result.availability_basis === "simulation";
  const horizonOn = !simulatedOnly && !!windowLabel && exact?.mission_availability != null;
  const played = simulatedOnly ? simulatedAnswer(result, unit, windowLabel) : null;
  const method = headlineMethod(result, { simulatedOnly, horizonOn });
  const base = { played, simulatedOnly, horizonOn, fromNow, method, range: played?.range || null };
  if (played) return { ...base, a: played.a, over: fromNow && !played.longRun ? played.over.replace("the first", "the next") : played.over };
  if (horizonOn) return { ...base, a: exact.mission_availability, over: `${fromNow ? "over the next" : "over the first"} ${windowWords(exact.window, unit, windowLabel)}` };
  return { ...base, a: result.steady_state_availability, over: "in the long run" };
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

// Blocks given a state on the diagram change every figure, so the answer says it, beside the number: "with
// Pump A set as failed", "with 3 blocks set as failed and Pump B set as working". ``blocks``: [{ label, pinned }].
// Null with none set.
export function setBlocksText(blocks) {
  const said = ["failed", "working"].map((state) => {
    const names = (blocks || []).filter((b) => b.pinned === state).map((b) => b.label);
    return names.length ? `${names.length > 2 ? `${names.length} blocks` : names.join(" and ")} set as ${state}` : null;
  }).filter(Boolean);
  return said.length ? `with ${said.join(" and ")}` : null;
}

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

// The running cost in the answer: per unit of time and a year of it, and whether an hour of the
// system down is in it. Null when nothing is priced.
// A rate only the simulation gives is its window's own mean, the start in it: ``over`` is that window, and it has no year.
export function runningCost(costs, hpu, window = null) {
  if (!costs?.priced || costs.cost_rate == null) return null;
  const over = costs.cost_rate_basis === "simulation" && window > 0 ? window : null;
  return {
    rate: costs.cost_rate,
    ...(over ? { over } : {}),
    year: over ? null : hpu && hpu !== 8760 ? (costs.cost_rate * 8760) / hpu : null,
    lost: costs.downtime_cost_rate > 0 ? costs.downtime_cost_rate : null,
  };
}

// The hours down a year (#1139), from the long-run availability only: the first weeks from new, or from now,
// aren't a year's, so a window's availability is never scaled to one (downInWindow says its own hours).
export function downPerYear({ steady, hpu }) {
  if (!hpu || steady == null || !Number.isFinite(steady)) return null;
  return Math.max(0, 1 - steady) * 8760;
}

// The hours down in a window itself, from its availability. Null when the unit isn't a time.
export function downInWindow({ availability, window, hpu }) {
  if (!hpu || availability == null || !Number.isFinite(availability) || !(window > 0)) return null;
  return Math.max(0, 1 - availability) * window * hpu;
}

// The answer of a diagram only the simulation can give (busy repair crews over many blocks, say).
// With no window chosen the long run is asked for: the mean once the start has worn off (``from`` to ``to`` of
// the run, rbd_analysis/settled.py), its first weeks never standing in for it. Returns { a, over, range,
// longRun, window, missing }: ``longRun`` true for that figure; ``missing`` why there's none, when the long run
// was asked for and the figure given is the window's own.
export function simulatedAnswer(result, unit, windowLabel = null) {
  const p = result.has_simulation === false ? null : result.precision;
  const long = windowLabel ? null : result.simulated_long_run;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const n = (v) => formatNumber(v, { sig: 3 });
  const rangeOf = (r) => (r?.lower != null && r.upper != null
    ? formatBound(null, { lower: r.lower, upper: r.upper }, { level: r.confidence || 0.9, fmt: availabilityPct }) || null : null);
  if (long?.settled) {
    return { a: long.availability, over: `in the long run, from ${n(long.from)} to ${n(long.to)}${u} of the simulation`,
             range: rangeOf(long), longRun: true, window: null, missing: null };
  }
  const missing = windowLabel || !p ? null : long
    ? `No figure: it was still changing, ${pctOf(long.earlier)} from ${n(long.from)} to ${n((long.from + long.to) / 2)}${u} of the simulation and ${pctOf(long.later)} from there to ${n(long.to)}${u}`
    : "No figure from this simulation, which covers the start only";
  return { a: p?.window_availability ?? null, over: `over the first ${windowWords(result.t_simulation, unit, windowLabel)}`,
           range: rangeOf(p), longRun: false, window: result.t_simulation, missing };
}

// "How each figure is computed": each figure by the name the page gives it, how it was worked out, and
// RePyability's reason in the reader's words where it's one of the usual ones.
const FIGURES = {
  mean_availability: "Long-run availability", point_availability: "Availability at a time",
  mission_availability: "Average availability over the window", expected_failures: "Expected system failures",
  expected_events: "Each block's failures, repairs and maintenance", expected_cost: "Expected cost",
  first_failure_sf: "Chance of no failure to a time", availability: "Spread from run to run",
};
const HOW = { exact: "exact", numerical: "calculated, not simulated", simulated: "simulated", refused: "not available" };
// "“A”, “B”, “C” and 33 more": a refusal names every block it covers.
const firstFew = (names) => {
  const all = names.split(/, (?=“)/);
  return all.length > 4 ? `${all.slice(0, 3).join(", ")} and ${formatCount(all.length - 3)} more` : names;
};
// The library's usual phrases, each in the reader's words; a reason may join several.
const AT_EACH_MOMENT = { // what the long run is averaged over (averagedOver), in place of LONG_RUN's words
  tests: "The diagram worked out from each block's chance of being up at each moment of the proof-test cycle, then averaged over the cycle",
  calendar: "The diagram worked out from each block's chance of being up at each moment of the replacement calendar, then averaged over it",
};
const LONG_RUN = /The structure function over the components' long-run availabilities, exactly/;
const PHRASES = [
  [/A structure that is not a series follows .* as phases, and the chain of components \[(.*?)\] would have more than the ([\d,]+) states it is followed over(?: \(about [\d,]+\))?/,
    (_, names, most) => `${firstFew(names)} back each other up, and following their lives and repairs exactly takes more than ${most} combinations, too many to work out. The simulation gives it`],
  [/and the exact long-run values come from a Markov chain of the components' states and the repair queue: here it has more than the ([\d,]+) states it can be solved for\.?(?: Simulate the system\.?)?/,
    "and the exact long-run figures need every combination of blocks up, down and waiting: here there are more than $1, too many to work out. The simulation gives them."],
  [/Its Markov chain has more than the ([\d,]+) states it is (?:solved for|followed over)/,
    "There are more than $1 combinations of blocks up and down, too many for the exact chance. The simulation gives it"],
  [LONG_RUN, "The diagram worked out from each block's long-run availability"],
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
// What a result's exact long-run values are averaged over: "tests", "calendar" or null. A result saved before it
// was kept says it by its proof-tested blocks.
export const averagedOver = (result) => result?.long_run_method?.averaged_over
  || (result?.safety?.proof_tested_blocks > 0 ? "tests" : null);
export function plainWhy(reason, over = null) {
  const plain = PHRASES.reduce((text, [re, words]) => text.replace(re, (re === LONG_RUN && AT_EACH_MOMENT[over]) || words), reason || "");
  return said(plain).replace(/\bcomponent(s?)\b/g, "block$1").replace(/\bComponent(s?)\b/g, "Block$1");
}

// The blocks a reason is about, to say after it: " (Pump A, Pump B)". "" where it already names them all.
export function blocksAfter(reason, blocks) {
  const names = (label) => new RegExp(`(?<![\\p{L}\\p{N}])${String(label).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}])`, "u").test(reason || "");
  return blocks?.length && !blocks.every(names) ? ` (${blocks.join(", ")})` : "";
}

// How many repair crews the figure takes there to be, for a diagram of several blocks: { value, note }. A result
// says nothing of crews where there's no limit.
export function crewsTaken(crews, nBlocks) {
  if (!(Math.max(nBlocks, crews?.blocks ?? 0) > 1)) return null;
  if (!crews) return { value: "No limit", note: "no block waits for another's repair" };
  return { value: formatCount(crews.crews), note: crews.limited ? `shared by the ${formatCount(crews.blocks ?? nBlocks)} blocks` : "enough that no repair waits" };
}

// The answer card's crews row, where a failed block can wait for one: the repair work that comes in with
// every block running, in crews kept busy. Null when no repair waits, or the
// work isn't known.
export function crewWork(crews, unit) {
  if (!crews?.limited || !(crews.work > 0)) return null;
  const one = unit ? unitInText(unit).replace(/s$/, "") : "";
  const per = one ? ` ${/^hour/i.test(one) ? "an" : "a"} ${one}` : "";
  const work = formatNumber(crews.work, { sig: 3 });
  return {
    value: `${work} crew${Number(work) === 1 ? "" : "s"} kept busy`,
    note: `with every block running (${formatNumber(crews.failures, { sig: 3 })} failures${per})`,
  };
}

// ``over``: what the long run is averaged over (averagedOver); the other figures' reasons don't change with it.
export function routeLine(key, r = {}, over = null) {
  return { figure: FIGURES[key] || key.replace(/_/g, " "), how: HOW[r.route] || r.route, why: plainWhy(r.reason, over) };
}
