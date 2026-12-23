// The rows of a repairable model's chart CSVs (the shared chart CSV button:
// Plot's ``csv`` prop). Each is [[header…], [cell…], …] for downloadCsv
// (csv.js): the numbers drawn, rounded as every CSV's are, with the unit and the
// band's level and side in the column names, so the file reads on its own.
import { unitInText } from "./components/unitText.js";
import { csvTime, csvValue as num } from "./csv.js";
import { ciPct } from "./levels.js";
import { duanePoints } from "./recurrentResults.js";

const inUnit = (unit) => {
  const u = unitInText(unit);
  return u ? ` (${u})` : "";
};

// The mean cumulative function: the observed (Nelson) steps with their band,
// then the fitted curve (one per level of a covariate model's first text
// covariate), one row per point, the first column naming the series.
export function mcfCsvRows(r) {
  const obs = r?.mcf?.observed || {};
  const fit = r?.mcf?.fitted || {};
  const groups = r?.mcf?.groups || [];
  const level = ciPct(r);
  const head = ["Series", `Time${inUnit(r?.unit)}`, "Cumulative failures per system (MCF)",
                `${level} two-sided, lower`, `${level} two-sided, upper`];
  const rows = [head];
  (obs.x || []).forEach((x, i) => {
    rows.push(["Failures so far (observed)", csvTime(x), num(obs.mcf?.[i]), num(obs.lower?.[i]), num(obs.upper?.[i])]);
  });
  const fam = r?.family || "nhpp";
  if (fam === "regression" && groups.length) {
    groups.forEach((g) => (g.x || []).forEach((x, i) => rows.push([`Fitted: ${g.label}`, csvTime(x), num(g.mcf?.[i]), "", ""])));
  } else if (fit.x) {
    const label = `Fitted: ${r?.model?.name || "model"}${fit.simulated ? " (simulated)" : ""}`;
    fit.x.forEach((x, i) => rows.push([label, csvTime(x), num(fit.mcf?.[i]), "", ""]));
  }
  return rows;
}

// Each cause's mean cumulative function with its band.
export function causesCsvRows(r) {
  const level = ciPct(r);
  const rows = [["Cause", `Time${inUnit(r?.unit)}`, "Cumulative failures per system (MCF)",
                 `${level} two-sided, lower`, `${level} two-sided, upper`]];
  for (const c of r?.by_cause?.causes || []) {
    (c.mcf?.x || []).forEach((x, i) => {
      rows.push([c.label, csvTime(x), num(c.mcf.mcf?.[i]), num(c.mcf.lower?.[i]), num(c.mcf.upper?.[i])]);
    });
  }
  return rows;
}

// The Calculator's curve: expected failures, the failure rate (ROCOF) or the
// MTBF against time, as drawn. ``fn`` is "N", "rocof" or "mtbf".
export function calcCurveCsvRows({ x, y, fn, unit }) {
  const u = unitInText(unit);
  const per = u ? ` (failures per ${u.replace(/s$/, "")})` : "";
  const label = fn === "rocof" ? `Failure rate (ROCOF)${per}`
    : fn === "mtbf" ? `Mean time between failures${inUnit(unit)}`
      : "Expected failures per system N(t)";
  const rows = [[`Time${inUnit(unit)}`, label]];
  (x || []).forEach((t, i) => rows.push([csvTime(t), num(y?.[i])]));
  return rows;
}

// Each system's chance of running on without a failure, from now.
export function nextFailureCsvRows(r) {
  const nf = r?.next_failure || {};
  const rows = [["System", `Time from now${inUnit(r?.unit)}`, "Chance of no failure yet (0 to 1)"]];
  for (const c of nf.curves || []) {
    (nf.x || []).forEach((t, i) => rows.push([c.system, csvTime(t), num(c.sf?.[i])]));
  }
  return rows;
}

// The Duane plot: the cumulative MTBF against time, the data's points and
// the model's curve.
export function duaneCsvRows(r) {
  const d = duanePoints(r);
  const rows = [["Series", `Time${inUnit(r?.unit)}`, `Cumulative MTBF${inUnit(r?.unit)}`]];
  d.observed.x.forEach((t, i) => rows.push(["The data", csvTime(t), num(d.observed.y[i])]));
  d.fitted.x.forEach((t, i) => rows.push(["The model", csvTime(t), num(d.fitted.y[i])]));
  return rows;
}
