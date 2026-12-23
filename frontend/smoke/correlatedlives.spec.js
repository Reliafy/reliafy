// Correlated lives (a seal and a bearing on each pump): the times come first and are named in the
// answer, stay with the model when it's saved and in its address, the chart switches between both
// surviving, both failing and a dot for each unit, and a shared page shows the figures with nothing to
// type. At 1440 and 400 px, nothing scrolls sideways.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }); };
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// Two lives that share a pump's duty: a common wear rate makes them last, or fail early, together.
function pumpsCsv() {
  let seed = 11;
  const rand = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const rows = ["pump,seal_hours,bearing_hours"];
  for (let i = 1; i <= 120; i += 1) {
    const duty = 0.6 + rand();
    const life = (eta, beta) => Math.round((eta / duty) * (-Math.log(1 - rand())) ** (1 / beta));
    rows.push(`P-${i},${life(6000, 2.6)},${life(9000, 2.8)}`);
  }
  return rows.join("\n");
}

for (const width of [1440, 400]) {
  test(`fit two lives together, ask at 4,000 hours, and keep the answer (${width} px)`, async ({ page, request, problems }) => {
    const ds = await postOk(request, "/api/datasets/paste", { name: `Pump lives ${width} ${Date.now()}`, content: pumpsCsv() });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/models/new?dataset=${ds.id}`);
    await page.getByRole("button", { name: "Looks right" }).click();
    await page.locator('[data-wt="fit-run"]').click();

    // Opens on each life's own B10, the times in the answer.
    const seal = page.getByLabel("Time for seal_hours (hours)");
    const bearing = page.getByLabel("Time for bearing_hours (hours)");
    await expect(seal).toBeVisible({ timeout: 30_000 });
    const answer = page.getByLabel("Result", { exact: true });
    await expect(answer).toContainText(/Both fail by [\d,.]+ and [\d,.]+ hours/);
    await seal.fill("4000");
    await bearing.fill("4000");
    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(answer).toContainText("Both survive to 4,000 hours");
    await expect(answer).toContainText("Both fail by 4,000 hours");
    await expect(answer).toContainText("Both fail, if unrelated");
    // Beside the model's chance, what the data show (no life here is still running), and what the copula ties.
    await expect(page.getByRole("row", { name: /^Both failed \d+ of 120 [\d.]+%$/ })).toBeVisible();
    await expect(page.getByText("The link between them")).toBeVisible();
    await expect(page.getByText(/^(long lives|early failures|evenly|at both ends)/).first()).toBeVisible();
    // The times stay through another tab, before anything is saved.
    await page.getByRole("tab", { name: "Model characteristics" }).click();
    await expect(page.getByText(/link strongest: /)).toBeVisible();
    await page.getByRole("tab", { name: "Joint reliability" }).click();
    await expect(seal).toHaveValue("4,000");
    await expect(answer).toContainText("Both fail by 4,000 hours");

    // The three charts.
    const card = page.locator(".mf-plot-card");
    await page.getByRole("radio", { name: "Both fail" }).click();
    await expect(card).toContainText("Every life failed by the same time");
    await page.getByRole("radio", { name: "Each unit" }).click();
    await expect(card).toContainText("One life against another, a dot for each unit");
    await expect(card).toContainText("90% if the lives were unrelated");
    await shot(page, `correlated-units-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // Saved: the page opens on the times asked, and its address holds them.
    await page.getByRole("button", { name: "Save this model" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox").fill(`Seal and bearing ${width}`);
    await dialog.getByRole("button", { name: /^Save/ }).click();
    await expect(page).toHaveURL(/\/models\/m\/[^?]+\?.*at=4000/);
    await expect(seal).toHaveValue("4,000");
    await expect(answer).toContainText("Both fail by 4,000 hours");
    // The script answers them too.
    const script = page.waitForEvent("download");
    await page.getByRole("button", { name: "More actions" }).click();
    await page.locator(".ovm-item", { hasText: "Download as Python" }).click();
    expect((await script).url()).toBeTruthy();
    const id = page.url().match(/\/models\/m\/([^?]+)/)[1];

    // An address with a time for each life opens on them.
    await open(page, `/models/m/${id}?at=1000,2000`);
    await expect(answer).toContainText("Both fail by 1,000 and 2,000 hours");

    // Search finds it by what it is, not only by its name.
    const found = await (await request.get("/api/search?q=correlated%20lives")).json();
    expect(JSON.stringify(found)).toContain(id);

    // Lives that don't move together are a row of the comparison, and the Data tab has every parameter.
    await page.getByRole("tab", { name: "Model characteristics" }).click();
    await expect(page.getByRole("row", { name: /None: lives unrelated/ })).toBeVisible();
    await shot(page, `correlated-characteristics-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.getByRole("tab", { name: "Data", exact: true }).click();
    await expect(page.getByRole("row", { name: /^bearing_hours beta/ })).toBeVisible();
    await expect(page.getByRole("row", { name: /^copula / })).toBeVisible();

    // Shared: the figures, and nothing to type.
    const link = await postOk(request, "/api/public-links", { collection: "models", artifact_id: id });
    await open(page, `/p/${link.token}`);
    await expect(answer).toContainText(/Both fail by [\d,.]+ and [\d,.]+ hours/);
    await expect(page.getByLabel("Time for seal_hours (hours)")).toHaveCount(0);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}
