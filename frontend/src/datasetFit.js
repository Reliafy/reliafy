import { formatCount } from "./format.js";
// What a dataset can be fitted with, from its tags (#261), usual fit first:
// the Data list's row menu. A dataset stands alone: every fit takes this one
// dataset, condition and life included (its life data with its measurements,
// or one table holding both).
export function fitOptions(d) {
  const id = encodeURIComponent(d.id);
  const t = d.tags || [];
  if (t.includes("Repairable")) return [{ label: "Repairable model", to: `/models/recurrent/new?dataset=${id}` }];
  const label = timeVarying(d) ? `Non-repairable model ${CHANGING}`
    : t.includes("Covariates") ? "Non-repairable model with covariates" : "Non-repairable model";
  const life = { label, to: `/models/new?dataset=${id}` };
  const degradation = { label: "Degradation model", to: `/models/degradation/new?dataset=${id}` };
  if (t.includes("Measurements") && t.includes("Non-repairable")) {
    return [{ label: "Condition and life model", to: `/models/joint/new?dataset=${id}` }, life, degradation];
  }
  if (t.includes("Measurements")) return [degradation];
  return [life];
}

// A covariate model is one kind however it is fitted (Derryn, 22 Nov 2026); the note is about the data.
const CHANGING = "with covariates (readings that change over time)";

// Start and stop rows (or a timeline) whose covariates change over a unit's
// life: its tag, or the page's profile finding start and stop columns.
const timeVarying = (d) => (d.tags || []).includes("Time-varying covariates")
  || d.profile?.repeated_units?.kind === "time_varying";

// The dataset page's main action and, when the data suits two fits, a
// second one: { primary: { label, to }, secondary: { label, to } | null }.
// Condition and life when the dataset holds its units' lives with their
// readings; a non-repairable fit with covariates that change over time for
// start and stop rows (several rows per unit, so they look like readings,
// but each row is a stretch of life with a failure flag); the repairable or
// degradation fit when the rows are unit histories; otherwise a model.
export function datasetActions(ds, parts = datasetParts(ds)) {
  const id = encodeURIComponent(ds.id);
  const t = ds.tags || [];
  const life = (label) => ({ label, to: `/models/new?dataset=${id}` });
  const degradation = { label: "Fit a degradation model", to: `/models/degradation/new?dataset=${id}` };
  if (parts.life && (parts.measurements || parts.combined)) {
    return { primary: { label: "Fit a condition and life model", to: `/models/joint/new?dataset=${id}` }, secondary: null };
  }
  const kind = ds.profile?.repeated_units?.kind;
  if (timeVarying(ds) && !parts.readingsOnly) {
    // Readings in the same table (a Measurements tag) can also be modelled
    // as degradation: offered second.
    return { primary: life(`Fit a non-repairable model ${CHANGING}`), secondary: t.includes("Measurements") ? degradation : null };
  }
  // By its reading too: one system's failures with no item column are repairable data, with no repeated ids to go by.
  if (kind === "recurrent" || (t.includes("Repairable") && !parts.readingsOnly)) {
    return { primary: { label: "Fit a repairable model", to: `/models/recurrent/new?dataset=${id}` }, secondary: null };
  }
  // Readings on a grid can also hold life data (a status column, a
  // Non-repairable tag): the non-repairable fit is always offered then,
  // and first where the dataset is kept read as lives (its status column chosen).
  if (kind === "degradation" && ds.reading?.c && !ds.reading.guessed && !t.includes("Measurements")) {
    return { primary: life("Fit a non-repairable model"), secondary: degradation };
  }
  if (kind === "degradation" || parts.readingsOnly) {
    return { primary: degradation, secondary: t.includes("Non-repairable") ? life("Fit a non-repairable model") : null };
  }
  return { primary: life("Fit a model"), secondary: null };
}

// The saved datasets a "new model" flow can use, from their tags: each flow
// offers only these. Datasets with no tags field (an older server) are kept.
//   life        Non-repairable model (with or without covariates)
//   repairable  Repairable model
//   accelerated accelerated-life model: lifetimes with a stress covariate
//   degradation readings: a measurements part, or a table of readings
//   joint       condition and life: life data with measurements (or one
//               table holding both)
const USABLE = {
  life: (t) => t.includes("Non-repairable"),
  // Several rows for the same item, with times that don't run on (each since the one before): the
  // repairable fit offers to add them up (recurrentMapping.looksLikeGaps).
  repairable: (t, d) => t.includes("Repairable") || !!d.same_items,
  accelerated: (t) => t.includes("Non-repairable") && t.includes("Covariates"),
  degradation: (t) => t.includes("Measurements"),
  joint: (t) => t.includes("Measurements") && t.includes("Non-repairable"),
};

export function usableFor(kind, d) {
  if (!Array.isArray(d?.tags)) return true;
  const rule = USABLE[kind];
  return rule ? rule(d.tags, d) : true;
}

export const usableDatasets = (kind, datasets) => (datasets || []).filter((d) => usableFor(kind, d));

// ---- The two parts of a dataset, as its page shows them ---------------------
// A dataset holds one table (its life data, or readings alone) and, when
// added, its measurements. The page shows two tabs either way: the part a
// dataset lacks is an empty tab that says how to add it.
//   life          { columns, preview, n_rows, … } of the life data, or null
//   measurements  the same for the readings, or null
//   readingsOnly  the one table is readings (no life data yet)
//   combined      the one table holds both (the server offers a split)
export function datasetParts(d) {
  if (!d) return { life: null, measurements: null, readingsOnly: false, combined: false };
  const t = d.tags || [];
  const table = {
    columns: d.preview_columns || (d.columns || []).map((c) => c.name),
    preview: d.preview || [], n_rows: d.n_rows ?? 0, n_columns: d.n_columns ?? (d.columns || []).length,
    dtypes: d.dtypes, blanks: d.blanks, values: d.values, whole: d.whole, years: d.years, n_unique: d.n_unique,
    types: Object.fromEntries((d.columns || []).map((c) => [c.name, c.dtype])),
  };
  if (d.measurements) {
    const m = d.measurements;
    return {
      life: table,
      measurements: {
        columns: m.preview_columns || (m.columns || []).map((c) => c.name),
        preview: m.preview || [], n_rows: m.n_rows ?? 0, n_columns: m.n_columns ?? (m.columns || []).length,
        dtypes: m.dtypes, blanks: m.blanks, values: m.values, whole: m.whole, years: m.years, n_unique: m.n_unique,
        types: Object.fromEntries((m.columns || []).map((c) => [c.name, c.dtype])),
      },
      readingsOnly: false, combined: false,
    };
  }
  const readingsOnly = t.includes("Measurements") && !t.includes("Non-repairable") && !t.includes("Repairable");
  if (readingsOnly) return { life: null, measurements: table, readingsOnly: true, combined: false };
  return { life: table, measurements: null, readingsOnly: false, combined: !!d.profile?.split };
}

// The page's headline count: "40 rows · 4 columns · 314 readings".
export function datasetMeta(d) {
  const parts = datasetParts(d);
  const n = (x) => formatCount(x ?? 0);
  const words = [];
  if (parts.life) words.push(`${n(parts.life.n_rows)} row${parts.life.n_rows === 1 ? "" : "s"} · ${n(parts.life.n_columns)} column${parts.life.n_columns === 1 ? "" : "s"}`);
  if (parts.measurements) words.push(`${n(parts.measurements.n_rows)} reading${parts.measurements.n_rows === 1 ? "" : "s"}`);
  return words.join(" · ");
}

// The one sentence the split notice says about a combined table.
export function splitText(plan) {
  if (!plan) return "";
  const n = (x) => formatCount(x ?? 0);
  let text = `This table holds life data and readings together: ${n(plan.n_units)} unit${plan.n_units === 1 ? "" : "s"}, `
    + `${n(plan.n_readings)} reading${plan.n_readings === 1 ? "" : "s"}. `
    + `Split it into Life data (${[plan.unit, plan.age, plan.censor, ...(plan.life_columns || [])].join(", ")}) `
    + `and Measurements (${[plan.unit, plan.age, ...(plan.measurement_columns || [])].join(", ")})?`;
  if (plan.n_without_outcome > 0) {
    text += ` ${n(plan.n_without_outcome)} unit${plan.n_without_outcome === 1 ? " has" : "s have"} no outcome flag and would be left out of the life data.`;
  }
  return text;
}

// A life fit from rows about the same item (the server's same_items): what the rows are, in a line,
// or null. Each row is read as a unit of its own, which is right only when every repair is as new.
export function sameItemsText(d) {
  const s = d?.same_items;
  if (!s) return null;
  return s.item ? `All ${formatCount(s.rows)} rows are ${s.item}` : `${formatCount(s.rows)} rows are about ${formatCount(s.items)} items`;
}
