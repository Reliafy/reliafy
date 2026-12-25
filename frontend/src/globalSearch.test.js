import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  contextLine, featureHref, featureList, flatResults, highlight, matchTier, mergeGroups, moveActive, near, searchFeatures, searchGuides, SYNONYMS, noRecordsLine, pageAnswers,
} from "./globalSearch.js";
import { flatEntries, liveEntries } from "./navigation.js";
import { OFFERED_TABS } from "./explorerTabs.js";

const ALL = { maintenance: true, agent: true, risk: true, work_orders: true };

test("ranks exact, prefix, whole words, inside, then near spellings, as the server does", () => {
  assert.equal(matchTier("oil filter", ["Oil filter"]), 0);
  assert.equal(matchTier("oil filter", ["Oil filter element"]), 1);
  assert.equal(matchTier("oil filter", ["Engine oil filter"]), 2);
  assert.equal(matchTier("oil filter", ["Foil filters"]), 3);
  assert.equal(matchTier("genrator", ["Portable generator set"]), 4);
  assert.equal(matchTier("generatro", ["Portable generator set"]), 4);
  assert.equal(matchTier("avx", ["AVR mk 2"]), null); // short words only as typed
  assert.equal(matchTier("genxxtxr", ["Portable generator set"]), null);
  assert.equal(matchTier("P-101", ["Filter pump", "P-101"]), 0);
  assert.equal(matchTier("gs-1001", ["TP-1001 · Transfer pump"]), null); // codes only as typed
  assert.equal(matchTier("  ", ["x"]), null);
  assert.equal(near("filtr", "filter"), true);
  assert.equal(near("pump", "pimp"), true);
  assert.equal(near("pump", "plum"), false); // two edits in a short word
  assert.equal(near("pum", "pun"), false);
  assert.equal(near("mower", "lower"), false); // another first letter: another word
  assert.equal(near("mower", "power"), false);
  assert.equal(near("omwer", "mower"), true);
});

test("the pages come from the live menu, so a page this workspace lacks isn't offered", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL });
  const paths = new Set(features.map((f) => f.path));
  for (const e of flatEntries(liveEntries(ALL))) {
    assert.ok(paths.has(e.to), `${e.label} is searchable`);
    for (const c of e.children || []) assert.ok(paths.has(c.to), `${c.label} is searchable`);
  }
  // Without Reliafy Maintenance: no Products, Assets, Orders, Packages, and no Explorer tabs.
  const plain = featureList({ live: liveEntries({}), has: {} });
  const plainPaths = new Set(plain.map((f) => f.path));
  for (const p of ["/products", "/asset-register", "/maintenance/work-orders", "/maintenance/packages"]) {
    assert.ok(!plainPaths.has(p), p);
  }
  assert.ok(!plain.some((f) => f.tab));
  assert.ok(plainPaths.has("/maintenance/rcm") && plainPaths.has("/strategy/test-planning"));
  // Work management off: no Orders.
  const noOrders = featureList({ live: liveEntries({ ...ALL, work_orders: false }), has: { ...ALL, work_orders: false } });
  assert.ok(!noOrders.some((f) => f.path === "/maintenance/work-orders"));
  // Billing and the team page only where they exist.
  assert.ok(!plainPaths.has("/billing") && !plainPaths.has("/team"));
  const both = featureList({ live: liveEntries({}), has: {}, billing: true, team: true });
  assert.ok(both.some((f) => f.path === "/billing") && both.some((f) => f.path === "/team"));
  // Comparing suppliers is a job of one dataset's groups, not of two saved models.
  assert.equal(searchFeatures(plain, "compare suppliers").results[0].path, "/data?compare=1");
  assert.equal(searchFeatures(plain, "which supplier").results[0].path, "/data?compare=1");
  assert.equal(searchFeatures(plain, "PFDavg formula").results[0].path, "/systems/rbds");
  assert.equal(searchFeatures(plain, "proof test results").results[0].path, "/models/life");
  // Failures and hours added up: the form that takes them, not the list of models.
  assert.equal(searchFeatures(plain, "failure rate from proof tests").results[0].path, "/models/new?mode=params&life=counts");
  // One entry per page: RBDs and System models share one.
  assert.equal(features.filter((f) => f.path === "/systems/rbds").length, 1);
});

test("every Explorer tab on offer is a place to go, and the hidden ones aren't", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL });
  const tabs = features.filter((f) => f.tab).map((f) => f.tab);
  assert.deepEqual(tabs, OFFERED_TABS.filter((t) => t.id !== "summary").map((t) => t.id));
  const models = features.find((f) => f.tab === "models");
  assert.equal(models.path, "/asset-register/explorer?arrange=positions&tab=models");
  // On an asset already open, the tab opens there.
  assert.equal(featureHref(models, "/asset-register/explorer", "?arrange=positions&root=r1&sel=p1"),
    "/asset-register/explorer?arrange=positions&root=r1&sel=p1&tab=models");
  assert.equal(featureHref(models, "/home", ""), models.path);
  // Every synonym's address is a page or a tab somewhere.
  for (const key of Object.keys(SYNONYMS)) {
    if (key.startsWith("tab:")) continue;
    assert.ok(key.startsWith("/"), key);
  }
});

test("a feature is found by the words people use for it", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL, billing: true });
  const top = (q) => searchFeatures(features, q).results[0];
  assert.equal(top("test planning").path, "/strategy/test-planning");
  assert.equal(top("target mtbf").path, "/strategy/test-planning/growth");
  for (const q of ["critical spares", "stock on hand", "spares availability"]) assert.equal(top(q)?.id, "/forecasts/spares", q);
  // The page that works it out, then Home's own list of them, which says why it's Home.
  for (const q of ["critical spares short", "spares short", "short"]) assert.equal(top(q)?.id, "/forecasts/spares", q);
  for (const q of ["critical spares short", "spares short"]) {
    const home = searchFeatures(features, q).results[1];
    assert.equal(home.path, "/home", q);
    assert.match(home.context, /^On Home: the parts marked critical/);
  }
  assert.ok(!searchFeatures(featureList({ live: liveEntries({}), has: {} }), "spares short").results.some((r) => r.path === "/home"));
  assert.equal(top("spares to hold").path, "/forecasts/spares");
  assert.equal(top("spares").tier, 0);
  // The page that opens as it is, before the Explorer's Spares tab, which needs an item class picked first.
  assert.equal(top("spares").id, "/forecasts/spares");
  // What's on the shelf is the Stores page's; how much to hold comes next.
  for (const q of ["stock", "inventory"]) assert.deepEqual(searchFeatures(features, q).results.slice(0, 2).map((r) => r.id), ["/maintenance/stores", "/forecasts/spares"], q);
  assert.deepEqual(searchFeatures(features, "spares").results.slice(0, 3).map((r) => r.id), ["/forecasts/spares", "/forecasts", "tab:spares"]);
  // An airline's words for repeat failures, and a check's findings.
  for (const q of ["removal rate", "unscheduled removals", "MTBUR", "mean time between unscheduled removals"]) assert.equal(top(q).path, "/models/recurrent", q);
  assert.equal(top("chance per check").path, "/models/life");
  assert.equal(top("FMECA").tab, "fmea");
  assert.equal(top("rcm").tier, 0);
  assert.equal(top("fleet forecast").tier, 0);
  // Missions have their own tab (23 Nov 2026), and RBDs carry them.
  assert.deepEqual(searchFeatures(features, "missions").results.slice(0, 2).map((r) => r.id).sort(), ["/systems/rbds", "tab:missions"]);
  assert.equal(top("condition monitoring").tier, 0);
  assert.equal(top("bom import").path, "/products");
  assert.equal(top("api keys").path, "/settings?tab=api");
  assert.equal(top("availability").tier, 0);
  // One machine's failure log: the repairable fit, by the words its owner uses.
  for (const q of ["MTBF", "failure rate", "keeps failing"]) assert.equal(top(q).path, "/models/recurrent", q);
  // A supportability engineer's words: none of these found anything.
  for (const q of ["provisioning", "initial spares", "depot", "rotable pool"]) assert.equal(top(q).path, "/forecasts", q);
  assert.equal(top("how many to hold").path, "/forecasts/spares");
  for (const q of ["support equipment", "task analysis", "trade rates"]) assert.equal(top(q).tab, "maintenance", q);
  assert.equal(top("parts and stock").path, "/products");
  // The reliability prediction keeps its own way in.
  assert.ok(searchFeatures(features, "MTBF").results.some((r) => r.path === "/predictions"));
  // Methods, by the name an engineer types (Dec 2026).
  for (const [q, path] of [["stress-strength", "/models/life"], ["Kaplan-Meier", "/models/life"], ["cox", "/models/life"],
    ["standby", "/systems/rbds"], ["2oo3", "/systems/rbds"], ["common cause", "/systems/rbds"], ["upgrade", "/billing"],
    ["import readings", "/data"], ["warranty table", "/data"]]) assert.equal(top(q)?.path, path, q);
  // A report kept as it was: said as what it is, a copy.
  for (const q of ["version", "versions", "frozen copy", "issue a report"]) {
    const hit = top(q);
    assert.equal(hit.label, "Issue a report", q);
    assert.equal(hit.path, "/reports", q);
    assert.match(hit.context, /^A dated copy that doesn't change/);
  }
  assert.equal(top("reports").label, "Reports");
  assert.ok(searchFeatures(features, "design review").results.some((r) => r.label === "Reports"));
  assert.equal(top("tset planning").path, "/strategy/test-planning"); // a typo
  assert.equal(searchFeatures(features, "zzzz").results.length, 0);
});

test("guides: the drawer's filter, near spellings of a title, title matches first", () => {
  const guides = [
    { slug: "a", title: "Fit a Weibull", task: "From a CSV", body: "shape and scale" },
    { slug: "b", title: "Build an RBD", task: "Blocks", body: "uses a weibull per block" },
    { slug: "c", title: "Plan a test", task: "", body: "" },
  ];
  assert.deepEqual(searchGuides(guides, "weibull").results.map((g) => g.slug), ["a", "b"]);
  assert.deepEqual(searchGuides(guides, "wiebull").results.map((g) => g.slug), ["a"]);
  assert.deepEqual(searchGuides(guides, "shape").results.map((g) => g.slug), ["a"]);
  assert.equal(searchGuides(guides, "nothing like it").results.length, 0);
  // Only mentioned: the one that says most about it comes first.
  const said = [{ slug: "once", title: "A", body: "a cox model" }, { slug: "often", title: "B", body: "cox, then cox again" }];
  assert.deepEqual(searchGuides(said, "cox").results.map((g) => g.slug), ["often", "once"]);
  // The word itself comes before one that only starts with it.
  const near = [{ slug: "priority", title: "A", task: "Get an action priority", body: "Priority. Priorities." }, { slug: "prior", title: "B", body: "Use a prior." }];
  assert.deepEqual(searchGuides(near, "prior").results.map((g) => g.slug), ["prior", "priority"]);
});

const g = (kind, tiers) => ({ kind, label: kind, total: tiers.length, results: tiers.map((tier, i) => ({ id: `${kind}${i}`, tier })) });

test("groups: the best match's group first; ties keep records, then pages, then guides", () => {
  const merged = mergeGroups([g("part", [2, 3]), g("model", [0])], g("feature", [0]), g("guide", [1]));
  assert.deepEqual(merged.map((x) => x.kind), ["model", "feature", "guide", "part"]);
  assert.deepEqual(mergeGroups([], g("feature", []), null), []);
  // Near spellings drop out when anything matches as typed; kept when nothing does.
  const real = mergeGroups([g("asset", [4, 4]), g("model", [2])], g("feature", [4]), null);
  assert.deepEqual(real.map((x) => [x.kind, x.results.length, x.total]), [["model", 1, 1]]);
  assert.equal(mergeGroups([g("asset", [4])], null, null)[0].results.length, 1);
});

test("keyboard: arrows wrap, Tab jumps to the next group's first result, past the last it's the page's", () => {
  const groups = [g("a", [0, 1]), g("b", [1]), g("c", [2, 3])];
  assert.equal(flatResults(groups).length, 5);
  assert.equal(moveActive(groups, 0, "ArrowDown"), 1);
  assert.equal(moveActive(groups, 4, "ArrowDown"), 0);
  assert.equal(moveActive(groups, 0, "ArrowUp"), 4);
  assert.equal(moveActive(groups, 1, "Tab"), 2);
  assert.equal(moveActive(groups, 2, "Tab"), 3);
  assert.equal(moveActive(groups, 3, "Tab"), null);
  assert.equal(moveActive(groups, 3, "Tab", true), 2);
  assert.equal(moveActive(groups, 0, "Tab", true), null);
  assert.equal(moveActive(groups, 2, "End"), 4);
  assert.equal(moveActive(groups, 0, "x"), null);
  assert.equal(moveActive([], 0, "ArrowDown"), null);
});

test("highlighting and the context line", () => {
  assert.deepEqual(highlight("Oil filter OF-200", "of-200 oil"), [
    { text: "Oil", hit: true }, { text: " filter ", hit: false }, { text: "OF-200", hit: true }]);
  assert.deepEqual(highlight("x", ""), [{ text: "x", hit: false }]);
  assert.equal(contextLine({ context: "Data", updated_at: "2026-11-03T00:00:00Z", sample: true }),
    "Data · updated 3 Nov 2026 · Sample");
  assert.equal(contextLine({ context: "Part · 3 on hand" }), "Part · 3 on hand");
});

// SPC-J07: "Spares — Tab in the Explorer, on an asset" led to no such tab: it's an item class's.
import { featureList as featuresFor } from "./globalSearch.js";

test("a tab only an item class has says so in its context line", () => {
  const tabs = featuresFor({ has: { maintenance: true } }).filter((f) => f.tab);
  const spares = tabs.find((f) => f.tab === "spares");
  assert.equal(spares.context, "Tab in the Explorer, on an item class (an asset arranged by Classes) whose positions have a position class");
  assert.equal(tabs.find((f) => f.tab === "rcm").context, "Tab in the Explorer, on an asset");
  // Tabs switched off (Parts and stock, Classes) aren't offered at all.
  assert.ok(!tabs.some((f) => f.tab === "parts" || f.tab === "classes"));
});

test("a single letter isn't marked in every word, and nothing saved here is said", () => {
  assert.deepEqual(highlight("Share with a client", "Client A").filter((p) => p.hit).map((p) => p.text), ["client"]);
  assert.deepEqual(highlight("Bay A", "a").filter((p) => p.hit).map((p) => p.text), ["a", "A"]);
  const guides = [{ kind: "guide", results: [{ id: "g" }] }];
  assert.equal(noRecordsLine([], guides, "Client A", "Client B"), "Nothing saved in Client B matches “Client A”.");
  assert.equal(noRecordsLine([{ kind: "data", results: [{ id: "d" }] }], guides, "Client A", "Client B"), "");
  assert.equal(noRecordsLine([], [], "zzz", "Client B"), ""); // "Nothing matches" has its own line
});

test("a guaranteed output or energy finds the block diagrams, whose Targets hold it", () => {
  for (const q of ["energy guarantee", "guaranteed energy", "output guarantee", "guaranteed output"]) {
    assert.equal(searchFeatures(featureList({ live: liveEntries(ALL), has: ALL }), q).results[0]?.path, "/systems/rbds", q);
  }
});

test("words from aviation find the page that does the work", () => {
  const list = featureList({ live: liveEntries(ALL), has: ALL });
  const first = (q) => searchFeatures(list, q).results[0]?.path;
  for (const q of ["soft life", "opportunity", "shop visit"]) assert.equal(first(q), "/strategy/replacement", q);
  assert.equal(first("alert level"), "/models/recurrent");
  assert.equal(first("prior"), "/models/life");
});

test("outages and a mission profile are found on the diagrams that hold them", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL, billing: true });
  for (const q of ["outage", "outages", "outage history", "mission profile", "phased mission"]) {
    assert.ok(searchFeatures(features, q).results.some((r) => r.path === "/systems/rbds"), q);
  }
});

test("a page found by another word says which, and the note on saved records goes under a page that answers", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL });
  const [page] = searchFeatures(features, "provisioning").results;
  assert.equal(contextLine(page), "Page in Decisions · provisioning");
  assert.equal(contextLine(searchFeatures(features, "products").results[0]), "Page"); // its own name: nothing to add
  const groups = (q) => mergeGroups([], searchFeatures(features, q), { kind: "guide", label: "Guides", results: [{ tier: 3, name: "A guide" }] });
  assert.ok(pageAnswers(groups("provisioning")));
  assert.ok(!pageAnswers(groups("Client A"))); // a name nothing here has: said first
  assert.ok(!pageAnswers([]));
});

test("signing off and accepting: what there is, and that a report records neither", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL });
  for (const q of ["approve", "acceptance", "sign off"]) {
    const { results } = searchFeatures(features, q);
    const hit = results.find((r) => r.id === "/reports#issue");
    assert.match(contextLine(hit), /^A dated copy that doesn't change.*\. No sign-off or acceptance is recorded, except on a failure report$/, q);
    assert.ok(!results.some((r) => r.path === "/reports" && r.id !== "/reports#issue"), q); // one answer, never the bare page
  }
  assert.equal(searchFeatures(featureList({ live: liveEntries({}), has: {} }), "approval").results[0].id, "/reports#issue");
});

test("provisioning: the forecasts that size spares, then the product's parts list", () => {
  const ids = searchFeatures(featureList({ live: liveEntries(ALL), has: ALL }), "provisioning").results.map((r) => r.id);
  assert.ok(ids.indexOf("export:parts") > 0, ids.join());
  assert.equal(searchFeatures(featureList({ live: liveEntries(ALL), has: ALL }), "provisioning").results[0].path, "/forecasts");
});

test("a support-data standard finds what can be taken out, and says it isn't that format", () => {
  const features = featureList({ live: liveEntries(ALL), has: ALL });
  for (const q of ["S3000L", "GEIA-STD-0007", "LSAR", "exchange format"]) {
    const [r] = searchFeatures(features, q).results;
    assert.equal(r.id, "export:support", q);
    assert.match(contextLine(r), /CSV.* or the API\. No S3000L or GEIA-STD-0007 file/, q);
  }
  assert.deepEqual(searchFeatures(features, "LSA").results.slice(0, 2).map((r) => r.id), ["tab:maintenance", "export:support"]);
  assert.ok(!searchFeatures(featureList({ live: liveEntries({}), has: {} }), "S3000L").results.length);
});

test("stock and lead times lead to the stores, the Spares forecast and a product's parts, never first to a tab that needs classes", () => {
  const list = featureList({ live: liveEntries(ALL), has: ALL });
  const paths = (q) => searchFeatures(list, q).results.map((r) => r.path);
  assert.deepEqual(paths("stock").slice(0, 3), ["/maintenance/stores", "/forecasts/spares", "/products"]);
  assert.deepEqual(paths("lead time").slice(0, 2).sort(), ["/forecasts/spares", "/products"]);
  for (const q of ["stocking", "reorder level", "reorder point", "service level"]) assert.equal(paths(q)[0], "/forecasts/spares", q);
  assert.equal(paths("stocking settings")[0], "/products");
  assert.deepEqual(paths("inventory").slice(0, 3), ["/maintenance/stores", "/forecasts/spares", "/products"]);
  // It says where they are, not only "Products": the way there is the part's own name in this box.
  assert.match(contextLine(searchFeatures(list, "parts and stock").results[0]), /search its part number or name here/);
});

test("someone after a way to copy an RCM finds the guide's section that says how, with Maintenance on", () => {
  const list = featureList({ live: liveEntries(ALL), has: ALL });
  for (const q of ["copy RCM", "same analysis", "like pump", "duplicate rcm"]) {
    assert.equal(searchFeatures(list, q).results[0]?.label, "Copy an RCM to a like position", q);
  }
  const hit = list.find((f) => f.guide);
  assert.equal(hit.path, "/guides/rcm-on-your-asset-tree#same-analysis");
  // The section is there to open at.
  const guide = readFileSync(new URL("./content/guides/rcm-on-your-asset-tree.md", import.meta.url), "utf8");
  assert.ok(guide.includes(`<a id="${hit.anchor}"></a>`));
  assert.ok(!featureList({ live: liveEntries({}), has: {} }).some((f) => f.guide));
});
