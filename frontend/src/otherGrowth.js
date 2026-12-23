// What the other software growth models fitted to the same data say, beside the chosen one: the server's
// `faults.others` (faults left, when 95% are found) and `others` on a release time. Two of them an AIC point
// apart can leave very different numbers of faults. Pure, tested in otherGrowth.test.js.
import { formatNumber } from "./format.js";
import { growthCurve, growthForm } from "./recurrentResults.js";

// "Inflection S-shaped (NHPP)" → "Inflection S-shaped"
export const growthName = (name) => String(name || "").replace(/ \((NHPP|fault count)\)$/, "");

// An AIC against this model's: "AIC +10.3", "AIC −1.47".
export function aicAgainst(delta) {
  if (!Number.isFinite(delta)) return "";
  const v = formatNumber(Math.abs(delta), { sig: 3 });
  return `AIC ${delta === 0 ? "" : delta > 0 ? "+" : "−"}${v}`;
}

// Each model's parameters in the order the server sends them (SurPyval's), by name.
const PARAMS = { goel_okumoto: ["a", "b"], yamada_delayed_s: ["a", "b"], inflection_s: ["a", "b", "psi"], musa_okumoto: ["lambda0", "theta"] };
const formOf = (o) => (PARAMS[o?.id] && o.params?.length === PARAMS[o.id].length
  ? growthForm(o.id, Object.fromEntries(PARAMS[o.id].map((n, i) => [n, o.params[i]]))) : null);

// When ``share`` of all the faults are found: where the curve reaches it (it only rises). null for a model with no total.
function whenFound(form, total, share) {
  if (!form || !(total > 0)) return null;
  const goal = share * total;
  let hi = 1;
  while (form.mcf(hi) < goal) { hi *= 2; if (hi > 1e15) return null; }
  let lo = 0;
  for (let i = 0; i < 80; i++) { const mid = (lo + hi) / 2; if (form.mcf(mid) < goal) lo = mid; else hi = mid; }
  return hi;
}

// The testing that finds ``share`` of all the faults, as the server gives it with its range: 95% on a model
// saved before the others were sent.
export const shareOf = (faults, share) => (faults?.shares || []).find((s) => s.share === share) || faults?.to_share || null;

// The table under the chart: this model and the others fitted to the same data, lowest AIC first.
// [{ id, name, own, aic, left, foundBy, reason }], [] when no other was fitted.
export function growthModels(r, share = 0.95) {
  const f = r?.faults;
  if (!f?.others?.length) return [];
  const rows = f.others.map((o) => ({
    id: o.id, name: growthName(o.name), own: false, aic: o.aic ?? null, left: o.remaining ?? null,
    foundBy: o.remaining == null ? null : whenFound(formOf(o), o.params[0], share) ?? o.found_by ?? null, reason: o.reason || null,
  }));
  const beside = f.others.find((o) => Number.isFinite(o.aic) && Number.isFinite(o.delta));
  const own = { id: r.model?.id, name: growthName(r.model?.name), own: true, aic: beside ? beside.aic - beside.delta : null,
    left: f.remaining ?? null, foundBy: shareOf(f, share)?.at ?? null, reason: null };
  return [own, ...rows].sort((p, q) => (p.aic ?? Infinity) - (q.aic ?? Infinity));
}

// What the chart of a software growth model draws past the end of the test: this model's curve on to where
// ``share`` of the faults are found, that point with its range, and the other models' curves over the same time.
// null for any other model.
const POINTS = 160;
export function growthAhead(r, share = 0.95) {
  const own = growthCurve(r);
  const f = r?.faults;
  if (!own || !(f?.at > 0)) return null;
  const to = shareOf(f, share);
  const rows = growthModels(r, share);
  // As far as anything drawn reaches, but the test itself always fills at least a quarter of the chart.
  const until = Math.min(4 * f.at, 1.04 * Math.max(f.at, to?.at || 0, to?.ci?.[1] || 0, ...rows.map((q) => q.foundBy || 0)));
  const line = (form, from) => {
    const x = Array.from({ length: POINTS + 1 }, (_, i) => from + ((until - from) * i) / POINTS);
    return { x, y: x.map((t) => form.mcf(t)) };
  };
  return {
    at: f.at, until, beyond: line(own, f.at),
    reach: to?.at != null && to.at <= until ? { share: to.share, t: to.at, y: to.share * f.total, ci: to.ci || null } : null,
    others: (f.others || []).map((o) => ({ id: o.id, name: growthName(o.name), form: formOf(o) })).filter((o) => o.form)
      .map(({ form, ...o }) => ({ ...o, ...line(form, 0) })),
  };
}

// A release time's rows: { id, name, aic, time, cost, left }, null where that model has no best time.
export function otherReleases(result) {
  return (result?.others || []).map((o) => ({
    id: o.id, name: growthName(o.name), aic: aicAgainst(o.delta).replace("AIC ", ""), time: o.time ?? null, cost: o.cost ?? null, left: o.left ?? null,
  }));
}
