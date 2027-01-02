// The plain name of each column role, with SurPyval's letter kept after it: "Time to failure (x)".
// One table, so the upload form's rows, its notes, the footer and the one-line summary all say the
// same words. The letters are what the API, the exports and an analyst use.
//
// ``kind``: what the rows hold, as x isn't always a time to failure (datasetReading.valueKind):
//   life       one life per row (the default)
//   events     a repairable fit, or one stream: each row is a failure of a system that keeps going
//   items      several rows per item, whatever each row is (a failure, a check, a new part)
//   readings   a measured value taken again and again (degradation, condition)
//   value      a strength, load or voltage at failure
//   intervals  covariates that change over time, each row from a start to an end
//   timeline   the same, each row the time its values take effect
const LIFE = {
  x: "Time to failure", c: "Failed or still running", n: "How many units", xl: "Last seen working", xr: "Found failed",
  tl: "Observed from", tr: "Observed up to", i: "Item", m: "Reading", e: "Failure mode", s: "State", x2: "Second clock",
  u: "Unit of each row", z: "Covariates",
};
const NAMES = {
  life: LIFE,
  events: { x: "Time of each failure", n: "How many failures", xl: "Start of the row", xr: "End of the row" },
  items: { x: "Time of each row", xl: "Start of the row", xr: "End of the row" },
  readings: { x: "When it was read" },
  value: { x: "Value at failure" },
  intervals: { xl: "Start of the row", xr: "End of the row" },
  timeline: { x: "When the values take effect" },
};
// Roles known by their words alone.
const LETTERS = { x: "x", c: "c", n: "n", xl: "xl", xr: "xr", tl: "tl", tr: "tr", i: "i", m: "m", s: "s", z: "Z" };

export const roleLetter = (role) => LETTERS[role] || "";
export const rolePlainName = (role, kind = "life") => NAMES[kind]?.[role] || LIFE[role] || role;

// "Time to failure (x)"; "Failure mode", which has no letter.
export function roleName(role, kind = "life") {
  const letter = roleLetter(role);
  return rolePlainName(role, kind) + (letter ? ` (${letter})` : "");
}

// A role's row in a list of words: "Time to failure (x), Item (i) and Reading (m)".
export function roleNames(roles, kind = "life") {
  const names = roles.map((r) => roleName(r, kind));
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}
