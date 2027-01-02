// A time unit in running text (#265). Units are stored and shown in the
// pickers' spelling ("Hours", "Months"), but a sentence reads "over 8,760
// hours" and "per hour", never "over 8,760 Hours". A picker unit comes back
// lower-case; anything else (a typed "kWh", "Flights") as given. A unit in
// brackets after a word ("Age now (hours)", a calculator's "t (hours)" axis)
// reads as text too; a unit shown on its own (a picker, a column of units)
// keeps the stored spelling. The backend's twin is
// unit_in_text in backend/units.py.
const PICKER_UNITS = new Set([
  "seconds", "minutes", "hours", "days", "weeks", "months", "years",
  "cycles", "kilometres", "miles", "operations", "rounds",
]);

// The unit a dataset's column names say ("hour", "kilometer") as the text beside a figure has it: "hours",
// "kilometres", the spelling the pickers and the fitted models use.
export const unitsNamed = (word) => (word ? `${String(word).toLowerCase().replace(/meter$/, "metre")}s` : "");

export function unitInText(unit) {
  const text = String(unit ?? "").trim();
  return PICKER_UNITS.has(text.toLowerCase()) ? text.toLowerCase() : text;
}
