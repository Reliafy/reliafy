// The Explorer's Failure reports tab (Operate › Assets › Explorer): right-click
// a position → New failure report… → the dialog (the fitted item shown, the
// consequence, a failure mode typed in) → the report opens in the tab with
// ?report= in the address and a few words in the heading; the parent's list
// shows it with its level under the parent and the counts; the loop: status
// to Investigating from the stage's drop-down, the investigation saved, a corrective
// action added and marked done, the verification with the repeat check, the
// close with its sign-off. At 400 px the row's ⋯ button offers the same, the
// report is its own screen, and nothing scrolls sideways.
// Each test makes its own small plant through the API.
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { headMenu, phoneTree, pickTab, subItem } from "./explorer.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

async function plant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const site = await post(`${M}/locations`, { name: `Report site ${tag}` });
  const pool = await post(`${M}/positions`, { name: `Report pool ${tag}`, location_id: site.id });
  const circ = await post(`${M}/positions`, { name: `Report circulation ${tag}`, parent_id: pool.id });
  const pump = await post(`${M}/positions`, { name: `Report pump ${tag}`, parent_id: circ.id });
  await post(`${M}/positions/${pump.id}/fit`, { new_item: { name: `Report unit ${tag}`, serial: `RU-${tag}` }, on: "2025-06-02" });
  return { site, pool, circ, pump };
}

const row = (page, name) => page.getByRole("treeitem", { name: new RegExp(`^${name}`) });
const rowMenu = (page, name) => page.getByRole("menu", { name: new RegExp(`^Actions for ${name}`) });
const query = (page) => new URL(page.url()).searchParams;
const panel = (page) => page.locator(".fr-panel, .fr-detail").first();
const detail = (page) => page.locator(".fr-detail");
const stage = (page) => detail(page).getByRole("combobox", { name: "Stage" });
// How it ended, once it has: an open one's stage is the drop-down's.
const status = (page) => page.locator(".fr-detail .pnl-status .td-pill");
const said = (page) => page.locator(".fr-msg");

test("Failure reports: file one from the row menu, see it under the parent, and take it round the loop", async ({ page, request, problems }) => {
  const tag = `r${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  await expect(row(page, `Report pump ${tag}`)).toHaveAttribute("aria-selected", "true");

  // The tab is there for a position; empty, it says how to add one and links the guide.
  // History may sit under "more tabs" (the tab bar has grown: Operations, Missions).
  await pickTab(page, "History");
  await expect.poll(() => query(page).get("tab")).toBe("reports");
  await expect(panel(page)).toContainText("No failure reports here yet");
  await expect(panel(page).getByRole("button", { name: "How failure reports work" })).toBeVisible();
  await expect(panel(page)).toContainText("0 open · 0 in all, at this position");
  // Nothing to narrow yet: no stage chips or filters, just the way to add one.
  await expect(panel(page).getByRole("group", { name: "Stage" })).toHaveCount(0);
  await expect(panel(page).getByRole("searchbox", { name: "Search failure reports" })).toHaveCount(0);
  // No Add button in the tab or its heading: the heading's "…" has New failure report… (and Open the full page).
  await expect(panel(page).getByRole("button", { name: /^New failure report…/ })).toHaveCount(0);
  expect(await menuLabels(page, await headMenu(page))).toEqual(expect.arrayContaining(["New failure report…", "Open the full page"]));
  await page.keyboard.press("Escape");

  // Right-click the pump: after the general section, the tab's own add leads the middle, before New position inside.
  await row(page, `Report pump ${tag}`).locator(".tp-nm").click({ button: "right" });
  const menu = rowMenu(page, `Report pump ${tag}`);
  await expect(menu).toBeVisible();
  await expect(menu.locator(":scope > [role='menuitem']").first()).toHaveText("Open");
  await expect(menu.locator(":scope > [role='menuitem']").nth(6)).toHaveText("New failure report…");
  await expect(menu.locator(":scope > [role='menuitem']").nth(7)).toHaveText("New position inside");
  await menu.getByRole("menuitem", { name: "New failure report…" }).click();
  const dialog = page.getByRole("dialog", { name: "New failure report" });
  await expect(dialog).toContainText(`› Report circulation ${tag} › Report pump ${tag}`);
  await expect(dialog).toContainText(`Report unit ${tag} · serial RU-${tag}`); // the fitted item
  await expect(dialog.getByRole("textbox", { name: /Who found it/ })).toHaveValue("Dev User");
  await expect(dialog.getByRole("button", { name: "Report it" })).toBeDisabled(); // nothing said yet
  await dialog.getByRole("textbox", { name: /What happened/ }).fill(`Seal leaking at the drive end ${tag}`);
  await choose(dialog.getByRole("combobox", { name: "Consequence" }), "safety");
  await choose(dialog.getByRole("combobox", { name: "Failure mode" }), "new");
  await dialog.getByPlaceholder("e.g. Belt snapped", { exact: true }).fill("Mechanical seal leak");
  await shot(page, "reports-desktop-new");
  await dialog.getByRole("button", { name: "Report it" }).click();
  await expect(dialog).toHaveCount(0);

  // The report opens in the tab, in the address, with a few words in the heading; the tree marks the pump.
  await expect.poll(() => query(page).get("report")).toBeTruthy();
  expect(query(page).get("tab")).toBe("reports");
  expect(query(page).get("sel")).toBe(p.pump.id);
  await expect(detail(page).locator(".pnl-title")).toContainText(/FR-\d+ Seal leaking at the drive end/);
  await expect(page.locator(".tt-headslot")).toContainText(/Reported FR-\d+\./);
  await expect(stage(page)).toContainText("Reported");
  // Where it stands, a step at a time.
  await expect(detail(page).getByRole("list", { name: "Where it stands" }).getByRole("listitem")).toHaveCount(5);
  await expect(detail(page)).toContainText(`Report unit ${tag} · serial RU-${tag}`);
  await expect(detail(page)).toContainText("Mechanical seal leak");
  await expect(detail(page)).toContainText("Safety");
  // A changed part is recorded on the pump's own page: the report says where, and links it.
  await expect(detail(page).getByRole("link", { name: `Report circulation ${tag} › Report pump ${tag}`, exact: true }))
    .toHaveAttribute("href", new RegExp(`arrange=positions&sel=${p.pump.id}$`));
  await expect(row(page, `Report pump ${tag}`).locator(".tp-mini")).toHaveCount(0); // row markers are hidden (TREE_ROW_MARKERS)
  await expect(row(page, `Report pool ${tag}`).locator(".tp-mini")).toHaveCount(0);
  const reportId = query(page).get("report");
  await shot(page, "reports-desktop-report");

  // Investigating, from the stage's drop-down.
  await choose(stage(page), "investigating");
  await expect(stage(page)).toContainText("Investigating");
  await expect(said(page)).toHaveText("Now investigating.");
  // The investigation card is open for the stage: the root cause saved.
  await choose(detail(page).getByRole("combobox", { name: /Root cause category/ }), "wear");
  await detail(page).getByRole("textbox", { name: /^Root cause/ }).fill("Seal faces worn through at 4,000 hours");
  await detail(page).getByRole("textbox", { name: "Why 1" }).fill("The seal faces wore out");
  await detail(page).getByRole("button", { name: "Add a why" }).click();
  await detail(page).getByRole("textbox", { name: "Why 2" }).fill("It ran dry during the shutdown");
  await detail(page).getByRole("button", { name: "Save investigation" }).click();
  await expect(said(page)).toHaveText("Investigation saved.");
  await detail(page).getByRole("button", { name: "Every change", exact: true }).click();
  await expect(detail(page)).toContainText("Investigated: Seal faces worn through");
  // The tab pressed again goes back to its list, as the × does.
  await pickTab(page, "History");
  await expect.poll(() => query(page).get("report")).toBeNull();
  await page.getByRole("list", { name: "Failure reports" }).getByRole("button", { name: /Seal leaking at the drive end/ }).first().click();
  await expect(detail(page)).toBeVisible();

  // The parent's list: the report with its level under the parent, and the counts.
  await detail(page).getByRole("button", { name: "Back to the list of reports" }).click();
  await expect.poll(() => query(page).get("report")).toBeNull();
  await row(page, `Report pool ${tag}`).click();
  await expect.poll(() => query(page).get("sel")).toBe(p.pool.id);
  const list = page.getByRole("list", { name: "Failure reports" });
  await expect(list.getByRole("button")).toHaveCount(1);
  await expect(list.locator(".fr-sub")).toContainText(`Report circulation ${tag} › Report pump ${tag}`);
  await expect(list.locator(".fr-pills")).toContainText("Investigating");
  await expect(panel(page)).toContainText("1 open · 1 in all, at this position and the 2 positions inside it");
  await expect(panel(page).getByRole("button", { name: /^Investigating/ })).toContainText("1");
  await shot(page, "reports-desktop-list");
  // A stage nothing is at has no chip. Nothing found, and a way back.
  await expect(panel(page).getByRole("button", { name: /^Closed/ })).toHaveCount(0);
  await panel(page).getByRole("searchbox", { name: "Search failure reports" }).fill("nothing like this");
  await expect(panel(page)).toContainText("Nothing matches these filters.");
  await panel(page).getByRole("button", { name: "Show open reports" }).click();
  await list.getByRole("button", { name: /FR-\d+/ }).click();
  await expect.poll(() => query(page).get("report")).toBe(reportId);

  // A corrective action, marked done.
  await detail(page).getByRole("button", { name: "Corrective actions", exact: true }).click();
  await detail(page).getByRole("textbox", { name: /What will be done/ }).fill("Replace the seal and check alignment");
  // Work order is now a picker of real work orders (#816); a number from elsewhere is the reference.
  await detail(page).getByRole("textbox", { name: /reference kept elsewhere/i }).fill("WO-77");
  await detail(page).getByRole("button", { name: "Add action" }).click();
  await expect(said(page)).toHaveText("Action added. Now corrective action."); // the work moves the stage on
  const actions = detail(page).locator(".fr-actions");
  await expect(actions).toContainText("Replace the seal and check alignment");
  await expect(actions).toContainText("WO-77");
  // Done asks when it was done, and what was done.
  await actions.getByRole("button", { name: "Done…" }).click();
  const done = page.getByRole("dialog", { name: "Mark this action done" });
  await done.getByRole("textbox", { name: /What was done/ }).fill("Aligned to 0.04 mm");
  await done.getByRole("button", { name: "Mark done" }).click();
  await expect(done).toHaveCount(0);
  await expect(said(page)).toHaveText("Marked done.");
  await expect(actions).toContainText("Done: Aligned to 0.04 mm");
  await expect(actions.locator(".td-pill")).toHaveText("Done");

  // Verification, with the repeat check beside it; then the close with its sign-off.
  await detail(page).getByRole("button", { name: "Move to verifying" }).click();
  await expect(said(page)).toHaveText("Now verifying.");
  await expect(detail(page).locator(".fr-repeat")).toContainText("No repeat failure at this position since");
  await detail(page).getByRole("radio", { name: /It worked/ }).check();
  await detail(page).getByRole("button", { name: "Save verification" }).click();
  await expect(said(page)).toHaveText("Verification saved.");
  // Before it's signed: who did what, and whose name the sign-off will carry.
  await expect(detail(page)).toContainText(/Closing it signs it off as Dev User/);
  await expect(detail(page)).toContainText("You also reported it, recorded the cause, did 1 action and checked the fix.");
  await detail(page).getByRole("textbox", { name: /Sign-off note/ }).fill("New seal fitted; dry after a week");
  await detail(page).getByRole("button", { name: "Close report" }).click();
  await expect(said(page)).toHaveText(/Closed FR-\d+\./);
  await expect(status(page)).toHaveText("Closed");
  await expect(detail(page).locator(".fr-signoff")).toContainText(/^Closed on .* by Dev User: New seal fitted; dry after a week$/);
  await expect(detail(page)).toContainText("Closed: New seal fitted; dry after a week");
  await expect(row(page, `Report pump ${tag}`).locator(".tp-mini")).toHaveCount(0);
  // A link opens on the report.
  await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${p.pump.id}&report=${reportId}`);
  await expect(detail(page).locator(".pnl-title")).toContainText(/Seal leaking at the drive end/);
  await expect(status(page)).toHaveText("Closed");
  await expectHealthy(page, problems, { label: "failure reports", root: ".tx" });
});

test("Failure reports at 400 px: the ⋯ button offers New failure report…, the report is its own screen and nothing scrolls sideways", async ({ page, request, problems }) => {
  const tag = `q${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.circ.id}`);
  await phoneTree(page);
  const more = row(page, `Report circulation ${tag}`).getByRole("button", { name: /^Actions for / });
  await more.click();
  const menu = rowMenu(page, `Report circulation ${tag}`);
  // On the Summary tab it's under More › (Add a backup… took its place in the first ten, Dec 2026).
  const addReport = await subItem(page, menu, "More", "New failure report…");
  await expect(addReport).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "reports-phone-menu");
  await addReport.click();
  const dialog = page.getByRole("dialog", { name: "New failure report" });
  await expect(dialog).toContainText("Nothing fitted at this position");
  await dialog.getByRole("textbox", { name: /What happened/ }).fill(`Flow dropped to half ${tag}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await dialog.getByRole("button", { name: "Report it" }).click();
  await expect(dialog).toHaveCount(0);

  // The report, as its own screen, on the Failure reports tab.
  await expect.poll(() => query(page).get("report")).toBeTruthy();
  await expect(detail(page).locator(".pnl-title")).toContainText(/Flow dropped to half/);
  await expect(page.getByRole("tab", { name: "History", exact: true })).toHaveAttribute("aria-selected", "true");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "reports-phone-report");
  await detail(page).getByRole("button", { name: "Corrective actions", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);

  // Back to the list: the row stacks; the filters wrap.
  await detail(page).getByRole("button", { name: "Back to the list of reports" }).click();
  const list = page.getByRole("list", { name: "Failure reports" });
  await expect(list.getByRole("button", { name: /Flow dropped to half/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "reports-phone-list");
  await expectHealthy(page, problems, { label: "failure reports at 400 px", root: ".tx-detail" });
});

// Every label in a menu: its top level and the items under More › (the menu standard folds what
// doesn't fit in ten there).
async function menuLabels(page, menu) {
  const read = (loc) => loc.evaluateAll((els) => els.map((e) => e.dataset.label || e.textContent.trim()));
  const out = await read(menu.locator(":scope > [role='menuitem']"));
  if (out.includes("More")) {
    await menu.getByRole("menuitem", { name: "More", exact: true }).hover();
    const sub = page.getByRole("menu", { name: "More", exact: true });
    await expect(sub).toBeVisible();
    out.push(...await read(sub.getByRole("menuitem")));
  }
  return out;
}
