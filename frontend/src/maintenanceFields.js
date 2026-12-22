// Reliafy Maintenance: showing the structured fields (dates known only roughly,
// costs, warranties, document links) honestly, and reading them from forms.

import { MONTHS } from "./dates.js";
import { formatCount, formatDecimals, formatFixed } from "./format.js";

export const PRECISIONS = [
  { id: "exact", label: "Exact day" },
  { id: "month", label: "Month only" },
  { id: "year", label: "Year only" },
  { id: "estimated", label: "Estimate" },
];

export const DOCUMENT_KINDS = ["manual", "datasheet", "invoice", "drawing", "certificate", "other"];

// "2022", "Mar 2022", "~Mar 2022", or the day (by `exact`, default "5 Mar 2022").
// Never a made-up day for a date known only to the month or year.
export function datedText(day, precision, exact) {
  if (!day) return "—";
  const month = MONTHS[Number(day.slice(5, 7)) - 1];
  if (precision === "year") return day.slice(0, 4);
  if (precision === "month") return `${month} ${day.slice(0, 4)}`;
  if (precision === "estimated") return `~${month} ${day.slice(0, 4)}`;
  // Fitted on or before the day it was recorded: nobody knows when.
  if (precision === "unknown") return `Unknown (by ${Number(day.slice(8, 10))} ${month} ${day.slice(0, 4)})`;
  return exact ? exact(day) : `${Number(day.slice(8, 10))} ${month} ${day.slice(0, 4)}`;
}

// The value a rough-date input sends: "2022" for a year, "2022-03" for a month,
// the day otherwise. `text` is what the input holds (a year, a yyyy-mm, or a day).
export function roughDateValue(text, precision) {
  const t = String(text || "").trim();
  if (!t) return "";
  if (precision === "year") return t.slice(0, 4);
  if (precision === "month") return t.slice(0, 7);
  return t;
}

// What a rough-date input shows for a stored date at a precision.
export function roughDateInput(day, precision) {
  if (!day) return "";
  if (precision === "year") return day.slice(0, 4);
  if (precision === "month") return day.slice(0, 7);
  return day;
}

// A fitment's life in days: one number, or the range a rough date allows.
export function daysText(row) {
  if (row.xl != null && row.xr != null && row.xl !== row.xr) return `${row.xl}–${row.xr}`;
  return String(row.x);
}

// Only http(s) links become hrefs: anything else (javascript:, data:) is shown as text.
export function safeHref(url) {
  const text = String(url || "").trim();
  if (!/^https?:\/\//i.test(text)) return null;
  try {
    const u = new URL(text);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

export function moneyText(cost) {
  if (!cost) return "—";
  const amount = formatDecimals(cost.amount, { max: 2 });
  return cost.currency ? `${cost.currency} ${amount}` : amount;
}

// "AUD 1,150 (supplier quote, as of 1 Sep 2026)".
export function costText(cost, exact) {
  if (!cost) return "—";
  const notes = [cost.source, cost.as_of && `as of ${datedText(cost.as_of, "exact", exact)}`].filter(Boolean);
  return notes.length ? `${moneyText(cost)} (${notes.join(", ")})` : moneyText(cost);
}

// A number field's text as a cost to send, or null when the amount is blank.
export function costValue({ amount, currency, source, as_of: asOf }) {
  if (amount === "" || amount == null) return null;
  return { amount: Number(amount), currency: currency || "", source: source || "", as_of: asOf || null };
}

// PDFs kept in the workspace (not links): the most one can be, and what's wrong
// with a chosen file before it's sent (null when nothing is). The server checks
// again, by the bytes.
export const MAX_DOCUMENT_MB = 20;

export function documentFileProblem(file) {
  if (!file) return "Choose a PDF file.";
  const name = String(file.name || "");
  if (file.type !== "application/pdf" && !/\.pdf$/i.test(name)) {
    return "Only PDF files can be kept here. For anything else, add a link instead.";
  }
  if (!file.size) return "That file is empty. Choose the PDF again.";
  if (file.size > MAX_DOCUMENT_MB * 1024 * 1024) {
    return `That PDF is ${formatDecimals(file.size / 1048576, { min: 1, max: 1 })} MB; the most is ${MAX_DOCUMENT_MB} MB. `
      + "Save it again with a smaller size, or add a link instead.";
  }
  return null;
}

// A size people read: "820 KB", "3.4 MB".
export function fileSizeText(bytes) {
  if (!(bytes >= 0)) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${formatDecimals(bytes / 1048576, { min: 1, max: 1 })} MB`;
}

// A life-data row's outcome in words: how the failure is known when it's known another
// way than a removal (a failure report, or a check that found it failed).
// How long an item had been fitted when it failed: "after 846 days", "after 830 to 860 days" when
// a date is known only roughly, "after at least 846 days" when it was fitted on an unknown day.
export function lastedText(row) {
  if (!row || row.x == null) return "";
  const days = (n) => `${formatCount(n)} ${n === 1 ? "day" : "days"}`;
  if (row.from_precision === "unknown") return `after at least ${days(row.x)}`;
  if (row.xl != null && row.xr != null && row.xl !== row.xr) return `after ${formatCount(row.xl)} to ${days(row.xr)}`;
  const years = row.x >= 730 ? ` (${formatFixed(row.x / 365.25, { decimals: 1 })} years)` : "";
  return `after ${days(row.x)}${years}`;
}

export function lifeOutcomeText(row, fmt = (d) => d) {
  if (row?.found_failed) {
    const good = row.found_failed.last_good;
    return `found failed ${fmt(row.found_failed.on)}: failed ${good ? `after the good check of ${fmt(good)}` : "some time since it went in"}`;
  }
  if (row?.report) return `failed ${fmt(row.failed_on)}`; // its report is linked beside it (LifeTable)
  return row?.status || "";
}

// What a row's days column means when it's a range.
// A life counted by use (hours from a counter): a range when the failure fell between readings.
export function usageLifeTitle(row) {
  if (row?.xl != null && row.xl !== row.xr) return "Failed between two counter readings: the least and most use it can have had";
  if (row?.c === 1) return "The use it surely had, to the counter's last reading";
  return undefined;
}

export function daysTitle(row) {
  if (row?.found_failed) return "Failed some time between the last good check and the finding: the shortest and longest life";
  if (row?.xl != null) return "The dates are known only roughly: the shortest and longest life they allow";
  return undefined;
}
