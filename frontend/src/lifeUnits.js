// The units a life is counted in, and the counters that count them: one list, so a life entered in
// landings always has a landings counter to read. A life model reads a counter in
// its own unit (a starts life reads a starts counter, never a cycles one); a calendar life (months)
// needs no counter, so counters offer the use units only, plus the throughput ones a task may count.

// Measures of use: what a counter counts and a life may be in.
export const USE_UNITS = ["hours", "flight hours", "landings", "starts", "cycles", "km"];
// Calendar time: a life may be in it; nothing to count.
export const CALENDAR_LIFE_UNITS = ["days", "weeks", "months", "years"];
// A life model's units (the Enter parameters form): use first, then the calendar.
export const LIFE_UNITS = [...USE_UNITS, ...CALENDAR_LIFE_UNITS];
// A counter's units (Add a measuring point, Add a counter): every use unit a life may be in, then
// throughput counted for tasks.
export const COUNTER_UNITS = [...USE_UNITS, "tonnes", "litres"];

// A saved unit as the list spells it ("Hours" → "hours", "Flight Hours" → "flight hours"), or ""
// when it isn't one of them.
export function listedUnit(unit, list = LIFE_UNITS) {
  const u = String(unit || "").trim().toLowerCase().replace(/\s+/g, " ");
  return list.includes(u) ? u : "";
}

// A unit list as a picker shows it: "hours" reads "running hours" (hours the part runs, not the
// clock), so it isn't taken for calendar time; the value saved stays "hours". `[{value, label}]`.
export const UNIT_LABELS = { hours: "running hours" };
export function unitChoices(list) {
  return list.map((u) => ({ value: u, label: UNIT_LABELS[u] || u }));
}

// A unit as words: "hours" reads "running hours" (UNIT_LABELS), the rest as they are.
export const unitWordsOf = (unit) => UNIT_LABELS[unit] || unit;

// The measure a counter counts, as the life list spells it. The server keeps a flight hours counter's
// unit as "hours" (one clock to ages), so one named for flight hours ("Airframe flight hours") reads as
// flight hours: a new life on that aircraft then starts in flight hours, not running hours.
export function counterClock(point) {
  const u = listedUnit(point?.unit);
  return u === "hours" && /flight/i.test(String(point?.name || "")) ? "flight hours" : u;
}
