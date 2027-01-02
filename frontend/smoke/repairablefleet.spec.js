// A failure log of several systems fitted once: each system's own end of record and its own rate, two spellings of
// one serial read as one, the systems that never failed counted in, and a life fit's rows against the hours run in
// the one period they cover. At 1440 and 400 px, nothing scrolls sideways.
import { test, expect, open, postOk } from "./health.js";

const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const upload = (request, name, content, reading) => postOk(request, "/api/datasets/paste", { name: `${name} ${Date.now()}`, content, reading });
const pickHpp = async (page) => {
  await page.getByRole("combobox", { name: "Model", exact: true }).click();
  await page.getByRole("option", { name: "Homogeneous Poisson (HPP)" }).click();
};
const fit = async (page) => {
  await page.getByRole("button", { name: /^Fit / }).click();
  await expect(page.getByRole("textbox", { name: "Model name" })).toBeVisible({ timeout: 60_000 });
};

for (const width of [1440, 400]) {
  test(`several systems in one fit (${width} px)`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: 900 });
    const parts = await upload(request, `Removals ${width}`, "part,fleet_hours\npump,1000\npump,2500\npump,4100\nradar,300\nradar,700",
      { x: "fleet_hours", i: "part", all_failed: true, unit: "hours" });
    await open(page, `/models/recurrent/new?dataset=${parts.id}`);
    await page.getByRole("radio", { name: "Each its own" }).click();
    await page.getByLabel("When pump's record ended").fill("6000");
    await expect(page.getByText("Still empty: radar.")).toBeVisible();
    await page.getByLabel("When radar's record ended").fill("3000");
    await pickHpp(page);
    await fit(page);
    // Parts are different things: the page opens on each one's rate, called what the file calls them.
    await expect(page.getByText("failure rate by part 0.5 to 0.667 per 1,000 hours")).toBeVisible();
    await expect(page.getByRole("radio", { name: "Rate of each part" })).toHaveAttribute("aria-checked", "true");
    await expect(page.locator(".rec-rates-plot .js-plotly-plot")).toBeVisible();
    await expect(page.getByText("Each part by itself")).toBeVisible();
    const rates = page.locator(".rec-rates table");
    // 3 failures in 6,000 hours and 2 in 3,000, each with its own exact interval. On a phone the range is under its
    // rate and the hours under the name, so the trend test is on the screen too.
    const row = (name, rate, range, n, hours, halves) => new RegExp(width > 720 ? `^${name} ${rate} ${range} ${n} ${hours} ${halves} p = `
      : `^${name} ?over ${hours} ${rate} ?${range} ${n} ?${halves} 0?\\.\\d+$`);
    await expect(rates.getByRole("row", { name: row("pump", "0\\.5", "0\\.136–1\\.29", 3, "6,000", "2 / 1") })).toBeVisible();
    await expect(rates.getByRole("row", { name: row("radar", "0\\.667", "0\\.118–2\\.1", 2, "3,000", "2 / 0") })).toBeVisible();
    await page.getByRole("radio", { name: "All failures" }).click();
    await expect(page.locator(".rec-rates-plot")).toHaveCount(0);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    const serials = await upload(request, `Pumps ${width}`, "serial,fleet_hours\nSN 00412,900\n0407,2100\n412,3300\n419,4000\nSN 00412,5200",
      { x: "fleet_hours", i: "serial", all_failed: true, unit: "hours" });
    await open(page, `/models/recurrent/new?dataset=${serials.id}`);
    await page.getByRole("spinbutton", { name: "When the record ended", exact: true }).fill("6000");
    await pickHpp(page);
    await fit(page);
    await page.getByRole("button", { name: "Read them as one system" }).click();
    await expect(page.getByText("Read as one system: “SN 00412” and “412”.")).toBeVisible({ timeout: 60_000 });
    await page.getByRole("tab", { name: "Diagnostics" }).click();
    await expect(page.getByText("SN 00412, 3 failures where the model expects 1.7")).toBeVisible();
    await expect(page.getByText("It counts only the 3 systems that failed.")).toBeVisible();
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await page.getByLabel("Systems with no failures").fill("17");
    await fit(page);
    await page.getByRole("tab", { name: "Diagnostics" }).click();
    await expect(page.getByText("SN 00412, 3 failures where the model expects 0.25")).toBeVisible();
    await expect(page.getByText("3 systems with a row in the data and 17 more with no failures.")).toBeVisible();
    await page.getByRole("button", { name: "Save model" }).click();
    await page.waitForURL(/\/models\/recurrent\/[0-9a-f]{16,}/);

    // "Fit another model" starts from what the model was fitted with.
    await page.getByRole("button", { name: "More actions" }).first().click();
    await page.locator(".ovm-item", { hasText: "Fit another model" }).click();
    await expect(page.getByLabel("Systems with no failures")).toHaveValue("17");
    await expect(page.getByRole("checkbox", { name: /Read ids typed two ways as one system/ })).toBeChecked();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
  });

  test(`a life fit's rows against the hours run in their period (${width} px)`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: 900 });
    const ds = await upload(request, `Lives ${width}`, "hours,status\n6000,failed\n4500,failed\n5200,running\n3900,running\n7100,running",
      { x: "hours", c: "status", c_map: { failed: 0, running: 1 }, unit: "hours" });
    await open(page, `/models/new?dataset=${ds.id}`);
    await expect(page.locator(".ds-summary")).toContainText("26,700 hours in all");
    // Three of the five are still running: the question stands open, and the fit says while it's unanswered.
    const asked = page.getByRole("radiogroup", { name: /^Do the rows cover one period only/ });
    await expect(asked).toBeVisible();
    await page.getByRole("button", { name: "Fit Weibull" }).click();
    await expect(page.getByText("Not answered: do the rows cover one period only?")).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "Answer it" }).click();
    await asked.getByRole("radio", { name: "Yes, one period" }).click();
    await page.getByLabel("Run in the period, all units together").fill("9000");
    await expect(page.getByText("The rows add up to 26,700 hours; 9,000 hours were run in the period.")).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.getByRole("button", { name: "Change the reading" }).click();
    await expect(page.getByRole("region", { name: "Change how the columns are read" })).toBeVisible();
  });
}
