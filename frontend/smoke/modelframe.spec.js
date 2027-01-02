// The model pages fit the screen (the model frame, components/model/): for
// every kind of model in MODEL_KINDS (smoke/modelKinds.js) and every tab its
// page shows, at 1440×900 the page doesn't scroll (charts size to the tab,
// long tables scroll inside their card), and at 400 px wide nothing scrolls
// sideways (a phone scrolls down as usual).
//
// To check a new kind of model page: add a row to MODEL_KINDS (and, if no
// sample has one, its fit to seedModelKinds()). Nothing here changes.
import { test, expect, open, expectHealthy } from "./health.js";
import { MODEL_KINDS, kindUrl } from "./modelKinds.js";

const SIZES = [
  { name: "desktop", viewport: { width: 1440, height: 900 }, vertical: true },
  { name: "phone", viewport: { width: 400, height: 860 }, vertical: false },
];

const overflow = (page) => page.evaluate(() => {
  const el = document.scrollingElement;
  return { down: el.scrollHeight - innerHeight, side: el.scrollWidth - innerWidth };
});

for (const kind of MODEL_KINDS) {
  for (const size of SIZES) {
    test(`model page fits: ${kind.slug} at ${size.name}`, async ({ page, request, problems }) => {
      await page.setViewportSize(size.viewport);
      const url = await kindUrl(request, kind);
      await open(page, url);
      const tabs = page.locator("main [role=tablist][aria-label='Model views'] [role=tab]");
      await expect(tabs).toHaveText(kind.tabs);
      const names = kind.tabs.length ? kind.tabs : [null];
      for (const [i, name] of names.entries()) {
        await test.step(name || "(one view)", async () => {
          if (name) {
            await tabs.nth(i).click();
            await expect(tabs.nth(i)).toHaveAttribute("aria-selected", "true");
            // The open tab is in the address (the first one has none).
            if (i > 0) await expect(page).toHaveURL(/[?&]tab=/);
          }
          await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
          await page.waitForTimeout(400);
          const { down, side } = await overflow(page);
          expect(side, `${kind.slug} · ${name}: scrolls sideways by ${side}px at ${size.name}`).toBeLessThanOrEqual(0);
          if (size.vertical) {
            expect(down, `${kind.slug} · ${name}: the page scrolls by ${down}px at 1440×900`).toBeLessThanOrEqual(0);
          }
        });
      }
      await expectHealthy(page, problems, { label: `${kind.slug} at ${size.name}` });
    });
  }
}

// Old tab ids in links open the tab that holds that content now, and the
// arrow keys move between the tabs (the ARIA tab pattern).
test("model tabs: old links and the keyboard", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/models/m/sample-model-seal-weibull-ph?tab=check");
  const selected = page.locator("main [role=tab][aria-selected=true]");
  await expect(selected).toHaveText("Diagnostics");
  await open(page, "/models/m/sample-model-seal-weibull-ph?tab=coef");
  await expect(selected).toHaveText("Effects");
  await selected.focus();
  await page.keyboard.press("ArrowRight");
  await expect(selected).toHaveText("Calculator");
  await expect(selected).toBeFocused();
  await page.keyboard.press("End");
  await expect(selected).toHaveText("Data");
  await page.keyboard.press("Home");
  await expect(selected).toHaveText("Effects");
  await expect(page.getByRole("tabpanel")).toBeVisible();
  await expectHealthy(page, problems, { label: "model tabs", chart: true });
});

// A chart is read without a mouse: one stop for Tab, the arrow keys go from point to point, and its
// numbers open as a table. The probability plot marks the units still running, which have no plotting
// position, so nobody takes its points for the whole sample.
test("a chart's points by keyboard, and its numbers as a table", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/models/m/sample-model-pumps-weibull");
  const chart = page.getByLabel(/probability plot: .*Still running \(7\)/);
  await expect(chart).toBeVisible({ timeout: 30_000 });
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  const said = page.locator(".plot-frame [aria-live]").first();
  await expect(said).toHaveText(/^Data \(Nelson-Aalen\)\. 4 months · 3\.92% failed$/i);
  await page.keyboard.press("ArrowDown");
  await expect(said).toHaveText(/36 months · 7 still running$/i);
  await page.keyboard.press("Escape");
  await expect(said).toHaveText("");
  // The buttons at the chart's corner come next.
  await page.keyboard.press("Tab");
  const table = page.getByRole("button", { name: /probability plot as a table$/ });
  await table.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("columnheader")).toHaveText(["Time (Months)", "Data (Nelson-Aalen)fraction failed", "Time (Months)", "Still runningunits"]);
  await expect(dialog.locator("tbody tr").first()).toHaveText(/^4\s*3\.921%$/);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(table).toBeFocused();
  await expectHealthy(page, problems, { label: "a chart by keyboard" });
});

// Printed from its own page: the page alone, with the chart at the paper's width above what goes with it
// (it was drawn over the parameters), and back on the screen as it was.
test("a model's own page prints its chart above its parameters, without the menu", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/models/m/sample-model-bearings-weibull");
  const chart = page.locator(".mf-l1 .js-plotly-plot").first();
  await expect(chart.locator(".main-svg").first()).toBeVisible();
  const wide = (await chart.boundingBox()).width;
  await page.emulateMedia({ media: "print" });
  await expect(page.locator("html.print-layout")).toHaveCount(1);
  await expect.poll(async () => {
    const svg = await chart.locator(".main-svg").first().boundingBox();
    const side = await page.locator(".mf-l1 .mf-side").first().boundingBox();
    const frame = await page.locator(".model-frame").boundingBox();
    return { over: svg.y + svg.height > side.y + 1, wide: svg.width > frame.width * 0.8, inside: svg.x + svg.width <= frame.x + frame.width + 1 };
  }).toEqual({ over: false, wide: true, inside: true });
  for (const gone of [".sidebar", ".navbar", ".model-frame .head-actions", ".model-frame .mf-tabs"]) await expect(page.locator(gone).first()).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  await expect(page.locator("html.print-layout")).toHaveCount(0);
  await expect.poll(async () => Math.abs((await chart.boundingBox()).width - wide)).toBeLessThanOrEqual(2);
  await expectHealthy(page, problems, { label: "a model printed" });
});
