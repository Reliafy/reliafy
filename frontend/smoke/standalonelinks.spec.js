// Stand-alone links stay quiet (docs/design-system/components/Link.md): a link that sits on its
// own rather than in a sentence ("See all →", "Change", a record's name in a list of them, a
// card's "Start →") has no underline until hover or focus. It is `link quiet`, or quiet by its
// context (a table cell, a nav, a menu, a tab list, a tree, a Panel's fact rows, a section's or a
// Panel's head). This counts, on the main pages at 1280 px, the links that stand alone (their
// parent holds no more than a few characters of its own text) and are drawn underlined.
//
// The count may only fall: links.allow.json holds what's allowed per page (none since December
// 2026), and linkGuard.test.js checks that file's total never rises above its baseline.
import { readFileSync } from "node:fs";
import { test, expect, open } from "./health.js";
import { mainPages } from "./mainPages.js";

const ALLOW = JSON.parse(readFileSync(new URL("./links.allow.json", import.meta.url), "utf8")).pages;

// In the page: the underlined stand-alone links, as "a.class "text"".
export function standaloneUnderlined() {
  const out = [];
  const shown = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  for (const el of document.querySelectorAll("main a, main button.link")) {
    if (!shown(el)) continue;
    // Tables, navs, menus, tab lists, trees and charts are quiet by context and not counted;
    // a button-like link (`btn`, an outlined or ghost button) and the help link have their own look.
    if (el.closest("nav, [role=tablist], [role=menu], .breadcrumbs, .crumbs, table, [role=tree], [role=treegrid], [role=grid], .js-plotly-plot")) continue;
    if (el.matches(".btn, .secondary, .ghost, .help-link")) continue;
    const own = [...el.parentElement.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join("");
    if (own.length > 8) continue; // in a sentence: underlined is right
    if (!/underline/.test(getComputedStyle(el).textDecorationLine)) continue;
    out.push(`${el.tagName.toLowerCase()}.${String(el.className).trim().split(/\s+/).join(".")} "${el.innerText.trim().slice(0, 40)}"`);
  }
  return out;
}

test("stand-alone links are quiet: no underline until hover (links.allow.json may only shrink)", async ({ page, request }) => {
  test.setTimeout(600_000);
  const pages = {
    ...(await mainPages(request)),
    dueSoon: "/maintenance/work-orders?tab=due", compare: "/strategy/compare", testPlanning: "/strategy/test-planning",
    faultTrees: "/systems/fault-trees", dataModel: "/data-model",
  };
  const over = [];
  const fixed = [];
  for (const [name, url] of Object.entries(pages)) {
    await open(page, url);
    await page.waitForTimeout(400);
    const found = await page.evaluate(standaloneUnderlined);
    const allowed = ALLOW[name] || 0;
    if (found.length > allowed) over.push(`${name} (${url}): ${found.length} (allowed ${allowed}): ${found.join(", ")}`);
    else if (found.length < allowed) fixed.push(`${name}: ${found.length} (allowed ${allowed})`);
  }
  if (fixed.length) test.info().annotations.push({ type: "fixed", description: `Fewer than allowed: lower links.allow.json: ${fixed.join("; ")}` });
  expect(over, "a link standing alone is `link quiet` (docs/design-system/components/Link.md)").toEqual([]);
});

// Home's "Show all 7" and "Show fewer" are there only when more needs attention than fits, which
// depends on what else the workspace holds: here it always does.
test("Home's Show all and Show fewer are quiet links", async ({ page }) => {
  await page.route("**/api/home/summary", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.sections.open_reports = Array.from({ length: 7 }, (_, i) => ({
      id: `r${i}`, name: `Pump report ${i + 1}`, path: `/reports/failures/r${i}`, position: "Pump", status: "reported",
      actions: 0, overdue: 0, next_due: null, mine: false,
    }));
    await route.fulfill({ response: res, json: body });
  });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/home");
  const list = page.locator("[data-card='home-attention']");
  await list.getByRole("button", { name: /^Show all \d+$/ }).click();
  await page.mouse.move(0, 0);
  const fewer = list.getByRole("button", { name: "Show fewer" });
  await expect(fewer).toBeVisible();
  await expect(fewer).toHaveCSS("text-decoration-line", "none");
  await fewer.click();
  await page.mouse.move(0, 0);
  const all = list.getByRole("button", { name: /^Show all \d+$/ });
  await expect(all).toHaveCSS("text-decoration-line", "none");
});
