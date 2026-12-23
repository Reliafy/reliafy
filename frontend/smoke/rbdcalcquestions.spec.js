// The repairable RBD calculator asks two questions, each with its own input: "Out to" a horizon
// and "Availability at" a time. One repairable block, exponential failures (mean 100 h) and
// repairs (mean 10 h): A(50 h) = 0.90909 + 0.09091 e^(-5.5) = 90.95%. Desktop and 400 px.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const exp = (rate) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential",
                         params: [{ name: "failure_rate", value: rate }] });

test("the repairable calculator answers out to a horizon and at a time", async ({ page, request, problems }) => {
  const graph = {
    repairable: true, unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
            { id: "p", type: "component", position: { x: 200, y: 0 }, data: { label: "Pump", model: exp(0.01), repair: exp(0.1) } },
            { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
    edges: [{ id: "a", source: "input", target: "p" }, { id: "b", source: "p", target: "output" }],
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke calculator questions", graph } })).json();
  for (const [width, height] of [[1440, 900], [400, 860]]) {
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}`);
    await page.getByRole("tab", { name: "Calculator" }).click();
    await page.getByRole("radio", { name: "Custom" }).click();
    await page.getByLabel(/^Horizon/).fill("200");
    await page.getByLabel(/^Availability at t/).fill("50");
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const at = page.locator(".rbd-at-time").first();
    await expect(at).toContainText("90.95", { timeout: 30_000 });
    await expect(at).toContainText("Exact");
    await expect(page.locator(".rbd-answer").first()).toContainText(/Times the system fails over the first 200/);
    await shot(page, `rbd-calc-questions-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(1);
  }
  await expectHealthy(page, problems, { label: "repairable calculator questions" });
  await request.delete(`/api/rbds/${id}`);
});

// A change and a second Calculate keep the answer from before it. Two pumps, either enough, each failing every
// 100 h: down (10 / 110)^2 of the time with a 10 h repair, (5 / 105)^2 with 5 h.
for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`the answer from before a change stays beside the new one, at ${width} px`, async ({ page, request, problems }) => {
    const graph = (repair) => ({
      repairable: true, unit: "Hours",
      nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
              ...["Pump A", "Pump B"].map((label, i) => ({ id: `p${i}`, type: "component", position: { x: 200, y: i * 100 }, data: { label, model: exp(0.01), repair: exp(repair) } })),
              { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
      edges: [0, 1].flatMap((i) => [{ id: `a${i}`, source: "input", target: `p${i}` }, { id: `b${i}`, source: `p${i}`, target: "output" }]),
    });
    const name = `Smoke answer before ${width}`;
    const { id } = await (await request.post("/api/rbds", { data: { name, graph: graph(0.1) } })).json();
    await page.setViewportSize({ width, height });
    const answer = page.locator(".rbd-answer").first();
    const calculate = async () => {
      await open(page, `/systems/b/${id}?tab=calc`);
      await page.getByRole("radiogroup", { name: "Out to (the horizon)" }).getByRole("radio", { name: "Long run" }).click();
      await page.getByRole("button", { name: /^Calculate/ }).first().click();
    };
    await calculate();
    await expect(answer).toContainText("99.17%", { timeout: 30_000 });
    await expect(answer).not.toContainText("Before");
    await request.post("/api/rbds", { data: { id, name, graph: graph(0.2) } });
    await calculate();
    await expect(answer).toContainText("99.77%", { timeout: 30_000 });
    await expect(answer).toContainText(/Before\s*99\.17%.*in the long run.*Changed since: MTTR 5 h, not 10 h, on Pump A and Pump B/);
    await shot(page, `rbd-calc-before-${width}`);
    // Over a window the figures beside the answer are folded, their values on the line.
    await page.getByRole("radio", { name: /^1 y/ }).click();
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    await expect(answer).toContainText("over the first year", { timeout: 30_000 });
    const more = answer.getByRole("button", { name: /More figures.*in the long run/ });
    await expect(answer).not.toContainText("available once it has settled");
    await more.click();
    await expect(answer).toContainText("available once it has settled");
    expect(await sideways(page)).toBeLessThanOrEqual(1);
    await expectHealthy(page, problems, { label: "answer before" });
    await request.delete(`/api/rbds/${id}`);
  });
}

// The Reliability view beside Availability: the time to the first system failure, laid out as a
// non-repairable diagram's Calculator. One block in series: no repair before the first stoppage, so
// the chance of none over 200 h is e^(-0.01 x 200) = 0.1353, exact.
test("the repairable calculator's Reliability view gives the time to the first failure", async ({ page, request, problems }) => {
  const graph = {
    repairable: true, unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
            { id: "p", type: "component", position: { x: 200, y: 0 }, data: { label: "Pump", model: exp(0.01), repair: exp(0.1) } },
            { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
    edges: [{ id: "a", source: "input", target: "p" }, { id: "b", source: "p", target: "output" }],
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke first failure", graph } })).json();
  for (const [width, height] of [[1440, 900], [400, 860]]) {
    await page.setViewportSize({ width, height });
    await open(page, `/systems/b/${id}`);
    await page.getByRole("tab", { name: "Calculator" }).click();
    await page.getByRole("radio", { name: "Reliability" }).click();
    await page.getByRole("radio", { name: "Custom" }).click();
    await page.getByLabel(/^Horizon/).fill("200");
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const answer = page.locator(".rbd-key-figures").first();
    await expect(answer).toContainText("Chance of no stoppage over the first 200", { timeout: 30_000 });
    await expect(answer).toContainText("13.53%");
    await expect(page.getByText(/Mean time to first failure/).first()).toBeVisible();
    await expect(page.locator(".rbd-bounds-note").filter({ hasText: "Exact" }).first()).toBeVisible();
    await shot(page, `rbd-first-failure-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(1);
  }
  // The horizon kept from last time is also the time the Reliability answer is read at, untouched.
  await open(page, `/systems/b/${id}`);
  await page.getByRole("tab", { name: "Calculator" }).click();
  await page.getByRole("radio", { name: "Reliability" }).click();
  await page.getByRole("button", { name: /^Calculate/ }).first().click();
  await expect(page.locator(".rbd-key-figures").first()).toContainText("Chance of no stoppage over the first 200", { timeout: 30_000 });
  await expectHealthy(page, problems, { label: "repairable calculator reliability" });
  await request.delete(`/api/rbds/${id}`);
});

// A quick run was started, its reader went Home, and coming back there was nothing: the
// horizon was on Long run, Home's row opened the Builder, the run's page led with the long run, and
// "only the simulation gives it" was never given. Two feeders, a wear-out crusher with a lognormal
// repair, a conveyor.
for (const width of [1440, 400]) {
  test(`a quick simulation is found again and answers for the window it ran, at ${width} px`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 900 });
    const exp = (mean) => ({ source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / mean }] });
    const wear = { source: "params", distribution_id: "weibull", params: [{ name: "alpha", value: 5641.9 }, { name: "beta", value: 2 }] };
    const spread = { source: "params", distribution_id: "lognormal", params: [{ name: "mu", value: Math.log(48) - 0.5 }, { name: "sigma", value: 1 }] };
    const block = (id, label, model, repair, x, y) => ({ id, type: "component", position: { x, y }, data: { label, model, repair } });
    const name = `Crushing line ${width} ${Date.now()}`;
    const saved = await (await request.post("/api/rbds", { data: { name, graph: { unit: "Hours", repairable: true,
      nodes: [{ id: "in", type: "input", position: { x: 0, y: 100 }, data: { label: "Input" } },
        { id: "out", type: "output", position: { x: 900, y: 100 }, data: { label: "Output" } },
        block("fa", "Feeder A", exp(2000), exp(24), 200, 40), block("fb", "Feeder B", exp(2000), exp(24), 200, 160),
        block("cr", "Crusher", wear, spread, 450, 100), block("cv", "Conveyor", exp(800), exp(8), 650, 100)],
      edges: [["in", "fa"], ["in", "fb"], ["fa", "cr"], ["fb", "cr"], ["cr", "cv"], ["cv", "out"]]
        .map(([source, target], i) => ({ id: `e${i}`, source, target })) } } })).json();
    const calculator = async () => {
      await open(page, `/systems/b/${saved.id}`);
      await page.getByRole("tab", { name: "Calculator" }).click();
    };
    const year = () => page.getByRole("radio", { name: /^1 y/ });
    await calculator();
    await year().click();
    await page.getByRole("button", { name: "Calculate", exact: true }).click();
    const answer = page.locator(".rbd-answer").first();
    await expect(answer).toContainText("the life or repair of “Crusher” isn't exponential", { timeout: 20_000 });
    await answer.getByRole("button", { name: /^Run (quick )?simulation/ }).click();
    await expect(answer).toContainText(/Simulated over the first year\s*98\.\d+% \(98\.\d+% to 98\.\d+%, 90% two-sided\)/, { timeout: 30_000 });
    await expect(answer).toContainText("No downtime at all over the first year");
    // Away and back: the year is still asked, and the run is one click away.
    await open(page, "/");
    await calculator();
    await expect(year()).toHaveAttribute("aria-checked", "true");
    await expect(page.getByText(/^Last simulation: .*, over 1 year\.$/)).toBeVisible();
    await page.getByRole("link", { name: "Open it" }).click();
    await expect(page).toHaveURL(/\/systems\/runs\/[^/?]+$/);
    await expect(page.locator(".rbd-answer").first()).toContainText("over the first year");
    await expect(page.locator(".rbd-answer").first()).toContainText("In the long run");
    await expectHealthy(page, problems, { label: `simulation run at ${width}` });
  });
}

// A fault tree built by hand: its drawing keeps the whole tree in view as gates and events are
// added (it kept the first frame, so the bottom boxes were cut off). 0.05 or (0.08 and 0.5) = 0.088.
test("a fault tree's drawing grows with the tree", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1280, height: 1000 });
  await open(page, "/systems/fault-trees/new");
  const event = async (chance) => {
    await page.getByRole("button", { name: "Add basic event", exact: true }).click();
    await page.getByRole("radio", { name: "Fixed probability" }).click();
    await page.getByLabel(/Probability it has occurred/).fill(chance);
  };
  const row = (words) => page.locator(".ft-rows .ft-row-label").filter({ hasText: words }).first();
  await event("0.05");
  const canvas = page.locator(".ft-canvas");
  await expect(canvas.locator(".react-flow__node")).toHaveCount(2);
  const short = (await canvas.boundingBox()).height;
  await row("Top event").click();
  await page.getByRole("button", { name: "Add gate", exact: true }).click();
  await page.getByLabel("Name", { exact: true }).fill("Both feeds lost");
  await page.getByRole("combobox", { name: "Gate type" }).click();
  await page.getByRole("option", { name: /^AND/ }).click();
  await event("0.08");
  await row("Both feeds lost").click();
  await event("0.5");
  await expect(canvas.locator(".react-flow__node")).toHaveCount(5);
  await expect(page.getByText("0.088", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Chance it doesn't occur", { exact: true })).toBeVisible();
  await expect.poll(async () => (await canvas.boundingBox()).height).toBeGreaterThan(short + 100);
  const frame = await canvas.boundingBox();
  for (const box of await canvas.locator(".react-flow__node").all()) {
    const b = await box.boundingBox();
    expect(b.y + b.height).toBeLessThanOrEqual(frame.y + frame.height);
  }
  await shot(page, "fault-tree-grown");
  await expectHealthy(page, problems, { label: "a new fault tree" });
});

// A block set as failed changes the answer, so the answer says it, in both views; and the chart has a title
// and its numbers as a table.
test("the answer says a block is set as failed, and the availability chart gives its numbers", async ({ page, request, problems }) => {
  const pump = (id, y, data = {}) => ({ id, type: "component", position: { x: 200, y }, data: { label: `Pump ${id}`, model: exp(0.01), repair: exp(0.1), ...data } });
  const graph = {
    repairable: true, unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 40 }, data: { label: "Input" } },
            pump("A", 0), pump("B", 80, { state: "failed" }),
            { id: "output", type: "output", position: { x: 400, y: 40 }, data: { label: "Output" } }],
    edges: ["A", "B"].flatMap((p) => [{ id: `i${p}`, source: "input", target: p }, { id: `o${p}`, source: p, target: "output" }]),
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke one set as failed", graph } })).json();
  await open(page, `/systems/b/${id}`);
  await page.getByRole("tab", { name: "Calculator" }).click();
  await page.getByRole("radio", { name: /^1 year/ }).click();
  await page.getByRole("button", { name: /^Calculate/ }).first().click();
  const answer = page.locator(".rbd-answer").first();
  await expect(answer).toContainText("with Pump B set as failed · over the first year", { timeout: 30_000 });
  await shot(page, "rbd-calc-set-as-failed");
  await expect(page.getByText("Availability over time", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Show Availability over time as a table" }).click();
  const table = page.getByRole("dialog", { name: "Availability over time" });
  await expect(table.getByRole("columnheader").first()).toHaveText("Time from new (Hours)");
  await table.getByRole("button", { name: "Done" }).click();
  await expectHealthy(page, problems, { label: "a block set as failed" });
  await request.delete(`/api/rbds/${id}`);
});
