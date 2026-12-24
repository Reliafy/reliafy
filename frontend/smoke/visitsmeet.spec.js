// "When visits meet" on a package's page: link it to a bigger package, and its next visits under the links
// say which one is covered; the page's table and the Explorer's strategy view say the same, at desktop
// width and on a phone. With SMOKE_SHOTS_DIR set, it saves pictures (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const iso = (d) => d.toISOString().slice(0, 10);
const months = (from, n) => { const d = new Date(from); d.setUTCMonth(d.getUTCMonth() + n); return d; };
const days = (from, n) => new Date(from.getTime() + n * 86400000);

// A drive with a quarterly service, and an overhaul 6 days before its second visit.
async function drive(request) {
  const tag = `${Date.now() % 1000000}`;
  const p = await postOk(request, `${M}/positions`, { name: `Conveyor drive ${tag}` });
  const task = (name, every, unit) => postOk(request, `${M}/positions/${p.id}/tasks`, { name: `${name} ${tag}`, interval: every, unit });
  const oil = await task("Change the oil filter", 3, "months");
  const rebuild = await task("Rebuild the gearbox", 1, "years");
  const now = new Date();
  const first = days(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 10)), 0);
  const service = await postOk(request, `${M}/packages`, { name: `Quarterly service ${tag}`, position_id: p.id, every: 3, unit: "months",
    anchor: iso(first), tolerance: 14, tasks: [oil.id] });
  const overhaul = await postOk(request, `${M}/packages`, { name: `Annual overhaul ${tag}`, position_id: p.id, every: 1, unit: "years",
    anchor: iso(days(months(first, 3), -6)), tasks: [rebuild.id] });
  return { p, tag, service, overhaul };
}

for (const width of [1280, 400]) {
  test(`a package linked to a bigger one says which of its visits is covered, at ${width} px`, async ({ page, request, problems }) => {
    const { p, tag, service, overhaul } = await drive(request);
    const shot = async (name, at) => { if (SHOTS) await at.screenshot({ path: `${SHOTS}/${name}-${width}.png` }); };
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/packages/${service.id}`);
    const card = page.locator("#when-visits-meet");
    await card.getByRole("button", { name: /When visits meet/ }).click();
    await expect(card.getByText("Next visits, with these links")).toHaveCount(0);

    await choose(card.getByLabel("Add a package to Covered by"), { label: `Annual overhaul ${tag}` });
    const visits = card.locator("dl", { hasText: "Next visits, with these links" });
    await expect(visits.locator("dd > span")).toHaveCount(6);
    // The overhaul is 6 days before its second visit: outside the window until it may be that early.
    await expect(visits).not.toContainText("covered by");
    await card.getByLabel("Days early").fill("30");
    await card.getByLabel("Days early").press("Enter");
    await expect(visits).toContainText(new RegExp(`covered by Annual overhaul ${tag} on \\d`));
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot("form", card);

    // The page's own table has the covered one among the rest.
    const row = page.getByRole("row", { name: new RegExp(`Covered by Annual overhaul ${tag}`) });
    await expect(row).toHaveCount(1);
    await expect(row.getByRole("link", { name: `Annual overhaul ${tag}` })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/page-${width}.png`, fullPage: true });
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    await open(page, `/asset-register/explorer?arrange=positions&root=${p.id}&sel=${p.id}&tab=strategy`);
    // On a phone the tree is the whole screen, and picking a row slides to its panel.
    if (width === 400) await page.locator(".tp-row", { hasText: `Conveyor drive ${tag}` }).locator(".tp-nm").click();
    const strategy = page.locator(".explorer-strategy");
    await expect(strategy).toContainText(`: covered by Annual overhaul ${tag} on `);
    await shot("strategy", page);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { label: `visits that meet at ${width} px`, root: width === 400 ? ".tx-detail" : "main" });
    for (const pkg of [service, overhaul]) await postOk(request, `${M}/packages/${pkg.id}/retire`, { reason: "smoke test" });
    await postOk(request, `${M}/positions/${p.id}/retire`, { reason: "smoke test" });
  });
}
