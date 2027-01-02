// Block diagrams side by side (components/DesignsSideBySide.jsx): two or more in one report, or a diagram
// beside others on its Calculator tab. The figures each one's own result leads with, a design a column.
// Nothing is worked out here: every number is the result's own, so the table and the results can't disagree.
import { publicRbdFigures } from "./rbdCalcText.js";
import { formatNumber, formatPercent, formatPercentDecimals } from "./format.js";
import { normalizeUnit } from "./unitConvert.js";

const ROWS = [["answer", "Reliability"], ["mttf", "Mean life (MTTF)"], ["b10", "B10 life"], ["b50", "B50 life"]];

// One non-repairable diagram and its result (``artifact``: { analysis, evaluated_at, graph }) as a design to
// set beside others: { index, name, figures, t, r, time, sf, unit, graph }; null for one with no result.
export function designOf(artifact, name, index) {
  const f = publicRbdFigures(artifact);
  if (!f) return null;
  const { time, system, unit, blife, any_time: anyTime } = artifact.analysis;
  return { index, name, figures: f.figures, t: f.t, r: anyTime || f.t != null ? f.r : null, time: anyTime ? null : time,
    sf: system.sf, unit: unit || "", b50: blife?.b50 ?? null, graph: artifact.graph || null };
}

// The report's diagrams that have a result, ``index`` the section's place in the report. Fewer than two is
// nothing to compare: [].
export function reportDesigns(sections) {
  const out = (sections || []).map((s, i) => (s.collection === "rbds" ? designOf(s.artifact, s.name || "Block diagram", i) : null)).filter(Boolean);
  return out.length > 1 ? out : [];
}

// The table's rows, a design a cell: [{ key, label, cells: [{ value, hint }] }]. A row every design words
// the same ("Reliability over the first 2,000 hours") is headed by those words; else by the plain name, and
// each cell says its own ("over the first 500 hours").
export function designRows(designs) {
  const alike = sameDecimals(designs);
  return ROWS.map(([key, plain]) => {
    const found = designs.map((d) => d.figures.find((f) => f.key === key) || null);
    const labels = new Set(found.filter(Boolean).map((f) => f.label));
    const same = labels.size === 1 ? [...labels][0] : null;
    return { key, label: same || plain, cells: found.map((f, i) => (f ? {
      value: key === "answer" ? alike(f.value, designs[i].r) : f.value,
      hint: [same || !f.label.startsWith(plain) ? "" : f.label.slice(plain.length).replace(/^[\s,]+/, ""), f.hint].filter(Boolean).join(" · "),
    } : { value: "—", hint: "" })) };
  }).filter((row) => row.cells.some((c) => c.value !== "—"));
}

// Reliabilities in one row, to as many decimals as the longest needs, three at most: 89.202% beside 90.702%,
// not 89.2%. One that needs more (99.99994%) keeps its own.
function sameDecimals(designs) {
  const places = (text) => /^\d+(?:\.(\d+))?%$/.exec(text)?.[1]?.length || 0;
  const most = Math.min(3, Math.max(0, ...designs.map((d) => places(d.figures.find((f) => f.key === "answer")?.value || ""))));
  return (text, r) => (r == null || places(text) > most || !/%$/.test(text) ? text : formatPercentDecimals(r, { decimals: most }));
}

export const targetName = (target) => `Target ${formatPercent(target, { sig: 6 })}`;

// A reliability against a target (both fractions): { value: met or not, hint: by how many percentage points }.
export function againstTarget(r, target) {
  if (r == null) return { value: "—", hint: "" };
  const met = r >= target - 1e-12;
  const points = formatNumber(Math.abs(r - target) * 100, { sig: 3 });
  return { value: met ? "✓ Met" : "✕ Not met", hint: `${points} points ${met ? "over" : "short"}` };
}

// Each design's reliability against the diagram's own target. Null with no target, or with no design read at a time.
export function targetRow(designs, target) {
  if (!(target > 0 && target < 1) || !designs.some((d) => d.r != null)) return null;
  return { key: "target", label: targetName(target), cells: designs.map((d) => againstTarget(d.r, target)) };
}

// The target typed on a diagram's Targets or Design tab (graph.tab_settings), as a fraction, for the time
// ``t``: null when none was typed, or it was typed for another time.
export function typedTarget(kept, t) {
  const tab = [kept?.targets, kept?.design].find((x) => x?.target);
  const pct = Number(tab?.target);
  if (!(pct > 0 && pct < 100) || (tab.t && Number(tab.t) !== Number(t))) return null;
  return pct / 100;
}

// How far the chart runs: to where half of the longest-lived design have failed, and past every time asked
// about, so the designs are apart where they're read. Null when they can't share an axis: units that differ, or
// one-shot blocks alone (no time in the answer).
export function designAxis(designs) {
  const units = new Set(designs.map((d) => normalizeUnit(d.unit) || d.unit));
  if (designs.length < 2 || units.size > 1 || designs.some((d) => !d.time?.length)) return null;
  const ends = designs.map((d) => d.time[d.time.length - 1]);
  const most = Math.max(...designs.map((d) => Math.max(d.b50 || 0, (d.t || 0) * 1.5)));
  return { unit: designs[0].unit, to: most > 0 ? Math.min(most, Math.max(...ends)) : Math.max(...ends) };
}
