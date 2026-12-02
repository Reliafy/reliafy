// Open in › from a position with several tasks (forecast plan step 2, Nov 2026): the quick forecast
// tool shows the records as lines by owner, no form. Each task's line is certain; each failure mode's
// corrective line is worked out, with a range; the total is the known total, and "Not counted" lists
// every gap with where to fix it (a failure mode with no cost of a failure, a check with no P-F
// interval). At 400 px nothing scrolls sideways.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function deck(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const patch = async (path, data) => expect((await request.patch(path, { data })).ok()).toBeTruthy();
  const top = await post(`${M}/positions`, { name: `Cutting deck ${tag}` });
  expect((await request.put(`${M}/positions/${top.id}/operating-plan`, {
    data: { plan: { background: { kind: "rate", amount: 12, per: "week" } }, from: "2025-01-01" } })).ok()).toBeTruthy();
  const meter = await post(`${M}/positions/${top.id}/points`, { name: "Hour meter", kind: "counter", unit: "hours" });
  await post(`${M}/points/${meter.id}/readings`, { value: 0, on: "2025-06-02" });
  await post(`${M}/points/${meter.id}/readings`, { value: 900 });
  const modes = [];
  for (const k of [1, 2, 3]) {
    const p = await post(`${M}/positions`, { name: `Spindle ${k} ${tag}`, parent_id: top.id });
    await post(`${M}/positions/${p.id}/fit`, { new_item: { name: `Bearing ${k} ${tag}` }, on: "2025-06-02" });
    const fm = await post(`${M}/positions/${p.id}/failure-modes`, { text: "Spindle bearing worn out" });
    if (k !== 3) await patch(`${M}/failure-modes/${fm.id}`, { failure_cost: 900 });
    await post(`${M}/positions/${p.id}/models`, { model_id: "sample-model-bearings-weibull", failure_mode_ids: [fm.id] });
    modes.push(fm.id);
  }
  const grease = await post(`${M}/positions/${top.id}/tasks`, { name: `Grease deck spindles ${tag}`, interval: 50, unit: "hours" });
  await patch(`${M}/tasks/${grease.id}`, { cost: 18, resources: { labour: [{ trade: "Fitter", people: 1, hours: 0.2 }] } });
  // Greasing keeps the bearings on their life: × 3 if it isn't done (assumed).
  await patch(`${M}/tasks/${grease.id}`, { support: { failure_mode_ids: [], impact: { form: "hazard_ratio", k: 3 } } });
  const check = await post(`${M}/positions/${top.id}/tasks`, { name: `Inspect bearings for play ${tag}`, interval: 100,
    unit: "hours", outcome: "on_condition", failure_mode_ids: modes });
  await patch(`${M}/tasks/${check.id}`, { cost: 22.5, resources: { labour: [{ trade: "Fitter", people: 1, hours: 0.3 }] } });
  return { ...top, grease: grease.id };
}

for (const width of [1440, 400]) {
  test(`Open in › from a position: lines by owner, gaps listed (${width} px)`, async ({ page, request, problems }) => {
    const tag = `l${Date.now()}`;
    const top = await deck(request, tag);
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/forecasts/costs?from=position%3A${top.id}&root=${top.id}`);
    await expect(page.locator(".ft-from")).toContainText(`Cutting deck ${tag}`);
    const table = page.locator(".ft-lines");
    await expect(table).toContainText(`Grease deck spindles ${tag}`, { timeout: 30_000 });
    await expect(table).toContainText(`Inspect bearings for play ${tag}`);
    await expect(table).toContainText("Corrective: after a failure");
    // #993's words for how each figure is counted (not "Certain" / "Worked out").
    await expect(table).toContainText("From the schedule");
    await expect(table).toContainText("From the life model");
    await expect(page.locator(".ft-result .rs-sentence")).toContainText(/known costs \([\d$,]+ to [\d$,]+, 90% two-sided\) expected in the next 12 months/);
    const gaps = page.getByRole("region", { name: "Not counted" });
    await expect(gaps).toContainText("no response if it fails");
    await expect(gaps).toContainText("no P-F interval");
    // No life or age form: the records are the inputs (the window's dates and length, #983, are the only boxes).
    await expect(page.locator("#ft-life")).toHaveCount(0);
    await expect(page.getByRole("textbox", { name: "Age now" })).toHaveCount(0);
    await shot(page, `forecast-lines-costs-${width}`);
    // A supporting task: its worth, and a what-if (not done) in a column beside the plan as recorded.
    const whatif = page.getByRole("region", { name: "Supporting tasks: what if" });
    await expect(whatif).toContainText(`Grease deck spindles ${tag}`);
    await expect(whatif).toContainText("Worth: avoids about");
    await choose(whatif.getByRole("combobox", { name: `What if: Grease deck spindles ${tag}` }), "drop");
    await expect(table.getByRole("columnheader", { name: "With your changes" })).toBeVisible({ timeout: 30_000 });
    await expect(whatif).toContainText("failure rate × 3 on average");
    await shot(page, `forecast-lines-whatif-${width}`);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    // The same lines on the Hours view.
    await page.getByRole("radiogroup", { name: "Show" }).getByRole("radio", { name: "Hours" }).click();
    await expect(page.locator(".ft-result .rs-sentence")).toContainText("known hours");
    await shot(page, `forecast-lines-hours-${width}`);
    await expectHealthy(page, problems, { label: `forecast lines ${width}` });
  });
}

test("Not counted · Add opens what's done if it fails on the Maintenance tab; recorded, the failure line counts its hours", async ({ page, request, problems }) => {
  const tag = `r${Date.now()}`;
  const top = await deck(request, tag);
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/forecasts/hours?from=position%3A${top.id}&root=${top.id}`);
  const gaps = page.getByRole("region", { name: "Not counted" });
  await expect(gaps).toContainText("no response if it fails", { timeout: 30_000 });
  await gaps.getByRole("listitem").filter({ hasText: "no response if it fails" }).first().getByRole("link", { name: "Add" }).click();
  // What's done if it fails is a task on the Maintenance tab: the link opens the form to add it there.
  await expect(page).toHaveURL(/tab=maintenance.*respond=failure|respond=failure.*tab=maintenance/);
  const form = page.getByRole("form", { name: "Add what's done if it fails" });
  await expect(form).toBeVisible({ timeout: 30_000 });
  await expect(form).toContainText("Corrective: on failure");
  await form.getByLabel("What's done").fill("Replace the spindle");
  await form.getByRole("button", { name: "Labour" }).click();
  await form.getByRole("spinbutton", { name: "Hours" }).fill("4");
  await form.getByRole("button", { name: "Cost", exact: true }).click();
  await form.getByRole("spinbutton", { name: /Each time/ }).fill("900");
  await form.getByRole("button", { name: "Add", exact: true }).click();
  // Saved: a task raised by the failure, under its position, with its extras under it.
  const task = page.locator(".tp-row", { has: page.locator(".tp-nm", { hasText: "Replace the spindle" }) }).first();
  await expect(task).toContainText("Corrective: on failure", { timeout: 15_000 });
  await shot(page, "maintenance-if-it-fails-1440");
  await open(page, `/forecasts/hours?from=position%3A${top.id}&root=${top.id}`);
  const table = page.locator(".ft-lines");
  await expect(table).toContainText("Corrective: after a failure", { timeout: 30_000 });
  await expect(table.locator("tr", { hasText: "Corrective" }).first()).toContainText(" h");
  await expectHealthy(page, problems, { label: "if it fails anyway" });
});

test("Optimise… on a supporting task gives its break-even, not an interval", async ({ page, request, problems }) => {
  const tag = `b${Date.now()}`;
  const top = await deck(request, tag);
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${top.id}&sel=${top.id}&tab=maintenance&optimise=${top.grease}&on=${top.id}`);
  const block = page.getByRole("region", { name: "Keeps it on its life: break-even" });
  await expect(block).toContainText("It pays for itself if one doing costs less than", { timeout: 30_000 });
  await expect(block).toContainText("Break-even, one doing");
  await expect(block).toContainText("A best interval needs a curve");
  await shot(page, "optimise-break-even-1440");
  await expectHealthy(page, problems, { label: "optimise break-even" });
});
