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

// A block pasted at an item and a meter: {values: {cellKey: text}, filled, left}. It fills right and down
// from there. Where the block's first column names the items (their serials, HT-01), each row goes to its own
// item in any order and the figures start at the box pasted into; a heading row over them is dropped. Blank
// cells change nothing; `left` counts the figures with no box to go in (past the last item or meter, a serial
// that isn't here, a meter a feed reads or the item hasn't got).
export function pastedReadings(block, { items, meters, atItem, atMeter }) {
  const bySerial = new Map(items.map((it, i) => [fold(it.serial), i]));
  const named = block.filter((r) => r.length > 1 && bySerial.has(fold(r[0])));
  const isHeading = (r) => !bySerial.has(fold(r[0])) && r.slice(1).every((c) => Number.isNaN(typedNumber(c)) || c === "");
  const bodyRows = named.length ? block.filter((r, i) => !(i === 0 && isHeading(r))) : block;
  const values = {};
  let left = 0;
  bodyRows.forEach((r, i) => {
    const at = named.length ? bySerial.get(fold(r[0])) : atItem + i;
    const item = at === undefined ? null : items[at];
    (named.length ? r.slice(1) : r).forEach((text, j) => {
      if (text === "") return;
      const meter = meters[atMeter + j];
      const cell = item && meter && item.cells[meter.key];
      if (cell && !cell.fed) values[cellKey(item, meter)] = text;
      else left += 1;
    });
  });
  return { values, filled: Object.keys(values).length, left };
}

// What pasting did, in words, or "" when it all went in.
export function pasteText({ filled, left }) {
  if (!left) return "";
  const n = (k, one) => `${k} ${one}${k === 1 ? "" : "s"}`;
  return `${n(filled, "reading")} filled in. ${n(left, "figure")} in what was pasted had no box to go in: past the last item or meter, or on a line whose serial isn't here.`;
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
