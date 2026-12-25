import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import {
  ENTRIES, MENU_ENTRIES, RESERVED_IDS, ROLES, ROLE_IDS, activeEntry, activeTrail, buildMenu, childActive, crumbsFor,
  datasetPath, entryActive, flatEntries, homeCards, itemPath, liveEntries, rolesInUse,
} from "./navigation.js";
import { MOVED, classesPath, movedHref, movedTo, partsPath, positionClassPath } from "./redirects.js";
import { EXPLORER_PARTS_CLASSES_TABS } from "./explorerTabs.js";
import { PLANNED } from "./plannedPages.js";
import { DEFAULT_CONFIG, settledConfig } from "./appConfig.js";
import { appRoutes, hasParam } from "../smoke/routes.js";

const ALL = { maintenance: true, tree: true, work_orders: true, agent: true, risk: true };
const PREVIEW = { ...ALL, preview: true };
const EVERYTHING = { ...PREVIEW, approvals: true, my_work: true };
const ids = (entries) => entries.map((e) => e.id);
// Every page the menu links to, at every level (a group has no page of its own).
const everyLink = (entries) => flatEntries(entries).flatMap((e) => [e.to, ...(e.children || []).map((c) => c.to)]);
const PAGES = new Set(appRoutes().filter((r) => !r.redirect).map((r) => r.path));
const find = (live, id) => flatEntries(live).find((e) => e.id === id);
const kids = (live, id) => find(live, id)?.children?.map((c) => c.label) || [];

// Pages that aren't in the menu themselves, and where they're opened from.
const REACHED_FROM = {
  "/": "redirects to Home",
  "/models/new": "Models › New model, Home's starts, a dataset's Fit menu",
  "/models/recurrent/new": "Models › Repairable › New model",
  "/models/alt/new": "Models › Accelerated life › New model",
  "/models/degradation/new": "Models › Degradation › New model, a dataset's Fit menu, Time to the limit",
  "/models/joint/new": "Models › Condition and life › New model",
  "/maintainability/new": "Maintainability prediction › New prediction",
  "/systems/b": "RBDs › New diagram, Home's starts",
  "/predictions/new": "Reliability prediction › New prediction, a product's Analysis tab",
  "/systems/runs/compare": "Simulation runs › Compare",
  "/asset-register/explorer": "an asset on Assets' landing page, and every position's, location's and item's breadcrumbs",
  "/strategy/test-planning/sequential": "Test planning's tabs",
  "/strategy/test-planning/life": "Test planning's tabs",
  "/strategy/test-planning/accelerated": "Test planning's tabs",
  "/strategy/test-planning/comparison": "Test planning's tabs",
  "/strategy/test-planning/growth": "Test planning's tabs",
  "/requirements": "a preview-only placeholder, by address",
  "/failures": "a preview-only placeholder, by address",
  "/asset-register/fleets": "a preview-only placeholder, by address",
  "/maintenance/work-orders/print": "ticked rows on Orders, a week on the calendar, and My work",
  "/asset-register/labels": "Print labels… on an asset's, item's or place's ⋯ menu, a branch of the Explorer, and Stores' ⋯ menu",
  "/settings": "the menu's Account group",
  "/billing": "the menu's Account group",
  "/organisation": "the menu's Account group, for administrators where local accounts are on (self-hosted)",
  "/api-docs": "the menu's Account group",
  "/team": "the top bar's team settings",
  "/data-model": "graph-access users: the menu's Account group where the preview is on, or by address",
  "/changes": "Home's What changed panel",
  "/systems/fault-trees/new": "Fault trees' New fault tree",
  "/oauth/consent": "an MCP client's sign-in",
};

test("every page in the app is in the menu or opened from a page that is", () => {
  const menu = new Set(everyLink(liveEntries(EVERYTHING)));
  const missing = [...PAGES]
    .filter((p) => !hasParam(p) && !p.startsWith("/api-docs/"))
    .filter((p) => !menu.has(p) && !REACHED_FROM[p]);
  assert.deepEqual(missing, []);
});

test("Requests is under Maintenance for everyone who has it, work orders on or off, with a count of the new ones", () => {
  const live = liveEntries({ maintenance: true, tree: true });
  const entry = find(live, "maintenance").children.find((c) => c.label === "Requests");
  assert.equal(entry.to, "/maintenance/inbox");
  assert.equal(entry.count, "new_requests");
  // Maintenance still opens on the plan with work orders off.
  assert.equal(find(live, "maintenance").children[0].label, "Packages");
  assert.ok(!kids(liveEntries({}), "maintenance").includes("Requests"));
});

test("Approvals is under Maintenance only where a team uses them, with a count of what waits", () => {
  assert.ok(!kids(liveEntries(ALL), "maintenance").includes("Approvals"));
  const live = liveEntries({ ...ALL, approvals: true });
  assert.deepEqual(kids(live, "maintenance"), ["Orders", "Calendar", "Packages", "Requests", "Plans", "Stores", "Performance", "Required by law", "Approvals", "RCM studies"]);
  assert.equal(find(live, "maintenance").children.find((c) => c.label === "Approvals").count, "waiting");
});

test("every menu link is a page of the app", () => {
  for (const has of [{}, ALL, PREVIEW, EVERYTHING]) {
    for (const to of everyLink(liveEntries(has))) assert.ok(PAGES.has(to), to);
  }
});

test("the menu is one flat list: Home, Products, Assets, Maintenance, Modelling, Libraries, Decisions, Reports, the Agent", () => {
  const { main } = buildMenu({ has: ALL });
  assert.deepEqual(ids(main), ["home", "products", "assets", "maintenance", "modelling", "libraries", "decisions", "reports", "agent"]);
  assert.deepEqual(main.map((e) => e.label),
    ["Home", "Products", "Assets", "Maintenance", "Modelling", "Libraries", "Decisions", "Reports", "Reliability Agent"]);
  // No section headings any more.
  for (const e of ENTRIES) assert.equal(e.section, undefined, e.id);
});

test("Modelling and Decisions are groups: their entries, each with its children", () => {
  const live = liveEntries(ALL);
  const group = (id) => live.find((e) => e.id === id).entries.map((e) => e.label);
  assert.deepEqual(group("modelling"), ["Data", "Models", "Reliability prediction", "Maintainability prediction", "System models"]);
  assert.deepEqual(kids(live, "prediction"), []);
  assert.deepEqual(group("decisions"), ["Strategy", "Forecasts", "Risk"]);
  assert.deepEqual(kids(live, "data"), []);
  assert.deepEqual(kids(live, "models"), ["Non-repairable", "Repairable", "Accelerated life", "Degradation",
    "Condition and life"]);
  // Libraries is its own entry after Modelling: it opens on All libraries.
  assert.deepEqual(kids(live, "libraries"), ["All libraries", "Data", "Models"]);
  assert.deepEqual(kids(live, "maintainability"), []);
  assert.deepEqual(kids(live, "systems"), ["RBDs", "Fault trees", "Simulation runs"]);
  assert.deepEqual(kids(live, "strategy"), ["Optimal replacement", "Compare two models", "Failure finding",
    "Overhaul and replace", "Test planning"]);
  assert.deepEqual(kids(live, "forecasts"), ["Fleet forecasts", "Spares forecast", "Hours forecast", "Cost forecast"]);
  assert.deepEqual(kids(live, "risk"), ["Condition monitoring"]);
  // Assets is one entry with no children; Maintenance opens on Orders and lists it,
  // then Packages and the RCM studies.
  assert.deepEqual(kids(live, "assets"), []);
  assert.deepEqual(kids(live, "maintenance"), ["Orders", "Calendar", "Packages", "Requests", "Plans", "Stores", "Performance", "Required by law", "RCM studies"]);
  // Three levels at most: a group's entries have children, never entries.
  for (const e of live) for (const x of e.entries || []) assert.equal(x.entries, undefined, x.id);
});

test("a group opens on its first live entry; an entry with no landing page opens on its first child", () => {
  const live = liveEntries(ALL);
  const to = (id) => find(live, id)?.to || live.find((e) => e.id === id).to;
  assert.equal(live.find((e) => e.id === "modelling").to, "/data");
  assert.equal(live.find((e) => e.id === "decisions").to, "/strategy");
  // Entries with a landing page of their own open on it.
  assert.equal(to("data"), "/data");
  assert.equal(to("models"), "/models");
  assert.equal(to("strategy"), "/strategy");
  assert.equal(to("forecasts"), "/forecasts");
  // System models and Risk open on, and list, their first child.
  assert.equal(to("systems"), "/systems/rbds");
  assert.equal(find(live, "systems").children[0].to, "/systems/rbds");
  assert.equal(to("risk"), "/risk");
  assert.equal(find(live, "risk").children[0].label, "Condition monitoring");
  assert.equal(to("assets"), "/asset-register");
  assert.equal(to("maintenance"), "/maintenance/work-orders");
  assert.equal(to("libraries"), "/libraries");
  assert.equal(find(live, "libraries").children[0].label, "All libraries");
});

test("a menu word is the title of the page it opens", () => {
  // The page titles (SectionHeader's title) of each entry's landing page.
  const TITLES = {
    home: "Home", products: "Products", assets: "Assets", maintenance: "Maintenance", data: "Data", models: "Models",
    prediction: "Reliability prediction",
    strategy: "Strategy", forecasts: "Forecasts", reports: "Reports", agent: "Reliability Agent",
    maintainability: "Maintainability prediction",
  };
  for (const e of MENU_ENTRIES) {
    if (e.opensOnFirstChild) continue;
    assert.equal(e.label, TITLES[e.id], e.id);
  }
  // Those that open on a child: that child names the page (RBDs; Condition monitoring).
  const live = liveEntries(ALL);
  assert.equal(find(live, "risk").children[0].label, "Condition monitoring");
  assert.equal(find(live, "systems").children[0].label, "RBDs");
});

test("an entry's landing page is never also one of its children", () => {
  for (const has of [{}, ALL, PREVIEW]) {
    for (const e of flatEntries(liveEntries(has))) {
      (e.children || []).forEach((c, i) => {
        if (e.opensOnFirstChild && i === 0) assert.equal(c.to, e.to, `${e.label} opens on its first child`);
        else assert.notEqual(c.to, e.to, `${e.label} repeats its landing page`);
      });
    }
  }
});

test("without Reliafy Maintenance: no Assets, and Maintenance opens on RCM studies", () => {
  const none = liveEntries({});
  assert.deepEqual(ids(none), ["home", "maintenance", "modelling", "libraries", "decisions", "reports"]);
  assert.ok(!everyLink(none).includes("/asset-register"));
  // "Maintenance" is the RCM studies page itself, not repeated as a child.
  const m = none.find((e) => e.id === "maintenance");
  assert.equal(m.to, "/maintenance/rcm");
  assert.equal(m.children, undefined);
  // With Reliafy Maintenance it opens on Orders, with Packages and RCM studies under it.
  assert.equal(liveEntries(ALL).find((e) => e.id === "maintenance").to, "/maintenance/work-orders");
  assert.deepEqual(kids(liveEntries({ preview: true }), "maintenance"), []);
  // Reliafy Maintenance with work management off: it opens on Packages and lists it first, since an entry that
  // only opens its list never hides the page it opens on (PLN-RET-01).
  const noOrders = liveEntries({ maintenance: true }).find((e) => e.id === "maintenance");
  assert.equal(noOrders.to, "/maintenance/packages");
  assert.deepEqual(noOrders.children.map((c) => c.label), ["Packages", "Requests", "Plans", "Stores", "RCM studies"]);
});

test("work management turned off: no Orders, and Maintenance opens on Packages", () => {
  const off = { ...ALL, work_orders: false };
  const live = liveEntries(off);
  const m = live.find((e) => e.id === "maintenance");
  assert.equal(m.to, "/maintenance/packages");
  // Packages is where it opens and stays listed first: the full menu's entry only opens its list, so
  // without the line Packages could be reached only by its address (PLN-RET-01). No Orders anywhere.
  assert.deepEqual(kids(live, "maintenance"), ["Packages", "Requests", "Plans", "Stores", "RCM studies"]);
  assert.ok(!everyLink(live).includes("/maintenance/work-orders"));
  // A technician's menu opens Maintenance on Packages too.
  assert.equal(buildMenu({ roles: ["technician"], has: off }).main[2].to, "/maintenance/packages");
  // Turned back on, Orders is back.
  assert.deepEqual(kids(liveEntries(ALL), "maintenance"), ["Orders", "Calendar", "Packages", "Requests", "Plans", "Stores", "Performance", "Required by law", "RCM studies"]);
});

test("My work is in a team's menu, under Orders", () => {
  assert.deepEqual(kids(liveEntries({ ...ALL, my_work: true }), "maintenance"), ["Orders", "My work", "Calendar", "Packages", "Requests", "Plans", "Stores", "Performance", "Required by law", "RCM studies"]);
  const [, mine] = find(liveEntries({ ...ALL, my_work: true }), "maintenance").children;
  assert.equal(mine.to, "/maintenance/my-work");
  assert.ok(PAGES.has(mine.to));
});

test("Risk shows where the workspace uses it", () => {
  // Uses it: tracked items, or a degradation or condition-and-life model (the
  // server's /api/me/roles `uses`), or the menu preview is on.
  assert.ok(!find(liveEntries({ maintenance: true, agent: true }), "risk"));
  assert.deepEqual(liveEntries({}).find((e) => e.id === "decisions").entries.map((e) => e.id), ["strategy", "forecasts"]);
  for (const has of [{ risk: true }, ALL, PREVIEW]) assert.ok(find(liveEntries(has), "risk"));
  // Its pages light it; the old Degradation tracking addresses land on them.
  const live = liveEntries(ALL);
  assert.equal(activeEntry(live, "/risk").id, "decisions");
  assert.deepEqual(crumbsFor(live, "risk", "/risk"), []);
  assert.deepEqual(crumbsFor(live, "risk", "/risk/f1"), [{ label: "Condition monitoring", to: "/risk" }]);
  assert.equal(movedTo("/models/tracking/f1"), "/risk/f1");
  assert.equal(itemPath("tracked_fleets", "f1"), "/risk/f1");
});

test("no placeholder entries: Requirements, Failures, Fleets and FMECA aren't in the menu", () => {
  for (const has of [{}, ALL, PREVIEW]) {
    const links = everyLink(liveEntries(has));
    for (const to of ["/requirements", "/failures", "/asset-register/fleets", "/systems/fmeca"]) {
      assert.ok(!links.includes(to), to);
    }
  }
});

test("Fault trees sits under System models, between RBDs and Simulation runs, for everyone", () => {
  for (const has of [{}, ALL]) {
    const systems = liveEntries(has).find((e) => e.id === "modelling").entries.find((e) => e.id === "systems");
    assert.deepEqual(systems.children.map((c) => c.to), ["/systems/rbds", "/systems/fault-trees", "/systems/runs"]);
  }
  const live = liveEntries(ALL);
  assert.equal(activeEntry(live, "/systems/fault-trees/abc").id, "modelling");
  assert.equal(movedTo("/systems/fault-trees"), null);
});

test("no roles shows everything the workspace has, nothing under More", () => {
  const { main, more } = buildMenu({ roles: [], has: ALL });
  assert.deepEqual(ids(main), ids(liveEntries(ALL)));
  assert.deepEqual(more, []);
});

test("a technician sees Home, Assets and Maintenance; the rest is under More", () => {
  const { main, more } = buildMenu({ roles: ["technician"], has: ALL });
  assert.deepEqual(ids(main), ["home", "assets", "maintenance"]);
  assert.deepEqual(ids(more), ["products", "modelling", "libraries", "decisions", "reports", "agent"]);
  assert.equal(main[2].to, "/maintenance/work-orders");
});

test("a role keeps the menu's own order", () => {
  assert.deepEqual(ids(buildMenu({ roles: ["fleet"], has: ALL }).main),
    ["home", "products", "assets", "maintenance", "modelling", "libraries", "decisions", "reports"]);
  assert.deepEqual(ids(buildMenu({ roles: ["planner", "analyst"], has: ALL }).main),
    ["home", "assets", "maintenance", "modelling", "libraries", "decisions", "reports", "agent"]);
  assert.deepEqual(ids(buildMenu({ roles: ["manager"], has: ALL }).main),
    ["home", "maintenance", "modelling", "libraries", "decisions", "reports"]);
  assert.deepEqual(homeCards(["fleet"]), ["fleets", "due"]);
});

test("picking every role shows everything", () => {
  const { main, more } = buildMenu({ roles: ROLE_IDS, has: ALL });
  assert.deepEqual(ids(main), ids(liveEntries(ALL)));
  assert.deepEqual(more, []);
});

test("unknown roles are ignored: everything shown", () => {
  assert.deepEqual(buildMenu({ roles: ["astronaut"], has: ALL }).more, []);
});

test("roles name only top-level entries (or ones reserved for later)", () => {
  const known = new Set([...ENTRIES.map((e) => e.id), ...RESERVED_IDS]);
  for (const role of ROLES) for (const id of role.entries) assert.ok(known.has(id), `${role.id}: ${id}`);
  for (const id of RESERVED_IDS) assert.ok(!ENTRIES.some((e) => e.id === id), `${id} is in the menu: drop it from RESERVED_IDS`);
  assert.equal(new Set(ROLE_IDS).size, ROLES.length);
});

test("the roles are the server's", () => {
  const py = readFileSync(new URL("../../backend/services/roles.py", import.meta.url), "utf8");
  const server = /ROLE_IDS = \(([^)]*)\)/.exec(py)[1].match(/"(\w+)"/g).map((s) => s.slice(1, -1));
  assert.deepEqual(server, ROLE_IDS);
});

test("a page lights its place in the menu at every level", () => {
  const live = liveEntries(ALL);
  const at = (path) => {
    const t = activeTrail(live, path);
    return [t.top?.id || null, t.entry && t.entry !== t.top ? t.entry.id : null, t.child?.label || null];
  };
  assert.deepEqual(at("/home"), ["home", null, null]);
  assert.deepEqual(at("/models"), ["modelling", "models", null]);
  assert.deepEqual(at("/models/life"), ["modelling", "models", "Non-repairable"]);
  assert.deepEqual(at("/models/m/abc"), ["modelling", "models", "Non-repairable"]);
  assert.deepEqual(at("/models/new"), ["modelling", "models", "Non-repairable"]);
  assert.deepEqual(at("/models/recurrent/x"), ["modelling", "models", "Repairable"]);
  assert.deepEqual(at("/models/joint/x"), ["modelling", "models", "Condition and life"]);
  assert.deepEqual(at("/data"), ["modelling", "data", null]);
  assert.deepEqual(at("/data/d1"), ["modelling", "data", null]);
  // Libraries: a library's page (and a handbook's record) is under All libraries; Data and Models are their own.
  assert.deepEqual(at("/libraries"), ["libraries", null, "All libraries"]);
  assert.deepEqual(at("/libraries/abc"), ["libraries", null, "All libraries"]);
  assert.deepEqual(at("/libraries/nrc-inl-2020/mov-fto"), ["libraries", null, "All libraries"]);
  assert.deepEqual(at("/libraries/data"), ["libraries", null, "Data"]);
  assert.deepEqual(at("/libraries/models"), ["libraries", null, "Models"]);
  assert.deepEqual(at("/systems/rbds"), ["modelling", "systems", "RBDs"]);
  assert.deepEqual(at("/systems/b/r1"), ["modelling", "systems", "RBDs"]);
  assert.deepEqual(at("/systems/b"), ["modelling", "systems", "RBDs"]);
  assert.deepEqual(at("/systems/runs/x"), ["modelling", "systems", "Simulation runs"]);
  assert.deepEqual(at("/strategy/test-planning/life"), ["decisions", "strategy", "Test planning"]);
  assert.deepEqual(at("/strategy/analyses/x"), ["decisions", "strategy", null]);
  assert.deepEqual(at("/forecasts/f"), ["decisions", "forecasts", "Fleet forecasts"]);
  assert.deepEqual(at("/forecasts"), ["decisions", "forecasts", "Fleet forecasts"]);
  assert.deepEqual(at("/forecasts/hours"), ["decisions", "forecasts", "Hours forecast"]);
  assert.deepEqual(at("/risk"), ["decisions", "risk", "Condition monitoring"]);
  assert.deepEqual(at("/risk/f1"), ["decisions", "risk", "Condition monitoring"]);
  // Assets is current on every page of the register, and on Product structure
  // (the longest match beats System models' /systems).
  for (const path of ["/asset-register", "/asset-register/explorer", "/asset-register/positions/p1",
    "/asset-register/locations/l1", "/asset-register/parts/x", "/asset-register/classes",
    "/systems/structure"]) {
    assert.deepEqual(at(path), ["assets", null, null], path);
  }
  // Products: its landing page and a product's page. An item's own page is under Assets.
  assert.deepEqual(at("/products"), ["products", null, null]);
  assert.deepEqual(at("/products/p1"), ["products", null, null]);
  assert.deepEqual(at("/asset-register/items/i1"), ["assets", null, null]);
  // Maintenance's sub-pages, and a work order's or a package's own page under them.
  assert.deepEqual(at("/maintenance/work-orders"), ["maintenance", null, "Orders"]);
  assert.deepEqual(at("/maintenance/work-orders/w1"), ["maintenance", null, "Orders"]);
  assert.deepEqual(at("/maintenance/packages"), ["maintenance", null, "Packages"]);
  assert.deepEqual(at("/maintenance/packages/p1"), ["maintenance", null, "Packages"]);
  assert.deepEqual(at("/maintenance/calendar"), ["maintenance", null, "Calendar"]);
  assert.deepEqual(at("/maintenance/plans/p1"), ["maintenance", null, "Plans"]);
  assert.deepEqual(at("/maintenance/plans/drafts/d1"), ["maintenance", null, "Plans"]);
  assert.deepEqual(at("/maintenance/stores"), ["maintenance", null, "Stores"]);
  assert.deepEqual(at("/reports"), ["reports", null, null]);
  assert.deepEqual(at("/settings"), [null, null, null]);
  // A prefix of a word isn't a match.
  assert.deepEqual(at("/modelsx"), [null, null, null]);
  assert.ok(entryActive(find(live, "models"), "/models"));
  assert.ok(childActive(find(live, "models").children[1], "/models/recurrent/x"));
  assert.deepEqual(at("/maintenance/rcm"), ["maintenance", null, "RCM studies"]);
  assert.deepEqual(at("/maintenance/rcm/s1"), ["maintenance", null, "RCM studies"]);
  // Without Reliafy Maintenance the Maintenance entry is the RCM studies page.
  assert.equal(activeEntry(liveEntries({}), "/maintenance/rcm/s1").id, "maintenance");
});

test("a page's breadcrumbs: its entry, then its child, never a group", () => {
  const live = liveEntries(ALL);
  assert.deepEqual(crumbsFor(live, "models", "/models"), []);
  assert.deepEqual(crumbsFor(live, "models", "/models/life"), [{ label: "Models", to: "/models" }]);
  assert.deepEqual(crumbsFor(live, "models", "/models/recurrent/x", "/models/recurrent"),
    [{ label: "Models", to: "/models" }, { label: "Repairable", to: "/models/recurrent" }]);
  assert.deepEqual(crumbsFor(live, "models", "/models/m/x", "/models/life"),
    [{ label: "Models", to: "/models" }, { label: "Non-repairable", to: "/models/life" }]);
  assert.deepEqual(crumbsFor(live, "data", "/data/library"), [{ label: "Data", to: "/data" }]);
  // Maintenance opens on Orders: Orders' own page has none, a work order's names Orders alone,
  // and Packages (and a package) name Maintenance, which opens on Orders.
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/work-orders"), []);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/work-orders/w"), [{ label: "Orders", to: "/maintenance/work-orders" }]);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/packages", "/maintenance/packages"),
    [{ label: "Maintenance", to: "/maintenance/work-orders" }]);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/packages/p", "/maintenance/packages"),
    [{ label: "Maintenance", to: "/maintenance/work-orders" }, { label: "Packages", to: "/maintenance/packages" }]);
  // No crumb names a group.
  assert.deepEqual(crumbsFor(live, "modelling", "/models/life"), []);
  assert.deepEqual(crumbsFor(live, "decisions", "/strategy/compare"), []);
  // An RCM study's crumbs: Maintenance, then RCM studies.
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/rcm", "/maintenance/rcm"), [{ label: "Maintenance", to: "/maintenance/work-orders" }]);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/rcm/s", "/maintenance/rcm"),
    [{ label: "Maintenance", to: "/maintenance/work-orders" }, { label: "RCM studies", to: "/maintenance/rcm" }]);
  // Without Reliafy Maintenance, Maintenance is the RCM studies page: no crumb to a page the user doesn't have.
  const none = liveEntries({});
  assert.deepEqual(crumbsFor(none, "maintenance", "/maintenance/rcm", "/maintenance/rcm"), []);
  assert.deepEqual(crumbsFor(none, "maintenance", "/maintenance/rcm/s", "/maintenance/rcm"), [{ label: "Maintenance", to: "/maintenance/rcm" }]);
  // System models opens on its RBDs: a diagram's crumb is RBDs alone; a run's starts at System models.
  assert.deepEqual(crumbsFor(live, "systems", "/systems/rbds", "/systems/rbds"), []);
  assert.deepEqual(crumbsFor(live, "systems", "/systems/b/x", "/systems/rbds"), [{ label: "RBDs", to: "/systems/rbds" }]);
  assert.deepEqual(crumbsFor(live, "systems", "/systems/b/x"), [{ label: "RBDs", to: "/systems/rbds" }]);
  // A sibling's page named with no child (the shared header's crumbs) starts at its entry,
  // never at the child the entry opens on.
  assert.deepEqual(crumbsFor(live, "systems", "/systems/runs"), [{ label: "System models", to: "/systems/rbds" }]);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/packages"), [{ label: "Maintenance", to: "/maintenance/work-orders" }]);
  assert.deepEqual(crumbsFor(live, "maintenance", "/maintenance/work-orders/w"), [{ label: "Orders", to: "/maintenance/work-orders" }]);
  assert.deepEqual(crumbsFor(live, "systems", "/systems/runs/x", "/systems/runs"),
    [{ label: "System models", to: "/systems/rbds" }, { label: "Simulation runs", to: "/systems/runs" }]);
  assert.deepEqual(crumbsFor(none, "assets", "/asset-register/classes"), []);
  assert.deepEqual(crumbsFor(live, "assets", "/asset-register/classes"), [{ label: "Assets", to: "/asset-register" }]);
  assert.deepEqual(crumbsFor(live, "assets", "/systems/structure"), [{ label: "Assets", to: "/asset-register" }]);
});

test("RBDs show for everyone, on every plan and in every role's lens", () => {
  for (const has of [{}, ALL, PREVIEW]) {
    for (const roles of [[], ...ROLE_IDS.map((r) => [r])]) {
      const { main, more } = buildMenu({ roles, has });
      const systems = find([...main, ...more], "systems");
      assert.ok(systems, `System models is in the menu for ${roles}`);
      assert.equal(systems.to, "/systems/rbds");
      assert.equal(systems.children[0].label, "RBDs", `${roles}`);
    }
  }
});

test("Home leads with the primary role's cards; none without roles", () => {
  assert.deepEqual(homeCards([]), []);
  assert.equal(homeCards(["technician"])[0], "work-today");
  assert.equal(homeCards(["planner"])[0], "due");
  assert.deepEqual(homeCards(["analyst"]), ["recent-models", "recent-data"]);
  assert.deepEqual(homeCards(["manager", "technician"]), ["waiting", "work-today"]);
  const cards = homeCards(ROLE_IDS);
  assert.equal(new Set(cards).size, cards.length);
});

test("the roles are off unless the deployment turns them on: saved roles unused, nobody asked", () => {
  const saved = { roles: ["technician", "planner"], offer: true, loaded: true };
  // Off (the default, and before the config has loaded): the full menu, no role cards, no question.
  for (const off of [rolesInUse(saved), rolesInUse(saved, false)]) {
    assert.deepEqual(off, { roles: [], offer: false, rolesOn: false });
    assert.deepEqual(buildMenu({ roles: off.roles, has: ALL }), buildMenu({ has: ALL }));
    assert.deepEqual(homeCards(off.roles), []);
  }
  assert.equal(DEFAULT_CONFIG.menu_roles, false);
  assert.equal(settledConfig(null).menu_roles, false);
  // On: the roles as saved, and the one-time question when the server offers it.
  const on = rolesInUse(saved, true);
  assert.deepEqual(on, { roles: ["technician", "planner"], offer: true, rolesOn: true });
  assert.deepEqual(ids(buildMenu({ roles: on.roles, has: ALL }).more), ["products", "modelling", "libraries", "agent"]);
  assert.equal(homeCards(on.roles)[0], "work-today");
  assert.deepEqual(rolesInUse({ roles: [], offer: false }, true), { roles: [], offer: false, rolesOn: true });
  assert.deepEqual(rolesInUse(undefined, true), { roles: [], offer: false, rolesOn: true });
});

test("saved items open at their new addresses", () => {
  assert.equal(itemPath("models", "m 1"), "/models/m/m%201");
  assert.equal(itemPath("rcm_studies", "s"), "/maintenance/rcm/s");
  assert.equal(itemPath("fleets", "f"), "/forecasts/f");
  assert.equal(itemPath("rbds", "r"), "/systems/b/r");
  assert.equal(itemPath("reports", "r"), null);
  assert.equal(itemPath("libraries", "l1"), "/libraries/l1");
  assert.equal(datasetPath("d1"), "/data/d1");
});

// ---- Earlier addresses ----------------------------------------------------------

// Every address the app had before this menu, and where it must land (with
// "x" for an id). The whole table: a row missing here or in redirects.js fails.
// Parts and stock and Classes are hidden Explorer tabs for now: their old
// addresses land on the Explorer with no tab; switched on, they open the tabs.
// Hidden, they land on the Assets list (the Explorer is always one asset, picked there).
const tabbed = (query, search = "") => (EXPLORER_PARTS_CLASSES_TABS ? `/asset-register/explorer?${query}` : `/asset-register${search}`);

const OLD_TO_NEW = [
  ["/modelling", "/models"],
  ["/modelling/models", "/models"],
  ["/data/library", "/libraries"],
  ["/models/library", "/libraries"],
  ["/models/library/x", "/libraries/x"],
  ["/models/library/x/y", "/libraries/x/y"],
  ["/models/library/x/components/y", "/libraries/x/components/y"],
  ["/modelling/data", "/data"],
  ["/modelling/data/x", "/data/x"],
  ["/modelling/life", "/models/life"],
  ["/modelling/new", "/models/new"],
  ["/modelling/m/x", "/models/m/x"],
  ["/modelling/degradation", "/models/degradation"],
  ["/modelling/degradation/x", "/models/degradation/x"],
  ["/modelling/recurrent", "/models/recurrent"],
  ["/modelling/recurrent/new", "/models/recurrent/new"],
  ["/modelling/recurrent/x", "/models/recurrent/x"],
  ["/modelling/alt", "/models/alt"],
  ["/modelling/alt/new", "/models/alt/new"],
  ["/modelling/alt/x", "/models/alt/x"],
  ["/modelling/joint", "/models/joint"],
  ["/modelling/joint/new", "/models/joint/new"],
  ["/modelling/joint/x", "/models/joint/x"],
  ["/datasets", "/data"],
  ["/datasets/list", "/data"],
  ["/datasets/d/x", "/data/x"],
  ["/rbds", "/systems/rbds"],
  ["/rbds/list", "/systems/rbds"],
  ["/rbds/b", "/systems/b"],
  ["/rbds/b/x", "/systems/b/x"],
  ["/rbds/runs", "/systems/runs"],
  ["/rbds/runs/compare", "/systems/runs/compare"],
  ["/rbds/runs/x", "/systems/runs/x"],
  ["/fleet", "/forecasts"],
  ["/fleet/forecasts", "/forecasts"],
  ["/fleet/forecasts/x", "/forecasts/x"],
  ["/fleet/tracking", "/risk"],
  ["/fleet/tracking/x", "/risk/x"],
  ["/models/tracking", "/risk"],
  ["/models/tracking/x", "/risk/x"],
  ["/strategy/analyses", "/strategy"],
  ["/strategy/tracking", "/risk"],
  ["/strategy/tracking/x", "/risk"],
  ["/strategy/demonstration-test", "/strategy/test-planning"],
  // The RCM studies, first at /rcm: now under Maintenance.
  ["/rcm", "/maintenance/rcm"],
  ["/rcm/studies", "/maintenance/rcm"],
  ["/rcm/studies/x", "/maintenance/rcm/x"],
  // Maintenance's own page → its Orders (Open, Due soon, Closed).
  ["/maintenance", "/maintenance/work-orders"],
  ["/maintenance/positions/x", "/asset-register/positions/x"],
  ["/maintenance/items", "/asset-register"],
  ["/items", "/asset-register"],
  ["/maintenance/items/x", "/asset-register/items/x"],
  ["/maintenance/locations", "/asset-register/explorer?arrange=locations"],
  ["/maintenance/locations/x", "/asset-register/locations/x"],
  ["/maintenance/classes", tabbed("tab=classes&scope=all")],
  ["/maintenance/classes/x", tabbed("tab=classes&scope=all&class=x")],
  ["/maintenance/parts", tabbed("tab=parts&scope=all")],
  ["/maintenance/parts/x", "/asset-register/parts/x"],
  ["/maintenance/field-reports", "/maintenance/inbox"],
  ["/systems", "/systems/rbds"],
  ["/asset-register/positions", "/asset-register/explorer?arrange=positions"],
  ["/asset-register/items", "/asset-register"],
  ["/asset-register/locations", "/asset-register/explorer?arrange=locations"],
  ["/systems/fmeca", "/asset-register/explorer?tab=fmea"],
  // Parts and stock and Classes are tabs of the asset tree, on everything.
  ["/asset-register/parts", tabbed("tab=parts&scope=all")],
  ["/asset-register/classes", tabbed("tab=classes&scope=all")],
  ["/asset-register/classes/x", tabbed("tab=classes&scope=all&class=x")],
  ["/systems/structure", tabbed("tab=parts&scope=all&show=structure")],
];

test("while Parts and stock and Classes are hidden, their old addresses land on the Assets list, no dead tab", () => {
  assert.equal(EXPLORER_PARTS_CLASSES_TABS, false);
  for (const from of ["/maintenance/parts", "/maintenance/classes", "/maintenance/classes/x", "/asset-register/parts",
    "/asset-register/classes", "/asset-register/classes/x", "/systems/structure"]) {
    assert.equal(movedTo(from), "/asset-register", from);
  }
});

test("every earlier address redirects to its page's new place, with its id", () => {
  for (const [from, to] of OLD_TO_NEW) assert.equal(movedTo(from), to, from);
  assert.equal(MOVED.length, OLD_TO_NEW.length, "redirects.js and this table differ");
  // Ids are carried as they come (already encoded in the address).
  assert.equal(movedTo("/maintenance/classes/Pool%20pump"), tabbed("tab=classes&scope=all&class=Pool%20pump"));
  assert.equal(movedTo("/asset-register/classes/Pool%20pump"), tabbed("tab=classes&scope=all&class=Pool%20pump"));
  // A class's address with a query of its own keeps it after the tab's.
  assert.equal(movedHref(movedTo("/asset-register/classes/Pump"), "?sel=p1"), tabbed("tab=classes&scope=all&class=Pump&sel=p1", "?sel=p1"));
  // Links go straight to where the old Parts and stock and Classes addresses land.
  assert.equal(partsPath(), movedTo("/asset-register/parts"));
  assert.equal(classesPath(), movedTo("/asset-register/classes"));
  assert.equal(classesPath("Pool pump"), movedTo("/asset-register/classes/Pool%20pump"));
  // A position's class links to its own forecast (Fleet forecasts' row) while the Classes tab is off.
  assert.equal(positionClassPath("Pulley bearing"), "/forecasts?class=Pulley%20bearing");
  // Each part's own page stays.
  assert.equal(movedTo("/asset-register/parts/pt1"), null);
  assert.equal(movedTo("/modelling/m/"), null);
  // Addresses that didn't move (a position's, item's or location's own page among them).
  for (const path of ["/home", "/strategy", "/strategy/replacement", "/maintenance/work-orders", "/maintenance/work-orders/w",
    "/asset-register/positions/p1", "/asset-register/items/i1", "/asset-register/locations/l1"]) {
    assert.equal(movedTo(path), null, path);
  }
});

test("an earlier address keeps its query: the target's first, then the rest", () => {
  // No query in the target: the old query and #hash exactly as they were.
  assert.equal(movedHref("/data/x", "?compare=a%20b", "#bounds"), "/data/x?compare=a%20b#bounds");
  // The old Positions and Locations pages, with what their addresses carried.
  assert.equal(movedHref("/asset-register/explorer?arrange=positions", "?place=none"),
    "/asset-register/explorer?arrange=positions&place=none");
  // An RCM study's address from an email: the tab first, then the rest.
  assert.equal(movedHref("/asset-register/explorer?tab=rcm", "?from=email"), "/asset-register/explorer?tab=rcm&from=email");
  // The old Positions page's Flat arrangement is gone: by positions, p1 picked.
  assert.equal(movedHref("/asset-register/explorer?arrange=positions", "?arrange=flat&sel=p1"),
    "/asset-register/explorer?arrange=positions&sel=p1");
  assert.equal(movedHref("/asset-register/explorer?arrange=locations", "?sel=l1", "#top"),
    "/asset-register/explorer?arrange=locations&sel=l1#top");
  // Maintenance's open work orders in an area land on Orders, still in that area.
  assert.equal(movedHref(movedTo("/maintenance"), "?location=l1"), "/maintenance/work-orders?location=l1");
});

test("every redirect lands on a page of the app, and no page is also a redirect", () => {
  for (const m of MOVED) {
    assert.ok(PAGES.has(m.to.split("?")[0]), `${m.path} → ${m.to}, which isn't a page`);
    assert.ok(!PAGES.has(m.path), `${m.path} is both a page and a redirect`);
    for (const name of m.to.match(/:\w+/g) || []) assert.ok(m.path.includes(name), `${m.path} → ${m.to}`);
  }
});

test("no link in the app's own code points at an earlier address", () => {
  const old = /["'`(](\/(?:modelling|rbds|datasets|fleet|rcm)(?:[/"'`?#)]|$)|\/maintenance\/(?:positions|items|locations|classes|parts)\b|\/asset-register\/(?:positions|items|locations)(?:["'`?#)]|$))|(?:\bto[=:] ?\{?|navigate\(|href: )["'`]\/systems["'`?#]/;
  const bad = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = new URL(name, dir);
      if (statSync(path).isDirectory()) walk(new URL(`${name}/`, dir));
      else if (/\.(jsx?|md)$/.test(name) && !/redirects\.js$|navigation\.test\.js$/.test(name)) {
        readFileSync(path, "utf8").split("\n").forEach((line, i) => {
          if (old.test(line) && !line.includes("/api/")) bad.push(`${path.pathname.split("/src/")[1]}:${i + 1}: ${line.trim()}`);
        });
      }
    }
  };
  walk(new URL("./", import.meta.url));
  assert.deepEqual(bad, []);
});

test("not-yet-built entries show only where the menu preview is on", () => {
  const plain = liveEntries(ALL);
  const preview = liveEntries(PREVIEW);
  assert.deepEqual(kids(plain, "data"), []);
  // The library moved under Models, then to Libraries, for everyone: Data has no preview entries now.
  assert.deepEqual(kids(preview, "data"), []);
  assert.deepEqual(kids(plain, "maintenance"), ["Orders", "Calendar", "Packages", "Requests", "Plans", "Stores", "Performance", "Required by law", "RCM studies"]);
  assert.deepEqual(kids(preview, "maintenance"), kids(plain, "maintenance"));
  assert.deepEqual(kids(preview, "systems"), ["RBDs", "Fault trees", "Simulation runs"]);
  assert.deepEqual(kids(preview, "assets"), []);
});

test("every placeholder page has its text; the libraries are live for everyone", () => {
  for (const [id, page] of Object.entries(PLANNED)) assert.ok(page.title && page.purpose && page.will.length, id);
  assert.ok(new Set(everyLink(liveEntries(ALL))).has("/libraries"));
  assert.ok(new Set(everyLink(liveEntries({}))).has("/libraries/data"));
  assert.deepEqual(Object.keys(PLANNED).sort(), ["failures", "fleets", "requirements"]);
});

test("every top-level menu entry has a sidebar icon", () => {
  const src = readFileSync(new URL("./components/Sidebar.jsx", import.meta.url), "utf8");
  const table = src.slice(src.indexOf("const ICONS = {"), src.indexOf("};", src.indexOf("const ICONS = {")));
  const topLevel = [...new Set(ROLES.flatMap((r) => r.entries || []))];
  const missing = topLevel.filter((id) => !new RegExp(`\\n\\s*${id}:`).test(table));
  assert.deepEqual(missing, []);
});

test("work management turned off: Home's to-do cards become the plan card", () => {
  assert.deepEqual(homeCards(["planner"]), ["due"]);
  assert.deepEqual(homeCards(["technician"]), ["work-today"]);
  assert.deepEqual(homeCards(["planner"], { workManagement: false }), ["plan"]);
  assert.deepEqual(homeCards(["technician", "planner"], { workManagement: false }), ["plan"]);
  assert.deepEqual(homeCards(["logistics"], { workManagement: false }), ["spares", "plan"]);
  assert.deepEqual(homeCards(["analyst"], { workManagement: false }), ["recent-models", "recent-data"]);
});

test("Settings links a team's time zone and currency to its Team page; the team guide names the ⋯ menu", async () => {
  const { readFileSync } = await import("node:fs");
  const settings = readFileSync(new URL("./views/SettingsPage.jsx", import.meta.url), "utf8");
  assert.equal(settings.match(/its <Link to="\/team">Team page<\/Link>/g)?.length, 2);
  assert.doesNotMatch(settings, /on its Team page\."/);
  const guide = readFileSync(new URL("./content/guides/work-as-a-team.md", import.meta.url), "utf8");
  assert.doesNotMatch(guide, /press(es)? the bin/);
  assert.match(guide, /\*\*Cancel\s+invitation…\*\*/);
  assert.match(guide, /\*\*Remove from team…\*\*/);
  assert.match(guide, /\| Delete items in the team workspace \| Yes \| With their own Pro plan \|/);
});

test("the tree and failure reports alone: Assets, but not Products, Orders or Packages", () => {
  const live = liveEntries({ tree: true });
  assert.ok(find(live, "assets"));
  assert.ok(!find(live, "products"));
  const maint = live.find((e) => e.id === "maintenance");
  const kids = (maint?.children || []).map((c) => c.label);
  assert.ok(!kids.includes("Orders") && !kids.includes("Packages"));
  assert.ok(!find(liveEntries({}), "assets"));
});
