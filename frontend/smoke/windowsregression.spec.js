// Failures found at inspections on two routes, in kilometres: the regression gives its ratio from each side, its own
// test of proportional hazards answers where the usual one can't, the models that need exact ages say what to use
// instead, and the unit is spelled one way on the dataset, its comparison and its model.
import { test, expect, open, expectHealthy } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
// 24 coastal boxes found cracked from 200,000 km, 24 inland ones a third later; three of each still running.
const rows = ["coastal", "inland"].flatMap((route, r) => Array.from({ length: 24 }, (_, i) => {
  const seen = Math.round((200000 + 18000 * i + 3000 * ((i * 7) % 5)) * (r ? 1.35 : 1));
  return `${route},${seen},${i > 20 ? "" : seen + 60000}`;
}));

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a regression on inspection windows reads from both sides at ${width} px`, async ({ page, request, problems }) => {
    const name = `Smoke windows ${width}`;
    const file = { name: "windows.csv", mimeType: "text/csv", buffer: Buffer.from(["route,km_last_clear,km_found_cracked", ...rows].join("\n")) };
    const made = await (await request.post("/api/datasets", { multipart: { name, file } })).json();
    const ds = made.id || made.dataset.id;
    const model = await (await request.post("/api/models", { multipart: {
      name, dataset_id: ds, distribution: "weibull_ph", xl: "km_last_clear", xr: "km_found_cracked", z: "route", unit: "Kilometres" } })).json();
    await page.setViewportSize({ width, height });
    const flat = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);

    await open(page, `/models/m/${model.id}?tab=effects`);
    const each = page.locator(".mf-effects-words li");
    await expect(each).toHaveCount(2);
    await expect(each.nth(0)).toContainText("route = inland vs coastal: hazard ratio 0.");
    await expect(each.nth(1)).toContainText(/route = coastal vs inland: hazard ratio [1-9]/);
    // What the ratios mean: each route's curve, over its own windows.
    const curves = page.locator(".mf-plot-card", { hasText: "Reliability by route" });
    await expect(curves.locator(".scatterlayer .trace")).toHaveCount(4, { timeout: 30_000 });
    await flat();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/windows-effects-${width}.png` });

    await open(page, `/models/m/${model.id}?tab=diagnostics`);
    const card = page.locator(".validation-card", { hasText: "Does the model hold?" });
    const p = (await card.locator(".vval").first().innerText()).trim();
    expect(p).toMatch(/^p [=<] 0\.\d+$/);
    await expect(page.locator("tr", { hasText: "Hazards stay proportional over time" }).first()).toContainText(p.replace(/^p = /, ""));
    await expect(page.getByRole("region", { name: "Does each group's curve follow its data?" })).toContainText(/Largest gap: [\d.]+ percentage points, (coastal|inland) at/);
    // The plots that need exact ages are one line, not three empty cards.
    await expect(page.locator(".mf-check")).toHaveCount(2);
    await expect(page.locator(".rg-residuals")).toContainText("Residual plots (Schoenfeld, martingale, deviance).");
    await flat();

    await open(page, `/data/${ds}?compare=route&run=1`);
    await expect(page.locator("main")).toContainText(/Failed by [\d,]+ kilometres/);
    await expect(page.locator("main")).not.toContainText("kilometers");
    // Both groups had nearly all failed by the last age they share: one click compares where half had.
    await page.getByRole("button", { name: /^Compare at [\d,]+ kilometres, where half had failed$/ }).click();
    await expect(page.getByTestId("cg-window")).toContainText("as you set it");
    await page.getByRole("button", { name: "As far as every group has data" }).click();
    await expect(page.getByTestId("cg-window")).toContainText("set automatically");
    await flat();
    await expectHealthy(page, problems, { label: "regression on windows" });
    await request.delete(`/api/models/${model.id}`);
    await request.delete(`/api/datasets/${ds}`);
  });
}
