// A number as people type it: "2,900", "2900" and "2 900" are all 2,900. The one parser every
// typed-in number goes through, so a separator never changes a value.
//
// Commas and spaces are thousands separators only where they group digits in threes ("12,345,678",
// "2 900"); anywhere else ("1,5", "29,00") the text isn't a number and the field says so, rather
// than guessing a decimal comma (2.9) or dropping the comma (15). A decimal is a point: "1,234.5".

// A comma, a space, a no-break space, a narrow no-break space or a thin space between groups.
const SEP = "[,\\u0020\\u00a0\\u202f\\u2009]";
const GROUPED = new RegExp(`(?<![\\d.,])(\\d{1,3})((?:${SEP}\\d{3})+)(?![\\d,])`, "g");
const SEP_ALL = new RegExp(SEP, "g");

// The text with every well-grouped number's separators taken out ("2,900 h" → "2900 h"); text
// with separators in the wrong place is left as it is (so it fails to read as a number).
export function ungroup(text) {
  return String(text ?? "").replace(GROUPED, (_, head, groups) => head + groups.replace(SEP_ALL, ""));
}

// The value typed: null when blank, NaN when it isn't one number, else the number.
export function typedNumber(text) {
  const t = ungroup(String(text ?? "").trim());
  if (t === "") return null;
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(t)) return NaN;
  return Number(t);
}
