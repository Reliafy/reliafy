// The design system's phone rules, measured on the main pages at 400 px (docs/design-system
// README, "Phone width" and the touch rule): every visible control is at least 40 px tall
// (control-lg), and nothing sticks out past the screen's right edge unless it's inside a
// scroller (a table scrolls inside its card; the page never scrolls sideways).
//
// The widths between a phone and a desktop (768 and 1024 px: the menu folded, the page 632
// and 888 px wide) get the same overflow check, as the desktop layout starts there with less
// room than it has at 1280 (design-system README, Layout).
//
// Controls below 40 px that were there when the check came in are allowed by their
// signature (tag, role, classes) in phonewidth.allow.json, per page. A new one fails; the
// list may only shrink (take a signature out when it's fixed: the test notes allowed ones it
// no longer sees; PHONE_WIDTH_WRITE=1 rewrites the list from what it sees, only after fixing
// some). Overflow has no allowance.
import { readFileSync } from "node:fs";
import { test, expect, open } from "./health.js";
import { mainPages } from "./mainPages.js";

const ALLOW = JSON.parse(readFileSync(new URL("./phonewidth.allow.json", import.meta.url), "utf8")).pages;
const MIN = 40;
const ALLOW_NOTE = "Controls under 40px tall at 400px wide, per page, when the check came in (December 2026). It may only shrink: fix one and take it out.";

// In the page: the small controls' signatures, and what overflows outside a scroller.
function measure(min) {
  const vw = document.documentElement.clientWidth;
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && r.right > 0 && r.left < vw;
  };
  const sig = (el) => {
    const cls = (typeof el.className === "string" ? el.className : "").trim().split(/\s+/).filter(Boolean).sort().join(".");
    const role = el.getAttribute("role");
    return `${el.tagName.toLowerCase()}${role ? `[${role}]` : ""}${cls ? `.${cls}` : ""}`;
  };
  const small = {};
  const controls = "button, a.btn, [role=tab], [role=combobox], select, input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=file]):not([type=range]), textarea";
  for (const el of document.querySelectorAll(controls)) {
    if (!shown(el) || el.closest("[aria-hidden=true], .js-plotly-plot, .react-flow__renderer")) continue;
    const h = el.getBoundingClientRect().height;
    if (h < min - 0.5) small[sig(el)] = Math.min(small[sig(el)] ?? 99, Math.round(h));
  }
  const over = [];
  for (const el of document.querySelectorAll("main *")) {
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.right > vw + 2 && r.left < vw)) continue;
    if (getComputedStyle(el).visibility === "hidden" || el.closest("[aria-hidden=true]")) continue;
    let p = el.parentElement;
    let inside = false;
    while (p && p !== document.body) {
      if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(p).overflowX)) { inside = true; break; }
      p = p.parentElement;
    }
    if (!inside) over.push(`${sig(el)} right=${Math.round(r.right)}`);
  }
  return { small, over: over.slice(0, 10), sideways: document.documentElement.scrollWidth - vw };
}

test.use({ viewport: { width: 400, height: 800 } });

test("phone width: controls at least 40px, nothing overflows outside a scroller", async ({ page, request }) => {
  test.setTimeout(600_000);
  const pages = await mainPages(request);
  const added = [];
  const overflow = [];
  const fixed = [];
  const seen = {};
  for (const [name, url] of Object.entries(pages)) {
    await open(page, url);
    await page.waitForTimeout(400);
    const m = await page.evaluate(measure, MIN);
    seen[name] = m.small;
    const allowed = new Set(ALLOW[name] || []);
    for (const [s, h] of Object.entries(m.small)) if (!allowed.has(s)) added.push(`${name} (${url}): ${s} is ${h}px`);
    for (const s of allowed) if (!(s in m.small)) fixed.push(`${name}: ${s}`);
    if (m.sideways > 0 || m.over.length) overflow.push(`${name} (${url}): the page scrolls ${m.sideways}px sideways; ${m.over.join(", ")}`);
  }
  if (process.env.PHONE_WIDTH_WRITE) {
    const { writeFileSync } = await import("node:fs");
    const out = Object.fromEntries(Object.entries(seen).map(([k, v]) => [k, Object.keys(v).sort()]).filter(([, v]) => v.length));
    writeFileSync(new URL("./phonewidth.allow.json", import.meta.url), JSON.stringify({ note: ALLOW_NOTE, pages: out }, null, 1) + "\n");
  }
  if (fixed.length) test.info().annotations.push({ type: "fixed", description: `Allowed but no longer seen (take them out of phonewidth.allow.json): ${fixed.join("; ")}` });
  expect(overflow, "nothing sticks out past the screen at 400px outside a scroller").toEqual([]);
  expect(added, "a control on a phone is at least 40px tall (control-lg): docs/design-system/README.md, touch rule").toEqual([]);
});

// Tablet and small-laptop widths: nothing sticks out past the window outside a scroller.
for (const width of [768, 1024]) {
  test(`${width}px wide: nothing overflows outside a scroller`, async ({ page, request }) => {
    test.setTimeout(600_000);
    await page.setViewportSize({ width, height: 900 });
    const pages = await mainPages(request);
    // The Explorer's widest headings (its forecast links, the RCM roll-up) ran off the edge here.
    if (pages.explorer) {
      pages.explorerRcm = `${pages.explorer}&tab=rcm`;
      pages.explorerOperations = `${pages.explorer}&tab=operations`;
    }
    const overflow = [];
    for (const [name, url] of Object.entries(pages)) {
      await open(page, url);
      await page.waitForTimeout(400);
      const m = await page.evaluate(measure, MIN);
      if (m.sideways > 0 || m.over.length) overflow.push(`${name} (${url}): the page scrolls ${m.sideways}px sideways; ${m.over.join(", ")}`);
    }
    expect(overflow, `nothing sticks out past the window at ${width}px outside a scroller`).toEqual([]);
  });
}
