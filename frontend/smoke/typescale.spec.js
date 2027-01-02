// The type scale as the main pages (and the API docs) render it (docs/design-system/README.md, Type): of the
// characters on screen, the share drawn at a scale pair (a size from tokens.json's fontSize with
// its own line height, fs-N/lh-N) may only rise. Measured at 1280 px and at 400: a phone's rows
// and lists have rules of their own, which the desktop never draws. The floor for each width is
// in typescale.floor.json; raise it when a change lifts the share (the test notes the new
// figure), never lower it. What's off the scale is listed in the failure, biggest first.
import { readFileSync } from "node:fs";
import { test, expect, open } from "./health.js";
import { mainPages } from "./mainPages.js";

// The API docs pages too, at 1280 px only: they're long reference text, a good half of all the
// characters, and at 400 px they'd hide a slip in the lists that the width is measured for.
const API_DOCS = ["", "/authentication", "/cli", "/examples", "/files", "/mcp", "/python", "/tools", "/v1-routes"];

const FLOORS = JSON.parse(readFileSync(new URL("./typescale.floor.json", import.meta.url), "utf8")).floors;
const TOKENS = JSON.parse(readFileSync(new URL("../../docs/design-system/tokens.json", import.meta.url), "utf8"));
// "14px/20px" for every fs-N with its lh-N.
const SCALE = TOKENS.fontSize.tokens.map((fs) => `${fs.value}/${TOKENS.lineHeight.tokens.find((lh) => lh.name === `lh-${fs.name.slice(3)}`).value}`);

// In the page: characters per size/line pair, and an example of each.
function count() {
  const out = {};
  const ex = {};
  const walker = document.createTreeWalker(document.querySelector("main") || document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    const t = n.textContent.trim();
    const el = n.parentElement;
    if (!t || !el || el.closest("svg, script, style, .sr-only, [aria-hidden=true]")) continue;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    if (!r.width || !r.height || s.visibility === "hidden") continue;
    const k = `${s.fontSize}/${s.lineHeight}`;
    out[k] = (out[k] || 0) + t.length;
    ex[k] ||= `${el.tagName.toLowerCase()}.${(typeof el.className === "string" ? el.className : "").trim().split(/\s+/).slice(0, 3).join(".")} "${t.slice(0, 30)}"`;
  }
  return { out, ex };
}

for (const width of [1280, 400]) test(`type scale at ${width} px: the share of text on a scale pair may only rise`, async ({ page, request }) => {
  test.setTimeout(600_000);
  await page.setViewportSize({ width, height: 900 });
  const floor = FLOORS[width];
  const pages = await mainPages(request);
  if (width > 400) for (const p of API_DOCS) pages[`apiDocs${p.replace("/", "-")}`] = `/api-docs${p}`;
  const scale = new Set(SCALE);
  let total = 0;
  let on = 0;
  const off = {};
  for (const [name, url] of Object.entries(pages)) {
    await open(page, url);
    await page.waitForTimeout(400);
    const { out, ex } = await page.evaluate(count);
    for (const [k, n] of Object.entries(out)) {
      total += n;
      if (scale.has(k)) on += n;
      else off[`${k} ${name}: ${ex[k]}`] = n;
    }
  }
  const share = Math.floor((1000 * on) / total) / 10;
  test.info().annotations.push({ type: "type scale", description: `${share}% of ${total} characters on a scale pair (floor ${floor}%)` });
  const worst = Object.entries(off).sort((a, b) => b[1] - a[1]).slice(0, 15).map(([k, n]) => `${n} ${k}`);
  expect(share, `text on the type scale fell below ${floor}%; off the scale, biggest first:\n${worst.join("\n")}`).toBeGreaterThanOrEqual(floor);
});
