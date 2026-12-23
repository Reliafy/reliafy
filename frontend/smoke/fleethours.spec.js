// A fleet's hours and km (persona runs, Dec 2026). A built truck's mission says when it took its parts as
// new for want of an age, on the figure; Enter readings… takes one meter for the whole truck and the
// answer is worked out again. And a life in km is laid on dates by the duty's km: the Spares forecast
// counts it, and lives with no km a day are one line, not one each.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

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
    await expectHealthy(page, problems);
  });
}

test("a life in km: spares by the duty's km a week, and one line where nothing says how fast it adds up", async ({ page, request, problems }) => {
  const tag = `km${Date.now()}`;
  const fleet = await postOk(request, `${M}/positions`, { name: `Class fleet ${tag}` });
  const model = await life(request, `Door engine life ${tag}`, "Kilometres", 900000, 2.2);
  for (let n = 1; n <= 5; n += 1) {
    const p = await postOk(request, `${M}/positions`, { name: `Door engine D0${n} ${tag}`, parent_id: fleet.id });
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
  await expectHealthy(page, problems);
});
