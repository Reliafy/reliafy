import { formatCount, formatNumber, formatPlain, roundSig } from "./format.js";
import { calendarUnit, convertTime } from "./friendlyTime.js";
import { singular } from "./paramLabels.js";
import { unitInText } from "./components/unitText.js";

// Which source a ModelPicker opens on (Saved model, Type parameters, Mean, ...). Pure, tested in
// modelPickerSource.test.js. ``initialSource`` wins: a dialog that hides the picker and shows it
// again (an RBD block's Two failure modes ticked, then unticked) keeps the tab the user chose
// (NET-J04: it used to fall back to Mean, so a failure rate typed next was taken as an MTBF).
export function pickerStartSource({ value = null, initialSource = null, oneShot = false, wear = false, joint = null,
  initialSavedId = "", preferSaved = false, meanEntry = null, rateFirst = false } = {}) {
  if (initialSource) return initialSource;
  value = typedModel(value);
  const hasParams = value?.source === "params" && (value.params || []).length > 0;
  if (oneShot && value?.kind === "per_demand") return "oneshot";
  if (wear && value?.kind === "wear") return "wear";
  if (joint && value?.kind === "joint") return "joint";
  if (value?.source === "saved" || initialSavedId || (preferSaved && !hasParams)) return "saved";
  // An exponential where Mean is offered reopens as its mean (MTBF or MTTR), the form it was most
  // likely typed in (NET-J07: a repair saved as MTTR 240 reopened as "Failure rate λ", so 72 typed
  // next was saved as a rate, MTTR 0.0139 h).
  // ``rateFirst``: a safety function's block, whose constant rate (λDU) is what a certificate gives.
  if (hasParams && meanEntry && !rateFirst && exponentialMean(value) != null) return "mean";
  return hasParams || !meanEntry || rateFirst ? "params" : "mean";
}

// A model written by a script or another tool may hold a distribution and its parameters without
// saying where they came from: they were typed. Without this the block read "Weibull · η 3,200 h" on
// the diagram and opened on an empty mean. A placeholder (no life given yet) stays as it is.
export function typedModel(value) {
  if (!value || value.source || value.placeholder || !value.distribution_id || !Array.isArray(value.params)) return value;
  return { ...value, source: "params" };
}

// A block with no model yet starts on the form the diagram's last filled block used: a diagram of
// one-shot chances asked for the same choice again on every block. null where no other
// block says. ``nodes``: the diagram's, ``id``: the block being filled.
export function sourceLikeOthers(nodes, id, meanEntry = null, rateFirst = false) {
  const block = (nodes || []).find((n) => n.id === id);
  if (!block || block.data?.model) return null;
  const last = (nodes || []).filter((n) => n.id !== id && n.type === block.type && n.data?.model && !n.data?.repeat_of).at(-1);
  const model = last?.data.model;
  if (!model || !["params", "saved"].includes(model.source)) return null;
  if (model.kind && !["distribution", "per_demand"].includes(model.kind)) return null;
  return pickerStartSource({ value: model, oneShot: true, meanEntry, rateFirst });
}

// A block given another life keeps the note of where the last one's figures came from until it's changed: said beside
// the note, so a datasheet isn't named as the source of a rate from the field. null when nothing needs checking.
export function staleSource({ source, before, model, wasModel }) {
  const life = (m) => (m ? JSON.stringify([m.source, m.modelId, m.distribution_id, (m.params || []).map((p) => [p.name, Number(p.value)])]) : null);
  if (!String(source || "").trim() || source !== before || !model || !wasModel || life(model) === life(typedModel(wasModel))) return null;
  return "This was given for the life the block had before: change it if the new one came from somewhere else.";
}

// The mean (1/λ) of a typed exponential model, else null.
export function exponentialMean(value) {
  if (value?.source !== "params" || value.distribution_id !== "exponential") return null;
  const params = value.params || [];
  if (params.length !== 1 || params[0].name !== "failure_rate") return null;
  const rate = Number(params[0].value);
  return rate > 0 && Number.isFinite(rate) ? 1 / rate : null;
}

// A number box's text as a number in ``unit``, with what was converted. The boxes are plain text: a
// number box let "12e" (half of "12 years") stand while the model kept 12, and Save stayed on.
// A supplier's figure goes in as quoted: "105,120", "12 years", and where a rate or its
// mean is asked for, "35 per million hours" (or FPMH, or FIT).
//   kind: "time" (a life in the unit), "mean" (a mean life: a time, or the rate it's 1 over),
//         "rate" (per unit of time), null (a plain number)
// Returns { value, note } (note: "12 years = 105,192 hours", null when nothing was converted), or
// null for what isn't a number yet.
const GROUPED = /^-?\d{1,3}(,\d{3})+(\.\d+)?$/;
const plainNumber = (text) => {
  const t = GROUPED.test(text) ? text.replace(/,/g, "") : text;
  return t !== "" && Number.isFinite(Number(t)) ? Number(t) : null;
};
const MILLION = /^(?:fpmh|(?:failures? )?(?:per|\/) ?(?:a )?(?:million|10\^?6|1e6) ?(?:h|hrs?|hours?)?)$/;
const BILLION = /^(?:fits?|(?:failures? )?(?:per|\/) ?(?:a )?(?:billion|10\^?9|1e9) ?(?:h|hrs?|hours?)?)$/;
const PER = /^(?:failures? )?(?:per|\/|a|an) ?(?:a )?([a-z]+)$/;

// Words after a number as a rate per ``unit``, or null: 35 "per million hours" in hours is 0.000035.
function wordedRate(n, words, unit) {
  const [per, time] = MILLION.test(words) ? [1e-6, "hours"] : BILLION.test(words) ? [1e-9, "hours"] : [1, PER.exec(words)?.[1]];
  // The diagram's own unit, whatever it is ("per cycle" in cycles), or a time that converts.
  const own = time && singular(unitInText(unit || "")) === singular(time);
  const inUnit = own ? 1 : time ? convertTime(1, unit, time) : null;
  return inUnit == null ? null : n * per * inUnit;
}

export function readEntry(text, unit = "", kind = null) {
  const t = String(text ?? "").trim();
  const plain = plainNumber(t);
  if (plain !== null) return { value: plain, note: null };
  const m = kind && /^(-?[\d.,]*\d(?:e[+-]?\d+)?) ?([a-z/][a-z\d ^/]*)\.?$/i.exec(t);
  const n = m ? plainNumber(m[1]) : null;
  if (n === null) return null;
  const words = m[2].toLowerCase().replace(/\s+/g, " ").trim();
  const u = unitInText(unit || "");
  if (kind !== "rate") {
    const time = convertTime(n, words, unit);
    if (time != null) return { value: time, note: `${t} = ${formatNumber(time, { sig: 6 })} ${u}` };
  }
  const rate = kind === "time" ? null : wordedRate(n, words, unit);
  if (rate == null) return null;
  if (kind === "rate") return { value: rate, note: `${t} = ${formatPlain(roundSig(rate, 4))} per ${singular(unit)}` };
  return rate > 0 ? { value: 1 / rate, note: `${t} = a mean life of ${formatNumber(1 / rate, { sig: 5 })} ${u}` } : null;
}

// The unit a figure's own words carry, for a form whose unit box is still empty: "40 per million hours" and
// "412 FIT" are in hours, "0.002 per cycle" in cycles, a mean of "12 years" in years. null for a bare number,
// or words that name none of these (half a word while it's typed).
const WORDED_UNITS = { hour: "Hours", day: "Days", week: "Weeks", month: "Months", year: "Years", cycle: "Cycles", start: "Starts",
  landing: "Landings", kilometre: "Kilometres", km: "Kilometres", mile: "Miles", operation: "Operations", round: "Rounds" };
export function unitFromWords(text, kind = "rate") {
  const m = /^[\d.,]*\d(?:e[+-]?\d+)? ?([a-z/][a-z\d ^/]*)\.?$/i.exec(String(text ?? "").trim());
  if (!m) return null;
  const words = m[1].toLowerCase().replace(/\s+/g, " ").trim();
  if (MILLION.test(words) || BILLION.test(words)) return "Hours";
  const named = PER.exec(words)?.[1] || (kind === "rate" ? null : words);
  return (named && WORDED_UNITS[singular(named)]) || null;
}

// A lognormal's log-mean box from a median typed (24, or "1 day"), "" while it isn't one; and the
// median a log-mean gives, as the box shows it.
export function logMeanOf(median, unit = "") {
  const m = readEntry(median, unit, "time")?.value;
  return m > 0 ? String(roundSig(Math.log(m), 8)) : "";
}
export const medianOf = (mu) => (mu == null || !Number.isFinite(mu) ? "" : String(roundSig(Math.exp(mu), 6)));

// Why a typed number box isn't a number, else null (blank is "not given yet", not an error).
export function numberEntryError(text, unit = "", kind = null) {
  if (!String(text ?? "").trim() || readEntry(text, unit, kind)) return null;
  if (!kind || !calendarUnit(unit)) return "Type a number only (like 26500 or 2.65e4), in the unit shown.";
  return kind === "rate" ? "Type a number (like 0.000085), or one with its unit (like 85 per million hours)."
    : "Type a number (like 26500), or one with its unit (like 11 years).";
}

// What a half-typed distribution still needs, in its boxes' own words ("Spread σ (log-std)"), or null
// when nothing is typed yet or nothing is missing. ``boxes``: [{ label, text, value }].
export function stillToEnter(boxes) {
  const blank = (boxes || []).filter((b) => b.value == null);
  if (!blank.length || blank.length === boxes.length) return null;
  return blank.map((b) => b.label).join(", ");
}

// About how long a typed model lasts (an exponential's mean, a Weibull's scale), else null.
export function typicalLife(model) {
  if (model?.source !== "params") return null;
  const value = model.distribution_id === "weibull" ? Number((model.params || []).find((p) => p.name === "alpha")?.value) : exponentialMean(model);
  return value > 0 && Number.isFinite(value) ? value : null;
}

// A mean life a thousand times shorter than any other block's: likely a rate per million hours typed
// into the mean's box (35 for a drive beside 60,000-hour parts). A mean under a hundredth of
// the unit (5e-4) is a rate per unit instead, whatever the other blocks are: "5e-4 per million hours"
// would be a million times too long. Asked, never changed.
// { text, use } (use: the text to enter instead), or null.
const TINY_MEAN = 0.01;
export function meanLooksLikeRate(text, others, unit) {
  const n = plainNumber(String(text ?? "").trim());
  if (n > 0 && n < TINY_MEAN && unitInText(unit || "")) {
    const use = `${String(text).trim()} per ${singular(unitInText(unit))}`;
    return { use, text: `A mean life of ${formatPlain(n, { sig: 6 })} ${unitInText(unit)} is very short. If it's a failure rate, ${readEntry(use, unit, "mean").note}.` };
  }
  const shortest = Math.min(...(others || []));
  if (calendarUnit(unit) !== "hours" || !(n > 0) || !others?.length || shortest / n < 1000) return null;
  const use = `${String(text).trim()} per million hours`;
  return {
    use,
    text: `${formatPlain(n, { sig: 6 })} hours is over ${formatCount(1000 * Math.floor(shortest / n / 1000))} times shorter than any other block here. `
      + `If it's a failure rate, ${readEntry(use, unit, "mean").note}.`,
  };
}

// A small failure rate under the mean typed, as a datasheet gives it: "Failure rate λ 20 per million
// hours", not "2e-5 per hour". Null for anything else (its own label and value are shown).
export function smallRateText(param, unit) {
  const v = Number(param?.value);
  if (param?.name !== "failure_rate" || !(v > 0 && v < 1e-3)) return null;
  return `Failure rate λ ${formatNumber(v * 1e6, { sig: 4 })} per million ${unitInText(unit) || "time units"}`;
}
