// The quick forecast tool as a sentence (Decisions › Forecasts; forecast plan step 1, Nov 2026).
// "[1] unit, running [12 h a week], over the next [12 months]" (or 60 days, 500 operating hours, 300
// landings: windowOf), then two optional clauses, at least
// one filled in: work on a schedule (a certain count, no model) and a part that fails (the saved-fleet
// engine). Each view asks only its own extra: "each time" and "if it fails" are hours on the Hours
// view, a cost on the Costs view and spares on the Spares view; a value typed in one view is kept in
// the others. The answer updates as you type (POST /api/fleet/quick-forecast); nothing is saved.
// These are the page's pure parts, tested in quickForecast.test.js; drawn by views/ForecastTool.jsx.

import { parseAges } from "./sparesForecast.js";
import { typedNumber } from "./typedNumber.js";
import { expectedTitle, formatBound, formatCount, formatDecimals, formatExpected, formatNumber, formatPercent } from "./format.js";
import { formatDate } from "./dates.js";
import { LEVEL_TEXT } from "./levels.js";
import { lengthUnit } from "./sparesPlan.js";

export const RUNNING = [
  { value: "all", label: "all the time" },
  { value: "day", label: "h a day" },
  { value: "week", label: "h a week" },
];
export const WORK_UNITS = ["hours", "days", "weeks", "months", "years"];
export const EFFECTS = [
  { value: "none", label: "doesn't change the part's life" },
  { value: "replaces", label: "replaces the part" },
  { value: "supports", label: "keeps the part on its life (supporting)" },
];
// A supporting work's what-if (forecast plan step 7): as planned, stretched to another interval, or not done.
export const WHATIFS = [
  { value: "", label: "as planned" },
  { value: "stretch", label: "stretched to…" },
  { value: "drop", label: "not done" },
];
export const HORIZON_OPTIONS = [
  { value: "12", label: "12 months" }, { value: "24", label: "2 years" },
  { value: "36", label: "3 years" }, { value: "60", label: "5 years" },
];
// The window ("Next 60 days", "Next 300 landings"): on the calendar, in operating hours (through the running
// hours) or in the part's own unit (through the use a unit adds a day). The server puts a window in use on
// the calendar at its rate and says so; with no rate it refuses, never assumes.
export const CALENDAR_WINDOW = ["days", "weeks", "months", "years"];
export const HOURS_WINDOW = "operating hours";
export function windowUnits(partUnit = "") {
  const own = partUnit && !isHours(partUnit) && !isCalendar(partUnit) ? [String(partUnit).trim()] : [];
  return [...CALENDAR_WINDOW, HOURS_WINDOW, ...own];
}

export const BLANK_WORK = { name: "", every: "", unit: "hours", effect: "none", onReplace: "restart", hoursEach: "", costEach: "", sparesEach: "", spareName: "",
  impactK: "", grace: "", whatif: "", whatifEvery: "" };
// When the part is replaced (forecast-rules 1.8): restart (age replacement) or keep (block replacement).
export const ON_REPLACE = [
  { value: "restart", label: "Restart its schedule (age replacement)" },
  { value: "keep", label: "Keep its schedule (block replacement)" },
];
export const BLANK = {
  partName: "", units: "1", runPer: "all", runHours: "", horizon: "12", horizonUnit: "months",
  work: null, part: false, ages: "", partUnit: "hours", hoursIfFails: "", costIfFails: "", spareCost: "", usePerDay: "", spares: {},
  budget: "",
};
// The units a typed life (and its age) can be in; hours by default. A saved model brings its own.
export const PART_UNITS = ["hours", "days", "weeks", "months", "years", "cycles", "starts", "km", "miles", "operations"];

const num = (v) => typedNumber(v);
const HOURS = new Set(["h", "hr", "hrs", "hour", "hours", "operating hours", "running hours"]);
const CALENDAR = new Set(["day", "days", "week", "weeks", "month", "months", "year", "years"]);
export const isHours = (unit) => HOURS.has(String(unit || "").trim().toLowerCase());
export const isCalendar = (unit) => CALENDAR.has(String(unit || "").trim().toLowerCase());

// What blocks a calculation, field by field: [{field, text}] (empty: ready). `field` names the input to mark
// and focus (ForecastTool.jsx gives each that id: "ft-<field>"). Calculate is never disabled for these:
// pressed, it says them beside their fields.
export function problems(f, model, unit, view = null) {
  const out = [];
  const add = (field, text) => out.push({ field, text });
  if (!f.work && !f.part) add("add", "Add work on a schedule, or a part that fails.");
  if (!(Number(f.units) >= 1) || !Number.isInteger(Number(f.units))) add("units", "Enter how many units: a whole number, 1 or more.");
  if (f.runPer !== "all") {
    const h = num(f.runHours);
    const most = f.runPer === "day" ? 24 : 168;
    if (!(h > 0)) add("runHours", `Enter the hours it runs a ${f.runPer}, or choose all the time.`);
    else if (h > most) add("runHours", `It can't run more than ${most} h a ${f.runPer}.`);
  }
  if (f.work) {
    if (!(num(f.work.every) > 0)) add("every", "Enter how often the work is done.");
    if (f.work.effect === "replaces" && !f.part) add("effect", "Work that replaces the part needs a part that fails.");
    if (f.work.effect === "supports" && f.part && f.work.impactK !== "" && !(num(f.work.impactK) >= 1)) {
      add("impact", "The impact is × 1 or more: how many times the failure rate while it isn't done.");
    }
    if (f.part && f.work.effect === "supports" && f.work.whatif === "stretch" && !(num(f.work.whatifEvery) > 0)) {
      add("whatifEvery", "Enter the interval to stretch it to.");
    }
  }
  const hu = f.horizonUnit || "months";
  if (!(num(f.horizon) > 0)) add("horizon", "Enter how long the window is: so many days, weeks, months or more.");
  else if (!windowUnits(f.part ? unit : "").includes(hu)) {
    add("horizon", "Give the window in days, weeks, months, years or operating hours, or the part's own unit.");
  }
  if (f.part) {
    if (!model) add("life", "Pick a saved model, or type the distribution's parameters.");
    else if (!unit) add("unit", "Pick the unit of its age and its life.");
    const a = parseAges(f.ages);
    if (a.error && !(ageless(model) && blankAges(f))) add("age", "Enter how old it is now: one age, or one per unit under More options.");
    if (unit && !isHours(unit) && !isCalendar(unit) && !(num(f.usePerDay) > 0)) {
      add("usePerDay", `Enter the ${unit} a unit adds a day.`);
    }
    // The stock question, where it's asked: started (a stock typed, repairable ticked) and without its time.
    const sp = f.spares || {};
    if (view === "spares" && sp.repairable && !(num(sp.turnaround) > 0)) add("turnaround", "Enter how long a repair takes.");
    if (view === "spares" && !sp.repairable && num(sp.stock) != null && !(num(sp.lead_time) > 0)) {
      add("leadTime", "Enter how long a new one takes to arrive.");
    }
  }
  return out;
}

// A constant failure rate from new: its age makes no difference, so it isn't asked for (a failure-free
// time, or a share that never fails, brings it back).
export function ageless(model) {
  return model?.distribution_id === "exponential" && !Object.values(model.extras || {}).some((v) => Number(v) > 0);
}
const blankAges = (f) => String(f.ages ?? "").trim() === "";

// The first thing that blocks a calculation, in words (null: ready).
export function missing(f, model, unit) {
  return problems(f, model, unit)[0]?.text || null;
}

// The request (POST /api/fleet/quick-forecast). `start` (an ISO date): today where the user is.
// The window as the server takes it: months for the four month presets, else {value, unit}.
export function windowOf(f) {
  const hu = f.horizonUnit || "months";
  const v = num(f.horizon);
  if (hu === "months" && HORIZON_OPTIONS.some((o) => Number(o.value) === v)) return { months: v };
  return { window: { value: v, unit: hu === HOURS_WINDOW ? "hours" : hu } };
}

export function requestOf(f, model, unit, start = null) {
  const body = {
    units: Number(f.units), ...windowOf(f),
    running: f.runPer === "all" ? { all_the_time: true } : { hours: num(f.runHours), per: f.runPer },
  };
  if (start) body.start = start;
  // A budget for the window's cost: the chance it's passed (the cost view; totals.cost.budget).
  if (num(f.budget) != null) body.budget = num(f.budget);
  if (f.work) {
    const w = f.work;
    body.work = {
      name: w.name.trim() || "The work", every: num(w.every), unit: w.unit, effect: f.part ? w.effect : "none",
      on_replace: w.onReplace || "restart",
      hours_each: num(w.hoursEach), cost_each: num(w.costEach), spares_each: num(w.sparesEach),
      spare_name: w.spareName.trim() || null,
    };
    if (f.part && w.effect === "supports") {
      body.work.impact_k = num(w.impactK);
      body.work.grace = num(w.grace);
      const stretched = w.whatif === "stretch" && num(w.whatifEvery) > 0 ? { interval: num(w.whatifEvery) } : null;
      body.work.whatif = w.whatif === "drop" ? { drop: true } : stretched;
    }
  }
  if (f.part && model) {
    const ages = ageless(model) && blankAges(f) ? [0] : parseAges(f.ages).ages;
    body.part = {
      distribution_id: model.distribution_id, params: model.params, extras: model.extras || null,
      unit, name: model.name || "The part",
      ...(ages.length === 1 ? { age: ages[0] } : { ages }),
      hours_if_fails: num(f.hoursIfFails), cost_if_fails: num(f.costIfFails), spare_cost: num(f.spareCost),
      use_per_day: num(f.usePerDay),
    };
    if (ages.length > 1) body.units = ages.length;
    // Each length of time goes with its own unit (lead_time_unit…): the server converts.
    const spares = f.spares && Object.entries(f.spares).some(([k, v]) => !k.endsWith("_unit") && v != null && v !== "") ? f.spares : null;
    // One price of a spare: what the hold is worth and what each failure uses.
    if (spares) body.spares = num(f.spareCost) != null ? { ...spares, unit_cost: num(f.spareCost) } : spares;
  }
  return body;
}

const sig = (v, n = 3) => formatNumber(v, { sig: n });
// The likely range in a tile under its label: "$16,313–$196,313 · 90% two-sided".
const rangeOf = (b, fmt) => (b?.interval ? formatBound(b.expected, { lower: b.interval[0], upper: b.interval[1] }, { fmt }) || null : null);
const KIND_WORDS = {
  certain: "From the schedule: no chance involved",
  "worked out": "From the life model, exactly (not simulated)",
  simulated: "Simulated from the life model",
};
export const kindWords = (line) => line.method || KIND_WORDS[line.number] || line.number;

// The view's key in a line and the totals (Hours view → hours; Costs → cost; Spares → spares).
export const viewKey = (view) => (view === "hours" ? "hours" : view === "costs" ? "cost" : "spares");

// The horizon in words: "the next 12 months", "the next 2 years".
export const horizonWords = (months) => {
  const m = Number(months);
  return m % 12 === 0 && m > 12 ? `the next ${m / 12} years` : `the next ${m} months`;
};
// A result's window in words: as given ("the next 300 landings (60 days)"), else its months.
export const windowWords = (out) => out?.window?.text || horizonWords(out?.months);
// The same with its last day: "the next 12 months, to 22 Dec 2027".
export const windowToWords = (out) => windowWords(out) + (out?.end ? `, to ${formatDate(out.end)}` : "");
// A job due the day after the window ends isn't counted in it: said, with its date. Null for none.
export function nextDueText(out) {
  const next = out?.lines?.find((l) => l.owner_kind === "task" && l.next_due)?.next_due;
  return next ? `The next one falls due on ${formatDate(next)}, the day after this forecast ends: it isn’t counted.` : null;
}
// The window as typed, before a result: "the next 60 days".
export function formWindowWords(f) {
  const hu = f.horizonUnit || "months";
  if (hu === "months") return horizonWords(f.horizon);
  const v = typedNumber(f.horizon);
  const one = v === 1 && hu.endsWith("s") ? hu.slice(0, -1) : hu;
  return `the next ${Number.isFinite(v) ? formatDecimals(v) : f.horizon} ${one}`;
}

// What the stock to hold was worked out for, under its title: "10 units · lead time 6 weeks · stock checked every 2 weeks".
export function heldFor(spares, units) {
  const sp = spares || {};
  const span = (key) => {
    const v = num(sp[key]);
    const unit = lengthUnit(sp, key);
    return `${formatDecimals(v)} ${v === 1 ? unit.replace(/s$/, "") : unit}`;
  };
  return [`${formatCount(units)} ${units === 1 ? "unit" : "units"}`,
    sp.repairable ? `back from repair in ${span("turnaround")}` : `lead time ${span("lead_time")}`,
    num(sp.review) > 0 ? `stock checked every ${span("review")}` : null,
    num(sp.per_failure) > 1 ? `${formatCount(num(sp.per_failure))} a failure` : null].filter(Boolean).join(" · ");
}

// A view's figures, as labelled tiles: {tiles [{label, value, hint?}] (at most 4), note (what's missing, or
// null), known, leavesOut[]}. The window goes on the note line under them (windowWords). `money(v)` formats a cost.
export function answerOf(out, view, money = (v) => `$${sig(v, 4)}`) {
  const fail = out.lines.find((l) => l.owner_kind === "failure");
  const work = out.lines.find((l) => l.owner_kind === "task");
  const key = viewKey(view);
  const tiles = [];
  if (key === "spares") {
    const items = out.totals.spares.items || [];
    const leavesOut = out.totals.spares.leaves_out || [];
    if (!items.length) {
      if (work) tiles.push({ label: "Times done", value: sig(work.times.expected) });
      tiles.push({ label: "Spares", value: "None given" });
      return { tiles, note: null, known: false, leavesOut };
    }
    const chance = items.filter((x) => x.number !== "certain");
    const certain = items.filter((x) => x.number === "certain");
    const about = (v) => (v >= 10 ? formatCount(v) : sig(v, 2));
    if (chance.length) {
      const total = chance.reduce((t, x) => t + Number(x.expected || 0), 0);
      const iv = chance.length === 1 ? chance[0].interval : null;
      tiles.push({ label: "Expected spares", value: about(total),
        hint: iv ? formatBound(total, { lower: iv[0], upper: iv[1] }, { fmt: about }) || undefined : undefined });
    }
    for (const x of certain) tiles.push({ label: x.name, value: sig(x.expected), hint: "From the schedule" });
    return { tiles: tiles.slice(0, 4), note: null, known: out.totals.spares.known, leavesOut };
  }
  const t = out.totals[key];
  const fmt = key === "hours" ? (v) => `${sig(v)} h` : money;
  if (!t || t.expected == null) {
    return { tiles, note: key === "hours" ? "No hours given: enter the hours each time or if it fails." : "No costs given: enter the cost each time or if it fails.",
      known: false, leavesOut: t?.leaves_out || [] };
  }
  tiles.push({ label: key === "hours" ? "Expected hours" : "Expected cost", value: fmt(t.expected),
    hint: t.known ? undefined : `Known ${key === "hours" ? "hours" : "costs"} only` });
  if (!fail && work) tiles.push({ label: "Times done", value: sig(work.times.expected) });
  if (fail) {
    const r = rangeOf(t, fmt);
    if (r) tiles.push({ label: "Likely range", value: r });
    const b = key === "cost" ? t.budget : null;
    if (b && b.chance_above != null) {
      tiles.push({ label: `Chance above ${fmt(b.amount)}`, value: formatPercent(b.chance_above), hint: b.method === "worked out" ? "Worked out exactly" : undefined });
    }
    tiles.push({ label: "Failures expected", value: formatExpected(fail.times.expected), title: expectedTitle(fail.times.expected) });
    if (fail.times.probability != null && out.units === 1) {
      tiles.push({ label: "Chance of one or more", value: `${Math.round(fail.times.probability * 100)}%` });
    }
  }
  const budgetNote = key === "cost" && t.budget && t.budget.chance_above == null ? t.budget.note || null : null;
  return { tiles: tiles.slice(0, 4), note: budgetNote, known: t.known, leavesOut: t.leaves_out || [] };
}

// The time with a 90% chance of no failure, from the part's life bound, as a tile:
// "No failure before: month 2 · 90% one-sided". Null without one.
export function noFailureTile(out) {
  const b = out?.no_failure_before;
  if (!b || b.days == null) return null;
  const months = b.days / 30.4375;
  const when = months < 1 ? `${sig(b.days, 2)} days` : `month ${Math.floor(months) + 1}`;
  return { label: `${LEVEL_TEXT} chance of no failure before`, value: when, hint: `${LEVEL_TEXT} one-sided` };
}

// One line's cells for a view: the times and the view's amount, in words.
export function lineCells(line, view, money = (v) => `$${sig(v, 4)}`) {
  const t = line.times || {};
  const times = line.number === "certain" ? sig(t.expected)
    : `${sig(t.expected)} expected${t.interval ? ` (${sig(t.interval[0])} to ${sig(t.interval[1])})` : ""}`;
  const key = viewKey(view);
  const v = line[key];
  const gap = (line.gaps || []).find((g) => g.view === key);
  const fmt = key === "hours" ? (x) => `${sig(x)} h` : key === "cost" ? money : (x) => sig(x);
  const amount = gap ? null : v == null ? null : line.number === "certain" || !v.interval ? fmt(v.expected)
    : `${fmt(v.expected)} (${fmt(v.interval[0])} to ${fmt(v.interval[1])})`;
  return { times, amount, gap: gap ? gap.text : null };
}

// The rows by period for the chart and the table: [{period, work, failures, value, low, high}] for a
// view. The certain work is added to both ends of the part's range in each period.
export function seriesOf(out, view) {
  const key = viewKey(view);
  const engine = out.part?.views;
  const work = out.lines.find((l) => l.owner_kind === "task" && l.number === "certain");
  const sparesEach = work?.spares && work.times.expected ? work.spares.expected / work.times.expected : 0;
  return out.rows.map((r, i) => {
    const eng = key === "hours" ? engine?.hours?.per_period?.[i]?.hours : key === "cost" ? engine?.costs?.per_period?.[i]?.cost
      : out.part?.strategy?.per_period?.[i]?.parts;
    const value = key === "spares" ? r.work * sparesEach + (eng?.expected ?? 0) : r[key] ?? 0;
    // The row's figure is rounded on the server and the engine's mean isn't: what's left over is
    // rounding, not certain work, so it isn't added to the range (it read "$3.24e-6", "−$1.91e-6").
    let certain = value - (eng?.expected ?? 0);
    if (Math.abs(certain) <= 1e-6 * Math.max(1, Math.abs(value))) certain = 0;
    const low = Math.max(0, eng?.interval ? certain + eng.interval[0] : value);
    const high = Math.max(low, eng?.interval ? certain + eng.interval[1] : value);
    return { period: r.period, work: r.work, failures: r.failures, value, low, high };
  });
}

// A what-if beside the answer (supporting work here, or the Explorer's supporting tasks): the view's
// figure as planned and with the change, and the difference. `a`, `b`: {expected} blocks, or null.
export function changeText(a, b, view, money = (v) => `$${sig(v, 4)}`) {
  if (!a || !b || a.expected == null || b.expected == null) return null;
  const fmt = view === "hours" ? (v) => `${sig(v)} h` : view === "costs" ? money : (v) => sig(v);
  const d = b.expected - a.expected;
  const sign = d > 0 ? "+" : d < 0 ? "less " : "";
  return { planned: fmt(a.expected), changed: fmt(b.expected), diff: d === 0 ? "no change" : `${sign}${fmt(Math.abs(d))}` };
}
