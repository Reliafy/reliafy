// Two columns pasted from a spreadsheet, as [{ t, y }] (strings, as typed): tabs, commas, semicolons or spaces
// between them, a heading row or a blank line left out. Null when it isn't two numbers on every row (a single
// value goes into its own box as usual).
export function pairsIn(text) {
  const lines = String(text ?? "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const cells = lines.map((l) => l.split(/[\t,;]+|\s+/).map((c) => c.trim()).filter((c) => c !== ""));
  const isPair = (c) => c.length === 2 && c.every((v) => Number.isFinite(Number(v)));
  const rows = cells.length > 1 && !isPair(cells[0]) && isPair(cells[1]) ? cells.slice(1) : cells;
  return rows.length && rows.every(isPair) ? rows.map(([t, y]) => ({ t, y })) : null;
}
