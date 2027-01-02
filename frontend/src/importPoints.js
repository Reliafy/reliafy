// What an RCM worksheet says and an import leaves (Derryn's call: a copy makes no measuring points and
// links no evidence by itself): each check's measuring point, named with its unit and alarm limits in the
// preview, then offered after the import as this position's own. Pure: tested in importPoints.test.js.
import { formatNumber } from "./format.js";

const key = (t) => String(t || "").trim().toLowerCase();
const num = (v) => formatNumber(v, { sig: 6 });

// "HLP-01-DE-VIB, mm/s, alarm above 7.1".
export function pointWords(p) {
  const unit = p.unit ? ` ${p.unit}` : "";
  return [p.name, p.unit && p.alarm_above == null && p.alarm_below == null ? p.unit : null,
    p.alarm_above != null ? `alarm above ${num(p.alarm_above)}${unit}` : null,
    p.alarm_below != null ? `alarm below ${num(p.alarm_below)}${unit}` : null].filter(Boolean).join(", ");
}

// This position's name for a point named after the one the file came from: the words that differ between
// the two positions' names, swapped ("HLP-01-DE-VIB", from “HLP-01 Pump” to “HLP-02 Pump” → "HLP-02-DE-VIB").
// Names that don't match word for word, or a point named for neither, leave it as it is.
export function likeName(name, from, to) {
  const a = String(from || "").trim().split(/\s+/);
  const b = String(to || "").trim().split(/\s+/);
  if (!a[0] || a.length !== b.length) return name;
  return a.reduce((out, word, i) => (word !== b[i] && word.length > 1 ? out.replaceAll(word, b[i]) : out), String(name || ""));
}

// The points the added checks read, one row for each (two checks may read one), with this position's own
// name filled in: [{key, position, name, unit, alarm_above, alarm_below, tasks: [{id, name}]}], values as typed.
export function pointRows(points, from, to) {
  const rows = new Map();
  for (const p of points || []) {
    const at = `${p.position?.id}:${p.name}`;
    if (!rows.has(at)) {
      rows.set(at, { key: at, position: p.position, was: p.name, name: likeName(p.name, from, to), unit: p.unit || "",
        alarm_above: p.alarm_above ?? "", alarm_below: p.alarm_below ?? "", on: true, tasks: [] });
    }
    if (p.task) rows.get(at).tasks.push({ id: p.task_id || null, name: p.task });
  }
  return [...rows.values()];
}

// The point to use when the position has one by that name already, else null (one is added).
export const pointThere = (points, name) => (points || []).find((p) => key(p.name) === key(name)) || null;
