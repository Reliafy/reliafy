// Which pages the smoke tests open. Routes are read from the router source
// (App.jsx, AppShell.jsx, productPages.jsx), so a new page is covered without
// editing the suite. A new route with a parameter (/things/:id) needs one
// line in DETAIL_IDS below saying where its ids come from: until it has one,
// its test fails and says so.
import { readFileSync } from "node:fs";
import { MOVED, fillMoved } from "../src/redirects.js";

const src = (file) => readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8");

// Every `<Route path=...>` in a file, with the `{flag && ...}` gate in front of
// it (null when ungated: the gate sits between the previous route and this
// one) and whether it only redirects.
function routesIn(file) {
  const text = src(file);
  const found = [];
  let previous = text.indexOf("<Routes>");
  for (const m of text.matchAll(/<Route\s+(?:key=\{[^}]*\}\s+)?path=(?:"([^"]+)"|\{p\.path\})([^\n]*)/g)) {
    const gates = [...text.slice(previous, m.index).matchAll(/\{\s*(!?\w+)\s*&&/g)];
    const gate = gates.length ? gates[gates.length - 1][1] : null;
    previous = m.index + m[0].length;
    for (const path of m[1] ? [m[1]] : productPaths()) {
      found.push({ path, gate, redirect: /<Navigate\b|<\w+Redirect\b/.test(m[2]) });
    }
  }
  return found;
}

// The product pages' paths (App.jsx maps PRODUCT_PAGES to routes).
function productPaths() {
  return [...src("productPages.jsx").matchAll(/^\s*path:\s*"([^"]+)"/gm)].map((m) => m[1]);
}

// The gates in AppShell.jsx, as the /api/config flags behind them.
const GATE_FLAGS = {
  agentEnabled: "reliability_agent", maintenanceEnabled: "maintenance", billing: "billing",
  // Local accounts (a self-hosted organisation's build): off in the smoke run.
  LOCAL_AUTH: "local_accounts",
};

// The signed-in app's pages, minus the catch-all; `flag` is the /api/config
// capability a gated route needs (the test skips it when that's off). The
// earlier addresses (src/redirects.js) are routes too: `redirect`, with the
// `target` they go to.
export function appRoutes() {
  const shell = routesIn("AppShell.jsx").map((r) => ({ ...r, flag: r.gate ? GATE_FLAGS[r.gate] : null }));
  for (const r of shell) {
    if (r.gate && !r.flag) throw new Error(`AppShell.jsx gates ${r.path} on "${r.gate}": add it to GATE_FLAGS in smoke/routes.js`);
  }
  // App.jsx's ungated routes besides the shell itself (/oauth/consent): these
  // draw outside the shell's <main>.
  const top = routesIn("App.jsx")
    .filter((r) => !r.gate && r.path !== "/*" && !BOTH_MODES.has(r.path))
    .map((r) => ({ ...r, flag: null, root: "#root" }));
  const moved = MOVED.map((m) => ({ path: m.path, target: m.to, gate: null, flag: null, redirect: true }));
  return [...shell, ...top, ...moved].filter((r) => r.path !== "*");
}

// Public pages App.jsx routes with sign-in on and off: the guides and share
// pages. The deployed run opens them with the other public pages; the local
// (sign-in off) run has its own test (sharepage.spec.js).
export const BOTH_MODES = new Set(["/guides", "/guides/:slug", "/p/:token"]);

// The public pages (cloud builds: App.jsx gates most on !SELF_HOSTED).
export function publicRoutes() {
  return routesIn("App.jsx").filter((r) => r.gate === "!SELF_HOSTED" || BOTH_MODES.has(r.path));
}

export const hasParam = (path) => path.includes("/:");

// Fill a route's parameter: "/models/m/:id" + "abc" -> "/models/m/abc".
// A route with two parameters (a handbook record's /libraries/:source/:record) takes an id
// "source/record", one part each.
export const fill = (path, id) => {
  const n = (path.match(/:\w+/g) || []).length;
  if (n < 2) return path.replace(/:\w+/, encodeURIComponent(id));
  const parts = String(id).split("/");
  let i = 0;
  return path.replace(/:\w+/g, () => encodeURIComponent(parts[Math.min(i++, parts.length - 1)]));
};

// Where each app route with a parameter gets its records (each `{id, ...}`):
// an API list and how to read them out of it. Every sample (or seeded record)
// is opened, up to MAX_IDS each, so a page that breaks on one kind of record
// (a competing-risks model, a repairable diagram) is caught. Maintenance
// records and the RBD run are made by smoke/seed.js.
export const MAX_IDS = 12;
const list = (key, field = "id") => (body) => (body[key] || []).map((x) => ({ ...x, id: x[field] }));
export const DETAIL_IDS = {
  "/models/m/:id": ["/api/models", list("models")],
  "/models/degradation/:id": ["/api/degradation/models", list("models")],
  "/models/recurrent/:id": ["/api/recurrent/models", list("models")],
  "/models/alt/:id": ["/api/alt/models", list("models")],
  // A condition and life model: smoke/seed.js fits one.
  "/models/joint/:id": ["/api/joint/models", list("models")],
  "/systems/b/:id": ["/api/rbds", list("rbds")],
  "/systems/runs/:runId": ["/api/rbd-runs", list("runs", "run_id")],
  // A fault tree: smoke/seed.js saves one.
  "/systems/fault-trees/:id": ["/api/fault-trees", list("fault_trees")],
  "/data/:id": ["/api/datasets", list("datasets")],
  // An RCM study (the sample delivery truck is seeded).
  "/maintenance/rcm/:id": ["/api/rcm/studies", list("studies")],
  "/strategy/analyses/:id": ["/api/strategy/analyses", list("analyses")],
  // A reliability prediction: smoke/seed.js saves one.
  "/predictions/:id": ["/api/predictions", list("predictions")],
  // Libraries: one library (yours, shared, public or a built-in handbook, whose page lists its records).
  "/libraries/:id": ["/api/libraries", list("libraries")],
  // A built-in handbook's record (its id "source:code").
  "/libraries/:source/:record": ["/api/library/search?page_size=12",
    (body) => (body.results || []).map((r) => ({ ...r, id: r.id.replace(":", "/") }))],
  // An NRC/INL component (its id "source:component:slug").
  "/libraries/:source/components/:component": ["/api/library/components?source=nrc-inl-2020",
    (body) => (body.components || []).map((c) => ({ ...c, id: `${c.source}/${c.id.split(":").pop()}` }))],
  // A maintainability prediction: smoke/seed.js saves one.
  "/maintainability/:id": ["/api/maintainability/predictions", list("predictions")],
  "/risk/:fleetId": ["/api/fleet/tracked", list("fleets")],
  // Fleets with items (the page draws a chart only then): another spec running alongside makes a
  // fleet with none yet, its empty state, which the chart check would call broken. Samples first.
  "/forecasts/:id": ["/api/fleet/fleets", (body) => list("fleets")(body).filter((x) => x.n_items > 0)
    .sort((x, y) => Number(!!y.is_sample) - Number(!!x.is_sample))],
  "/asset-register/positions/:id": ["/api/maintenance/overview", list("tree")],
  // The FME(C)A print view: the same positions.
  "/asset-register/positions/:id/fmea": ["/api/maintenance/overview", list("tree")],
  // A failure report to print: smoke/seed.js files two on 0007's Motor 1.
  "/asset-register/failure-reports/:id/print": ["/api/maintenance/failure-reports", list("reports")],
  "/maintenance/work-orders/:id/print": ["/api/maintenance/work-orders", list("work_orders")],
  "/maintenance/work-orders/:id": ["/api/maintenance/work-orders", list("work_orders")],
  // A work package: smoke/seed.js packages the smoke test position's weekly check.
  "/maintenance/packages/:id": ["/api/maintenance/packages", list("packages")],
  // An asset's plan (any position's or place's id opens it, with or without a record), and the draft of
  // changes smoke/seed.js starts.
  "/maintenance/plans/:id": ["/api/maintenance/overview", list("tree")],
  "/maintenance/plans/drafts/:id": ["/api/maintenance/plan-drafts", list("drafts")],
  "/asset-register/items/:id": ["/api/maintenance/items", list("items")],
  // A request: smoke/seed.js reports two problems on the smoke test position.
  "/maintenance/inbox/:id": ["/api/maintenance/requests", list("requests")],
  // A printed label's address: any asset's id opens its page.
  "/a/:id": ["/api/maintenance/overview", list("tree")],
  // A product: smoke/seed.js adds the smoke test pump skid.
  "/products/:id": ["/api/maintenance/products", list("products")],
  "/asset-register/locations/:id": ["/api/maintenance/locations", list("locations")],
  // A class's old addresses (they open the Explorer's Classes tab on that
  // class: the name is in the target's query, so they name their own ids).
  "/asset-register/classes/:name": ["/api/maintenance/classes", list("classes", "position_class")],
  "/maintenance/classes/:name": ["/api/maintenance/classes", list("classes", "position_class")],
  "/asset-register/parts/:id": ["/api/maintenance/parts", list("parts")],
  // A measuring point's earlier own page (it now redirects into the Explorer's
  // Measurements tab, &point=): every one added (the
  // smoke test position's condition point that smoke/seed.js adds), from the event log.
  "/asset-register/points/:id": ["/api/maintenance/events?type=point.added&limit=500",
    (body) => (body.events || []).map((e) => ({ id: e.payload?.id })).filter((x) => x.id)],
  // A signal channel's earlier own page (now the Measurements tab's &channel=): smoke/seed.js adds a smart plug's power channel on the smoke test position.
  "/asset-register/channels/:id": ["/api/maintenance/signals/channels", list("channels")],
};

// An earlier address with an id takes its records from the page it moved to;
// one whose new page has no id (an old tracking bookmark) opens with any id.
export function idSource(route) {
  if (DETAIL_IDS[route.path]) return DETAIL_IDS[route.path];
  if (route.redirect && route.target) {
    if (hasParam(route.target)) return DETAIL_IDS[route.target];
    return [null, () => [{ id: "any-old-id" }]];
  }
  return undefined;
}

// Pages that draw a chart: the test waits for a Plotly plot on these (true,
// or a test of the record shown). The chart library loads with the first page
// that needs it, so a broken chart chunk shows up here.
const CHART_PAGES = {
  // A chance per check or demand is drawn only where it has an interval.
  "/models/m/:id": (model) => model.kind !== "per_demand",
  "/models/degradation/:id": true,
  "/models/recurrent/:id": true,
  "/models/alt/:id": true,
  "/models/joint/:id": true,
  "/forecasts/:id": true,
  "/risk/:fleetId": true,
  // A failure-finding analysis is one interval, and so is an RCM task card's interval: no chart. An
  // overhaul-and-replace that found overhauls don't pay is one sentence. Which analyses the list
  // holds depends on what other tests saved first, so each is judged by its own kind and headline.
  "/strategy/analyses/:id": (analysis) =>
    !["failure_finding", "on_condition_interval", "failure_finding_interval"].includes(analysis.kind)
    && !(analysis.kind === "overhaul_replace" && /don't pay/.test(analysis.headline || "")),
  // A prediction's Pareto, once a line has a part type.
  "/predictions/:id": (prediction) => prediction.assigned > 0,
};

export function expectsChart(path, record = {}) {
  const rule = CHART_PAGES[path];
  return typeof rule === "function" ? rule(record) : Boolean(rule);
}

// The Explorer is always one asset (?root=): an address that opens it with no
// asset, no row and no ?place lands on the Assets list, to pick one there.
export const ASSETS_LIST = "/asset-register";
export function explorerWithoutAsset(target) {
  const [path, query = ""] = String(target).split("?");
  if (path !== "/asset-register/explorer") return false;
  const q = new URLSearchParams(query);
  return !["root", "sel", "place"].some((k) => q.has(k));
}

// Where an earlier address lands: `from` with an id filled in (and any
// query or #hash) goes to its new page with the same id, query and hash.
export function landing(route, id, suffix = "") {
  if (!hasParam(route.path) && explorerWithoutAsset(route.target)) return ASSETS_LIST + suffix;
  const params = {};
  const names = route.path.match(/:\w+/g) || [];
  // Two parameters take an id "a/b", one part each (as fill does).
  const parts = names.length < 2 ? [String(id)] : String(id).split("/");
  names.forEach((name, i) => { params[name.slice(1)] = encodeURIComponent(parts[Math.min(i, parts.length - 1)]); });
  // The path only: a target's own query (?arrange=items) isn't part of it.
  return fillMoved(route.target, params).split("?")[0] + suffix;
}

// A few earlier addresses with a query or #hash, which must survive the move.
export const REDIRECTS_WITH_QUERY = [
  ["/datasets/d/sample-ds-bearings?compare=arm", "/data/sample-ds-bearings?compare=arm"],
  ["/modelling/new?mode=paste", "/models/new?mode=paste"],
  ["/modelling/m/sample-model-bearings-weibull?from=email#bounds", "/models/m/sample-model-bearings-weibull?from=email#bounds"],
  ["/rcm/studies/sample-rcm-truck?from=email", "/maintenance/rcm/sample-rcm-truck?from=email"],
  ["/strategy/demonstration-test?model=sample-model-bearings-weibull", "/strategy/test-planning?model=sample-model-bearings-weibull"],
  ["/asset-register/positions?place=none", "/asset-register/explorer?arrange=positions&place=none"],
  ["/asset-register/positions?place=none#top", "/asset-register/explorer?arrange=positions&place=none#top"],
  // The Explorer is always one asset: an address with none in it lands on the Assets list.
  ["/maintenance/locations", "/asset-register"],
];
