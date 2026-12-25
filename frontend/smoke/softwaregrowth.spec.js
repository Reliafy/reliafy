// A software growth model beside the others fitted to the same defects: the faults each leaves on its
// front page, the release time by each with the testing still to do in weeks, and "Fit another model",
// which starts from the same end of test. At 1440 and 400 px, nothing scrolls sideways.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }); };
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// 85 defects of a Goel-Okumoto process (103 in all, found at 0.0022 an hour) over 800 hours of testing.
function defectsCsv() {
  let seed = 20000;
  const rand = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const b = 0.0022;
  const times = Array.from({ length: 85 }, () => -Math.log(1 - rand() * (1 - Math.exp(-b * 800))) / b).sort((p, q) => p - q);
  return ["defect,test_hours", ...times.map((t, i) => `D${i + 1},${t.toFixed(1)}`)].join("\n");
}

for (const width of [1440, 400]) {
  test(`faults left and release time by each growth model, and a refit (${width} px)`, async ({ page, request, problems }) => {
    const ds = await postOk(request, "/api/datasets/paste", { name: `Firmware ${width} ${Date.now()}`, content: defectsCsv() });
    const res = await request.post("/api/recurrent/models", {
      multipart: { name: `Firmware growth ${width}`, dataset_id: ds.id, x: "test_hours", one_stream: "true",
                   model: "goel_okumoto", unit: "Hours", record_end: "800" },
    });
    expect(res.ok(), await res.text()).toBeTruthy();
    const { id } = await res.json();
    await page.setViewportSize({ width, height: 900 });

    await open(page, `/models/recurrent/${id}`);
    const models = page.locator(".mf-main table", { hasText: "Faults left" });
    await expect(models.getByRole("row", { name: /^Yamada delayed S-shaped [\d.,]+ [\d.,]+ [\d.,]+$/ })).toBeVisible();
    // An inflection S fits these better and better without end, so it has no number of faults to give.
    await expect(models.getByRole("row", { name: /^Inflection S-shaped — no best fit on this data —$/ })).toBeVisible();
    await expect(models.getByRole("row", { name: /^Musa-Okumoto [\d.,]+ no total —$/ })).toBeVisible();
    await expect(models.getByRole("row", { name: /this model/ })).toContainText("Goel-Okumoto");
    // The curve goes on to where 95% are found, and to 99% once that's asked for.
    await expect(page.locator(".rec-growth-plot")).toContainText("95% found");
    await expect(page.locator(".rec-growth-plot")).toContainText("End of test");
    await shot(page, `software-growth-${width}`);
    await page.getByRole("radio", { name: "99% found" }).click();
    await expect(page.locator(".rec-growth-plot")).toContainText("99% found");
    await expect(page.locator(".life-card", { hasText: "More testing for 99%" })).toContainText("90% two-sided");
    await expect(models).toContainText("99% found by");
    await page.getByRole("radio", { name: "95% found" }).click();
    await expect(page.locator(".life-card", { hasText: "More testing for 95%" })).toContainText("90% two-sided");
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // Calculated from the address: weeks, what waiting saves, and each other model's time.
    await open(page, `/models/recurrent/${id}?tab=release&testing=62.5&fixing=300&in_use=4000&week=40`);
    const side = page.locator(".rec-plan-side");
    await expect(side).toContainText(/[\d.]+ weeks \([\d.]+–[\d.]+\), at 40 hours a week/);
    await expect(side).toContainText("Less than releasing now");
    await expect(side.getByRole("row", { name: /^Yamada delayed S-shaped/ })).toContainText("hours");
    await shot(page, `software-release-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // Another model, from the same data read the same way and the same end of test.
    await page.getByRole("button", { name: "More actions" }).first().click();
    await page.locator(".ovm-item", { hasText: "Fit another model" }).click();
    await expect(page.getByRole("textbox", { name: "When the record ended", exact: true }).or(page.getByRole("spinbutton", { name: "When the record ended", exact: true }))).toHaveValue("800");
    await expect(page.locator('[data-wt="reading-summary"]')).toContainText("none: every row is one stream");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}
