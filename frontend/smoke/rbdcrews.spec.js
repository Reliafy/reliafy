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
      await expect(answer).not.toContainText("Weakest link"); // all 32 are alike: none of them is
      await expect(answer).toContainText(/Repair crews\s*1, shared by the 32 blocks/);
    }
    await expect(answer).toContainText(/1\.\d+%.*days down in that time/);
    await expect(answer).not.toContainText("down per year");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/rbd-crews-${width}.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "one crew" });
    await request.delete(`/api/rbds/${id}`);
  });
}

test("identical units at one vote are moved together, and any one of them, in What to improve", async ({ page, request, problems }) => {
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke free crews", graph: fleet(0) } })).json();
  await open(page, `/systems/b/${id}?tab=calc`);
  await page.getByRole("button", { name: /^Calculate/ }).first().click();
  const answer = page.locator(".rbd-answer").first();
  await expect(answer).toContainText("89.15%", { timeout: 30_000 });
  // What the figure is, in the vote's own words, and what it takes the repairs to do.
  await expect(answer).toContainText(/Availability\s*At least 28 of 32 up/);
  await expect(answer).toContainText(/Repair crews\s*No limit/);
  const rows = page.locator(".rbd-improve tbody tr");
  await expect(rows).toHaveCount(4, { timeout: 60_000 });
  // At least 28 of 32 up, each up 23 / (23 + 1.8) of the time: 92.12%, from 89.15%.
  await expect(rows.first()).toContainText("All 32 together (Unit 1 to Unit 32) · Mean repair time (MTTR)");
  await expect(rows.nth(2)).toContainText("Any one of the 32 (Unit 1 to Unit 32) · Mean repair time (MTTR)");
  await expect(page.locator(".rbd-answer").first()).toContainText("89.151% → 92.119%");
  await expectHealthy(page, problems, { label: "alike units" });
  await request.delete(`/api/rbds/${id}`);
});

test("the repair crews are set from the block's repair time, and the diagram's settings name the limit", async ({ page, request, problems }) => {
  const one = { ...fleet(0), nodes: fleet(0).nodes.filter((n) => ["input", "u1", "output"].includes(n.id))
                  .map((n) => (n.id === "u1" ? { ...n, data: { ...n.data, maintenance_group: "Yearly stop" } } : n)),
                edges: [{ id: "a", source: "input", target: "u1" }, { id: "b", source: "u1", target: "output" }] };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke block crews", graph: one } })).json();
  await open(page, `/systems/b/${id}?tab=builder`);
  await page.locator(".react-flow__node", { hasText: "Unit 1" }).dblclick();
  const block = page.getByRole("dialog", { name: "Unit 1" });
  await expect(block).toContainText("Every repair starts at once: no limit on repair crews.");
  await block.getByRole("button", { name: "Repair crews…" }).click();
  const crews = page.getByRole("dialog", { name: "Repair crews and groups" });
  // Escape closes the help open in the dialog, not the dialog.
  await crews.getByRole("button", { name: "About stops with the system" }).click();
  await expect(crews.locator(".tip-text")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(crews.locator(".tip-text")).toHaveCount(0);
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
  await expect(vote).toContainText("30oo34 voting");
  await expect.poll(saved, { timeout: 20_000 }).toEqual([30, 34, 34, 34]);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(vote).toContainText("28oo32 voting");
  await expect.poll(saved, { timeout: 20_000 }).toEqual([28, 32, 32, 32]);
  await expectHealthy(page, problems, { label: "units in all" });
  await request.delete(`/api/rbds/${id}`);
});

// The diagram as it's kept: blocks and connections, without the sizes the canvas measured.
const plain = (g) => ({ nodes: g.nodes.map(({ id, type, position, data }) => ({ id, type, position, data })),
  edges: g.edges.map(({ source, target }) => [source, target]) });

test("identical units are drawn as one box, and every one of them is still saved and calculated", async ({ page, request, problems }) => {
  test.setTimeout(120_000);
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke units as one", graph: fleet(0) } })).json();
  const saved = async () => plain((await (await request.get(`/api/rbds/${id}`)).json()).graph);
  const asSent = page.waitForRequest((r) => r.url().endsWith("/api/rbds/validate"));
  await open(page, `/systems/b/${id}?tab=builder`);
  const before = plain(fleet(0));
  expect(plain((await asSent).postDataJSON().graph)).toEqual(before);
  const box = page.locator(".react-flow__node-units");
  const each = page.locator(".react-flow__node-component");
  const inBox = { position: { x: 30, y: 14 } };
  await expect(box).toHaveText(/Unit 1 to Unit 32× 32MTBF 23\sdMTTR 2\sd/);
  await expect(each).toHaveCount(0);
  await expect(page.locator(".react-flow__edge")).toHaveCount(3);
  await expect(page.locator(".rbd-knode")).toContainText("28oo32 voting");

  // Dragged: each unit moves as far, and nothing else changes.
  const from = await box.boundingBox();
  await page.mouse.move(from.x + 30, from.y + 14);
  await page.mouse.down();
  await page.mouse.move(from.x + 60, from.y + 70, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await saved()).nodes[1].position.y, { timeout: 20_000 }).not.toBe(0);
  const moved = await saved();
  const by = { x: moved.nodes[1].position.x - 240, y: moved.nodes[1].position.y };
  moved.nodes.forEach((n, i) => {
    const was = before.nodes[i].position;
    const unit = n.type === "component";
    expect(n.position.x).toBeCloseTo(was.x + (unit ? by.x : 0), 3);
    expect(n.position.y).toBeCloseTo(was.y + (unit ? by.y : 0), 3);
  });
  expect(moved.edges).toEqual(before.edges);

  // Deleted, they all go; Undo brings them all back, as one, and then where they were.
  await box.click(inBox);
  await page.keyboard.press("Delete");
  await expect(box).toHaveCount(0);
  await expect(each).toHaveCount(0);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(box).toHaveCount(1);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect.poll(saved, { timeout: 20_000 }).toEqual(before);

  await box.dblclick(inBox);
  await expect(page.getByRole("dialog", { name: "Edit 32 blocks together" })).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  // One more, one fewer.
  await box.click({ button: "right", ...inBox });
  await page.getByRole("menuitem", { name: "Copy of it beside it (one more into the vote: 28 of 33)" }).click();
  await expect(box).toContainText("× 33");
  await box.click({ button: "right", ...inBox });
  await page.getByRole("menuitem", { name: "One fewer (28 of 32)" }).click();
  await expect(box).toContainText("× 32");

  // Shown one by one, for as long as the tab is open, and as one again.
  await box.click({ button: "right", ...inBox });
  await page.getByRole("menuitem", { name: "Show all 32" }).click();
  await expect(each).toHaveCount(32);
  await expect(box).toHaveCount(0);
  await expect(page.locator(".rbd-save-status")).toContainText("Saved", { timeout: 20_000 });
  expect(await saved()).toEqual(before); // one more and one fewer, and shown one by one: the same diagram
  await page.reload();
  await expect(each).toHaveCount(32);
  await page.locator(".rbd-toolbar").getByRole("button", { name: "More", exact: true }).click();
  await page.getByRole("button", { name: "Show the 32 as one" }).click();
  await expect(box).toHaveCount(1);
  await expect(each).toHaveCount(0);
  await expectHealthy(page, problems, { label: "identical units as one" });
  await request.delete(`/api/rbds/${id}`);
});

test("a problem that names one of the units drawn as one shows them all, and opens it", async ({ page, request, problems }) => {
  const blank = { ...fleet(0), repairable: false };
  blank.nodes.filter((n) => n.type === "component").forEach((n) => { n.data = { label: n.data.label }; });
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke unit with a problem", graph: blank } })).json();
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/systems/b/${id}?tab=builder`);
  await expect(page.locator(".react-flow__node-units")).toBeInViewport();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "32 models to add" }).click();
  await page.getByRole("button", { name: "Unit 5: add a model" }).click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: "Unit 5" })).toBeVisible();
  await expect(page.locator(".react-flow__node-component")).toHaveCount(32);
  await expectHealthy(page, problems, { label: "one of the units drawn as one" });
  await request.delete(`/api/rbds/${id}`);
});
