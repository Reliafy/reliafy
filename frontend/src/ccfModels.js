// A common-cause group's model, as the group dialog (CcfModal) sets it and the
// backend reads it (backend/services/rbd_ccf_models.py): the beta factor, the
// multiple Greek letter model (groups of three or more), the alpha factors, or
// shocks — outside events at a rate of their own that fail several members at
// once, added to the members' own lives (so the group has no beta; non-repairable
// diagrams only, since a repairable diagram's figures don't follow them yet).
//
// Alpha factors are what common-cause data sources publish: alpha_k is the
// share of the group's failure events that failed exactly k of its n members,
// so a group of n has n of them, adding up to 1. They were counted under a
// testing scheme (staggered, the default, or non-staggered), which counts a
// multiple failure differently. The group keeps the beta they imply, so
// anything that shows a group's beta shows the same share of shared failures.

import { formatDecimals, formatNumber, roundSig } from "./format.js";

// Within this of 1 a rounded table is scaled to 1 (RePyability's tolerance).
export const ALPHA_TOLERANCE = 0.01;

export const methodOf = (g) =>
  (g?.shocks && typeof g.shocks === "object" ? "shocks" : g?.alpha?.length ? "alpha" : g?.mgl?.length ? "mgl" : "beta");

// Shocks "about once every N" (the diagram's unit) as a rate per unit, and back.
export const rateFromEvery = (every) => {
  const n = Number(every);
  return every !== "" && Number.isFinite(n) && n > 0 ? 1 / n : NaN;
};
export const everyFromRate = (rate) => {
  const r = Number(rate);
  return Number.isFinite(r) && r > 0 ? roundSig(1 / r, 6) : null;
};

// Whether a shock group's settings are usable: once every N (above 0), and the
// chance a shock fails each member, a percentage above 0 and at most 100.
// { ok, message }.
export function shocksCheck(every, pctText) {
  if (!Number.isFinite(rateFromEvery(every))) return { ok: false, message: "Say how often a shock comes: once every how long (above 0)." };
  const p = Number(pctText);
  if (pctText === "" || !Number.isFinite(p) || p <= 0 || p > 100) {
    return { ok: false, message: "The chance a shock fails each member is above 0% and at most 100%." };
  }
  return { ok: true, message: null };
}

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
    return { ok: false, sum, message: `They add up to ${formatDecimals(sum, { max: 4 })}; they must add up to 1.` };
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
export function groupWith(group, { beta, basis, mgl = null, alpha = null, testing = "staggered", shocks = null }) {
  const { basis: _b, mgl: _m, alpha: _a, testing: _t, shocks: _s, beta: _beta, ...rest } = group;
  // Shocks split nothing: no beta, no basis.
  if (shocks) return { ...rest, shocks: { rate: Number(shocks.rate), p: Number(shocks.p ?? 1) } };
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
export const methodTag = (g) => ({ alpha: " · alpha factors", mgl: " · MGL", beta: "", shocks: "" })[methodOf(g)];

// The group's row in the list of groups: "β 10% · MGL", or for shocks "Shocks, once every 20,000 hours".
export function groupSummary(g, unitText = "", formatPercent = (v) => `${v}`) {
  if (methodOf(g) === "shocks") {
    const every = everyFromRate(g.shocks.rate);
    const p = Number(g.shocks.p ?? 1);
    return `Shocks, once every ${every == null ? "—" : formatNumber(every, { sig: 6 })}${unitText ? ` ${unitText}` : ""}` +
      (p < 1 ? `, ${formatPercent(p)} each` : "");
  }
  return `β ${formatPercent(g.beta)}${methodTag(g)}${g.basis === "probability" ? " (prob.)" : ""}`;
}

// What a grouped block's chip carries: the group's β, or "shocks".
export const chipValue = (g) => (methodOf(g) === "shocks" ? "shocks" : g.beta);

// A block can be in only one common-cause group (RePyability refuses one in two). When the blocks
// selected for a new group already belong to groups, the builder edits that group instead (FSE-J01):
// ``existing`` the groups they're in, ``members`` the selection joined with those groups' members,
// ``added`` the selected blocks not yet in any of them. Null when none of them is in a group.
export function ccfOverlap(groups, selection) {
  const picked = new Set(selection || []);
  const existing = (groups || []).filter((g) => (g.members || []).some((m) => picked.has(m)));
  if (!existing.length) return null;
  const members = [...new Set([...existing.flatMap((g) => g.members || []), ...(selection || [])])];
  const inGroups = new Set(existing.flatMap((g) => g.members || []));
  return { existing, members, added: (selection || []).filter((m) => !inGroups.has(m)) };
}

// What the dialog says when it edits an existing group rather than adding one: plain words, the
// blocks named. ``label`` turns a block's id into its name.
export function ccfOverlapNotice(overlap, label = (x) => x) {
  if (!overlap) return null;
  const names = (ids) => ids.map(label).join(", ");
  const first = overlap.existing.length === 1
    ? `${names(overlap.existing[0].members || [])} are already a common-cause group, and a block can be in only one group. Saving updates that group`
    : `These blocks are already in ${overlap.existing.length} common-cause groups, and a block can be in only one group. Saving joins them into one group`;
  const added = overlap.added.length ? `, adding ${names(overlap.added)}` : "";
  return `${first}${added}.`;
}
