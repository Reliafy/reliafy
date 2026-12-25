// Work required by law: what closing its job asks, the files on the job, what a closed job says and lets you add, a
// failed inspection and the job that puts it right, a package's visit asked about line by line, and the list of it all.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const LIST = "/maintenance/required-by-law";
const LAW = "Lifting Equipment Regulations, reg 9";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const day = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const shot = async (page, name, opts = {}) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, ...opts }); };
// The whole of the closing form, on a page tall enough that the bar at the top isn't over it.
const shotOfClosing = async (page, name) => {
  if (!SHOTS) return;
  const size = page.viewportSize();
  await page.setViewportSize({ width: size.width, height: 3000 });
  await closing(page).screenshot({ path: `${SHOTS}/${name}.png` });
  await page.setViewportSize(size);
};
const jobPath = (w) => `/maintenance/work-orders/${w.id}`;
const PDF = Buffer.from("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n");
const legal = (page) => page.getByTestId("legal-closing");
const closing = (page) => page.getByRole("region", { name: "Close it" });

// A crane at a site of its own, inspected each year by law, due ten days ago.
async function crane(request) {
  const tag = `c${Date.now() % 10_000_000}${Math.floor(Math.random() * 90 + 10)}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const get = async (path) => (await request.get(`${M}${path}`)).json();
  const site = await post("/locations", { name: `North yard ${tag}` });
  const pos = await post("/positions", { name: `Crane ${tag}`, location_id: site.id });
  const task = (name, more = {}) => post(`/positions/${pos.id}/tasks`, { name: `${name} ${tag}`, interval: 1, unit: "years", last_done: day(-375), source: "statutory", reference: LAW, ...more });
  const inspect = await task("Annual inspection");
  const raise = (t = inspect) => post("/work-orders", { task_id: t.id, title: t.name, type: "inspection" });
  const rows = async () => (await get(`/legal-work?location_id=${site.id}`)).rows;
  return { tag, post, get, site, pos, task, inspect, raise, rows, list: `${LIST}?location=${site.id}` };
}

for (const width of [1280, 400]) {
  test(`closing asks who inspected it and the result, and the certificate is on the job and the list, at ${width} px`, async ({ page, request, problems }) => {
    const x = await crane(request);
    const w = await x.raise();
    await page.setViewportSize({ width, height: 900 });
    await open(page, jobPath(w));
    await expect(page.getByText(`Required by law: ${LAW}. Closing it asks who inspected it and the result.`)).toBeVisible();
    const form = legal(page);
    const what = closing(page).getByLabel("What was done", { exact: true });
    if (await what.getAttribute("data-value") === "" || await what.count()) await choose(what, "checked").catch(() => {});
    await expect(closing(page).getByRole("button", { name: "Say who inspected it" })).toBeDisabled();
    await form.getByLabel("Who inspected or did it").fill("Harbour Cranes Pty Ltd");
    await expect(closing(page).getByRole("button", { name: "Choose the result" })).toBeDisabled();
    await form.getByRole("radio", { name: "Passed", exact: true }).click();
    await form.getByLabel("Certificate or report number").fill("LC-20417");
    // The file goes on the job there and then, and nothing typed is lost.
    await form.getByRole("button", { name: "Add a PDF" }).click();
    await form.locator('input[type="file"]').setInputFiles({ name: "Inspection certificate LC-20417.pdf", mimeType: "application/pdf", buffer: PDF });
    await form.getByRole("button", { name: "Upload" }).click();
    await expect(form.getByText("On this job: Inspection certificate LC-20417")).toBeVisible();
    await expect(form.getByLabel("Who inspected or did it")).toHaveValue("Harbour Cranes Pty Ltd");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.scrollIntoViewIfNeeded();
    await shot(page, `close-form-${width}`);
    await shotOfClosing(page, `close-form-section-${width}`);
    await closing(page).getByRole("button", { name: "Close work order" }).click();

    const said = page.getByRole("region", { name: "Required by law" });
    await expect(said.getByText("Inspected by Harbour Cranes Pty Ltd · Certificate LC-20417")).toBeVisible();
    await expect(said.getByText("Passed", { exact: true })).toBeVisible();
    await expect(page.getByText("No proof yet")).toHaveCount(0);
    // The file is still there once it's closed, and opens; another can be added.
    const docs = page.getByRole("region", { name: "Documents (certificates, reports)" });
    await docs.getByRole("button", { name: "Inspection certificate LC-20417", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Inspection certificate LC-20417" })).toBeVisible();
    await page.keyboard.press("Escape");
    await docs.getByRole("button", { name: "Add a link" }).click();
    await docs.getByLabel("Link (https://…)").fill("https://example.com/lc-20417");
    await docs.getByLabel("Title").fill("Inspector's register entry");
    await docs.getByRole("button", { name: "Add", exact: true }).click();
    await expect(docs.getByRole("link", { name: "Inspector's register entry" })).toHaveAttribute("rel", /noopener/);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    await shot(page, `closed-job-${width}`, { fullPage: true });
    await page.getByRole("button", { name: "History", exact: true }).click();
    await expect(page.getByText(/passed, by Harbour Cranes Pty Ltd, certificate LC-20417/)).toBeVisible();

    await open(page, x.list);
    await expect(page.getByText("1 task is required by law. None is overdue, failed or missing anything.")).toBeVisible();
    await expect(page.getByRole("link", { name: new RegExp(`Annual inspection ${x.tag}`) }).first()).toBeVisible();
    await expect(page.getByText(/Harbour Cranes Pty Ltd/).first()).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}

test("a failed one says so until it's inspected again on the job that put it right", async ({ page, request, problems }) => {
  const x = await crane(request);
  const w = await x.raise();
  await x.post(`/work-orders/${w.id}/close`, { on: day(-3), actions: [{ kind: "inspect", finding: "ok" }],
    legal: [{ task_id: x.inspect.id, who: "Harbour Cranes", result: "failed", number: "R-9" }] });
  await open(page, jobPath(w));
  await expect(page.getByRole("banner").or(page.locator("main")).getByText("Failed", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(`“${x.inspect.name}” failed on ${x.pos.name}. Put it right, then have it inspected again on the same job.`)).toBeVisible();
  await page.getByRole("button", { name: "Raise a corrective work order" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /^#\d+ Fix/ })).toBeVisible();
  await choose(closing(page).getByLabel("What was done", { exact: true }), "repair");
  // Not asked for until it's ticked.
  await expect(closing(page).getByRole("button", { name: "Close work order" })).toBeEnabled();
  await legal(page).getByRole("checkbox", { name: /was inspected again/ }).check();
  await legal(page).getByLabel("Who inspected or did it").fill("Harbour Cranes");
  await legal(page).getByRole("radio", { name: "Passed with conditions" }).click();
  await expect((await x.rows())[0].marks).toContain("failed");
  await closing(page).getByRole("button", { name: "Close work order" }).click();
  await expect(page.getByText("inspected again after it failed", { exact: false })).toBeVisible();
  const [row] = await x.rows();
  expect(row.failed).toBeNull();
  expect(row.last_done).toBe(day(-3)); // its dates don't move for being looked at again
  await expectHealthy(page, problems);
});

for (const width of [1280, 400]) {
  test(`a visit with several asks once who, and each line's result, at ${width} px`, async ({ page, request, problems }) => {
    const x = await crane(request);
    const tasks = [x.inspect, await x.task("Load test"), await x.task("Wire rope inspection", { reference: "Lifting Equipment Regulations, reg 11" }), await x.task("Grease the slew ring", { source: "manual", reference: "" })];
    const pkg = await x.post("/packages", { name: `Yearly crane visit ${x.tag}`, position_id: x.pos.id, every: 1, unit: "years", anchor: day(2), tasks: tasks.map((t) => t.id) });
    const { work_order: job } = await x.post(`/packages/${pkg.id}/raise`, {});
    const mark = (t, body) => request.put(`${M}/work-orders/${job.id}/lines/${t.id}`, { data: body });
    for (const t of [tasks[0], tasks[1], tasks[3]]) expect((await mark(t, { state: "done" })).ok()).toBe(true);
    expect((await mark(tasks[2], { state: "not_done", reason: "No access to the drum" })).ok()).toBe(true);
    await page.setViewportSize({ width, height: 900 });
    await open(page, jobPath(job));
    await expect(page.getByText("3 of its tasks are required by law. Closing it asks who inspected them and the result.")).toBeVisible();
    const form = legal(page);
    await expect(form.getByText(`This job does 2 tasks required by law: ${LAW}.`)).toBeVisible(); // not the one that wasn't done
    const lines = form.getByTestId("legal-line");
    await expect(lines).toHaveCount(2);
    await form.getByLabel("Who inspected or did them").fill("Harbour Cranes");
    await expect(closing(page).getByRole("button", { name: "Choose 2 more results" })).toBeDisabled();
    await lines.nth(0).getByRole("radio", { name: "Passed", exact: true }).click();
    await lines.nth(1).getByRole("radio", { name: "Failed" }).click();
    await lines.nth(1).getByRole("button", { name: /^Different inspector or certificate/ }).click();
    await lines.nth(1).getByLabel("Who inspected or did it").fill("Riggers and Co");
    await lines.nth(1).getByLabel("Certificate or report number").fill("LT-3");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.scrollIntoViewIfNeeded();
    await shotOfClosing(page, `close-form-visit-${width}`);
    await closing(page).getByRole("button", { name: "Close work order" }).click();
    await expect(page.getByTestId("legal-said").getByRole("listitem")).toHaveCount(2);
    const rows = Object.fromEntries((await x.rows()).map((r) => [r.task_id, r]));
    expect(rows[tasks[0].id].last).toMatchObject({ who: "Harbour Cranes", result: "passed", missing: ["proof"] });
    expect(rows[tasks[1].id].last).toMatchObject({ who: "Riggers and Co", result: "failed", number: "LT-3", missing: [] });
    expect(rows[tasks[2].id].last).toBeNull();
    await expectHealthy(page, problems);
  });
}

test("closed by a script that says nothing of it: the job and the list say what's missing, and it's added there", async ({ page, request, problems }) => {
  const x = await crane(request);
  const w = await x.raise();
  await x.post(`/work-orders/${w.id}/close`, { actions: [{ kind: "inspect", finding: "ok" }] });
  await open(page, `${x.list}&show=missing`);
  await expect(page.getByText("Not said: who inspected it and the result")).toBeVisible();
  await expect(page.getByText("No proof yet")).toBeVisible();
  await page.getByRole("row", { name: new RegExp(x.inspect.name) }).getByRole("link", { name: `#${w.number}` }).click();
  const said = page.getByRole("region", { name: "Required by law" });
  await said.getByRole("button", { name: "Add what's missing…" }).click();
  const form = page.getByRole("dialog", { name: `Add to #${w.number}` });
  await expect(form.getByText("Give at least one of these.")).toBeVisible();
  await form.getByLabel("Who inspected or did it").fill("Harbour Cranes");
  await form.getByRole("radio", { name: "Passed", exact: true }).click();
  await form.getByRole("button", { name: "Add", exact: true }).click();
  await expect(said.getByText("Inspected by Harbour Cranes")).toBeVisible();
  await expect(said.getByRole("button", { name: "Add certificate details…" })).toBeVisible();
  // Putting it right: the result was wrong. Then it isn't done after all, and the list drops it.
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Correct this close…" }).click();
  let fix = page.getByRole("dialog", { name: `Correct the close of #${w.number}` });
  await expect(fix.getByLabel("Who inspected or did it")).toHaveValue("Harbour Cranes");
  await expect(fix.getByText("Nothing is different yet.")).toBeVisible();
  await fix.getByRole("radio", { name: "Failed" }).click();
  await fix.getByLabel("Why").fill("Read off the wrong line of the report");
  await fix.getByRole("button", { name: "Correct the close" }).click();
  await expect(page.getByText(/^Close corrected .*: the result was failed, not passed\. Why: Read off the wrong line of the report\.$/)).toBeVisible();
  expect((await x.rows())[0].marks).toContain("failed");
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Correct this close…" }).click();
  fix = page.getByRole("dialog", { name: `Correct the close of #${w.number}` });
  await fix.getByRole("radio", { name: "It isn't done: open it again" }).click();
  await fix.getByLabel("Why").fill("Wrong crane");
  await fix.getByRole("button", { name: "Open it again" }).click();
  await expect(legal(page)).toBeVisible();
  const [row] = await x.rows();
  expect([row.last, row.failed, row.last_done]).toEqual([null, null, day(-375)]);
  await expectHealthy(page, problems);
});

for (const width of [1280, 400]) {
  test(`the list says what's overdue, failed and missing, and narrows, at ${width} px`, async ({ page, request, problems }) => {
    const x = await crane(request);
    const close = async (t, body) => { const w = await x.raise(t); await x.post(`/work-orders/${w.id}/close`, { on: day(-40), actions: [{ kind: "inspect", finding: "ok" }], ...body(t) }); return w; };
    const vessel = await x.task("Pressure vessel inspection", { reference: "Pressure Equipment Regulations, reg 12", interval: 2 });
    const rope = await x.task("Wire rope inspection");
    const alarm = await x.task("Fire alarm test", { interval: 1, unit: "months", reference: "" });
    const w = await close(vessel, (t) => ({ legal: [{ task_id: t.id, who: "Harbour Inspections", result: "passed", number: "PV-88", expires: day(690) }] }));
    await x.post("/documents", { target_id: w.id, url: "https://example.com/pv-88.pdf", title: "Certificate PV-88", kind: "certificate" });
    await close(rope, (t) => ({ legal: [{ task_id: t.id, who: "Riggers and Co", result: "failed", number: "WR-2" }] }));
    await close(alarm, () => ({}));
    await page.setViewportSize({ width, height: 900 });
    await open(page, x.list);
    await expect(page.getByText("4 tasks are required by law: 2 overdue, 1 failed and 2 with something missing.")).toBeVisible();
    const rows = width > 720 ? page.locator("tbody tr") : page.locator(".maint-cards > li");
    await expect(rows).toHaveCount(4);
    await expect(rows.nth(0)).toContainText(/days overdue/);
    await expect(rows.filter({ hasText: vessel.name })).toContainText("Harbour Inspections");
    await expect(rows.filter({ hasText: alarm.name })).toContainText("No proof yet");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `legal-list-${width}`, { fullPage: true });
    await choose(page.getByRole("combobox", { name: "Show" }), "failed");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText(rope.name);
    await expect(page).toHaveURL(/show=failed/);
    await page.getByPlaceholder("Search the list…").fill("PV-88");
    await expect(page.getByText("None like that.")).toBeVisible();
    await choose(page.getByRole("combobox", { name: "Show" }), "");
    await expect(rows).toHaveCount(1);
    if (width > 720) {
      await expect(rows.first().getByRole("link", { name: "Certificate PV-88" })).toHaveAttribute("href", "https://example.com/pv-88.pdf");
      const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export to Excel" }).click()]);
      expect(file.suggestedFilename()).toMatch(/^Required by law \d{4}-\d\d-\d\d\.xlsx$/);
      expect(readFileSync(await file.path()).subarray(0, 2).toString()).toBe("PK");
    }
    await expectHealthy(page, problems);
  });
}

test("Orders and the calendar mark it, and Orders lists only it", async ({ page, request, problems }) => {
  const x = await crane(request);
  const w = await x.raise();
  const plain = await x.post("/work-orders", { position_id: x.pos.id, title: `Paint the hook ${x.tag}`, type: "corrective" });
  await postOk(request, `${M}/work-orders/planned`, { work_order_ids: [w.id], planned_for: day(0) });
  await open(page, `/maintenance/work-orders?location=${x.site.id}`);
  const row = (t) => page.getByRole("row", { name: new RegExp(t) });
  await expect(row(w.title).getByText("Required by law")).toBeVisible();
  await expect(row(plain.title).getByText("Required by law")).toHaveCount(0);
  await shot(page, "orders-mark-1280");
  await choose(page.getByRole("combobox", { name: "Kind" }), "law");
  await expect(row(plain.title)).toHaveCount(0);
  await expect(row(w.title)).toBeVisible();
  await open(page, `/maintenance/calendar?view=week&day=${day(0)}`);
  await expect(page.locator(".cal-entry", { hasText: w.title }).getByText("Required by law")).toBeVisible();
  await expectHealthy(page, problems);
});
