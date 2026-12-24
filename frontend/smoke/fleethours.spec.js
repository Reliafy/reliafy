// A fleet's hours and km (Dec 2026). A built truck's mission says when it took its parts as
// new for want of an age, on the figure; Enter readings… takes one meter for the whole truck and the
// answer is worked out again. And a life in km is laid on dates by the duty's km: the Spares forecast
// counts it, and lives with no km a day are one line, not one each.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const life = async (request, name, unit, alpha, beta) => {
  const out = await postOk(request, "/api/import/models", { name, distribution: "weibull", unit,
    params: [{ name: "alpha", value: alpha }, { name: "beta", value: beta }] });
  return out.id || out.model.id;
};

for (const width of [1440, 400]) {
  test(`a truck's missing hours, said by the figure and entered there (${width} px)`, async ({ page, request, problems }) => {
    const tag = `fh${Date.now()}`;
    const truck = await postOk(request, `${M}/products`, { name: `Haul truck ${tag}`, part_number: tag, rev: "A" });
    for (const [name, alpha, beta] of [["Engine", 14000, 1.8], ["Transmission", 10000, 2.4]]) {
      const p = await postOk(request, `${M}/positions`, { name, parent_id: truck.id });
      await postOk(request, `${M}/positions/${p.id}/models`, { model_type: "model", model_id: await life(request, `${name} life ${tag}`, "Hours", alpha, beta) });
    }
    await postOk(request, `${M}/positions/${truck.id}/missions`, { name: "Next week", tree: true, setup: { clock: "operating", from: "new" }, length: { value: 140, unit: "hours" } });
    const built = await postOk(request, `${M}/products/${truck.id}/build`, { serial: "HT-01", date_unknown: true, dry_run: false });
    const top = built.top_position_id;
    const { rbds } = await (await request.get("/api/rbds")).json();
    const rbd = rbds.find((r) => r.name.includes(tag) && r.name.includes("HT-01"));
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/asset-register/explorer?root=${top}&sel=${top}&arrange=positions&tab=missions&mission=${rbd.id}:mission&on=${top}`);
    const card = page.locator(".mission-card", { hasText: "Chance of completing" });
    await expect(card).toContainText("No ages recorded: worked out from new", { timeout: 30_000 });
    await page.getByRole("button", { name: "Enter readings…" }).first().click();
    const form = page.getByRole("form", { name: "Enter readings" });
    // One box for the whole truck first, then one for each part.
    await expect(form).toContainText("One meter for every part with no counter of its own.");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("textbox").first().fill("8000");
    await form.getByRole("button", { name: "Save readings" }).click();
    // By hand: exp((8000/14000)^1.8 - (8140/14000)^1.8 + (8000/10000)^2.4 - (8140/10000)^2.4) = 96.42%.
    await expect(card).toContainText("96.4", { timeout: 30_000 });
    await expect(card).not.toContainText("No ages recorded");
    await expect(page.getByText("8,000 hours, from its Hour meter").first()).toBeVisible();
    // Which part it comes from, as bars, and how it's worked out folded to a line.
    await expect(page.getByRole("application", { name: /^Each part's share of the chance of not completing/ })).toBeVisible();
    const how = page.getByRole("button", { name: "How it's worked out" });
    await expect(how).toContainText("1 phase, from today's ages");
    await how.click();
    // The answers come over the set-up they're from, the wiring said once under them, and every phase fits.
    const y = async (name) => (await page.getByRole("heading", { name, exact: true }).first().boundingBox()).y;
    expect(await y("Answers")).toBeLessThan(await y("Set-up"));
    await expect(page.getByText(/^Its blocks were placed in series/)).toHaveCount(1);
    await expect(page.getByText("Check the wiring:")).toHaveCount(0);
    expect(await page.locator(".mission-phase-scroll").evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
    // Flown as today it keeps no figure: it isn't said to be waiting to be worked out.
    if (width > 720) await expect(page.getByText("1 mission here · worked out as today when opened")).toBeVisible();
    await expectHealthy(page, problems);
    if (width < 720) return;

    // The design's mission: the truck's own row first, the from-new one after it, and a new mission as today.
    await open(page, `/products/${truck.id}`);
    await page.getByRole("tab", { name: "Missions" }).click();
    await page.getByText("Next week", { exact: true }).first().click();
    const rows = page.locator(".mission-sec", { hasText: "Built items" }).getByRole("row");
    await expect(rows.nth(1)).toContainText("HT-01", { timeout: 30_000 });
    await expect(rows.nth(1)).toContainText("96.4");
    await expect(rows.nth(2)).toContainText("The design");
    // Escape closes the help that's open over the table, and the mission it's in on the next press.
    const what = page.getByRole("button", { name: "About weakest part, its share" });
    await what.click();
    await expect(page.locator(".mission-pane .tip-text")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(".mission-pane .tip-text")).toHaveCount(0);
    await expect(page.locator(".mission-pane")).toBeVisible();
    // Back in the list, its items' own figure, not the design's from-new one.
    await page.locator(".mission-pane").getByRole("button", { name: width === 400 ? /Back/ : /^Close/ }).first().click();
    await expect(page.locator(".tp-table, .tp").getByText("96.4", { exact: false }).first()).toBeVisible();
    await page.getByText("Next week", { exact: true }).first().click();
    // The design's own answers are folded to its figure under them.
    const folded = page.getByRole("button", { name: /^Answers for the design/ });
    await expect(folded).toContainText("from new", { timeout: 30_000 });
    await folded.click();
    await expect(page.locator(".mission-answers.is-quiet")).toBeVisible();
    await page.getByRole("button", { name: /^New mission on/ }).first().click();
    await expect(page.locator(".mission-new").getByRole("radio", { name: "As today" })).toBeChecked({ timeout: 15_000 });
    await expect(page.locator(".mission-new")).toContainText("The item built from it, HT-01, gets this mission too, from its own ages.");
    await expectHealthy(page, problems);
  });
}

test("a part with nothing fitted says what would give it an age", async ({ page, request }) => {
  const tag = `an${Date.now()}`;
  const set = await postOk(request, `${M}/positions`, { name: `Pump set ${tag}` });
  const pump = await postOk(request, `${M}/positions`, { name: `Pump ${tag}`, parent_id: set.id });
  await postOk(request, `${M}/positions/${pump.id}/models`, { model_type: "model", model_id: await life(request, `Pump life ${tag}`, "Hours", 8000, 2) });
  const at = `/asset-register/explorer?root=${set.id}&sel=${pump.id}&arrange=positions&tab=summary`;
  await open(page, at);
  await expect(page.getByText("Age now: No age yet: add a counter in hours with its reading, here or on what it's inside, or fit an item here.")).toBeVisible({ timeout: 30_000 });
  const point = await postOk(request, `${M}/positions/${set.id}/points`, { name: "Hour meter", kind: "counter", unit: "hours", source: "manual" });
  await open(page, at);
  await expect(page.getByText(`Age now: No age yet: enter a reading for Hour meter on Pump set ${tag}, or fit an item here.`)).toBeVisible({ timeout: 30_000 });
  await postOk(request, `${M}/points/${point.id}/readings`, { value: 2000 });
  await open(page, at);
  await expect(page.getByText(/^Age now: 2,000 hours, from Hour meter/)).toBeVisible({ timeout: 30_000 });
});

test("a life in km: spares by the duty's km a week, and one line where nothing says how fast it adds up", async ({ page, request, problems }) => {
  const tag = `km${Date.now()}`;
  const fleet = await postOk(request, `${M}/positions`, { name: `Class fleet ${tag}` });
  const model = await life(request, `Door engine life ${tag}`, "Kilometres", 900000, 2.2);
  for (let n = 1; n <= 5; n += 1) {
    const p = await postOk(request, `${M}/positions`, { name: `Door engine D0${n} ${tag}`, parent_id: fleet.id, position_class: `Door engine ${tag}` });
    await postOk(request, `${M}/positions/${p.id}/fit`, { new_item: { name: `Engine ${n} ${tag}` }, on: "2024-11-05" });
    await postOk(request, `${M}/positions/${p.id}/models`, { model_type: "model", model_id: model });
  }
  const spares = `/forecasts/spares?from=position%3A${fleet.id}&root=${fleet.id}`;
  await open(page, spares);
  const gaps = page.getByRole("region", { name: "Not counted" });
  await expect(gaps.getByRole("listitem")).toHaveCount(1, { timeout: 30_000 });
  await expect(gaps).toContainText(`5 positions (Door engine D01 ${tag} and 4 more)`);
  await expect(gaps).toContainText("Set a duty in km per day");
  await expect(page.locator(".ft-result .stat", { hasText: "Spares" })).toContainText("Not known");
  // The fleet's km a week, on the top position: every engine takes it.
  expect((await request.put(`${M}/positions/${fleet.id}/operating-plan`, {
    data: { plan: { background: { kind: "continuous" }, meters: [{ meter: "km", amount: 3220, per: "week" }] } } })).ok()).toBeTruthy();
  await open(page, spares);
  await expect(page.locator(".ft-lines")).toContainText("5 positions", { timeout: 30_000 });
  await expect(page.locator(".ft-result")).toContainText("Km from the operating plan (All the time; about 3,220 km a week");
  await expect(page.locator(".ft-result .stat", { hasText: "Like items to replace failures" })).toContainText("90% two-sided");
  await expect(gaps).not.toContainText("5 positions");
  // A chart of the failures each month, and the months themselves, open for a year: the failures first, then the
  // km, never the hours.
  await expect(page.getByRole("application", { name: /Failures expected each month/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "By month" })).toHaveAttribute("aria-expanded", "true");
  const months = page.locator("table", { has: page.getByRole("columnheader", { name: "Distance, each" }) });
  await expect(months.getByRole("columnheader")).toHaveText(["Month", "Failures", "Distance, each"]);
  await expect(months.locator("tfoot")).toContainText("km");
  // A window from later on: cut out of the forecast from today, the old answer put away while it's worked out.
  const like = page.locator(".ft-result .stat", { hasText: "Like items to replace failures" });
  const later = new Date(Date.now() + 200 * 86400000).toISOString().slice(0, 10);
  await page.getByLabel("The window's first day").fill(later);
  await expect(page.locator(".ft-result")).toContainText("counting only what falls inside it", { timeout: 30_000 });
  const cut = Number((await like.locator(".v").innerText()).replace(/[^\d.]/g, ""));
  await page.getByRole("checkbox", { name: "Take every item fitted today as working when the window starts" }).check();
  await expect(page.locator(".ft-result")).toContainText("taken to be working then", { timeout: 30_000 });
  expect(Number((await like.locator(".v").innerText()).replace(/[^\d.]/g, ""))).toBeGreaterThan(cut);
  // What if the timetable changed: the km a week can be tried there.
  await page.getByLabel("The window's first day").fill(new Date().toISOString().slice(0, 10));
  await page.getByText("Operating plan: what if", { exact: true }).click();
  await page.getByRole("textbox", { name: "How much" }).or(page.getByRole("spinbutton", { name: "How much" })).fill("4000");
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("row", { name: /Distance, each/ }).first()).toContainText("+", { timeout: 30_000 });
  // The class of those positions: which life they carry, and the way to that forecast.
  await open(page, `/forecasts?class=${encodeURIComponent(`Door engine ${tag}`)}`);
  const card = page.locator(".class-forecast-open");
  await expect(card).toContainText("5 of 5 positions", { timeout: 30_000 });
  await card.getByRole("link", { name: "Failures and spares" }).click();
  await expect(page).toHaveURL(new RegExp(`/forecasts/spares\\?from=position:${fleet.id}`));
  await expect(page.locator(".ft-lines")).toContainText("5 positions", { timeout: 30_000 });
  await expectHealthy(page, problems);
});

test("a use a week with nothing said of when it runs: why Save is greyed, beside it", async ({ page, request, problems }) => {
  const tag = `op${Date.now()}`;
  const fleet = await postOk(request, `${M}/positions`, { name: `Units ${tag}` });
  await page.setViewportSize({ width: 400, height: 900 });
  await open(page, `/asset-register/explorer?root=${fleet.id}&sel=${fleet.id}&arrange=positions&tab=operations&plan=${fleet.id}`);
  const row = page.locator(".op-actions", { has: page.getByRole("button", { name: "Save" }) });
  await expect(row).toContainText("Pick how it runs, at the top, to save.", { timeout: 30_000 });
  await expect(row.getByRole("button", { name: "It runs all the time" })).toHaveCount(0);
  // A fleet that counts in km: that's one of the ways it runs, with what the rate comes to and each month's km.
  await page.getByRole("radio", { name: "Km or cycles" }).click();
  await expect(row).toContainText("Say about how many km, cycles or landings it does");
  await expect(page.getByText("Other use", { exact: false }).first()).toBeVisible();
  await page.getByLabel("How much").fill("3220");
  await choose(page.getByRole("combobox", { name: "Per", exact: true }), "week");
  await expect(page.getByText("460 km a day · 3,220 km a week · 14,000 km a month · 168,000 km a year")).toBeVisible();
  await expect(page.getByRole("application", { name: "km in each of the next 12 months" })).toBeVisible();
  await expect(page.locator(".op-strip")).toHaveCount(0);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await page.reload();
  await page.getByLabel("How much").fill("3220");
  await page.getByLabel("Unit, such as km or cycles").fill("km");
  await expect(row.getByRole("button", { name: "Save" })).toBeDisabled();
  await row.getByRole("button", { name: "It runs all the time" }).click();
  await row.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("About 3,220 km a day").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("application", { name: "km in each of the next 12 months" })).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems);
});

test("a saved model put on positions from its own page, by name", async ({ page, request, problems }) => {
  const tag = `po${Date.now()}`;
  const fleet = await postOk(request, `${M}/positions`, { name: `Units ${tag}` });
  for (const n of [1, 2]) await postOk(request, `${M}/positions`, { name: `Door ${n} ${tag}`, parent_id: fleet.id });
  const model = await life(request, `Door engine life ${tag}`, "Kilometres", 900000, 2.2);
  await page.setViewportSize({ width: 400, height: 900 });
  await open(page, `/models/m/${model}`);
  await page.getByRole("button", { name: "Use this model" }).first().click();
  await page.getByRole("button", { name: /Put it on positions/ }).click();
  const dialog = page.getByRole("dialog", { name: "Put it on positions" });
  await dialog.getByLabel("Names like").fill(`Door * ${tag}`);
  await dialog.getByRole("checkbox", { name: "Every position matching (2)" }).check();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await dialog.getByRole("button", { name: "Attach to 2 positions" }).click();
  await expect(dialog).toContainText(`Attached Door engine life ${tag} to 2 positions.`);
  await expect(dialog.getByRole("link", { name: "Open Assets" })).toBeVisible();
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(dialog).toHaveCount(0);
  const links = await (await request.get(`${M}/position-models?model_id=${model}`)).json();
  expect(links.links.map((l) => l.position_id).length).toBe(2);
  await expectHealthy(page, problems);
});
