import { formatCount, formatNumber, formatRange } from "./format.js";
import { hoursIn, unitOne } from "./explorerModels.js";
import { readEntry } from "./modelPickerSource.js";
import { unitInText } from "./components/unitText.js";

// A constant failure rate known as failures in a total running time (11 failures in 9.1 million
// unit-hours), and any constant rate read the ways the trade quotes one. Pure, tested in
// constantRate.test.js. The exact bounds are the server's (backend/exact_exponential.py).

export const NO_COUNTS = { failures: "", time: "", stopped: false };

// A total time as typed: "9100000", "9,100,000", "9.1 million", "1,038 years" (in the model's unit); NaN if not one.
const MANY = { thousand: 1e3, k: 1e3, million: 1e6, m: 1e6, billion: 1e9 };
export function totalTime(text, unit = "") {
  const t = String(text ?? "").trim();
  const words = /^([\d.,]+) ?(thousand|k|million|m|billion)\b ?(.*)$/i.exec(t);
  const rest = words?.[3].trim();
  const read = words ? readEntry(rest ? `${words[1]} ${rest}` : words[1], unit, "time") : readEntry(t, unit, "time");
  const v = (read?.value ?? NaN) * (words ? MANY[words[2].toLowerCase()] : 1);
  return v > 0 ? v : NaN;
}

// The rate the counts give, NaN until both are typed and there's a failure to estimate it from.
export function countsRate(counts, unit = "") {
  const r = Number(counts?.failures);
  const text = String(counts?.failures ?? "").trim();
  return text !== "" && Number.isInteger(r) && r > 0 ? r / totalTime(counts.time, unit) : NaN;
}

// What's wrong with a count of failures as typed, or null; for a model's rate, none seen is a problem too.
export function countsProblem(failures) {
  const text = String(failures ?? "").trim();
  return text === "" || (Number.isInteger(Number(text)) && Number(text) >= 0) ? null : "Type a whole number of failures.";
}
export function failuresProblem(counts) {
  const text = String(counts?.failures ?? "").trim();
  return countsProblem(text) || (text !== "" && Number(text) === 0 ? "With no failures there's no rate to estimate, only a limit on it." : null);
}

// What a constant rate means, under the boxes: "MTBF 827,000 hours · failure rate 1.209e-6 per hour (1,209 FIT)".
export function countsReading(counts, unit = "") {
  const rate = countsRate(counts, unit);
  if (!Number.isFinite(rate)) return "";
  const fit = rateReadings(rate, null, unit).at(-1);
  return `MTBF ${formatNumber(1 / rate, { sig: 6 })}${unit ? ` ${unitInText(unit)}` : ""} · failure rate ${formatNumber(rate, { sig: 4 })} per ${unitOne(unit)}`
    + (fit ? ` (${fit.short})` : "");
}

// A constant rate the ways it's quoted, with its interval: per million hours, and in FIT (failures per
// billion hours) where that's a handy number. Only for a unit of time. [{ key, label, value, short, ci, lower, upper }].
const FIT_MOST = 1e5;
export function rateReadings(rate, ci, unit = "") {
  const h = hoursIn(unit);
  if (!h || !(rate > 0)) return [];
  const per = (k) => (v) => formatNumber((v / h) * k, { sig: 4 });
  const row = (key, label, k, word) => ({
    key, label, value: per(k)(rate), short: `${per(k)(rate)} ${word}`,
    ...(ci?.length === 2 ? { ci: formatRange(ci[0], ci[1], per(k)), lower: per(k)(ci[0]), upper: per(k)(ci[1]) } : {}),
  });
  const rows = [row("per-million", "Failure rate per million hours", 1e6, "per million hours")];
  if ((rate / h) * 1e9 <= FIT_MOST) rows.push(row("fit", "Failure rate in FIT (per billion hours)", 1e9, "FIT"));
  return rows;
}

// The readings of a saved or fitted model: a plain exponential's, else none.
export function modelRateReadings(result) {
  const id = result?.distribution_id || String(result?.distribution || "").toLowerCase();
  const p = (result?.params || []).find((q) => q.name === "failure_rate");
  if (id !== "exponential" || !p || result.kind !== "distribution" || result.extras?.hr) return [];
  return rateReadings(p.value, p.ci, result.unit);
}

// The rates of a constant-rate fit with a prior, side by side: the prior's, the data's own (failures over running
// time) and the two together, each { name, value, lower, upper, text } in one unit: per million hours for a unit of
// time, else the model's own. { label, rows }, or null for any other model (``d``: the fit's answer).
export function ratesTogether(d, unit = "", priorName = "The prior") {
  const named = (list) => (list || []).find((p) => p.name === "failure_rate");
  const both = named(d?.posterior);
  if (d?.method !== "bayes" || !both) return null;
  const h = hoursIn(unit);
  const k = h ? 1e6 / h : 1;
  const sig = (v) => formatNumber(v, { sig: 4 });
  const row = (name, p, at) => (!p || at == null || p.lower == null || p.upper == null ? null
    : { name, value: at * k, lower: p.lower * k, upper: p.upper * k, text: `${sig(at * k)} (${formatRange(p.lower * k, p.upper * k, sig)})` });
  const prior = named(d.prior);
  return {
    label: h ? "Failure rate (per million hours)" : `Failure rate (per ${unitOne(unit)})`,
    rows: [row(priorName, prior, prior?.median), row("The data alone", d.data_rate, d.data_rate?.value), row("The two together", both, both.median)].filter(Boolean),
  };
}

// "11 failures in 9,100,000 hours", for a rate entered that way; "" for any other model.
export function evidenceWords(result) {
  const e = result?.rate_evidence;
  if (!e) return "";
  return `${formatCount(e.r)} ${e.r === 1 ? "failure" : "failures"} in ${formatNumber(e.T, { sig: 7 })}${result.unit ? ` ${unitInText(result.unit)}` : ""}`;
}
