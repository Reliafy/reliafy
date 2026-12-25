// A function's performance standards as a list, on the Explorer's RCM tab
// (Assets › Explorer › RCM): the function's details list them under
// Performance standards with an add row that becomes a new row of the list
// (Enter saves it, Esc drops it), Edit…, Remove and the arrows; a
// function's one text shows as the first item and becomes the list's first
// when a second joins it; Split into standards… proposes a line per part and
// writes them on Confirm; the functional failure's details pick which standard
// it Breaches; the standards are rows of the tree, not a column; at 400 px it
// all fits. Each test makes its own small plant through the API.
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots of the function's
// details with its standards list at 1280 and 400 px (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { openColumns, pickPlace } from "./explorer.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";

async function plant(request, tag, standard = "pH 7.2-7.8; Total alkalinity 80-120 ppm; given the filter pump runs") {
  const post = (path, data) => postOk(request, path, data);
  const pool = await post(`${M}/positions`, { name: `Std pool ${tag}` });
  const fn = await post(`${M}/positions/${pool.id}/functions`, { text: `Keep the water balanced ${tag}`, standard });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `pH above 7.8 ${tag}` });
  await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Acid under-dosed ${tag}`, functional_failure_id: ff.id });
  return { pool, fn, ff };
}

const table = (page) => page.getByRole("treegrid", { name: /and their RCM/ });
const trow = (page, name) => table(page).getByRole("row", { name: new RegExp(name) });
const panel = (page) => page.getByRole("complementary", { name: "Details" });
const standardsOf = (page) => panel(page).getByRole("region", { name: "Performance standards" });
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
// A performance standard's ⋯ (Actions for ‹it›), then one of its items.
const stdMenu = async (page, list, name, item) => {
  await list.getByRole("button", { name: `Actions for ${name}` }).click();
  await page.getByRole("menu", { name: `Actions for ${name}` }).getByRole("menuitem", { name: item }).click();
};

test("the function's one text splits into a list on confirm; add, edit, reorder, remove; the failure picks what it breaches", async ({ page, request, problems }) => {
  const tag = `s${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const fnRow = trow(page, `^Function: Keep the water balanced ${tag}`);
  await expect(fnRow).toBeVisible();
  await fnRow.locator(".tp-nm").dblclick();
  const dlg = panel(page);
  await expect(dlg).toBeVisible();
  const list = standardsOf(page);
  // The one text, as the first (and only) item; the split helper offered.
  await expect(list.getByRole("listitem")).toHaveCount(1);
  await expect(list).toContainText("pH 7.2-7.8; Total alkalinity 80-120 ppm; given the filter pump runs");
  await list.getByRole("button", { name: "Split into performance standards…" }).click();
  const lines = list.getByRole("listitem").filter({ has: page.getByRole("textbox") });
  await expect(lines).toHaveCount(3);
  await expect(list.getByRole("textbox", { name: "Line 1" })).toHaveValue("pH 7.2-7.8");
  // The "given …" clause: a condition of the standard before it. Nothing written yet.
  await choose(list.getByRole("combobox", { name: "Line 3 is" }), "when");
  const beforeSplit = await (await request.get(`${M}/functions/${p.fn.id}`)).json();
  expect(beforeSplit.standards).toEqual([]);
  await list.getByRole("button", { name: "Confirm: 2 performance standards" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(list.getByRole("listitem").nth(1)).toContainText("Total alkalinity 80-120 ppm");
  await expect(list.getByRole("listitem").nth(1)).toContainText("given the filter pump runs");
  await expect(list.getByText("No functional failure yet")).toHaveCount(2); // each row says so; no summary line
  await expect(list).not.toContainText("have no functional failure yet");
  let fn = await (await request.get(`${M}/functions/${p.fn.id}`)).json();
  expect(fn.standards.map((st) => [st.text, st.when])).toEqual([["pH 7.2-7.8", null], ["Total alkalinity 80-120 ppm", "given the filter pump runs"]]);
  expect(fn.standard).toBe("pH 7.2-7.8; Total alkalinity 80-120 ppm");
  expect(fn.legacy_standard).toBe("pH 7.2-7.8; Total alkalinity 80-120 ppm; given the filter pump runs"); // the text itself stays

  // Add a third in place: the add row becomes a new row, its box focused; Enter saves it once.
  let writes = 0;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes(`/functions/${p.fn.id}/standards`)) writes += 1; });
  await list.getByRole("button", { name: "Add a performance standard" }).click();
  const box = list.getByRole("textbox", { name: "New performance standard" });
  await expect(box).toBeFocused();
  await expect(list.getByRole("listitem")).toHaveCount(3); // the new row is a row of the list
  await box.fill(`Calcium hardness 200-400 ppm ${tag}`);
  await box.press("Enter");
  await box.press("Enter").catch(() => {});
  await expect(list.getByRole("listitem")).toHaveCount(3);
  await expect(list.getByRole("button", { name: "Add a performance standard" })).toBeFocused(); // ready for the next
  expect(writes).toBe(1);
  // Its limit: the row's ⋯ Edit…, as for any other row; Limit… folded there.
  await stdMenu(page, list, `Calcium hardness 200-400 ppm ${tag}`, "Edit…");
  await list.getByRole("button", { name: "Limit…" }).click();
  await list.getByRole("textbox", { name: "Parameter" }).fill("Calcium hardness");
  await choose(list.getByRole("combobox", { name: "Comparator" }), "between");
  await list.getByRole("textbox", { name: "Value" }).fill("200-400");
  await list.getByRole("textbox", { name: "Unit" }).fill("ppm");
  await list.getByRole("textbox", { name: "Source" }).fill("E25 manual");
  await list.getByRole("button", { name: "Save performance standard" }).click();
  await expect(list.getByRole("listitem").nth(2)).toContainText("Calcium hardness between 200-400 ppm · E25 manual");
  // Move it to the top; edit the text; the table's cell shows the list on one line.
  await stdMenu(page, list, `Calcium hardness 200-400 ppm ${tag}`, "Move up");
  await expect(list.getByRole("button", { name: `Actions for Calcium hardness 200-400 ppm ${tag}` })).toBeEnabled();
  await stdMenu(page, list, `Calcium hardness 200-400 ppm ${tag}`, "Move up");
  await expect(list.getByRole("listitem").nth(0)).toContainText("Calcium hardness");
  await stdMenu(page, list, "pH 7.2-7.8", "Edit…");
  await list.getByRole("textbox", { name: "Performance standard" }).fill("pH 7.4-7.6");
  await list.getByRole("button", { name: "Save performance standard" }).click();
  await expect(list).toContainText("pH 7.4-7.6");
  // Remove one, after asking.
  await stdMenu(page, list, "Total alkalinity 80-120 ppm", "Remove…");
  await page.getByRole("alertdialog", { name: "Remove this performance standard?" }).getByRole("button", { name: "Remove performance standard" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // The functional failure: which standard it breaches is where it sits. Its panel has no
  // Breaches picker; the panel's ⋯ Move to… puts it under a standard.
  const ffRow = trow(page, `^Functional failure: pH above 7.8 ${tag}`);
  await ffRow.locator(".tp-nm").dblclick();
  const fdlg = panel(page);
  await expect(fdlg).toBeVisible();
  await expect(fdlg.getByRole("combobox", { name: "Breaches" })).toHaveCount(0);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/fail-panel-no-breaches-1280.png` });
  await fdlg.getByRole("button", { name: "More for this functional failure" }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: "Move to…" }).click();
  const moveDlg = page.getByRole("dialog", { name: `Move “pH above 7.8 ${tag}”` });
  const newStd = (await (await request.get(`${M}/functions/${p.fn.id}`)).json()).standards.find((st) => st.text === "pH 7.4-7.6");
  await pickPlace(moveDlg, newStd.id, "pH 7.4-7.6");
  await expect(moveDlg.getByRole("status")).not.toContainText("checking");
  await moveDlg.getByRole("button", { name: "Move", exact: true }).click();
  await expect(moveDlg).toHaveCount(0);
  await expect(page.locator(".toast-screen")).toContainText(`“pH above 7.8 ${tag}” now breaches “pH 7.4-7.6”.`);
  // Picked in its new place: the panel shows it, under the standard.
  await expect(panel(page).getByRole("navigation", { name: "Inside" })).toContainText("pH 7.4-7.6");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  fn = await (await request.get(`${M}/functions/${p.fn.id}`)).json();
  expect(fn.standards.map((st) => [st.text, st.failures])).toEqual([[`Calcium hardness 200-400 ppm ${tag}`, 0], ["pH 7.4-7.6", 1]]);
  expect(fn.failures[0].standard.text).toBe("pH 7.4-7.6");
  // The hint follows: one standard still has no failure; the details say so.
  await fnRow.locator(".tp-nm").dblclick();
  await expect(standardsOf(page).getByText("No functional failure yet")).toHaveCount(1);
  await page.keyboard.press("Escape");
  // The standards are rows of the tree, not a column: the Columns menu doesn't offer one.
  await openColumns(page);
  await expect(page.getByRole("group", { name: "Columns to show" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /Performance standard/ })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(trow(page, `^Performance standard: Calcium hardness 200-400 ppm ${tag}`)).toBeVisible();
  await expectHealthy(page, problems, { label: "rcm standards dialog" });
});

test("the Details panel adds in place (Enter, Esc, leaving the box, several in a row), and a second standard keeps the one text as the first", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const p = await plant(request, tag, "At least 50 L/s");
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const fnRow = trow(page, `^Function: Keep the water balanced ${tag}`);
  await fnRow.locator(".tp-nm").click();
  await page.keyboard.press("Enter");
  const details = page.getByRole("complementary", { name: "Details" });
  const list = details.getByRole("region", { name: "Performance standards" });
  await expect(list.getByRole("listitem")).toHaveCount(1);
  await expect(list.getByRole("button", { name: "Split into performance standards…" })).toHaveCount(0); // one text, no ';': nothing to split
  // Enter on the add row starts it; Esc drops it quietly (the details stay open).
  const addRow = list.getByRole("button", { name: "Add a performance standard" });
  await addRow.focus();
  await page.keyboard.press("Enter");
  const box = list.getByRole("textbox", { name: "New performance standard" });
  await expect(box).toBeFocused();
  await box.fill("Never kept");
  await page.keyboard.press("Escape");
  await expect(box).toHaveCount(0);
  await expect(details).toBeVisible();
  await expect(addRow).toBeFocused();
  // Two in a row: Enter saves each, the add row back for the next.
  await page.keyboard.press("Enter");
  await box.fill("At 4 bar");
  await box.press("Enter");
  await expect(list.getByRole("listitem")).toHaveCount(2);
  await expect(addRow).toBeFocused();
  await page.keyboard.press("Enter");
  await box.fill("Below 60 °C");
  await box.press("Enter");
  await expect(list.getByRole("listitem")).toHaveCount(3);
  // Leaving an empty box drops it; leaving a typed one keeps it.
  await addRow.click();
  await details.getByRole("heading", { level: 3, name: "Performance standards" }).click();
  await expect(box).toHaveCount(0);
  await addRow.click();
  await box.fill("Under 70 dB");
  await details.getByRole("heading", { level: 3, name: "Performance standards" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(4);
  await expect(list.getByRole("listitem").nth(0)).toContainText("At least 50 L/s");
  // The list shows the new one at once; the save may still be on its way.
  await expect.poll(async () => (await (await request.get(`${M}/functions/${p.fn.id}`)).json()).standards.map((st) => st.text))
    .toEqual(["At least 50 L/s", "At 4 bar", "Below 60 °C", "Under 70 dB"]);
  await expectHealthy(page, problems, { label: "rcm standards details" });
});

test("at 400 px the standards list and its forms fit the sheet", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await plant(request, tag);
  await postOk(request, `${M}/functions/${p.fn.id}/standards`, { text: "Calcium hardness 200-400 ppm" });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const fnRow = trow(page, `^Function: Keep the water balanced ${tag}`);
  await fnRow.getByRole("button", { name: /^Actions for / }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: "Open", exact: true }).click();
  const dlg = panel(page);
  await expect(dlg).toBeVisible();
  const list = standardsOf(page);
  await expect(list.getByRole("listitem")).toHaveCount(2);
  // The add row: full width, a touch target; its new row fits.
  const addRow = list.getByRole("button", { name: "Add a performance standard" });
  const ab = await addRow.boundingBox();
  expect(ab.height).toBeGreaterThanOrEqual(40);
  await addRow.click();
  await expect(list.getByRole("textbox", { name: "New performance standard" })).toBeFocused();
  expect(await overflow(page)).toBe(0);
  const nb = await list.getByRole("textbox", { name: "New performance standard" }).boundingBox();
  expect(nb.x + nb.width).toBeLessThanOrEqual(400.5);
  await page.keyboard.press("Escape");
  await expect(addRow).toBeVisible();
  // A row's Edit… with its Limit… open fits too.
  await stdMenu(page, list, "Calcium hardness 200-400 ppm", "Edit…");
  await list.getByRole("button", { name: "Limit…" }).click();
  expect(await overflow(page)).toBe(0);
  const box = await dlg.boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(400.5);
  await list.getByRole("button", { name: "Cancel" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await overflow(page)).toBe(0);
  await expectHealthy(page, problems, { label: "rcm standards phone" });
});

test("screenshots of the function's standards list in its details (SMOKE_SHOTS_DIR)", async ({ page, request }) => {
  test.skip(!SHOTS, "only when saving screenshots");
  const tag = "shot";
  const p = await plant(request, tag, "pH 7.2-7.8");
  await postOk(request, `${M}/functions/${p.fn.id}/standards`, {
    text: "Total alkalinity 80-120 ppm", parameter: "Total alkalinity", comparator: "between", value: "80-120", unit: "ppm", source: "E25 manual",
  });
  await postOk(request, `${M}/functions/${p.fn.id}/standards`, { text: "Calcium hardness 200-400 ppm", when: "while the pool is in use" });
  const fn = await (await request.get(`${M}/functions/${p.fn.id}`)).json();
  await request.patch(`${M}/functional-failures/${p.ff.id}`, { data: { standard_id: fn.standards[0].id } });
  for (const [w, h] of [[1280, 800], [400, 860]]) {
    await page.setViewportSize({ width: w, height: h });
    await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
    const row = trow(page, `^Function: Keep the water balanced ${tag}`).first();
    if (w > 600) await row.locator(".tp-nm").dblclick();
    else {
      await row.getByRole("button", { name: /^Actions for / }).click();
      await page.getByRole("menuitem", { name: "Open", exact: true }).click();
    }
    await expect(panel(page)).toBeVisible();
    await standardsOf(page).scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/rcm-standards-panel-${w}.png` });
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
});
