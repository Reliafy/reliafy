// Compare with…: which way round the differences read. The server's are the other diagram less this one (B − A). The
// diagram on the page is the one being changed (a copy with a unit more, or edits beside the saved version), so the
// page says this one less the other: a gain is then a plus. Pure, tested in rbdCompareSides.test.js.
const minus = (v) => (v == null || !Number.isFinite(Number(v)) ? v : Number(v) === 0 ? 0 : -v);

function turned(d) {
  if (!d) return d;
  const out = { ...d };
  for (const k of ["estimate", "exact", "acquisition", "running", "long_run", "window", "average_output", "window_output"]) {
    if (k in out) out[k] = minus(out[k]);
  }
  if ("lower" in out || "upper" in out) Object.assign(out, { lower: minus(d.upper), upper: minus(d.lower) });
  return out;
}

export function thisLessOther(comparison) {
  if (!comparison) return comparison;
  const { differences, output } = comparison;
  return {
    ...comparison,
    ...(differences ? { differences: Object.fromEntries(Object.entries(differences).map(([k, d]) => [k, turned(d)])) } : {}),
    ...(output ? { output: { ...output, difference: turned(output.difference),
      ...(output.chance ? { chance: { ...output.chance, difference: turned(output.chance.difference) } } : {}) } } : {}),
  };
}

// "This diagram less Pump station": what the difference is, by name.
export const lessWords = (nameA, nameB) => `${nameA} less ${nameB}`;
