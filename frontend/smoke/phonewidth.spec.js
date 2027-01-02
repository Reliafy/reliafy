// The design system's phone rules, measured on the main pages at 400 px (docs/design-system
// README, "Phone width" and the touch rule): every visible control is at least 40 px tall
// (control-lg), and nothing sticks out past the screen's right edge unless it's inside a
// scroller (a table scrolls inside its card; the page never scrolls sideways).
//
// A table wider than its box says so. A list of records turns into rows a phone reads whole
// (`list-rows`); a table of figures scrolls in a ScrollCue, whose edge fades where there's more.
// One that scrolls in a plain box looks finished at the screen's edge, and its other columns are
// never found (docs/design-system/components/ScrollCue.md).
//
// The widths between a phone and a desktop (768 and 1024 px: the menu folded, the page 632
// and 888 px wide) get the same overflow check, as the desktop layout starts there with less
// room than it has at 1280 (design-system README, Layout).
//
// A swipe scrolls the page wherever it starts: nothing on a phone's page keeps the finger. A box that
// contains its scrolling (overscroll-behavior) but has nothing to scroll stopped the page moving under
// it, and a chart zoomed instead (Plot.jsx).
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
    // A box with its unit or button (InputGroup) is one control: the frame's height, borders and all.
    const h = (el.closest(".ctl-group") || el).getBoundingClientRect().height;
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
  // Boxes that hold a swipe with nothing of their own to scroll (a pane over the page may: it's fixed).
  const holds = [];
  for (const el of document.querySelectorAll("main *")) {
    const s = getComputedStyle(el);
    if (s.overscrollBehaviorY === "auto" || !/(auto|scroll)/.test(s.overflowY) || !shown(el)) continue;
    if (el.scrollHeight > el.clientHeight + 1 || el.clientHeight < 100) continue;
    let p = el;
    while (p && getComputedStyle(p).position !== "fixed") p = p.parentElement;
    if (!p) holds.push(`${sig(el)} ${el.clientHeight}px high`);
  }
  // Tables cut off at their box's edge with nothing to show there's more.
  const cut = [];
  for (const el of document.querySelectorAll("main *")) {
    if (el.scrollWidth <= el.clientWidth + 2 || !shown(el) || !el.querySelector("table")) continue;
    if (!/(auto|scroll|hidden|clip)/.test(getComputedStyle(el).overflowX) || el.closest("[aria-hidden=true]")) continue;
    if (!el.classList.contains("scroll-cue-body")) cut.push(`${sig(el)} hides ${el.scrollWidth - el.clientWidth}px`);
  }
  return { small, over: over.slice(0, 10), sideways: document.documentElement.scrollWidth - vw, holds, cut };
}

test.use({ viewport: { width: 400, height: 800 } });

test("phone width: controls at least 40px, nothing overflows outside a scroller, no table cut off unannounced", async ({ page, request }) => {
  test.setTimeout(600_000);
  const pages = await mainPages(request);
  const added = [];
  const overflow = [];
  const held = [];
  const cut = [];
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
    if (m.holds.length) held.push(`${name} (${url}): ${m.holds.join(", ")}`);
    if (m.cut.length) cut.push(`${name} (${url}): ${m.cut.join(", ")}`);
  }
  if (process.env.PHONE_WIDTH_WRITE) {
    const { writeFileSync } = await import("node:fs");
    const out = Object.fromEntries(Object.entries(seen).map(([k, v]) => [k, Object.keys(v).sort()]).filter(([, v]) => v.length));
    writeFileSync(new URL("./phonewidth.allow.json", import.meta.url), JSON.stringify({ note: ALLOW_NOTE, pages: out }, null, 1) + "\n");
  }
  if (fixed.length) test.info().annotations.push({ type: "fixed", description: `Allowed but no longer seen (take them out of phonewidth.allow.json): ${fixed.join("; ")}` });
  expect(overflow, "nothing sticks out past the screen at 400px outside a scroller").toEqual([]);
  expect(added, "a control on a phone is at least 40px tall (control-lg): docs/design-system/README.md, touch rule").toEqual([]);
  expect(cut, "a table wider than a phone is a `list-rows` list, or scrolls in a ScrollCue: docs/design-system/components/ScrollCue.md").toEqual([]);
  expect(held, "a swipe that starts on a box with nothing to scroll scrolls the page").toEqual([]);
});

test.describe("by touch", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("a swipe that starts on a chart scrolls the page, and a tap reads a point", async ({ page }) => {
    await open(page, "/models/m/sample-model-bearings-weibull?tab=calculator");
    const chart = page.locator(".plot-frame .nsewdrag").first();
    await expect(chart).toBeVisible();
    await chart.scrollIntoViewIfNeeded();
    const at = () => page.evaluate(() => window.scrollY);
    const box = await chart.boundingBox();
    const [x, y] = [box.x + box.width * 0.6, box.y + box.height * 0.6];
    const before = await at();
    // Up or down, whichever way the page has room to go.
    const room = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight - window.scrollY);
    const way = room > 150 ? -1 : 1;
    const touch = await page.context().newCDPSession(page);
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    for (let i = 1; i <= 12; i += 1) {
      await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x - 2 * i, y: y + way * 10 * i }] });
      await page.waitForTimeout(20);
    }
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await expect.poll(async () => Math.abs((await at()) - before)).toBeGreaterThan(60);
    await expect(page.locator(".plot-reset"), "the swipe zoomed the chart").toHaveCount(0);

    // A tap on the curve shows its figures, as pointing at it with a mouse does.
    const line = await chart.boundingBox();
    const label = page.locator(".hoverlayer .hovertext");
    await page.mouse.move(line.x + 5, line.y + 5);
    for (let f = 0.1; f < 0.95 && !(await label.count()); f += 0.04) {
      await page.touchscreen.tap(line.x + line.width * 0.4, line.y + line.height * f);
      await page.waitForTimeout(120);
    }
    await expect(label.first()).toBeVisible();
  });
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
