// The asset tree in a spreadsheet: Assets' ⋯ menu (every asset: the Explorer is one asset at a
// time) and an asset's tree ⋯ menu in the Explorer open Excel import and export (no dialog); a CSV is checked (what it will make, problems by row),
// imported (all or nothing), and importing it again makes nothing. A position's row menu exports
// its branch. A phone: the pane takes the screen, and nothing scrolls sideways at 400 px.
import { readFileSync } from "node:fs";
import { test, expect, open, postOk } from "./health.js";
import { subItem } from "./explorer.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const csv = (tag, text) => ({ name: `plant-${tag}.csv`, mimeType: "text/csv", buffer: Buffer.from(text) });

async function assetsMenu(page, item) {
  await page.locator(".section-header").getByRole("button", { name: "More actions" }).click();
  await page.locator(".ovm-menu .ovm-item", { hasText: item }).click();
}

async function treeMenu(page, item) {
  await page.getByRole("button", { name: /^Tree options/ }).click();
  await page.getByRole("menu", { name: "Tree options" }).getByRole("menuitem", { name: item }).click();
}

const pane = (page) => page.getByRole("region", { name: "Excel import and export" });

for (const [width, height, label] of [[1440, 900, "1440"], [400, 860, "400"]]) {
  test(`import a hierarchy from a sheet, then again: nothing new (${label} px)`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height });
    const tag = `s${Date.now()}${label}`;
    const top = `Mine ${tag}`;
    const good = csv(tag, [
      "Path,Tag,Position class,Location,Fitted item,Item serial,Installed on,Item class",
      `${top},,,,,,,`,
      `${top} > Primary crusher,CR-101,Jaw crusher,Site ${tag} > Crusher pad,Jaw crusher JC-9,JC9-0042,2021-03-15,Fixed ${tag} > Crusher`,
      `${top} > Conveyor CV-1,CV-1,Conveyor,Site ${tag},,,,`,
      `${top} > Conveyor CV-1 > Drive pulley,CV-1-DP,Pulley,,,,,`,
      `${top} > Conveyor CV-1 > Tail pulley,CV-1-TP,Pulley,,,,,`,
    ].join("\n") + "\n");
    await open(page, "/asset-register");
    await assetsMenu(page, "Import from Excel…");
    await expect(pane(page)).toBeVisible();
    await expect(page.getByRole("heading", { name: /Excel import and export/ })).toBeVisible();
    await pane(page).locator("input[type=file]").setInputFiles(good);
    await expect(pane(page).locator(".ts-summary")).toHaveText(
      "Will create 5 positions, 2 locations, 2 classes and 1 item.");
    await expect(pane(page).getByText("5 new positions")).toBeVisible();
    await shot(page, `${label}-import-preview`);
    const noSideways = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    expect(noSideways).toBe(true);
    await pane(page).getByRole("button", { name: "Import", exact: true }).click();
    await expect(pane(page).locator(".ts-done")).toContainText("Created 5 positions, 2 locations, 2 classes and 1 item.");
    // Again: matched by path, nothing new.
    await pane(page).locator("input[type=file]").setInputFiles(good);
    await expect(pane(page).locator(".ts-summary")).toHaveText(
      "Nothing to change: everything in the file is already in Reliafy.");
    await expect(pane(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();

    // Problems, by row: nothing is written.
    const bad = csv(`${tag}-bad`, [
      "Path,Installed on,Fitted item",
      `Nowhere ${tag} > Pump,,`,
      `${top} > Spare,2150-01-01,Pump`,
      `${top} > Twin,,`,
      `${top} > Twin,,`,
    ].join("\n") + "\n");
    await pane(page).locator("input[type=file]").setInputFiles(bad);
    await expect(pane(page).getByText("3 problems to fix in the file")).toBeVisible();
    await expect(pane(page).locator(".ts-problems table")).toContainText("Row 2");
    await expect(pane(page).locator(".ts-problems table")).toContainText(`Nowhere ${tag} isn't in the file or in Reliafy`);
    await expect(pane(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();
    await pane(page).locator(".ts-problems table").scrollIntoViewIfNeeded();
    await shot(page, `${label}-import-problems`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    expect(problems).toEqual([]);
  });
}

test("export every asset from Assets; an asset opened on its own exports its branch only", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const tag = `e${Date.now()}`;
  const plant = await postOk(request, `${M}/positions`, { name: `Plant ${tag}` });
  await postOk(request, `${M}/positions`, { name: "Feed pump A", parent_id: plant.id, tag: "P-101" });
  const csvText = await (await request.get(`${M}/hierarchy/export?format=csv&position_id=${plant.id}`)).text();
  expect(csvText).toContain(`Plant ${tag} > Feed pump A`);
  const book = await request.get(`${M}/hierarchy/export`);
  expect(book.headers()["content-type"]).toContain("spreadsheetml");

  // Every asset: from the Assets page.
  await open(page, "/asset-register");
  await assetsMenu(page, "Export to Excel…");
  await expect(pane(page)).toBeVisible();
  await expect(pane(page).getByRole("button", { name: "Download Excel" })).toBeVisible();
  await pane(page).getByRole("button", { name: /^Close/ }).click();
  await expect(pane(page)).toHaveCount(0);

  // One asset (a position): the tree's ⋯ menu exports that asset, never the whole register's tree.
  await open(page, `/asset-register/explorer?arrange=positions&sel=${plant.id}`);
  await expect(page).toHaveURL(new RegExp(`root=${plant.id}`));
  await expect(page.getByRole("treeitem", { name: /^Feed pump A/ })).toContainText("P-101"); // its tag, beside its name
  await treeMenu(page, "Export to Excel…");
  await expect(pane(page)).toBeVisible();
  await expect(pane(page).getByRole("radio", { name: `This branch: Plant ${tag}` })).toBeChecked();
  await expect(pane(page).getByRole("radio", { name: "The whole tree" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(pane(page)).toHaveCount(0);

  await page.getByRole("treeitem", { name: new RegExp(`^Plant ${tag}`) }).locator(".tp-nm").click({ button: "right" });
  const menu = page.getByRole("menu", { name: new RegExp(`^Actions for Plant ${tag}`) });
  // Under More › (the menu's middle keeps its adds; the rest folds there).
  const exportItem = await subItem(page, menu, "More", "Export this branch…");
  await expect(exportItem).toBeVisible();
  await shot(page, "1440-export-row-menu");
  await exportItem.click();
  await expect(pane(page).getByRole("radio", { name: `This branch: Plant ${tag}` })).toBeChecked();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    pane(page).getByRole("button", { name: "Download Excel" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(new RegExp(`^Plant ${tag} \\d{4}-\\d{2}-\\d{2}\\.xlsx$`));
  await shot(page, "1440-export-pane");
  expect(problems).toEqual([]);
});

test("the file it exports imports back with nothing to change, whatever the names start with", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const tag = `b${Date.now()}`;
  const plant = await postOk(request, `${M}/positions`, { name: `=1+1 plant ${tag}`, tag: `+${tag} A` });
  for (const name of ["+24 V supply", "-2 level pump", "@home pump", "'A' pump", "-5"]) {
    await postOk(request, `${M}/positions`, { name, parent_id: plant.id, tag: `${name} ${tag}`, description: name });
  }
  await open(page, `/asset-register/explorer?arrange=positions&sel=${plant.id}`);
  await treeMenu(page, "Export to Excel…");
  for (const [button, ending] of [["Download Excel", "xlsx"], ["Download CSV", "csv"]]) {
    const [download] = await Promise.all([page.waitForEvent("download"), pane(page).getByRole("button", { name: button }).click()]);
    expect(download.suggestedFilename()).toMatch(new RegExp(`\\.${ending}$`));
    const file = { name: download.suggestedFilename(), mimeType: "application/octet-stream", buffer: readFileSync(await download.path()) };
    await pane(page).locator("input[type=file]").setInputFiles(file);
    await expect(pane(page).getByText(file.name)).toBeVisible();
    await expect(pane(page).locator(".ts-summary")).toHaveText("Nothing to change: everything in the file is already in Reliafy.");
  }
  expect(problems).toEqual([]);
});
