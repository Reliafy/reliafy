// What was the Explorer's LSA tab is part of the Maintenance tab's one table now (Derryn, 22 Nov
// 2026: no sub-tabs on Maintenance). A task's What it needs (its LSA: labour, tools, spares,
// method) is a section of its details panel (folded; ?mtask=…&needs=1
// opens it), saved with the task's Save; the old ?tab=lsa&task= address opens it there. Package the tasks…
// on a level drafts packages from its tasks, in the table area, and the packages then sit at the
// meeting point of their tasks. The RCM's Cost and needs links to What it needs and back. A product's
// design has What it needs too (no packaging there), and its links stay on the product's page.
// At 400 px nothing scrolls sideways. Each test makes its own small plant through the API.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { readFileSync } from "node:fs";
import { headItem, subItem } from "./explorer.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const query = (page) => new URL(page.url()).searchParams;
const nameRow = (page, text) => page.locator(".tp-row", { has: page.locator(".tp-nm", { hasText: text }) });
const side = (page) => page.locator(".mt-task-panel");
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function plant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const pool = await post(`${M}/positions`, { name: `Package pool ${tag}` });
  const pump = await post(`${M}/positions`, { name: `Package pump ${tag}`, parent_id: pool.id });
  for (const [name, interval, unit] of [["Skim", 1, "weeks"], ["Test water", 1, "weeks"], ["Clean cell", 1, "months"]]) {
    await post(`${M}/positions/${pump.id}/tasks`, { name: `${name} ${tag}`, interval, unit });
  }
  return { pool, pump };
}

// Package the tasks…, then Make: each trade's visit holds tasks on different positions (the short
// one on the battery, its layer's on the alternator), every draft is made, and each package sits
// where its tasks are.
test("Package the tasks… on a level makes every draft; each package sits where its tasks meet", async ({ page, request, problems }) => {
  const tag = `g${Date.now()}`;
  const post = (path, data) => postOk(request, path, data);
  const set = await post(`${M}/positions`, { name: `Genset ${tag}` });
  const battery = await post(`${M}/positions`, { name: `Battery ${tag}`, parent_id: set.id });
  const alternator = await post(`${M}/positions`, { name: `Alternator ${tag}`, parent_id: set.id });
  await post(`${M}/positions/${battery.id}/tasks`, { name: `Test battery ${tag}`, interval: 3, unit: "months", trade: "Electrician" });
  await post(`${M}/positions/${alternator.id}/tasks`, { name: `Load bank test ${tag}`, interval: 6, unit: "months", trade: "Electrician" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${set.id}&sel=${set.id}&tab=maintenance`);
  await expect(page.locator(`[id="tp-${battery.id}"]`)).toBeVisible();
  await nameRow(page, `Genset ${tag}`).first().locator(".tp-nm").click({ button: "right" });
  // Package the tasks… is under More › (with Import maintenance plan…).
  await (await subItem(page, page.getByRole("menu").first(), "More", "Package the tasks…")).click();
  const packaging = page.locator(".pk-packaging");
  await expect(packaging.locator(".pk-prow")).toHaveCount(2);
  await shot(page, "lsa-package-drafts");
  await packaging.getByRole("button", { name: "Make 2 packages" }).click();
  await expect(page.getByText("Made 2 packages.")).toBeVisible();
  const made = await (await request.get(`${M}/packages?position_id=${set.id}`)).json();
  expect(made.packages).toHaveLength(2);
  // The packages are rows: one at the battery, one at the alternator (where each one's task is).
  // (A tree this small opened down to its tasks when the tab did.)
  const pkgRows = page.locator('[id^="tp-MP:"]');
  await expect(pkgRows).toHaveCount(2);
  await shot(page, "lsa-package-made");
  await expectHealthy(page, problems, { label: "Package the tasks, made" });
});

// The tasks as files to hand over: a row a task, a row for each thing a task needs, and each tool once.
test("the heading's menu exports the tasks, what each needs one per row, and the support equipment", async ({ page, request, problems }) => {
  const tag = `x${Date.now()}`;
  const set = await postOk(request, `${M}/positions`, { name: `Transfer skid ${tag}` });
  for (const n of [1, 2]) {
    const pump = await postOk(request, `${M}/positions`, { name: `Pump set ${n} ${tag}`, parent_id: set.id });
    const task = await postOk(request, `${M}/positions/${pump.id}/tasks`, { name: `Replace coupling ${tag}`, interval: 12, unit: "months" });
    const needs = await request.patch(`${M}/tasks/${task.id}`, { data: { resources: {
      labour: [{ trade: "Fitter", people: 1, hours: 1.5 }], tools: [{ name: "Alignment kit" }, { name: "Torque wrench" }],
      consumables: [{ name: "Grease", qty: 0.2, unit: "kg", cost: 4 }] } } });
    expect(needs.ok(), await needs.text()).toBeTruthy();
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${set.id}&sel=${set.id}&tab=maintenance`);
  await expect(nameRow(page, `Pump set 2 ${tag}`)).toBeVisible();
  const file = async (name) => {
    const item = await headItem(page, name);
    const [download] = await Promise.all([page.waitForEvent("download"), item.click()]);
    return { name: download.suggestedFilename(), rows: readFileSync(await download.path(), "utf8").trim().split("\n") };
  };
  const tasks = await file("Export CSV");
  expect(tasks.rows).toHaveLength(3);
  expect(tasks.rows[1]).toContain(",Fitter,"); // the trade its labour names
  const needs = await file("Export needs, one per row");
  expect(needs.name).toBe(`Transfer skid ${tag} Maintenance needs.csv`);
  expect(needs.rows).toHaveLength(1 + 2 * 4);
  const tools = await file("Export support equipment");
  expect(tools.rows.slice(1).map((r) => r.split(",").slice(0, 3))).toEqual([["Alignment kit", "1", "2"], ["Torque wrench", "1", "2"]]);
  // Each says where its task is, as the RCM worksheet's Position does, and what a year's uses are for.
  const path = (n) => `Transfer skid ${tag} › Pump set ${n} ${tag}`;
  expect(tasks.rows.map((r) => r.split(",").at(-1))).toEqual(["Position path", path(1), path(2)]);
  expect(needs.rows.at(-1).split(",").at(-1)).toBe(path(2));
  expect(tools.rows[1].split(",").slice(-2)).toEqual([`Transfer skid ${tag}`, `${path(1)}; ${path(2)}`]);
  // The same files from Export on the heading, and all of them as one workbook.
  const from = async (name) => {
    await page.getByRole("button", { name: `Export Transfer skid ${tag}`, exact: true }).click();
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("menuitem", { name }).click()]);
    return { name: download.suggestedFilename(), data: readFileSync(await download.path()) };
  };
  expect((await from("Needs, one per row (CSV)")).data.toString("utf8").trim().split("\n")).toEqual(needs.rows);
  const book = await from("Everything, one workbook (Excel)");
  expect(book.name).toBe(`Transfer skid ${tag} Support data.xlsx`);
  expect(book.data.subarray(0, 2).toString()).toBe("PK"); // a zip, as every .xlsx is
  await page.getByRole("tab", { name: "RCM", exact: true }).click();
  expect((await from("RCM worksheet (CSV)")).name).toBe(`Transfer skid ${tag} RCM.csv`);
  await expectHealthy(page, problems, { label: "Maintenance exports" });
});

// The trace from a part to the work that uses it, and the ways in and out of a part.
test("a part says which tasks use it and for what, an item's part opens the part, and a new part is made where it's listed", async ({ page, request, problems }) => {
  const tag = `u${Date.now()}`;
  const product = await postOk(request, `${M}/products`, { name: `Skid ${tag}`, part_number: `SK-${tag}`, rev: "A" });
  const pump = await postOk(request, `${M}/positions`, { name: `Pump set ${tag}`, parent_id: product.id });
  const part = await postOk(request, `${M}/parts`, { part_number: `CE-${tag}`, name: "Coupling element" });
  const task = await postOk(request, `${M}/positions/${pump.id}/tasks`, { name: `Replace coupling ${tag}`, interval: 12, unit: "months" });
  await request.patch(`${M}/tasks/${task.id}`, { data: { resources: { spares: [{ part_id: part.id, qty: 1 }] } } });
  const built = await postOk(request, `${M}/products/${product.id}/build`, { serial: `S-${tag}`, dry_run: false, date_unknown: true });
  await open(page, `/asset-register/items/${built.item.id}`);
  await page.getByRole("link", { name: `SK-${tag}` }).click();
  await expect(page).toHaveURL(new RegExp(`/asset-register/parts/${product.part.id}$`));
  await open(page, `/asset-register/parts/${part.id}`);
  await page.getByRole("link", { name: `Replace coupling ${tag}` }).first().click(); // the design's task
  await expect(page).toHaveURL(new RegExp(`/products/${product.id}\\?.*mtask=${task.id}`));
  await expect(nameRow(page, `Replace coupling ${tag}`)).toBeVisible();
  await open(page, `/asset-register/positions/${pump.id}`);
  await page.getByRole("button", { name: "Add part" }).click();
  const dialog = page.getByRole("dialog", { name: `Add a part to Pump set ${tag}` });
  await dialog.getByRole("combobox", { name: "Part", exact: true }).click();
  await page.getByRole("option", { name: "New part…" }).click();
  await dialog.getByLabel("Part number").fill(`NP-${tag}`);
  await dialog.getByLabel("Name", { exact: true }).fill("Seal kit");
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText(`NP-${tag}`).first()).toBeVisible();
  // An item with the part number typed in, not linked, is counted the same in the details as in the list under them.
  const rig = await postOk(request, `${M}/positions`, { name: `Rig ${tag}` });
  await postOk(request, `${M}/positions/${rig.id}/fit`, { new_item: { name: `Element ${tag}`, part_number: `CE-${tag}` }, on: "2026-06-02" });
  // The same on a part's own structure.
  await open(page, `/asset-register/parts/${part.id}`);
  await expect(page.locator(".maint-plate")).toContainText("Items of it1 · 1 with the part number typed in, not linked");
  await expect(page.getByRole("region", { name: "Where used" })).toContainText(`Element ${tag}`);
  await page.getByRole("button", { name: "Add a part", exact: true }).click();
  const inside = page.getByRole("dialog", { name: `Add a part to CE-${tag}` });
  await inside.getByRole("combobox", { name: "Part", exact: true }).click();
  await page.getByRole("option", { name: "New part…" }).click();
  await inside.getByLabel("Part number").fill(`SP-${tag}`);
  await inside.getByLabel("Name", { exact: true }).fill("Spider");
  await inside.getByRole("button", { name: "Add", exact: true }).click();
  await expect(inside).toHaveCount(0);
  await expect(page.getByText(`SP-${tag}`).first()).toBeVisible();
  await expectHealthy(page, problems, { label: "a part's uses" });
});

// A design's file says which revision it is, also straight after the revision is made (no reload between).
test("a product's exports are named with its revision, the new one as soon as it's saved", async ({ page, request, problems }) => {
  const tag = `r${Date.now()}`;
  const product = await postOk(request, `${M}/products`, { name: `Skid ${tag}`, part_number: `SK-${tag}`, rev: "A" });
  await postOk(request, `${M}/positions/${product.id}/tasks`, { name: `Look over ${tag}`, interval: 1, unit: "months" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/products/${product.id}`);
  const exported = async () => {
    await page.getByRole("tab", { name: "Maintenance" }).click();
    await expect(nameRow(page, `Skid ${tag}`)).toBeVisible();
    const item = await headItem(page, "Export CSV");
    const [download] = await Promise.all([page.waitForEvent("download"), item.click()]);
    return download.suggestedFilename();
  };
  expect(await exported()).toContain(`Skid ${tag} rev A`);
  await open(page, `/products/${product.id}?apply=${product.id}&applyrev=1`);
  // Naming the revision is the step in hand, so its button is the primary; then applying it is.
  const [saveIt, applyIt] = [page.getByRole("button", { name: "Save the revision" }), page.getByRole("button", { name: /^Apply/ }).last()];
  await expect(saveIt).not.toHaveClass(/secondary/);
  await expect(applyIt).toHaveClass(/secondary/);
  await page.getByLabel("Revision", { exact: true }).fill("B");
  await saveIt.click();
  await expect(page.getByText("The design is on revision B now.")).toBeVisible();
  await expect(saveIt).toHaveClass(/secondary/);
  await expect(applyIt).not.toHaveClass(/secondary/);
  expect(await exported()).toContain(`Skid ${tag} rev B`);
  await expectHealthy(page, problems, { label: "exports by revision" });
});

test("Next due follows a task's first due date (start)", async ({ page, request, problems }) => {
  const tag = `s${Date.now()}`;
  const pool = await postOk(request, `${M}/positions`, { name: `Start pool ${tag}` });
  const year = new Date().getFullYear() + 1;
  await postOk(request, `${M}/positions/${pool.id}/tasks`,
    { name: `Raise the acid dose for summer ${tag}`, interval: 12, unit: "months", start: `${year}-10-01` });
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${pool.id}&sel=${pool.id}&tab=lsa`); // the old address
  await expect.poll(() => query(page).get("tab")).toBe("maintenance");
  await expect(nameRow(page, `Raise the acid dose for summer ${tag}`)).toContainText(new RegExp(`Oct.*${year}|${year}.*Oct`));
  await expectHealthy(page, problems, { label: "lsa start", root: ".tx" });
});

test("What it needs is a section of the task's details: add a labour line and a tool, then Save", async ({ page, request, problems }) => {
  const tag = `l${Date.now()}`;
  const p = await plant(request, tag);
  const tasks = await (await request.get(`${M}/task-table?position_id=${p.pump.id}`)).json();
  const test = tasks.tasks.find((t) => t.name === `Test water ${tag}`);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pool.id}&sel=${p.pump.id}&tab=maintenance`);
  await nameRow(page, `Test water ${tag}`).first().locator(".tp-nm").click({ button: "right" });
  const menu = page.getByRole("menu");
  await expect(menu.getByRole("menuitem", { name: "What it needs…" })).toHaveCount(0); // no entry of its own
  await menu.getByRole("menuitem", { name: "Open", exact: true }).click();
  // Labour, Parts and Tools and method are fold-outs (Derryn, 23 Nov 2026), folded until asked for.
  const needs = side(page).getByRole("button", { name: /^Tools and method/ });
  await expect(needs).toBeVisible();
  await expect(side(page).getByRole("region", { name: "What it needs" })).toHaveCount(0);
  await expect(side(page).getByRole("region", { name: "Labour" })).toHaveCount(0);
  await side(page).getByRole("button", { name: /^Labour/ }).click();
  await needs.click();
  const labour = side(page).getByRole("region", { name: "Labour" });
  await labour.getByRole("button", { name: "+ Add labour" }).click();
  await labour.getByRole("textbox", { name: "Trade, line 1" }).fill("Pool technician");
  await labour.getByRole("spinbutton", { name: "Hours each, line 1" }).fill("0.1"); // any figure, not only quarter hours
  const tools = side(page).getByRole("region", { name: "Tools and instruments" });
  await tools.getByRole("button", { name: "+ Add a tool" }).click();
  await tools.getByRole("textbox", { name: "Tool, line 1" }).fill("Photometer");
  await shot(page, "lsa-task-desktop");
  await expect(side(page).getByRole("button", { name: "Save" })).toHaveCount(1); // the footer's, the only one
  await side(page).getByRole("button", { name: "Save" }).click();
  await expect.poll(() => query(page).get("mtask")).toBeNull();
  // The old address opens the task with the section open, and what was saved is there.
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pool.id}&sel=${p.pump.id}&tab=maintenance&mtask=${test.id}&needs=1`);
  await expect(side(page).getByRole("button", { name: /^Labour/ })).toContainText("0.1 h Pool technician");
  await expect(side(page).getByRole("textbox", { name: "Tool, line 1" })).toHaveValue("Photometer");
  await expect(side(page).getByRole("link", { name: "What it needs (LSA)" })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "lsa task", root: ".tx" });
});
test("a task's form with changes not saved asks before another tab or row takes it", async ({ page, request, problems }) => {
  const tag = `u${Date.now()}`;
  const p = await plant(request, tag);
  const tasks = await (await request.get(`${M}/task-table?position_id=${p.pump.id}`)).json();
  const task = tasks.tasks[0];
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pool.id}&sel=${p.pump.id}&tab=maintenance&mtask=${task.id}`);
  const tab = (name) => page.getByRole("tab", { name, exact: true });
  // Only opened: nothing is asked.
  await expect(side(page).getByRole("button", { name: /^Labour/ })).toBeVisible();
  await tab("Summary").click();
  await expect(tab("Summary")).toHaveAttribute("aria-selected", "true");
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pool.id}&sel=${p.pump.id}&tab=maintenance&mtask=${task.id}`);
  await side(page).getByRole("button", { name: /^Labour/ }).click();
  const labour = side(page).getByRole("region", { name: "Labour" });
  await labour.getByRole("button", { name: "+ Add labour" }).click();
  await labour.getByRole("textbox", { name: "Trade, line 1" }).fill("Pool technician");
  const ask = page.getByRole("alertdialog", { name: "Discard the changes to this task?" });
  await tab("RCM").click();
  await ask.getByRole("button", { name: "Keep editing" }).click();
  await expect(labour.getByRole("textbox", { name: "Trade, line 1" })).toHaveValue("Pool technician");
  await expect(tab("Maintenance")).toHaveAttribute("aria-selected", "true");
  await page.locator(`.tp-row[data-key="${p.pool.id}"] .tp-nm`).click(); // another row
  await ask.getByRole("button", { name: "Keep editing" }).click();
  await expect(labour).toBeVisible();
  await tab("RCM").click();
  await ask.getByRole("button", { name: "Discard the changes" }).click();
  await expect(tab("RCM")).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "leaving a task's form" });
});

test("a task's LSA and its row on the RCM tab link to each other: Serves → the task's row, What it needs → back", async ({ page, request, problems }) => {
  const tag = `k${Date.now()}`;
  const post = (path, data) => postOk(request, path, data);
  const pump = await post(`${M}/positions`, { name: `Package link pump ${tag}` });
  const fn = await post(`${M}/positions/${pump.id}/functions`, { text: `Move water ${tag}` });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `No flow ${tag}` });
  const fm = await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Impeller clogs ${tag}`, functional_failure_id: ff.id });
  const res = await request.put(`${M}/failure-modes/${fm.id}/decision`, {
    data: { consequence: "operational", decision: { outcome: "on_condition", task: `Look in the basket ${tag}`, interval: 1, interval_unit: "weeks" } },
  });
  expect(res.ok()).toBeTruthy();
  const taskId = (await res.json()).decision.task_id;
  await page.setViewportSize({ width: 1280, height: 800 });
  // The old address of a task's LSA opens it beside the Maintenance tab's table.
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pump.id}&tab=lsa&task=${taskId}`);
  await expect.poll(() => [query(page).get("tab"), query(page).get("mtask"), query(page).get("needs")]).toEqual(["maintenance", taskId, "1"]);
  const serves = side(page).locator(".lsa-modes");
  await expect(serves).toContainText(`Impeller clogs ${tag}`);
  await serves.getByRole("link", { name: `Impeller clogs ${tag}` }).click();
  await expect.poll(() => query(page).get("tab")).toBe("rcm");
  const table = page.getByRole("treegrid", { name: /and their RCM/ });
  const taskRow = table.getByRole("row", { name: new RegExp(`^Task: Look in the basket ${tag}`) });
  await expect(taskRow).toHaveAttribute("aria-selected", "true");
  // Its details: Cost and needs, with the way back to the whole task.
  await taskRow.locator(".tp-nm").dblclick();
  const logistics = page.getByRole("complementary", { name: "Details" }).getByRole("region", { name: "Cost and needs" });
  await expect(logistics.getByRole("button", { name: /^Labour/ })).toBeVisible();
  await logistics.getByRole("link", { name: "Open in Maintenance ›" }).click();
  await expect.poll(() => [query(page).get("tab"), query(page).get("mtask")]).toEqual(["maintenance", taskId]);
  await expect(side(page).getByRole("heading", { name: `Look in the basket ${tag}` })).toBeVisible();
  await expectHealthy(page, problems, { label: "lsa and rcm task links", root: ".tx" });
});

test("a product's design: What it needs on its tasks, no packaging or forecasts; its links stay on the product's page", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const post = (path, data) => postOk(request, path, data);
  const product = await post(`${M}/products`, { name: `LSA drone ${tag}`, part_number: `LD-${tag}` });
  const motor = await post(`${M}/positions`, { name: `Motor ${tag}`, parent_id: product.id });
  const fn = await post(`${M}/positions/${motor.id}/functions`, { text: `Turn the propeller ${tag}` });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `No thrust ${tag}` });
  const fm = await post(`${M}/positions/${motor.id}/failure-modes`, { text: `Bearing wears ${tag}`, functional_failure_id: ff.id });
  const res = await request.put(`${M}/failure-modes/${fm.id}/decision`, {
    data: { consequence: "operational", decision: { outcome: "on_condition", task: `Spin the motor by hand ${tag}`, interval: 1, interval_unit: "months" } },
  });
  expect(res.ok()).toBeTruthy();
  const taskId = (await res.json()).decision.task_id;
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/products/${product.id}?view=lsa&sel=${motor.id}`); // the old address
  await expect(page).toHaveURL(new RegExp(`/products/${product.id}\\?.*view=maintenance`));
  const task = nameRow(page, `Spin the motor by hand ${tag}`);
  await expect(task).toBeVisible();
  // No Forecast row under a design's task (no due dates there), and no Package… in its menu.
  await expect(page.locator('[id^="tp-MF:"]')).toHaveCount(0);
  await task.locator(".tp-nm").click({ button: "right" });
  const menu = page.getByRole("menu");
  await expect(menu.getByRole("menuitem", { name: "Package…" })).toHaveCount(0);
  await expect(menu.getByRole("menuitem", { name: /^Open in/ })).toHaveCount(0);
  await menu.getByRole("menuitem", { name: "Open", exact: true }).click();
  await expect.poll(() => query(page).get("mtask")).toBe(taskId);
  await side(page).getByRole("button", { name: /^Labour/ }).click();
  const labour = side(page).getByRole("region", { name: "Labour" });
  await labour.getByRole("button", { name: "+ Add labour" }).click();
  await labour.getByRole("textbox", { name: "Trade, line 1" }).fill("Drone technician");
  await labour.getByRole("spinbutton", { name: "Hours each, line 1" }).fill("0.25");
  await shot(page, "lsa-design-task");
  // Serves (in What it needs): the task's row on the design's RCM tab, still on the product's page.
  await side(page).getByRole("button", { name: /^Tools and method/ }).click();
  await side(page).locator(".lsa-modes").getByRole("link", { name: `Bearing wears ${tag}` }).click();
  await expect(page).toHaveURL(new RegExp(`/products/${product.id}\\?.*view=rcm`));
  await expectHealthy(page, problems, { label: "design lsa", root: ".tx" });
});

test("What it needs at 400 px: the task's LSA fits, nothing scrolls sideways", async ({ page, request }) => {
  const tag = `m${Date.now()}`;
  const p = await plant(request, tag);
  const tasks = await (await request.get(`${M}/task-table?position_id=${p.pump.id}`)).json();
  const skim = tasks.tasks.find((t) => t.name === `Skim ${tag}`);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pool.id}&sel=${p.pump.id}&tab=maintenance&mtask=${skim.id}&needs=1`);
  await expect(side(page).getByRole("region", { name: "Tools and method" })).toBeVisible();
  await side(page).getByRole("button", { name: /^Labour/ }).click();
  await side(page).getByRole("region", { name: "Labour" }).getByRole("button", { name: "+ Add labour" }).click();
  await side(page).getByRole("region", { name: "Tools and instruments" }).getByRole("button", { name: "+ Add a tool" }).click();
  await shot(page, "lsa-task-phone");
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  // A phone has no panel heading to say it in, so a save is said at the foot of the screen.
  await side(page).getByRole("textbox", { name: "What's done" }).fill(`Skim well ${tag}`);
  await side(page).getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: `Saved Skim well ${tag}.` })).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
});

test("the first time a tab opens on a small asset, the tree opens down to its tasks; what's closed after that stays closed", async ({ page, request, problems }) => {
  const tag = `n${Date.now()}`;
  const skid = await postOk(request, `${M}/positions`, { name: `Small skid ${tag}` });
  const pump = await postOk(request, `${M}/positions`, { name: `Pump ${tag}`, parent_id: skid.id });
  const motor = await postOk(request, `${M}/positions`, { name: `Motor ${tag}`, parent_id: pump.id });
  await postOk(request, `${M}/positions`, { name: `Panel ${tag}`, parent_id: skid.id });
  const late = await postOk(request, `${M}/positions/${motor.id}/tasks`, { name: `Grease ${tag}`, interval: 1, unit: "months" });
  const done = await request.patch(`${M}/tasks/${late.id}`, { data: { last_done: "2026-01-10" } });
  expect(done.ok(), await done.text()).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${skid.id}&sel=${skid.id}&tab=maintenance`);
  const task = page.getByRole("row", { name: new RegExp(`Grease ${tag}`) });
  await expect(task).toBeVisible(); // two levels down, nothing clicked
  // Its Next due says overdue, all of the word.
  const due = task.getByText(/10 Feb 2026 · overdue/);
  await expect(due).toBeVisible();
  expect(await due.evaluate((el) => { const c = el.closest(".rw-c") || el; return c.scrollWidth - c.clientWidth; })).toBeLessThanOrEqual(0);
  // The pump closed, another tab and back: still closed.
  await page.getByRole("row", { name: new RegExp(`Pump ${tag}`) }).locator(".tp-chev").first().click();
  await expect(task).toHaveCount(0);
  await page.getByRole("tab", { name: "Summary", exact: true }).click();
  await page.getByRole("tab", { name: "Maintenance", exact: true }).click();
  await expect(page.getByRole("row", { name: new RegExp(`Panel ${tag}`) })).toBeVisible();
  await expect(task).toHaveCount(0);
  await expectHealthy(page, problems, { label: "Maintenance opened down" });
});

test("a product's page opens down to its tasks and failure modes too, with no row picked yet", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const product = await postOk(request, `${M}/products`, { name: `Skid ${tag}`, part_number: `SD-${tag}`, rev: "A" });
  const pump = await postOk(request, `${M}/positions`, { name: `Pump ${tag}`, parent_id: product.id });
  const motor = await postOk(request, `${M}/positions`, { name: `Motor ${tag}`, parent_id: pump.id });
  await postOk(request, `${M}/positions/${motor.id}/tasks`, { name: `Grease ${tag}`, interval: 1, unit: "months" });
  await postOk(request, `${M}/positions/${motor.id}/failure-modes`, { text: `Bearing seizes ${tag}` });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/products/${product.id}`);
  await page.getByRole("tab", { name: "Maintenance", exact: true }).click();
  await expect(page.getByRole("row", { name: new RegExp(`Grease ${tag}`) })).toBeVisible();
  await page.getByRole("tab", { name: "RCM", exact: true }).click();
  await expect(page.getByRole("row", { name: new RegExp(`Bearing seizes ${tag}`) }).first()).toBeVisible();
  await expectHealthy(page, problems, { label: "A product opened down" });
});
