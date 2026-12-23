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
    await expect(page.locator(".ft-result .result-summary .stat", { hasText: "Cost" }).first()).toContainText(/[\d$,]+–[\d$,]+ · 90% two-sided; known costs only/);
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
    await expect(whatif).toContainText("Failures avoided:");
    await choose(whatif.getByRole("combobox", { name: `What if: Grease deck spindles ${tag}` }), "drop");
    await expect(table.getByRole("columnheader", { name: "With your changes" })).toBeVisible({ timeout: 30_000 });
    await expect(whatif).toContainText("failure rate × 3 on average");
    await shot(page, `forecast-lines-whatif-${width}`);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    // The same lines on the Hours view.
    await page.getByRole("radiogroup", { name: "Show" }).getByRole("radio", { name: "Hours" }).click();
    await expect(page.locator(".ft-result .result-summary")).toContainText("known labour hours only");
    await shot(page, `forecast-lines-hours-${width}`);
    await expectHealthy(page, problems, { label: `forecast lines ${width}` });
  });
}

test("A first day before today is refused in words, with no figures under its dates; today brings them back", async ({ page, request, problems }) => {
  const top = await deck(request, `p${Date.now()}`);
  await open(page, `/forecasts/costs?from=position%3A${top.id}&root=${top.id}`);
  const figures = page.locator(".ft-result .result-summary");
  await expect(figures).toBeVisible({ timeout: 30_000 });
  const first = page.getByLabel("The window's first day");
  const now = await first.inputValue();
  await first.fill("2026-01-05");
  await expect(page.locator(".ft-result")).toContainText(/A forecast starts today \(.+\) or later: 5 Jan 2026 has passed/);
  await expect(figures).toHaveCount(0);
  await first.fill(now);
  await expect(figures).toBeVisible();
  await expectHealthy(page, problems, { label: "forecast from a past day", root: ".ft" });
});

test("A forecast starts on the workspace's day, not the device's", async ({ browser, request }) => {
  const top = await deck(request, `z${Date.now()}`);
  // A device whose day isn't the workspace's (UTC here): a day ahead from 10:00 UTC, a day behind before then.
  const now = new Date();
  const context = await browser.newContext({ timezoneId: now.getUTCHours() >= 10 ? "Pacific/Kiritimati" : "Etc/GMT+12" });
  const page = await context.newPage();
  await open(page, `/forecasts/costs?from=position%3A${top.id}&root=${top.id}`);
  await expect(page.locator(".ft-result .result-summary")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByLabel("The window's first day")).toHaveValue(
    `${now.getUTCDate()} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][now.getUTCMonth()]} ${now.getUTCFullYear()}`);
  await context.close();
});

test("the Hours forecast leads with the hours it runs: their total, bars by month and part months marked", async ({ page, request, problems }) => {
  const top = await deck(request, `o${Date.now()}`);
  await open(page, `/forecasts/hours?from=position%3A${top.id}&root=${top.id}`);
  const answer = page.locator(".ft-result .result-summary");
  await expect(answer.locator(".stat").first()).toContainText("Operating hours", { timeout: 30_000 });
  await expect(answer.locator(".stat").first()).toContainText(/\d+ h/);
  await expect(page.locator(".ft")).toContainText("The hours it runs");
  await expect(page.locator(".ft-result").getByRole("heading", { name: "Hours forecast" })).toHaveCount(0); // the page's title says it
  await expect(page.getByRole("img", { name: "Operating hours each month" }).or(page.locator('[aria-label="Operating hours each month"]')).first()).toBeVisible();
  // Twelve months from mid-month: the first and last rows both say what part of theirs the window covers.
  await expect(page.getByRole("button", { name: "By month" })).toHaveAttribute("aria-expanded", "true"); // open, for a year
  const rows = page.locator(".ft-result table").last().locator("tbody tr");
  await expect(rows).toHaveCount(new Date().getUTCDate() === 1 ? 12 : 13);
  if (new Date().getUTCDate() !== 1) {
    await expect(rows.first()).toContainText(/\(from \d+ \w+\)/);
    await expect(rows.last()).toContainText(/\(to \d+ \w+\)/);
  }
  // On a phone the hours are beside their month, and the month stays put when the rest is swiped across.
  await page.setViewportSize({ width: 400, height: 850 });
  const table = page.locator(".ft-periods table");
  await expect(table.getByRole("columnheader").nth(1)).toHaveText("Operating hours");
  const month = rows.nth(1).locator("td").first();
  await month.scrollIntoViewIfNeeded();
  await expect(rows.nth(1).locator("td").nth(1)).toBeInViewport({ ratio: 1 });
  const at = (await month.boundingBox()).x;
  await table.locator("xpath=..").evaluate((el) => { el.scrollLeft = el.scrollWidth; });
  expect(Math.abs((await month.boundingBox()).x - at)).toBeLessThan(1);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems, { label: "hours forecast", root: ".ft" });
});

for (const width of [1440, 400]) {
  test(`the menu's blank forecast opens on a position picked there (${width} px)`, async ({ page, request, problems }) => {
    const tag = `k${Date.now()}`;
    const top = await deck(request, tag);
    await page.setViewportSize({ width, height: 900 });
    await open(page, "/forecasts/hours");
    await page.getByRole("combobox", { name: "From a position in your assets" }).click();
    await page.getByRole("option", { name: new RegExp(`Spindle 2 ${tag}`) }).click();
    await expect(page).toHaveURL(new RegExp(`/forecasts/hours\\?from=position%3A[^&]+&root=${top.id}$`));
    await expect(page.locator(".ft-from")).toContainText(`Spindle 2 ${tag}`, { timeout: 30_000 });
    await expect(page.locator(".ft-result .result-summary")).toBeVisible();
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { label: `forecast from a picked position ${width}`, root: ".ft" });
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
  await expect(block).toContainText("Break-even, one doing", { timeout: 30_000 });
  await expect(block).not.toContainText("pays for itself");
  await expect(block).toContainText("A best interval needs a curve");
  await shot(page, "optimise-break-even-1440");
  await expectHealthy(page, problems, { label: "optimise break-even" });
});

test("a response on a position with no failure modes goes to its RCM tab to add one", async ({ page, request, problems }) => {
  const top = await postOk(request, `${M}/positions`, { name: `Bare drive ${Date.now()}` });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${top.id}&sel=${top.id}&tab=maintenance&addtask=${top.id}&respond=failure`);
  const form = page.getByRole("form", { name: "Add what's done if it fails" });
  await expect(form).toContainText("This position has no failure modes yet.", { timeout: 30_000 });
  await form.getByRole("link", { name: "Add one on its RCM tab" }).click();
  await expect(page).toHaveURL(new RegExp(`sel=${top.id}.*tab=rcm`));
  await expect(page.getByRole("tab", { name: "RCM", exact: true })).toHaveAttribute("aria-selected", "true", { timeout: 20_000 });
  await expectHealthy(page, problems, { label: "response with no failure modes" });
});

for (const width of [1440, 400]) {
  test(`the Spares forecast leads with the stock to hold, says 24 h a day and keeps its window (${width} px)`, async ({ page, request, problems }) => {
    const tag = `h${Date.now()}`;
    const top = await postOk(request, `${M}/positions`, { name: `Conveyor ${tag}` });
    for (const k of [1, 2, 3, 4]) {
      const p = await postOk(request, `${M}/positions`, { name: `Pulley ${k}`, parent_id: top.id, position_class: `Pulley bearing ${tag}` });
      await postOk(request, `${M}/positions/${p.id}/fit`, { new_item: { name: `Bearing ${k} ${tag}` }, on: "2026-06-02" });
      await postOk(request, `${M}/positions/${p.id}/models`, { model_id: "sample-model-bearings-weibull" });
    }
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/forecasts/spares?from=position%3A${top.id}&root=${top.id}`);
    const hold = page.locator(".ft-hold");
    // Named as the storeroom would, how many positions have it and its life model beside it.
    await expect(hold).toContainText(`Pulley bearing ${tag}`, { timeout: 30_000 });
    await expect(hold).toContainText("4 positions · ");
    await expect(hold).toContainText("For 12 months");
    for (const label of ["Hold", "Chance of enough", "With one fewer", "Failures expected"]) await expect(hold.getByText(label, { exact: true })).toBeVisible();
    // The stock to hold comes before the use it's read from.
    expect((await hold.boundingBox()).y).toBeLessThan((await page.getByText(/Nothing here is written back/).boundingBox()).y);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    // Nothing here has hours, costs or tasks: no columns of gaps for them.
    await expect(page.locator(".ft-lines").getByRole("columnheader")).toHaveText(["Task or failure", "Timesin 12 months", "Spares", "How it's counted"]);
    // A lead time is put where the stock is read: its number and unit first, then Calculate. The page's own window stays.
    await hold.getByLabel("Hold for", { exact: true }).fill("14");
    await choose(hold.getByRole("combobox", { name: "Unit of the time to hold for" }), "weeks");
    await expect(hold).toContainText("For 12 months");
    // The figure for the time before is dimmed and said to be the old one, so it isn't read as the new time's.
    await expect(hold.getByRole("status")).toHaveText("Inputs changed: Calculate again to update this answer.");
    await expect(hold.locator(".is-stale")).toContainText("For 12 months");
    await hold.getByRole("button", { name: "Calculate" }).click();
    await expect(hold).toContainText("For 14 weeks", { timeout: 30_000 });
    await expect(hold.locator(".is-stale")).toHaveCount(0);
    await expect(hold.getByRole("application", { name: "Chance of running out over 14 weeks, by how many are held" })).toBeVisible();
    await expect(page.getByLabel("Next", { exact: true })).toHaveValue("12");
    await hold.getByRole("button", { name: "Use the page's window" }).click();
    await expect(hold).toContainText("For 12 months");
    await page.getByLabel("Next", { exact: true }).fill("10");
    await expect(hold).toContainText("For 10 months", { timeout: 30_000 });
    await expect(page.getByText(/counted at 24 h a day: no duty is set/)).toBeVisible();
    // How the lives run is said beside the lead time too, with the same way to change it.
    await expect(hold).toContainText("All the time, 24 h a day (no duty set)");
    await hold.getByRole("link", { name: "Set a duty in Operations" }).click();
    await expect(page.getByText("No operating plan here or above it.")).toBeVisible({ timeout: 20_000 });
    await page.goBack();
    await expect(page.getByLabel("Next", { exact: true })).toHaveValue("10", { timeout: 30_000 });
    await expectHealthy(page, problems, { label: "spares forecast" });
  });
}
