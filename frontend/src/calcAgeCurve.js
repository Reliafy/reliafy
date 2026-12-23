// The Calculator's answer against the age now: R(age + t) / R(age), or 1 less it, for the further time typed, at a
// run of ages. It's how the chance of a failure in the warranty falls with the hours of burn-in before it. Pure,
// tested in calcAgeCurve.test.js; every value is the model's own at those times (the evaluate route's ``at``).

const MOST = 45; // steps: the route takes 50 times at once, and the ages and the ages + t are asked apart
const FIRST = [1 / 16, 1 / 8, 1 / 4, 1 / 2]; // of the first step: early failures fall fastest there
const LADDER = [1, 2, 5];

// Ages from new to about three times the age typed, in round steps ("0, 20, 40 … 540"), the first of them in finer ones.
export function ageGrid(age) {
  if (!(age > 0)) return [];
  const end = 3 * age;
  let ten = Math.floor(Math.log10(end / MOST));
  // A step is 1, 2 or 5 tens, hundredths…, worked out whole and divided once, so 0.3 stays 0.3.
  const steps = (times) => (ten < 0 ? times / 10 ** -ten : times * 10 ** ten);
  let by = LADDER.find((k) => Math.ceil(end / steps(k) - 1e-9) <= MOST);
  if (!by) { ten += 1; by = 1; }
  const n = Math.ceil(end / steps(by) - 1e-9);
  return [0, ...FIRST.map((k) => steps(by) * k), ...Array.from({ length: n }, (_, i) => steps((i + 1) * by))];
}

// ``at``: the model's reliability at the ages; ``after``: at each age + t. null where it can't be said.
export function ageCurve(fn, at, after) {
  return (at || []).map((r, i) => {
    const later = after?.[i];
    if (!(r > 0) || later == null || !Number.isFinite(later)) return null;
    return fn === "ff" ? 1 - later / r : later / r;
  });
}

// The drawing's CSV: a row for each age, a column for each series ({ name, y }), at full precision.
export const ageCsvRows = ({ ages, title, unit = "", series }) => [
  [`Age now${unit ? ` (${unit})` : ""}`, ...series.map((s) => (series.length > 1 ? `${title}: ${s.name}` : title))],
  ...ages.map((a, i) => [a, ...series.map((s) => s.y[i] ?? "")]),
];
