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

// The long run is the second half of a run of 250 days (ten times a life and a repair). On a slow machine the app
// makes the run shorter to finish in time, and says the days it used (test_rbd_long_run_simulated.py holds the 250).
const LONG_RUN = /in the long run, from ([\d.]+) to ([\d.]+) days of the simulation/;

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a long run only the simulation gives is past its start, and a year is its own, at ${width} px`, async ({ page, request, problems }) => {
    test.setTimeout(180_000);
    const { id } = await (await request.post("/api/rbds", { data: { name: `Smoke one crew ${width}`, graph: fleet(1) } })).json();
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}?tab=calc`);
    const answer = page.locator(".rbd-answer").first();
    for (const [window, over] of [["Long run", LONG_RUN], [/^1 y/, "over the first year"]]) {
      await page.getByRole("radiogroup", { name: "Out to (the horizon)" }).getByRole("radio", { name: window }).click();
      const calculate = page.getByRole("button", { name: /^Calculate/ }).first();
      if (await calculate.isEnabled()) await calculate.click();
      const run = answer.getByRole("button", { name: /^Run (quick )?simulation/ });
      await expect(run).toBeVisible({ timeout: 30_000 });
      await run.click();
      await expect(answer).toContainText(over, { timeout: 90_000 });
      if (over === LONG_RUN) {
        const [from, to] = (await answer.innerText()).match(LONG_RUN).slice(1).map(Number);
        expect(to).toBeLessThanOrEqual(250);
        expect(from / to).toBeCloseTo(0.5, 2); // the second half
        expect(from).toBeGreaterThan(25); // past a life and a repair, so past its start
      }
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

test("the repair crews are set from the block's repair time", async ({ page, request, problems }) => {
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
  await expectHealthy(page, problems, { label: "crews from a block" });
  await request.delete(`/api/rbds/${id}`);
});
