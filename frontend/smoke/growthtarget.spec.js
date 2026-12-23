// A growth plan from Test planning, saved, then a growth test's own failures beside it: the MTBF against time, when
// it gets to a target, and both curves on one chart. At 1440 and 400 px, nothing scrolls sideways.
import { test, expect, open, expectHealthy } from "./health.js";

const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const HOURS = [22, 60, 105, 171, 260, 338, 451, 590, 743, 921, 1130, 1398];

for (const width of [1440, 400]) {
  test(`a growth plan, and a test beside it (${width} px)`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, "/strategy/test-planning/growth");
    const answer = page.getByTestId("plan-answer").filter({ visible: true });
    await expect(answer).toContainText("Reaches 100 hours at");
    await expect(answer).toContainText("849 hours");
    for (const [field, v] of [["First phase, test time", "200"], ["Average MTBF in it", "120"], ["Growth rate", "0.35"]]) {
      await page.getByRole("spinbutton", { name: field }).fill(v);
    }
    await page.getByRole("spinbutton", { name: "Target MTBF" }).fill("");
    await expect(page.locator(".strategy-tool:visible")).toContainText("Needs a target MTBF.");
    await page.getByRole("spinbutton", { name: "Target MTBF" }).fill("400");
    await expect(answer).toContainText("Reaches 400 hours at");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    const plan = `Growth plan ${width} ${Date.now()}`;
    await page.getByRole("textbox", { name: "Name to save it under" }).fill(plan);
    await page.getByRole("button", { name: "Save as a model" }).click();
    await expect(page.getByRole("heading", { name: plan, level: 1 })).toBeVisible({ timeout: 30_000 });
    // It opens on the target it was planned for.
    await expect(page.getByLabel("MTBF to reach")).toHaveValue("400");
    await expect(page.locator(".rec-plan-side:visible")).toContainText("Reaches 400 hours at");
    await expect(page.locator(".rec-plan-side:visible")).toContainText("1,820 hours");

    const res = await request.post("/api/recurrent/models", {
      multipart: { name: `Growth test ${width}`, x: "hours", one_stream: "true", model: "crow_amsaa", unit: "Hours", record_end: "1500",
        file: { name: "test.csv", mimeType: "text/csv", buffer: Buffer.from(["failure,hours", ...HOURS.map((h, i) => `F${i + 1},${h}`)].join("\n")) } },
    });
    expect(res.ok(), await res.text()).toBeTruthy();
    const { id } = await res.json();
    await open(page, `/models/recurrent/${id}?tab=calc`);
    await page.getByRole("spinbutton", { name: "Evaluate at t (hours)" }).fill("1234");
    await page.getByRole("tab", { name: "Plan ahead" }).click();
    const side = page.locator(".rec-plan-side:visible");
    await page.getByLabel("MTBF to reach").fill("300");
    await expect(side).toContainText("Reaches 300 hours at");
    await expect(side).toContainText("More test time than the data");
    await page.getByRole("combobox", { name: /Beside another model/ }).click();
    await page.getByRole("option", { name: plan }).click();
    await expect(page.locator(".rec-plan-panel:visible").getByRole("row", { name: /^MTBF at 1,500 hours 200 hours 374 hours$/ })).toBeVisible();
    await expect(page.locator(".mf-plot-card:visible")).toContainText(plan);
    await expect(page).toHaveURL(/mtbf_target=300/);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { chart: true });
    // What was typed in the Calculator is still there.
    await page.getByRole("tab", { name: "Calculator" }).click();
    await expect(page.getByRole("spinbutton", { name: "Evaluate at t (hours)" })).toHaveValue("1234");
  });
}
