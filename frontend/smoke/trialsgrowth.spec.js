// Success or failure trials typed a block a row: pasted from a spreadsheet, fitted, and read block by block with
// the next ones, beside the other growth models on the same blocks. At 1440 and 400 px, nothing scrolls sideways.
import { test, expect, open, expectHealthy } from "./health.js";

const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const PASTED = ["Configuration\tTrials\tSuccesses", ...[12, 15, 16, 18, 18].map((ok, i) => `Configuration ${i + 1}\t20\t${ok}`)].join("\n");

for (const width of [1440, 400]) {
  test(`trials pasted a block a row, fitted and saved (${width} px)`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, "/models/recurrent/new");
    await page.getByRole("radio", { name: /Success or failure trials/ }).click();
    await page.getByLabel("Block 1 name").focus();
    await page.evaluate((text) => {
      const dt = new DataTransfer();
      dt.setData("text", text);
      document.activeElement.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    }, PASTED);
    // The header said successes: each row's reliability is that share of its trials.
    await expect(page.getByRole("radio", { name: "Successes" })).toBeChecked();
    await expect(page.getByLabel("Configuration 5: reliability")).toHaveText("90.0%");
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    await page.getByRole("button", { name: "Fit the growth model" }).click();
    const name = `Igniter growth ${width} ${Date.now()}`;
    await page.getByLabel("Model name").fill(name, { timeout: 60_000 });
    await page.getByRole("button", { name: "Save model" }).click();
    await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible({ timeout: 60_000 });

    await expect(page.getByRole("tab", { name: "Reliability by block" })).toHaveAttribute("aria-selected", "true");
    const blocks = page.locator(".rec-trials-blocks");
    await expect(blocks.getByRole("row", { name: /^Configuration 5 2 of 20 90\.0% 87\.5% 80\.9%–93\.9%$/ })).toBeVisible();
    await expect(blocks.getByRole("row", { name: /^Configuration 8 — — 90\.0% 83\.6%–95\.5%$/ })).toBeVisible();
    const models = page.locator(".rec-trials-models");
    await expect(models.getByRole("row", { name: /^Goel-Okumoto 20\.1 / })).toContainText("97.3%");
    await expect(models.getByRole("row", { name: /this model/ })).toContainText("Crow-AMSAA");
    // The chart has room beside the tables, and the other view is a click away.
    const plot = await page.locator(".rec-growth-plot .js-plotly-plot").boundingBox();
    expect(plot.height).toBeGreaterThan(180);
    await page.getByRole("radio", { name: "Failures so far" }).click();
    await expect(page.locator(".rec-growth-plot")).toContainText("Failures so far (per system)");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { chart: true });
  });
}
