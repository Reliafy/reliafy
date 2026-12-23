// A safety function's diagram: a block opens on its rate (λDU), blocks edited together say when their models differ and
// lead to the plan their test intervals are in, the common-cause list closes like a menu, and two designs are compared
// a figure to a row. Desktop and 400 px.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const block = (id, label, rate, y, interval) => ({ id, type: "component", position: { x: 220, y }, data: {
  label, instant_repair: true, inspection: { interval },
  model: { source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: rate }] } } });
const trip = (interval) => ({
  repairable: true, unit: "Hours", safety_function: true, target_sil: 2,
  ccf_groups: [{ id: "g1", members: ["a", "b"], beta: 0.05 }],
  nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
    block("a", "Level switch A", 5e-7, -80, interval), block("b", "Level switch B", 5e-7, 80, interval),
    { ...block("v", "Drain valve", 8e-7, 0, interval), position: { x: 480, y: 0 } },
    { id: "output", type: "output", position: { x: 720, y: 0 }, data: { label: "Output" } }],
  edges: [["input", "a"], ["input", "b"], ["a", "v"], ["b", "v"], ["v", "output"]].map(([source, target]) => ({ id: `${source}-${target}`, source, target })),
});
const save = async (request, name, interval) =>
  (await (await request.post("/api/rbds", { data: { name: `${name} ${Date.now()}`, graph: trip(interval) } })).json());

test("a safety function's blocks open on their rate, and together say what they'd lose", async ({ page, request, problems }) => {
  const { id } = await save(request, "Smoke overfill trip", 8760);
  await open(page, `/systems/b/${id}`);
  await page.locator(".react-flow__node-component", { hasText: "Drain valve" }).dblclick();
  const one = page.getByRole("dialog", { name: "Drain valve" });
  await expect(one.getByRole("radio", { name: "Type parameters" })).toBeChecked();
  await expect(one.getByLabel("Rate λDU (per hour)")).toHaveValue("8e-7");
  // Its test interval can be worked out: the link saves the block and opens Design.
  await one.getByRole("button", { name: "Design tab" }).click();
  await expect(page.getByRole("tab", { name: "Design" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: "Builder" }).click();

  // The common-cause list: open, then gone with Escape, and with a click on the diagram.
  const chip = page.getByRole("button", { name: /common-cause group/ });
  const list = page.locator(".rbd-ccf-menu .rbd-ccf-list");
  await chip.click();
  await expect(list).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(list).toHaveCount(0);
  await chip.click();
  await expect(list).toBeVisible();
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 300 } });
  await expect(list).toHaveCount(0);
  // A group opens from its blocks' names, not only from its beta.
  await chip.click();
  await list.getByRole("button", { name: /Level switch A · Level switch B/ }).click();
  const group = page.getByRole("dialog", { name: "Common-cause group" });
  await expect(group).toBeVisible();
  await group.getByRole("button", { name: "Cancel" }).click();

  await page.keyboard.press("Control+a");
  await page.getByRole("button", { name: "Edit 3 together" }).click();
  const all = page.getByRole("dialog", { name: "Edit 3 blocks together" });
  await expect(all).toContainText("They have 2 different failure models now: saving gives them all this one.");
  await all.getByRole("button", { name: "Maintenance plan" }).click();
  await expect(all).toHaveCount(0);
  await expect(page.getByText("Proof-test every block, every")).toBeVisible();
  await expectHealthy(page, problems, { label: "safety function blocks" });
});

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`two test intervals of a safety function, compared a figure to a row (${width} px)`, async ({ page, request, problems }) => {
    const other = await save(request, `Smoke trip tested yearly ${width}`, 8760);
    const { id } = await save(request, `Smoke trip tested two-yearly ${width}`, 17520);
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const bar = page.locator(".rbd-compare-bar");
    await bar.getByRole("combobox").click({ timeout: 30_000 });
    await page.getByRole("option", { name: other.name }).click();
    await bar.getByRole("button", { name: /^Compare/ }).click();
    const table = page.locator(".rbd-compare table").first();
    // λT/2 for the valve, and for the pair β of it with the rest's (λT)²/3: 0.0072 at two years, 0.0036 at one.
    await expect(table.getByRole("row", { name: /^PFDavg/ })).toContainText(/0\.007\d+.*0\.003\d+/, { timeout: 30_000 });
    await expect(table.getByRole("row", { name: /^Risk reduction/ })).toBeVisible();
    await expect(page.getByText("Availability and downtime")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await table.scrollIntoViewIfNeeded();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/safety-compare-${width}.png` });
    await expectHealthy(page, problems, { label: "safety functions compared" });
  });
}
