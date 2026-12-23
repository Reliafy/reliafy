// ---- The headings guard (design system role 8) ---------------------------------
// Every page's header is PageHeader (components/ui/PageHeader.jsx): its
// breadcrumb, title, one-line purpose and actions. A breadcrumb anywhere else
// (a pane with no page header: the Explorer's panel heading, the RCM
// worksheet's details) is ui/Breadcrumbs.jsx, the one PageHeader draws. A small
// text button is Button variant="link" size="sm". A heading inside a card or
// panel is CardHeader, Section or Panel.Section
// (docs/design-system/components/PageHeader.md, Breadcrumbs.md, Card.md, Section.md).
// This fails, naming the file, when:
//   - a component writes its own page-level <h1> (outside PageHeader), apart
//     from the public site, sign-in and print pages listed in H1_EXEMPT;
//   - a component builds its own breadcrumb: className "crumb", or the old
//     `tt-crumb`, `rw-crumbs`, `rsw-crumbs`, and a stylesheet defining them;
//   - `crumb-link` (the breadcrumb's step) is used outside ui/Breadcrumbs.jsx,
//     e.g. as a small link button in a table row;
//   - a heading (h1–h6, or a dynamic <H>) carries a class of its own that
//     isn't a shared one (SHARED_HEADING), more often than
//     headingsGuard.baseline.json allows. The baseline is the ratchet: the
//     one-off heading classes still to move (CardHeader / Section /
//     Panel.Section); it may only shrink.
// Comment lines are skipped.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const BASELINE_PATH = fileURLToPath(new URL("./headingsGuard.baseline.json", import.meta.url));

// Pages that keep their own <h1>, each for its reason.
export const H1_EXEMPT = {
  "components/PageHeader.jsx": "the shared header itself",
  "components/ui/PageHeader.jsx": "the shared header itself",
  "components/LocalAuthCard.jsx": "the sign-in card: no app frame, no breadcrumb or actions",
  "components/GuideBody.jsx": "a guide article's title (public site and Help drawer article layout)",
  "views/Landing.jsx": "public site: marketing hero",
  "views/ProductPage.jsx": "public site: marketing page",
  "views/LearnIndex.jsx": "public site: article index",
  "views/LearnArticle.jsx": "public site: article",
  "views/ReferenceIndex.jsx": "public site: article index",
  "views/ReferenceFamily.jsx": "public site: article",
  "views/GuidesIndex.jsx": "public site: article index",
  "views/GuidePage.jsx": "public site: article",
  "views/Blog.jsx": "public site: article index",
  "views/BlogPost.jsx": "public site: article",
  "views/WhatsNew.jsx": "public site: article index",
  "views/WhatsNewPost.jsx": "public site: article",
  "views/PrivacyPage.jsx": "public site: article",
  "views/TermsPage.jsx": "public site: article",
  "views/ApiDocsPublicPage.jsx": "public site: article layout of the API docs",
  "views/PublicReport.jsx": "share page: a report's own title block",
  "views/Unsubscribe.jsx": "signed-out one-message page",
  "views/Login.jsx": "sign-in page",
  "views/OAuthConsent.jsx": "sign-in consent page",
  "views/FmeaPrint.jsx": "print layout",
  "views/FailureReportPrint.jsx": "print layout",
};

// Heading classes that are the shared components' own, or utilities.
export const SHARED_HEADING = new Set([
  "card-title", // CardHeader
  "psec-title", // Section / Panel.Section
  "pnl-title", "pnl-sec-title", // Panel's head and Panel.Section's
  "table-pane-title", // TablePane's head
  "empty-state-title", // EmptyState
  "tt-h1", // the Explorer panel's own title (SlimHeader; a pane, so not PageHeader)
  "login-h1", // the sign-in card's title (sign-in, consent and unsubscribe pages: H1_EXEMPT)
  "sr-only", "m-0", // utilities
]);

const OLD_CRUMBS = ["tt-crumb", "rw-crumbs", "rsw-crumbs"];

const COMMENT_LINE = /^\s*(\/\/|\/\*|\*)/;
const code = (text) => text.split("\n").map((l) => (COMMENT_LINE.test(l) ? "" : l)).join("\n");

const CLASS_STRING = /className=\{?\s*(?:"([^"]*)"|`([^`]*)`|'([^']*)')/g;
const tokensOf = (m) => (m[1] ?? m[2] ?? m[3] ?? "").split(/[\s${}+"'?:]+/).filter(Boolean);
const HEADING = /<(h[1-6]|H)\b([^>]*?)>/g;

// The breadcrumb rules for one .jsx file: a list of offences.
export function crumbOffences(text, file = "") {
  const src = code(text);
  const found = [];
  if (!Object.hasOwn(H1_EXEMPT, file) && /<h1\b/.test(src)) found.push("page-level <h1> outside PageHeader");
  if (file !== "components/ui/Breadcrumbs.jsx") {
    for (const m of src.matchAll(CLASS_STRING)) {
      const t = tokensOf(m);
      if (t.includes("crumb")) found.push(`hand-built breadcrumb: ${m[0]}`);
      if (t.includes("crumb-link")) found.push(`crumb-link outside Breadcrumbs: ${m[0]}`);
      for (const c of OLD_CRUMBS) if (t.includes(c)) found.push(`${c}: ${m[0]}`);
    }
  }
  return found;
}

// The old breadcrumb classes defined again in a stylesheet.
export function cssOffences(text) {
  return OLD_CRUMBS.filter((c) => new RegExp(`\\.${c}(?![\\w-])`).test(text)).map((c) => `.${c} defined`);
}

// One-off heading classes in a .jsx file: {class: n}.
export function headingClasses(text) {
  const out = {};
  for (const h of code(text).matchAll(HEADING)) {
    for (const m of h[2].matchAll(CLASS_STRING)) {
      for (const t of tokensOf(m)) {
        if (SHARED_HEADING.has(t) || !/^[a-z][\w-]*$/.test(t)) continue;
        out[t] = (out[t] || 0) + 1;
      }
    }
  }
  return out;
}

function files(dir = SRC, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = `${dir}${entry.name}`;
    if (entry.isDirectory()) files(`${path}/`, out);
    else if (/\.(jsx|js|css)$/.test(entry.name) && !/\.test\.js$/.test(entry.name)) out.push(path);
  }
  return out.sort();
}

test("the guard catches hand-built headers and breadcrumbs and leaves the shared ones alone", () => {
  assert.deepEqual(crumbOffences("<header><h1>Title</h1></header>", "views/X.jsx"), ["page-level <h1> outside PageHeader"]);
  assert.deepEqual(crumbOffences("<h1>Title</h1>", "views/Landing.jsx"), []);
  assert.equal(crumbOffences('<div className="crumb"><b>x</b></div>', "views/X.jsx").length, 1);
  assert.equal(crumbOffences('<button className="crumb-link" onClick={f}>edit</button>', "views/X.jsx").length, 1);
  assert.equal(crumbOffences('<nav className={"rw-crumbs" + (all ? " all" : "")}>', "views/X.jsx").length, 1);
  assert.deepEqual(crumbOffences('<Breadcrumbs items={[]} /> <Button variant="link" size="sm">edit</Button>', "views/X.jsx"), []);
  assert.deepEqual(crumbOffences('<Link className="crumb-link" to="/">x</Link>', "components/ui/Breadcrumbs.jsx"), []);
  assert.deepEqual(crumbOffences("// <h1>in a comment</h1>", "views/X.jsx"), []);
  assert.deepEqual(cssOffences(".tt-crumb { display: flex; }\n.rsw-crumbs-x {}"), [".tt-crumb defined"]);
  assert.deepEqual(headingClasses('<h2 className="lib-h">A</h2><h3 className="psec-title">B</h3><H className="card-title">C</H><h4 className="sr-only">D</h4>'), { "lib-h": 1 });
  assert.deepEqual(headingClasses('<h2 id="x" className={"ml-h " + (a ? "on" : "")}>A</h2>'), { "ml-h": 1 });
});

test("no hand-built page header, breadcrumb or crumb-link button comes back", () => {
  const over = [];
  for (const path of files()) {
    const file = path.slice(SRC.length);
    const text = readFileSync(path, "utf8");
    const found = file.endsWith(".css") ? cssOffences(text) : file.endsWith(".jsx") ? crumbOffences(text, file) : [];
    for (const f of found) over.push(`src/${file}: ${f}`);
  }
  assert.deepEqual(over, [], "Use PageHeader for a page's header, ui/Breadcrumbs for a breadcrumb in a pane, and Button variant=\"link\" size=\"sm\" for a small text button (docs/design-system/components/PageHeader.md, Breadcrumbs.md).");
});

test("no file has more one-off heading classes than the baseline allows (it may only shrink)", () => {
  const baseline = JSON.parse(readFileSync(BASELINE_PATH, "utf8"));
  const now = {};
  for (const path of files()) {
    const file = path.slice(SRC.length);
    if (!file.endsWith(".jsx")) continue;
    const found = headingClasses(readFileSync(path, "utf8"));
    if (Object.keys(found).length) now[file] = found;
  }
  const allowed = (file, c) => baseline.files[file]?.[c] ?? 0;
  if (process.env.UPDATE_HEADINGS_BASELINE) {
    const raised = [];
    for (const [file, found] of Object.entries(now)) {
      for (const [c, n] of Object.entries(found)) if (n > allowed(file, c)) raised.push(`src/${file} ${c}: ${n}`);
    }
    assert.deepEqual(raised, [], "The baseline may only shrink: use CardHeader, Section or Panel.Section instead.");
    writeFileSync(BASELINE_PATH, `${JSON.stringify({ ...baseline, files: now }, null, 2)}\n`);
    return;
  }
  const over = [];
  const under = [];
  for (const file of [...new Set([...Object.keys(now), ...Object.keys(baseline.files)])].sort()) {
    const classes = new Set([...Object.keys(now[file] || {}), ...Object.keys(baseline.files[file] || {})]);
    for (const c of classes) {
      const n = now[file]?.[c] ?? 0;
      if (n > allowed(file, c)) over.push(`src/${file} ${c}: ${n} (allowed ${allowed(file, c)})`);
      else if (n < allowed(file, c)) under.push(`src/${file} ${c}: ${n} (baseline ${allowed(file, c)})`);
    }
  }
  assert.deepEqual(over, [], "A heading in a card or panel is CardHeader, Section or Panel.Section, with the type tokens (docs/design-system/components/Card.md, Section.md).");
  assert.deepEqual(under, [], "Fewer than the baseline: lower these in src/components/headingsGuard.baseline.json (or run UPDATE_HEADINGS_BASELINE=1 node --test src/components/headingsGuard.test.js).");
});
