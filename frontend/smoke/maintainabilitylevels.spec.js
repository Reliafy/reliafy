// A maintainability prediction started from a product: its parts list as the lines, down to the lowest
// parts or stopped at the level changed on site; and Assets, reached for a tab only an item class has.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";

test("a product's lines stop at LRU level, and keep the times already typed", async ({ page, request, problems }) => {
  const tag = `k${Date.now()}`;
  const part = async (n, level) => {
    const made = await postOk(request, `${M}/parts`, { part_number: `${n}-${tag}`, name: `${n} ${tag}` });
    if (level) expect((await request.put(`${M}/parts/${made.id}/level`, { data: { level } })).ok()).toBeTruthy();
    return made.id;
  };
  const [skid, set, pump, seal, motor] = [await part("Skid"), await part("Set", "Subsystem"), await part("Pump", "LRU"), await part("Seal", "SRU"), await part("Motor", "LRU")];
  for (const [parent, child, quantity] of [[skid, set, 2], [set, pump, 1], [pump, seal, 1], [set, motor, 1]]) {
    await postOk(request, `${M}/parts/${parent}/structure`, { child_id: child, quantity });
  }
  await postOk(request, `${M}/products`, { name: `Skid ${tag}`, part_id: skid });
  await open(page, "/maintainability/new");
  await page.getByRole("combobox", { name: "Start from a product" }).click();
  await page.getByRole("option", { name: new RegExp(`Skid ${tag}`) }).click();
  const names = () => page.getByRole("textbox", { name: /^Line \d+ name$/ }).evaluateAll((els) => els.map((e) => e.value).filter(Boolean).sort());
  // The units changed on site first (LRUs), the lowest parts a choice.
  await expect.poll(names).toEqual([`Motor ${tag}`, `Pump ${tag}`]);
  await page.getByRole("combobox", { name: "Which parts are the lines" }).click();
  await page.getByRole("option", { name: "Lowest-level parts" }).click();
  await expect.poll(names).toEqual([`Motor ${tag}`, `Seal ${tag}`]);
  const motorLine = (await page.getByRole("textbox", { name: /^Line \d+ name$/ }).evaluateAll((els) => els.map((e) => e.value))).findIndex((v) => v.startsWith("Motor")) + 1;
  await page.getByRole("textbox", { name: `Line ${motorLine} MTTR` }).fill("3");
  await page.getByRole("combobox", { name: "Which parts are the lines" }).click();
  await page.getByRole("option", { name: "Parts at LRU level" }).click();
  await expect.poll(names).toEqual([`Motor ${tag}`, `Pump ${tag}`]);
  expect(await page.getByRole("textbox", { name: /^Line \d+ MTTR$/ }).evaluateAll((els) => els.map((e) => e.value))).toContain("3");
  // The pump has no time and no failure rate: left out and named, and the answer comes from the motor alone.
  await expect(page.getByText(`Left out, with no repair time or failure rate: Pump ${tag}.`)).toBeVisible();
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(page.locator(".mp-result")).toContainText("Mean repair time (Mct)3 minutes");
  // A part number reads whole, and a line taken out isn't counted.
  const ref = page.getByRole("textbox", { name: "Line 1 ref" });
  expect(await ref.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0);
  await expect(page.getByText(`2 lines from Skid ${tag}'s parts list.`)).toBeVisible();
  await page.getByRole("button", { name: "Remove line 1" }).click();
  await expect(page.getByText(`1 line from Skid ${tag}'s parts list.`)).toBeVisible();
  await expectHealthy(page, problems, { label: "maintainability from a product" });
});

test("Assets says which tab was asked for when no asset is open", async ({ page, problems }) => {
  await open(page, "/asset-register/explorer?arrange=classes&tab=spares");
  await expect(page.getByText(/Spares is a tab on an item class: arrange the asset by Classes and pick one\./)).toBeVisible();
  await open(page, "/asset-register/explorer?arrange=positions&tab=rcm");
  await expect(page.getByText("Pick an asset to open it in the Explorer, on its RCM tab.")).toBeVisible();
  await expectHealthy(page, problems, { label: "Assets, for a tab" });
});
