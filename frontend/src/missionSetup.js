// A mission's setup and its two answers, in words (the Explorer's Missions tab, 23 Nov 2026).
// Pure functions, tested in missionSetup.test.js; drawn by MissionSetup.jsx, NewMissionPane and
// MissionAnswers.jsx. The answers come from POST /api/rbds/{id}/missions/{mission}/answers
// (backend/services/mission_answers.py).

import { fmt, lengthText, pct } from "./explorerMissions.js";
import { formatDate } from "./dates.js";
import { formatBound, formatCount, formatExpected, roundSig } from "./format.js";

// A mission's clock (Derryn, 23 Nov 2026: "allow a mission to be in operational time as well as
// calendar time"): operating time (a 10-flight-hour sortie: its length and phases in operating units,
// no calendar needed) or calendar time (a start date and days to years, through its duty).
export const CLOCKS = [{ value: "operating", label: "Operating time" }, { value: "calendar", label: "Calendar time" }];
export const OPERATING_UNITS = ["hours", "cycles", "km"];
export const CALENDAR_UNITS = ["days", "weeks", "months", "years"];
export const DEFAULT_SETUP = Object.freeze({ clock: "operating", label: "", start: "now", calendar: { linked: true }, from: "new" });
export const NEW_LENGTH = Object.freeze({ value: "", unit: "hours" });

// A saved setup's clock, as the server reads one saved before the choice (rbd_missions.clock_of):
// calendar where it has a start date, its own duty or a calendar length; else operating.
export function clockOf(saved) {
  if (!saved) return "operating";
  if (saved.clock === "operating" || saved.clock === "calendar") return saved.clock;
  if ((saved.start || "now") !== "now" || (saved.calendar && !saved.calendar.linked) || CALENDAR_UNITS.includes(saved.length?.unit)) return "calendar";
  return "operating";
}

// The length units a clock takes; a length in the other clock's units moves to its first.
export const unitsFor = (clock) => (clock === "calendar" ? CALENDAR_UNITS : OPERATING_UNITS);
export function withClock(v, clock) {
  const units = unitsFor(clock);
  const length = v.length ? { ...v.length, unit: units.includes(v.length.unit) ? v.length.unit : (clock === "calendar" ? "months" : "hours") } : v.length;
  return { ...v, clock, ...(length ? { length } : {}) };
}

const num = (v) => (v === "" || v == null ? NaN : Number(v));

// What's wrong with a setup, per field ({start?, length?, calendar?}); {} when it can be saved.
export function setupErrors(v, { withLength = false } = {}) {
  const out = {};
  if (v?.start !== "now" && !/^\d{4}-\d{2}-\d{2}$/.test(String(v?.start || ""))) out.start = "Pick the day it starts, or Now.";
  if (withLength && v?.length?.unit && !unitsFor(v?.clock || "operating").includes(v.length.unit)) {
    out.length = v?.clock === "calendar" ? "On calendar time, give the length in days, weeks, months or years."
      : "On operating time, give the length in operating hours, cycles or km.";
    return out;
  }
  if (withLength) {
    const n = num(v?.length?.value);
    if (!(n > 0) || !Number.isFinite(n)) out.length = "Enter its length: a number more than 0.";
  }
  if (v?.calendar && v.calendar.linked === false) {
    const h = num(v.calendar.hours_per_day);
    const d = num(v.calendar.days_per_week);
    if (!(h > 0 && h <= 24)) out.calendar = "Hours a day: more than 0, up to 24.";
    else if (!(Number.isInteger(d) && d >= 1 && d <= 7)) out.calendar = "Days a week: a whole number from 1 to 7.";
  }
  return out;
}

// The setup as the API takes it ({start, calendar, from}), numbers as numbers.
export function setupBody(v) {
  const cal = v?.calendar?.linked === false
    ? { hours_per_day: Number(v.calendar.hours_per_day), days_per_week: Number(v.calendar.days_per_week) }
    : { linked: true };
  const label = String(v?.label || "").trim().replace(/\s+/g, " ");
  const renew = [...new Set((v?.renew || []).filter(Boolean))].sort();
  const past = pastBody(v?.stress_so_far);
  return { clock: v?.clock === "calendar" ? "calendar" : "operating", ...(label ? { label } : {}), start: v?.start || "now", calendar: cal,
    from: v?.from === "today" ? "today" : "new", ...(renew.length ? { renew } : {}), ...(past ? { stress_so_far: past } : {}) };
}

// The starting state's stress so far as sent (#906): {block: {key: value}}, blanks left out, a
// number typed as text sent as a number ("75 °C" stays text, the server reads its unit); null for none.
export function pastBody(raw) {
  const out = {};
  for (const [block, vals] of Object.entries(raw || {})) {
    const kept = {};
    for (const [k, x] of Object.entries(vals || {})) {
      const t = String(x ?? "").trim();
      if (!t) continue;
      kept[k] = Number.isFinite(Number(t)) ? Number(t) : t;
    }
    if (Object.keys(kept).length) out[block] = kept;
  }
  return Object.keys(out).length ? out : null;
}

// A saved setup (the API's) as the form edits it.
export function setupForm(saved) {
  if (!saved) return { ...DEFAULT_SETUP };
  const cal = saved.calendar?.linked ? { linked: true }
    : { linked: false, hours_per_day: saved.calendar?.hours_per_day ?? 8, days_per_week: saved.calendar?.days_per_week ?? 5 };
  return { clock: clockOf(saved), label: saved.label || "", start: saved.start || "now", calendar: cal, from: saved.from || "new",
    renew: saved.renew || [], stress_so_far: saved.stress_so_far || {} };
}

export const sameSetup = (a, b) => JSON.stringify(setupBody(a)) === JSON.stringify(setupBody(b));

// The Starting state's what-ifs as Calculate and the answers take them unsaved ({renew, stress_so_far}).
export function whatIfBody(v) {
  const b = setupBody(v);
  return { renew: b.renew || [], stress_so_far: b.stress_so_far || {} };
}
// The same apart from the starting state (New / As today) and its what-ifs (Renew, Stress so far):
// such a change is worked out without saving it.
export function sameButStartingState(a, b) {
  const strip = (v) => {
    const rest = { ...setupBody(v) };
    for (const k of ["from", "renew", "stress_so_far"]) delete rest[k];
    return JSON.stringify(rest);
  };
  return strip(a) === strip(b);
}
// The what-ifs to send: null when they're the saved ones (so a saved result is still kept for the lists).
export function whatIfToSend(shown, saved) {
  const a = whatIfBody(shown);
  return JSON.stringify(a) === JSON.stringify(whatIfBody(saved)) ? null : a;
}

// What the tree option builds: the redundancy sets marked in the tree are kept (k of n, standby);
// only the positions in no set go in series.
export const TREE_HINT = "Redundancy sets marked in the tree are kept (k of n, standby); positions in no set go in series. Rewire its RBD where others back each other up";

// What a new mission can run on, from the tree (graftMissions' rows): each saved, non-repairable
// RBD on this position or one below it ("Pump station RBD · at Pump station"), the position's own
// tree (its redundancy sets kept) when it has positions inside, and its own model in use when it has none (a leaf).
// [{value, label, hint}]: value "rbd:<link id>", "tree" or "model".
export function runsOnOptions(rows, positionKey) {
  const out = [];
  const top = rows?.get(positionKey);
  if (!top) return out;
  const stack = [positionKey];
  while (stack.length) {
    const r = rows.get(stack.pop());
    if (!r || r.type !== "pos") continue;
    for (const l of r.rbds || []) {
      if (!l.rbd || l.rbd.mission_rbd || l.rbd.repairable || l.rbd.network) continue;
      out.push({ value: `rbd:${l.link_id}`, label: l.rbd.name, hint: r.key === positionKey ? "On this position" : `At ${r.ref?.name || "a position below"}` });
    }
    for (const k of [...(r.kids || [])].reverse()) stack.push(k);
  }
  const inside = (top.kids || []).some((k) => rows.get(k)?.type === "pos") || top.inside;
  if (inside) out.push({ value: "tree", label: "Built from its positions", hint: TREE_HINT });
  else if (top.hasModel) out.push({ value: "model", label: "Its model in use", hint: "One block: this position's own life or covariate model" });
  return out;
}

// Whether anything is fitted at the position or inside it (an in-service asset, not a design): a new
// mission there starts "As today", each block at its item's age, rather than new (#990).
export function hasFitted(rows, positionKey) {
  const stack = [positionKey];
  const seen = new Set();
  while (stack.length) {
    const k = stack.pop();
    if (seen.has(k)) continue;
    seen.add(k);
    const r = rows?.get(k);
    if (!r || r.type !== "pos") continue;
    if (r.ref?.item) return true;
    stack.push(...(r.kids || []));
  }
  return false;
}

// The create body's runs-on part, from a runsOnOptions value.
export function runsOnBody(value) {
  if (String(value || "").startsWith("rbd:")) return { linkId: value.slice(4) };
  if (value === "tree") return { tree: true };
  return {};
}

// ---- the two answers, in words --------------------------------------------------------------------

// The mission's length, labelled: "Mission length: 10 flight hours" (on its clock when it has one).
export function lengthLine(clock, length, unit) {
  const len = clock ? missionLength(clock) : lengthText(length, unit);
  return len ? `Mission length: ${len}` : "";
}

// A mission's length on its clock: "10 flight hours"; calendar time "12 months".
export function missionLength(clock) {
  if (!clock) return "";
  if (clock.kind === "calendar" && clock.calendar_length) return `${fmt(clock.calendar_length.value)} ${clock.calendar_length.unit}`;
  return `${fmt(clock.length)} ${clock.label}`;
}

// The chance's figure line: "chance of completing a 10 flight-hour mission" (a 12-month one).
export function chanceOf(clock) {
  if (!clock) return "chance of completing the mission";
  const [n, ...rest] = missionLength(clock).split(" ");
  const words = rest.join(" ");
  const singular = words.endsWith("s") ? words.slice(0, -1) : words;
  return `chance of completing a ${n}-${singular.replace(/ /g, "-")} mission`;
}

// A phase's duration on the mission's clock: operating units as stored; on calendar time, in the
// mission's calendar unit through its duty (`perDay`: the RBD's units a day). {value, unit}.
const DAYS = { days: 1, weeks: 7, months: 365.25 / 12, years: 365.25 };
export function phaseShown(duration, { clock = "operating", perDay = null, calUnit = "days", unit = "", label = "" } = {}) {
  // Blank is blank, never a 0 that looks typed in (a new phase's box read "0" while its duration was
  // still missing, so Calculate refused it and the mission was never worked out).
  const d = duration == null || String(duration).trim() === "" ? NaN : Number(duration);
  if (clock === "calendar" && perDay > 0 && Number.isFinite(d)) return { value: d / perDay / DAYS[calUnit], unit: calUnit };
  return { value: Number.isFinite(d) ? d : null, unit: label || unit };
}
// And back: a duration typed on the calendar, in the RBD's running units (a string, as the editor keeps them).
export function phaseStored(typed, { clock = "operating", perDay = null, calUnit = "days" } = {}) {
  if (clock !== "calendar" || !(perDay > 0) || typed === "" || !Number.isFinite(Number(typed))) return typed;
  return String(roundSig(Number(typed) * DAYS[calUnit] * perDay, 10));
}

// The bound under the chance, in the row form: "≥ 95.2% · 90% one-sided", or why there's none.
export function boundText(chance) {
  const lb = chance?.lower_bound;
  if (lb?.lower != null) return formatBound(chance.value, { lower: lb.lower }, { side: "lower", level: lb.confidence || 0.9, fmt: pct });
  return chance?.bound_note || "";
}

// The range beside the card's figure: "1–4 part failures · 90% two-sided", always with its unit
// and level (never a bare "0", FLT-J08). A range of 0 (both ends 0: most simulated missions have no
// failure) is written once and adds the share of missions with a failure: exact (1 minus the chance)
// when every part failure ends the mission, otherwise the simulated share of missions with a part
// failure, said as simulated so it's never read as the chance's complement.
export function rangeShort(range) {
  if (!range) return "";
  const r = formatBound(null, { lower: range.lower, upper: range.upper }, { level: range.level, fmt: formatExpected, unit: "part failures" });
  if (Number(range.upper) !== 0) return r;
  const p = Number(range.p_any);
  const runs = formatCount(range.runs || 0);
  if (range.p_any_simulated) {
    return `${r} · simulated missions with a part failure: ${p > 0 ? `${pct(p)} of ${runs}` : `0 of ${runs}`}`;
  }
  return `${r} · missions with a failure: ${p > 0 ? pct(p) : `0 of ${runs}`}`;
}

// "1 Dec 2026 to about 1 Dec 2027 · at 8 h a day" (or the start alone when it can't be put on the calendar).
export function calendarText(cal) {
  if (!cal?.start) return "";
  const from = formatDate(cal.start);
  const how = cal.clock?.text ? ` · ${cal.clock.text}` : "";
  return cal.end ? `${from} to about ${formatDate(cal.end)}${how}` : `From ${from}${how}`;
}

// The blocks a mission started as today can renew or give a stress so far (#906, #909): each Starting
// ages row with an age (the answers' start_ages), with the covariates its phases set (the mission's
// covariate rows: [{name, unit, blocks: [{id, key}]}]). [{block, label, age, unit, keys: [{key, name, unit}]}].
export function startBlocks(ageRows, covRows) {
  const keys = new Map();
  for (const row of covRows || []) {
    for (const b of row.blocks || []) {
      const list = keys.get(b.id) || [];
      if (!list.some((k) => k.key === b.key)) {
        list.push({ key: b.key, name: row.name, unit: row.entered_unit || row.unit || "", ...(row.temperature ? { temperature: true } : {}) });
      }
      keys.set(b.id, list);
    }
  }
  return (ageRows || []).filter((r) => r.age != null && Number(r.age) > 0)
    .map((r) => ({ block: r.block, label: r.label, age: Number(r.age), unit: r.unit || "", keys: keys.get(r.block) || [] }));
}

// The builder's As of now with each aged block's stress so far added (#906): {id: {age, stress_so_far}}.
// A block not aged (new or failed) takes none. null stays null.
export function withPast(state, past) {
  const body = pastBody(past);
  if (!state || !body) return state;
  const out = {};
  for (const [id, s] of Object.entries(state)) out[id] = body[id] && Number(s?.age) > 0 ? { ...s, stress_so_far: body[id] } : s;
  return out;
}

// As today, beside the figure: the blocks taken as new because no age could be read (MNE-RED-01),
// "" for none. Renewed blocks are a what-if, not a missing age, so they aren't listed.
export function takenAsNewText(answers) {
  if (answers?.setup?.from !== "today") return "";
  const rows = (answers.start_ages || []).filter((r) => r.age == null && !r.renewed);
  if (!rows.length) return "";
  const names = rows.slice(0, 6).map((r) => r.label).join(", ") + (rows.length > 6 ? ` and ${rows.length - 6} more` : "");
  return `Taken as new, with no age to read: ${names}. Starting ages says why for each.`;
}

// The "What it assumed" line on where the blocks start (FLT-J08): never "at their items' ages" for a
// block taken as new; those are named.
export function startLine(answers) {
  const setup = answers?.setup || {};
  if (setup.from !== "today") return "Every block starts new.";
  if (setup.no_ages) return "As today, but no block has an age to read, so every block starts new.";
  const rows = (answers.start_ages || []).filter((r) => r.age == null && !r.renewed);
  if (!rows.length) return "Blocks start at their items' ages today.";
  const names = rows.slice(0, 6).map((r) => r.label).join(", ") + (rows.length > 6 ? ` and ${rows.length - 6} more` : "");
  return `Blocks start at their items' ages today, except ${names}: taken as new, with no age to read.`;
}

// How the answers were worked out in a few words, beside the folded line that says it all: how many
// phases, and what its blocks start from.
export function assumedShort(answers) {
  const n = answers?.phases || 1;
  const setup = answers?.setup || {};
  const from = setup.from !== "today" || setup.no_ages ? "every block from new"
    : (answers.start_ages || []).some((r) => r.age == null && !r.renewed) ? "from today's ages where there are any" : "from today's ages";
  return `${n} phase${n === 1 ? "" : "s"}, ${from}`;
}

// What the answers assumed, without the line naming the blocks that start new: Starting ages lists
// each of them, with why, right above it.
export function assumedLines(answers) {
  const listed = answers?.setup?.from === "today" && (answers.start_ages || []).length > 0;
  return (answers?.assumed || []).filter((a) => !(listed && String(a).startsWith("Starts new, with no age to read")));
}

// A built item's Starting state in a design mission's Built items table (FLT-J02): "As today" only
// where some block had an age to read; with none, its figure is the from-new one, said. With some, how
// many of its parts had none and were taken as new.
export function builtStartLabel(row) {
  if (row?.message) return row.message;
  if (row?.start !== "today") return "New";
  if (row.no_ages) return "From new (no ages recorded)";
  const n = row.taken_as_new?.length || 0;
  return n ? `As today, ${n} of ${row.parts} parts taken as new (no age recorded)` : "As today";
}

// The Built items rows as the table shows them: the lowest chance first, then those worked out with a
// part taken as new (their figure isn't the item's own yet), then those with no figure.
export function builtOrder(items) {
  const rank = (r) => (r.chance == null ? 2 : r.taken_as_new?.length || r.no_ages ? 1 : 0);
  return [...(items || [])].sort((a, b) => rank(a) - rank(b) || (a.chance ?? 0) - (b.chance ?? 0));
}

// On a new mission's form, on a design with items built from it: that each of them gets it too, by serial.
export function builtToo(serials) {
  const n = serials?.length || 0;
  if (!n) return "";
  const names = n > 6 ? `${serials.slice(0, 4).join(", ")} and ${n - 4} more` : n === 1 ? serials[0] : `${serials.slice(0, -1).join(", ")} and ${serials[n - 1]}`;
  return n === 1 ? `The item built from it, ${names}, gets this mission too, from its own ages.`
    : `The ${n} items built from it, ${names}, each get this mission too, each from its own ages.`;
}

// Beside All N together: which of them count parts with no age recorded as new, or that it takes the
// items to fail independently.
export function togetherLabel(together) {
  const names = together?.taken_as_new || [];
  if (!names.length) return "Independent";
  const shown = names.slice(0, 4).join(", ") + (names.length > 4 ? ` and ${names.length - 4} more` : "");
  return `Counts ${shown} with parts taken as new (no age recorded)`;
}

// Whether a mission is out of date (a position's model in use changed since it was built), from
// whichever read says so: the last Calculate, its answers or its own detail. The editor shows the
// same Out of date card and Refresh the answers do, so the figure is never read as current
// (SYS-HND-01). null when up to date.
export function missionStale({ result = null, answers = null, detail = null } = {}) {
  for (const s of [result?.out_of_date, answers?.out_of_date, detail?.summary?.out_of_date]) {
    if (s?.blocks?.length) return s;
  }
  return null;
}
