// New dataset's "Warranty table": a shipment-by-return-period table (a Nevada chart) read as life data. The
// server reads it (POST /api/datasets/warranty/read, backend/services/warranty_table.py); this holds the
// layouts, the example shown under "What does the table look like?" and what to show for a reading.

export const WARRANTY_LAYOUTS = [
  { value: "warranty", label: "Calendar periods", title: "Each column is a month (or week); each shipment starts one column right of the one before" },
  { value: "warranty_age", label: "Periods in service", title: "Each column is a month in service; every row starts in the first column" },
];

// The same three shipments in each layout (ReliaSoft's warranty example: 100, 140 and 150 units).
export const WARRANTY_EXAMPLE = {
  words: "Each row is a shipment: its label, the units shipped, then how many came back in each later "
    + "month. Each shipment starts one column further right, so the table is a staircase.",
  columns: ["Shipment", "Shipped", "Jun", "Jul", "Aug"],
  rows: [["Jun", "100", "3", "3", "5"], ["Jul", "140", "", "2", "4"], ["Aug", "150", "", "", "4"]],
  text: "Shipment,Shipped,Jun,Jul,Aug\nJun,100,3,3,5\nJul,140,,2,4\nAug,150,,,4",
};

export const WARRANTY_EXAMPLE_AGE = {
  words: "Each row is a shipment: its label, the units shipped, then how many came back in its first, "
    + "second, third… month in service. A row ends at its first blank cell.",
  columns: ["Shipment", "Shipped", "Month 1", "Month 2", "Month 3"],
  rows: [["Jun", "100", "3", "3", "5"], ["Jul", "140", "2", "4", ""], ["Aug", "150", "4", "", ""]],
  text: "Shipment,Shipped,Month 1,Month 2,Month 3\nJun,100,3,3,5\nJul,140,2,4,\nAug,150,4,,",
};

// One key for what is read: the text, the layout and the unit (a change to any reads again).
export function warrantyKey(text, layout, unit) {
  return JSON.stringify({ text: String(text || ""), layout: layout || "warranty", unit: String(unit || "").trim() });
}

// What to show for a reading: { state: "empty" | "reading" | "ok" | "error", summary, error, shipments, rows,
// columns, nRows }. ``answer``: the latest { text: key, result } or { text: key, error } (createNotationReader).
export function warrantyView(key, answer) {
  if (!key) return { state: "empty" };
  if (!answer || answer.text !== key) return { state: "reading" };
  if (answer.error) return { state: "error", error: answer.error };
  const r = answer.result;
  return { state: "ok", summary: r.summary, shipments: r.shipments || [], columns: r.columns, rows: r.rows,
           nRows: r.n_rows, counts: r.counts };
}

// Whether an uploaded file looks like a warranty table (WQA-J03), so a plain upload can offer "Read as a
// warranty table" instead of reading the return columns as covariates. ``columns``: the header's cells;
// ``rows``: the data rows' cells. It needs what the server's reader takes (backend/services/warranty_table.py):
// a header, then per row a label, a whole number shipped and two or more period columns of whole counts
// (blank allowed) that add up to no more than the number shipped. And one sign it is one: a second column
// named for shipments ("Shipped", "Units sold"…), or the staircase of blank cells a shipment table has.
const SHIPPED_HEADER = /ship|sold|sales|units|qty|quantity|install|deliver|built|produced|volume|population/i;
const WHOLE = /^\d+$/;

export function looksLikeWarrantyTable(columns, rows) {
  const head = (columns || []).map((c) => String(c ?? "").trim());
  const data = (rows || []).filter((r) => (r || []).some((c) => String(c ?? "").trim()));
  if (head.length < 4 || data.length < 2) return false;
  if (head[1] === "" || WHOLE.test(head[1].replace(/,/g, ""))) return false; // no header row
  let staircase = false;
  for (const row of data) {
    const cells = row.map((c) => String(c ?? "").replace(/,/g, "").trim());
    if (!WHOLE.test(cells[1] || "") || Number(cells[1]) <= 0) return false;
    const periods = cells.slice(2, head.length);
    if (periods.length < 2) return false;
    if (periods.some((c) => c !== "" && !WHOLE.test(c))) return false;
    if (periods.every((c) => c === "")) return false;
    const returned = periods.reduce((s, c) => s + (c === "" ? 0 : Number(c)), 0);
    if (returned > Number(cells[1])) return false;
    // A blank cell before the row's first count (calendar periods) or after its last (periods in service).
    const first = periods.findIndex((c) => c !== "");
    const last = periods.length - 1 - [...periods].reverse().findIndex((c) => c !== "");
    if (first > 0 || last < periods.length - 1) staircase = true;
  }
  return staircase || SHIPPED_HEADER.test(head[1]);
}
