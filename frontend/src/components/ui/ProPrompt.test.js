// ProPrompt (docs/design-system/components/ProPrompt.md): an info Callout (never
// the warning colour) with the Pro mark first, the sentence, and one secondary
// "See what Pro adds" link to the Billing page. Rendered with react-dom/server.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const HERE = fileURLToPath(new URL(".", import.meta.url));

async function load() {
  const out = await build({
    stdin: {
      contents: `
        import { createElement as h } from "react";
        import { renderToStaticMarkup } from "react-dom/server";
        import { MemoryRouter } from "react-router-dom";
        import ProPrompt, { ProLink } from "./ProPrompt.jsx";
        const wrap = (el) => renderToStaticMarkup(h(MemoryRouter, null, el)).replace(/ data-discover="true"/g, "");
        export const prompt = (props, kids) => wrap(h(ProPrompt, props, kids));
        export const link = (props, kids) => wrap(h(ProLink, props, kids));
      `,
      resolveDir: HERE, loader: "jsx",
    },
    bundle: true, write: false, format: "esm", platform: "node", jsx: "automatic",
    loader: { ".css": "empty" }, logLevel: "silent",
    external: ["react", "react-dom", "react-dom/*", "react-router-dom"],
  });
  const cache = join(HERE, "../../../node_modules/.cache");
  mkdirSync(cache, { recursive: true });
  const dir = mkdtempSync(join(cache, "proprompt-"));
  const file = join(dir, "bundle.mjs");
  writeFileSync(file, out.outputFiles[0].text);
  try {
    return await import(file);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("an info callout with the Pro mark, the sentence and the secondary link", async () => {
  const { prompt } = await load();
  const html = prompt({}, "Comparing designs is part of Pro.");
  assert.match(html, /class="callout callout-info pro-prompt"/);
  assert.doesNotMatch(html, /warning/);
  assert.match(html, /role="status"/);
  assert.match(html, /<p><span class="pro-tag" title="Part of Pro">Pro<\/span>Comparing designs is part of Pro\.<\/p>/);
  assert.match(html, /<a class="pro-link-btn" data-new-tab="" href="\/billing">See what Pro adds<\/a>/);
});

test("a title goes first with the mark; other actions sit before the link; link={false} hides it", async () => {
  const { prompt } = await load();
  const html = prompt({ title: "Sampling is part of Pro.", actions: "QUICK", role: "alert" }, "The exact methods are free.");
  assert.match(html, /<p class="callout-title"><span class="pro-tag"[^>]*>Pro<\/span>Sampling is part of Pro\.<\/p><p>The exact methods are free\.<\/p>/);
  assert.match(html, /callout-actions[^"]*">QUICK<a class="pro-link-btn"/);
  assert.match(html, /role="alert"/);
  const none = prompt({ link: false, role: null }, "No billing here.");
  assert.doesNotMatch(none, /href=|callout-actions|role=/);
});

test("ProLink: a text link by default, or drawn as a button; its own words when given", async () => {
  const { link } = await load();
  assert.equal(link({}), '<a class="pro-link" data-new-tab="" href="/billing">See what Pro adds</a>');
  assert.equal(link({ look: "primary" }), '<a class="pro-link-btn primary" data-new-tab="" href="/billing">See what Pro adds</a>');
  assert.equal(link({}, "Pro runs the full simulation"), '<a class="pro-link" data-new-tab="" href="/billing">Pro runs the full simulation</a>');
});

test("mark={false}: a note about something that still works has no Pro mark, and keeps the link", async () => {
  const { prompt } = await load();
  const html = prompt({ mark: false, role: null }, "You can save this one.");
  assert.match(html, /<p>You can save this one\.<\/p>/);
  assert.doesNotMatch(html, /pro-tag/);
  assert.match(html, /See what Pro adds/);
});
