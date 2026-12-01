// A life model typed in (Add a life model…, Enter parameters…): where its numbers come from, kept
// with the model as its notes and shown as its Source (planning #1013), and why Save is off.

export const ENTERED_SOURCES = [
  { value: "Supplier's figure", label: "Supplier's figure" },
  { value: "Handbook", label: "Handbook" },
  { value: "Our estimate", label: "Our estimate" },
];

// The notes saved: "Supplier's figure: Data sheet DS-200", the choice alone, or "" for neither.
export function enteredNotes(source, ref = "") {
  const s = String(source || "").trim();
  const r = String(ref || "").trim();
  if (!s) return r;
  return r ? `${s}: ${r}` : s;
}

// What's missing before a typed-in model can be saved, in words ("" when nothing is). names: the
// distribution's [key, label] pairs; an exponential's one figure is its MTBF or failure rate (expAs).
export function paramsMissing(distribution, names, values, expAs = "mtbf", unit = "") {
  const good = (k) => Number(values[k]) > 0 || (k === "mu" && values[k] !== "" && values[k] != null && Number.isFinite(Number(values[k])));
  const gaps = names.filter(([k]) => !good(k));
  if (!gaps.length) return "";
  if (distribution === "exponential") {
    return expAs === "rate" ? "Give the failure rate (a number above 0) to save." : `Give the MTBF${unit ? ` in ${unit}` : ""} (a number above 0) to save.`;
  }
  const words = gaps.map(([, label]) => label.charAt(0).toLowerCase() + label.slice(1));
  const list = words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}` : words[0];
  return `Give the ${list} (${gaps.length > 1 ? "numbers" : "a number"} above 0) to save.`;
}
