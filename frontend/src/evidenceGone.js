// A decision (or a combination's member) holds one piece of evidence, so changing the decision, or using a
// calculation, takes the one before off it. What goes is named: said where it's changed, and left in the
// failure mode's notes and rationale. Pure: tested in evidenceGone.test.js.
import { OUTCOME_LABEL, decisionWithTaskEvidence, isCombination, taskEvidence } from "./rcmWorksheet.js";
import { appendNotes, dateText } from "./rcmIntervals.js";

const KIND = { model: "a life model", strategy_analysis: "an analysis", degradation_model: "a degradation model", report: "a report",
  working: "function notes" };
const keyOf = (e) => (e?.type && e?.id ? `${e.type}:${e.id}` : null);

// What decision `d` (as the read gives it) has linked and `next` (as the server takes it; null: cleared)
// doesn't: [{name, kind, was}], `was` the decision it was for.
export function evidenceGone(d, next) {
  if (!d) return [];
  const kept = new Set([next?.evidence, ...(next?.outcomes || []).map((o) => o.evidence)].map(keyOf).filter(Boolean));
  const out = new Map();
  for (const o of [...(isCombination(d) ? d.outcomes : []), d]) {
    const key = keyOf(o.evidence);
    if (!key || kept.has(key) || out.has(key) || !o.artifact_name) continue;
    out.set(key, { name: o.artifact_name, kind: KIND[o.evidence.type] || "", was: String(OUTCOME_LABEL[o.outcome] || "").toLowerCase() });
  }
  return [...out.values()];
}

// What using a calculation for a task takes off: another analysis linked as its evidence (a life model or a
// report stays linked, and the calculation goes in the notes alone). The same calculation worked out
// before isn't said: its own paragraph is in the notes already. `name`: the new calculation's.
export function calculationReplaces(d, taskId, name) {
  if (taskEvidence(d, taskId)?.type !== "strategy_analysis") return [];
  return evidenceGone(d, decisionWithTaskEvidence(d, taskId, { type: "strategy_analysis", id: " new" })).filter((g) => g.name !== name);
}

// Its lines for the notes: "Evidence until 24 Dec 2026 (run to failure): “HLP-01 seal life”, a life model."
export const goneLines = (gone, date = new Date()) => gone.map((g) => `Evidence until ${dateText(date)}${g.was ? ` (${g.was})` : ""}: “${g.name}”${g.kind ? `, ${g.kind}` : ""}.`);

// The notes with those lines and any others added, each a paragraph.
export const notesWith = (notes, lines) => lines.filter(Boolean).reduce(appendNotes, notes || "");

const names = (gone) => gone.map((g) => `“${g.name}”`).join(" and ");
// After a decision is saved: "“HLP-01 seal life” is no longer its evidence: named in the notes."
export const goneSaid = (gone) => (gone.length ? ` ${names(gone)} ${gone.length === 1 ? "is" : "are"} no longer its evidence: named in the notes.` : "");
// Beside the answer about to be used: "Replaces “HLP-01 seal: cost comparison” as its evidence; the notes keep its name."
export const goesSaid = (gone) => (gone.length ? `Using it replaces ${names(gone)} as the evidence; the notes keep ${gone.length === 1 ? "its name" : "their names"}.` : "");
