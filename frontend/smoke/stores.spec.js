// The stores: a job needs more of a part than is on the shelf, so it's said on the job, on Stores › Running
// out and To buy; it's ordered from there, received in two parts (the price paid offered as the part's cost),
// and the job has it. Then some moved to another store. At desktop width and on a phone.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const iso = (days) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);

for (const width of [1280, 400]) {
  test(`a part runs short, is ordered, received and moved at ${width} px`, async ({ page, request, problems }) => {
    const tag = `${width}-${Date.now() % 1000000}`;
    const [number, storeName, otherName] = [`SMK-${tag}`, `Smoke store ${tag}`, `Smoke depot ${tag}`];
    const M = "/api/maintenance";
    const store = await postOk(request, `${M}/locations`, { name: storeName });
    await postOk(request, `${M}/locations`, { name: otherName });
    const part = await postOk(request, `${M}/parts`, { part_number: number, name: "Seal kit", unit_cost: 100 });
    await postOk(request, `${M}/parts/${part.id}/stock`, { location_id: store.id, delta: 1, reason: "received" });
    const pump = await postOk(request, `${M}/positions`, { name: `Smoke store pump ${tag}` });
    const job = await postOk(request, `${M}/work-orders`, { position_id: pump.id, title: `Change the seals ${tag}`, type: "corrective", due: iso(10) });
    await page.setViewportSize({ width, height: 900 });
    const fits = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    const menu = async (label, item) => {
      await page.getByRole("button", { name: `Actions for ${label}` }).click();
      await page.getByRole("menuitem", { name: item }).click();
      return page.getByRole("dialog");
    };
    const row = (text) => page.getByRole("row").filter({ hasText: text });

    // The job: its store chosen, three planned, one on the shelf.
    await open(page, `/maintenance/work-orders/${job.id}`);
    await page.getByRole("button", { name: "Choose a store" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Store", { exact: true }).click();
    await page.getByRole("option", { name: storeName }).click();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(`From ${storeName}, chosen for this job.`)).toBeVisible();
    await page.getByRole("button", { name: "Plan a part" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Part", { exact: true }).click();
    await page.getByRole("option", { name: `${number} Seal kit` }).click();
    await dialog.getByRole("spinbutton", { name: "How many the job needs" }).fill("3");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(row(number).getByText("2 short")).toBeVisible();
    await fits();

    // Stores says the same, and the list to buy starts the order.
    await open(page, "/maintenance/stores?tab=short&days=30");
    await expect(row(number)).toContainText(`Change the seals ${tag}`);
    await fits();
    await page.getByRole("tab", { name: "To buy" }).click();
    await expect(row(number)).toBeVisible();
    dialog = await menu(`${number} Seal kit`, "Order…");
    await expect(dialog.getByRole("spinbutton", { name: "How many" })).toHaveValue("2");
    await dialog.getByLabel(/^Supplier/).fill("Smoke Seals");
    await dialog.getByRole("spinbutton", { name: "Price each" }).fill("110");
    await dialog.getByRole("button", { name: "Put on order" }).click();
    await expect(page.getByText(`2 of ${number} on order.`)).toBeVisible();

    // One arrives, dearer than the part's cost: the cost changes because the box is ticked.
    await page.getByRole("tab", { name: "On order" }).click();
    dialog = await menu(`the order for ${number}`, "Receive…");
    await dialog.getByRole("spinbutton", { name: "How many arrived" }).fill("1");
    await dialog.getByLabel("Make $110 the part's cost (now $100)").check();
    await dialog.getByRole("button", { name: "Put into stock" }).click();
    await expect(row(number).getByText("1 of 2 arrived")).toBeVisible();
    expect((await (await request.get(`${M}/parts/${part.id}`)).json()).unit_cost).toBe(110);
    // Then the rest, and the job has all it needs.
    dialog = await menu(`the order for ${number}`, "Receive…");
    await dialog.getByRole("button", { name: "Put into stock" }).click();
    await expect(page.getByText(`1 of ${number} put into ${storeName}.`)).toBeVisible();
    await open(page, `/maintenance/work-orders/${job.id}`);
    await expect(row(number).getByText("In stock")).toBeVisible();

    // One moved to the other store, from the part's own page.
    await open(page, `/asset-register/parts/${part.id}`);
    dialog = await menu(storeName, "Move to another store…");
    await dialog.getByLabel("To", { exact: true }).click();
    await page.getByRole("option", { name: otherName }).click();
    await dialog.getByRole("spinbutton", { name: "How many" }).fill("1");
    await dialog.getByRole("button", { name: "Move", exact: true }).click();
    await expect(row(otherName)).toBeVisible();
    await expect(row(storeName).first()).toContainText("Short");
    await fits();
    // Two stores now, so the job's can be changed.
    await open(page, `/maintenance/work-orders/${job.id}`);
    await expect(page.getByRole("button", { name: "Change the store" })).toBeVisible();
    await open(page, `/asset-register/parts/${part.id}`);
    await expectHealthy(page, problems, { label: `a part's stock at ${width} px` });

    // More of it ordered for the other store, and that store set for the place.
    await page.getByRole("button", { name: "Order…", exact: true }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("spinbutton", { name: "How many" }).fill("4");
    await dialog.getByLabel("For the store", { exact: true }).click();
    await page.getByRole("option", { name: otherName }).click();
    await dialog.getByRole("button", { name: "Put on order" }).click();
    await expect(row("On order").filter({ hasText: otherName })).toBeVisible();
    await open(page, `/asset-register/locations/${store.id}`);
    await page.getByRole("button", { name: "Set a store…" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Store", { exact: true }).click();
    await page.getByRole("option", { name: otherName }).click();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(`Parts for the work here come from ${otherName}.`)).toBeVisible();
    await fits();
    await postOk(request, `${M}/work-orders/${job.id}/cancel`, { reason: "smoke test" });
    await postOk(request, `${M}/positions/${pump.id}/retire`, { reason: "smoke test" });
  });
}
