// A guaranteed availability (a contract month): set from the Calculator's answer, then counted by
// the simulation. One truck failing every 120 h and repaired in 8 h: 93.75% in the long run, and
// about 27% of 720 h months from new below 92%. Desktop and 400 px.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const exp = (rate) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential",
                         params: [{ name: "failure_rate", value: rate }] });
const graph = {
  repairable: true, unit: "Hours",
  nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
          { id: "t", type: "component", position: { x: 200, y: 0 }, data: { label: "Haul truck", model: exp(1 / 120), repair: exp(1 / 8) } },
          { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
  edges: [{ id: "a", source: "input", target: "t" }, { id: "b", source: "t", target: "output" }],
};

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a guaranteed availability is set and checked from the Calculator at ${width} px`, async ({ page, request, problems }) => {
    const { id } = await (await request.post("/api/rbds", { data: { name: `Smoke guarantee ${width}`, graph } })).json();
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const answer = page.locator(".rbd-answer").first();
    await expect(answer).toContainText("93.75%", { timeout: 30_000 });
    await answer.getByRole("button", { name: "Check a target for each month or period" }).click();
    const dialog = page.getByRole("dialog", { name: "Guaranteed availability" });
    // Only the guarantee: the diagram's other costs stay under ⋯ › Costs….
    await expect(dialog.getByLabel(/Discount rate/)).toHaveCount(0);
    await dialog.getByLabel("Target availability").fill("92");
    await dialog.getByLabel("Contract period").fill("720");
    // The target changes only the count of the periods: the availability stays, and one press simulates.
    await dialog.getByRole("button", { name: "Set target" }).click();
    await expect(answer).toContainText("93.75%");
    await expect(page.getByText("The diagram has changed since these results")).toHaveCount(0);
    await expect(answer).toContainText("The average can meet a target while single periods miss it.", { timeout: 30_000 });
    await answer.getByRole("button", { name: /^Run simulation/ }).click();
    await expect(answer).toContainText("Chance a month falls below 92%", { timeout: 60_000 });
    await expect(answer).toContainText(/months a year/);
    const months = page.getByTestId("rbd-contract");
    await expect(months).toContainText("Availability per month, median");
    await expect(months.locator(".js-plotly-plot")).toBeVisible();
    if (SHOTS) { await months.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/rbd-guarantee-${width}.png` }); }
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "guaranteed availability" });
    await request.delete(`/api/rbds/${id}`);
  });
}
