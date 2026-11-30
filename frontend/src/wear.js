// Wear-process blocks: a part that fails when its measured wear reaches a limit (a liner at 12 mm).
// The block's model is { kind: "wear", process: "gamma" | "wiener", alpha, beta | mu, sigma,
// threshold, y0?, unit, level_unit } (backend/services/rbd_wear.py). Tested in wear.test.js.
import { formatNumber } from "./format.js";

export const isWear = (model) => model?.kind === "wear";

const num = (v) => {
  const t = String(v ?? "").trim();
  if (t === "") return null;
  const x = Number(t);
  return Number.isFinite(x) ? x : null;
};

// The model for typed settings, or { error } in words, or null while incomplete.
export function wearModel({ process = "gamma", a, b, threshold, y0, unit, levelUnit }) {
  const [p1, p2] = process === "wiener" ? ["mu", "sigma"] : ["alpha", "beta"];
  const A = num(a);
  const B = num(b);
  const D = num(threshold);
  const Y = num(y0) ?? 0;
  if (A == null || B == null || D == null) return null;
  if (B <= 0 || (process === "gamma" && A <= 0)) return { error: "Both rates must be above 0." };
  if (!(D > Y)) return { error: "The wear limit must be above a new part's wear." };
  return {
    kind: "wear", source: "params", process, [p1]: A, [p2]: B, threshold: D,
    ...(Y ? { y0: Y } : {}), ...(unit ? { unit } : {}), ...(levelUnit ? { level_unit: levelUnit } : {}),
  };
}

// Mean wear per unit of time: alpha / beta (gamma) or mu (Wiener).
export function meanWear(model) {
  if (!isWear(model)) return null;
  return model.process === "wiener" ? model.mu : model.alpha / model.beta;
}

const one = (unit) => String(unit || "unit of time").toLowerCase().replace(/s$/, "");

// "Wear · 0.3 mm a month · fails at 12 mm" for the canvas.
export function wearLine(model) {
  const u = model.level_unit ? ` ${model.level_unit}` : "";
  const m = meanWear(model);
  return `Wear · ${m == null ? "" : `${formatNumber(m, { sig: 3 })}${u} a ${one(model.unit)} · `}fails at ${formatNumber(model.threshold)}${u}`;
}

// Under the fields: the mean wear and roughly when a new part reaches its limit.
export function wearEcho(model) {
  if (!isWear(model)) return null;
  const m = meanWear(model);
  if (!(m > 0)) return null;
  const u = model.level_unit ? ` ${model.level_unit}` : "";
  const reach = (model.threshold - (model.y0 || 0)) / m;
  return `Wears ${formatNumber(m, { sig: 3 })}${u} a ${one(model.unit)} on average: a new part reaches `
    + `${formatNumber(model.threshold)}${u} after about ${formatNumber(reach, { sig: 3 })} ${String(model.unit || "units").toLowerCase()}.`;
}
