import { formatCount, formatNumber, formatRange } from "./format.js";
// Compare groups where failures were found at inspections: each unit's failure lies between the age it was last
// seen working and the age it was found failed. One time a row would drop the units never found failed.

// The two columns a dataset's reading gives, { from, to }; null for one time a row, for rows that follow an item
// (its start and stop), and where some rows hold an exact age beside the windows (windowsAside).
export function readingWindows(reading) {
  const r = reading || {};
  return !r.i && !r.x && r.xl && r.xr ? { from: r.xl, to: r.xr } : null;
}

// Exact ages on some rows and windows on the others, compared by its own time column: the server reads both.
export function windowsAside(reading, timeCol) {
  const r = reading || {};
  return !r.i && !!r.x && !!r.xl && !!r.xr && timeCol === r.x;
}

// The age half of a group had failed by, or the inspections it lies between.
export function medianText(g) {
  if (g.median == null) return "not reached";
  return g.median_from == null || g.median_from === g.median ? formatNumber(g.median) : formatRange(g.median_from, g.median);
}

// Rows left out of the answer, said beside it: they're often the units still running, which have no failure age.
export function droppedText(result) {
  const k = result?.rows_dropped || 0;
  if (!k) return null;
  const rows = `${formatCount(k)} row${k === 1 ? "" : "s"} left out`;
  return result.windows ? `${rows}: no group, or an exact age and a window both.`
    : `${rows}: no time, or no group. A unit still running needs the age it has reached, or the group it's in looks worse than it is.`;
}
