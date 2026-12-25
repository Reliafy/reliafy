import { request } from "./core.js";

// ---- Billing & AI credits --------------------------------------------------

// Plan/credit status + caps/usage + available packs.
export function getBilling() {
  return request("/api/billing");
}

// Start a Stripe Checkout for a one-time credit pack; returns { url }.
export function buyCredits(packId) {
  return request("/api/billing/checkout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pack_id: packId }),
  });
}

// Start a Stripe Checkout for the Pro subscription; returns { url }.
export function subscribePro() {
  return subscribe("pro");
}

// A grandfathered subscriber to the retired Agent plan moving to Pro is
// switched on their existing subscription server-side; { url } is then just
// the billing page.
function subscribe(plan) {
  return request("/api/billing/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ plan }),
  });
}

// Open the Stripe billing portal; returns { url }.
export function billingPortal() {
  return request("/api/billing/portal", { method: "POST" });
}
