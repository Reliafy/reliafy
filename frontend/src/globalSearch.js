// The one search for everything (the header's search box and ⌘K / Ctrl-K; GlobalSearch.jsx).
// The records come from the server (GET /api/search: the register, data, models, diagrams,
// saved analyses, reports, libraries), ranked there. The app's own pages and Explorer tabs
// (with plain synonyms, so "test planning" or "spares" lands on the capability) and the how-to
// guides are part of the bundle, so they're searched here, ranked the same way: exact, then
// starts with, then whole words, then inside, then a near spelling (backend/services/global_search.py).
//
// The pages come from the live menu (navigation.js: what this workspace has), the account pages
// the router has, Test planning's tabs (testPlanning.js) and the Explorer's tabs on offer
// (explorerTabs.js), so a page added there is found without touching this file; SYNONYMS adds
// the words people use for them.
//
// Pure functions (no React), tested in globalSearch.test.js.
import { filterGuideGroups } from "./guideFilter.js";
import { flatEntries } from "./navigation.js";
import { OFFERED_TABS, TREE_ONLY_TABS } from "./explorerTabs.js";
import { explorerPath } from "./assetTree.js";
import { TEST_PLAN_TABS, TEST_PLANNING_PATH } from "./testPlanning.js";
import { formatDate } from "./dates.js";

// The words people use for one of Test planning's tabs, beside the page's own.
const TEST_PLAN_WORDS = {
  growth: ["growth plan", "growth curve", "growth test", "planned growth", "duane", "crow-amsaa", "mil-hdbk-189", "target mtbf", "hours to reach an mtbf"],
};

// What people look for when a report has to be kept as it was, or signed or accepted.
const ISSUE_WORDS = ["issue", "issues", "version", "versions", "version history", "freeze", "frozen copy", "dated copy", "as it was",
  "record copy", "approve", "approval", "approved", "sign off", "sign-off", "signed off", "sign it off", "acceptance", "accept",
  "customer acceptance", "customer comments"];

// ---- ranking (the server's, word for word) --------------------------------------------------

const SPLIT = /[\s›/,;:()[\]·|]+/;
const norm = (t) => String(t ?? "").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
export const queryWords = (q) => norm(q).split(SPLIT).filter(Boolean).slice(0, 8);

function distance(a, b, most) {
  let prev2 = [];
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const cur = [i];
    for (let j = 1; j <= b.length; j += 1) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cur[j] = Math.min(cur[j], prev2[j - 2] + 1);
    }
    if (Math.min(...cur) > most) return most + 1;
    prev2 = prev;
    prev = cur;
  }
  return prev[b.length];
}

// Whether `b` (or its start, a word still being typed) is a small typo away from `a`. Never for
// a short word or a code (a word with a digit: a tag, a serial, a part number).
// The first letter must match (or be swapped with the second): "mower" isn't "lower".
export function near(a, b) {
  if (a.length < 4 || !b || /\d/.test(a)) return false;
  if (a[0] !== b[0] && !(b.length > 1 && a[0] === b[1] && a[1] === b[0])) return false;
  const most = a.length <= 7 ? 1 : 2;
  return [b, b.slice(0, a.length), b.slice(0, a.length + 1)]
    .some((c) => Math.abs(c.length - a.length) <= most && distance(a, c, most) <= most);
}

// How well a record matches: 0 exact key, 1 a key starts with it, 2 every word starts a word,
// 3 every word inside, 4 near spellings; null for no match.
export function matchTier(q, keys = [], extra = []) {
  const whole = norm(q).slice(0, 200);
  const words = queryWords(q);
  const ks = keys.filter(Boolean).map(norm);
  const text = [...ks, ...extra.filter(Boolean).map(norm)].join(" ");
  if (!words.length || !text) return null;
  if (ks.includes(whole)) return 0;
  if (ks.some((k) => k.startsWith(whole))) return 1;
  const tw = text.split(SPLIT).filter(Boolean);
  if (words.every((w) => tw.some((t) => t.startsWith(w)))) return 2;
  const missing = words.filter((w) => !text.includes(w));
  if (!missing.length) return 3;
  if (missing.every((w) => tw.some((t) => near(w, t)))) return 4;
  return null;
}

const byTier = (a, b) => a.tier - b.tier;

// ---- the app's pages and tabs ---------------------------------------------------------------

// The words people use for a page or a tab (keyed by its address, or "tab:<id>" for an Explorer
// tab), beyond its own name.
export const SYNONYMS = {
  "/home": ["dashboard", "start"],
  "/products": ["designs", "bom", "bom import", "import a bom", "bill of materials", "parts list", "parts",
    "part number",
    "serial numbers", "build items", "revision"],
  "/asset-register": ["asset register", "sites", "equipment", "hierarchy", "register", "explorer"],
  "/maintenance/work-orders": ["work orders", "jobs", "due work", "overdue"],
  "/maintenance/calendar": ["work ahead", "schedule", "planner", "workload", "hours available", "shutdowns"],
  "/maintenance/packages": ["work packages", "maintenance plan", "planned maintenance", "pm"],
  "/maintenance/plans": ["maintenance plan", "plan versions", "plan drafts", "plan review"],
  "/maintenance/stores": ["stock", "inventory", "spares and spare parts in the stores", "parts on order", "at its reorder point", "to buy", "store"],
  "/maintenance/performance": ["maintenance performance", "maintenance report", "kpi", "on time", "schedule compliance", "planned maintenance percentage",
    "backlog", "mttr", "downtime", "maintenance cost", "parts used"],
  "/maintenance/required-by-law": ["legal", "statutory", "compliance", "regulation", "certificates", "inspections", "audit"],
  "/maintenance/rcm": ["rcm", "reliability centred maintenance", "reliability centered maintenance", "maintenance strategy"],
  "/data": ["datasets", "upload", "csv", "excel", "import data", "life data", "import readings", "warranty table", "nevada chart",
    "censored data", "suspensions"],
  "/models": ["all models", "fit"],
  "/models/life": ["non-repairable models", "life models", "weibull", "fit a distribution", "b10", "b-life",
    "lognormal", "exponential", "best fit", "kaplan-meier", "survival curve", "regression", "covariates", "cox", "proportional hazards",
    "proof test results",
    "chance per check", "check findings", "probability of failure per demand", "per demand", "one-shot",
    "competing risks", "stress-strength", "adjust for conditions", "acceleration factor", "shelf life", "accelerated ageing", "accelerated aging", "q10", "time to failure", "warranty",
    "prior", "bayesian", "few failures", "no failures"],
  "/models/new?mode=params&life=counts": ["failure rate from proof tests", "constant failure rate", "failures in a running time",
    "failures per million hours", "field failure rate", "dangerous failure rate", "lambda du", "fit rate", "proof test failures"],
  "/models/recurrent": ["repairable models", "recurrent", "crow-amsaa", "reliability growth", "mcf", "repeat failures",
    "success/fail trials", "success or failure trials", "go/no-go trials", "pass/fail trials", "trials", "firings", "lloyd-lipow",
    "growth plan", "growth curve", "duane",
    "mtbf", "mean time between failures", "failure rate", "keeps failing", "failure log", "breakdowns",
    "removal rate", "removals", "unscheduled removals", "unscheduled removal rate", "mtbur", "mean time between unscheduled removals",
    "mtbr", "mean time between removals", "alert level", "alert limit", "removal alert", "expected removals",
    "software reliability", "software defects", "bugs", "defects left", "faults left", "release time", "when to release", "goel-okumoto"],
  "/models/alt": ["accelerated life testing", "alt", "stress", "arrhenius"],
  "/models/degradation": ["degradation", "wear", "p-f"],
  "/models/joint": ["condition and life", "joint model", "condition monitoring", "readings and failures"],
  "/predictions": ["parts count", "handbook", "217f", "failure rate prediction", "mtbf"],
  "/maintainability": ["mttr", "repair time", "availability"],
  "/systems/rbds": ["rbd", "reliability block diagram", "availability", "system reliability", "redundancy", "missions", "phases",
    "mission profile", "mission phases", "phased mission", "outage", "outages", "outage history", "outage log", "downtime",
    "standby", "standby spares", "shelf spares", "spares on the shelf", "system availability with spares", "k of n", "k-out-of-n", "2oo3", "common cause", "beta factor", "safety function", "sil", "pfd", "pfdavg", "pfdavg formula",
    "probability of failure on demand", "sif", "sis", "hipps", "iec 61508", "iec 61511", "risk reduction factor", "rrf", "block diagram",
    "production availability", "energy availability", "availability guarantee", "energy guarantee", "guaranteed energy",
    "guaranteed output", "output guarantee", "output", "capacity", "derated",
    "requirement", "target", "allocation", "apportionment", "design to a target", "design review"],
  "/systems/fault-trees": ["fault tree", "fta", "top event", "cut sets"],
  "/systems/runs": ["simulation", "monte carlo", "simulation runs"],
  "/libraries": ["library", "handbooks", "generic failure rates", "published rates"],
  "/strategy": ["saved analyses", "decisions"],
  "/strategy/replacement": ["preventive replacement", "replacement interval", "age replacement", "block replacement", "pm interval",
    "when to replace", "cost of failure", "soft life", "soft time", "opportunity", "opportunistic replacement",
    "opportunistic maintenance", "shop visit", "shutdown", "turnaround"],
  "/strategy/compare": ["compare models", "a or b"],
  "/data?compare=1": ["compare suppliers", "which supplier", "compare sites", "compare designs", "before and after", "log-rank",
    "supplier comparison", "difference between groups"],
  "/strategy/failure-finding": ["hidden failures", "proof test", "test interval"],
  "/strategy/overhaul-replace": ["overhaul"],
  [TEST_PLANNING_PATH]: ["test planning", "test plan", "demonstration test", "zero-failure test", "success run",
    "sample size", "reliability test", "test result", "finished test", "test failed", "units failed", "demonstrated reliability",
    "demonstrated mtbf"],
  "/forecasts": ["fleet forecast", "forecast", "spares", "spare parts", "demand", "how many failures", "warranty returns", "financial year", "budget",
    "provisioning", "initial provisioning list", "initial spares", "recommended spares", "stock level",
    "rotable pool", "repair pool", "depot", "deliveries", "fleet entering service"],
  "/forecasts/spares": ["spares", "stock", "inventory", "spare parts", "critical spares", "spares to hold", "how many to hold", "stock to hold", "stock on hand", "lead time",
    "critical spares short", "spares short", "short spares", "parts short", "short", "spares below minimum", "repair turnaround", "spares availability", "minimum stock",
    "stocking", "stock levels", "stocking level", "reorder", "reorder level", "reorder point", "when to reorder", "service level"],
  "/risk": ["condition monitoring", "remaining life", "rul", "alarms", "tracked items"],
  "/reports": ["report", "share", "export", "evidence", "evidence pack", "design review", "gate review",
    "customer", "print"],
  "/agent": ["ai", "assistant", "chat"],
  "/settings?tab=api": ["api keys", "api key", "tokens", "access token"],
  "/settings?tab=apps": ["oauth", "claude", "mcp connection"],
  "/api-docs": ["api", "rest", "developer"],
  "/api-docs/cli": ["cli", "command line"],
  "/api-docs/mcp": ["mcp", "claude", "agent tools"],
  "/changes": ["history", "activity", "audit"],
  "/billing": ["upgrade", "price", "pricing", "plan", "pro", "invoice", "subscription", "cancel", "downgrade", "free plan"],
  "tab:rcm": ["rcm", "failure modes", "functions", "decisions"],
  "tab:fmea": ["fmea", "fmeca", "criticality", "rpn", "failure modes"],
  "tab:maintenance": ["maintenance tasks", "tasks", "pm", "work packages", "packages", "lsa", "logistic support analysis", "consumables", "spares for the year", "maintenance forecast",
    "support equipment", "tools", "task analysis", "lsa record", "trade rates", "labour hours", "what it needs"],
  "tab:reports": ["failures", "defects", "failure reports", "sign off", "sign-off"],
  "tab:models": ["life models", "modelling"],
  "tab:missions": ["missions", "mission", "mission profile", "phases", "sortie", "what if"],
  "tab:condition": ["condition monitoring", "risk", "alarms", "remaining life"],
  "tab:forecast": ["fleet forecast", "forecast"],
  "tab:spares": ["spares", "spare parts", "stock"],
  "tab:measurements": ["readings", "meters", "sensors", "measuring points"],
  "tab:lsa": ["lsa", "logistic support analysis", "logistics", "supportability", "consumables"],
  "tab:parts": ["parts", "stock", "inventory"],
  "tab:classes": ["classes", "taxonomy"],
};

// The account and help pages the router has beyond the menu, with the condition each needs.
const OTHER_PAGES = [
  { label: "Compare groups", path: "/data?compare=1", context: "Data" },
  { label: "Failure rate from a count of failures", path: "/models/new?mode=params&life=counts", context: "Models › New model" },
  { label: "Settings", path: "/settings" },
  { label: "API access", path: "/settings?tab=api", context: "Settings" },
  { label: "Connected apps", path: "/settings?tab=apps", context: "Settings" },
  { label: "API docs", path: "/api-docs" },
  { label: "Command line (CLI)", path: "/api-docs/cli", context: "API docs" },
  { label: "Python client", path: "/api-docs/python", context: "API docs" },
  { label: "MCP server", path: "/api-docs/mcp", context: "API docs" },
  { label: "What changed", path: "/changes" },
  { label: "Plan and billing", path: "/billing", needs: "billing" },
  { label: "Team settings", path: "/team", needs: "team" },
  { label: "Data model", path: "/data-model", needs: "dataModel" },
];

// A section of a guide that answers something people look for as if it were a command. The guide itself is out of
// the index until Maintenance opens (hidden), so with Maintenance on its section is found here, by its words.
const GUIDE_SECTIONS = [
  { label: "Copy an RCM to a like position", guide: "rcm-on-your-asset-tree", anchor: "same-analysis", needs: "maintenance",
    context: "In the RCM guide", words: ["copy rcm", "copy the rcm", "copy analysis", "copy fmea", "copy failure modes", "copy tasks", "duplicate rcm",
      "same analysis", "same rcm", "like pump", "like pumps", "like position", "like equipment", "identical pumps", "identical equipment", "reuse an rcm",
      "rcm template"] },
];

// Every page and tab this viewer can open, as search entries {id, label, path, context, words,
// tab?}. `live`: the live menu (navigation.js liveEntries / useRoles().live); `has` its needs;
// `billing`, `team`: the deployment has billing, a team workspace is open.
export function featureList({ live = [], has = {}, billing = false, team = false } = {}) {
  const out = [];
  const seen = new Map();
  const add = (f) => {
    const before = seen.get(f.path);
    if (before) {
      before.words.push(f.label, ...(f.words || []));
      return;
    }
    const entry = { kind: "feature", id: f.path, context: "Page", ...f, words: [...(SYNONYMS[f.path] || []), ...(f.words || [])] };
    seen.set(f.path, entry);
    out.push(entry);
  };
  for (const top of live) {
    const group = top.entries ? top.label : null;
    for (const e of top.entries ? flatEntries(top.entries) : [top]) {
      const where = group ? `${group} › ${e.label}` : e.label;
      // An entry that opens on its first child is that child's page: one entry, both names.
      if (e.opensOnFirstChild && e.children?.[0]?.to === e.to) {
        add({ label: e.children[0].label, path: e.to, context: group ? `Page in ${group}` : "Page", words: [e.label] });
      } else {
        add({ label: e.label, path: e.to, context: group ? `Page in ${group}` : "Page" });
      }
      for (const c of e.children || []) add({ label: c.label, path: c.to, context: `Page in ${where}` });
    }
  }
  if (seen.has("/strategy")) {
    for (const t of TEST_PLAN_TABS.slice(1)) {
      add({ label: t.label, path: t.path, context: "Strategy › Test planning", words: ["test planning", "test plan", ...(TEST_PLAN_WORDS[t.id] || [])] });
    }
  }
  // Home's "Critical spares short" is there with Maintenance alone: an entry of its own, so it says why it's Home. It
  // comes after the page that works it out, as it's empty until parts are marked critical.
  if (has.maintenance && seen.has("/home")) {
    out.push({ kind: "feature", id: "/home#critical-spares", label: "Critical spares short", path: "/home", after: true,
      context: "On Home: the parts marked critical with fewer in stock than they keep", words: ["spares short", "short spares", "spares below minimum"] });
  }
  const ok = { billing, team, dataModel: !!(has.graph && has.preview) };
  for (const p of OTHER_PAGES) if (!p.needs || ok[p.needs]) add({ ...p, context: p.context ? `Page in ${p.context}` : "Page" });
  // With the asset tree alone: its own tabs (explorerTabs.js TREE_ONLY_TABS).
  if (has.maintenance || has.tree) {
    for (const t of OFFERED_TABS) {
      if (t.id === "summary" || (!has.maintenance && !TREE_ONLY_TABS.has(t.id))) continue;
      const arrange = t.kinds.includes("pos") ? "positions" : "classes";
      out.push({
        kind: "feature", id: `tab:${t.id}`, label: t.label, tab: t.id, path: explorerPath(arrange, { tab: t.id }),
        // A tab only an item class has (Forecast, Spares) says so: on an asset's positions there's no such tab
        // (SPC-J07 looked for Spares there).
        classOnly: !t.kinds.includes("pos"),
        context: t.kinds.includes("pos") ? "Tab in the Explorer, on an asset"
          : "Tab in the Explorer, on an item class (an asset arranged by Classes) whose positions have a position class",
        words: [...(SYNONYMS[`tab:${t.id}`] || [])], about: t.title,
      });
    }
  }
  // Issuing is something done on a report's own page: found by name, it opens the list to pick one from. It records
  // no approval, and only a failure report has a sign-off: someone after one is told so, with what there is.
  if (seen.has("/reports")) {
    out.push({
      kind: "feature", id: "/reports#issue", saysWhy: true, label: "Issue a report", path: "/reports",
      context: "A dated copy that doesn't change, to share or print. No sign-off or acceptance is recorded, except on a failure report",
      words: ISSUE_WORDS,
    });
  }
  if (has.maintenance) {
    out.push({
      kind: "feature", id: "export:parts", saysWhy: true, label: "A product's parts list as a file", path: "/products",
      context: "CSV, from Export on its Maintenance tab: quantities and planned use. How many spares to hold is under Forecasts",
      words: ["parts list", "provisioning", "provisioning list", "initial provisioning list", "bom export", "export a bom", "quantities rolled up"],
    });
  }
  // A part's stock, lead time and cost are on its own page, which the menu has no entry for: the quick way is its
  // name in this very box. Bare, "Products" opened a list with nothing about stock on it.
  if (has.maintenance) {
    out.push({
      kind: "feature", id: "part:stock", saysWhy: true, label: "A part's stock, lead time and cost", path: "/products",
      context: "On the part's own page: search its part number or name here. How many to hold is in a spares forecast",
      words: ["parts and stock", "stock", "stocking settings", "lead time", "stock of a part", "part cost", "inventory"],
    });
  }
  // What a customer's support-data contract asks for: what can be taken out, and that it isn't the exchange
  // file itself, so a search for the standard's name doesn't end at "Nothing matches" or promise the format.
  if (has.maintenance) {
    out.push({
      kind: "feature", id: "export:support", saysWhy: true, label: "Tasks, their needs and support equipment as files", path: "/products",
      context: "CSV, or one Excel workbook, from Export on the Maintenance tab of a product or an asset, or the API. No S3000L or GEIA-STD-0007 file",
      words: ["s3000l", "geia-std-0007", "geia std 0007", "mil-std-1388", "lsar", "lsa data", "lsa export", "exchange format",
        "data exchange", "structured export", "support equipment list", "task analysis records"],
    });
  }
  for (const { needs, ...s } of GUIDE_SECTIONS) {
    if (has[needs]) out.push({ kind: "feature", id: `guide:${s.anchor}`, path: `/guides/${s.guide}#${s.anchor}`, ...s });
  }
  return out;
}

// The pages and tabs matching `q`, best first (a tie keeps the menu's order).
export function searchFeatures(features, q, limit = 5) {
  const hits = [];
  features.forEach((f, i) => {
    const tier = matchTier(q, [f.label, ...(f.words || [])], [f.context, f.about]);
    // On a tie: a page that opens as it is, before a tab that needs an item class picked first or a list empty until
    // it's filled; one named so, before one that only has it among its other words; then the one whose name is nearer
    // to it (an answer in words, such as where a part's stock is, comes after the page that does it).
    if (tier == null) return;
    const label = matchTier(q, [f.label]) ?? 9;
    // Found by one of its other words: said under it, so "provisioning" isn't answered by a bare "Fleet forecasts".
    // As typed when it's that very word ("LSA", not "lsa").
    const word = label !== tier && !f.saysWhy && matchTier(q, [f.label], [f.context]) == null ? (f.words || []).find((w) => matchTier(q, [w]) === tier) : null;
    const via = word && norm(word) === norm(q) ? String(q).trim() : word;
    hits.push({ ...f, name: f.label, tier, i, last: f.classOnly || f.after ? 1 : 0, named: label === tier ? 0 : 1, byName: f.saysWhy ? 9 : label, ...(via ? { via } : {}) });
  });
  hits.sort((a, b) => a.tier - b.tier || a.last - b.last || a.named - b.named || a.byName - b.byName || a.i - b.i);
  return { kind: "feature", label: "Pages and tabs", total: hits.length, results: hits.slice(0, limit) };
}

// Where a tab's entry opens from where you are: on the asset open in the Explorer now (its ?root=
// and row kept), else the Explorer's address with the tab, which asks which asset to open it on.
export function featureHref(feature, pathname = "", search = "") {
  if (!feature.tab || pathname !== "/asset-register/explorer") return feature.path;
  const here = new URLSearchParams(search);
  if (!here.get("root")) return feature.path;
  here.set("tab", feature.tab);
  return `${pathname}?${here}`;
}

// ---- the guides -----------------------------------------------------------------------------

// The how-to guides matching `q` (guideFilter.js's match: every word in the title, task or
// text), plus near spellings of a title's words; those named in their title first, then those that say
// most about it.
export function searchGuides(guides, q, limit = 4) {
  const matched = filterGuideGroups([{ category: "", items: guides }], q)[0]?.items || [];
  const inFilter = new Set(matched.map((g) => g.slug));
  const hits = [];
  guides.forEach((g, i) => {
    let tier = matchTier(q, [g.title], [g.task]);
    if (tier == null && inFilter.has(g.slug)) tier = 3;
    if (tier != null) {
      // Among guides that only mention it, the one that says most about it.
      const said = queryWords(q).length ? Math.min(...queryWords(q).map((w) => norm(g.body).split(w).length - 1)) : 0;
      const words = norm([g.title, g.task, g.body].join(" ")).split(/[^\p{L}\p{N}-]+/u);
      const whole = queryWords(q).length ? Math.min(...queryWords(q).map((w) => words.filter((t) => t === w).length)) : 0;
      hits.push({ said, whole, kind: "guide", id: g.slug, slug: g.slug, name: g.title, context: g.task || "Guide", tier, i,
        body: !inFilter.has(g.slug) || matchTier(q, [g.title], [g.task]) == null });
    }
  });
  // A guide with the word itself comes before one whose title or task only has a longer word that starts with it
  // ("prior" isn't "priority"). With no guide saying the word, it's one still being typed.
  if (hits.some((h) => h.whole)) hits.filter((h) => !h.whole && h.tier === 2).forEach((h) => Object.assign(h, { tier: 3, body: true }));
  hits.sort((a, b) => a.tier - b.tier || Number(a.body) - Number(b.body) || (a.body ? b.whole - a.whole || b.said - a.said : 0) || a.i - b.i);
  return { kind: "guide", label: "Guides", total: hits.length, results: hits.slice(0, limit) };
}

// ---- the panel ------------------------------------------------------------------------------

// The server's groups and the pages' and guides' as one list: the group with the best match
// first; on a tie, records, then pages and tabs, then guides. Empty groups drop out.
// Near spellings (tier 4) only when nothing matches as typed: a real match never sits beside
// near-misses.
export function mergeGroups(server = [], features = null, guides = null) {
  let all = [...server, features, guides].filter((g) => g && g.results?.length);
  if (all.some((g) => g.results.some((r) => (r.tier ?? 9) < 4))) {
    all = all.map((g) => {
      const results = g.results.filter((r) => r.tier !== 4);
      return { ...g, results, total: Math.max(results.length, (g.total ?? g.results.length) - (g.results.length - results.length)) };
    }).filter((g) => g.results.length);
  }
  return all
    .map((g, i) => ({ g, i, best: Math.min(...g.results.map((r) => r.tier ?? 9)) }))
    .sort((a, b) => a.best - b.best || a.i - b.i)
    .map(({ g }) => ({ ...g, results: [...g.results].sort(byTier) }));
}

// Before anything is typed: the records opened lately (recentOpened.js pagesOpened), newest first,
// without the one on screen. ``place(path)``: where a record sits ("RBDs"), its second line.
export function recentGroup(opened = [], pathname = "", place = () => "", limit = 6) {
  const results = opened.filter((r) => r.path !== pathname).slice(0, limit)
    .map((r) => ({ kind: "recent", id: r.path, name: r.name, path: r.path, context: place(r.path) }));
  return results.length ? [{ kind: "recent", label: "Opened lately", results, total: results.length }] : [];
}

// Said over pages and guides when none of the workspace's own records match: without it, a search for
// another client's name shows guides and never says that nothing saved here has it. "" when some do,
// or when nothing at all matches (that has its own line).
export function noRecordsLine(server = [], groups = [], q = "", workspace = "") {
  if (!q || !groups.length || server.some((g) => g.results?.length)) return "";
  return `Nothing saved in ${workspace || "this workspace"} matches “${q}”.`;
}

// Whether a page or tab is what was typed (its name or one of its words, or the start of one): then the line
// above goes under the results, not over the answer.
export const pageAnswers = (groups = []) => groups[0]?.kind === "feature" && (groups[0].results[0]?.tier ?? 9) <= 1;

// Every result in panel order, each with its group's index ({group, result, index}).
export function flatResults(groups) {
  const out = [];
  groups.forEach((g, gi) => g.results.forEach((r) => out.push({ group: gi, result: r, index: out.length })));
  return out;
}

// The keyboard on the results (focus stays in the box): ↑ ↓ go one at a time and wrap; Tab and
// Shift+Tab jump to the first result of the next or the previous group. Null: not ours (the key
// does what it always does, so Tab past the last group leaves the box).
export function moveActive(groups, active, key, shift = false) {
  const flat = flatResults(groups);
  if (!flat.length) return null;
  const at = Math.min(Math.max(active ?? 0, 0), flat.length - 1);
  if (key === "ArrowDown") return (at + 1) % flat.length;
  if (key === "ArrowUp") return (at - 1 + flat.length) % flat.length;
  if (key === "Home") return 0;
  if (key === "End") return flat.length - 1;
  if (key === "Tab") {
    const g = flat[at].group + (shift ? -1 : 1);
    const first = flat.find((x) => x.group === g);
    return first ? first.index : null;
  }
  return null;
}

// `text` cut where the words typed are, for highlighting: [{text, hit}].
export function highlight(text, q) {
  const s = String(text ?? "");
  const typed = queryWords(q).sort((a, b) => b.length - a.length);
  // "Client A": the "a" of every word would be marked, so a single letter is only when it's all there is.
  const words = typed.some((w) => w.length > 1) ? typed.filter((w) => w.length > 1) : typed;
  if (!words.length || !s) return [{ text: s, hit: false }];
  const low = s.toLowerCase();
  const marks = new Array(s.length).fill(false);
  for (const w of words) {
    for (let i = low.indexOf(w); i >= 0; i = low.indexOf(w, i + 1)) marks.fill(true, i, i + w.length);
  }
  const out = [];
  for (let i = 0; i < s.length; i += 1) {
    const last = out[out.length - 1];
    if (last && last.hit === marks[i]) last.text += s[i];
    else out.push({ text: s[i], hit: marks[i] });
  }
  return out;
}

// The line under a result: what it is and where (the server's context), when it last changed,
// whether it's a shared sample.
export function contextLine(r) {
  return [r.context, r.via, r.updated_at && `updated ${formatDate(r.updated_at)}`, r.sample && "Sample"]
    .filter(Boolean).join(" · ");
}
