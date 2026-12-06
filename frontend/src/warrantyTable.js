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
