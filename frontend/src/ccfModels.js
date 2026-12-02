// A common-cause group's model, as the group dialog (CcfModal) sets it and the
// backend reads it (backend/services/rbd_ccf_models.py): the beta factor, the
// multiple Greek letter model (groups of three or more) or the alpha factors.
//
// Alpha factors are what common-cause data sources publish: alpha_k is the
// share of the group's failure events that failed exactly k of its n members,
// so a group of n has n of them, adding up to 1. They were counted under a
// testing scheme (staggered, the default, or non-staggered), which counts a
// multiple failure differently. The group keeps the beta they imply, so
// anything that shows a group's beta shows the same share of shared failures.

// Within this of 1 a rounded table is scaled to 1 (RePyability's tolerance).
export const ALPHA_TOLERANCE = 0.01;

export const methodOf = (g) => (g?.alpha?.length ? "alpha" : g?.mgl?.length ? "mgl" : "beta");

// A starting table for n members: 95% of events fail one alone, the other 5%
// halving with each extra member. Rounded to 4 decimals, the last taking up the rest.
export function defaultAlphas(n) {
  if (!(n >= 2)) return [];
  const weights = Array.from({ length: n - 1 }, (_, i) => 2 ** -i);
  const sum = weights.reduce((a, b) => a + b, 0);
  const rest = weights.map((w) => Math.round((0.05 * w / sum) * 1e4) / 1e4);
  const first = Math.round((1 - rest.reduce((a, b) => a + b, 0)) * 1e4) / 1e4;
  return [first, ...rest];
}

// Whether n alpha factors are usable: each from 0 to 1, adding up to 1 (to within 1%).
// { ok, sum, message }.
export function alphaCheck(values, n) {
  const nums = (values || []).map((v) => (v === "" || v == null ? NaN : Number(v)));
  if (nums.length !== n) return { ok: false, sum: NaN, message: `A group of ${n} needs ${n} alpha factors.` };
  if (!nums.every((x) => Number.isFinite(x) && x >= 0 && x <= 1)) {
    return { ok: false, sum: NaN, message: "Each alpha factor is a share from 0 to 1." };
  }
  const sum = nums.reduce((a, b) => a + b, 0);
  if (Math.abs(sum - 1) > ALPHA_TOLERANCE) {
    return { ok: false, sum, message: `They add up to ${Number(sum.toFixed(4))}; they must add up to 1.` };
  }
  if (nums[0] >= 1) return { ok: false, sum, message: "With α1 at 1 no failure is shared: there's no common cause." };
  return { ok: true, sum, message: null };
}

// The share of each member's failures that are shared, as the alpha factors
// imply: 1 − α1 counted under staggered testing, 1 − α1 / αt (αt = Σ k·αk)
// under non-staggered. Scaled to add up to 1 first, as the backend does.
export function impliedBeta(values, testing = "staggered") {
  const nums = (values || []).map(Number);
  const sum = nums.reduce((a, b) => a + b, 0);
  if (!(sum > 0)) return NaN;
  const a = nums.map((x) => x / sum);
  if (testing === "non-staggered") {
    const at = a.reduce((t, x, i) => t + (i + 1) * x, 0);
    return 1 - a[0] / at;
  }
  return 1 - a[0];
}

// The group with its model set from the dialog's answer: the basis only when
// it isn't the rate (the default), MGL's letters or the alpha factors (with
// their testing scheme when non-staggered) only for that model.
export function groupWith(group, { beta, basis, mgl = null, alpha = null, testing = "staggered" }) {
  const { basis: _b, mgl: _m, alpha: _a, testing: _t, ...rest } = group;
  const out = { ...rest, beta };
  if (basis === "probability") out.basis = basis;
  if (alpha?.length) {
    out.alpha = alpha.map(Number);
    if (testing === "non-staggered") out.testing = testing;
  } else if (mgl?.length) {
    out.mgl = mgl;
  }
  return out;
}

// The words after β on the group's row: " · MGL", " · alpha factors".
export const methodTag = (g) => ({ alpha: " · alpha factors", mgl: " · MGL", beta: "" })[methodOf(g)];
