// Bounds given a survived age (the Calculator's "Given survived to"). The
// server bounds the conditional reliability R(t | s) itself (life path,
// ``conditional``); the chance of failing and the cumulative hazard over the
// further time are the same bound read the other way round:
// F(t | s) = 1 − R(t | s) and H(t | s) = −ln R(t | s), so the upper bound on
// either is the lower bound on R, and the other way about.

// The functions a survived age can be bounded on this way.
export const CONDITIONAL_BOUNDED = ["sf", "ff", "Hf"];

const FLIP = { lower: "upper", upper: "lower", "two-sided": "two-sided" };

// The bound to ask the server for on R(t | s), to give ``bound`` on ``fn``.
export function reliabilityBoundFor(fn, bound) {
  if (fn === "sf") return bound;
  return FLIP[bound] || bound;
}

// The server's point {reliability, lower, upper} as {value, lower, upper} on ``fn``.
export function conditionalOn(fn, point) {
  if (!point) return null;
  const { reliability: r, lower: lo, upper: hi } = point;
  const num = (v) => (v == null || !Number.isFinite(v) ? null : v);
  if (fn === "sf") return { value: num(r), lower: num(lo), upper: num(hi) };
  if (fn === "ff") {
    return { value: r == null ? null : 1 - r, lower: hi == null ? null : 1 - hi, upper: lo == null ? null : 1 - lo };
  }
  if (fn === "Hf") {
    const h = (v) => (v == null || v <= 0 ? null : -Math.log(v));
    return { value: h(r), lower: hi == null ? null : (hi >= 1 ? 0 : h(hi)), upper: h(lo) };
  }
  return null;
}
