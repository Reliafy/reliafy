import { counterName, unitKey } from "./addCounter.js";
import { CALENDAR_LIFE_UNITS } from "./lifeUnits.js";
import { typedNumber } from "./typedNumber.js";

// The meters behind a mission's Starting ages, one box each, so a truck's hours go in where they're
// missing. A block already read from a counter takes a reading on it (parts on one meter share a box);
// a block with none gets a counter of its own on its position. Left out: a life in calendar time (its
// fitting date says its age) and a constant failure rate (its age changes nothing). The boxes with no
// reading yet come first; and where two or more parts have no counter, before them all, one meter on
// the whole asset (`whole`, the mission's position) that ages each part with none of its own.

const join = (names, max = 4) => {
  const shown = names.slice(0, max);
  if (names.length > max) shown.push(`${names.length - max} more`);
  return shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown[shown.length - 1]}` : shown[0] || "";
};

// [{key, label, unit, counterId | null, positionId, name (its counter's), last: {value, on} | null, whole?}]
export function readingBoxes(ages, whole = null) {
  const out = new Map();
  for (const r of ages || []) {
    const unit = unitKey(r.unit);
    if (!r.position?.id || !unit || CALENDAR_LIFE_UNITS.includes(unit) || r.constant_rate) continue;
    const key = r.counter?.id || `${r.position.id}:${unit}`;
    const had = out.get(key);
    if (had) { had.parts.push(r.label); continue; }
    out.set(key, { key, parts: [r.label], unit, counterId: r.counter?.id || null, positionId: r.position.id,
      name: r.counter?.name || counterName(unit),
      last: r.counter?.reading != null ? { value: r.counter.reading, on: r.counter.read_on } : null });
  }
  const boxes = [...out.values()].map(({ parts, ...b }) => ({ ...b, label: join(parts) }));
  boxes.sort((a, b) => !!a.last - !!b.last);
  const none = boxes.filter((b) => !b.counterId);
  const units = new Set(none.map((b) => b.unit));
  if (!whole?.id || none.length < 2 || units.size !== 1 || none.some((b) => b.positionId === whole.id)) return boxes;
  const unit = none[0].unit;
  return [{ key: `${whole.id}:${unit}`, label: whole.name, unit, counterId: null, positionId: whole.id, name: counterName(unit),
    last: null, whole: true }, ...boxes];
}

// What was typed: {ready: [{box, value}], bad: Set of keys}.
export function typedReadings(boxes, values) {
  const ready = [], bad = new Set();
  for (const box of boxes) {
    const value = typedNumber(values[box.key] ?? "");
    if (value === null) continue;
    if (Number.isFinite(value) && value >= 0) ready.push({ box, value });
    else bad.add(box.key);
  }
  return { ready, bad };
}

// The parts of a mission flown as today that had no age to read, each taken as new. A constant rate is
// left out: its age changes nothing.
export function noAgeParts(answers) {
  if (answers?.setup?.from !== "today") return [];
  return (answers.start_ages || []).filter((r) => r.age == null && !r.renewed && !r.constant_rate).map((r) => r.label);
}

// Beside the figure, in a few words: "No age recorded: worked out from new" or "No age recorded for 3 of 5 parts".
export function noAgeWords(missing, parts) {
  if (!missing) return "";
  return missing >= parts ? "No ages recorded: worked out from new" : `No age recorded for ${missing} of ${parts} parts, taken as new`;
}
