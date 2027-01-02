// Bringing another system's sheet in (SheetImportPane.jsx): how its columns, codes and dates are
// read, and what the check says. The server suggests a mapping from the headings and does the
// reading (backend/maintenance/imports/); nothing here decides what a row means.
// Pure functions, tested in sheetImport.test.js.
import { formatCount } from "./format.js";

export const ACCEPT = ".xlsx,.xlsm,.csv,.txt";
export const MAX_ROWS = 5000;

// What a sheet can hold: which records, what one row is, and what it does and doesn't touch.
export const KINDS = [
  { id: "history", label: "Items and failures",
    row: "One row for each item fitted at a position: when it went in, when it came out, and whether it failed.",
    note: "Positions that aren't here are made. An item that was still fitted and has come out since is taken out." },
  { id: "work_orders", label: "Work orders", work: true,
    row: "One row for each work order, closed or still open: where, what, its status and dates, who has it, and what was done.",
    note: "They get new numbers here and keep their old ones. A row with no closing date comes in as an open work order. Bring the maintenance plan in first, and an open one can be linked to its planned task." },
  { id: "parts", label: "Parts and stock",
    row: "One row for each part, or for each part in each store: its number, maker, cost, how many are there and when to reorder.",
    note: "Stores that aren't here are made. The stock of a part that's already counted here is left as it is." },
  { id: "plan", label: "Maintenance plan",
    row: "One row for each task: where, what, how often (3 months, 500 h or 6 months, first Monday of every month) and when it was last done.",
    note: "Tasks with the same package are done together on one visit." },
];
// The ones to choose from: with work management off there are no work orders to bring in.
export const kindsShown = (workOrders = true) => KINDS.filter((k) => workOrders || !k.work);
export const kindOf = (id) => KINDS.find((k) => k.id === id) || KINDS[0];

// How the sheet writes its dates (the server's names).
export const DATE_ORDERS = [
  { value: "auto", label: "As the sheet's other dates show" },
  { value: "day_first", label: "Day first (31/12/2026)" },
  { value: "month_first", label: "Month first (12/31/2026)" },
  { value: "year_first", label: "Year first (2026-12-31)" },
];

export const ANY = "*"; // every code not listed

const norm = (text) => String(text ?? "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const fold = (text) => String(text ?? "").trim().replace(/\s+/g, " ").toLowerCase(); // how the server compares codes
const n = (count, one, many = `${one}s`) => `${formatCount(count || 0)} ${count === 1 ? one : many}`;

// A saved mapping laid over the sheet: {columns, values, date_format} for the form. A field it
// doesn't name keeps the suggestion; one it leaves unread stays unread.
export function startFrom(sheet, profile = null) {
  if (!profile) return { columns: { ...(sheet?.columns || {}) }, values: {}, dateFormat: "auto" };
  const byNorm = new Map((sheet?.headings || []).map((h) => [norm(h.name), h.name]));
  const columns = {};
  const used = new Set();
  for (const [field, heading] of Object.entries(profile.columns || {})) {
    columns[field] = heading ? byNorm.get(norm(heading)) || "" : "";
    if (columns[field]) used.add(columns[field]);
  }
  for (const [field, heading] of Object.entries(sheet?.columns || {})) {
    if (!(field in columns) && !used.has(heading)) columns[field] = heading;
  }
  return { columns, values: structuredClone(profile.values || {}), dateFormat: profile.date_format || "auto" };
}

// The saved mapping to start with: the only one whose columns are all in the sheet.
export function fittingProfile(sheet) {
  const fits = (sheet?.profiles || []).filter((p) => p.fits);
  return fits.length === 1 ? fits[0] : null;
}

// What's sent: every field is named, so one left at "none" isn't read by its usual name either.
export function mappingOf(sheet, { columns, values, dateFormat }) {
  const out = {};
  for (const f of sheet?.fields || []) out[f.name] = columns[f.name] || "";
  const kept = {};
  for (const f of sheet?.fields || []) {
    const codes = Object.fromEntries(Object.entries(values[f.name] || {}).filter(([, meaning]) => meaning));
    if (f.answers && out[f.name] && Object.keys(codes).length) kept[f.name] = codes;
  }
  return { columns: out, values: kept, date_format: dateFormat };
}

// What a code already says in plain words ("Yes", "Failed"): its answer, or "".
export function plainMeaning(field, code) {
  const said = norm(code);
  return Object.entries(field?.words || {}).find(([, words]) => words.some((w) => norm(w) === said))?.[0] || "";
}

// The codes to explain, field by field: [{field, heading, codes: [{code, count, meaning, auto}], more, any}].
// more: the column holds more different values than are listed (only "any other" can be set).
export function codesToExplain(sheet, { columns, values }) {
  const out = [];
  for (const f of sheet?.fields || []) {
    const heading = f.answers && columns[f.name];
    if (!heading) continue;
    const found = (sheet.headings || []).find((h) => h.name === heading);
    if (!found || !found.filled) continue;
    const set = values[f.name] || {};
    const lower = Object.fromEntries(Object.entries(set).map(([code, meaning]) => [fold(code), meaning]));
    const codes = (found.codes || []).map(({ code, count }) => {
      const plain = plainMeaning(f, code);
      const meaning = lower[fold(code)] || plain;
      return { code, count, meaning, auto: !!plain && meaning === plain };
    });
    // Nothing to ask when every cell says yes or no already.
    if (codes.length && codes.every((c) => c.auto) && !set[ANY]) continue;
    out.push({ field: f, heading, codes, more: !found.codes, any: set[ANY] || "" });
  }
  return out;
}

// How many different codes nobody has explained yet (they'd be refused).
export function unexplained(groups) {
  return groups.reduce((sum, g) => sum + (g.any ? 0 : g.more ? 1 : g.codes.filter((c) => !c.meaning).length), 0);
}

// A date that could be two days (03/04/2021), when nothing in the sheet settles it: its text, or null.
export function unsettledDate(sheet, { columns, dateFormat }) {
  if (dateFormat !== "auto") return null;
  const dated = (sheet?.fields || []).filter((f) => f.type === "date" && columns[f.name])
    .map((f) => sheet.headings.find((h) => h.name === columns[f.name])).filter(Boolean);
  if (dated.some((h) => h.settles)) return null;
  return dated.find((h) => h.two_ways)?.two_ways || null;
}

// Why the sheet can't be checked yet, or "".
export function notReady(sheet, form) {
  if (!sheet) return "Choose the file to import.";
  const needs = sheet.needs || [];
  if (needs.length && !needs.some((f) => form.columns[f])) {
    const names = needs.map((id) => sheet.fields.find((f) => f.name === id)?.label || id);
    return `Say which column is ${names.map((x) => `“${x}”`).join(" or ")}.`;
  }
  const lacking = (sheet.also_needs || []).filter((f) => !form.columns[f]).map((id) => sheet.fields.find((f) => f.name === id)?.label || id);
  if (lacking.length) return `Say which column is ${lacking.map((x) => `“${x}”`).join(" and which is ")}.`;
  const oneOf = sheet.one_of || [];
  if (oneOf.length && !oneOf.some((f) => form.columns[f])) {
    const names = oneOf.map((id) => sheet.fields.find((f) => f.name === id)?.label || id);
    return `Say which column is ${names.map((x) => `“${x}”`).join(" or ")}.`;
  }
  const used = Object.values(form.columns).filter(Boolean);
  const twice = used.find((h, i) => used.indexOf(h) !== i);
  if (twice) return `“${twice}” is used for two fields. Keep one.`;
  const codes = unexplained(codesToExplain(sheet, form));
  if (codes) return `Say what ${codes === 1 ? "1 code means" : `${formatCount(codes)} codes mean`}.`;
  if (unsettledDate(sheet, form)) return "Say which way round the dates are.";
  return "";
}

// "Rows 3, 9 and 14", "Rows 3, 9, 14, 15, 21 and 20 more", or "The sheet".
export function rowsText(rows) {
  if (!rows?.length) return "The sheet";
  if (rows.length === 1) return `Row\u00a0${formatCount(rows[0])}`; // kept on one line
  const shown = rows.slice(0, 5).map((r) => formatCount(r));
  if (rows.length <= 5) return `Rows ${shown.slice(0, -1).join(", ")} and ${shown.at(-1)}`;
  return `Rows ${shown.join(", ")} and ${formatCount(rows.length - 5)} more`;
}

// How many problems there are, for the table's heading.
export const problemsTitle = (count) => `${n(count, "problem")} to fix. Nothing was imported.`;

// Problems the table doesn't list (the server lists at most 200 different ones).
export function unlisted(problems, count) {
  const listed = (problems || []).reduce((sum, p) => sum + Math.max(1, p.rows?.length || 0), 0);
  return Math.max(0, (count || 0) - listed);
}

// Whether a checked sheet would change anything.
export const changesSomething = (report) => !!(report && (report.new || report.ids_added || report.matched || report.closed_here));

// What the page says once it's in.
export const doneText = (report) => (report?.summary ? `Imported. ${report.summary}` : "Imported.");
