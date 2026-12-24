// A repairable fit's systems, one by one: what they're called, and whether they're different things rather than units
// of one. Pure, tested in systemNames.test.js; their rates are recurrentResults.js's systemRates.

// The systems column's own heading, as a word for one of them: "part", "month", "tail". "system" where the heading
// isn't a word ("i", "col_3").
export function systemNoun(r) {
  const words = String(r?.system_name || "").replace(/[_\s]+/g, " ").trim().toLowerCase().replace(/ (id|no|number|name|code)$/, "");
  return /^[a-z][a-z ]{2,23}$/.test(words) ? words : "system";
}

const DATED = [/^\d{4}[-/ ]?(q\d|w\d{1,2}|\d{1,2}([-/]\d{1,2})?)$/i, /^q\d[-/ ]?\d{4}$/i, /^[a-z]{3,9}[-/ ]?\d{2,4}$/i];
const MONTHS = /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i;
const isDate = (s) => DATED[0].test(s) || DATED[1].test(s) || (MONTHS.test(s) && (DATED[2].test(s) || /^[a-z]+$/i.test(s)));
const isNamed = (s) => /^[^\d]+$/.test(s) && s.split(/[\s_-]+/).every((w) => w.length > 2);

// Different things, one rate each (five parts, twelve months), rather than units of one design told apart by a serial:
// up to 24 systems that are all names in words, or all months or dates. Their pooled rate isn't the answer first.
export function apart(r) {
  const ids = (r?.system_rates || []).map((s) => String(s.system).trim());
  if (ids.length < 2 || ids.length > 24 || r?.event_free?.n) return false;
  return ids.every(isDate) || ids.every(isNamed);
}
