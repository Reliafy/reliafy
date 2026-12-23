// A part from nothing to in stock without the Parts and stock tab (hidden for now): New part from the
// position's parts list, then its lead time and its stock, at a store added from the stock form, on
// the part's own page.
import { expect, test } from "@playwright/test";

const M = "/api/maintenance";

// "New part…" in the list of parts; with no part in the catalogue the form asks for the new one at once.
async function pickNewPart(page, form) {
  const list = form.getByRole("combobox", { name: "Part", exact: true });
  await expect(list.or(form.getByLabel("Part number"))).toBeVisible();
  if (!await list.count()) return;
  await list.click();
  await page.getByRole("option", { name: "New part…" }).click();
}

for (const width of [1280, 400]) {
  test(`parts list: a new part, its lead time and its stock at ${width} px`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: 900 });
    const pn = `GX-${width}`;
    const p = await (await request.post(`${M}/positions`, { data: { name: `Parts list gearbox ${width}` } })).json();
    await page.goto(`/asset-register/positions/${p.id}`);
    await page.getByRole("button", { name: "Add part" }).click();
    const form = page.getByRole("dialog");
    await form.getByLabel("Critical spare: keep some in stock").check();
    await pickNewPart(page, form);
    await form.getByLabel("Part number").fill(pn);
    await form.getByLabel("Name", { exact: true }).fill("Conveyor gearbox");
    // The rest of the entry is as it was: one Add makes the part and puts it on the list.
    await expect(form.getByLabel("Critical spare: keep some in stock")).toBeChecked();
    await form.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("link", { name: pn, exact: true }).click();

    await expect(page.getByText("not set · stock levels assume 30 days")).toBeVisible();
    await page.getByRole("button", { name: "Lead time…" }).click();
    await form.getByLabel("Lead time to replenish").fill("140");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("140 days", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Stock…" }).click();
    await form.getByRole("button", { name: "New location" }).click();
    await form.getByLabel("Name").fill(`Store ${width}`);
    await form.getByRole("button", { name: "Create" }).click();
    await form.getByLabel("Received (+) or issued (−)").fill("2");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(`(Store ${width} 2`).or(page.getByText("2 on hand")).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
}
