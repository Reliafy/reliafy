// The Orders page's saved views: a tab and its filters under a name, somebody's own or everyone's
// (components/OrderViews.jsx; backend/maintenance/order_views.py). The page's address holds the filters, so a view
// is an address with a name. Pure functions.
import { sameHorizon } from "./horizon.js";
import { DUE_DEFAULT, ordersPath } from "./maintenanceOrders.js";

// What each tab is narrowed by, as the server keeps it.
const KEYS = {
  open: ["location", "kind", "q", "person", "priority"],
  due: ["location", "q", "days", "weeks"],
  closed: ["q", "person", "priority"],
};

// The filters on show: {key: value}, from the page's address. Due soon's horizon is always said, so a view of it
// looks as far ahead for everybody, whatever each of them last chose.
export function filtersNow(tab, params, horizon) {
  const out = {};
  for (const key of KEYS[tab]) {
    const value = (params.get(key) || "").trim().replace(/\s+/g, " ");
    if (value && key !== "days" && key !== "weeks") out[key] = value;
  }
  if (tab === "due" && horizon) out[horizon.unit] = String(horizon.value);
  return out;
}

// Whether there's anything to keep: a tab as it opens is no view.
export const isNarrowed = (tab, filters, horizon) =>
  Object.keys(filters).some((k) => k !== "days" && k !== "weeks") || (tab === "due" && !sameHorizon(horizon, DUE_DEFAULT));

const same = (a, b) => {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((k) => a[k] === b[k]);
};

// The saved view that's on show, or null.
export const viewNow = (views, tab, filters) => (views || []).find((v) => v.tab === tab && same(v.filters, filters)) || null;

export const viewPath = (view) => ordersPath(view.tab, view.filters);

// The drop-down's rows: no view, then each by name; two of one name (somebody's own and everyone's) say whose.
export function viewChoices(views) {
  const twice = (v) => views.some((x) => x.id !== v.id && x.name.toLowerCase() === v.name.toLowerCase());
  return [{ value: "", label: "Saved views" }, ...views.map((v) => ({
    value: v.id, label: v.name + (twice(v) ? (v.everyone ? " (everyone's)" : " (mine)") : "") }))];
}

// The view a new one of this name would take the place of: names are used once among somebody's own, and once
// among everyone's.
export const viewNamed = (views, name, everyone) => (views || []).find((v) =>
  v.everyone === everyone && v.name.toLowerCase() === name.trim().replace(/\s+/g, " ").toLowerCase()) || null;
