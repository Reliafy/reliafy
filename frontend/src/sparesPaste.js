// A list of parts pasted from a spreadsheet into the quick Spares forecast: a row each with its units, its MTBF or
// failure rate, its lead time and the stock on hand. The block is read as a fleet's pasted items are
// (fleetItemsImport.js: tabs or commas, a heading row or none, "2,400 h" and "3 wk" understood), each row becomes
// what would have been typed in the form for that part, and a row that can't be read says why. Pure
// (sparesPaste.test.js); SparesPaste.jsx is the pane.
import { ADD_TO_NAME, hasHeader, readNumber, splitRows } from "./fleetItemsImport.js";
import { guessUnit, timeUnitOf } from "./datasetGuess.js";
import { BLANK, problems, requestOf } from "./quickForecast.js";
import { formatDecimals } from "./format.js";
import { MOST_PARTS } from "./sparesParts.js";

export const PART_COLUMNS = [
  { key: "name", label: "Part" },
  { key: ADD_TO_NAME, label: "Add to the name", many: true },
  { key: "units", label: "Units" },
  { key: "mtbf", label: "MTBF" },
  { key: "rate", label: "Failure rate" },
  { key: "lead_time", label: "Lead time" },
  { key: "stock", label: "In stock now" },
];
export const MTBF_UNITS = ["hours", "days", "weeks", "months", "years"];
// A failure rate as lists give it: how many failures in how much running.
export const RATE_BASES = [
  { value: "hour", label: "per hour", unit: "hours", per: 1 },
  { value: "million", label: "per million hours (FPMH)", unit: "hours", per: 1e6 },
  { value: "billion", label: "per billion hours (FIT)", unit: "hours", per: 1e9 },
  { value: "month", label: "per month", unit: "months", per: 1 },
  { value: "year", label: "per year", unit: "years", per: 1 },
];

const plain = (s) => String(s || "").toLowerCase().replace(/[_/\-()[\].,:#]+/g, " ").replace(/\s+/g, " ").trim();
const CODE = /\b(part|material|stock|item|spare|catalogue|catalog) (no|number|num|code|id)\b|\b(sku|p n|pn|code)\b/;
const STOCK = /\b(stock|on hand|soh|in stores?|held|holding|shelf|available)\b/;
const LEAD = /\b(lead|delivery|deliver|procurement)\b/;
const RATE = /\b(rate|fpmh|fits?|lambda|λ|per million)\b|\bfailures (per|a) /;
const MTBF = /\b(mtbf|mttf|mean time|mean life|average life|life)\b/;
const UNITS = /\b(units?|qty|quantity|count|fitted|installed|population|in service|in use|number|no)\b/;
const NAME = /\b(part|name|description|item|component|spare|material|equipment)\b/;

export function guessColumns(headers, rows, header = true) {
  const out = headers.map(() => "");
  const taken = new Set();
  const numeric = headers.map((_, j) => {
    const filled = rows.map((r) => r[j]).filter((v) => String(v ?? "").trim() !== "");
    return filled.length > 0 && filled.filter((v) => readNumber(v)).length / filled.length;
  });
  const claim = (key, test) => {
    const j = headers.findIndex((h, k) => !out[k] && test(plain(h), k));
    if (j >= 0 && !taken.has(key)) { out[j] = key; taken.add(key); }
  };
  if (header) {
    const code = headers.findIndex((h) => CODE.test(plain(h)));
    if (code >= 0) out[code] = ADD_TO_NAME;
    claim("stock", (h, k) => numeric[k] && STOCK.test(h));
    claim("lead_time", (h, k) => numeric[k] && LEAD.test(h));
    claim("rate", (h, k) => numeric[k] && RATE.test(h));
    claim("mtbf", (h, k) => numeric[k] && MTBF.test(h));
    claim("name", (h, k) => numeric[k] < 0.5 && NAME.test(h));
    claim("units", (h, k) => numeric[k] && UNITS.test(h));
    claim("name", (_, k) => numeric[k] < 0.5);
    if (code >= 0 && !taken.has("name")) out[code] = "name"; // its number is all it's called
    return out;
  }
  // No headings: the name, then the numbers in the order the pane asks for them.
  claim("name", (_, k) => numeric[k] < 0.5);
  for (const key of ["units", "mtbf", "lead_time", "stock"]) claim(key, (_, k) => numeric[k] >= 0.5);
  return out;
}

const unitWord = (u) => String(u || "").toLowerCase();

// The unit a column is in: its heading's ("Lead time (weeks)"), else the first cell's that says one; "" for neither.
function unitOf(headers, rows, mapping, key) {
  const j = mapping.indexOf(key);
  if (j < 0) return "";
  const said = guessUnit(headers[j]) || plain(headers[j]).split(" ").map(timeUnitOf).find(Boolean) || rows.map((r) => readNumber(r[j])?.unit).find(Boolean) || "";
  return unitWord(said);
}

// How a column of failure rates is counted, from its heading; per hour where it doesn't say.
export function rateBasis(heading) {
  const h = String(heading || "").toLowerCase();
  if (/million|fpmh|10\s*\^?\s*6|1e6|10⁶/.test(h)) return "million";
  if (/billion|\bfits?\b|10\s*\^?\s*9|1e9|10⁹/.test(h)) return "billion";
  if (/\b(year|yr|annum|annual)/.test(h)) return "year";
  if (/\bmonth/.test(h)) return "month";
  return "hour";
}

// Everything from the pasted text: {headers, rows, mapping, firstRow, mtbfUnit, leadUnit, basis, cut (rows past the
// most the list holds)}, each a first guess the pane lets be changed.
export function readList(text) {
  const all = splitRows(text);
  if (!all.length) return { headers: [], rows: [], mapping: [], firstRow: 1, mtbfUnit: "hours", leadUnit: "weeks", basis: "hour", cut: 0 };
  const width = Math.max(...all.map((r) => r.length));
  const header = hasHeader(all) && all.length > 1;
  const headers = Array.from({ length: width }, (_, j) => (header && all[0][j]) || `Column ${j + 1}`);
  const read = (header ? all.slice(1) : all).map((r) => Array.from({ length: width }, (_, j) => r[j] ?? ""));
  const rows = read.slice(0, MOST_PARTS);
  const mapping = guessColumns(headers, rows, header);
  const mtbf = unitOf(headers, rows, mapping, "mtbf");
  const lead = unitOf(headers, rows, mapping, "lead_time");
  return { headers, rows, mapping, firstRow: header ? 2 : 1, cut: read.length - rows.length,
    mtbfUnit: MTBF_UNITS.includes(mtbf) ? mtbf : "hours",
    leadUnit: ["days", "weeks", "months"].includes(lead) ? lead : "weeks",
    basis: rateBasis(headers[mapping.indexOf("rate")]) };
}

// A lead time in the lengths the form takes (days, weeks, months); null for one it can't say.
function leadOf({ value, unit }, picked) {
  const u = unitWord(unit) || picked;
  if (["days", "weeks", "months"].includes(u)) return { value, unit: u };
  if (u === "years") return { value: value * 12, unit: "months" };
  if (u === "hours") return { value: value / 24, unit: "days" };
  return null;
}

// The rows as parts, each {row, name, units, mtbf, mtbfUnit, lead, leadUnit, stock}, and the ones that can't be read
// ({row, name, why}). `row` is the row's number in the spreadsheet pasted from.
export function readParts({ rows, firstRow = 2 }, mapping, { mtbfUnit = "hours", leadUnit = "weeks", basis = "hour" } = {}) {
  const parts = [];
  const skipped = [];
  const seen = new Map();
  const at = (r, key) => { const j = mapping.indexOf(key); return j < 0 ? "" : String(r[j] ?? "").trim(); };
  const also = mapping.flatMap((m, j) => (m === ADD_TO_NAME ? [j] : []));
  const quoted = (v) => `“${v.slice(0, 20)}”`;
  rows.forEach((r, k) => {
    const row = firstRow + k;
    const own = at(r, "name");
    const extra = also.map((j) => String(r[j] ?? "").trim()).filter(Boolean).join(", ");
    const name = (own && extra ? `${own} (${extra})` : own || extra).slice(0, 200);
    const skip = (why) => skipped.push({ row, name, why });
    if (!name) return skip("no part name");
    if (seen.has(name.toLowerCase())) return skip(`the same part as row ${seen.get(name.toLowerCase())}`);
    const units = at(r, "units");
    const n = readNumber(units);
    if (!units) return skip("no number of units");
    if (!n || !Number.isInteger(n.value) || n.value < 1) return skip(`the units ${quoted(units)} isn't a whole number of 1 or more`);
    const part = { row, name, units: n.value, stock: null };
    const life = at(r, "mtbf");
    const rate = at(r, "rate");
    if (life) {
      const v = readNumber(life);
      if (!v || !(v.value > 0)) return skip(`the MTBF ${quoted(life)} isn't a number above 0`);
      const unit = unitWord(v.unit) || mtbfUnit;
      if (!MTBF_UNITS.includes(unit)) return skip(`an MTBF in ${unit} isn't read here`);
      Object.assign(part, { mtbf: v.value, mtbfUnit: unit });
    } else if (rate) {
      const v = readNumber(rate);
      const b = RATE_BASES.find((x) => x.value === basis);
      if (!v || !(v.value > 0)) return skip(`the failure rate ${quoted(rate)} isn't a number above 0`);
      Object.assign(part, { mtbf: b.per / v.value, mtbfUnit: b.unit });
    } else return skip("no MTBF or failure rate");
    const lead = at(r, "lead_time");
    const l = readNumber(lead);
    if (!lead) return skip("no lead time");
    if (!l || !(l.value > 0)) return skip(`the lead time ${quoted(lead)} isn't a number above 0`);
    const span = leadOf(l, leadUnit);
    if (!span) return skip(`a lead time in ${unitWord(l.unit)} isn't read here`);
    Object.assign(part, { lead: span.value, leadUnit: span.unit });
    const stock = at(r, "stock");
    if (stock) {
      const s = readNumber(stock);
      if (!s || s.value < 0) return skip(`the stock ${quoted(stock)} isn't a number of 0 or more`);
      part.stock = s.value;
    }
    seen.set(name.toLowerCase(), row);
    parts.push(part);
    return undefined;
  });
  return { parts, skipped };
}

// A part as the form would hold it, on how the form says units run and its service level; so its row opens in the
// form like one typed there. {form, model, body, problem}: `body` the request, or what stops it.
export function typedPart(part, like = {}, start = null) {
  const level = like.spares?.service_level;
  const form = { ...BLANK, part: true, partName: part.name, units: String(part.units), partUnit: part.mtbfUnit,
    runPer: like.runPer || BLANK.runPer, runHours: like.runHours || "", horizon: like.horizon || BLANK.horizon, horizonUnit: like.horizonUnit || BLANK.horizonUnit,
    spares: { lead_time: String(part.lead), lead_time_unit: part.leadUnit, ...(part.stock == null ? {} : { stock: String(part.stock) }), ...(level ? { service_level: level } : {}) } };
  const model = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / part.mtbf }], unit: part.mtbfUnit };
  const problem = problems(form, model, part.mtbfUnit, "spares")[0]?.text || null;
  return { form, model, problem, body: problem ? null : requestOf(form, model, part.mtbfUnit, start) };
}

// Each of `list` through `work` (a promise each), `at` at a time, in order: [{value} | {error}]. `onDone(n)` as each ends.
export async function eachOf(list, work, { at = 3, onDone = () => {} } = {}) {
  const out = new Array(list.length);
  let next = 0;
  let done = 0;
  const run = async () => {
    while (next < list.length) {
      const i = next;
      next += 1;
      try { out[i] = { value: await work(list[i]) }; } catch (err) { out[i] = { error: err?.message || "it couldn't be worked out" }; }
      done += 1;
      onDone(done);
    }
  };
  await Promise.all(Array.from({ length: Math.min(at, list.length) }, run));
  return out;
}

const count = (n, one, many = `${one}s`) => `${formatDecimals(n)} ${n === 1 ? one : many}`;
export const readWords = ({ parts, skipped }) => `${count(parts.length, "part")} read${skipped.length ? `; ${count(skipped.length, "row")} not read` : ""}`;

// The columns a list can't be read without and that none was found for, in words; [] when it has them all.
export function lacking(mapping) {
  const has = (key) => mapping.includes(key);
  return [!has("name") && "Part", !has("units") && "Units", !has("mtbf") && !has("rate") && "MTBF or Failure rate", !has("lead_time") && "Lead time"].filter(Boolean);
}
