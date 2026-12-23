import { authedFetch, excelForm, request, withEvent } from "./core.js";

// ---- Excel workbooks (.xlsx) -------------------------------------------------
// Parsed server-side; the frontend picks a sheet + header row, then either
// maps columns (RCM, RBD) or converts the sheet to CSV (life data).

export const SPREADSHEET_ACCEPT = ".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
// Also catches formats the server refuses with a "save it as .xlsx" message.
export const isSpreadsheetFile = (file) => /\.(xlsx|xlsm|xltx|xltm|xls|xlsb|ods)$/i.test(file?.name || "");

// Sheets, a preview of each, and the guessed header row.
export function inspectExcel(file) {
  return request("/api/excel/inspect", { method: "POST", body: excelForm(file) });
}

// One sheet's columns + first rows; with ``target`` ("rcm", "rbd_blocks",
// "rbd_connections") also that importer's fields and a guessed mapping.
export function excelTable(file, sheet, headerRow, target) {
  return request("/api/excel/table", {
    method: "POST",
    body: excelForm(file, sheet, headerRow, { target }),
  });
}

// One sheet as a CSV File, ready for any CSV upload path.
export async function excelToCsvFile(file, sheet, headerRow) {
  const res = await authedFetch("/api/excel/csv", {
    method: "POST",
    body: excelForm(file, sheet, headerRow),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || `Couldn't read the workbook (${res.status})`);
  }
  const text = await res.text();
  const stem = (file.name || "workbook").replace(/\.[^.]+$/, "");
  return new File([text], `${stem}${sheet ? ` - ${sheet}` : ""}.csv`, { type: "text/csv" });
}

// Tables already worked out ([{name, rows}]) as one .xlsx, a sheet each.
export async function tablesWorkbook(sheets) {
  const res = await authedFetch("/api/excel/workbook", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sheets }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || `Couldn't make the workbook (${res.status}). Try again.`);
  }
  return res.blob();
}

// Create a dataset from pasted tabular text (CSV or TSV; delimiter sniffed
// server-side). Used by the paste-data form and the assistant. ``noHeader``
// as for uploadDataset (null: guessed).
export function pasteDataset(name, content, noHeader = null, reading = null, libraryId = null) {
  return withEvent(
    request("/api/datasets/paste", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: name || "", content: content || "",
        ...(noHeader != null ? { no_header: !!noHeader } : {}),
        ...(reading ? { reading } : {}),
        ...(libraryId ? { library_id: libraryId } : {}),
      }),
    }),
    "dataset_upload"
  );
}

// New dataset's "Type it in": what typed text (SurPyval's notation, "120, 310,
// [400, 450], 1000+") says and the columns it would be saved with. Saves
// nothing; a 422's err.data.where says where the reading stopped.
// ``lifetimes``: also the Lifetimes view's payload for the unsaved data.
export function readNotation(text, unit = null, { signal, lifetimes = false } = {}) {
  return request("/api/datasets/notation/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text || "", ...(unit ? { unit } : {}), ...(lifetimes ? { lifetimes: true } : {}) }),
    signal,
  });
}

// Save typed text as a dataset: the CSV the same data would be, with its reading.
export function createNotationDataset(name, text, unit, libraryId = null) {
  return withEvent(
    request("/api/datasets/notation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || "", text: text || "", unit: unit || "",
                             ...(libraryId ? { library_id: libraryId } : {}) }),
    }),
    "dataset_upload"
  );
}

// New dataset's "Warranty table": what a pasted shipment-by-return-period table (a Nevada chart) reads as,
// and the life data it would be saved as. Saves nothing; a table that can't be read answers { error }.
// ``layout``: "warranty" (the columns calendar periods, the staircase) or "warranty_age" (periods in service).
export function readWarrantyTable(text, unit = null, layout = "warranty", { signal } = {}) {
  return request("/api/datasets/warranty/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text || "", layout, ...(unit ? { unit } : {}) }),
    signal,
  });
}

// Save a warranty table as a Non-repairable dataset (its life data, with its reading).
export function createWarrantyDataset(name, text, unit, layout = "warranty", libraryId = null) {
  return withEvent(
    request("/api/datasets/warranty", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || "", text: text || "", unit: unit || "", layout,
                             ...(libraryId ? { library_id: libraryId } : {}) }),
    }),
    "dataset_upload"
  );
}

// The dataset page's "Show as text": { text, kind, n_rows, unit } (up to 200 rows).
export function getDatasetNotation(id) {
  return request(`/api/datasets/${id}/notation`);
}

// The columns a new dataset would have (exactly as uploadDataset /
// pasteDataset with the same fields would store them), their facts and the
// server's guessed reading: New dataset's reading screen. Saves nothing.
export function previewDataset(file, noHeader = null, excel = null) {
  const form = new FormData();
  form.append("file", file);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return request("/api/datasets/preview", { method: "POST", body: form });
}

export function previewPastedDataset(content, noHeader = null) {
  return request("/api/datasets/preview-paste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content: content || "", ...(noHeader != null ? { no_header: !!noHeader } : {}) }),
  });
}

// Keep a new reading for a dataset (Change on a fit, or confirming a guessed
// one): later fits use it; models already made keep their own. Answers the
// dataset's detail.
// Only the reading of a dataset's measurements part ({ i, x, m, unit, m_unit }).
export function setDatasetMeasurementsReading(id, measurements) {
  return request(`/api/datasets/${id}/reading`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ measurements }),
  });
}

export function setDatasetReading(id, reading) {
  return request(`/api/datasets/${id}/reading`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reading }),
  });
}

// A dataset's lifetimes (the dataset page's Lifetimes view): one line per
// unit, read with its saved reading, or with ``reading`` (a draft being
// changed; nothing is kept).
export function getDatasetLifetimes(id, reading = null) {
  if (!reading) return request(`/api/datasets/${id}/lifetimes`);
  return request(`/api/datasets/${id}/lifetimes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reading }),
  });
}

export function deleteDataset(id) {
  return request(`/api/datasets/${id}`, { method: "DELETE" });
}
