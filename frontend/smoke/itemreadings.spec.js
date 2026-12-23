// A product's meters and its built items' readings (Dec 2026). The design's Summary has the meters each item
// built from it gets, and one table of every item's readings, typed or pasted by serial. The same items go
// out to a sheet and their readings come back in, found by serial and part.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function fleet(request, tag, serials) {
  const truck = await postOk(request, `${M}/products`, { name: `Haul truck ${tag}`, part_number: tag, rev: "A" });
  for (const [name, alpha, beta] of [["Engine", 14000, 1.8], ["Pump", 8000, 2]]) {
    const p = await postOk(request, `${M}/positions`, { name, parent_id: truck.id });
    const out = await postOk(request, "/api/import/models", { name: `${name} life ${tag}`, distribution: "weibull", unit: "Hours",
      params: [{ name: "alpha", value: alpha }, { name: "beta", value: beta }] });
    await postOk(request, `${M}/positions/${p.id}/models`, { model_type: "model", model_id: out.id || out.model.id });
  }
  for (const serial of serials) await postOk(request, `${M}/products/${truck.id}/build`, { serial, date_unknown: true, dry_run: false });
  return truck;
}

for (const width of [1440, 400]) {
  test(`a design's meters, and its items' readings pasted by serial (${width} px)`, async ({ page, request, problems }) => {
    const tag = `ir${Date.now()}${width}`;
    const truck = await fleet(request, tag, [`${tag}-1`, `${tag}-2`]);
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/products/${truck.id}`);
    if (width < 600) await page.getByRole("treeitem", { name: `Haul truck ${tag}` }).first().click();
    const meters = page.locator("#design-meters");
    await expect(meters).toContainText("No meters yet", { timeout: 30_000 });
    await meters.getByRole("button", { name: "Add a meter…" }).click();
    await meters.getByRole("button", { name: "Add meter" }).click();
    await expect(meters.getByRole("row", { name: /Whole item.*running hours.*Hour meter/ })).toBeVisible();

    const table = page.getByRole("form", { name: "Readings of the built items" });
    const box = table.getByRole("textbox", { name: `${tag}-1, Whole item, running hours` });
    await box.focus();
    await box.evaluate((el, text) => {
      const data = new DataTransfer();
      data.setData("text", text);
      el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    }, `Truck\tHours\n${tag}-2\t9,600\n${tag}-1\t8000`);
    await expect(table.getByRole("textbox", { name: `${tag}-2, Whole item, running hours` })).toHaveValue("9,600");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await table.getByRole("button", { name: "Save 2 readings" }).click();
    await expect(table.getByRole("status")).toContainText("Saved 2 readings on");
    await expect(table.getByRole("row", { name: new RegExp(`${tag}-1`) })).toContainText("8,000");
    await expect(table).toContainText("Under each box, what it read on"); // the day, once, above the grid

    // An item built now has the design's meter on it, with no reading yet.
    const built = await postOk(request, `${M}/products/${truck.id}/build`, { serial: `${tag}-3`, date_unknown: true, dry_run: false });
    const { measurements } = await (await request.get(`${M}/positions/${built.top_position_id}`)).json();
    expect(measurements.map((p) => p.name)).toEqual(["Hour meter"]);
    await expectHealthy(page, problems, { root: width < 600 ? ".td" : "main" });
  });
}

test("built items in a sheet: exported with their readings, and read back by serial", async ({ page, request, problems }) => {
  const tag = `is${Date.now()}`;
  const truck = await fleet(request, tag, [`${tag}-1`]);
  await open(page, "/asset-register");
  await page.locator(".section-header").getByRole("button", { name: "More actions" }).click();
  await page.locator(".ovm-menu .ovm-item", { hasText: "Import from Excel…" }).click();
  const pane = page.getByRole("region", { name: "Excel import and export" });
  await expect(pane).toContainText("Items built from a product's design are on a sheet of their own, Built items");
  const file = (text) => ({ name: `${tag}.csv`, mimeType: "text/csv", buffer: Buffer.from(text) });
  const rows = (...lines) => file(["Path,Counter,Reading", ...lines, ""].join("\n"));
  await pane.locator("input[type=file]").setInputFiles(rows(`${tag}-1 > Engine,hours,8000`, `${tag}-1 > Gearbox,hours,10`));
  await expect(pane).toContainText("Its parts: Engine, Pump");
  await pane.locator("input[type=file]").setInputFiles(rows(`${tag}-1 > Engine,hours,8000`, `${tag}-1 > Pump,hours,2100`));
  await expect(pane.locator(".ts-summary")).toContainText("2 counters");
  await pane.getByRole("button", { name: "Import", exact: true }).click();
  await expect(pane.locator(".ts-done")).toContainText("2 counters");
  const { items } = await (await request.get(`${M}/products/${truck.id}/readings`)).json();
  expect(Object.values(items[0].cells).map((c) => c.value).filter((v) => v != null).sort()).toEqual([2100, 8000]);
  const csv = await (await request.get(`${M}/hierarchy/export`, { params: { position_id: items[0].top_position_id, format: "csv" } })).text();
  expect(csv).toContain("hours,8000");
  await expectHealthy(page, problems);
});
