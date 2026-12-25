// Earlier addresses of the app's pages, and where each one lives now.
//
// The menu moved to Design · Operate · Analyse, and then to one flat list
// (Home · Assets · Maintenance · Modelling · Decisions; no address moved for
// that): Modelling became Models and
// Data, RBDs became Systems, Fleet became Forecasts (its degradation tracking
// moved to Models, then to Operate › Risk as Condition monitoring), the RCM
// studies became the RCM on the asset tree (Assets › Explorer), and Reliafy
// Maintenance's register moved to Assets. Links saved before then (emails, share notices,
// bookmarks, API and MCP results, guides and posts) must keep working, so
// every old address redirects to its page's new one with the same ids, query
// and #hash (AppShell.jsx draws a route for each row).
//
// Pure data: AppShell.jsx, navigation.test.js, the smoke suite
// (smoke/routes.js) and the server's list of app roots
// (backend/tests/test_spa_routes.py) all read it.
//
import { EXPLORER_PARTS_CLASSES_TABS } from "./explorerTabs.js";
import { ORDERS_PATH, PACKAGES_PATH } from "./maintenanceOrders.js";
import { REQUESTS_PATH } from "./maintenanceRequests.js";

// A `:name` in `to` takes the value of the same `:name` in `path`.
//
// Parts and stock and Classes are hidden tabs of the Explorer for now
// (explorerTabs.js, EXPLORER_PARTS_CLASSES_TABS): while they are, their old
// pages' addresses land on the Assets list (the Explorer is always one asset,
// picked there) and carry no ?scope, ?show or ?class, which only those tabs read.
// Switched on again, they open the tabs as they were.
const EXPLORER = "/asset-register/explorer";
const RCM_STUDIES_PATH = "/maintenance/rcm";
const ASSETS = "/asset-register";
const tabAt = (query) => (EXPLORER_PARTS_CLASSES_TABS ? `${EXPLORER}?${query}` : ASSETS);

// Where Assets' Parts and stock and Classes live now, for links: the same
// place their old addresses redirect to, without the extra hop. A class's
// name opens its panel.
export const partsPath = () => tabAt("tab=parts&scope=all");
// Whether Parts and stock can be seen anywhere (its Explorer tab switched on): while it's
// hidden, partsPath() is only the Assets list, so a link that promises parts mustn't use it.
export const partsShown = () => EXPLORER_PARTS_CLASSES_TABS;
// A position's empty Parts list (SPC-J03): it names the parts catalogue as a link only where Parts and
// stock is switched on; off, partsPath() lands on the Assets list, so the sentence ends without it.
export const NO_PARTS_TEXT = "No parts listed. Add the part that replaces what's fitted, and the kits and consumables its maintenance uses";
export const partsCatalogueLinked = () => !!partsShown();
export const classesPath = (name) =>
  tabAt(name == null ? "tab=classes&scope=all" : `tab=classes&scope=all&class=${encodeURIComponent(name)}`);

// A position class's own page, for a link from a position: its panel on the Classes tab when that's
// switched on, else its row in Fleet forecasts (?class= opens its whole forecast: the periods, the
// positions most at risk, the spares and how many to hold). A class with no fitted model isn't in
// that list, so the page then lists the classes that have one.
export const positionClassPath = (name) =>
  (EXPLORER_PARTS_CLASSES_TABS ? classesPath(name) : `/forecasts?class=${encodeURIComponent(name)}`);

export const MOVED = [
  // The reliability data library moved from Data to Models (9 Nov 2026), then to Libraries with
  // the user's own libraries (13 Nov 2026): every handbook page keeps its ids.
  { path: "/data/library", to: "/libraries" },
  { path: "/models/library", to: "/libraries" },
  { path: "/models/library/:id", to: "/libraries/:id" },
  { path: "/models/library/:source/:record", to: "/libraries/:source/:record" },
  { path: "/models/library/:source/components/:component", to: "/libraries/:source/components/:component" },
  // Modelling → Analyse › Models and Analyse › Data.
  { path: "/modelling", to: "/models" },
  { path: "/modelling/models", to: "/models" },
  { path: "/modelling/data", to: "/data" },
  { path: "/modelling/data/:id", to: "/data/:id" },
  { path: "/modelling/life", to: "/models/life" },
  { path: "/modelling/new", to: "/models/new" },
  { path: "/modelling/m/:id", to: "/models/m/:id" },
  { path: "/modelling/degradation", to: "/models/degradation" },
  { path: "/modelling/degradation/:id", to: "/models/degradation/:id" },
  { path: "/modelling/recurrent", to: "/models/recurrent" },
  { path: "/modelling/recurrent/new", to: "/models/recurrent/new" },
  { path: "/modelling/recurrent/:id", to: "/models/recurrent/:id" },
  { path: "/modelling/alt", to: "/models/alt" },
  { path: "/modelling/alt/new", to: "/models/alt/new" },
  { path: "/modelling/alt/:id", to: "/models/alt/:id" },
  { path: "/modelling/joint", to: "/models/joint" },
  { path: "/modelling/joint/new", to: "/models/joint/new" },
  { path: "/modelling/joint/:id", to: "/models/joint/:id" },
  // Datasets (before they moved into Modelling) → Analyse › Data.
  { path: "/datasets", to: "/data" },
  { path: "/datasets/list", to: "/data" },
  { path: "/datasets/d/:id", to: "/data/:id" },
  // RBDs → Design › Systems.
  { path: "/rbds", to: "/systems/rbds" },
  { path: "/rbds/list", to: "/systems/rbds" },
  { path: "/rbds/b", to: "/systems/b" },
  { path: "/rbds/b/:id", to: "/systems/b/:id" },
  { path: "/rbds/runs", to: "/systems/runs" },
  { path: "/rbds/runs/compare", to: "/systems/runs/compare" },
  { path: "/rbds/runs/:runId", to: "/systems/runs/:runId" },
  // Fleet → Analyse › Forecasts; its degradation tracking → Operate › Risk.
  { path: "/fleet", to: "/forecasts" },
  { path: "/fleet/forecasts", to: "/forecasts" },
  { path: "/fleet/forecasts/:id", to: "/forecasts/:id" },
  { path: "/fleet/tracking", to: "/risk" },
  { path: "/fleet/tracking/:fleetId", to: "/risk/:fleetId" },
  // Degradation tracking, once a child of Model → Operate › Risk:
  // the tracked items are a model in use, now Condition monitoring.
  { path: "/models/tracking", to: "/risk" },
  { path: "/models/tracking/:fleetId", to: "/risk/:fleetId" },
  // Older Strategy addresses. Tracking bookmarks carried a MODEL id, and
  // fleets have their own ids now, so they open the tracking list.
  { path: "/strategy/analyses", to: "/strategy" },
  { path: "/strategy/tracking", to: "/risk" },
  { path: "/strategy/tracking/:modelId", to: "/risk" },
  // The Demonstration test page is Test planning's first tab.
  { path: "/strategy/demonstration-test", to: "/strategy/test-planning" },
  // RCM studies were first at /rcm; they live under Maintenance.
  { path: "/rcm", to: RCM_STUDIES_PATH },
  { path: "/rcm/studies", to: RCM_STUDIES_PATH },
  { path: "/rcm/studies/:id", to: "/maintenance/rcm/:id" },
  // Maintenance's own page (what's due, the open work orders) → its sub-pages:
  // Maintenance › Orders, with tabs for the open work orders, what's due soon and
  // the closed ones. Its ?location= filter comes along.
  { path: "/maintenance", to: ORDERS_PATH },
  // Reliafy Maintenance's register → Operate › Assets. (The positions tree is
  // Assets › Explorer, and Assets opens on the top-level places.)
  { path: "/maintenance/positions/:id", to: "/asset-register/positions/:id" },
  // The register's items list, then the Explorer's Items arrangement, then the
  // Items page (all gone): Assets, whose Explorer holds every item.
  { path: "/maintenance/items", to: "/asset-register" },
  { path: "/items", to: "/asset-register" },
  { path: "/maintenance/items/:id", to: "/asset-register/items/:id" },
  { path: "/maintenance/locations", to: "/asset-register/explorer?arrange=locations" },
  { path: "/maintenance/locations/:id", to: "/asset-register/locations/:id" },
  { path: "/maintenance/classes", to: tabAt("tab=classes&scope=all") },
  { path: "/maintenance/classes/:name", to: tabAt("tab=classes&scope=all&class=:name") },
  { path: "/maintenance/parts", to: tabAt("tab=parts&scope=all") },
  { path: "/maintenance/parts/:id", to: "/asset-register/parts/:id" },
  // What people send from the field is in Requests, with the problems reported in the browser.
  { path: "/maintenance/field-reports", to: REQUESTS_PATH },
  // Design › Systems opens on its RBDs, the list of diagrams, at their own address.
  { path: "/systems", to: "/systems/rbds" },
  // Assets › Positions and Locations → one page, Assets › Explorer, arranged
  // by each (their ?place= and ?sel= come along); Assets › Items → the
  // Assets list. Each one's own pages (/asset-register/positions/:id and so on) stay.
  { path: "/asset-register/positions", to: "/asset-register/explorer?arrange=positions" },
  { path: "/asset-register/items", to: "/asset-register" },
  { path: "/asset-register/locations", to: "/asset-register/explorer?arrange=locations" },
  // The menu's preview-only placeholder for FMECA: the working version is the
  // Explorer's FME(C)A tab. (Fault trees have their own page now.)
  { path: "/systems/fmeca", to: "/asset-register/explorer?tab=fmea" },
  // Assets › Parts and stock and Classes → tabs of the asset tree (the
  // Explorer's Parts and stock and Classes tabs, while shown), on everything (?scope=all:
  // "Show all parts" / "Show all classes" ticked) as the pages were. A class's
  // own address opens its panel (?class=); the parts catalogue as structures
  // (Product structure) is the Parts and stock tab's Structure view. Each
  // part's own page (/asset-register/parts/:id) stays.
  { path: "/asset-register/parts", to: tabAt("tab=parts&scope=all") },
  { path: "/asset-register/classes", to: tabAt("tab=classes&scope=all") },
  { path: "/asset-register/classes/:name", to: tabAt("tab=classes&scope=all&class=:name") },
  { path: "/systems/structure", to: tabAt("tab=parts&scope=all&show=structure") },
];

// Where an old address goes: `pathname` (no query or hash) matched against
// MOVED, with its ids carried over; null when it hasn't moved.
export function movedTo(pathname) {
  const parts = pathname.replace(/\/+$/, "").split("/");
  for (const m of MOVED) {
    const pattern = m.path.split("/");
    if (pattern.length !== parts.length) continue;
    const params = {};
    const fits = pattern.every((seg, i) => {
      if (!seg.startsWith(":")) return seg === parts[i];
      params[seg.slice(1)] = parts[i];
      return parts[i] !== "";
    });
    if (fits) return fillMoved(m.to, params);
  }
  return null;
}

// `to` with each `:name` replaced by its (already URL-encoded) value.
export function fillMoved(to, params) {
  return to.replace(/:(\w+)/g, (_, name) => params[name] ?? "");
}

// Where an old address lands with its own query (`search`, "?a=1" or "") and
// #hash: `to`'s query first, then the old address's other keys, so
// /asset-register/positions?arrange=flat&sel=p1 lands arranged by positions
// (Flat is gone) with p1 picked, and /asset-register/locations?sel=l1
// arranged by locations with l1 picked.
// A `to` with no query keeps the old query exactly as it was.
export function movedHref(to, search = "", hash = "") {
  const [path, own] = to.split("?");
  if (!own) return to + search + hash;
  const q = new URLSearchParams(own);
  const old = new URLSearchParams(search);
  for (const [k, v] of old) if (!q.has(k)) q.append(k, v);
  return `${path}?${q}${hash}`;
}

// Where an earlier address lands in this deployment: its row's `to`, except that
// with work management turned off (workManagement.js) Maintenance's own address opens
// on Packages, its landing page then, rather than on Orders. `cmms`: false for an account with the
// asset tree and failure reports alone, whose Maintenance is RCM studies, as its menu entry opens.
export function movedTarget(row, { workOrders = true, cmms = true } = {}) {
  if (!cmms && row.to === ORDERS_PATH) return RCM_STUDIES_PATH;
  if (!workOrders && row.to === ORDERS_PATH) return PACKAGES_PATH;
  return row.to;
}
