// Thirty-two identical units, 28 needed, each failing every 23 days and repaired in 2, with one repair crew:
// only the simulation can say, and the long run (nearly never 28 running) is nothing like the first weeks from new.
// The same blocks with a crew for every repair: 89.15%, and one row for "any one of the 32". Desktop and 400 px.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const exp = (mean) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential",
                         params: [{ name: "failure_rate", value: 1 / mean }] });
const ids = Array.from({ length: 32 }, (_, i) => `u${i + 1}`);
const fleet = (crews) => ({
  repairable: true, unit: "Days", ...(crews ? { repair_crews: { crews } } : {}),
  nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
          ...ids.map((id, i) => ({ id, type: "component", position: { x: 240, y: 90 * i }, data: { label: `Unit ${i + 1}`, model: exp(23), repair: exp(2) } })),
          { id: "vote", type: "knode", position: { x: 520, y: 0 }, data: { label: "28 of 32", n: 28, k: 32 } },
          { id: "output", type: "output", position: { x: 760, y: 0 }, data: { label: "Output" } }],
  edges: [...ids.flatMap((id) => [{ id: `a${id}`, source: "input", target: id }, { id: `b${id}`, source: id, target: "vote" }]),
          { id: "out", source: "vote", target: "output" }],
});

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a long run only the simulation gives is past its start, and a year is its own, at ${width} px`, async ({ page, request, problems }) => {
    test.setTimeout(180_000);
    const { id } = await (await request.post("/api/rbds", { data: { name: `Smoke one crew ${width}`, graph: fleet(1) } })).json();
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    const answer = page.locator(".rbd-answer").first();
    for (const [window, over] of [["Long run", "in the long run, from 125 to 250 days of the simulation"], [/^1 y/, "over the first year"]]) {
      await page.getByRole("radiogroup", { name: "Out to (the horizon)" }).getByRole("radio", { name: window }).click();
      const calculate = page.getByRole("button", { name: /^Calculate/ }).first();
      if (await calculate.isEnabled()) await calculate.click();
      const run = answer.getByRole("button", { name: /^Run (quick )?simulation/ });
      await expect(run).toBeVisible({ timeout: 30_000 });
      await run.click();
      await expect(answer).toContainText(over, { timeout: 90_000 });
      await expect(answer).toContainText("Any one of the 32 (Unit 1 to Unit 32)");
    }
    await expect(answer).toContainText(/1\.\d+%.*h down in that time/);
    await expect(answer).not.toContainText("down per year");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/rbd-crews-${width}.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "one crew" });
    await request.delete(`/api/rbds/${id}`);
  });
}

test("identical units at one vote are one row in What to improve", async ({ page, request, problems }) => {
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke free crews", graph: fleet(0) } })).json();
  await open(page, `/systems/b/${id}?tab=calc`);
  await page.getByRole("button", { name: /^Calculate/ }).first().click();
  await expect(page.locator(".rbd-answer").first()).toContainText("89.15%", { timeout: 30_000 });
  const rows = page.locator(".rbd-improve tbody tr");
  await expect(rows).toHaveCount(2, { timeout: 60_000 });
  await expect(rows.first()).toContainText("Any one of the 32 (Unit 1 to Unit 32) · Mean repair time (MTTR)");
  await expectHealthy(page, problems, { label: "alike units" });
  await request.delete(`/api/rbds/${id}`);
});

test("the repair crews are set from the block's repair time, and the diagram's settings name the limit", async ({ page, request, problems }) => {
  const one = { ...fleet(0), nodes: fleet(0).nodes.filter((n) => ["input", "u1", "output"].includes(n.id)),
                edges: [{ id: "a", source: "input", target: "u1" }, { id: "b", source: "u1", target: "output" }] };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke block crews", graph: one } })).json();
  await open(page, `/systems/b/${id}?tab=builder`);
  await page.locator(".react-flow__node", { hasText: "Unit 1" }).dblclick();
  const block = page.getByRole("dialog", { name: "Unit 1" });
  await expect(block).toContainText("Every repair starts at once: no limit on repair crews.");
  await block.getByRole("button", { name: "Repair crews…" }).click();
  const crews = page.getByRole("dialog", { name: "Repair crews and groups" });
  await crews.getByLabel("Repair crews", { exact: true }).fill("1");
  await crews.getByRole("button", { name: "Set", exact: true }).click();
  await page.locator(".react-flow__node", { hasText: "Unit 1" }).dblclick();
  await expect(block).toContainText("Repair crews, shared by the diagram's blocks: 1.");
  await block.getByRole("button", { name: "Cancel" }).click();
  // Shared by every block and shown on none: the toolbar says it, and its panel leads to the setting.
  await page.getByRole("button", { name: "Diagram settings: Days · Repairable · 1 repair crew" }).click();
  await page.getByRole("dialog", { name: "Diagram settings" }).getByRole("button", { name: "Repair crews: 1" }).click();
  await crews.getByLabel("Repair crews", { exact: true }).fill("");
  await crews.getByRole("button", { name: "Set", exact: true }).click();
  await page.getByRole("button", { name: "Diagram settings: Days · Repairable", exact: true }).click();
  await expect(page.getByRole("button", { name: "Repair crews: no limit" })).toBeVisible();
  await expectHealthy(page, problems, { label: "crews from a block" });
  await request.delete(`/api/rbds/${id}`);
});

test("a vote over identical units is set by both its numbers, in one step of Undo", async ({ page, request, problems }) => {
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke units in all", graph: fleet(0) } })).json();
  await open(page, `/systems/b/${id}?tab=builder`);
  const vote = page.locator(".rbd-knode");
  const dialog = page.getByRole("dialog", { name: "Voting node (MooN)" });
  const saved = async () => {
    const { graph } = await (await request.get(`/api/rbds/${id}`)).json();
    const at = graph.nodes.find((n) => n.id === "vote");
    return [at.data.n, at.data.k, graph.nodes.filter((n) => n.type === "component").length, graph.edges.filter((e) => e.target === "vote").length];
  };
  await vote.dblclick();
  await dialog.getByLabel("N — units in all").fill("27");
  await expect(dialog).toContainText("There are 27 units in all, so it can need at most 27.");
  await dialog.getByLabel("N — units in all").fill("34");
  await expect(dialog).toContainText("Adds 2 copies of Unit 1, wired the same way.");
  await dialog.getByLabel("M — units needed").fill("30");
  await dialog.getByRole("button", { name: "Update" }).click();
  await expect(vote).toContainText("30 of 34 must work");
  await expect.poll(saved, { timeout: 20_000 }).toEqual([30, 34, 34, 34]);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(vote).toContainText("28 of 32 must work");
  await expect.poll(saved, { timeout: 20_000 }).toEqual([28, 32, 32, 32]);
  await expectHealthy(page, problems, { label: "units in all" });
  await request.delete(`/api/rbds/${id}`);
});
