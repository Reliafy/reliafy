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

// A share of the months whose bar came to half a pixel high was lost, with an error in the console. The
// shares here step through that height a hundredth of a pixel at a time, whatever the chart's size.
test("shares of the months too small to see still draw at 400 px", async ({ page, request, problems }) => {
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke guarantee thin", graph: { ...graph, costs: { contract: { target: 92, period: 720 } } } } })).json();
  const thin = Array.from({ length: 41 }, (_, i) => 0.002 + 0.00005 * i);
  await page.route(/\/api\/rbds\/analyze/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (body.contract?.periods?.shares) {
      body.contract.periods = { ...body.contract.periods, edges: [...thin.map((_, i) => 0.51 + 0.01 * i), 0.92, 1],
                                shares: [...thin, 1 - thin.reduce((a, b) => a + b, 0)] };
    }
    await route.fulfill({ response, json: body });
  });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/systems/b/${id}?tab=calc`);
  await page.getByRole("button", { name: /^Calculate/ }).first().click();
  const answer = page.locator(".rbd-answer").first();
  await answer.getByRole("button", { name: /^Run simulation/ }).click({ timeout: 30_000 });
  const bars = page.getByTestId("rbd-contract").locator(".js-plotly-plot .bars .point path");
  await expect(bars).toHaveCount(thin.length + 1, { timeout: 60_000 });
  expect(await bars.evaluateAll((all) => all.map((p) => p.getAttribute("d")).filter((d) => d.includes("NaN")))).toEqual([]);
  await expectHealthy(page, problems, { label: "thin bars" });
  await request.delete(`/api/rbds/${id}`);
});

// Four pumps of 25, one enough to have some flow, failing every 60 h and repaired in 8: 88% of the output
// on average, so nearly every 720 h month is under 95% of it, while one or more pumps run nearly always.
const pumps = {
  repairable: true, unit: "Hours",
  nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
          { id: "p", type: "parallel", position: { x: 200, y: 0 }, data: { label: "Pumps", n: 4, k: 1, model: exp(1 / 60), repair: exp(1 / 8), capacity: 25 } },
          { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
  edges: [{ id: "a", source: "input", target: "p" }, { id: "b", source: "p", target: "output" }],
};
for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a guarantee on blocks with capacities is counted by output and by hours at ${width} px`, async ({ page, request, problems }) => {
    const { id } = await (await request.post("/api/rbds", { data: { name: `Smoke output guarantee ${width}`, graph: pumps } })).json();
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const answer = page.locator(".rbd-answer").first();
    await expect(answer).toContainText("Guaranteed output or availability", { timeout: 30_000 });
    await answer.getByRole("button", { name: "Check a target for each month or period" }).click();
    const dialog = page.getByRole("dialog", { name: "Guaranteed output or availability" });
    await expect(dialog).toContainText("so the target is counted twice: by output");
    await dialog.getByLabel("Target output or availability").fill("95");
    await dialog.getByLabel("Contract period").fill("720");
    await dialog.getByRole("button", { name: "Set target" }).click();
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    await expect(answer).toContainText("by output and by hours with any output", { timeout: 30_000 });
    await answer.getByRole("button", { name: /^Run simulation/ }).click();
    const row = (name) => answer.locator("dt, dd").filter({ hasText: name }).first();
    await expect(row("Chance a month falls below 95%, by output")).toBeVisible({ timeout: 60_000 });
    await expect(answer).toContainText("a share of its 100 full output");
    await expect(answer).toContainText("Chance a month falls below 95%, by hours");
    await expect(answer).toContainText("any output counts as up");
    const months = page.getByTestId("rbd-contract");
    await expect(months.getByRole("region", { name: "Output against 95%", exact: true }).locator(".js-plotly-plot")).toBeVisible();
    // The hours' own months are folded under the output's, and so is their curve over time.
    await expect(months.locator(".js-plotly-plot")).toHaveCount(1);
    await months.getByRole("button", { name: /^Hours with any output against 95%/ }).click();
    await expect(months.getByRole("region", { name: "Hours with any output against 95%" }).locator(".js-plotly-plot")).toBeVisible();
    await expect(page.getByRole("button", { name: "Availability over time, any output" })).toBeVisible();
    if (SHOTS) { await months.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/rbd-guarantee-output-${width}.png` }); }
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "guaranteed output" });
    await request.delete(`/api/rbds/${id}`);
  });
}

// The same pumps repaired in 4 h: the output rises, the hours with any output hardly move, so Compare with…
// starts with the output. On a phone the output's figures are a row each, so nothing of them is off the screen.
for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`two designs with capacities are compared on output at ${width} px`, async ({ page, request, problems }) => {
    const costs = { contract: { target: 95, period: 720 } };
    const faster = structuredClone(pumps);
    faster.nodes[1].data.repair = exp(1 / 4);
    const made = await Promise.all([["today", pumps], ["faster", faster]].map(async ([name, g]) =>
      (await (await request.post("/api/rbds", { data: { name: `Smoke compare ${name} ${width}`, graph: { ...g, costs } } })).json()).id));
    await page.setViewportSize({ width, height });
    // The address calculates and compares on its own.
    await open(page, `/systems/b/${made[0]}?tab=calc&compare=${made[1]}`);
    const table = page.locator(".rbd-compare table").first();
    // By hand: each pump up 60/68 of the time, and 60/64 when it's repaired in 4 h.
    await expect(table).toContainText("88.235%", { timeout: 60_000 });
    await expect(table).toContainText("93.750%");
    await expect(table).toContainText("−5.515 points");
    await expect(table).toContainText("Chance a month falls below 95%, by output");
    await expect(page.locator(".rbd-compare")).toContainText("Long-run availability, any output");
    await page.getByRole("button", { name: "What to improve, by time with any output" }).click();
    await expect(page.locator(".rbd-improve-q")).toHaveText("Which change gains most in time with any output?");
    if (width < 720) {
      for (const words of ["88.235%", "93.750%", "−5.515 points"]) {
        const cell = await table.getByText(words).boundingBox();
        expect(cell.x + cell.width).toBeLessThanOrEqual(width);
      }
      await expect(page.locator(".rbd-compare").getByRole("button", { name: "Scroll the comparison right" }).first()).toBeVisible();
    }
    if (SHOTS) { await table.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/rbd-compare-output-${width}.png` }); }
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "comparison on output" });
    for (const id of made) await request.delete(`/api/rbds/${id}`);
  });
}
