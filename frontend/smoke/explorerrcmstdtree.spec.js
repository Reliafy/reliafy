// Performance standards as a level of the RCM tree, on the Explorer's RCM tab
// (Assets › Explorer › RCM): position › function › standard ›
// functional failure › failure mode. Each standard is a row under its
// function, the functional failures that breach it nested under it; the ones
// that breach none sit under a muted "No standard" row; a function's one
// text (no list) shows as one standard row with every failure under it; a
// function with no standard has its failures right under it. The row menus
// add a standard, add a failure under a standard, change a failure's
// standard, move a standard up or down, edit its text in place and remove it
// (its failures go back to the function); double-click on its name shows its
// details across the table, with its limit fields. Switching tabs moves nothing in the frame.
// At 400 px it all fits. Each test makes its own small plant through the API
// and pins it (?pin=), so its rows start at the top of the tree whatever else
// the shared workspace holds (rows below the fold aren't drawn).
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots at 1280 and 400 px: a
// product's RCM, and a function with three standards (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { frameOf, movedBetween } from "./explorer.js";
import { expectChosen } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";

// A pool with three functions: one with a list of three standards (two
// failures breach the first, one breaches none), one with its one text (no
// list) and one failure, one with no standard and one failure.
async function plant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const pool = await post(`${M}/positions`, { name: `Std tree pool ${tag}` });
  const balance = await post(`${M}/positions/${pool.id}/functions`, { text: `Keep the water balanced ${tag}`, standard: `pH 7.2-7.8 ${tag}` });
  // A second standard turns the one text into the list's first item; a third with its limit.
  await post(`${M}/functions/${balance.id}/standards`, { text: `Total alkalinity 80-120 ppm ${tag}` });
  await post(`${M}/functions/${balance.id}/standards`, {
    text: `Calcium hardness 200-400 ppm ${tag}`, parameter: "Calcium hardness", comparator: "between", value: "200-400", unit: "ppm", source: "E25 manual",
  });
  const fn = await (await request.get(`${M}/functions/${balance.id}`)).json();
  const [ph, ta, ca] = fn.standards;
  const high = await post(`${M}/functions/${balance.id}/failures`, { text: `pH above 7.8 ${tag}`, standard_id: ph.id });
  const low = await post(`${M}/functions/${balance.id}/failures`, { text: `pH below 7.2 ${tag}`, standard_id: ph.id });
  const scale = await post(`${M}/functions/${balance.id}/failures`, { text: `Water scale-forming ${tag}` });
  await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Acid under-dosed ${tag}`, functional_failure_id: high.id });
  await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Acid over-dosed ${tag}`, functional_failure_id: low.id });
  await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Hardness too high ${tag}`, functional_failure_id: scale.id });
  const sanitise = await post(`${M}/positions/${pool.id}/functions`, { text: `Keep the water sanitised ${tag}`, standard: `FC 1-3 ppm; CC under 0.5 ppm ${tag}` });
  const fc = await post(`${M}/functions/${sanitise.id}/failures`, { text: `FC below 1 ppm ${tag}` });
  await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Chlorinator cell scaled ${tag}`, functional_failure_id: fc.id });
  const circulate = await post(`${M}/positions/${pool.id}/functions`, { text: `Circulate the water ${tag}` });
  const flow = await post(`${M}/functions/${circulate.id}/failures`, { text: `No flow ${tag}` });
  return { pool, balance, sanitise, circulate, standards: { ph, ta, ca }, failures: { high, low, scale, fc, flow } };
}

const table = (page) => page.getByRole("treegrid", { name: /and their RCM/ });
const trow = (page, name) => table(page).getByRole("row", { name: new RegExp(name) });
const panel = (page) => page.getByRole("complementary", { name: "Details" });
const level = async (row) => Number(await row.getAttribute("aria-level"));
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const settled = async (page) => {
  await page.waitForLoadState("networkidle", { timeout: 5_000 }).catch(() => {});
  await page.waitForTimeout(250);
};
// A row's menu, by its ⋯ button (the same as a right-click).
// The row's menu: with the mouse (its ⋯), or from the keyboard (Shift+F10),
// where a wide screen's menu also has the moves a drag does.
async function menuOf(page, row, { keyboard = false } = {}) {
  if (keyboard) {
    await row.locator(".tt-tree").click();
    await row.press("Shift+F10");
  } else {
    await row.hover();
    await row.getByRole("button", { name: /^Actions for / }).click();
  }
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  return menu;
}
const readFn = async (request, id) => (await request.get(`${M}/functions/${id}`)).json();

test("standards are a level of the tree: a list's rows, the 'No standard' row, the one text as one row, none at all", async ({ page, request, problems }) => {
  const tag = `l${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
  await expect(table(page).getByRole("columnheader", { name: "Function, standard, failure, mode or task" })).toBeVisible();
  const fnRow = trow(page, `^Function: Keep the water balanced ${tag}`);
  const ph = trow(page, `^Performance standard: pH 7.2-7.8 ${tag}`);
  const ta = trow(page, `^Performance standard: Total alkalinity 80-120 ppm ${tag}`);
  const ca = trow(page, `^Performance standard: Calcium hardness 200-400 ppm ${tag}`);
  const none = trow(page, `^No performance standard`).first();
  await expect(fnRow).toBeVisible();
  await expect(ph).toBeVisible();
  await expect(ta).toBeVisible();
  await expect(ca).toBeVisible();
  await expect(none).toBeVisible();
  // Nested: function › standard › functional failure › failure mode.
  const fnLevel = await level(fnRow);
  expect(await level(ph)).toBe(fnLevel + 1);
  expect(await level(ta)).toBe(fnLevel + 1);
  expect(await level(none)).toBe(fnLevel + 1);
  const high = trow(page, `^Functional failure: pH above 7.8 ${tag}`);
  const scale = trow(page, `^Functional failure: Water scale-forming ${tag}`);
  await expect(high).toBeVisible();
  await expect(scale).toBeVisible();
  expect(await level(high)).toBe(fnLevel + 2);
  expect(await level(scale)).toBe(fnLevel + 2);
  expect(await level(trow(page, `^Failure mode: Acid under-dosed ${tag}`))).toBe(fnLevel + 3);
  expect(await level(trow(page, `^Failure mode: Hardness too high ${tag}`))).toBe(fnLevel + 3);
  // In order: the standards, then "No standard" with the loose failure under it.
  const order = await table(page).getByRole("row").evaluateAll((rows) => rows.map((r) => r.textContent || ""));
  const at = (text) => order.findIndex((t) => t.includes(text));
  expect(at(`pH 7.2-7.8 ${tag}`)).toBeLessThan(at(`pH above 7.8 ${tag}`));
  expect(at(`pH above 7.8 ${tag}`)).toBeLessThan(at(`Total alkalinity 80-120 ppm ${tag}`));
  expect(at(`Calcium hardness 200-400 ppm ${tag}`)).toBeLessThan(at("No performance standard"));
  expect(at("No performance standard")).toBeLessThan(at(`Water scale-forming ${tag}`));
  // No quiet marker on any standard (row markers are hidden: TREE_ROW_MARKERS).
  await expect(ta.getByText("no failure yet")).toHaveCount(0);
  await expect(ca.getByText("no failure yet")).toHaveCount(0);
  await expect(ph.getByText("no failure yet")).toHaveCount(0);
  // The one text: one standard row with its failure under it, and no "No standard" row for it.
  const legacy = trow(page, `^Performance standard: FC 1-3 ppm; CC under 0.5 ppm ${tag}`);
  await expect(legacy).toBeVisible();
  expect(await level(legacy)).toBe(fnLevel + 1);
  expect(await level(trow(page, `^Functional failure: FC below 1 ppm ${tag}`))).toBe(fnLevel + 2);
  await expect(legacy.getByText("no failure yet")).toHaveCount(0);
  await expect(trow(page, `^No performance standard`)).toHaveCount(1);
  // No standard at all: the failure right under the function.
  expect(await level(trow(page, `^Functional failure: No flow ${tag}`))).toBe(fnLevel + 1);
  // The limit in words is in the standard's details (no column for it).
  await ca.locator(".tp-nm").click();
  await expect(page.getByRole("complementary", { name: "Details" }).locator(".rw-checkable")).toHaveText("Checkable: Calcium hardness between 200 and 400 ppm · Edit…");
  await page.getByRole("button", { name: "Close the details" }).click();
  // The level control and the filter reach the standards.
  await page.getByRole("button", { name: /^Tree options/ }).click();
  await page.getByRole("menuitemradio", { name: "Open to level 2" }).click();
  await page.keyboard.press("Escape");
  await expect(ph).toHaveCount(0);
  await fnRow.locator(".tp-chev").click();
  await expect(ph).toBeVisible();
  await expect(high).toHaveCount(0); // the standard is closed
  await ph.locator(".tp-chev").click();
  await expect(high).toBeVisible();
  // The filter reaches a standard's source (its function matches too, so its
  // whole list shows), and a failure under "No standard" keeps the way down to it.
  await page.getByRole("searchbox", { name: "Filter the tree and its RCM" }).fill("E25 manual");
  await expect(ca).toBeVisible();
  await expect(trow(page, `^Functional failure: No flow ${tag}`)).toHaveCount(0);
  await page.getByRole("searchbox", { name: "Filter the tree and its RCM" }).fill("scale-forming");
  await expect(scale).toBeVisible();
  await expect(none).toBeVisible();
  await expect(ph).toHaveCount(0);
  await page.getByRole("searchbox", { name: "Filter the tree and its RCM" }).fill("");
  await expect(ph).toBeVisible();
  // Switching tabs moves nothing in the frame (the position picked stays put); the rows come back.
  const pool = trow(page, `^Std tree pool ${tag}`);
  await pool.locator(".tt-tree").click();
  await settled(page);
  const before = await frameOf(page);
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(page.getByRole("tree", { name: "Positions" })).toBeVisible();
  await expect(ph).toHaveCount(0);
  await page.getByRole("tab", { name: "RCM" }).click();
  await expect(ph).toBeVisible();
  await settled(page);
  const after = await frameOf(page);
  expect(movedBetween(before, after)).toEqual([]);
  await expect(pool).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "rcm standards tree" });
});

test("row menus: add a standard, a failure under it, change a failure's standard, move, edit in place, remove", async ({ page, request, problems }) => {
  const tag = `m${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
  const circulate = trow(page, `^Function: Circulate the water ${tag}`);
  const flow = trow(page, `^Functional failure: No flow ${tag}`);
  await expect(flow).toBeVisible();

  // A function's menu: Add a performance standard… (the first standard; its loose failure stays on show, under "No standard").
  let menu = await menuOf(page, circulate);
  // With the mouse: Move to…, but no Move up / down (a drag does them); Focus › before Delete.
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a performance standard…", "Add functional failure", "Delete…"]);
  await menu.getByRole("menuitem", { name: "Add a performance standard…" }).click();
  // The function's details, on the standards' add row: typed in place, Enter writes it.
  const details = page.getByRole("complementary", { name: "Details" });
  const stdBox = details.getByRole("textbox", { name: "New performance standard" });
  await expect(stdBox).toBeFocused();
  await stdBox.fill(`At least 50 L/s ${tag}`);
  await stdBox.press("Enter");
  await expect(stdBox).toHaveCount(0);
  const fifty = trow(page, `^Performance standard: At least 50 L/s ${tag}`);
  await expect(fifty).toBeVisible();
  await expect(circulate).toHaveAttribute("aria-selected", "true");
  expect(await level(fifty)).toBe((await level(circulate)) + 1);
  await expect(flow).toBeVisible();
  expect(await level(flow)).toBe((await level(circulate)) + 2); // now under "No standard"
  await expect(trow(page, `^No performance standard`)).toHaveCount(2);
  await expect(fifty.getByText("no failure yet")).toHaveCount(0);

  // A standard's menu: Add a functional failure… (it breaches this standard).
  menu = await menuOf(page, fifty);
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a functional failure…", "Delete…"]);
  await page.keyboard.press("Escape");
  // From the keyboard: Move up / down too.
  menu = await menuOf(page, fifty, { keyboard: true });
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a functional failure…", /^Move up/, /^Move down/, "Delete…"]);
  await expect(menu.getByRole("menuitem", { name: "Move up" })).toHaveAttribute("aria-disabled", "true"); // the only one
  await menu.getByRole("menuitem", { name: "Add a functional failure…" }).click();
  // The standard's details, on their functional failures' add row (one that breaches it).
  await expect(details.getByRole("region", { name: "Functional failures" })).toBeVisible();
  const failBox = details.getByRole("textbox", { name: "New functional failure" });
  await expect(failBox).toBeFocused();
  await failBox.fill(`Low flow ${tag}`);
  await failBox.press("Enter");
  await expect(failBox).toHaveCount(0);
  const lowFlow = trow(page, `^Functional failure: Low flow ${tag}`);
  await expect(lowFlow).toBeVisible();
  expect(await level(lowFlow)).toBe((await level(fifty)) + 1);
  await expect(fifty.getByText("no failure yet")).toHaveCount(0);
  let fn = await readFn(request, p.circulate.id);
  expect(fn.failures.map((f) => [f.text, f.standard?.text || null])).toEqual([[`No flow ${tag}`, null], [`Low flow ${tag}`, `At least 50 L/s ${tag}`]]);

  // A failure's menu: Move to… a standard (it moves under it; the "No standard" row goes). No Change standard… any more.
  menu = await menuOf(page, flow);
  await expect(menu.getByRole("menuitem", { name: "Change performance standard…" })).toHaveCount(0);
  await menu.getByRole("menuitem", { name: "Move to…" }).click();
  const pick = page.getByRole("dialog", { name: `Move “No flow ${tag}”` });
  const placeTree = pick.getByRole("tree", { name: "Where it goes" });
  // Where it is now: greyed, and says so.
  await expect(placeTree.locator(`[role="treeitem"][aria-disabled="true"]`).filter({ hasText: "here now" })).toHaveCount(1);
  const fiftyId = (await readFn(request, p.circulate.id)).standards[0].id;
  await pick.getByRole("tree", { name: "Where it goes" }).locator(`[data-key="${fiftyId}"]`).click();
  await expect(pick.getByRole("status")).not.toContainText("checking");
  await pick.getByRole("button", { name: "Move", exact: true }).click();
  await expect(pick).toHaveCount(0);
  await expect(flow).toBeVisible();
  expect(await level(flow)).toBe((await level(fifty)) + 1);
  await expect(trow(page, `^No performance standard`)).toHaveCount(1);
  fn = await readFn(request, p.circulate.id);
  expect(fn.failures.find((f) => f.id === p.failures.flow.id).standard.text).toBe(`At least 50 L/s ${tag}`);

  // Move down: the list's order changes, in the tree and on the server.
  const ph = trow(page, `^Performance standard: pH 7.2-7.8 ${tag}`);
  const ta = trow(page, `^Performance standard: Total alkalinity 80-120 ppm ${tag}`);
  menu = await menuOf(page, ph, { keyboard: true });
  await menu.getByRole("menuitem", { name: "Move down" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Moved." })).toBeVisible();
  fn = await readFn(request, p.balance.id);
  expect(fn.standards.map((st) => st.text)).toEqual([`Total alkalinity 80-120 ppm ${tag}`, `pH 7.2-7.8 ${tag}`, `Calcium hardness 200-400 ppm ${tag}`]);
  expect((await ta.boundingBox()).y).toBeLessThan((await ph.boundingBox()).y);
  await expect(trow(page, `^Functional failure: pH above 7.8 ${tag}`)).toBeVisible(); // its failures came with it

  // Rename… in place: the cell editor in the tree column.
  menu = await menuOf(page, ta);
  await menu.getByRole("menuitem", { name: "Rename…" }).click();
  const box = table(page).getByRole("textbox").first();
  await expect(box).toHaveValue(`Total alkalinity 80-120 ppm ${tag}`);
  await box.fill(`Total alkalinity 80-110 ppm ${tag}`);
  await box.press("Enter");
  await expect(trow(page, `^Performance standard: Total alkalinity 80-110 ppm ${tag}`)).toBeVisible();
  fn = await readFn(request, p.balance.id);
  expect(fn.standards[0].text).toBe(`Total alkalinity 80-110 ppm ${tag}`);

  // Delete: the counted dialog; the failures breaching it go with it, and Undo brings them all back.
  menu = await menuOf(page, ph);
  await menu.getByRole("menuitem", { name: "Delete…" }).click();
  const confirm = page.getByRole("alertdialog", { name: /and everything under it\?$/ });
  await expect(confirm).toContainText("2 functional failures");
  await confirm.getByRole("button", { name: "Delete the performance standard" }).click();
  await expect(ph).toHaveCount(0);
  const high = trow(page, `^Functional failure: pH above 7.8 ${tag}`);
  await expect(high).toHaveCount(0);
  fn = await readFn(request, p.balance.id);
  expect(fn.standards.length).toBe(2);
  await page.locator(".toast-screen").getByRole("button", { name: "Undo" }).click();
  await expect(high).toBeVisible();
  fn = await readFn(request, p.balance.id);
  expect(fn.standards.length).toBe(3);
  // The one text's row: Rename… changes the function's text; Delete… clears it; no event for a standard.
  const legacy = trow(page, `^Performance standard: FC 1-3 ppm; CC under 0.5 ppm ${tag}`);
  menu = await menuOf(page, legacy);
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", "Rename…", /^Move to…/, "Focus", /^Pin this branch/, "Copy link", "Add a functional failure…", "Delete…"]);
  await menu.getByRole("menuitem", { name: "Delete…" }).click();
  const confirm2 = page.getByRole("alertdialog", { name: "Remove this performance standard?" });
  await expect(confirm2).toContainText("is cleared from this function. Its functional failures stay on the function");
  await confirm2.getByRole("button", { name: "Remove performance standard" }).click();
  await expect(legacy).toHaveCount(0);
  const fc = trow(page, `^Functional failure: FC below 1 ppm ${tag}`);
  await expect(fc).toBeVisible();
  expect(await level(fc)).toBe((await level(trow(page, `^Function: Keep the water sanitised ${tag}`))) + 1);
  fn = await readFn(request, p.sanitise.id);
  expect([fn.standard, fn.standards]).toEqual(["", []]);
  await expectHealthy(page, problems, { label: "rcm standards tree menus" });
});

test("double-click a standard's name: its details across the table, text, limit fields and its failures, each kept as you go; the one text saves the function's", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
  const ca = trow(page, `^Performance standard: Calcium hardness 200-400 ppm ${tag}`);
  await ca.locator(".tp-nm").dblclick();
  const dlg = panel(page);
  await expect(dlg.getByRole("heading", { name: `Calcium hardness 200-400 ppm ${tag}` })).toBeFocused();
  await expect(dlg.getByRole("button", { name: `Std tree pool ${tag}` })).toBeVisible(); // the way up
  await expect(dlg.getByRole("button", { name: `Keep the water balanced ${tag}` })).toBeVisible();
  // Its title is its text: a click edits it in place, Escape leaves it.
  await dlg.locator(".rw-title-btn").click();
  await expect(dlg.getByRole("textbox", { name: /^Performance standard/ })).toHaveValue(`Calcium hardness 200-400 ppm ${tag}`);
  await page.keyboard.press("Escape");
  // Its limit as data is folded: one line saying what it reads as; Edit… opens the fields.
  await expect(dlg.locator(".rw-checkable")).toHaveText("Checkable: Calcium hardness between 200 and 400 ppm · Edit…");
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveCount(0);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-set-1280.png` });
  await dlg.getByRole("button", { name: "Edit the checkable limit" }).click();
  await expect(dlg.getByRole("region", { name: "Checkable limit" })).toContainText("Write the limit as data so readings can be checked against it later.");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-open-1280.png` });
  await expect(dlg.locator(".reads-as")).toHaveText("Reads as: Calcium hardness between 200 and 400 ppm");
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveValue("Calcium hardness");
  await expectChosen(dlg.getByRole("combobox", { name: "Comparator" }), "between");
  await expect(dlg.getByRole("textbox", { name: "Value", exact: true })).toHaveValue("200-400");
  await expect(dlg.getByRole("textbox", { name: "Unit", exact: true })).toHaveValue("ppm");
  await expect(dlg.getByRole("textbox", { name: "Source", exact: true })).toHaveValue("E25 manual");
  await expect(dlg.getByRole("region", { name: "Functional failures" })).toContainText("None yet.");
  // Each field kept as you leave it: one write each, no Save.
  let writes = 0;
  page.on("request", (r) => { if (r.method() === "PATCH" && r.url().includes(`/standards/${p.standards.ca.id}`)) writes += 1; });
  await dlg.getByRole("textbox", { name: "When it applies", exact: true }).fill("while the pool is in use");
  await dlg.getByRole("textbox", { name: "Value", exact: true }).click();
  await dlg.getByRole("textbox", { name: "Value", exact: true }).fill("200-350");
  await dlg.getByRole("textbox", { name: "Value", exact: true }).press("Enter");
  await expect.poll(async () => {
    const saved = (await readFn(request, p.balance.id)).standards.find((st) => st.id === p.standards.ca.id);
    return [saved.value, saved.when, saved.unit];
  }).toEqual(["200-350", "while the pool is in use", "ppm"]);
  expect(writes).toBe(2);
  await expect(dlg.getByRole("button", { name: "Save" })).toHaveCount(0);
  // A standard with failures lists them, and one shows from the list.
  await trow(page, `^Performance standard: pH 7.2-7.8 ${tag}`).locator(".tp-nm").click();
  await expect(dlg.getByRole("region", { name: "Functional failures" }).getByRole("button", { name: `pH above 7.8 ${tag}` })).toBeVisible();
  await dlg.getByRole("region", { name: "Functional failures" }).getByRole("button", { name: `pH below 7.2 ${tag}` }).click();
  await expect(dlg.getByRole("heading", { name: `pH below 7.2 ${tag}` })).toBeVisible();
  // Which standard it breaches is where it sits: the way up says it; there's no Breaches picker.
  await expect(dlg.getByRole("navigation", { name: "Inside" })).toContainText(`pH 7.2-7.8 ${tag}`);
  await expect(dlg.getByRole("combobox", { name: "Breaches" })).toHaveCount(0);
  // The function's details still list every functional failure, through the standards.
  await trow(page, `^Function: Keep the water balanced ${tag}`).locator(".tp-nm").click();
  await expect(dlg.getByRole("region", { name: "Functional failures" }).getByRole("button", { name: new RegExp(tag) })).toHaveCount(3);
  // The one text: the text alone, a note instead of the limit; kept as the function's standard.
  await trow(page, `^Performance standard: FC 1-3 ppm; CC under 0.5 ppm ${tag}`).locator(".tp-nm").click();
  await expect(dlg.getByText("This is the function's one performance standard, as written.")).toBeVisible();
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveCount(0);
  await dlg.locator(".rw-title-btn").click();
  await dlg.getByRole("textbox", { name: /^Performance standard/ }).fill(`FC 1-3 ppm; CC under 0.4 ppm ${tag}`);
  await dlg.getByRole("textbox", { name: /^Performance standard/ }).blur();
  await expect(trow(page, `^Performance standard: FC 1-3 ppm; CC under 0.4 ppm ${tag}`)).toBeVisible();
  const fn = await readFn(request, p.sanitise.id);
  expect([fn.standard, fn.standards]).toEqual([`FC 1-3 ppm; CC under 0.4 ppm ${tag}`, []]);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // A standard with no limit as data: only "Make this checkable…" at the foot; it opens the fields, empty.
  await trow(page, `^Performance standard: Total alkalinity 80-120 ppm ${tag}`).locator(".tp-nm").click();
  await expect(dlg.locator(".rw-checkable")).toHaveText("Make this checkable…");
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveCount(0);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-none-1280.png` });
  await dlg.getByRole("button", { name: "Make this checkable…" }).click();
  await expect(dlg.getByText("Write the limit as data so readings can be checked against it later.")).toBeVisible();
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveValue("");
  // Hide folds it again (nothing was set: the link again).
  await dlg.getByRole("button", { name: "Hide the checkable limit" }).click();
  await expect(dlg.locator(".rw-checkable")).toHaveText("Make this checkable…");
  await expectHealthy(page, problems, { label: "rcm standard details" });
});

test("at 400 px the standard rows, their menus and the details sheet fit", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
  const ca = trow(page, `^Performance standard: Calcium hardness 200-400 ppm ${tag}`);
  await expect(ca).toBeVisible();
  await expect(ca).toContainText("Calcium hardness between 200-400 ppm · E25 manual · No functional failure written yet"); // the phone's second line
  await expect(trow(page, `^Functional failure: pH above 7.8 ${tag}`)).toBeVisible();
  await expect(trow(page, `^No performance standard`).first()).toBeVisible();
  expect(await overflow(page)).toBe(0);
  // The menu: no in-place edit on a phone (the details edit the text); Open shows them.
  await ca.getByRole("button", { name: /^Actions for / }).click();
  const menu = page.getByRole("menu");
  await expect(menu.getByRole("menuitem")).toHaveText(["Open", /^Rename…/, "Move to…", "Focus", /^Pin this branch/, "Copy link", "Add a functional failure…", /^Move up/, /^Move down/, "Delete…"]);
  await menu.getByRole("menuitem", { name: "Open", exact: true }).click();
  const dlg = panel(page);
  await expect(dlg).toBeVisible();
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveCount(0);
  await dlg.locator(".rw-checkable").scrollIntoViewIfNeeded();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-set-400.png` });
  await dlg.getByRole("button", { name: "Edit the checkable limit" }).click();
  await expect(dlg.getByRole("textbox", { name: "Parameter", exact: true })).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-open-400.png` });
  expect(await overflow(page)).toBe(0);
  const box = await dlg.boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(400.5);
  await dlg.getByRole("button", { name: "Close the details" }).click();
  await expect(panel(page)).toHaveCount(0);
  expect(await overflow(page)).toBe(0);
  // A standard with no limit as data: only the quiet "Make this checkable…" link.
  const ta = trow(page, `^Performance standard: Total alkalinity 80-120 ppm ${tag}`);
  await ta.getByRole("button", { name: /^Actions for / }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: "Open", exact: true }).click();
  const tdlg = panel(page);
  await expect(tdlg.locator(".rw-checkable")).toHaveText("Make this checkable…");
  await tdlg.locator(".rw-checkable").scrollIntoViewIfNeeded();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/checkable-none-400.png` });
  await tdlg.getByRole("button", { name: "Make this checkable…" }).click();
  await expect(tdlg.getByRole("textbox", { name: "Parameter", exact: true })).toHaveValue("");
  expect(await overflow(page)).toBe(0);
  await tdlg.getByRole("button", { name: "Close the details" }).click();
  await expectHealthy(page, problems, { label: "rcm standards tree phone" });
});

// Scrolled on a phone, the rows held at the top are ones the first row under them sits
// inside: the top one and its own parent (there's room for two), a mark between them when
// levels are left out. No row further down has its parents held instead, and no gap is left
// where a held row's own place shows empty.
test("at 400 px the rows held at the top while scrolling are the first row's own parents", async ({ page, request }) => {
  const tag = `h${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 560 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
  await expect(trow(page, `^Function: Keep the water balanced ${tag}`).first()).toBeVisible();
  await settled(page);
  const scroller = page.locator(".tp-scroll");
  const room = await scroller.evaluate((el) => el.scrollHeight - el.clientHeight);
  expect(room).toBeGreaterThan(200);
  // The held rows are copies with no level of their own, so each row's level and place is noted
  // as it's drawn (the list draws only the rows near the window).
  const seen = new Map();
  const held = async () => {
    const now = await page.evaluate(() => {
      const pins = [...document.querySelectorAll(".tp-pins-in .tp-row")];
      const foot = pins.length ? document.querySelector(".tp-pins-in").getBoundingClientRect().bottom : 0;
      const rows = [...document.querySelectorAll(".tp-body > .tp-row")];
      const body = document.querySelector(".tp-body").getBoundingClientRect().top;
      const under = rows.filter((r) => r.getBoundingClientRect().bottom > foot + 1);
      return {
        pins: pins.map((r) => ({ key: r.dataset.key, gap: r.classList.contains("pin-gap") })),
        first: under[0]?.dataset.key,
        empty: under.filter((r) => r.classList.contains("under-pin")).length,
        rows: rows.map((r) => [r.dataset.key, { level: Number(r.getAttribute("aria-level")), top: Math.round(r.getBoundingClientRect().top - body) }]),
      };
    });
    for (const [key, row] of now.rows) seen.set(key, row);
    return now;
  };
  // The row a row sits right inside: the nearest one above it that is one level up.
  const parentOf = (key) => {
    const me = seen.get(key);
    let best = null;
    for (const [k, r] of seen) if (r.level === me.level - 1 && r.top < me.top && (!best || r.top > seen.get(best).top)) best = k;
    return best;
  };
  await held();
  let deepest = 0;
  let marked = 0;
  // A row at a time, at the phone table row's own height (56 px since #1398).
  const step = await page.locator(".tp-body > .tp-row").first().evaluate((el) => Math.round(el.getBoundingClientRect().height));
  for (let y = step; y <= room; y += step) {
    // The held rows are drawn in the frame after the scroll.
    await scroller.evaluate((el, top) => new Promise((done) => {
      el.scrollTop = top;
      requestAnimationFrame(() => requestAnimationFrame(done));
    }), y);
    const now = await held();
    const names = now.pins.map((x) => x.key);
    const at = `scrolled ${y} px, held ${JSON.stringify(now.pins)}, first row under them ${now.first}`;
    expect(names.length, at).toBeLessThanOrEqual(2);
    expect(names[0], at).toBe(p.pool.id);
    expect(now.empty, at).toBe(0);
    // Each one held is a row the first row sits inside; with two held, the second is its own
    // parent. (One alone can be further up: at the last row of a branch, holding its parent too
    // would cover the row itself.)
    const inside = [];
    for (let k = parentOf(now.first); k; k = parentOf(k)) inside.push(k);
    for (const k of names) expect(inside, at).toContain(k);
    if (names.length === 2) {
      expect(names[1], at).toBe(inside[0]);
      // The mark is there exactly when levels between the two are left out.
      expect(now.pins[1].gap, at).toBe(inside.length > 2);
      marked += now.pins[1].gap ? 1 : 0;
    }
    deepest = Math.max(deepest, seen.get(now.first).level);
  }
  // Deep enough that levels were left out on the way.
  expect(deepest).toBeGreaterThanOrEqual(4);
  expect(marked).toBeGreaterThan(0);
  expect(await overflow(page)).toBe(0);
});

test("screenshots: a product's RCM, and a function with three standards (SMOKE_SHOTS_DIR)", async ({ page, request }) => {
  test.skip(!SHOTS, "only when saving screenshots");
  const tag = "shot";
  const p = await plant(request, tag);
  // smoke/seed.js added the smoke test pump skid.
  const { products } = await (await request.get(`${M}/products`)).json();
  const sampleId = products.find((x) => x.name === "Smoke test pump skid").id;
  // The tree opens down to the row picked: Motor 1, whose RCM the skid was given.
  const inside = async (id, name) => (await (await request.get(`${M}/positions/${id}`)).json()).children.find((c) => c.name === name).id;
  const motor = await inside(await inside(sampleId, "Drive"), "Motor 1");
  for (const [w, h] of [[1280, 800], [400, 860]]) {
    await page.setViewportSize({ width: w, height: h });
    await open(page, `/products/${sampleId}?view=rcm&sel=${motor}`);
    await expect(trow(page, "^Function: Drive the pump at 1,480 rpm").first()).toBeVisible();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/rcm-standards-tree-product-${w}.png` });
    await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&pin=${p.pool.id}&tab=rcm`);
    await expect(trow(page, `^Performance standard: Calcium hardness 200-400 ppm ${tag}`).first()).toBeVisible();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/rcm-standards-tree-pool-${w}.png` });
  }
});
