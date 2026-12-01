// A measurement point's readings list (Reliafy Maintenance) keeps readings that
// were struck out or corrected, each with a status: "ok", "correction" (it
// replaces another), "voided" or "replaced" (by a correction).

import { dayOf } from "./dates.js";

const STRUCK = new Set(["voided", "replaced"]);

// The readings that count (for charts): struck-out ones left out.
export function liveReadings(readings) {
  return (readings || []).filter((r) => !STRUCK.has(r.status));
}

export function isStruck(reading) {
  return STRUCK.has(reading.status);
}

// What happened to a reading, in a few words; "" for one as entered.
export function readingStatusText(r, fmt = (d) => d) {
  const why = (text) => (text ? `: ${text}` : "");
  if (r.status === "voided") return `voided ${fmt(r.voided_on)}${why(r.void_reason)}`;
  if (r.status === "replaced") {
    const by = r.replaced_by || {};
    return `corrected ${fmt(r.voided_on)} to ${by.value} on ${by.when && by.when.length > 10 ? by.when : fmt(by.at)}${why(r.void_reason)}`;
  }
  if (r.status === "correction") {
    const was = r.replaces || {};
    return `correction of ${was.value} on ${was.when && was.when.length > 10 ? was.when : fmt(was.at)}${why(r.reason)}`;
  }
  return "";
}

// When a reading was taken, as the server shows it to its precision ("2026-10-19
// 10:14", "2026-10"), falling back to the formatted day for a date-only reading.
export function readingWhen(r, fmt = (d) => d) {
  if (r.when && r.when.length > 10) return r.when;
  if (r.precision === "year" || r.precision === "month") return r.when;
  return fmt(r.on || dayOf(r.at));
}

// "10:14" from a reading known to the minute or finer, for a time input.
export function readingClock(r) {
  return r.when && r.when.length >= 16 ? r.when.slice(11, 16) : "";
}

// What a reading is for, said in its dialog's title (the counter alone wasn't enough: build round 9
// recorded on a counter of another position): "on Rig 2", "on item HP-02", "at Pit 3", or "".
export function readingWhere(point) {
  if (point?.position?.name) return `on ${point.position.name}`;
  if (point?.item?.name) return `on item ${point.item.name}`;
  if (point?.location?.name) return `at ${point.location.name}`;
  return "";
}

// The time box after the date changes: still the time it opened with (untouched), it follows the
// day, now's time today and blank (the day only) on another day, so a past reading never takes
// the time it was typed in. A time the user typed is kept.
export function readingTimeFor(day, today, now, touched, time) {
  if (touched) return time;
  return day === today ? now : "";
}

// What the reading will be stored as, said under the time: "Saved as 16 Sep 2026, 14:30
// Australia/Brisbane time." or "Saved as 16 Sep 2026 with no time of day."
export function readingSavedAs(dayText, time, zone) {
  if (!dayText) return "";
  return time ? `Saved as ${dayText}, ${time} ${zone} time.` : `Saved as ${dayText} with no time of day.`;
}
