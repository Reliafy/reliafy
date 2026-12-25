// The Explorer's tabs (Operate › Assets › Explorer). Summary: the tree (positions)
// with the page about the row picked beside it. RCM: the tree and the RCM are
// one table: the same tree is its first column, each position's functions ›
// functional failures › failure modes nested in it, the RCM's columns beside
// every row; adding from a row's menu (right-click, ⋯, Shift+F10) grows the
// tree; the selected row stays put
// across the tabs; it fits the window; the keyboard; the tree's ⋯ menu (Arrange
// by, the levels, Show only, Reset); full screen.
// Each test makes its own small plant through the API.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { details, openColumns, reveal, pickTab } from "./explorer.js";

const M = "/api/maintenance";
// With SMOKE_SHOTS_DIR set, the decision dialog's states are saved there too (for the pull request).
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

async function plant(request, tag) {
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), `${path}: ${res.status()} ${await res.text()}`).toBeTruthy();
    return res.json();
  };
  const top = await post(`${M}/positions`, {
    name: `Rcm plant ${tag}`,
    description: "A long description about the plant. ".repeat(20),
  });
  const pump = await post(`${M}/positions`, { name: `Rcm pump ${tag}`, parent_id: top.id });
  const motor = await post(`${M}/positions`, { name: `Rcm motor ${tag}`, parent_id: pump.id });
  // Several functions, each with several functional failures, each with several modes.
  const fns = [];
  for (const f of ["Pump water", "Contain the water"]) {
    const fn = await post(`${M}/positions/${pump.id}/functions`, { text: `${f} ${tag}` });
    fns.push(fn);
    for (const x of ["No flow", "Low flow"]) {
      const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `${x} ${f} ${tag}` });
      for (const mo of ["Bearing seizes", "Seal leaks"]) {
        await post(`${M}/positions/${pump.id}/failure-modes`, { text: `${mo} ${x} ${f} ${tag}`, functional_failure_id: ff.id });
      }
    }
  }
  const mode = await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Coupling fails ${tag}` }); // under none
  const res = await request.put(`${M}/failure-modes/${mode.id}/decision`, {
    data: { consequence: "operational", decision: { outcome: "rtf", rtf_basis: "random", evidence: { type: "model", id: "sample-model-bearings-weibull" } } },
  });
  expect(res.ok()).toBeTruthy();
  await post(`${M}/positions/${pump.id}/fit`, { new_item: { name: `Rcm unit ${tag}`, serial: `RU-${tag}` }, on: "2025-06-02" });
  return { top, pump, motor, fns, mode };
}

const table = (page) => page.getByRole("treegrid", { name: /and their RCM/ });
const tree = (page) => page.getByRole("tree", { name: "Positions" });
const trow = (page, name) => table(page).getByRole("row", { name: new RegExp(name) });
// Picked by its tree cell (a click mid-row could land on a cell's own button).
const pickRow = (page, name) => trow(page, name).locator(".tt-tree, .tt-l1").first().click();
const treeitem = (page, name) => page.getByRole("treeitem", { name: new RegExp(`^${name}`) });
const overflow = (page) => page.evaluate(() => {
  const el = document.documentElement;
  return { down: el.scrollHeight - innerHeight, side: el.scrollWidth - innerWidth };
});
const topOf = async (locator) => Math.round((await locator.boundingBox()).y);
// A row's place on screen (the tree's scroll area starts at the same height on
// both tabs, so the row picked stays exactly where it was).
const placeOf = async (page, locator) => topOf(locator);
// The tree's ⋯ menu: its button, and the menu once open.
const menuButton = (page) => page.getByRole("button", { name: /^Tree options/ });
const treeMenu = (page) => page.getByRole("menu", { name: "Tree options" });
async function openTreeMenu(page) {
  if (!(await treeMenu(page).isVisible())) await menuButton(page).click();
  await expect(treeMenu(page)).toBeVisible();
  return treeMenu(page);
}

test("RCM: the tree and the RCM are one table; Summary: the tree and the page; the row stays put", async ({ page, request, problems }) => {
  const tag = `t${Date.now()}`;
  const p = await plant(request, tag);
  // Wide enough for the usual columns to include the Evidence check (once evidence is linked).
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  // Summary: the tree (positions only) and the page beside it.
  await expect(tree(page)).toBeVisible();
  await expect(table(page)).toHaveCount(0);
  await expect(details(page).getByRole("heading", { name: `Rcm pump ${tag}` })).toBeVisible();
  await expect(page.getByText(`Pump water ${tag}`)).toHaveCount(0);
  const before = await placeOf(page, treeitem(page, `Rcm pump ${tag}`));

  await pickTab(page, "RCM");
  await expect(page).toHaveURL(/tab=rcm/);
  // One table: no tree of its own beside it, the positions and their RCM in the same rows.
  await expect(table(page)).toBeVisible();
  await expect(page.getByRole("tree")).toHaveCount(0);
  await expect(table(page).getByRole("columnheader", { name: "Decision" })).toBeVisible();
  await expect(trow(page, `^Rcm plant ${tag}`)).toBeVisible();
  const pumpRow = trow(page, `^Rcm pump ${tag}`);
  await expect(pumpRow).toHaveAttribute("aria-selected", "true");
  expect(await placeOf(page, pumpRow)).toBe(before); // the selected row didn't move in the tree
  // Its functions, failures and modes, nested under it (several of each).
  await expect(trow(page, `^Function: Pump water ${tag}`)).toBeVisible();
  await expect(trow(page, `^Function: Contain the water ${tag}`)).toBeVisible();
  await expect(trow(page, `Functional failure: Low flow Pump water ${tag}`)).toBeVisible();
  await expect(trow(page, `Failure mode: Seal leaks Low flow Pump water ${tag}`)).toBeVisible();
  await trow(page, `^Function: Pump water ${tag}`).locator(".tp-chev").click(); // close two: the rest comes into view
  await trow(page, `^Function: Contain the water ${tag}`).locator(".tp-chev").click();
  await expect(trow(page, "Not under a functional failure").first()).toBeVisible();
  await expect(trow(page, `Coupling fails ${tag}`).getByText("Contradicted")).toBeVisible();
  // RCM is by position: Locations waits for Summary (the greyed switch says so).
  const sw = page.getByRole("radiogroup", { name: "Arrange by" });
  await expect(sw).toHaveAttribute("aria-disabled", "true");
  // Why it's locked is said on the page (#1383), on the line under the tree's title (#1398).
  await expect(page.locator(".tp-title-row .reason")).toHaveText(/RCM is by position/);
  await expect(sw.getByRole("radio", { name: "Positions" })).toHaveAttribute("aria-checked", "true");
  await sw.getByRole("radio", { name: "Locations" }).click({ force: true }); // greyed: nothing happens
  await expect(page).toHaveURL(/arrange=positions/);
  const menu = await openTreeMenu(page);
  await expect(menu.getByRole("menuitemradio", { name: "Locations" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);

  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(tree(page)).toBeVisible();
  await expect(page.getByText(`Pump water ${tag}`)).toHaveCount(0);
  await expect(treeitem(page, `Rcm pump ${tag}`)).toHaveAttribute("aria-selected", "true");
  expect(await placeOf(page, treeitem(page, `Rcm pump ${tag}`))).toBe(before);
  // The plant's long description: two lines, and Show all opens the whole of it in place.
  await treeitem(page, `Rcm plant ${tag}`).click();
  await details(page).getByRole("button", { name: /^Show all/ }).click();
  await expect(details(page).getByRole("button", { name: /^Show less/ })).toHaveAttribute("aria-expanded", "true");
  await expectHealthy(page, problems, { label: "explorer one table" });
});

// The dialog that asks for a new row's words, answered.
async function ask(page, title, text) {
  const d = page.getByRole("dialog", { name: title });
  await d.getByRole("textbox").first().fill(text); // Add a function has optional boxes after it
  await d.getByRole("button", { name: title.replace(/^Add an? /, "Add ") }).click();
}
// A row menu's Add … opens the row's details on that list's add row: a new
// row of the list, its box focused; Enter writes it (no dialog).
async function typeIn(page, label, text) {
  const box = page.getByRole("complementary", { name: "Details" }).getByRole("textbox", { name: label });
  await expect(box).toBeFocused();
  await box.fill(text);
  await box.press("Enter");
  await expect(box).toHaveCount(0);
}
const rowMenu = (page, name) => page.getByRole("menu", { name: new RegExp(`^Actions for ${name}`) });
// Right-click a row on its tree cell, and pick from its menu.
async function fromMenu(page, rowName, menuName, item) {
  await trow(page, rowName).locator(".tt-tree, .tt-l1").first().click({ button: "right" });
  await rowMenu(page, menuName).getByRole("menuitem", { name: item, exact: true }).click();
}

test("adding from each row's menu grows the tree: a function, its failures and modes", async ({ page, request, problems }) => {
  const tag = `g${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.motor.id}&tab=rcm`);
  // No "Add …" rows in the table: the motor's own row says how to start (its row menu's Add function).
  await expect(table(page)).toBeVisible();
  await expect(table(page).getByText(/^Add a (function|functional failure|failure mode)$/)).toHaveCount(0);
  await expect(trow(page, `^Rcm motor ${tag}`).locator(".tt-empty-hint"))
    .toHaveText("No functions yet. Right-click the position (or press its ⋯) and choose Add function.");
  await expect(page.locator(".tt-top")).not.toContainText("No functions yet");
  // The heading has no Add button: adding is the row menu's.
  await expect(page.locator(".tt-headslot").getByRole("button", { name: "Add function", exact: true })).toHaveCount(0);
  await fromMenu(page, `^Rcm motor ${tag}`, `Rcm motor ${tag}`, "Add function");
  await ask(page, "Add a function", `Turn the shaft ${tag}`);
  const fn = trow(page, `^Function: Turn the shaft ${tag}`);
  await expect(fn).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("complementary", { name: "Details" })).toBeVisible();
  await expect(table(page).locator(".tt-empty-hint")).toHaveCount(0);
  // Right-click the position: Add function.
  await fromMenu(page, `^Rcm motor ${tag}`, `Rcm motor ${tag}`, "Add function");
  await ask(page, "Add a function", `Stay cool ${tag}`);
  await expect(trow(page, `^Function: Stay cool ${tag}`)).toHaveAttribute("aria-selected", "true");
  // Right-click a function: Add functional failure; its details open on their add row, typed in
  // place; the new row shows under it in the tree, the function still picked.
  await fromMenu(page, `^Function: Turn the shaft ${tag}`, `Function: Turn the shaft ${tag}`, "Add functional failure");
  await typeIn(page, "New functional failure", `Shaft stops ${tag}`);
  const ff = trow(page, `^Functional failure: Shaft stops ${tag}`);
  await expect(ff).toBeVisible();
  await expect(fn).toHaveAttribute("aria-selected", "true");
  await expect(fn).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByText("Added the functional failure.")).toBeVisible();
  // Right-click the functional failure: Add failure mode (twice).
  for (const m of ["Winding burnt", "Bearing worn"]) {
    await fromMenu(page, `^Functional failure: Shaft stops ${tag}`, `Functional failure: Shaft stops ${tag}`, "Add failure mode");
    await typeIn(page, "New failure mode", `${m} ${tag}`);
    await expect(trow(page, `^Failure mode: ${m} ${tag}`)).toBeVisible();
  }
  await expect(ff).toHaveAttribute("aria-expanded", "true");
  const sheet = await (await request.get(`${M}/positions/${p.motor.id}/rcm?scope=this`)).json();
  expect(sheet.positions[0].functions.map((f) => f.text)).toEqual([`Turn the shaft ${tag}`, `Stay cool ${tag}`]);
  expect(sheet.positions[0].functions[0].failures[0].modes.map((m) => m.text)).toEqual([`Winding burnt ${tag}`, `Bearing worn ${tag}`]);
  // A failure mode's menu: decide, edit, delete; Delete asks first (the counted dialog), then offers Undo.
  await fromMenu(page, `^Failure mode: Bearing worn ${tag}`, `Failure mode: Bearing worn ${tag}`, "Delete…");
  const delMode = page.getByRole("alertdialog", { name: `Delete “Bearing worn ${tag}”?` });
  await expect(delMode).toContainText("Nothing else is under it.");
  // The mode's details have arrived: a read of it still on its way would find it gone.
  await expect(page.locator(".mresp-links")).toBeVisible();
  await delMode.getByRole("button", { name: "Delete the failure mode" }).click();
  await expect(trow(page, `^Failure mode: Bearing worn ${tag}`)).toHaveCount(0);
  await page.locator(".toast-screen").getByRole("button", { name: "Undo" }).click();
  await expect(trow(page, `^Failure mode: Bearing worn ${tag}`)).toHaveCount(1);
  await expectHealthy(page, problems, { label: "tree grows" });
});

test("a row's menu: Shift+F10 and the Menu key, the arrows, Esc, the ⋯ button; fields keep the browser's menu", async ({ page, request, problems }) => {
  const tag = `m${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 720 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  const fnName = `Function: Pump water ${tag}`;
  const fn = trow(page, `^${fnName}`);
  await trow(page, `^Rcm pump ${tag}`).focus();
  await page.keyboard.press("ArrowDown");
  await expect(fn).toBeFocused();
  // Shift+F10: the menu, its first item focused; the arrows move; Esc closes and the row has the focus back.
  await page.keyboard.press("Shift+F10");
  const menu = rowMenu(page, fnName);
  await expect(menu).toBeVisible();
  // The menu standard: the general section, the adds, More › (Move up / down from the keyboard),
  // then Delete… after a line.
  await expect(menu.locator(":scope > [role='menuitem']")).toHaveText(["Open", /^Rename…/, "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a performance standard…", "Add functional failure", "More", "Delete…"]);
  await expect(menu.getByRole("menuitem", { name: "Open", exact: true })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("menuitem", { name: "Rename…", exact: true })).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp"); // round to the last
  await expect(menu.getByRole("menuitem", { name: "Delete…", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(fn).toBeFocused();
  // The Menu key; Enter chooses: Rename… opens the function's text in a dialog (with its counter).
  await page.keyboard.press("ContextMenu");
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("menuitem", { name: "Open", exact: true })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  const editDialog = page.getByRole("dialog", { name: "Edit the function" });
  const editor = editDialog.getByRole("textbox", { name: "What must this position do?" });
  await expect(editor).toBeFocused();
  await expect(editor).toHaveValue(`Pump water ${tag}`);
  // Right-click in the field: the browser's own menu, not the row's.
  await editor.click({ button: "right" });
  await expect(page.getByRole("menu")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(editDialog).toHaveCount(0);
  // A failure mode's description is still edited in place.
  const modeRow = trow(page, `^Failure mode: Seal leaks No flow Pump water ${tag}`);
  await modeRow.locator(".tt-tree").click({ button: "right" });
  await rowMenu(page, "Failure mode: Seal leaks").getByRole("menuitem", { name: "Rename…", exact: true }).click();
  const inPlace = table(page).getByRole("textbox", { name: `Function, standard, failure, mode or task of Seal leaks No flow Pump water ${tag}` });
  await expect(inPlace).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(inPlace).toHaveCount(0);
  // The ⋯ button: hidden until the row is hovered; it opens the same menu.
  const mode = trow(page, `^Failure mode: Bearing seizes No flow Pump water ${tag}`);
  const more = mode.getByRole("button", { name: /^Actions for / });
  await expect(more).toHaveCSS("opacity", "0");
  await mode.hover();
  await expect(more).toHaveCSS("opacity", "1");
  await more.click();
  await rowMenu(page, "Failure mode: Bearing seizes").getByRole("menuitem", { name: "Decide…" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // A click outside closes it, and so does a scroll.
  await fn.locator(".tt-tree").click({ button: "right" });
  await expect(menu).toBeVisible();
  await page.locator(".tt-headslot .td-title").click();
  await expect(menu).toHaveCount(0);
  await fn.locator(".tt-tree").click({ button: "right" });
  await expect(menu).toBeVisible();
  await page.locator(".tp-scroll").evaluate((el) => { el.scrollTop += 60; });
  await expect(menu).toHaveCount(0);
  // Near the window's right edge it stays on screen.
  // The scroll closed the menu; back to the top, so the row isn't under the sticky rows above it
  // (the tree is one asset's, short enough that the scroll above leaves it there), then in view.
  await page.locator(".tp-scroll").evaluate((el) => { el.scrollTop = 0; });
  await reveal(page, fn);
  const box = await fn.boundingBox();
  await page.mouse.click(Math.min(1276, box.x + box.width - 2), box.y + box.height / 2, { button: "right" });
  const mbox = await menu.boundingBox();
  expect(mbox.x + mbox.width).toBeLessThanOrEqual(1280 - 7);
  expect(mbox.y + mbox.height).toBeLessThanOrEqual(720);
  await page.keyboard.press("Escape");
  // The heading of failure modes under no functional failure: its menu adds one there, in its
  // details, on their add row (typed in place).
  const loose = trow(page, "Not under a functional failure").first();
  await loose.getByRole("button", { name: /^Actions for / }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: "Add a failure mode…" }).click();
  const looseBox = page.getByRole("complementary", { name: "Details" }).getByRole("textbox", { name: "New failure mode" });
  await expect(looseBox).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(looseBox).toHaveCount(0);
  await expectHealthy(page, problems, { label: "row menu keyboard", root: ".tx" });
});

test("a row's menu in full screen: it opens inside it, and Esc closes the menu before full screen", async ({ page, request, problems }) => {
  await page.addInitScript(() => {
    for (const k of ["requestFullscreen", "webkitRequestFullscreen"]) {
      delete Element.prototype[k];
      delete HTMLElement.prototype[k];
    }
    for (const k of ["exitFullscreen", "webkitExitFullscreen"]) delete Document.prototype[k];
  });
  const tag = `x${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await page.keyboard.press("f");
  await expect(page.locator(".tx.is-full")).toBeVisible();
  const fnName = `Function: Pump water ${tag}`;
  await trow(page, `^${fnName}`).locator(".tt-tree").click({ button: "right" });
  const menu = rowMenu(page, fnName);
  await expect(menu).toBeVisible();
  expect(await page.evaluate(() => document.querySelector(".tx.is-full").contains(document.querySelector("[role=menu]")))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(page.locator(".tx.is-full")).toBeVisible();
  await expectHealthy(page, problems, { label: "row menu full screen", root: ".tx" });
});

test("at 400 px each row shows its ⋯: a tap opens the menu, and adding works", async ({ page, request, problems }) => {
  const tag = `q${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await expect(table(page)).toBeVisible();
  const fnName = `Function: Contain the water ${tag}`;
  const more = trow(page, `^${fnName}`).getByRole("button", { name: /^Actions for / });
  await expect(more).toHaveCSS("opacity", "1");
  const size = await more.boundingBox();
  expect(Math.min(size.width, size.height)).toBeGreaterThanOrEqual(32);
  await more.click();
  const menu = rowMenu(page, fnName);
  // On a phone the details panel edits the description: Rename… is greyed, saying so.
  await expect(menu.locator(":scope > [role='menuitem']")).toHaveText(["Open", /^Rename…/, "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a performance standard…", "Add functional failure", "More", "Delete…"]);
  const mbox = await menu.boundingBox();
  expect(mbox.x).toBeGreaterThanOrEqual(0);
  expect(mbox.x + mbox.width).toBeLessThanOrEqual(400);
  expect((await overflow(page)).side).toBe(0);
  await menu.getByRole("menuitem", { name: "Add functional failure" }).click();
  // The details sheet, on its add row: the new row fits.
  const newBox = page.getByRole("complementary", { name: "Details" }).getByRole("textbox", { name: "New functional failure" });
  await expect(newBox).toBeFocused();
  expect((await overflow(page)).side).toBe(0);
  await typeIn(page, "New functional failure", `Leaks out ${tag}`);
  await expect(page.getByRole("complementary", { name: "Details" }).getByRole("button", { name: `Leaks out ${tag}` })).toBeVisible();
  expect((await overflow(page)).side).toBe(0);
  await expectHealthy(page, problems, { label: "row menu at 400 px", root: ".tx" });
});

test("keyboard: walk from a position into its functions and modes, Enter for the details", async ({ page, request, problems }) => {
  const tag = `k${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  const pumpRow = trow(page, `^Rcm pump ${tag}`);
  await pumpRow.focus();
  await page.keyboard.press("ArrowDown");
  await expect(trow(page, `^Function: Pump water ${tag}`)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowLeft"); // close it
  await expect(trow(page, `Functional failure: No flow Pump water ${tag}`)).toHaveCount(0);
  await page.keyboard.press("ArrowRight"); // open it
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(trow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("complementary", { name: "Details" })).toBeVisible();
  await expectHealthy(page, problems, { label: "keyboard" });
});

for (const [w, h] of [[1440, 900], [1366, 768]]) {
  test(`the RCM tab fits ${w}x${h}: no page scroll, the table scrolls in its own area`, async ({ page, request, problems }) => {
    const tag = `f${w}${Date.now()}`;
    const p = await plant(request, tag);
    await page.setViewportSize({ width: w, height: h });
    await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
    await expect(table(page)).toBeVisible();
    expect(await overflow(page)).toEqual({ down: 0, side: 0 });
    await pickRow(page, `Failure mode: Seal leaks No flow Pump water ${tag}`);
    await expect(page.getByRole("complementary", { name: "Details" })).toBeVisible();
    expect(await overflow(page)).toEqual({ down: 0, side: 0 });
    await expectHealthy(page, problems, { label: `rcm fits ${w}`, root: ".tx" });
  });
}

test("the RCM tab's heading is two slim rows: the way up and the name with the … and Full screen, then the tabs; Columns… opens over it", async ({ page, request, problems }) => {
  const tag = `h${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 720 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.motor.id}&tab=rcm`);
  await expect(table(page)).toBeVisible();
  const bar = page.locator(".tt-headslot");
  // The bar: the position (its way up over its name) and two controls, the "…" and Full screen,
  // both control-md square like the tree pane's « and 8 px apart; nothing else.
  await expect(bar.getByRole("heading", { name: `Rcm motor ${tag}` })).toBeVisible();
  await expect(bar.getByRole("navigation", { name: "Breadcrumb" })).toContainText(`Rcm pump ${tag}`);
  await expect(bar.locator(".tt-actions > *")).toHaveCount(3);
  await expect(bar.getByRole("button", { name: `Export Rcm motor ${tag}` })).toBeVisible();
  await expect(bar.getByRole("button", { name: "More actions" })).toBeVisible();
  await expect(bar.getByRole("button", { name: "Full screen", exact: true })).toBeVisible();
  for (const name of ["Columns", "Add function", "Pin this branch"]) await expect(bar.getByRole("button", { name, exact: true })).toHaveCount(0);
  await expect(bar.getByRole("link", { name: "Open the full page" })).toHaveCount(0);
  const boxes = await bar.locator(".tt-actions button.icon-btn").evaluateAll((bs) => bs.map((b) => {
    const r = b.getBoundingClientRect();
    return { w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left), right: Math.round(r.right) };
  }));
  const md = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--control-md")));
  expect(boxes.map((b) => [b.w, b.h])).toEqual([[md, md], [md, md]]);
  expect(boxes[1].left - boxes[0].right).toBe(8);
  // The "…": the row's own menu (the menu standard) with the heading's Columns… and Open the full page.
  await bar.getByRole("button", { name: "More actions" }).click();
  expect(await menuLabels(page, page.getByRole("menu", { name: "More actions", exact: true })))
    .toEqual(expect.arrayContaining([expect.stringMatching(/^Import worksheet…/), "Export CSV", "Columns…", "Open the full page"]));
  await page.keyboard.press("Escape");
  await expect(bar.locator(".ovm-menu")).toBeHidden();
  await expect(bar.getByRole("tab")).toHaveCount(0);
  // Under it, the tabs: below the way up and the name.
  const tabs = page.locator(".tt-tabslot");
  await expect(tabs.getByRole("tab", { name: "RCM" })).toHaveAttribute("aria-selected", "true");
  expect(await topOf(tabs.getByRole("tab", { name: "RCM" })))
    .toBeGreaterThanOrEqual(Math.round((await bar.getByRole("heading").boundingBox()).y + (await bar.getByRole("heading").boundingBox()).height));
  // No second row of tree controls: they're in the tree's ⋯ menu.
  await expect(page.locator(".tt-top").getByRole("button", { name: "Open to level 1" })).toHaveCount(0);
  await expect(page.locator(".tt-top").getByRole("button", { name: "Not analysed" })).toHaveCount(0);
  const heights = await page.evaluate(() => {
    const h = (s) => Math.round(document.querySelector(s).getBoundingClientRect().height);
    return { bar: h(".tt-bar"), all: h(".tt-top") };
  });
  expect(heights.bar).toBeLessThanOrEqual(56);
  expect(heights.all).toBeLessThanOrEqual(92);
  // The table keeps its height: at least 18 rows in view at 1280x720.
  const rows = await page.evaluate(() => {
    const sc = document.querySelector(".tp-scroll").getBoundingClientRect();
    const head = document.querySelector(".tt-head").getBoundingClientRect().height;
    return [...document.querySelectorAll(".tp-body .tp-row")].filter((r) => {
      const b = r.getBoundingClientRect();
      return b.top >= sc.top + head - 1 && b.bottom <= sc.bottom + 1;
    }).length;
  });
  expect(rows).toBeGreaterThanOrEqual(Math.min(18, await page.locator(".tp-body .tp-row").count()));
  // The way up goes up.
  await bar.getByRole("navigation", { name: "Breadcrumb" }).getByRole("button", { name: `Rcm pump ${tag}` }).click();
  await expect(trow(page, `^Rcm pump ${tag}`)).toHaveAttribute("aria-selected", "true");
  // Columns… (in the "…") opens over the table, its last choice not cut off.
  const list = await openColumns(page);
  const reset = list.getByRole("button", { name: "Show the usual columns" });
  const box = await reset.boundingBox();
  expect(await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest(".rw-pop"),
    [box.x + box.width / 2, box.y + box.height / 2])).toBe(true);
  await list.getByRole("checkbox", { name: "Evident or hidden" }).check();
  await expect(table(page).getByRole("columnheader", { name: "Evident or hidden" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(list).toHaveCount(0);
  expect(await overflow(page)).toEqual({ down: 0, side: 0 });
  await expectHealthy(page, problems, { label: "rcm slim header", root: ".tx" });
});

test("at 400 px nothing scrolls sideways, on either tab; a mode opens as a sheet", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  expect((await overflow(page)).side).toBe(0);
  await pickTab(page, "RCM");
  await expect(table(page)).toBeVisible();
  expect((await overflow(page)).side).toBe(0);
  await pickRow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`);
  const sheet = page.getByRole("complementary", { name: "Details" });
  await expect(sheet).toBeVisible();
  // It takes the whole width, not a side panel's 340 px.
  await expect.poll(() => sheet.evaluate((n) => { const b = n.getBoundingClientRect(); return [b.left, b.width]; })).toEqual([0, 400]);
  expect((await overflow(page)).side).toBe(0);
  await expect(page.getByRole("button", { name: "Full screen", exact: true })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "rcm at 400 px", root: ".tx" });
});

// The dialog's top and middle (on screen) are the dialog itself, not the
// details sheet over it.
const onTop = (dialog) => dialog.evaluate((el) => {
  const b = el.getBoundingClientRect();
  const x = b.x + b.width / 2;
  const bottom = Math.min(b.bottom, innerHeight);
  return [b.y + 20, (Math.max(b.y, 0) + bottom) / 2, bottom - 20].every((y) => el.contains(document.elementFromPoint(x, y)));
});

test("at 400 px the dialogs a sheet opens come up on top of it", async ({ page, request, problems }) => {
  const tag = `z${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  const sheet = page.getByRole("complementary", { name: "Details" });
  const closeSheet = async () => {
    await sheet.getByRole("button", { name: "Close the details" }).click();
    await expect(sheet).toHaveCount(0);
  };
  // A button in the sheet, or with `menu` a choice in its ⋯. `loaded`: words the dialog shows once its
  // list is in, and it's its full height.
  const check = async (button, label, { menu = false, loaded = "" } = {}) => {
    if (menu) await sheet.getByRole("button", { name: /^More/ }).click();
    await (menu ? page.getByRole("menuitem", { name: button }) : sheet.getByRole("button", { name: button })).click();
    const dialog = page.getByRole("dialog").or(page.getByRole("alertdialog")).last();
    await expect(dialog).toBeVisible();
    if (loaded) await expect(dialog).toContainText(loaded);
    expect(await onTop(dialog), `${label}: on top of the sheet`).toBe(true);
    await shot(page, `sheet-dialog-${label}-400`);
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  };
  // A mode with no decision: decided in the sheet by taps (step 2, then step 3's rows: no task, run to
  // failure, its reason), then Link evidence… (the evidence picker alone), then its Delete confirm.
  await pickRow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`);
  await expect(sheet).toBeVisible();
  await sheet.getByRole("radiogroup", { name: "Consequence category" }).getByRole("radio", { name: "Operational", exact: true }).click();
  const which = sheet.getByRole("radiogroup", { name: "Which task is worth doing?" });
  await which.getByRole("radio", { name: "No task is worth doing" }).click();
  await sheet.getByRole("radiogroup", { name: "What's done instead" }).getByRole("radio", { name: "Run to failure" }).click();
  await sheet.getByRole("radiogroup", { name: "Why run to failure?" }).getByRole("radio", { name: "Failures are random" }).click();
  await expect(sheet.locator(".pnl-status")).toContainText("Run to failure");
  expect((await overflow(page)).side).toBe(0);
  // "Saved the decision." is still showing: the dialog goes over it too, so its buttons are clear.
  await expect(page.locator(".toast-screen")).toContainText("Saved the decision.");
  await check("Link evidence…", "link-evidence", { loaded: "On this position" });
  await expect(sheet.getByRole("button", { name: /^Delete this/ })).toHaveCount(0); // not fixed under a thumb
  await check(/^Delete this failure mode/, "delete", { menu: true });
  // A functional failure: Link to a cause… (the link picker, a sheet itself on a phone).
  await closeSheet();
  await pickRow(page, `Functional failure: No flow Pump water ${tag}`);
  await expect(sheet).toBeVisible();
  await check("Link to a cause…", "link-cause");
  expect((await overflow(page)).side).toBe(0);
  await expectHealthy(page, problems, { label: "sheet dialogs at 400 px", root: ".tx" });
});

test("one search, and Show only in the tree's ⋯ menu: the RCM's text, Needs a decision, Not analysed", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await page.getByRole("searchbox", { name: "Filter the tree and its RCM" }).fill(`Seal leaks Low flow Contain`);
  // Every RCM spec's plant matches too: this one's row may be further down.
  await expect(await reveal(page, trow(page, `Failure mode: Seal leaks Low flow Contain the water ${tag}`))).toBeVisible();
  await expect(trow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`)).toHaveCount(0);
  await page.getByRole("searchbox", { name: "Filter the tree and its RCM" }).fill("");
  const menu = await openTreeMenu(page);
  await menu.getByRole("menuitemcheckbox", { name: "Needs a decision" }).click();
  // It stays open for the next change.
  await expect(menu.getByRole("menuitemcheckbox", { name: "Needs a decision" })).toHaveAttribute("aria-checked", "true");
  await expect(menu).toBeVisible();
  // (Bringing the row into view may scroll the tree, which closes the menu: open it again after.)
  await expect(await reveal(page, trow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`))).toBeVisible();
  await expect(trow(page, `Coupling fails ${tag}`)).toHaveCount(0); // decided
  await openTreeMenu(page);
  await menu.getByRole("menuitemcheckbox", { name: "Needs a decision" }).click();
  await menu.getByRole("menuitemcheckbox", { name: "Not analysed" }).click();
  await menu.getByRole("menuitem", { name: "Done" }).click();
  await expect(menu).toHaveCount(0);
  // The plant (no function), the pump (modes with no decision) and the motor
  // (no function): the plant's row would count them, but row markers are hidden (TREE_ROW_MARKERS).
  await expect(trow(page, `^Rcm plant ${tag}`).locator(".tp-mini")).toHaveCount(0);
  // The RCM's own filters are for its tab only.
  await page.getByRole("tab", { name: "Summary" }).click();
  await openTreeMenu(page);
  await expect(treeMenu(page).getByRole("menuitemcheckbox", { name: "Needs a decision" })).toHaveCount(0);
  await expect(treeMenu(page).getByRole("menuitemcheckbox", { name: "Not analysed" })).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Escape");
  await expectHealthy(page, problems, { label: "rcm chips" });
});

test("evidence against a decision says why under the failure mode's name; its rationale stays at the foot", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await (await reveal(page, trow(page, `Coupling fails ${tag}`))).click();
  const panel = page.locator("aside.rw-panel");
  await expect(panel.getByRole("heading", { level: 2, name: `Coupling fails ${tag}` })).toBeVisible();
  await expect(panel.locator(".pnl-answer")).toContainText(/β = [\d.]+ .* excludes 1/);
  await expect(panel.getByRole("region", { name: "Rationale", exact: true })).toContainText("Based on:");
  await expectHealthy(page, problems, { label: "a decision its evidence contradicts" });
});

test("full screen: F, a dialog on top, Esc, the row and tab kept", async ({ page, request, problems }) => {
  await page.addInitScript(() => {
    // The page's own full screen (as on an iPhone): Escape leaves it, as the app handles it.
    for (const k of ["requestFullscreen", "webkitRequestFullscreen"]) {
      delete Element.prototype[k];
      delete HTMLElement.prototype[k];
    }
    for (const k of ["exitFullscreen", "webkitExitFullscreen"]) delete Document.prototype[k];
  });
  const tag = `s${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await page.keyboard.press("f");
  await expect(page.getByRole("button", { name: "Exit full screen" })).toBeVisible();
  expect(await page.evaluate(() => {
    const r = document.querySelector(".tx.is-full").getBoundingClientRect();
    return [r.top, r.left, Math.round(r.width), Math.round(r.height)];
  })).toEqual([0, 0, ...(await page.evaluate(() => [innerWidth, innerHeight]))]);
  // A dialog opens on top, inside full screen (the row menu's Decide…).
  await fromMenu(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`, "Failure mode: Bearing seizes", "Decide…");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  expect(await page.evaluate(() => document.querySelector(".tx.is-full").contains(document.querySelector("[role=dialog]")))).toBe(true);
  await page.keyboard.press("Escape"); // the dialog first
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".tx.is-full")).toBeVisible();
  await page.locator(".tt-headslot .td-title").click();
  await page.keyboard.press("Escape"); // then full screen
  await expect(page.locator(".tx.is-full")).toHaveCount(0);
  await expect(trow(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tab", { name: "RCM" })).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "explorer full screen", root: ".tx" });
});

test("the tree's ⋯ menu: the levels, a filter with its count on the button, Reset, and the keyboard", async ({ page, request, problems }) => {
  await page.addInitScript(() => {
    for (const k of ["requestFullscreen", "webkitRequestFullscreen"]) {
      delete Element.prototype[k];
      delete HTMLElement.prototype[k];
    }
    for (const k of ["exitFullscreen", "webkitExitFullscreen"]) delete Document.prototype[k];
  });
  const tag = `o${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 720 });
  for (const t of ["summary", "rcm"]) {
    await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}${t === "rcm" ? "&tab=rcm" : ""}`);
    await expect(t === "rcm" ? table(page) : tree(page)).toBeVisible();
    // The same pane on both tabs: the title, the Positions / Locations switch and «; then the
    // search box with ⋯ beside it, and the counts; the rest is in the menu. No + button.
    await expect(page.locator(".tp-search-row").getByRole("button", { name: "Tree options", exact: true })).toBeVisible();
    await expect(page.locator(".tp-search-row").getByRole("searchbox")).toBeVisible();
    await expect(page.locator(".tp-title-row").getByRole("radiogroup", { name: "Arrange by" })).toBeVisible();
    await expect(page.locator(".tp-title-row").getByRole("button", { name: /^New / })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Open to level 1" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Overdue", exact: true })).toHaveCount(0);
  }

  // Summary: the keyboard opens it and walks it.
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(tree(page)).toBeVisible();
  await menuButton(page).focus();
  await page.keyboard.press("Enter");
  const menu = treeMenu(page);
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("menuitemradio", { name: "Open to level 1" })).toBeFocused(); // the first item
  await expect(menu.getByRole("menuitemradio", { name: "Open to level 2" })).toHaveAttribute("aria-checked", "true"); // the usual
  await expect(menu.getByRole("menuitemradio", { name: "Positions" })).toHaveCount(0); // the switch is in the heading
  await page.keyboard.press("ArrowDown"); // the next row: Close everything
  await expect(menu.getByRole("menuitemradio", { name: "Close everything" })).toBeFocused();
  await page.keyboard.press("ArrowUp"); // back to the levels, on the checked one
  await expect(menu.getByRole("menuitemradio", { name: "Open to level 2" })).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter"); // level 3
  await expect(menu).toBeVisible(); // it stays open
  await expect(menu.getByRole("menuitemradio", { name: "Open to level 3" })).toHaveAttribute("aria-checked", "true");
  await expect(treeitem(page, `Rcm motor ${tag}`)).toBeVisible(); // level 3
  await expect(menuButton(page)).toHaveAccessibleName("Tree options: 1 changed");
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect(menuButton(page)).toBeFocused();

  // Close everything from the menu, then a row opened by hand: no level is ticked.
  await openTreeMenu(page);
  await menu.getByRole("menuitemradio", { name: "Close everything" }).click();
  await expect(treeitem(page, `Rcm pump ${tag}`)).toHaveCount(0);
  await page.keyboard.press("Escape");
  await (await reveal(page, treeitem(page, `Rcm plant ${tag}`))).locator(".tp-chev").click();
  await expect(treeitem(page, `Rcm pump ${tag}`)).toBeVisible();
  await expect(menuButton(page)).toHaveAccessibleName("Tree options");
  await openTreeMenu(page);
  await expect(menu.locator("[role=menuitemradio][aria-checked=true]")).toHaveCount(0);
  await expect(menu.getByRole("menuitem", { name: "Reset to the usual view" })).toHaveCount(0);

  // A filter: ticked, its count on the button and the words by the counts; a click outside closes the menu.
  await menu.getByRole("menuitemcheckbox", { name: "Not analysed" }).click();
  await expect(menu.getByRole("menuitemcheckbox", { name: "Not analysed" })).toHaveAttribute("aria-checked", "true");
  await menu.getByRole("menuitemcheckbox", { name: "Open work" }).click(); // nothing has open work
  await expect(menuButton(page)).toHaveAccessibleName("Tree options: 2 changed");
  await expect(page.locator(".tm-count")).toHaveText("2");
  await page.getByRole("heading", { name: "Explorer", exact: true }).click();
  await expect(menu).toHaveCount(0);
  await expect(page.locator(".tp-status")).toContainText("Showing only Open work and Not analysed");
  await expect(treeitem(page, `Rcm pump ${tag}`)).toHaveCount(0);
  // Reset: back to the usual view, every row back.
  await openTreeMenu(page);
  await menu.getByRole("menuitem", { name: "Reset to the usual view" }).click();
  await expect(menuButton(page)).toHaveAccessibleName("Tree options");
  await expect(page.locator(".tm-count")).toHaveCount(0);
  await expect(menu.getByRole("menuitemcheckbox", { name: "Not analysed" })).toHaveAttribute("aria-checked", "false");
  await expect(menu).toBeVisible();
  await expect(menu.locator(":focus")).toHaveCount(1); // the focus stays in the menu
  await page.keyboard.press("End");
  await expect(menu.getByRole("menuitem", { name: "Done" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(menu).toHaveCount(0);
  await expect(menuButton(page)).toBeFocused();
  await expect(treeitem(page, `Rcm pump ${tag}`)).toBeVisible();

  // Locations is on show in the heading's switch: not counted on ⋯, and the menu keeps its levels.
  await page.getByRole("radiogroup", { name: "Arrange by" }).getByRole("radio", { name: "Locations" }).click();
  await expect(page).toHaveURL(/arrange=locations/);
  await expect(menuButton(page)).toHaveAccessibleName("Tree options");
  await openTreeMenu(page);
  await expect(menu.getByRole("menuitemradio", { name: "Open to level 1" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("radiogroup", { name: "Arrange by" }).getByRole("radio", { name: "Positions" }).click();
  await expect(page).toHaveURL(/arrange=positions/);

  // In full screen it opens inside it, and F doesn't leave while it's open.
  await page.locator("body").click({ position: { x: 5, y: 300 } });
  await page.keyboard.press("f");
  await expect(page.locator(".tx.is-full")).toBeVisible();
  await openTreeMenu(page);
  expect(await page.evaluate(() => document.querySelector(".tx.is-full").contains(document.querySelector(".tm-menu")))).toBe(true);
  await page.keyboard.press("Escape"); // the menu first
  await expect(menu).toHaveCount(0);
  await expect(page.locator(".tx.is-full")).toBeVisible();
  await expectHealthy(page, problems, { label: "tree menu", root: ".tx" });
});

// A smaller plant for the tests below (the suite shares the server's limit on
// changes a minute): a plant, its pump and the pump's motor; the pump's two
// functions, three functional failures and two failure modes.
async function smallPlant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const top = await post(`${M}/positions`, { name: `Rcm plant ${tag}` });
  const pump = await post(`${M}/positions`, { name: `Rcm pump ${tag}`, parent_id: top.id });
  const motor = await post(`${M}/positions`, { name: `Rcm motor ${tag}`, parent_id: pump.id });
  const water = await post(`${M}/positions/${pump.id}/functions`, { text: `Pump water ${tag}` });
  const none = await post(`${M}/functions/${water.id}/failures`, { text: `No flow Pump water ${tag}` });
  const low = await post(`${M}/functions/${water.id}/failures`, { text: `Low flow Pump water ${tag}` });
  await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Bearing seizes No flow Pump water ${tag}`, functional_failure_id: none.id });
  await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Seal leaks Low flow Pump water ${tag}`, functional_failure_id: low.id });
  const contain = await post(`${M}/positions/${pump.id}/functions`, { text: `Contain the water ${tag}` });
  await post(`${M}/functions/${contain.id}/failures`, { text: `No flow Contain the water ${tag}` });
  return { top, pump, motor };
}

// Hold a request back a moment, so what a dialog shows while it's on its way can be seen.
const slow = (page, glob, method) => page.route(glob, async (route) => {
  if (route.request().method() === method) await new Promise((r) => setTimeout(r, 600));
  await route.continue();
});
const sent = (page, method, ending) => {
  const out = [];
  page.on("request", (r) => { if (r.method() === method && new URL(r.url()).pathname.endsWith(ending)) out.push(r.url()); });
  return out;
};

test("adding, deleting and deciding go once: a double-click, three clicks at once, Enter twice", async ({ page, request, problems }) => {
  const tag = `o${Date.now()}`;
  const p = await smallPlant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.motor.id}&tab=rcm`);
  await slow(page, `**${M}/positions/${p.motor.id}/functions`, "POST");
  const posts = sent(page, "POST", `/positions/${p.motor.id}/functions`);
  // Add function is the position's row menu's (the heading has no Add button).
  const add = { click: () => fromMenu(page, `^Rcm motor ${tag}`, `Rcm motor ${tag}`, "Add function") };
  const dialog = page.getByRole("dialog", { name: "Add a function" });
  // Add function asks once; a double-click on the dialog's button adds once, saying so meanwhile.
  await add.click();
  await expect(dialog).toBeVisible();
  await dialog.getByRole("textbox").first().fill(`Double ${tag}`);
  await dialog.getByRole("button", { name: "Add function" }).dblclick();
  await expect(dialog.getByRole("button", { name: "Adding…" })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeDisabled();
  await expect(dialog).toHaveCount(0);
  await expect(trow(page, `^Function: Double ${tag}`)).toHaveCount(1);
  // Three clicks in one go.
  await add.click();
  await dialog.getByRole("textbox").first().fill(`Triple ${tag}`);
  await dialog.getByRole("button", { name: "Add function" }).evaluate((b) => { b.click(); b.click(); b.click(); });
  await expect(dialog).toHaveCount(0);
  // Enter twice.
  await add.click();
  await dialog.getByRole("textbox").first().fill(`Enter ${tag}`);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  const sheet = await (await request.get(`${M}/positions/${p.motor.id}/rcm?scope=this`)).json();
  expect(sheet.positions[0].functions.map((f) => f.text)).toEqual([`Double ${tag}`, `Triple ${tag}`, `Enter ${tag}`]);
  expect(posts).toHaveLength(3);
  for (const f of ["Double", "Triple", "Enter"]) await expect(trow(page, `^Function: ${f} ${tag}`)).toHaveCount(1);

  // A functional failure and a failure mode from a row's menu, typed in place, Enter
  // pressed twice: one each (the second Enter comes while the first is saving).
  const failPosts = sent(page, "POST", "/failures");
  const modePosts = sent(page, "POST", "/failure-modes");
  await fromMenu(page, `^Function: Double ${tag}`, `Function: Double ${tag}`, "Add functional failure");
  const details = page.getByRole("complementary", { name: "Details" });
  const ffBox = details.getByRole("textbox", { name: "New functional failure" });
  await ffBox.fill(`Stops ${tag}`);
  await ffBox.press("Enter");
  await ffBox.press("Enter").catch(() => {});
  await expect(ffBox).toHaveCount(0);
  await fromMenu(page, `^Functional failure: Stops ${tag}`, `Functional failure: Stops ${tag}`, "Add failure mode");
  const fmBox = details.getByRole("textbox", { name: "New failure mode" });
  await fmBox.fill(`Burns out ${tag}`);
  await fmBox.press("Enter");
  await fmBox.press("Enter").catch(() => {});
  await expect(fmBox).toHaveCount(0);
  expect(failPosts).toHaveLength(1);
  expect(modePosts).toHaveLength(1);
  await expect(trow(page, `^Functional failure: Stops ${tag}`)).toHaveCount(1);
  await expect(trow(page, `^Failure mode: Burns out ${tag}`)).toHaveCount(1);

  // Deciding: a double-click on Apply saves once.
  await slow(page, `**${M}/failure-modes/*/decision`, "PUT");
  const puts = sent(page, "PUT", "/decision");
  await fromMenu(page, `^Failure mode: Burns out ${tag}`, `Failure mode: Burns out ${tag}`, "Decide…");
  const decide = page.getByRole("dialog", { name: /^Decision/ });
  // The default actions show once "No task is worth doing" is picked.
  await decide.getByRole("radio", { name: /No task is worth doing/ }).click();
  await decide.getByRole("radio", { name: /Run to failure/ }).click();
  await decide.getByRole("radio", { name: "Failures are random" }).click();
  await decide.getByRole("button", { name: "Apply" }).dblclick();
  await expect(decide.getByRole("button", { name: "Saving…" })).toBeDisabled();
  await expect(decide).toHaveCount(0);
  expect(puts).toHaveLength(1);

  // A rename from the panel: Enter, then leaving the field, saves once.
  const patches = sent(page, "PATCH", "");
  await page.getByRole("complementary", { name: "Details" }).locator(".rw-title-btn").click();
  const desc = page.getByRole("complementary", { name: "Details" }).getByRole("textbox", { name: /Description/ });
  await desc.fill(`Burns out fast ${tag}`);
  await desc.press("Tab");
  await expect(trow(page, `^Failure mode: Burns out fast ${tag}`)).toHaveCount(1);
  expect(patches).toHaveLength(1);

  // Deleting: a double-click on the dialog's button deletes once (the count before it is a dry run).
  const deletes = sent(page, "DELETE", "");
  await fromMenu(page, `^Function: Triple ${tag}`, `Function: Triple ${tag}`, "Delete…");
  const confirm = page.getByRole("alertdialog", { name: new RegExp(`^Delete “Triple ${tag}”`) });
  await confirm.getByRole("button", { name: "Delete the function" }).dblclick();
  await expect(confirm).toHaveCount(0);
  await expect(trow(page, `^Function: Triple ${tag}`)).toHaveCount(0);
  expect(deletes.filter((u) => !u.includes("dry_run"))).toHaveLength(1);
  await expectHealthy(page, problems, { label: "once only", root: ".tx" });
});

test("the decision dialog says what's missing: the interval a schedule needs, why run to failure, and when no task is made", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const p = await smallPlant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await fromMenu(page, `Failure mode: Bearing seizes No flow Pump water ${tag}`, "Failure mode: Bearing seizes", "Decide…");
  const dialog = page.getByRole("dialog", { name: /^Decision/ });
  const apply = dialog.getByRole("button", { name: "Apply" });
  const why = dialog.locator(".modal-foot > [role=status]");
  await expect(apply).toBeDisabled();
  await expect(why).toHaveText("Choose a maintenance decision.");
  // Run to failure (behind "No task is worth doing"): Apply waits for the reason, and says so.
  await expect(dialog.getByRole("radio", { name: /Run to failure/ })).toHaveCount(0);
  await dialog.getByRole("radio", { name: /No task is worth doing/ }).click();
  await dialog.getByRole("radio", { name: /Run to failure/ }).click();
  await expect(apply).toBeDisabled();
  await expect(why).toHaveText("Choose why it can run to failure.");
  await expect(apply).toHaveAccessibleDescription("Choose why it can run to failure.");
  await shot(page, "decide-rtf-hint");
  await dialog.getByRole("radio", { name: "Failures are random" }).click();
  await expect(apply).toBeEnabled();
  await expect(why).toHaveText("");
  // Fixed interval and failure finding: the interval is needed, marked and said.
  // Back to the tasks: "Task(s) worth doing" unselects "No task is worth doing", and the first
  // task's kind is chosen under it (step 3 is a yes or no, each task of its own kind). Failure
  // finding is offered on a hidden failure (and while the question is still open, as here);
  // Evident takes it off the list, Hidden brings it back.
  await dialog.getByRole("radio", { name: /Task\(s\) worth doing/ }).click();
  await expect(dialog.getByRole("radiogroup", { name: "Kind of task" })).toBeVisible();
  await expect(dialog.getByRole("radio", { name: /Run to failure/ })).toHaveCount(0);
  await dialog.getByRole("radio", { name: "Evident" }).click();
  await expect(dialog.getByRole("radio", { name: /Failure finding/ })).toHaveCount(0);
  await dialog.getByRole("radio", { name: "Hidden" }).click();
  await expect(dialog.getByRole("radio", { name: /Failure finding/ })).toHaveCount(1);
  for (const [tile, words] of [[/Replace at age/, "how often it's replaced or restored"], [/Failure finding/, "how often the hidden function is checked"]]) {
    await dialog.getByRole("radio", { name: tile }).click();
    const interval = dialog.getByRole("spinbutton", { name: "Interval (needed)" });
    await expect(interval).toHaveAttribute("aria-invalid", "true");
    await expect(interval).toHaveAttribute("aria-required", "true");
    await expect(dialog.getByText(`Give the interval: ${words}.`)).toBeVisible();
    await expect(apply).toBeDisabled();
    await expect(why).toHaveText("Give the task's interval.");
  }
  await dialog.getByRole("radio", { name: /Replace at age/ }).click();
  await shot(page, "decide-missing-interval");
  await dialog.getByRole("spinbutton", { name: "Interval (needed)" }).fill("0");
  await expect(dialog.getByText("The interval must be more than 0.")).toBeVisible();
  await expect(why).toHaveText("Fix the interval.");
  await dialog.getByRole("spinbutton", { name: "Interval (needed)" }).fill("2");
  await expect(apply).toBeEnabled();
  // On condition with no interval: Apply stays on, with a quiet notice.
  await dialog.getByRole("spinbutton", { name: "Interval (needed)" }).fill("");
  await dialog.getByRole("radio", { name: /On condition/ }).click();
  await expect(dialog.getByRole("spinbutton", { name: "Interval", exact: true })).not.toHaveAttribute("aria-invalid", "true");
  await expect(dialog.getByText("No task will be created: this decision will show as having no task. Say what covers it in Notes and rationale.")).toBeVisible();
  await expect(apply).toBeEnabled();
  // No notes box here: the rationale is the failure mode's notes and rationale (one place).
  await expect(dialog.locator("textarea")).toHaveCount(0);
  await shot(page, "decide-on-condition-notice");
  await apply.click();
  await expect(dialog).toHaveCount(0);
  const sheet = await (await request.get(`${M}/positions/${p.pump.id}/rcm?scope=this`)).json();
  const mode = sheet.positions[0].functions[0].failures[0].modes.find((m) => m.text.startsWith("Bearing seizes"));
  expect(mode.decision).toMatchObject({ outcome: "on_condition" });
  expect(mode.decision.interval ?? null).toBe(null);
  await expectHealthy(page, problems, { label: "decision dialog", root: ".tx" });
});

test("F is full screen from the tree too, on both tabs and pinned; other letters still jump; not while typing or with a menu open", async ({ page, request, problems }) => {
  await page.addInitScript(() => {
    for (const k of ["requestFullscreen", "webkitRequestFullscreen"]) {
      delete Element.prototype[k];
      delete HTMLElement.prototype[k];
    }
    for (const k of ["exitFullscreen", "webkitExitFullscreen"]) delete Document.prototype[k];
  });
  const tag = `y${Date.now()}`;
  const p = await smallPlant(request, tag);
  const full = page.locator(".tx.is-full");
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await expect(page.getByRole("button", { name: "Full screen", exact: true })).toHaveAttribute("title", "Full screen (F, also in the tree)");
  const fn = trow(page, `^Function: Pump water ${tag}`);
  await pickRow(page, `^Function: Pump water ${tag}`);
  await expect(fn).toBeFocused();
  await page.keyboard.press("f");
  await expect(full).toBeVisible();
  await expect(fn).toHaveAttribute("aria-selected", "true"); // F didn't jump to a row
  await page.keyboard.press("f");
  await expect(full).toHaveCount(0);
  // Another letter still jumps to a row starting with it.
  await fn.focus();
  await page.keyboard.press("c");
  await expect(trow(page, `^Function: Contain the water ${tag}`)).toHaveAttribute("aria-selected", "true");
  // Not with a row's menu open, nor typing in a field.
  await fn.locator(".tt-tree").click({ button: "right" });
  await expect(rowMenu(page, `Function: Pump water ${tag}`)).toBeVisible();
  await page.keyboard.press("f");
  await expect(full).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.getByRole("searchbox").fill("");
  await page.getByRole("searchbox").press("f");
  await expect(full).toHaveCount(0);
  await page.getByRole("searchbox").fill("");
  // The Summary tab: from the tree.
  await page.getByRole("tab", { name: "Summary" }).click();
  await treeitem(page, `Rcm motor ${tag}`).click();
  await expect(treeitem(page, `Rcm motor ${tag}`)).toBeFocused();
  await page.keyboard.press("f");
  await expect(full).toBeVisible();
  await expect(treeitem(page, `Rcm motor ${tag}`)).toHaveAttribute("aria-selected", "true");
  await page.locator(".tt-headslot .td-title").click();
  await page.keyboard.press("Escape"); // Esc leaves, as before
  await expect(full).toHaveCount(0);
  // Pinned: the same.
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&pin=${p.pump.id}&tab=rcm`);
  await pickRow(page, `^Function: Pump water ${tag}`);
  await page.keyboard.press("f");
  await expect(full).toBeVisible();
  await expect(trow(page, `^Function: Pump water ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "F from the tree", root: ".tx" });
});

test("one click on a function, failure or mode picks that row first time: with a filter, pinned, and a tap at 400 px", async ({ browser, request }) => {
  const tag = `z${Date.now()}`;
  const p = await smallPlant(request, tag);
  const baseURL = test.info().project.use.baseURL;
  // A fresh browser each time: nothing remembered, as on someone's first visit.
  test.setTimeout(180_000);
  const mode = `Failure mode: Seal leaks Low flow Pump water ${tag}`;
  const all = [mode, `Functional failure: No flow Contain the water ${tag}`, `Function: Contain the water ${tag}`];
  // The Explorer is always one asset: the plant's.
  const tries = [
    { label: "filter", url: `/asset-register/explorer?arrange=positions&tab=rcm&root=${p.top.id}`, filter: true, rows: all },
    { label: "no filter", url: `/asset-register/explorer?arrange=positions&tab=rcm&sel=${p.pump.id}`, rows: [mode] },
    { label: "pinned", url: `/asset-register/explorer?arrange=positions&tab=rcm&root=${p.top.id}&pin=${p.pump.id}`, filter: true, rows: [mode] },
    { label: "phone filter", url: `/asset-register/explorer?arrange=positions&tab=rcm&root=${p.top.id}`, filter: true, phone: true, rows: [mode, all[2]] },
    { label: "phone", url: `/asset-register/explorer?arrange=positions&tab=rcm&sel=${p.pump.id}`, phone: true, rows: [mode] },
  ];
  for (const t of tries) {
    for (const name of t.rows) {
      const ctx = await browser.newContext(t.phone
        ? { baseURL, viewport: { width: 400, height: 860 }, hasTouch: true, isMobile: true }
        : { baseURL, viewport: { width: 1280, height: 900 } });
      const page = await ctx.newPage();
      await open(page, t.url);
      await expect(table(page)).toBeVisible();
      if (t.filter) await page.getByRole("searchbox").fill(name.replace(/^[^:]+: /, ""));
      const row = trow(page, `^${name}`);
      await row.scrollIntoViewIfNeeded();
      const hit = row.locator(".tt-tree, .tt-l1").first();
      if (t.phone) await hit.tap();
      else await hit.click();
      await expect(row, `${t.label}: ${name}`).toHaveAttribute("aria-selected", "true");
      await expect(page.getByRole("complementary", { name: "Details" }), `${t.label}: ${name}`).toBeVisible();
      await expect(page.getByRole("complementary", { name: "Details" }).locator(".pnl-title")).toHaveText(name.replace(/^[^:]+: /, ""));
      await page.waitForTimeout(300); // nothing takes the pick away after
      await expect(row, `${t.label}: ${name}, a moment later`).toHaveAttribute("aria-selected", "true");
      await ctx.close();
    }
  }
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

test("a cause written from the picker takes the failure mode its position has under none", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const pump = await post("/positions", { name: `Cause pump ${tag}` });
  const seal = await post("/positions", { name: `Cause seal ${tag}`, parent_id: pump.id });
  const bearing = await post("/positions", { name: `Cause bearing ${tag}`, tag: `CB-${tag}`, parent_id: pump.id });
  const fn = await post(`/positions/${pump.id}/functions`, { text: `Pump water ${tag}` });
  const ff = await post(`/functions/${fn.id}/failures`, { text: `Delivers less ${tag}` });
  const worn = await post(`/positions/${seal.id}/failure-modes`, { text: `Seal faces worn ${tag}` }); // from its history
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pump.id}&tab=rcm&fm=${ff.id}`);
  const details = page.getByRole("complementary", { name: "Details" });
  await details.getByRole("button", { name: "Link to a cause…" }).click();
  const picker = page.getByRole("dialog", { name: /^Link a cause of/ });
  await expect(picker).toContainText(`No functional failures yet; its failure mode “Seal faces worn ${tag}” isn't under one`);
  // The foot's button starts where a failure mode waits, not on the pump itself.
  await picker.getByRole("button", { name: "New functional failure…" }).click();
  await expect(picker.getByRole("group", { name: `New functional failure on Cause seal ${tag}` })).toBeVisible();
  await picker.getByRole("textbox", { name: "What must it do?" }).fill(`Keep the water in ${tag}`);
  await picker.getByRole("textbox", { name: "How does it fail to do it?" }).fill(`Leaks ${tag}`);
  await expect(picker.getByRole("checkbox", { name: `Put its failure mode “Seal faces worn ${tag}” under it` })).toBeChecked();
  await picker.getByRole("button", { name: "Add to the list" }).click();
  // The bearing, found by its tag though it has no failures yet; its row, pressed, takes a new one with its
  // failure mode, and Link writes both causes, the one still being typed included.
  await picker.getByRole("searchbox").or(picker.getByPlaceholder(/^Search the tree/)).last().fill(`CB-${tag}`);
  await picker.getByRole("button", { name: new RegExp(`^Cause bearing ${tag}`) }).click();
  await picker.getByRole("textbox", { name: "What must it do?" }).fill(`Carry the shaft ${tag}`);
  await expect(picker.getByRole("button", { name: "Link 1 cause" })).toBeEnabled();
  await picker.getByRole("textbox", { name: "How does it fail to do it?" }).fill(`Runs rough ${tag}`);
  await picker.getByRole("textbox", { name: /^Failure mode/ }).fill(`Spalls ${tag}`);
  await picker.getByRole("button", { name: "Link 2 causes" }).click();
  await expect(picker).toHaveCount(0);
  const rcm = async (id) => (await (await request.get(`${M}/positions/${id}/rcm?scope=this`)).json()).positions[0];
  const there = await rcm(seal.id);
  expect(there.functions[0].failures[0].modes.map((m) => m.id)).toEqual([worn.id]);
  expect((await rcm(pump.id)).functions[0].failures[0].causes.map((c) => c.text).sort()).toEqual([`Leaks ${tag}`, `Runs rough ${tag}`]);
  expect((await rcm(bearing.id)).functions[0].failures[0].modes.map((m) => m.text)).toEqual([`Spalls ${tag}`]);
  await expectHealthy(page, problems, { label: "a cause that takes its mode" });
});

test("a pump written up from nothing: its function, standard and failure in one dialog, its parts' causes in one window", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const pump = await post("/positions", { name: `Write pump ${tag}` });
  const seal = await post("/positions", { name: `Write seal ${tag}`, parent_id: pump.id });
  const bearing = await post("/positions", { name: `Write bearing ${tag}`, parent_id: pump.id });
  await post(`/positions/${seal.id}/failure-modes`, { text: `Faces worn ${tag}` }); // from its history
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pump.id}&tab=rcm`);
  await trow(page, `^Write pump ${tag}`).locator(".tt-tree").click();
  const details = page.getByRole("complementary", { name: "Details" });
  await details.getByRole("button", { name: "Add function" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a function" });
  await dialog.getByRole("textbox", { name: "What must this position do?" }).fill(`Deliver water ${tag}`);
  await dialog.getByRole("textbox", { name: /^Performance standard/ }).fill(`180 L/s ${tag}`);
  // A cause with no functional failure to go under is said, not dropped.
  await dialog.getByRole("textbox", { name: /^What causes that/ }).fill("x");
  await expect(dialog).toContainText("Say how it fails too, or leave out what causes it.");
  await dialog.getByRole("textbox", { name: /^What causes that/ }).fill("");
  await dialog.getByRole("textbox", { name: /^How does it fail to do it/ }).fill(`Delivers less ${tag}`);
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  // The functional failure is open, its causes next.
  await expect(details.getByRole("heading", { level: 2 })).toHaveText(`Delivers less ${tag}`);
  await details.getByRole("button", { name: "Link to a cause…" }).click();
  const picker = page.getByRole("dialog", { name: /^Link a cause of/ });
  for (const [name, does, fails, mode] of [["seal", "Hold the water in", "Leaks", null], ["bearing", "Carry the shaft", "Runs rough", "Spalls"]]) {
    await picker.getByRole("button", { name: new RegExp(`^Write ${name} ${tag}`) }).click();
    await picker.getByRole("textbox", { name: "What must it do?" }).fill(`${does} ${tag}`);
    await picker.getByRole("textbox", { name: "How does it fail to do it?" }).fill(`${fails} ${tag}`);
    if (mode) await picker.getByRole("textbox", { name: /^Failure mode/ }).fill(`${mode} ${tag}`);
    else await picker.getByRole("button", { name: "Add to the list" }).click();
  }
  await picker.getByRole("button", { name: "Link 2 causes" }).click();
  await expect(picker).toHaveCount(0);
  const read = async (id) => (await (await request.get(`${M}/positions/${id}/rcm?scope=this`)).json()).positions[0].functions[0];
  const fn = await read(pump.id);
  expect(fn.standards.map((x) => x.text)).toEqual([`180 L/s ${tag}`]);
  expect(fn.failures[0].causes).toHaveLength(2);
  expect((await read(seal.id)).failures[0].modes.map((m) => m.text)).toEqual([`Faces worn ${tag}`]);
  expect((await read(bearing.id)).failures[0].modes.map((m) => m.text)).toEqual([`Spalls ${tag}`]);
  await expectHealthy(page, problems, { label: "a pump written up" });
});
