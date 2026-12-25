import { request, withEvent } from "./core.js";

// ---- Datasets --------------------------------------------------------------

export function listDatasets() {
  return request("/api/datasets");
}

export function getDataset(id) {
  return request(`/api/datasets/${id}`);
}

// A window of a dataset's rows (the dataset page's "Show all rows"): ``limit``
// rows from ``offset`` (0-based), with the table's columns and row count.
export function getDatasetRows(id, { part = "life", offset = 0, limit = 200 } = {}) {
  const q = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (part === "measurements") q.set("part", "measurements");
  return request(`/api/datasets/${encodeURIComponent(id)}/rows?${q}`);
}

// Split a dataset by a column and compare the groups (log-rank, RMST, Gray's).
// ``body`` = { time_column, group_column, censor_column?, count_column?,
// cause_column?, c_invert?, groups?, reference?, tau?, unit? }.
export function compareGroups(datasetId, body) {
  return request(`/api/datasets/${datasetId}/compare-groups`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Save a dataset for each value of ``column``, each read as this one is: { datasets: [{ id, name, n_rows,
// reused? }], left_out }.
export function datasetsByGroup(datasetId, column) {
  return withEvent(request(`/api/datasets/${datasetId}/by-group`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ column }),
  }), "dataset_upload");
}

// Upload a CSV as a standalone dataset. The same rows under the same name and reading come back as
// the saved dataset (``reused``); otherwise a new one is made (``same_rows_as`` names a look-alike).
// An Excel workbook works too: ``excel`` = { sheet, headerRow } picks the
// sheet and header row (headerRow 0 = none), converted to CSV server-side.
// ``noHeader``: true / false says whether the first row is data; null lets
// the server guess (a first row of only numbers is data, #434).
// ``reading``: how its columns are read for modelling (datasetReading.js),
// kept with the dataset.
// ``libraryId``: also add the dataset to that library of yours as a snapshot (all or nothing; the
// answer's ``library`` says what was added).
export function uploadDataset(file, name, noHeader = null, excel = null, reading = null, libraryId = null) {
  const form = new FormData();
  form.append("file", file);
  if (name) form.append("name", name);
  if (reading) form.append("reading", JSON.stringify(reading));
  if (libraryId) form.append("library_id", libraryId);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return withEvent(request("/api/datasets", { method: "POST", body: form }), "dataset_upload");
}

// One sheet saved as several datasets, split by ``datasetCol`` (one per
// value, named by it; "<value> – <source>" when the name is taken): the Data
// section's upload. ``noHeader`` as for uploadDataset; an Excel sheet comes
// already converted to CSV. Answers { datasets: [{ id, name, n_rows, reused? }],
// left_out }.
export function uploadSplitDatasets(file, source, datasetCol, noHeader = false, reading = null, libraryId = null) {
  const form = new FormData();
  form.append("file", file);
  if (reading) form.append("reading", JSON.stringify(reading));
  if (libraryId) form.append("library_id", libraryId);
  if (source) form.append("name", source);
  form.append("no_header", noHeader ? "true" : "false");
  form.append("dataset_col", datasetCol);
  return withEvent(request("/api/datasets", { method: "POST", body: form }), "dataset_upload");
}

// ---- A dataset's parts: its measurements (readings on its units at ages),
// or life data for a dataset of readings alone. ``part`` is "measurements"
// or "life". Files and pastes take the same options as a new dataset. The
// answer is the dataset's detail (with ``measurements``).
export function uploadDatasetPart(id, part, file, noHeader = null, excel = null) {
  const form = new FormData();
  form.append("file", file);
  if (noHeader != null) form.append("no_header", noHeader ? "true" : "false");
  if (excel?.sheet) form.append("sheet", excel.sheet);
  if (excel && excel.headerRow != null) form.append("header_row", String(excel.headerRow));
  return withEvent(request(`/api/datasets/${id}/${part}`, { method: "PUT", body: form }), "dataset_upload");
}

export function pasteDatasetPart(id, part, content, noHeader = null) {
  return withEvent(
    request(`/api/datasets/${id}/${part}/paste`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: content || "", ...(noHeader != null ? { no_header: !!noHeader } : {}) }),
    }),
    "dataset_upload"
  );
}

export function removeMeasurements(id) {
  return request(`/api/datasets/${id}/measurements`, { method: "DELETE" });
}

// Split one table of life data and readings into the dataset's two parts
// (the server's plan, ``profile.split``, with any overrides in ``plan``).
export function splitDataset(id, plan = {}) {
  return request(`/api/datasets/${id}/split`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(plan || {}),
  });
}

export function renameDataset(id, name) {
  return request(`/api/datasets/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}
