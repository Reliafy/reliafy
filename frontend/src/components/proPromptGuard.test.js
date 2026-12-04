// ---- The Pro prompt guard ---------------------------------------------------------
// Telling someone without Pro what Pro adds is one component: ProPrompt (an info
// Callout with the Pro mark and a "See what Pro adds" button), or its ProLink for
// the few places a box is too much (docs/design-system/components/ProPrompt.md).
// This fails, naming the file, when app code:
//   - writes "Upgrade to Pro" itself (only ProPrompt.jsx says what the link says,
//     and the Billing page's own purchase button);
//   - links or navigates to /billing outside the allow-list below (each with
//     its reason): an upgrade link is ProPrompt / ProLink;
//   - uses the marketing button class `cta` outside the public pages;
//   - brings back the old warning-coloured `upgrade-nudge` card, in a component
//     or a stylesheet.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

// Public, signed-out pages: the marketing `cta` buttons belong here only.
const PUBLIC = new Set([
  "components/PublicNav.jsx",
  "views/Landing.jsx",
  "views/ProductPage.jsx",
  "views/GuidePage.jsx",
  "views/PublicArtifact.jsx",
  "views/PublicLibraryPage.jsx",
  "views/ReferenceFamily.jsx",
  "views/LearnArticle.jsx",
  "views/BlogPost.jsx",
  "views/WhatsNewPost.jsx",
  "views/OAuthConsent.jsx", // the sign-in step of connecting an AI client, shown signed out
]);

// Files that may say "Upgrade to Pro" themselves.
const UPGRADE_WORDS = new Set([
  "components/ui/ProPrompt.jsx",
  "views/BillingPage.jsx", // the purchase button on the Billing page itself
]);

// Files that may link or navigate to /billing, and why. Anything else that
// sends someone there is an upgrade prompt: use ProPrompt or ProLink.
const BILLING_LINKS = {
  "components/ui/ProPrompt.jsx": "the one upgrade link",
  "AppShell.jsx": "the route itself",
  "components/Sidebar.jsx": "the menu's Plan and billing entry",
  "components/ChatPanel.jsx": "AI credits: the balance, Manage credits and Buy credits",
  "components/ReportComposer.jsx": "AI credits: Top up credits",
  "views/SettingsPage.jsx": "the plan card's Usage, limits and billing link",
};

function files(dir, exts, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules" && entry.name !== "content") files(p, exts, out); }
    else if (exts.some((e) => entry.name.endsWith(e)) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);
const CLASS_STRING = /className=\{?\s*(?:"([^"]*)"|`([^`]*)`|'([^']*)')/g;

export function offences(text, file) {
  const found = [];
  if (!UPGRADE_WORDS.has(file) && /Upgrade to Pro/.test(text)) found.push('says "Upgrade to Pro"');
  if (!(file in BILLING_LINKS) && /(?:to=\{?\s*["'`]\/billing\b|navigate\(\s*["'`]\/billing\b|href=["']\/billing\b)/.test(text)) {
    found.push("links to /billing");
  }
  for (const m of text.matchAll(CLASS_STRING)) {
    const tokens = (m[1] ?? m[2] ?? m[3] ?? "").split(/[\s${}?:"']+/).filter(Boolean);
    if (tokens.includes("upgrade-nudge")) found.push(`upgrade-nudge: ${m[0]}`);
    if (!PUBLIC.has(file) && tokens.some((t) => t === "cta" || t === "cta-solid" || t === "cta-ghost")) found.push(`cta: ${m[0]}`);
  }
  return found;
}

test("the guard sees each old form", () => {
  assert.ok(offences('<Link to="/billing">Upgrade to Pro</Link>', "views/X.jsx").length >= 2);
  assert.deepEqual(offences('<div className="card upgrade-nudge">', "views/X.jsx"), ['upgrade-nudge: className="card upgrade-nudge"']);
  assert.equal(offences('<Link className="cta cta-solid" to="/home">', "views/X.jsx").length, 1);
  assert.equal(offences('<Link className="cta cta-solid" to="/home">', "views/Landing.jsx").length, 0);
  assert.equal(offences('<button onClick={() => navigate("/billing")}>', "views/X.jsx").length, 1);
  assert.deepEqual(offences("<ProPrompt>Comparing designs is part of Pro.</ProPrompt>", "views/X.jsx"), []);
});

test("every allow-listed /billing link has its reason", () => {
  assert.deepEqual(Object.entries(BILLING_LINKS).filter(([, why]) => !why), []);
});

test("upgrade prompts only through ProPrompt; cta only on public pages", () => {
  const over = [];
  for (const f of files(SRC, [".jsx", ".js"])) {
    const name = rel(f);
    const got = offences(readFileSync(f, "utf8"), name);
    if (got.length) over.push(`${name}\n    ${got.join("\n    ")}`);
  }
  assert.deepEqual(over, [], "use ProPrompt or ProLink (components/ui/ProPrompt.jsx)");
});

test("no stylesheet brings back upgrade-nudge", () => {
  const over = files(SRC, [".css"]).filter((f) => /\.upgrade-nudge\b/.test(readFileSync(f, "utf8"))).map(rel);
  assert.deepEqual(over, []);
});
