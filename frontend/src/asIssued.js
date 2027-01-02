// An issue of a report shows what it showed the day it was made. Most of that is saved with it, but a few
// things a page works out as it's drawn: a forecast that says "From today", the currency before a cost, the
// day a timestamp fell on. While an issue is open these come from the issue (its `as_of`) and not from the
// workspace or the clock.
//
// It holds for the address the issue is open at and no other. The formatters are plain functions called from
// everywhere (money.js, workspaceDate.js), and a page is first drawn before the one it replaces is taken
// down: a form opened from an issue must not start on the issue's date.

let shown = null; // { at, today, timeZone, currency }

// The page and, in the app, which issue (``?issue=``). The rest of the address may move while it's read.
const here = () => (typeof window === "undefined" ? ""
  : `${window.location.pathname}#${new URLSearchParams(window.location.search).get("issue") || ""}`);

// `asOf`: an issue's { today, time_zone, currency }; null when a page that isn't an issue is shown.
export function showAsIssued(asOf) {
  shown = asOf ? { at: here(), today: asOf.today || null, timeZone: asOf.time_zone || null, currency: asOf.currency || null } : null;
}

// What the open issue was read with, or null when none is open here.
export const asIssued = () => (shown && shown.at === here() ? shown : null);
