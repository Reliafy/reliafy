// Plain words for an RBD block's models (#314): "λ 5e-7/h · MTTR 8 h" or
// "Weibull · η 4,000 h · β 2" on the block, and the means the block dialog
// echoes under its inputs. Display only: the analysis reads the parameters.
import { formatNumber } from "../format.js";
import { stagesSummary } from "../rbdDegrading.js";
import { jointBlockLine } from "../joint.js";
import { oneShotLine } from "../oneShot.js";
import { wearLine } from "../wear.js";

// "h" for Hours, "d" for Days … ; anything else (Cycles, a custom unit) as typed.
const ABBR = {
  second: "s", seconds: "s", minute: "min", minutes: "min", hour: "h", hours: "h",
  day: "d", days: "d", week: "wk", weeks: "wk", month: "mo", months: "mo", year: "y", years: "y",
};
export function unitAbbr(unit) {
  const key = (unit || "").trim().toLowerCase();
  if (!key) return "";
  return ABBR[key] || key;
}

// The unit a block's life line is written in: the model's own whenever it has
// one (its parameters are in it), else the diagram's.
export function blockUnit(model, rbdUnit) {
  const own = String(model?.unit ?? "").trim();
  return own && !["-", "unit", "units", "unspecified", "none", "n/a"].includes(own.toLowerCase()) ? own : rbdUnit;
}

// Hours in one of the diagram's time units (null for cycles or a custom unit).
const HOURS = {
  s: 1 / 3600, min: 1 / 60, h: 1, d: 24, wk: 168, mo: 730, y: 8760,
};
export function hoursPerUnit(unit) {
  return HOURS[unitAbbr(unit)] ?? null;
}

// Lanczos approximation of the gamma function (for a Weibull's mean).
const G = [
  0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313,
  -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6,
  1.5056327351493116e-7,
];
function gamma(z) {
  if (z < 0.5) return Math.PI / (Math.sin(Math.PI * z) * gamma(1 - z));
  const x = z - 1;
  let a = G[0];
  const t = x + 7.5;
  for (let i = 1; i < 9; i += 1) a += G[i] / (x + i);
  return Math.sqrt(2 * Math.PI) * t ** (x + 0.5) * Math.exp(-t) * a;
}

const param = (model, name) => {
  const p = (model?.params || []).find((q) => q.name === name);
  return p == null ? null : Number(p.value);
};
const distKey = (model) =>
  String(model?.distribution_id || model?.distribution || "").toLowerCase().replace(/[^a-z]/g, "");

// The mean of a plain distribution, or null when it isn't a simple formula.
export function modelMean(model) {
  if (!model || model.kind === "regression") return null;
  const k = distKey(model);
  let m = null;
  if (k === "exponential") {
    const r = param(model, "failure_rate");
    m = r > 0 ? 1 / r : null;
  } else if (k === "weibull") {
    const a = param(model, "alpha");
    const b = param(model, "beta");
    m = a > 0 && b > 0 ? a * gamma(1 + 1 / b) : null;
  } else if (k === "lognormal") {
    const mu = param(model, "mu");
    const s = param(model, "sigma");
    m = mu != null && s != null ? Math.exp(mu + (s * s) / 2) : null;
  } else if (k === "normal") {
    m = param(model, "mu");
  }
  return m != null && Number.isFinite(m) ? m : null;
}

// The median of a lognormal (the "about 12 h" a user usually means), else null.
export function modelMedian(model) {
  if (distKey(model) !== "lognormal") return null;
  const mu = param(model, "mu");
  return mu == null ? null : Math.exp(mu);
}

const GREEK = { alpha: "α", beta: "β", mu: "μ", sigma: "σ", failure_rate: "λ" };
const n3 = (v) => formatNumber(v, { sig: 3 });
const unitOne = (u) => (u.length > 3 ? u.replace(/s$/, "") : u);

// One short line for a non-repairable model: "MTTF 1,000,000 h", "Weibull · η 12,000 h · β 1.6",
// "Lognormal · mean 13.6 h". ``short`` leaves out the "Weibull" its η and β
// already say ("η 12,000 h · β 1.6"), for a block's one line on the canvas.
// A constant rate reads as its mean ("MTBF" on a repairable diagram), which
// engineers take in faster than "λ 1e-6/h"; with no unit set yet it says so.
// On a safety function (``rate``) it reads as the rate, per hour whatever unit
// of time the diagram is in: that's how a data sheet or a safety case gives it.
// The saved model a block's life model links to, by its name now (`names`, the
// diagram's {model id: name}), else the name it was linked with; null for a
// model entered on the block.
export function linkedModelName(model, names = {}) {
  const ref = model && (model.modelId || model.model_id);
  if (!ref || typeof ref !== "string") return null;
  return (names || {})[ref] || model.name || null;
}

// The mean life's name on a block and in its dialog, the same in both: MTBF on a
// repairable diagram (it's repaired and fails again), MTTF on a non-repairable one.
export const meanLifeName = (repairable) => (repairable ? "MTBF" : "MTTF");

// A constant rate as a safety engineer writes it ("3e-6 /h", per hour from any unit of time;
// "2e-4 /demand" from a count), or null: not a constant rate, or no unit to write it per.
export function rateText(model, unit) {
  const u = unitAbbr(unit);
  if (distKey(model) !== "exponential" || modelMean(model) == null || !u) return null;
  const r = param(model, "failure_rate");
  const hours = HOURS[u];
  return `${n3(hours ? r / hours : r)}\u00a0/${hours ? "h" : unitOne(u)}`;
}

export function lifeLine(model, unit, { short = false, repairable = false, rate = false } = {}) {
  if (!model) return "";
  const u = unitAbbr(unit);
  const withU = (v) => `${n3(v)}${u ? ` ${u}` : ""}`;
  // A standby block's unit that is a whole saved diagram (duty/standby pump sets), switched in whole.
  if (model.kind === "subsystem") return `Sub-system · ${model.rbd?.name || "saved RBD"}`;
  if (model.kind === "regression") return `${model.distribution} · covariates`;
  // Covariates left open at its position, set on the block or the diagram (covariate_binding.py).
  if (model.kind === "bound") return `${model.name || "Covariate model"} · covariates set here`;
  if (model.kind === "joint") return jointBlockLine(model, u); // a condition-based unit
  if (model.kind === "per_demand") return oneShotLine(model); // a chance per demand
  if (model.kind === "wear") return wearLine(model); // wear to a limit
  if (model.kind === "degrading") return `Degrading · ${stagesSummary(model)}`; // stages of lower capacity
  if (model.kind === "repairable") return repairableLine(model); // a fitted repairable model (#367)
  const k = distKey(model);
  if (k === "mixture") return model.distribution || "Mixture of failure modes"; // #318
  if (k === "exponential") {
    const r = param(model, "failure_rate");
    if (rate && rateText(model, unit)) return `λ ${rateText(model, unit)}`;
    if (r > 0 && Number.isFinite(r)) {
      // A no-break space keeps the unit with its number when the block wraps.
      return `${meanLifeName(repairable)} ${n3(1 / r)}${u ? `\u00a0${u}` : " · unit not set"}`;
    }
    // "/h", "/cycle": a custom unit per one of it.
    const per = unitOne(u);
    return `λ ${n3(r)}${per ? `/${per}` : ""}`;
  }
  if (k === "weibull") return `${short ? "" : "Weibull · "}η ${withU(param(model, "alpha"))} · β ${n3(param(model, "beta"))}`;
  const mean = modelMean(model);
  if (mean != null) return `${model.distribution} · mean ${withU(mean)}`;
  const ps = (model.params || []).map((p) => `${GREEK[p.name] || p.name} ${n3(p.value)}`).join(" · ");
  return `${model.distribution}${ps ? ` · ${ps}` : ""}`;
}

// A fitted repairable model on a block (#367): "Crow-AMSAA · β 1.8", "ARA · β 2.1", "HPP".
const REPAIRABLE_NAMES = {
  crow_amsaa: "Crow-AMSAA", duane: "Duane", cox_lewis: "Cox-Lewis", hpp: "HPP", ara: "ARA", ari: "ARI",
  g1: "G1 renewal", grp_i: "GRP Kijima I", grp_ii: "GRP Kijima II",
};
export function repairableName(model) {
  return REPAIRABLE_NAMES[model?.form] || "Repairable model";
}
function repairableLine(model) {
  const name = repairableName(model);
  const shapeName = model.form === "duane" || (model.form === "ari" && model.options?.baseline === "duane") ? "alpha"
    : model.form === "cox_lewis" ? null : model.form === "hpp" ? null : "beta";
  const shape = shapeName ? param(model, shapeName) : null;
  if (model.form === "cox_lewis") return `${name} · trend ${n3(param(model, "beta"))}`;
  return shape != null && Number.isFinite(shape) ? `${name} · β ${n3(shape)}` : name;
}

// "MTTR 8 h" from a repair-time model (the distribution's name when its mean
// isn't a simple formula).
export function repairLine(repair, unit) {
  if (!repair) return "";
  const u = unitAbbr(unit);
  const mean = modelMean(repair);
  return mean != null ? `MTTR ${n3(mean)}${u ? ` ${u}` : ""}` : `repair ${repair.distribution}`;
}

// The block's one line: life, then (repairable) its repair.
export function blockLine(data, unit, repairable) {
  const life = lifeLine(data.model, unit, { repairable });
  if (!repairable) return life;
  const rep = data.instant_repair ? "instant repair" : repairLine(data.repair, unit);
  return [life, rep].filter(Boolean).join(" · ");
}
