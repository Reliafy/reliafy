import { ungroup, typedNumber } from "./typedNumber.js";

// The design's Readings table (ItemReadings.jsx): every built item's meters, the items down and the meters
// across, typed or pasted from a spreadsheet. Pure functions; what's saved is checked by the server
// (backend/maintenance/item_readings.py).

// A cell's key: the item and the meter.
export const cellKey = (item, meter) => `${item.top_position_id}|${meter.key}`;

// Text copied from a spreadsheet as rows of cells, or null for one value (the box takes it itself).
export function pasteBlock(text) {
  const lines = String(text ?? "").replace(/\r\n?/g, "\n").replace(/\n+$/, "").split("\n");
  const rows = lines.map((l) => l.split("\t").map((c) => c.trim()));
  return rows.length > 1 || rows[0].length > 1 ? rows : null;
}

const fold = (s) => String(s ?? "").trim().toLowerCase();

// A heading as a meter's name: "Engine (h)", "Engine hours" and "Engine" are one.
const USE = "(?:running |operating |flight |engine )?(?:hours?|hrs?|h|km|kilometres|kilometers|cycles?|starts?|landings?)(?: meter| run)?|reading|meter|smu";
const bareName = (s) => fold(s).replace(/[([].*$/, "").replace(/[,:]\s*[^,:]*$/, "").trim();
const lessUse = (s) => s.replace(new RegExp(`[\\s_-]+(?:${USE})$`), "").trim();

// Which meter each heading of a pasted block names: [meter or null, …] by column, or null when none of them
// names one. Two meters of one part (its hours and its starts) are told apart by the unit in the heading.
export function headingMeters(row, meters) {
  const named = (row || []).map((text) => {
    const whole = fold(text), bare = bareName(text);
    const at = (want) => meters.filter((m) => (m.whole ? "whole item" : fold(m.name)) === want);
    const found = [whole, bare, lessUse(bare)].map((w) => (w ? at(w) : [])).find((l) => l.length) || [];
    return found.length > 1 ? found.find((m) => whole.includes(fold(m.unit))) || null : found[0] || null;
  });
  return named.some(Boolean) ? named : null;
}

// A block pasted at an item and a meter: {values: {cellKey: text}, filled, left, unread}. It fills right and
// down from there. Where the block's first column names the items (their serials, HT-01), each row goes to its
// own item in any order. Where its first row names the meters, each column goes to its own, in any order and
// wherever it was pasted: a sheet keeps its parts in its own order, and a figure under another part's heading
// is a wrong age nobody sees. With no heading that names one, the figures start at the box pasted into (and
// `unread` says a heading row was there). Blank cells change nothing; `left` counts the figures with no box to
// go in (past the last item or meter, a serial or a heading that isn't here, a meter a feed reads or the item
// hasn't got).
export function pastedReadings(block, { items, meters, atItem, atMeter }) {
  const bySerial = new Map(items.map((it, i) => [fold(it.serial), i]));
  const named = block.some((r) => r.length > 1 && bySerial.has(fold(r[0])));
  const words = (r) => r.every((c) => c === "" || Number.isNaN(typedNumber(c)));
  const hasHeading = block.length > 1 && !bySerial.has(fold(block[0][0])) && words(named ? block[0].slice(1) : block[0]) && block[0].some((c) => c !== "");
  const heads = hasHeading ? headingMeters(named ? block[0].slice(1) : block[0], meters) : null;
  const values = {};
  let left = 0;
  (hasHeading ? block.slice(1) : block).forEach((r, i) => {
    const at = named ? bySerial.get(fold(r[0])) : atItem + i;
    const item = at === undefined ? null : items[at];
    (named ? r.slice(1) : r).forEach((text, j) => {
      if (text === "") return;
      const meter = heads ? heads[j] : meters[atMeter + j];
      const cell = item && meter && item.cells[meter.key];
      if (cell && !cell.fed) values[cellKey(item, meter)] = text;
      else left += 1;
    });
  });
  return { values, filled: Object.keys(values).length, left, unread: hasHeading && !heads && (named ? block[0].length > 2 : block[0].length > 1) };
}

// What pasting did, in words, or "" when it all went where it said.
export function pasteText({ filled, left, unread = false }) {
  const n = (k, one) => `${k} ${one}${k === 1 ? "" : "s"}`;
  const out = [];
  if (left) out.push(`${n(filled, "reading")} filled in. ${n(left, "figure")} in what was pasted had no box to go in: past the last item or meter, or under a heading or beside a serial that isn't here.`);
  if (unread) out.push("None of the headings pasted is a meter here, so the figures went in from left to right: check each is under its own.");
  return out.join(" ");
}

// The day every reading in the table was taken, or null when they differ: said once, not in every box.
export function readOn(items) {
  const days = new Set((items || []).flatMap((it) => Object.values(it.cells).filter((c) => c.value != null).map((c) => c.on)));
  return days.size === 1 ? [...days][0] : null;
}

// What was typed: {ready: [{key, position_id, unit, value}], bad: Set of keys}.
export function typedCells(table, values) {
  const ready = [], bad = new Set();
  for (const item of table?.items || []) {
    for (const meter of table.meters) {
      const key = cellKey(item, meter), cell = item.cells[meter.key];
      if (!cell || cell.fed) continue;
      const value = typedNumber(ungroup(values[key] ?? ""));
      if (value === null) continue;
      if (Number.isFinite(value) && value >= 0) ready.push({ key, position_id: cell.position_id, unit: meter.unit, value });
      else bad.add(key);
    }
  }
  return { ready, bad };
}

// The server's problems by cell: {cellKey: text}.
export function problemsByCell(table, problems) {
  const at = {};
  for (const item of table?.items || []) {
    for (const meter of table.meters) {
      const pid = item.cells[meter.key]?.position_id;
      const p = pid && (problems || []).find((x) => x.position_id === pid && x.unit === meter.unit);
      if (p) at[cellKey(item, meter)] = p.text;
    }
  }
  return at;
}
