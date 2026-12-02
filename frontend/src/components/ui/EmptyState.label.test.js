// EmptyState's region name. A block section is named by its heading, unless
// `label` names it: a panel that is an empty state in one case and results in
// another (PositionRisk, "This position's risk now") keeps one name for both,
// so a screen reader, and a test, finds it the same way whatever it says.
// EmptyState is bundled with esbuild (CSS dropped, ShowMe stubbed: it pulls in
// the whole section page) and rendered to markup with react-dom/server.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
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
        import EmptyState from "./EmptyState.jsx";
        export const render = (props) => renderToStaticMarkup(h(MemoryRouter, null, h(EmptyState, props)));
      `,
      resolveDir: HERE, loader: "jsx",
    },
    bundle: true, write: false, format: "esm", platform: "node", jsx: "automatic",
    loader: { ".css": "empty" }, logLevel: "silent",
    external: ["react", "react-dom", "react-dom/*", "react-router-dom"],
    plugins: [{
      name: "stub-section-page",
      setup(b) {
        b.onResolve({ filter: /SectionPage\.jsx$/ }, () => ({ path: "SectionPage", namespace: "stub" }));
        b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({ contents: "export const ShowMe = () => null;", loader: "js" }));
      },
    }],
  });
  // Written under node_modules/.cache so React resolves from the frontend's own packages.
  const cache = join(HERE, "../../../node_modules/.cache");
  mkdirSync(cache, { recursive: true });
  const dir = mkdtempSync(join(cache, "emptystate-"));
  const file = join(dir, "bundle.mjs");
  writeFileSync(file, out.outputFiles[0].text);
  try {
    return await import(file);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("a block section is named by its heading when no label is given", async () => {
  const { render } = await load();
  const html = render({ as: "section", title: "No risk to show yet" });
  const id = /<h3 id="([^"]+)"/.exec(html)?.[1];
  assert.ok(id, html);
  assert.match(html, new RegExp(`<section[^>]*aria-labelledby="${id}"`));
  assert.doesNotMatch(html, /aria-label=/);
});

test("`label` names the region, whatever the heading says", async () => {
  const { render } = await load();
  const html = render({ as: "section", title: "No risk to show yet: no model linked.", label: "This position's risk now" });
  assert.match(html, /<section[^>]*aria-label="This position&#x27;s risk now"/);
  assert.doesNotMatch(html, /aria-labelledby=/);
  assert.match(html, /<h3[^>]*>No risk to show yet: no model linked\.<\/h3>/);
});

test("PositionRisk names its region the same way in every state", () => {
  const src = readFileSync(new URL("../PositionRisk.jsx", import.meta.url), "utf8");
  assert.match(src, /<section className="pr" aria-label=\{label\}>/, "the scored state keeps its label");
  assert.match(src, /<EmptyState[^>]*\blabel=\{label\}/, "the unscored state passes its label to EmptyState");
});
