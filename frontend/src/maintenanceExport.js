// Settings › Export maintenance data: the words for each file and how it's going (no React).
import { formatCount } from "./format.js";
import { relativeTime } from "./instrument.js";
import { fileSizeText } from "./maintenanceFields.js";

export const EXPORT_FORMATS = [
  { id: "xlsx", label: "Excel workbook", body: "A sheet for each kind of record." },
  { id: "zip", label: "CSV and JSON files", body: "The same tables in a zip, for another system." },
];

// How often the page asks how it's going: often at first, then less.
export const pollDelay = (asked) => (asked < 5 ? 1000 : 3000);

// "Making it: work orders (9 of 27)", or before it's begun "Starting…".
export function makingText(progress) {
  if (!progress?.of) return "Starting…";
  return `Making it: ${progress.table.toLowerCase()} (${formatCount(progress.done + 1)} of ${formatCount(progress.of)})`;
}

// The file there is: "Made 5 min ago: 12,400 rows, 3.4 MB. Kept for a day."
export function madeText(file) {
  if (!file) return "";
  const rows = file.rows === 1 ? "1 row" : `${formatCount(file.rows)} rows`;
  return `Made ${relativeTime(file.made_at)}: ${rows}, ${fileSizeText(file.size)}. Kept for a day.`;
}
