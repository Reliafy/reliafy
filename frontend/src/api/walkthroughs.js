import { request } from "./core.js";

// ---- Guided walkthroughs (#32) ----------------------------------------------

// Claim a walkthrough's one automatic start for this user: { start: bool },
// true only the first time (frontend/src/components/Walkthrough.jsx).
export function claimWalkthroughAutoStart(id) {
  return request("/api/me/walkthroughs/auto", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id }),
  });
}
