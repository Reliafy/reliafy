// The Explorer's row menu on the Summary tab (Assets › Explorer):
// right-click a row, its ⋯ button, or Shift+F10. New position inside (the +
// button's dialog, "Inside" set to the row), Rename…, Move to… (a picker of
// the new parent: never the row itself or anything inside it; the row shown
// in its new place and kept picked), Delete… (never greyed for what's inside:
// explorerdelete.spec.js has the dialog and Undo), and Pin this branch as
// before. A refusal from the server shows its reason in the dialog.
// Locations: new inside, rename, move, delete. The RCM tab keeps its
// own menu. At 400 px the ⋯ opens it and nothing scrolls sideways.
// The LSA tab: Package the tasks here… leads a position's menu and opens the
// drafts in the tab beside the tree (?packaging=, never a dialog). The tree's
// last row (+ New position) shows on the Summary tab only.
// Each test makes its own small plant through the API.
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (for the pull request).
import { test, expect, open, expectHealthy } from "./health.js";
import { phoneTree, subItem } from "./explorer.js";
import { choose, expectChosen, optionLabels } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

// `small`: the locations and two positions only (fewer changes: the smoke
// suite runs near the server's limit of changes a minute).
async function plant(request, tag, { small = false } = {}) {
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), `${path}: ${res.status()} ${await res.text()}`).toBeTruthy();
    return res.json();
  };
  const site = await post(`${M}/locations`, { name: `Menu site ${tag}` });
  const shed = await post(`${M}/locations`, { name: `Menu shed ${tag}`, parent_id: site.id });
  const store = await post(`${M}/locations`, { name: `Menu store ${tag}`, parent_id: site.id });
  const pool = await post(`${M}/positions`, { name: `Menu pool ${tag}`, location_id: site.id });
  const circ = await post(`${M}/positions`, { name: `Menu circulation ${tag}`, parent_id: pool.id });
  if (small) return { site, shed, store, pool, circ };
  const pump = await post(`${M}/positions`, { name: `Menu pump ${tag}`, parent_id: circ.id });
  const valve = await post(`${M}/positions`, { name: `Menu valve ${tag}`, parent_id: circ.id });
  const heat = await post(`${M}/positions`, { name: `Menu heating ${tag}`, parent_id: pool.id });
  const skim = await post(`${M}/positions`, { name: `Menu skimmer ${tag}`, parent_id: circ.id });
  await post(`${M}/positions/${pump.id}/fit`, { new_item: { name: `Menu unit ${tag}`, serial: `MU-${tag}` }, on: "2025-06-02" });
  await post(`${M}/work-orders`, { position_id: valve.id, title: `Menu valve check ${tag}` });
  return { site, shed, store, pool, circ, pump, valve, heat, skim };
}

const row = (page, name) => page.getByRole("treeitem", { name: new RegExp(`^${name}`) });
const rowMenu = (page, name) => page.getByRole("menu", { name: new RegExp(`^Actions for ${name}`) });
const query = (page) => new URL(page.url()).searchParams;
async function menuOf(page, name) {
  await row(page, name).locator(".tp-nm").click({ button: "right" });
  const menu = rowMenu(page, name);
  await expect(menu).toBeVisible();
  return menu;
}

test("Summary row menu: new inside, rename, move to…, delete, pin; the server's refusals in words", async ({ page, request, problems }) => {
  const tag = `m${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 720 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.skim.id}`); // the way down to it opens
  await expect(row(page, `Menu skimmer ${tag}`)).toHaveAttribute("aria-selected", "true");

  // The menu (the standard): Open, Rename…, Move to…, Focus ›, Pin this branch, Copy link; the tree's adds (the rest under More ›); Delete… last (never greyed for what's inside).
  let menu = await menuOf(page, `Menu circulation ${tag}`);
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", "Pin this branch", "Copy link", "New position inside", "Add a backup…", "More", "Delete…"]);
  await expect(menu.getByRole("menuitem", { name: "Open" })).toBeFocused();
  await expect(menu.getByRole("menuitem", { name: "Delete…" })).not.toHaveAttribute("aria-disabled", "true");
  await shot(page, "rowmenu-1-summary-row-menu-1280");
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(row(page, `Menu circulation ${tag}`)).toBeFocused();

  // Fitted, open work: still offered (a delete takes the item out and cancels the work).
  menu = await menuOf(page, `Menu pump ${tag}`);
  await expect(menu.getByRole("menuitem", { name: "Delete…" })).not.toHaveAttribute("aria-disabled", "true");
  await page.keyboard.press("Escape");

  // New position inside: the + button's dialog, Inside set to the row; the new row is marked inside it
  // and the parent stays picked, so the next one goes in beside it (Dec 2026).
  menu = await menuOf(page, `Menu heating ${tag}`);
  await menu.getByRole("menuitem", { name: "New position inside" }).click();
  let dialog = page.getByRole("dialog", { name: "New position" });
  // Inside is the shared searchable picker: its button names the position picked.
  await expect(dialog.getByRole("combobox", { name: "Inside", exact: true })).toHaveText(new RegExp(`Menu heating ${tag}`));
  await dialog.getByRole("textbox").first().fill(`Menu heater ${tag}`);
  await dialog.getByRole("button", { name: "Create position" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(row(page, `Menu heating ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expect(row(page, `Menu heater ${tag}`)).toHaveClass(/\bis-new\b/);
  await expect(row(page, `Menu heater ${tag}`)).toHaveAttribute("aria-level", "3");
  const heaterId = (await row(page, `Menu heater ${tag}`).getAttribute("id")).replace(/^tp-/, "");
  expect(heaterId).toMatch(/^[0-9a-f]{32}$/);

  // Rename… (Shift+F10 from the row): the dialog, the row renamed and still picked.
  await row(page, `Menu skimmer ${tag}`).click();
  await row(page, `Menu skimmer ${tag}`).press("Shift+F10");
  menu = rowMenu(page, `Menu skimmer ${tag}`);
  await menu.getByRole("menuitem", { name: "Rename…" }).click();
  dialog = page.getByRole("dialog", { name: "Rename this position" });
  await expect(dialog.getByRole("textbox")).toHaveValue(`Menu skimmer ${tag}`);
  await dialog.getByRole("textbox").fill(`Menu skimmer box ${tag}`);
  // Sent once: a double-click while the server is slow sends one change; the button says so meanwhile.
  let renames = 0;
  await page.route(`**${M}/positions/${p.skim.id}`, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    renames += 1;
    await new Promise((done) => setTimeout(done, 600));
    return route.continue();
  });
  await dialog.getByRole("button", { name: "Rename" }).dblclick();
  await expect(dialog.getByRole("button", { name: "Renaming…" })).toBeDisabled();
  await expect(dialog).toHaveCount(0);
  expect(renames).toBe(1);
  await page.unroute(`**${M}/positions/${p.skim.id}`);
  // Said as the dialog closes (and gone after a few seconds): read before waiting for the tree to read again.
  await expect(page.locator(".tt-headslot")).toContainText(`Renamed it “Menu skimmer box ${tag}”.`);
  await expect(row(page, `Menu skimmer box ${tag}`)).toHaveAttribute("aria-selected", "true");

  // Move to…: never the row itself or anything inside it; moved, shown in its new place, still picked.
  menu = await menuOf(page, `Menu circulation ${tag}`);
  await menu.getByRole("menuitem", { name: "Move to…" }).click();
  dialog = page.getByRole("dialog", { name: `Move “Menu circulation ${tag}”` });
  const picker = dialog.getByRole("combobox");
  const options = await optionLabels(picker);
  expect(options.some((o) => o.includes(`Menu pump ${tag}`))).toBe(false);
  expect(options.some((o) => o.trim() === `Menu circulation ${tag}`)).toBe(false);
  expect(options.some((o) => o.includes(`Menu pool ${tag} (where it is now)`))).toBe(true);
  await expect(dialog.getByRole("button", { name: "Move" })).toBeDisabled(); // where it is now: nothing to do
  await choose(picker, p.heat.id);
  await expect(dialog.getByRole("button", { name: "Move" })).toBeEnabled();
  await shot(page, "rowmenu-2-move-to-picker-1280");
  await dialog.getByRole("button", { name: "Move" }).click();
  await expect(dialog).toHaveCount(0);
  // The words fade after 6 s, so read them first: on a slow runner the tree reload below can outlast them.
  await expect(page.locator(".tt-headslot")).toContainText(`Moved it inside “Menu heating ${tag}”.`, { timeout: 30_000 });
  const moved = row(page, `Menu circulation ${tag}`);
  await expect(moved).toHaveAttribute("aria-selected", "true");
  await expect(moved).toHaveAttribute("aria-level", "3");
  await expect(row(page, `Menu pump ${tag}`)).toHaveAttribute("aria-level", "4"); // what's inside came with it
  await expect(page.locator(".tt-headslot").getByRole("button", { name: `Menu heating ${tag}` })).toBeVisible();

  // The server refuses a move: its reason, in the dialog, which stays open.
  await page.route(`**${M}/positions/${p.heat.id}`, (route) => (route.request().method() === "PATCH"
    ? route.fulfill({ status: 422, json: { detail: "A position can't sit inside itself." } }) : route.fallback()));
  menu = await menuOf(page, `Menu heating ${tag}`);
  await menu.getByRole("menuitem", { name: "Move to…" }).click();
  dialog = page.getByRole("dialog", { name: `Move “Menu heating ${tag}”` });
  await choose(dialog.getByRole("combobox"), ""); // the top level
  await expect(dialog.getByRole("button", { name: "Move" })).toBeEnabled();
  await dialog.getByRole("button", { name: "Move" }).click();
  await expect(dialog).toContainText("A position can't sit inside itself.");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.unroute(`**${M}/positions/${p.heat.id}`);

  // Delete…: a confirm naming it; gone, the row it was inside picked.
  menu = await menuOf(page, `Menu heater ${tag}`);
  await menu.getByRole("menuitem", { name: "Delete…" }).click();
  dialog = page.getByRole("alertdialog", { name: `Delete “Menu heater ${tag}”?` });
  await expect(dialog).toContainText("Its history stays");
  await dialog.getByRole("button", { name: "Delete the position" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(row(page, `Menu heater ${tag}`)).toHaveCount(0);
  await expect(row(page, `Menu heating ${tag}`)).toHaveAttribute("aria-selected", "true");
  await page.locator(".toast-screen").getByRole("button", { name: "Dismiss" }).click();

  // Pin this branch still works from the same menu.
  menu = await menuOf(page, `Menu heating ${tag}`);
  await menu.getByRole("menuitem", { name: "Pin this branch" }).click();
  await expect.poll(() => query(page).get("pin")).toBe(p.heat.id);

  // The RCM tab keeps its own menu (no Rename… or Move to… there; Delete… last, as on the Summary tab).
  await page.getByRole("tab", { name: "RCM" }).click();
  const trow = page.getByRole("row", { name: new RegExp(`^Menu heating ${tag}`) });
  await trow.locator(".tt-tree").click({ button: "right" });
  await expect(rowMenu(page, `Menu heating ${tag}`).getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", "Show whole tree", "Copy link", "Add function", /^Import worksheet…/, "Export CSV", "Delete…"]);
  await page.keyboard.press("Escape");
  // The refusals above were made up here (a 422 each): the browser logs them.
  // The menu on the heater picks it, so its Summary asks for its counts below (Here and below); the
  // delete clicked a moment later can reach the server first, and that read then answers 404 for a
  // position that's gone. Only a test clicks that fast; the row it was inside is picked straight after.
  const gone = new RegExp(`status of 404 .*/rollup/${heaterId}\\?`);
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422/.test(x) && !gone.test(x)));
  await expectHealthy(page, problems, { label: "summary row menu", root: ".tx" });
});

test("Locations: a location's menu has new inside, rename, move and delete; at 400 px the ⋯ opens the menu", async ({ page, request, problems }) => {
  const tag = `l${Date.now()}`;
  const p = await plant(request, tag, { small: true });
  await page.setViewportSize({ width: 1280, height: 720 });
  await open(page, `/asset-register/explorer?arrange=locations&sel=${p.shed.id}`);
  let menu = await menuOf(page, `Menu shed ${tag}`);
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", "Pin this branch", "Copy link", "New position here", "New location inside", "More", "Delete…"]);
  await expect(await subItem(page, menu, "More", "Make this its own asset…")).toBeVisible();
  await expect(await subItem(page, menu, "More", "Print labels…")).toBeVisible();
  await menu.getByRole("menuitem", { name: "Move to…" }).click();
  const dialog = page.getByRole("dialog", { name: `Move “Menu shed ${tag}”` });
  await choose(dialog.getByRole("combobox"), p.store.id);
  await dialog.getByRole("button", { name: "Move" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(row(page, `Menu shed ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expect(row(page, `Menu shed ${tag}`)).toHaveAttribute("aria-level", "3");
  menu = await menuOf(page, `Menu shed ${tag}`);
  await menu.getByRole("menuitem", { name: "New location inside" }).click();
  const create = page.getByRole("dialog", { name: "New location" });
  await expectChosen(create.getByRole("combobox"), p.shed.id);
  await create.getByRole("button", { name: "Cancel" }).click();

  // A phone: the ⋯ button opens the same menu; nothing scrolls sideways.
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}`);
  await phoneTree(page);
  const more = row(page, `Menu circulation ${tag}`).getByRole("button", { name: /^Actions for / });
  await more.click();
  menu = rowMenu(page, `Menu circulation ${tag}`);
  await expect(menu.getByRole("menuitem", { name: "Move to…" })).toBeVisible();
  const box = await menu.boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(400);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rowmenu-3-phone-400-row-menu");
  await menu.getByRole("menuitem", { name: "Rename…" }).click();
  await expect(page.getByRole("dialog", { name: "Rename this position" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rowmenu-4-phone-400-rename");
  await page.keyboard.press("Escape");
  await expectHealthy(page, problems, { label: "row menu locations and phone", root: ".tx" });
});

test("the Maintenance tab: Package the tasks… on a position's menu opens in the table area; the tree's last row is Summary's alone", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await plant(request, tag, { small: true });
  for (const [name, interval, unit] of [["Skim", 1, "weeks"], ["Test water", 1, "weeks"]]) {
    const res = await request.post(`${M}/positions/${p.circ.id}/tasks`, { data: { name: `${name} ${tag}`, interval, unit } });
    expect(res.ok(), `tasks: ${res.status()} ${await res.text()}`).toBeTruthy();
  }
  const addRow = page.locator(".tp-addrow");
  const packaging = page.locator(".pk-packaging");
  // The Maintenance tab is a tree-table: its rows are grid rows.
  const trow = (name) => page.getByRole("row", { name: new RegExp(`^${name}`) });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}`);
  // Summary: the tree ends with its quiet "+ New position" row.
  await expect(addRow).toHaveText(`+New position at Menu site ${tag}`);

  // Maintenance (one table, what was the LSA tab in it): no last row; a position's menu has Package the tasks….
  await page.getByRole("tab", { name: "Maintenance", exact: true }).click();
  await expect.poll(() => query(page).get("tab")).toBe("maintenance");
  await expect(trow(`Menu circulation ${tag}`)).toBeVisible();
  await expect(addRow).toHaveCount(0);
  await trow(`Menu circulation ${tag}`).locator(".tp-nm").click({ button: "right" });
  let menu = rowMenu(page, `Menu circulation ${tag}`);
  // Package the tasks… is under More › (with Import maintenance plan…).
  const pack = await subItem(page, menu, "More", "Package the tasks…");
  await expect(pack).toBeVisible();
  await shot(page, "rowmenu-5-maintenance-row-menu-1440");
  // It opens in the table area, beside the tree: no dialog.
  await pack.click();
  await expect(packaging).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(packaging.getByRole("list", { name: "Packages to make" }).getByRole("listitem")).toHaveCount(1);
  await shot(page, "rowmenu-6-maintenance-packaging-1440");
  await packaging.getByRole("button", { name: "Make 1 package" }).click();
  await expect(packaging).toHaveCount(0);
  await expect(page.getByText("Made 1 package.")).toBeVisible();

  // RCM: no last row either; back on Summary it returns.
  await page.getByRole("tab", { name: "RCM", exact: true }).click();
  await expect.poll(() => query(page).get("tab")).toBe("rcm");
  // Here the tree is the RCM grid: its rows are grid rows, not tree items.
  await expect(page.getByRole("treegrid", { name: /and their RCM/ }).getByRole("row", { name: new RegExp(`^Menu circulation ${tag}`) })).toBeVisible();
  await expect(addRow).toHaveCount(0);
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(addRow).toHaveText(`+New position at Menu site ${tag}`);

  // A phone: the ⋯ opens the same menu, and the drafts fill the screen without scrolling it sideways.
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&tab=maintenance&sel=${p.pool.id}`);
  await phoneTree(page);
  await expect(trow(`Menu circulation ${tag}`)).toBeVisible();
  await expect(addRow).toHaveCount(0);
  await trow(`Menu circulation ${tag}`).getByRole("button", { name: /^Actions for / }).click();
  menu = rowMenu(page, `Menu circulation ${tag}`);
  const packPhone = await subItem(page, menu, "More", "Package the tasks…");
  await expect(packPhone).toBeVisible();
  await shot(page, "rowmenu-7-maintenance-row-menu-400");
  await packPhone.click();
  await expect(packaging).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rowmenu-8-maintenance-packaging-400");
  await expectHealthy(page, problems, { label: "maintenance packaging" });
});
