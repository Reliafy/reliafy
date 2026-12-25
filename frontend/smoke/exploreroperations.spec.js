// The Explorer's Operations tab: each position's duty as a column of the tree-table, "Own" or
// "From <the position above>", a click opening the position's operating plan beside the table,
// Clear going back to the duty above, an outage planned and inherited below, and the Summary's one
// line linking here. Phone width too: the rows carry the same words.
import { test, expect, open, expectHealthy } from "./health.js";

const M = "/api/maintenance";

test("operations: a duty at the site is inherited below, overridden and cleared", async ({ page, request, problems }) => {
  const tag = `ops${Date.now()}`;
  const post = async (path, data, method = "post") => {
    const res = await request[method](path, { data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const site = await post(`${M}/positions`, { name: `Ops site ${tag}` });
  const line = await post(`${M}/positions`, { name: `Ops line ${tag}`, parent_id: site.id });
  const pump = await post(`${M}/positions`, { name: `Ops pump ${tag}`, parent_id: line.id });
  await post(`${M}/positions/${site.id}/operating-plan`, { plan: { background: { kind: "rate", amount: 8, per: "day" } } }, "put");
  const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
  await post(`${M}/positions/${line.id}/out-of-service`, { reason: "Relining", start: day(20), until: day(34) });

  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${pump.id}&tab=operations`);
  const tree = page.getByRole("treegrid").first();
  const row = (name) => tree.getByRole("row").filter({ hasText: name });
  await expect(row(`Ops site ${tag}`).getByText("Own", { exact: true })).toBeVisible();
  await expect(row(`Ops pump ${tag}`).getByText(`From Ops site ${tag}`, { exact: true })).toBeVisible();
  await expect(row(`Ops pump ${tag}`).getByText(/About 8 hours a day/)).toBeVisible();
  // The line's outage shows on the pump below it, saying where it's set.
  await expect(row(`Ops pump ${tag}`).getByText(new RegExp(`Relining · \\d{1,2} [A-Z][a-z]{2} \\d{4} to .* · from Ops line ${tag}`))).toBeVisible();

  // The heading offers the duty by name: the pump's is the site's, so it can be given its own; the site's is changed.
  await page.getByRole("button", { name: `Set duty for Ops pump ${tag}` }).click();
  await expect(page.getByRole("region", { name: "Operations" }).getByText(`From Ops site ${tag}: it has no plan of its own`)).toBeVisible();
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${site.id}&tab=operations`);
  await expect(page.getByRole("button", { name: `Change duty for Ops site ${tag}` })).toBeVisible();

  // A click opens its operations beside the table: the plan, then the shutdowns.
  await row(`Ops line ${tag}`).getByText(`Ops line ${tag}`, { exact: true }).click();
  const pane = page.getByRole("region", { name: "Operations" });
  await expect(pane.getByText(`From Ops site ${tag}: it has no plan of its own`)).toBeVisible();
  await expect(pane.getByRole("region", { name: "Shutdowns and outages" }).getByText("Set here")).toBeVisible();
  await expect(pane.getByRole("button", { name: "Cancel the outage…" })).toBeVisible();

  // Its own duty, then Clear (use the site's).
  await post(`${M}/positions/${line.id}/operating-plan`, { plan: { background: { kind: "continuous" } } }, "put");
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${pump.id}&tab=operations&plan=${line.id}`);
  await expect(row(`Ops pump ${tag}`).getByText(`From Ops line ${tag}`, { exact: true })).toBeVisible();
  await pane.getByRole("button", { name: `Clear (use Ops site ${tag}'s)…` }).click();
  await page.getByRole("button", { name: `Clear (use Ops site ${tag}'s)`, exact: true }).click();
  await expect(row(`Ops pump ${tag}`).getByText(`From Ops site ${tag}`, { exact: true })).toBeVisible();

  // The Summary keeps one line, linking here.
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${pump.id}`);
  await page.getByRole("link", { name: "Open in Operations" }).click();
  await expect(page).toHaveURL(/tab=operations/);
  await expect(pane).toBeVisible();
  await expectHealthy(page, problems);
});

test("another tab opens with the operating plan still open beside the table", async ({ page, request, problems }) => {
  const pump = await (await request.post(`${M}/positions`, { data: { name: `Tab pump ${Date.now()}` } })).json();
  const tab = (name) => page.getByRole("tab", { name, exact: true });
  for (const to of ["Monitoring", "Summary"]) {
    await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=operations&plan=${pump.id}`);
    await expect(page.getByRole("region", { name: "Operations" })).toBeVisible();
    await tab(to).click(); // it used to come straight back to Operations
    await expect(tab(to)).toHaveAttribute("aria-selected", "true");
    await expect(page).not.toHaveURL(/plan=|tab=operations/);
  }
  await expectHealthy(page, problems);
});

for (const width of [1440, 400]) {
  test(`how it runs: hours each month, and a campaign that has passed drawn day by day (${width} px)`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 900 });
    const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
    const pump = await (await request.post(`${M}/positions`, { data: { name: `Campaign pump ${Date.now()}` } })).json();
    const runs = [-40, -39, -38].map((n) => [`${day(n)}T06:00`, `${day(n + 1)}T02:00`]);
    const plan = { background: { kind: "rate", amount: 5, per: "day" }, specific: [{ runs, covers: [`${day(-40)}T00:00`, `${day(-37)}T02:00`] }] };
    expect((await request.put(`${M}/positions/${pump.id}/operating-plan`, { data: { plan, from: day(-60) } })).ok()).toBeTruthy();
    await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=operations&plan=${pump.id}`);
    const pane = page.getByRole("region", { name: "Operations" });
    await expect(pane.getByRole("heading", { name: "Hours each month" })).toBeVisible();
    await expect(pane.locator('[aria-label="Hours each month"]').first()).toBeVisible();
    await expect(pane.getByRole("heading", { name: /^The next two weeks · 70 h/ })).toBeVisible();
    // The set runs, a click away: 06:00 to 02:00, so 18 hours on the first day.
    await pane.getByRole("button", { name: "Show them" }).click();
    await expect(pane.locator(".op-day").first()).toContainText("18 h");
    await pane.getByRole("button", { name: "Two weeks later" }).click();
    await expect(pane.locator(".op-day").first()).toContainText("5 h");
    await pane.getByRole("button", { name: "Today", exact: true }).click();
    await expect(pane.getByRole("heading", { name: /^The next two weeks/ })).toBeVisible();
    // Changing it, the preview opens on the set runs, and Save is in reach without scrolling to the foot.
    await pane.getByRole("button", { name: "Change it" }).click();
    await expect(pane.locator(".op-day").first()).toContainText("18 h");
    await expect(pane.getByRole("button", { name: "Save", exact: true })).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}

test("a campaign that starts before the plan does is said to be left out, and one press starts the plan with it", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const pump = await (await request.post(`${M}/positions`, { data: { name: `Early pump ${Date.now()}` } })).json();
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=operations&plan=${pump.id}`);
  const pane = page.getByRole("region", { name: "Operations" });
  await pane.getByRole("radio", { name: "All the time" }).click();
  await expect(pane.getByLabel("Time zone").or(pane.getByRole("combobox", { name: "Time zone" })).first()).toContainText("The workspace's (");
  await pane.getByText("Add runs on top (optional)").click();
  await pane.getByLabel("Runs on top of the plan").fill("2026-01-05 06:00, 2026-01-06 02:00\n2026-01-06 06:00, 2026-01-07 02:00");
  const left = pane.getByText(/The 2 set runs start before From, .* and aren't counted\./);
  await expect(left).toBeVisible();
  await pane.getByRole("button", { name: "Start from 5 Jan 2026" }).click();
  await expect(left).toHaveCount(0);
  await expectHealthy(page, problems);
});

test("a forecast opened from Operations goes back to Operations", async ({ page, request, problems }) => {
  const pump = await (await request.post(`${M}/positions`, { data: { name: `Back pump ${Date.now()}` } })).json();
  await request.put(`${M}/positions/${pump.id}/operating-plan`, { data: { plan: { background: { kind: "rate", amount: 5, per: "day" } } } });
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=operations`);
  await page.getByRole("button", { name: /^Hours forecast for Back pump/ }).click();
  await expect(page.locator(".ft-result .result-summary")).toContainText("Operating hours", { timeout: 30_000 });
  await page.locator(".ft-from").getByRole("link").click();
  await expect(page.getByRole("tab", { name: "Operations", exact: true })).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems);
});

test("operations at phone width: each row says where its duty comes from", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 400, height: 800 });
  const tag = `opsp${Date.now()}`;
  const site = await (await request.post(`${M}/positions`, { data: { name: `Phone site ${tag}` } })).json();
  await request.post(`${M}/positions`, { data: { name: `Phone pump ${tag}`, parent_id: site.id } });
  await request.put(`${M}/positions/${site.id}/operating-plan`, { data: { plan: { background: { kind: "continuous" } } } });
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${site.id}&tab=operations`);
  await expect(page.getByText(`From Phone site ${tag} · All the time`)).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems);
});
