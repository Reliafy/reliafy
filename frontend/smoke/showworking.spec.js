// The working behind an answer, and pictures to hand in. A life model says its fit method and where the
// plot's points sit, fits the same data the other way, and its saved plot carries its figures. A
// diagram's parts in series multiply to its answer, and its picture holds every block. At 1440 and 400 px.
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

const LIVES = [1516, 310, 890, 742, 95, 1180, 640, 1010, 505, 1330, 420, 960, 233, 1275, 815].map((h) => `${h},failed`)
  .concat([1537, 1100, 900, 700, 1400].map((h) => `${h},running`));

const life = (rate) => ({ distribution_id: "exponential", distribution: "Exponential", unit: "Hours", params: [{ name: "failure_rate", value: rate }] });
const block = (id, label, x, y, rate, more = {}) => ({ id, type: more.type || "component", position: { x, y }, data: { label, model: life(rate), ...more } });
// A tutorial's system: A, then one of two, then two of three.
const SYSTEM = {
  unit: "Hours",
  nodes: [
    { id: "input", type: "input", position: { x: 0, y: 110 }, data: {} },
    block("a", "Inlet valve", 120, 100, 1e-4),
    block("b", "Feed pumps", 380, 100, 5e-4, { type: "parallel", kind: "parallel", n: 2 }),
    block("d1", "Sensor 1", 640, 0, 2e-4), block("d2", "Sensor 2", 640, 110, 2e-4), block("d3", "Sensor 3", 640, 220, 2e-4),
    { id: "v", type: "knode", position: { x: 900, y: 110 }, data: { n: 2, k: 3 } },
    { id: "output", type: "output", position: { x: 1160, y: 120 }, data: {} },
  ],
  edges: [["input", "a"], ["a", "b"], ["b", "d1"], ["b", "d2"], ["b", "d3"], ["d1", "v"], ["d2", "v"], ["d3", "v"], ["v", "output"]]
    .map(([source, target], i) => ({ id: `e${i}`, source, target })),
};

async function saved(page, click) {
  const [file] = await Promise.all([page.waitForEvent("download"), click()]);
  return readFileSync(await file.path(), "utf8");
}

for (const width of [1440, 400]) {
  test(`a life model's method, the hand-plot fit of the same data, and a plot that says its figures (${width} px)`, async ({ page, request, problems }) => {
    const ds = await postOk(request, "/api/datasets/paste", { name: `Bearings ${width} ${Date.now()}`, content: ["hours,status", ...LIVES].join("\n") });
    const made = await request.post("/api/models", {
      multipart: { name: `Bearings Weibull ${width}`, dataset_id: ds.id, distribution: "weibull", x: "hours", c: "status",
                   c_map: JSON.stringify({ failed: 0, running: 1 }), unit: "Hours" },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const { id } = await made.json();
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/models/m/${id}`);
    const panel = page.locator(".life-params");
    await expect(panel).toContainText(/Fit method\s*Maximum likelihood/);
    await expect(page.locator(".legendtext", { hasText: "Data (Nelson-Aalen)" })).toBeVisible();

    await page.locator(".plot-frame").first().hover();
    const svg = await saved(page, () => page.getByRole("button", { name: /probability plot as SVG/ }).click());
    for (const words of ["Shape β", "Scale η (hours)", "B10 life", "15 failed, 5 running", "Maximum likelihood", "points: Nelson-Aalen"]) expect(svg).toContain(words);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    await page.getByRole("link", { name: /Fit by probability plot/ }).click();
    await expect(page.getByText("as drawn by hand. No bounds on the B-lives.")).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Plotting position" })).toContainText("Median ranks (Benard)");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });

  test(`a diagram's parts multiply to its answer, and its picture holds every block (${width} px)`, async ({ page, request, problems }) => {
    const rbd = await postOk(request, "/api/rbds", { name: `Tutorial ${width} ${Date.now()}`, graph: SYSTEM });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/systems/b/${rbd.id}?tab=calc`);
    await page.getByLabel(/Running time/).first().fill("1000");
    await page.getByRole("button", { name: /^Calculate/ }).first().click();
    const parts = page.getByRole("region", { name: "Parts in series" });
    await expect(parts).toContainText("Parts in series at 1,000 hours");
    for (const row of [/Inlet valve\s*1 of 1\s*—\s*90\.48%/, /Feed pumps\s*1 of 2\s*60\.65%\s*84\.52%/, /Sensor 1, Sensor 2, Sensor 3\s*2 of 3\s*81\.87%\s*91\.33%/, /all multiplied\)\s*69\.85%/]) {
      await expect(parts).toContainText(row);
    }
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // From another tab: the picture is read off the canvas, which it opens.
    await page.getByRole("button", { name: "More actions" }).first().click();
    await expect(page.locator(".ovm-item:visible", { hasText: "Download as Python" })).toBeVisible();
    const png = await Promise.all([page.waitForEvent("download"), page.locator(".ovm-item:visible", { hasText: "Download picture (PNG)" }).click()]);
    expect(png[0].suggestedFilename()).toMatch(/^tutorial-.*\.png$/);
    await page.locator('.rbd-toolbar [aria-label="More"]').first().click();
    const svg = await saved(page, () => page.locator(".ovm-item:visible", { hasText: "Download picture (SVG)" }).click());
    for (const words of ["Inlet valve", "Feed pumps", "Sensor 1", "Sensor 2", "Sensor 3", "2oo3", ">In<", ">Out<", "times in hours"]) expect(svg).toContain(words);
    expect(svg).not.toMatch(/NaN|undefined/);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}
