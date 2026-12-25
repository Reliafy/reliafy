// Add a counter… on an asset's or a position's Summary: a counter in one unit, its
// first reading, and which parts it ages. A part's life in a measure of use (starts, landings) is aged
// on the nearest counter in that unit on its position or above it, so a counter on the asset ages
// every part below it with a life in its unit, except a part with a counter of its own (or one on a
// position between) in that unit, which keeps reading that.

// Hours of running are one clock however they're named (the server's rule too: a flight hours
// counter ages a life in hours, and the other way round).
import { formatCount } from "./format.js";
import { typedNumber } from "./typedNumber.js";
const ALIASES = { hour: "hours", h: "hours", hr: "hours", hrs: "hours", cycle: "cycles", start: "starts",
  landing: "landings", kilometre: "km", kilometres: "km", kilometer: "km", kilometers: "km",
  "flight hours": "hours", "flight hour": "hours", "running hours": "hours", "running hour": "hours",
  "run hours": "hours", "operating hours": "hours", "engine hours": "hours", fh: "hours" };

// One spelling of a unit to compare: "Hours" → "hours", "Start" → "starts".
export function unitKey(unit) {
  const u = String(unit || "").trim().toLowerCase().replace(/\s+/g, " ");
  return ALIASES[u] || u;
}

// The counter's name when none is typed: "Hour meter" for hours, else "Landings counter".
export function counterName(unit) {
  // Named as chosen: "Flight hours counter", though it counts the same clock as hours.
  const raw = String(unit || "").trim().toLowerCase().replace(/\s+/g, " ");
  const u = raw.includes(" ") ? raw : unitKey(unit);
  if (!u) return "";
  return u === "hours" ? "Hour meter" : `${u[0].toUpperCase()}${u.slice(1)} counter`;
}

// "an hours counter", "a landings counter": the article goes by the sound.
export function aCounter(unit) {
  const u = String(unit || "").trim().toLowerCase();
  return `${/^([aeio]|hour|hrs)/.test(u) ? "an" : "a"} ${u} counter`;
}

// What a task by use says where nothing counts its unit, and the button that puts it right. `byDate`:
// its other limit is by the calendar, so it still comes due. `would`: the interval isn't saved yet.
export function counterOfferWords(unit, where, { byDate = false, would = false } = {}) {
  const u = String(unit || "").trim().toLowerCase();
  const so = byDate ? (would ? `its ${u} wouldn't be counted and this would come due by date only` : `its ${u} aren't counted and it comes due by date only`)
    : would ? "this would have no due date" : "it has no due date and won't come up by itself";
  return { why: `No ${u} counter on ${where || "this position"}, so ${so}.`, add: `Add ${aCounter(unit)}…` };
}

// Whether an interval in this unit is counted by use (hours, cycles, km), not by the calendar.
export const byUse = (unit) => !!unitKey(unit) && !CALENDAR.has(unitKey(unit));

// The unit a saved task is counted in that nothing here counts yet (its limits say so), or null.
export const needsCounter = (task) => (task?.next_due ? null : (task?.limits || []).find((l) => l.needs_counter)?.needs_counter || null);

// The positions a new counter in `unit` on `rootKey` would age:
//   rows      the tree's rows (Map key -> {type, kids, ref: {name}})
//   models    [{position_id, unit}]: each position's life model (its unit)
//   counters  [{position_id, unit}]: the counters already there
// → {ages: [{key, name}], own: [{key, name}]} (own: a life in the unit that reads a nearer counter).
export function agedBy({ rootKey, unit, rows, models = [], counters = [] }) {
  const want = unitKey(unit);
  const out = { ages: [], own: [] };
  if (!want || !rows?.get(rootKey)) return out;
  const lives = new Set(models.filter((m) => unitKey(m.unit) === want).map((m) => m.position_id));
  const counted = new Set(counters.filter((c) => unitKey(c.unit) === want).map((c) => c.position_id));
  const walk = (key, covered) => {
    const r = rows.get(key);
    if (!r) return;
    // An asset that's a location (a generator set): its counter ages the positions there.
    if (r.type === "loc") {
      for (const k of r.kids || []) walk(k, covered);
      return;
    }
    if (r.type !== "pos") return;
    const nearer = covered || (key !== rootKey && counted.has(key));
    if (lives.has(key)) (nearer ? out.own : out.ages).push({ key, name: r.ref?.name || "(no name)" });
    for (const k of r.kids || []) walk(k, nearer);
  };
  walk(rootKey, false);
  return out;
}

// The unit a new counter at `rootKey` starts on: the position's own life's, else the one most lives
// below it are in, of those no counter there counts yet. "" when no life says (a calendar life needs no
// counter). `units`: the form's list.
export function startUnit({ rootKey, models = [], counters = [], units }) {
  const counted = new Set(counters.map((c) => unitKey(c.unit)));
  const wanted = models.map((m) => ({ at: m.position_id, unit: String(m.unit || "").trim().toLowerCase() }))
    .map((m) => ({ ...m, unit: units.includes(m.unit) ? m.unit : unitKey(m.unit) }))
    .filter((m) => units.includes(m.unit) && !counted.has(unitKey(m.unit)));
  const own = wanted.find((m) => m.at === rootKey);
  if (own) return own.unit;
  const n = new Map();
  for (const m of wanted) n.set(m.unit, (n.get(m.unit) || 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1])[0]?.[0] || "";
}

const listNames = (xs, max = 6) => {
  const names = xs.slice(0, max).map((x) => x.name);
  const more = xs.length - names.length;
  if (more > 0) names.push(`${formatCount(more)} more`);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] || "";
};

// The lives at or below with no counter in their unit and that this one won't age (gear legs in
// landings under an hours counter): [{unit, names}], so the form can say what else is needed.
export function notAged({ rootKey, unit, rows, models = [], counters = [] }) {
  const want = unitKey(unit);
  const counted = new Set(counters.map((c) => unitKey(c.unit)));
  const byUnit = new Map();
  const keys = new Set();
  const walk = (key) => {
    const r = rows?.get(key);
    if (!r || (r.type !== "pos" && r.type !== "loc")) return;
    if (r.type === "pos") keys.add(key);
    for (const k of r.kids || []) walk(k);
  };
  walk(rootKey);
  for (const m of models) {
    const u = unitKey(m.unit);
    if (!u || u === want || counted.has(u) || CALENDAR.has(u) || !keys.has(m.position_id)) continue;
    const names = byUnit.get(u) || [];
    names.push({ name: rows.get(m.position_id)?.ref?.name || "(no name)" });
    byUnit.set(u, names);
  }
  return [...byUnit.entries()].map(([u, names]) => ({ unit: u, names }));
}
const CALENDAR = new Set(["days", "day", "weeks", "week", "months", "month", "years", "year"]);

// "Engine 1 and Engine 2 (landings) need a landings counter: this one doesn't age them."
export function notAgedLine(left) {
  return left.map(({ unit, names }) => `${listNames(names)} ${names.length === 1 ? "has a life" : "have lives"} in ${unit}: `
    + `this counter doesn't age ${names.length === 1 ? "it" : "them"}; add a ${unit} counter too.`).join(" ");
}

// The line under the unit: what the counter will age, in words.
export function agesLine({ ages, own }, unit, where) {
  const u = unitKey(unit);
  if (!u) return "";
  const lead = ages.length
    ? `It ages ${listNames(ages)}: ${ages.length === 1 ? "its life is" : "their lives are"} in ${u}.`
    : `Nothing at or below ${where} has a life in ${u} yet. Any life model in ${u} added here or below will be aged on it.`;
  const kept = own.length ? ` ${listNames(own)} ${own.length === 1 ? "has" : "have"} a nearer ${u} counter and keep${own.length === 1 ? "s" : ""} reading it.` : "";
  return lead + kept;
}

// The add-counter dialog's First reading (FLT-J02: it had none, so a counter took a second dialog to
// get a value): optional, a value and the day it was read. Blank: no reading (a feed's counter, or one
// read later). → {reading: {value, on} | null, error: text | null, field: "value" | "on" | null}. Saved as the counter's first
// reading event, the same record Record makes.
export function firstReading(typed, on, today = "") {
  const text = String(typed ?? "").trim();
  if (!text) return { reading: null, error: null, field: null };
  const v = typedNumber(text);
  if (v === null || !Number.isFinite(v) || v < 0) {
    return { reading: null, error: "Type a number, 0 or more: 2,900 or 2900 (a decimal takes a point), or leave it blank.", field: "value" };
  }
  if (!on) return { reading: null, error: "Pick the day it was read.", field: "on" };
  if (today && on > today) return { reading: null, error: "The day it was read can't be after today.", field: "on" };
  return { reading: { value: v, on }, error: null, field: null };
}
