// Whether to mark Pro-only actions with a "Pro" tag before they're clicked.
// The same rule as the server's premium_compute_allowed (backend/services/
// billing.py): operators, every user when billing is off (self-hosted, the
// single-user mode) and Pro subscribers are entitled, so they see no tags.
// ``billing`` is GET /api/billing's body (null while loading or on error:
// no tags rather than a wrong one).
export function showProTags(billing) {
  if (!billing || !billing.billing_enabled) return false;
  if (billing.admin) return false;
  return billing.plan !== "pro";
}

// Whether a Free (or Agent) user has used up a storage limit (GET /api/billing:
// ``usage`` against ``plan_caps``; the server counts only the user's own items,
// never shared samples). Returns { used, cap } at or past the cap, else null:
// Pro, operators, self-hosted installs and a plan not yet loaded have none.
export function storageCapReached(billing, kind) {
  if (!billing || !billing.billing_enabled || billing.admin) return null;
  const cap = billing.plan_caps?.[kind];
  const used = billing.usage?.[kind];
  if (cap == null || used == null) return null;
  return used >= cap ? { used, cap } : null;
}

// The Free plan's storage limits: the defaults of FREE_MAX_* in
// backend/config.py, in the order of CAPPED_KINDS (backend/services/billing.py).
// The public pricing copy (Landing) reads them from here because a signed-out
// visitor has no GET /api/billing to ask; signed-in pages use the live
// ``caps`` from that call. plan.test.js fails if this drifts from config.py.
export const FREE_CAPS = Object.freeze({
  datasets: 3,
  models: 3,
  rbds: 1,
  degradation_models: 1,
  tracked_items: 3,
  rcm_studies: 1,
  fleets: 1,
  outage_logs: 1,
  fault_trees: 1,
  reliability_predictions: 1,
  maintainability_predictions: 1,
  tree_lines: 5,
  failure_reports: 5,
});

// Each capped kind: [key, label on the Billing page, one, many] — ``one`` and
// ``many`` name a saved item in a sentence ("1 RBD", "3 datasets").
export const CAPPED_KINDS = [
  ["datasets", "Datasets", "dataset", "datasets"],
  ["models", "Models", "model", "models"],
  ["rbds", "RBDs", "RBD", "RBDs"],
  ["degradation_models", "Degradation models", "degradation model", "degradation models"],
  ["tracked_items", "Tracked items", "tracked item", "tracked items"],
  ["rcm_studies", "RCM studies", "RCM study", "RCM studies"],
  ["fleets", "Fleet forecasts", "fleet forecast", "fleet forecasts"],
  ["outage_logs", "Outage logs", "outage log", "outage logs"],
  ["fault_trees", "Fault trees", "fault tree", "fault trees"],
  ["reliability_predictions", "Reliability predictions", "reliability prediction", "reliability predictions"],
  ["maintainability_predictions", "Maintainability predictions", "maintainability prediction", "maintainability predictions"],
  ["tree_lines", "Asset tree (positions, items and locations)", "line in the asset tree", "lines in the asset tree"],
  ["failure_reports", "Failure reports", "failure report", "failure reports"],
];

// "1 RBD", "3 datasets": a count with the kind's noun.
export function capPhrase(kind, caps = FREE_CAPS) {
  const row = CAPPED_KINDS.find(([k]) => k === kind);
  const n = caps?.[kind];
  if (!row || n == null) return null;
  return `${n} ${n === 1 ? row[2] : row[3]}`;
}

// Why a save is greyed at the limit (``hit``: storageCapReached), for the note beside it; "" with room.
// In a team's workspace this person can only view (``hit.viewOnly``, usePlaces), why that is.
export function capReason(kind, hit) {
  if (hit?.viewOnly) return hit.viewOnly;
  return hit ? `The Free plan keeps ${capPhrase(kind, { [kind]: hit.cap })}, and you have ${hit.used}` : "";
}

// What to delete to save another, where the limit is said: one at the limit, more when an account that
// was on Pro is over it ("delete 2 you no longer need to save another. You have 4, and they all stay").
export function overCapText(hit) {
  return `delete ${deleteCount(hit)} you no longer need to save another`
    + (hit.used > hit.cap ? `. You have ${hit.used}, and they all stay` : "");
}
export const deleteCount = (hit) => (hit.used > hit.cap ? String(hit.used - hit.cap + 1) : "one");

// What someone keeps when their Pro plan ends, for Billing: before they pay and while they're on Pro.
// ``data``: GET /api/billing. Each line is what the server does (billing.py, access.py, rbd_runs.py,
// the ingest routes).
export function whenProEnds(data = {}) {
  const caps = data.caps || FREE_CAPS;
  const days = data.run_days;
  return [
    "Everything you've saved stays. You can open it, change it, share it and download it, and links you've shared keep working.",
    `To save a new one you have to be under the Free limit for its kind (${joinAnd(["datasets", "models", "rbds"].map((k) => capPhrase(k, caps)).filter(Boolean))}, for example).`,
    days && `A simulation run on Pro is kept for its ${days.pro} days. New full simulations need Pro.`,
    "A team you own goes read-only for everyone in it. Nothing in it is lost, and it opens again with Pro.",
    "API tokens stop working and aren't deleted: the same ones work again with Pro.",
    "Issues of your reports still open, and so do links to them. You can delete them, not make new ones.",
    "Your libraries stay readable to you. You can delete them or make them private, not add to or share them.",
  ].filter(Boolean);
}

// The features the app calls "part of Pro" beyond the limits, the simulations and the ways in, as rows of the
// Free and Pro table (BillingPage). Each message in the app has its row here (plan.test.js).
export const PRO_FEATURES = Object.freeze([
  { label: "Comparing designs: how much more or less available another saved diagram is", free: "—", pro: "Included" },
  { label: "The cheapest design that meets an availability target", free: "—", pro: "Included" },
  { label: "Fitting a condition and life model", free: "Open and use saved ones", pro: "Included" },
  { label: "Checks and answers only simulation gives: a test plan's check, a replacement calendar's sampling, bootstrap bounds, "
      + "Sobol indices, and standby blocks, missions and fault trees with no exact answer", free: "The exact methods", pro: "Included" },
]);

// Said before a save that takes the last place the Free plan has, not only once it's gone;
// null otherwise.
export function lastPlaceNote(billing, kind) {
  if (!billing?.billing_enabled || billing.admin) return null;
  const cap = billing.plan_caps?.[kind];
  const used = billing.usage?.[kind];
  if (cap == null || used == null || used + 1 !== cap) return null;
  const keeps = capPhrase(kind, billing.plan_caps);
  // That this one can be saved comes first: read before anything is, the limit alone sounds already reached.
  return cap === 1 ? `You can save this one. The Free plan keeps ${keeps}: for another, delete this one or go Pro.`
    : `You can save this one, the last of the ${keeps} the Free plan keeps. For another, delete one or go Pro.`;
}

// On the sub-system picker of an account whose plan keeps one diagram, the one being edited: none of
// its own can be saved to use here. Null otherwise. ``own``: its other saved diagrams.
export function noSubsystemNote(billing, own) {
  if (!billing?.billing_enabled || billing.admin || own > 0 || billing.plan_caps?.rbds !== 1) return null;
  return `The Free plan keeps ${capPhrase("rbds", billing.plan_caps)}, this one, so only the samples can go in it as a sub-system. Go Pro to save another of your own.`;
}

const joinAnd = (parts) =>
  parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;

// The Free plan's storage limits as a few plain lines for a plan card, grouped
// as people think of them. Every capped kind appears exactly once.
export function freeStorageLines(caps = FREE_CAPS) {
  const p = (k) => capPhrase(k, caps);
  const lines = [
    `Save ${joinAnd([p("datasets"), p("models")])}`,
    joinAnd([p("rbds"), p("fault_trees"), p("outage_logs")]),
    joinAnd([p("reliability_predictions"), p("maintainability_predictions")]),
    `Degradation tracking: ${joinAnd([p("degradation_models"), p("tracked_items")])}`,
    joinAnd([p("fleets"), p("rcm_studies")]),
    joinAnd([p("tree_lines"), p("failure_reports")]),
  ];
  return lines.map((l) => l.charAt(0).toUpperCase() + l.slice(1));
}

// A save refused for want of Pro: past a storage limit (the server's 402 with ``code: "cap"``), or in a
// team's workspace by a member on Free. Plain-string errors and other refusals aren't (a team whose
// owner has no Pro: only the owner can change that).
export function isCapRefusal(error) {
  return !!error && typeof error === "object" && (error.code === "cap" || error.code === "member_pro_required");
}

// An error's text, whether it's an Error or already a string.
export function errorText(error) {
  if (!error) return "";
  return typeof error === "string" ? error : error.message || String(error);
}
