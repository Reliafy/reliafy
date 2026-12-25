// Closing a job: checklist lines that ask for more than a tick, when the asset was stopped, why something
// failed, and what the close form opens on; then the same stop on its failure report and in the Explorer's Downtime.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const typed = (iso) => iso.split("-").reverse().join("/");
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const shot = async (page, name, opts = {}) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, ...opts }); };
const read = async (request, path) => (await request.get(`${M}${path}`)).json();
const LINES = ["Isolate power", "Guard fitted", "Vibration at the drive end", "Belt"];

async function pump(request) {
  const tag = `${Date.now() % 1000000}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const set = await post("/positions", { name: `Pump set ${tag}` });
  const p = await post("/positions", { name: `Feed pump ${tag}`, parent_id: set.id });
  await post(`/positions/${p.id}/fit`, { new_item: { name: `Pump 17-${tag}` }, on: day(-300) });
  const point = await post(`/positions/${p.id}/points`, { name: `Vibration ${tag}`, kind: "condition", unit: "mm/s" });
  const clear = async () => {
    await post(`/positions/${p.id}/remove`, { reason: "other" });
    await post(`/positions/${set.id}/retire`, { cascade: true, reason: "smoke test" });
  };
  return { tag, set, position: p, point, post, clear };
}
const asked = (point) => [LINES[0], { text: LINES[1], kind: "pass_fail" },
  { text: LINES[2], kind: "number", highest: 4.5, point_id: point.id }, { text: LINES[3], kind: "choice", choices: ["Good", "Worn"] }];

for (const width of [1280, 400]) {
  test(`a task's checklist asks for a pass or fail, a number and a choice, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, point, clear } = await pump(request);
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/asset-register/positions/${position.id}`);
    await page.getByRole("button", { name: "Add task" }).first().click();
    const form = page.getByRole("dialog", { name: /Add a task to/ });
    await form.getByLabel("Task", { exact: true }).fill(`Monthly check ${tag}`);
    await form.getByLabel("How many").fill("1");
    await form.getByLabel(/Checklist, one step per line/).fill(LINES.join("\n"));
    await form.getByRole("button", { name: "Ask for more than a tick" }).click();
    const line = (words) => form.getByRole("group", { name: words, exact: true });
    await choose(line(LINES[1]).getByLabel(LINES[1], { exact: true }), "pass_fail");
    await choose(line(LINES[2]).getByLabel(LINES[2], { exact: true }), "number");
    await line(LINES[2]).getByLabel("Highest").fill("4.5");
    await choose(line(LINES[2]).getByLabel("Also a reading of"), { label: new RegExp(`Vibration ${tag}`) });
    await choose(line(LINES[3]).getByLabel(LINES[3], { exact: true }), "choice");
    await expect(form.getByText("Give at least two choices, one per line.").first()).toBeVisible();
    await line(LINES[3]).getByLabel(/The choices/).fill("Good\nWorn");
    await line(LINES[2]).scrollIntoViewIfNeeded();
    await shot(page, `task-form-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("button", { name: "Add task" }).click();
    await expect(form).toHaveCount(0);
    const task = (await read(request, `/positions/${position.id}`)).tasks[0];
    expect(task.checklist).toEqual(LINES);
    expect(task.checklist_answers).toEqual([
      { text: LINES[1], kind: "pass_fail" }, { text: LINES[2], kind: "number", point_id: point.id, unit: "mm/s", highest: 4.5 },
      { text: LINES[3], kind: "choice", choices: ["Good", "Worn"] }]);
    // The Explorer's task panel has the same checklist, and changes it.
    await open(page, `/asset-register/explorer?arrange=positions&root=${position.id}&sel=${position.id}&tab=maintenance&mtask=${task.id}`);
    const panel = page.getByRole("form", { name: `Task: ${task.name}` });
    await expect(panel.getByRole("button", { name: /^Checklist/ })).toContainText("4 steps, 3 ask for more than a tick");
    await panel.getByRole("button", { name: /^Checklist/ }).click();
    await choose(panel.getByRole("group", { name: LINES[3], exact: true }).getByLabel(LINES[3], { exact: true }), "tick");
    await panel.getByRole("button", { name: "Save", exact: true }).click();
    await expect.poll(async () => (await read(request, `/tasks/${task.id}/lsa`)).task.checklist_answers.length).toBe(2);
    await expectHealthy(page, problems, { label: `a task's checklist at ${width} px`, root: ".tx" });
    await clear();
  });

  test(`a job's checklist is answered, a fail raises one repair job, and the close says what's blank, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, point, post, clear } = await pump(request);
    const task = await post(`/positions/${position.id}/tasks`, { name: `Monthly check ${tag}`, interval: 1, unit: "months", checklist: asked(point) });
    const wo = await post("/work-orders", { position_id: position.id, title: `Monthly check ${tag}`, type: "preventive", task_id: task.id });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    // A check doesn't open on a replacement, and its measurement is asked for once.
    await expect(page.getByLabel("What was done")).toHaveAttribute("data-value", "other");
    await expect(page.getByRole("region", { name: "Readings and settings" }).getByLabel(new RegExp(`Vibration ${tag}`))).toHaveCount(0);
    await expect(page.getByText(`No answer yet on the checklist: ${LINES.slice(1).join("; ")}. You can still close it.`)).toBeVisible();
    await page.getByRole("checkbox", { name: LINES[0] }).click();
    await expect(page.getByRole("checkbox", { name: LINES[0] })).toBeChecked();
    const guard = page.getByRole("group", { name: LINES[1], exact: true });
    await guard.getByRole("radio", { name: "Fail" }).click();
    await expect(guard.getByText("Failed.")).toBeVisible();
    await guard.getByLabel(`${LINES[1]}: what was wrong`).fill("Two bolts missing");
    await guard.getByLabel(`${LINES[1]}: what was wrong`).blur();
    await guard.getByRole("button", { name: "Raise a repair job" }).click();
    await expect(guard.getByText(/^Repair job: #\d+/)).toBeVisible();
    await expect(guard.getByRole("button", { name: "Raise a repair job" })).toHaveCount(0);
    const vibration = page.getByRole("group", { name: LINES[2], exact: true });
    await vibration.getByRole("spinbutton").fill("7.2");
    await vibration.getByRole("spinbutton").press("Enter");
    await expect(vibration.getByText("7.2 mm/s is outside its limits: it should be at most 4.5 mm/s.")).toBeVisible();
    await expect(page.getByText(`No answer yet on the checklist: ${LINES[3]}. You can still close it.`)).toBeVisible();
    await guard.scrollIntoViewIfNeeded();
    await shot(page, `job-checklist-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.getByRole("button", { name: "Close work order" }).click();
    await expect(page.getByRole("heading", { name: "What was done" })).toBeVisible();
    await expect(page.getByRole("group", { name: LINES[1], exact: true }).getByText("Two bolts missing")).toBeVisible();
    const closed = await read(request, `/work-orders/${wo.id}`);
    expect(closed.actions.map((a) => a.kind)).toEqual(["other"]);
    expect(closed.checklist.map((c) => c.answer?.value ?? c.done)).toEqual([true, "fail", 7.2, false]);
    expect((await read(request, `/positions/${position.id}`)).fitted.item.name).toBe(`Pump 17-${tag}`);
    expect((await read(request, `/points/${point.id}`)).readings.map((r) => r.value)).toEqual([7.2]);
    const repair = await read(request, `/work-orders/${closed.checklist[1].work_order.id}`);
    expect(repair.notes).toContain("Two bolts missing");
    await shot(page, `job-closed-${width}`, { fullPage: true });
    await expectHealthy(page, problems, { label: `a job's answers at ${width} px` });
    await clear();
  });

  test(`a repair says when it was stopped and why it failed; its report and the Explorer show the same stop, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, set, position, post, clear } = await pump(request);
    const report = await post("/failure-reports", { position_id: position.id, title: `Seal leaking ${tag}`, occurred_on: day(-2) });
    const wo = await post(`/work-orders`, { position_id: position.id, title: `Fix the seal ${tag}`, type: "corrective" });
    await post(`/failure-reports/${report.id}/actions`, { what: "Fix the seal", work_order_id: wo.id });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    const section = page.getByRole("region", { name: "Asset stopped" });
    await section.getByRole("button", { name: "Add a stop" }).click();
    const form = page.getByRole("dialog", { name: "When was it stopped?" });
    await expect(form.getByText("Give the day and time it stopped.")).toBeVisible();
    await expect(form.getByRole("radio", { name: "Not planned" })).toHaveAttribute("aria-checked", "true");
    await form.getByLabel("Stopped: day").fill(typed(day(-2)));
    await form.getByLabel("Stopped: time").fill("13:20");
    await form.getByLabel("Ran again: day").fill(typed(day(-2)));
    await form.getByLabel("Ran again: time").fill("18:00");
    await form.getByLabel("Ran again: time").blur();
    await shot(page, `stop-form-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("button", { name: "Add stop" }).click();
    await expect(form).toHaveCount(0);
    await expect(section.getByText("4.67 h, not planned")).toBeVisible();
    // Just the hours, of the set it's in.
    await section.getByRole("button", { name: "Add a stop" }).click();
    await choose(form.getByLabel("What stopped"), set.id);
    await form.getByRole("radio", { name: "Just the hours" }).click();
    await form.getByRole("spinbutton", { name: "Hours stopped" }).fill("3");
    await form.getByRole("radio", { name: "Planned", exact: true }).click();
    await form.getByRole("button", { name: "Add stop" }).click();
    await expect(section.getByText(`${set.name} · 3 h, planned`)).toBeVisible();
    await choose(page.getByLabel("What was done"), "repair");
    await choose(page.getByLabel("Cause", { exact: true }), "installation");
    await page.getByLabel("What was done").scrollIntoViewIfNeeded();
    await shot(page, `job-close-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.getByRole("button", { name: "Close work order" }).click();
    await expect(page.getByText("cause: installation")).toBeVisible();
    await expect(section.getByRole("button", { name: "Add a stop" })).toBeVisible(); // it can still be put right

    // Its failure report shows the same two, and says where they came from.
    const explorer = (sel, more) => `/asset-register/explorer?arrange=positions&root=${set.id}&sel=${sel}&tab=reports${more}`;
    await open(page, explorer(position.id, `&report=${report.id}`));
    const detail = page.locator(".fr-detail");
    await detail.getByRole("button", { name: /^Asset stopped/ }).click();
    await expect(detail.locator(".stop-list li")).toHaveCount(2);
    await expect(detail.locator(".stop-list").getByRole("link", { name: `#${wo.number} Fix the seal ${tag}` }).first()).toBeVisible();
    await detail.getByRole("button", { name: "Add a stop" }).scrollIntoViewIfNeeded();
    await shot(page, `report-stops-${width}`);
    // Still stopped, then running again.
    await detail.getByRole("button", { name: "Add a stop" }).click();
    await form.getByLabel("Stopped: day").fill(typed(day(-1)));
    await form.getByLabel("Stopped: time").fill("06:00");
    await form.getByLabel("Stopped: time").blur();
    await form.getByRole("button", { name: "Add stop" }).click();
    await detail.getByRole("button", { name: "It ran again…" }).click();
    const edit = page.getByRole("dialog", { name: "Edit the stop" });
    await edit.getByLabel("Ran again: day").fill(typed(day(-1)));
    await edit.getByLabel("Ran again: time").fill("08:00");
    await edit.getByLabel("Ran again: time").blur();
    await edit.getByRole("button", { name: "Save" }).click();
    await expect(edit).toHaveCount(0);
    await expect(detail.locator(".stop-list li")).toHaveCount(3);
    await expect(detail.getByRole("button", { name: "It ran again…" })).toHaveCount(0);

    // The pump's downtime over the last year, and on the set's row the pump's beside its own.
    await open(page, explorer(position.id, "&fview=downtime"));
    const downtime = page.locator(".fr-panel");
    await expect(downtime.locator(".stats")).toContainText("6.67 h");
    await shot(page, `downtime-${width}`);
    await open(page, explorer(set.id, "&fview=downtime"));
    // On a phone the tree of what's selected comes first, and a row opens its panel.
    if (width === 400) await page.getByRole("treeitem", { name: new RegExp(`^${set.name}`) }).locator(".tp-nm").click();
    await expect(downtime.locator(".stats")).toContainText("3 h");
    await expect(downtime.getByRole("row", { name: new RegExp(`Feed pump ${tag}`) })).toContainText("6.67 h");
    await shot(page, `downtime-set-${width}`);
    // Taken off, after asking.
    await downtime.getByRole("button", { name: /^Actions for/ }).click();
    await page.getByRole("menuitem", { name: "Remove…" }).click();
    await page.getByRole("button", { name: "Remove stop" }).click();
    await expect(downtime.getByText(/^No stops recorded on/)).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { label: `stops at ${width} px`, root: width === 400 ? ".tx-detail" : ".tx" });
    await clear();
  });

  test(`a visit's line has its answers and a problem's cause, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, point, post, clear } = await pump(request);
    const task = await post(`/positions/${position.id}/tasks`, { name: `Look over ${tag}`, interval: 1, unit: "months", outcome: "on_condition", checklist: asked(point) });
    const pkg = await post("/packages", { name: `Round ${tag}`, position_id: position.id, every: 1, unit: "months", anchor: day(1), tasks: [task.id] });
    const raised = await post(`/work-orders/generate`, { package_id: pkg.id });
    const wo = raised.work_orders[0];
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    await page.getByRole("group", { name: LINES[3], exact: true }).getByRole("radio", { name: "Worn" }).click();
    await page.getByRole("group", { name: LINES[1], exact: true }).getByRole("radio", { name: "Pass" }).click();
    await page.getByRole("radio", { name: "Done with a problem" }).click();
    await page.getByRole("radio", { name: "Degraded" }).click();
    await choose(page.getByLabel("Cause", { exact: true }), "wear");
    await page.getByLabel("What was wrong?").fill("Glazed");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Degraded: Glazed. Cause: wear")).toBeVisible();
    await shot(page, `visit-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await page.getByRole("button", { name: "Close work order" }).click();
    await expect(page.getByRole("heading", { name: "What was done" })).toBeVisible();
    const closed = await read(request, `/work-orders/${wo.id}`);
    expect(closed.actions.map((a) => [a.kind, a.finding, a.cause])).toEqual([["inspect", "degraded", "wear"]]);
    await expectHealthy(page, problems, { label: `a visit's answers at ${width} px` });
    await postOk(request, `${M}/packages/${pkg.id}/retire`, {});
    await clear();
  });
}

test("a report whose check says too early to say is closed with a reason", async ({ page, request, problems }) => {
  const { tag, set, position, post, clear } = await pump(request);
  const report = await post("/failure-reports", { position_id: position.id, title: `Trips on start ${tag}`, occurred_on: day(-3) });
  await post(`/failure-reports/${report.id}/status`, { status: "verifying" });
  const checked = await request.put(`${M}/failure-reports/${report.id}/verification`, { data: { result: "unclear" } });
  expect(checked.ok(), await checked.text()).toBeTruthy();
  for (const width of [1280, 400]) {
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/asset-register/explorer?arrange=positions&root=${set.id}&sel=${position.id}&tab=reports&report=${report.id}`);
    const detail = page.locator(".fr-detail");
    await expect(detail.getByRole("button", { name: "Close without a check" })).toBeVisible(); // open already: it's at Verifying
    await detail.getByRole("button", { name: "Close without a check" }).scrollIntoViewIfNeeded();
    await shot(page, `report-ends-${width}`);
    const [button, card] = await Promise.all([detail.getByRole("button", { name: "Give it back to someone…" }), detail].map((x) => x.boundingBox()));
    expect(button.x).toBeGreaterThan(card.x);
    // The reason and the buttons, then who did what: not at the foot of a long table.
    const table = await detail.locator(".fr-who").boundingBox();
    expect(table.y).toBeGreaterThan(button.y);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
  }
  const detail = page.locator(".fr-detail");
  await expect(detail.getByRole("button", { name: "Close without a check" })).toBeDisabled();
  await detail.getByRole("textbox", { name: /without a check/ }).fill("The pump is being replaced next week");
  await detail.getByRole("button", { name: "Close without a check" }).click();
  await expect(detail.locator(".fr-signoff")).toContainText("The pump is being replaced next week");
  await expectHealthy(page, problems, { label: "closing a report without a check", root: ".tx-detail" });
  await clear();
});
