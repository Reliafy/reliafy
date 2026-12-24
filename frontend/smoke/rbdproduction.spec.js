// A plant whose blocks carry capacities: the Calculator leads with what it delivers, says which block
// loses the most output, and a shared page says the same. And several blocks edited together, names kept.
// Desktop and 400 px.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const exp = (rate) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential",
                         params: [{ name: "failure_rate", value: rate }] });
// Fifty 2 MW inverters, each 1% down, behind a 100 MW transformer down 0.1%: 98.90% of the output,
// though something is exported 99.9% of the time.
const plant = (n = 50) => ({
  repairable: true, unit: "Hours",
  nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
          { id: "inv", type: "parallel", position: { x: 200, y: 0 }, data: { label: "Inverters", n, model: exp(1 / 990), repair: exp(1 / 10), capacity: 2 } },
          { id: "tx", type: "component", position: { x: 420, y: 0 }, data: { label: "Transformer", model: exp(1 / 99900), repair: exp(1 / 100), capacity: 100 } },
          { id: "output", type: "output", position: { x: 640, y: 0 }, data: { label: "Output" } }],
  edges: [{ id: "a", source: "input", target: "inv" }, { id: "b", source: "inv", target: "tx" }, { id: "c", source: "tx", target: "output" }],
  production: { unit: "MW" },
});
// The bars, points and error bars under a chart's download buttons, which show while the pointer is on it.
const underTheButtons = (chart) => chart.evaluate((el) => {
  const dl = el.querySelector(":scope > .plot-dl").getBoundingClientRect();
  return [...el.querySelectorAll(".barlayer .point path, .scatterlayer .points path, .errorbar path")].map((p) => p.getBoundingClientRect())
    .filter((b) => b.right > dl.left && b.left < dl.right && b.bottom > dl.top && b.top < dl.bottom).length;
});
const noSideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a plant's answer leads with its output, here and on a shared page, at ${width} px`, async ({ page, request, problems }) => {
    const { id } = await (await request.post("/api/rbds", { data: { name: `Smoke plant ${width}`, graph: plant() } })).json();
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const answer = page.locator(".rbd-answer").first();
    await expect(answer).toContainText("Production availability", { timeout: 30_000 });
    await expect(answer).toContainText("98.9%");
    await expect(answer).toContainText("of its 100 MW full output delivered");
    await expect(answer).toContainText("Availability, any output");
    await expect(answer).toContainText("Weakest link, by output");
    await expect(answer).toContainText(/Inverters — [\d.]+% of the output lost/);
    const made = page.locator("section.rbd-production");
    await expect(made.getByRole("columnheader", { name: /Output lost to/ })).toBeVisible();
    await expect(made.getByRole("row", { name: /Inverters/ })).toContainText("MW");
    if (SHOTS) {
      await answer.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/rbd-production-${width}.png` });
      await made.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${SHOTS}/rbd-production-section-${width}.png` });
    }
    // The tallest bar is the last one, in the corner where the chart's Table, PNG and SVG show.
    await made.getByRole("button", { name: "Capacity distribution and details" }).click();
    const chart = made.locator(".plot-frame").first();
    await expect(chart.locator(".barlayer .point path").first()).toBeVisible();
    await chart.hover();
    await expect.poll(() => underTheButtons(chart)).toBe(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/rbd-production-capacity-${width}.png` });
    expect(await noSideways(page)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "production" });

    const link = await (await request.post("/api/public-links", { data: { collection: "rbds", artifact_id: id } })).json();
    await open(page, `/p/${link.token}`);
    await expect(page.locator(".rbd-answer").first()).toContainText("Availability, any output", { timeout: 30_000 });
    await expect(page.locator("section.rbd-production")).toContainText("Average output");
    await expect(page.getByText("Set a demand")).toHaveCount(0); // a viewer can't
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/rbd-production-shared-${width}.png`, fullPage: true });
    expect(await noSideways(page)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "shared production" });
    await request.delete(`/api/rbds/${id}`);
  });
}

test("a block of identical units takes each unit's capacity, and blocks alike are edited together", async ({ page, request, problems }) => {
  const graph = plant();
  const one = (k) => ({ id: `t${k}`, type: "component", position: { x: 200, y: 120 * k }, data: { label: `Turbine ${k}`, model: exp(1 / 990), repair: exp(1 / 10) } });
  graph.nodes = [...graph.nodes, one(1), one(2), one(3)];
  graph.edges = [...graph.edges, ...[1, 2, 3].flatMap((k) => [{ id: `i${k}`, source: "input", target: `t${k}` }, { id: `o${k}`, source: `t${k}`, target: "tx" }])];
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke edit together", graph } })).json();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/systems/b/${id}`);
  const node = (name) => page.locator(".react-flow__node").filter({ hasText: name });
  await expect(node("Inverters")).toContainText("Capacity 2 each");
  await node("Inverters").dblclick();
  await expect(page.getByRole("dialog").getByText("Capacity of each unit").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Right-click one: all like it.
  await node("Turbine 2").click({ button: "right" });
  await page.getByRole("menuitem", { name: "Edit all 3 like it together" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit 3 blocks together" });
  await expect(dialog).toContainText("Each keeps its name.");
  await dialog.getByRole("button", { name: "Capacity", exact: true }).click();
  await dialog.getByRole("radio", { name: "One value" }).click();
  await dialog.getByLabel("Capacity while it works").fill("4");
  await dialog.getByRole("button", { name: "Save 3 blocks" }).click();
  for (const k of [1, 2, 3]) await expect(node(`Turbine ${k}`)).toContainText("Capacity 4");

  // Ctrl+A takes every block; the button edits them together.
  await page.locator(".react-flow__pane").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("Control+a");
  await expect(page.getByRole("button", { name: "Edit 4 together" })).toBeVisible(); // the components: the block of 50 is its own
  await expectHealthy(page, problems, { label: "edit together" });
  await request.delete(`/api/rbds/${id}`);
});
