// Add a counter… on an asset's or a position's Summary: a counter in one unit, its
// first reading, and which parts it ages. A part's life in a measure of use (starts, landings) is aged
// on the nearest counter in that unit on its position or above it, so a counter on the asset ages
// every part below it with a life in its unit, except a part with a counter of its own (or one on a
// position between) in that unit, which keeps reading that.

const ALIASES = { hour: "hours", h: "hours", hr: "hours", hrs: "hours", cycle: "cycles", start: "starts",
  landing: "landings", kilometre: "km", kilometres: "km", kilometer: "km", kilometers: "km" };

// One spelling of a unit to compare: "Hours" → "hours", "Start" → "starts".
export function unitKey(unit) {
  const u = String(unit || "").trim().toLowerCase().replace(/\s+/g, " ");
  return ALIASES[u] || u;
}

// The counter's name when none is typed: "Hour meter" for hours, else "Landings counter".
export function counterName(unit) {
  const u = unitKey(unit);
  if (!u) return "";
  return u === "hours" ? "Hour meter" : `${u[0].toUpperCase()}${u.slice(1)} counter`;
}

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

const listNames = (xs, max = 6) => {
  const names = xs.slice(0, max).map((x) => x.name);
  const more = xs.length - names.length;
  if (more > 0) names.push(`${more.toLocaleString("en-AU")} more`);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] || "";
};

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
