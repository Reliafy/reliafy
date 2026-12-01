// A part's age now in its life's own unit (get position's `ages`: position_models.ages_now), in words.
// Ages in a measure of use come from the nearest counter in that unit, the asset's included, so a
// counter on an aircraft ages every part in it; the words say which counter and where it is.

const num = (x) => Number(x).toLocaleString("en-AU", { maximumFractionDigits: Math.abs(x) >= 100 ? 0 : 1 });
const unitText = (u) => String(u || "").trim().toLowerCase();

// "1,850 flight hours, on Airframe flight hours (on Survey aircraft)", or the reason there's none.
// `here`: the position's id, so its own counter isn't said to be somewhere else.
export function ageText(row, here = null) {
  if (!row) return "";
  if (row.age == null) return row.reason ? `No age yet: ${row.reason}.` : "";
  const value = `${num(row.age)} ${unitText(row.unit)}`.trim();
  const c = row.counter;
  if (!c) return row.basis === "calendar" ? `${value} since it was fitted` : value;
  const where = c.on && c.on.id !== here ? ` on ${c.on.name}` : "";
  return `${value}, from ${c.name}${where}`;
}

// The counters elsewhere (on a position above, or on the asset it's at) that count this position's
// use, once each: [{id, name, on}]. Its Measurements lists them when it has none of its own.
export function countedFrom(ages, here) {
  const seen = new Map();
  for (const a of ages || []) {
    const c = a?.counter;
    if (c?.id && c.on && c.on.id !== here && !seen.has(c.id)) seen.set(c.id, c);
  }
  return [...seen.values()];
}
