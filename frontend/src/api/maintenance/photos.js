import { authedFetch, postJson, request } from "../core.js";

// Photos (Reliafy Maintenance). The image endpoints need auth, so <img> tags
// get object URLs from these blobs rather than a plain src.
export async function getMaintenancePhotoBlob(photoId, size = "thumb") {
  const res = await authedFetch(`/api/maintenance/photos/${photoId}?size=${size}`);
  if (!res.ok) throw new Error(`Photo failed to load (${res.status})`);
  return res.blob();
}

export function uploadMaintenancePhoto(targetId, file, caption = "") {
  const q = new URLSearchParams({ target_id: targetId, caption });
  return request(`/api/maintenance/photos?${q}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
}

export function removeMaintenancePhoto(photoId) {
  return request(`/api/maintenance/photos/${photoId}`, { method: "DELETE" });
}

// Where a photo shows: link it to one more position, location, item or work
// order; unlink it from one (never its last); or move it (off fromId, or off
// everywhere else). Each returns the photo with `on`, every place it shows.
export function linkMaintenancePhoto(photoId, targetId) {
  return postJson(`/api/maintenance/photos/${photoId}/link`, { target_id: targetId });
}

export function unlinkMaintenancePhoto(photoId, targetId) {
  return postJson(`/api/maintenance/photos/${photoId}/unlink`, { target_id: targetId });
}

export function moveMaintenancePhoto(photoId, targetId, fromId = null) {
  return postJson(`/api/maintenance/photos/${photoId}/move`, { target_id: targetId, from_id: fromId });
}

export function setMaintenanceCoordinates(nodeId, lat, lon, source = "manual") {
  return postJson("/api/maintenance/coordinates", { node_id: nodeId, lat, lon, source });
}

export function createMaintenancePhotoLink(targetId) {
  return postJson("/api/maintenance/photo-links", { target_id: targetId });
}
