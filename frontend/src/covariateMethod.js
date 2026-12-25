// How a changing covariate is applied, said beside an answer (RBD Calculator, #931; Explorer mission
// cards, #939). The server says it once per scheduled block (covariate_schedules, from
// rbd_tvc.info_of): {label, method (proportional hazards: the current value only; accelerated failure
// time or accelerated life: wear carried into the next level), held (values held at the edge of the
// model's data)}. Drawn by components/CovariateMethod.jsx; tested in covariateMethod.test.js.

// The line for one block: "Pump: The changing load_pct is applied as … load_pct 50% is held at 60%, …."
export function methodText(c) {
  const held = (c?.held || []).length ? `${c.method ? " " : ""}${c.held.join("; ")}.` : "";
  return { label: c?.label || "", words: `${c?.method || ""}${held}` };
}

// The blocks that have something to say (a method or a held value), once each.
export function methodLines(schedules) {
  const seen = new Set();
  return (schedules || []).filter((c) => c && (c.method || c.held?.length) && !seen.has(c.label) && seen.add(c.label));
}

// A warning or note that a held line already says beside the answer ("Pump: load_pct goes below 60%, the
// lowest in the model's data, …"): not repeated in the notes or warnings.
export function heldSaidBeside(w, schedules) {
  return (schedules || []).some((c) => c.held?.length > 0 && String(w).startsWith(`${c.label}: `)
    && String(w).includes("the model's data"));
}
