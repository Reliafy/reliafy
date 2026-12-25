// Reason, Button's `reason` and ColumnTip (docs/design-system/components/Reason.md,
// ColumnTip.md): words that matter are on the page, not only in a hover title.
// Rendered with react-dom/server.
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
        import Button from "./Button.jsx";
        import Reason from "./Reason.jsx";
        import ColumnTip from "./ColumnTip.jsx";
        export const button = (props) => renderToStaticMarkup(h(Button, props, "Fit"));
        export const reason = (props, kids) => renderToStaticMarkup(h(Reason, props, kids));
        export const tip = (props, kids) => renderToStaticMarkup(h("th", null, "Parameters", h(ColumnTip, props, kids)));
      `,
      resolveDir: HERE, loader: "jsx",
    },
    bundle: true, write: false, format: "esm", platform: "node", jsx: "automatic",
    loader: { ".css": "empty" }, logLevel: "silent",
    external: ["react", "react-dom", "react-dom/*"],
  });
  const cache = join(HERE, "../../../node_modules/.cache");
  mkdirSync(cache, { recursive: true });
  const dir = mkdtempSync(join(cache, "reason-"));
  const file = join(dir, "bundle.mjs");
  writeFileSync(file, out.outputFiles[0].text);
  try {
    return await import(file);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("a greyed Button with a reason says it beside it, tied by aria-describedby, with no title", async () => {
  const { button } = await load();
  const html = button({ disabled: true, reason: "Pick a dataset first" });
  const id = html.match(/aria-describedby="([^"]+)"/)?.[1];
  assert.ok(id, html);
  assert.match(html, new RegExp(`<span id="${id}" class="text-muted sm reason">Pick a dataset first</span>`));
  assert.doesNotMatch(html, /title=/);
});

test("an enabled Button never shows its reason", async () => {
  const { button } = await load();
  const html = button({ reason: "Pick a dataset first" });
  assert.doesNotMatch(html, /Pick a dataset first|aria-describedby/);
});

test("Reason renders nothing for an empty reason, and a block line with `under`", async () => {
  const { reason } = await load();
  assert.equal(reason({}, null), "");
  assert.equal(reason({}, ""), "");
  assert.equal(reason({ under: true }, "Save first"), '<span class="text-muted sm reason reason-under">Save first</span>');
});

test("ColumnTip is the Tip's '?' after the heading's words, closed until pressed", async () => {
  const { tip } = await load();
  const html = tip({ about: "Parameters" }, "Number of parameters fitted");
  assert.match(html, /<button type="button" class="ghost sm tip-btn" aria-expanded="false"[^>]*aria-label="About parameters"[^>]*>\?<\/button>/);
  assert.doesNotMatch(html, /col-tip-text/);
  assert.equal(tip({ about: "Parameters" }, null), "<th>Parameters</th>");
});
