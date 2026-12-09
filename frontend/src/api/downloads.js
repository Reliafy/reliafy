import { downloadFile, unlockHeaders, withEvent } from "./core.js";

// ---- File downloads -----------------------------------------------------------

// "Download CSV" on the dataset page: the rows as saved (every row, not the
// preview). ``part`` "measurements" gives the readings part when there is one.
export function downloadDatasetCsv(id, part = "life", name = "dataset") {
  const q = part === "measurements" ? "?part=measurements" : "";
  return downloadFile(`/api/datasets/${encodeURIComponent(id)}/csv${q}`, `${name || "dataset"}.csv`);
}

export const PYTHON_EXPORT_TIP =
  "A standalone script that rebuilds this diagram with SurPyval + RePyability and runs it locally.";

// "Download as Python": a standalone SurPyval + RePyability script that
// rebuilds a saved RBD and runs the same calculation locally. Free for every
// viewer of the diagram.
// ``t``: the Calculator's "Evaluate at t", for the script to rank importance at.
export function downloadRbdPython(id, t = null) {
  const at = t != null && Number(t) > 0 ? `?t=${encodeURIComponent(Number(t))}` : "";
  return withEvent(
    downloadFile(`/api/rbds/${encodeURIComponent(id)}/export.py${at}`, "rbd.py"),
    "rbd_export_python"
  );
}

export const JSON_EXPORT_TIP =
  "The diagram in RePyability's JSON format: load it in Python with rbd_from_json, or import it back into Reliafy.";

// "Download as RePyability JSON" (#174): the saved diagram as RePyability's
// to_json document (plus Reliafy's labels and layout, which RePyability
// ignores). Free for every viewer, like the Python download.
export function downloadRbdJson(id) {
  return withEvent(
    downloadFile(`/api/rbds/${encodeURIComponent(id)}/export.json`, "rbd.json"),
    "rbd_export_json"
  );
}

// The same download for a publicly linked RBD (no sign-in needed; a
// protected link sends its unlock token).
export function downloadPublicRbdPython(token, unlock) {
  return downloadFile(`/api/public/${encodeURIComponent(token)}/export.py`, "rbd.py", {
    headers: unlockHeaders(unlock),
  }, (u, o) => fetch(u, o));
}

// The same download for a publicly linked model (life, repairable, degradation).
export function downloadPublicModelPython(token, unlock) {
  return downloadFile(`/api/public/${encodeURIComponent(token)}/export.py`, "model.py", {
    headers: unlockHeaders(unlock),
  }, (u, o) => fetch(u, o));
}
