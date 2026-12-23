import { formatDay } from "./dates.js";
import { formatDecimals } from "./format.js";

// A part's age now in its life's own unit (get position's `ages`: position_models.ages_now), in words.
// Ages in a measure of use come from the nearest counter in that unit, the asset's included, so a
// counter on an aircraft ages every part in it; the words say which counter and where it is.

const num = (x) => formatDecimals(x, { max: Math.abs(x) >= 100 ? 0 : 1 });
const unitText = (u) => String(u || "").trim().toLowerCase();

// "1,850 flight hours, on Airframe flight hours (on Survey aircraft)", or the reason there's none.
// Read some days ago, it says the age is projected from that reading: "2,626 hours, projected by its
// operating plan from Hours (2,610 hours on 1 Dec 2026)", so it doesn't look like a different number.
// `here`: the position's id, so its own counter isn't said to be somewhere else.
export function ageText(row, here = null) {
  if (!row) return "";
  if (row.age == null) {
    // Nothing fitted here, but a counter counts its use: the age its missions start from.
    const taken = row.mission_age;
    if (taken?.age != null && taken.counter) {
      const at = taken.counter.on && taken.counter.on.id !== here ? ` on ${taken.counter.on.name}` : "";
      return `${`${num(taken.age)} ${unitText(row.unit)}`.trim()}, from ${taken.counter.name}${at}. Nothing is fitted here, so it's counted from that counter's 0.`;
    }
    return row.reason ? `No age yet: ${row.reason}.` : "";
  }
  const unit = unitText(row.unit);
  const value = `${num(row.age)} ${unit}`.trim();
  const c = row.counter;
  if (!c) return row.basis === "calendar" ? `${value} since it was fitted` : value;
  const where = c.on && c.on.id !== here ? ` on ${c.on.name}` : "";
  const p = row.projected;
  if (p && c.reading != null && c.read_on) {
    const how = p.by === "plan" ? "by its operating plan" : "at its usual rate";
    return `${value}, projected ${how} from ${c.name}${where} (${`${num(c.reading)} ${unit}`.trim()} on ${formatDay(c.read_on)})`;
  }
  return `${value}, from ${c.name}${where}`;
}

// The counters elsewhere (on a position above, or on the asset it's at) that count this position's
// use, once each: [{id, name, on}]. Its Measurements lists them when it has none of its own.
export function countedFrom(ages, here) {
  const seen = new Map();
  for (const a of ages || []) {
    const c = a?.counter || a?.mission_age?.counter;
    if (c?.id && c.on && c.on.id !== here && !seen.has(c.id)) seen.set(c.id, c);
  }
  return [...seen.values()];
}
