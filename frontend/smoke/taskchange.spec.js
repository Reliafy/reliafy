// A task's timing changed (components/TaskChange.jsx): when its work package no longer suits it, or an open
// work order is left with a line for it, one question says so before anything is saved, with the fix. In RCM,
// oil moved from 500 to 1,000 hours in a 500 hour service is done on every 2nd visit and comes off the work
// order that hasn't started; a decision to run to failure leaves the line on one that has started, and says why.
// A failure report's action proposes a change to the plan, makes it, and says what came of it
// (components/ReportPlanChanges.jsx). At 400 px nothing scrolls the page sideways. Each test makes its own
// small compressor through the API.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { setEvery } from "./howoften.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const daysAgo = (n) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);

// A compressor at 1,950 hours: its oil (an RCM decision) and its filter are changed at every 500 hour service,
// whose next visit has its work order.
async function compressor(request, tag, parent_id = null) {
  const post = (path, data) => postOk(request, path, data);
  const pos = await post(`${M}/positions`, { name: `Air compressor ${tag}`, parent_id });
  const meter = await post(`${M}/positions/${pos.id}/points`, { name: "Run hours", kind: "counter", unit: "hours" });
  await post(`${M}/points/${meter.id}/readings`, { value: 0, on: daysAgo(200) });
  await post(`${M}/points/${meter.id}/readings`, { value: 1950, on: daysAgo(5) });
  const fn = await post(`${M}/positions/${pos.id}/functions`, { text: `Supply air ${tag}` });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `No air ${tag}` });
  const mode = await post(`${M}/positions/${pos.id}/failure-modes`, { text: `Bearings wear ${tag}`, functional_failure_id: ff.id });
  const res = await request.put(`${M}/failure-modes/${mode.id}/decision`, {
    data: { consequence: "operational", hidden: false, decision: { outcome: "fixed_interval", task: `Change the oil ${tag}`, interval: 500, interval_unit: "hours" } },
  });
  expect(res.ok()).toBeTruthy();
  const oil = (await res.json()).decision.task_id;
  expect((await request.patch(`${M}/tasks/${oil}`, { data: { cost: 180 } })).ok()).toBeTruthy();
  const air = await post(`${M}/positions/${pos.id}/tasks`, { name: `Change the air filter ${tag}`, interval: 500, unit: "hours" });
  expect((await request.patch(`${M}/tasks/${air.id}`, { data: { cost: 60 } })).ok()).toBeTruthy();
  const pkg = await post(`${M}/packages`, { name: `500 hour service ${tag}`, position_id: pos.id, every: 500, unit: "hours", anchor_reading: 0, tasks: [oil, air.id] });
  const wo = (await post(`${M}/packages/${pkg.id}/raise`, {})).work_order;
  return { pos, mode, oil, air, pkg, wo };
}

const read = async (request, path) => (await request.get(`${M}${path}`)).json();
const interval = (page) => page.getByRole("complementary", { name: "Details" }).getByRole("region", { name: "Interval", exact: true });

test("RCM: oil moved to 1,000 h in a 500 h service is asked about once, goes on every 2nd visit and comes off the work order", async ({ page, request, problems }) => {
  const tag = `o${Date.now()}`;
  const p = await compressor(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=T:${p.mode.id}:${p.oil}&tab=rcm`);
  await page.getByRole("treegrid", { name: /and their RCM/ }).getByRole("row", { name: new RegExp(`^Task: Change the oil ${tag}`) }).locator(".tp-nm").dblclick();
  const iv = interval(page);
  await expect(iv).toContainText("Every 500 hours");
  await shot(page, "rcm-interval-row-1280");
  await iv.getByRole("button", { name: `Change how often to do “Change the oil ${tag}”` }).click();
  await iv.getByRole("spinbutton", { name: "How many" }).fill("1000");
  await shot(page, "rcm-interval-form-1280");
  await iv.getByRole("button", { name: "Save", exact: true }).click();

  const ask = page.getByRole("dialog", { name: `Change how often “Change the oil ${tag}” is done?` });
  await expect(ask).toContainText(`It's wanted every 1,000 hours, but “500 hour service ${tag}” visits it every 500 hours`);
  await expect(ask).not.toContainText("done for"); // the mode it's changed from is its only one
  await expect(ask.getByRole("radio", { name: /Leave it as it is.*every 500 hours/ })).toBeVisible();
  await expect(ask.getByRole("radio", { name: /Do it on every 2nd visit/ })).toBeChecked();
  await expect(ask.getByRole("checkbox", { name: `Take the task off work order #${p.wo.number}` })).toBeVisible();
  await expect(ask).not.toContainText("Working out the figures");
  await shot(page, "task-change-rcm-1280");
  // Closed: nothing was saved, the form is as typed.
  await ask.getByRole("button", { name: "Cancel" }).click();
  await expect(iv.getByRole("spinbutton", { name: "How many" })).toHaveValue("1000");
  expect((await read(request, `/positions/${p.pos.id}`)).tasks.find((t) => t.id === p.oil).interval).toBe(500);
  await iv.getByRole("button", { name: "Save", exact: true }).click();
  await ask.getByRole("checkbox", { name: `Take the task off work order #${p.wo.number}` }).check();
  await ask.getByRole("button", { name: "Save the change" }).click();
  await expect(ask).toHaveCount(0);
  await expect(iv).toContainText("Every 1,000 hours");
  expect(JSON.stringify(await read(request, `/packages/${p.pkg.id}`))).toMatch(/"every_nth":\s*2/);
  // The work order keeps the filter, and says the oil came off.
  await open(page, `/maintenance/work-orders/${p.wo.id}`);
  await expect(page.locator("main")).toContainText(`Change the oil ${tag}`);
  await expect(page.locator("main")).toContainText(/taken off/i);
  await shot(page, "work-order-line-off-1280");
  await expectHealthy(page, problems, { label: "task change in RCM" });
});

test("RCM: run to failure stops the task, and a work order that has started keeps its line and says why", async ({ page, request, problems }) => {
  const tag = `f${Date.now()}`;
  const p = await compressor(request, tag);
  await postOk(request, `${M}/work-orders/${p.wo.id}/status`, { status: "in_progress" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pos.id}&tab=rcm`);
  await page.getByRole("treegrid", { name: /and their RCM/ }).getByRole("row", { name: new RegExp(`^Failure mode: Bearings wear ${tag}`) }).locator(".tp-nm").dblclick();
  const details = page.getByRole("complementary", { name: "Details" });
  await details.getByRole("radiogroup", { name: "Which task is worth doing?" }).getByRole("radio", { name: /No task is worth doing/ }).click();
  await details.getByRole("radiogroup", { name: "What's done instead" }).getByRole("radio", { name: "Run to failure" }).click();
  await details.getByRole("radiogroup", { name: "Why run to failure?" }).getByRole("radio", { name: "Failures are random" }).click();
  const ask = page.getByRole("dialog", { name: new RegExp(`Change the oil ${tag}|decision`) });
  await expect(ask).toContainText(`work order #${p.wo.number}`, { ignoreCase: true });
  await expect(ask.getByRole("checkbox")).toHaveCount(0);
  await shot(page, "task-change-run-to-failure-1280");
  await ask.getByRole("button", { name: "Change the decision" }).click();
  await expect(ask).toHaveCount(0);
  await expect(details.locator(".pnl-status")).toContainText("Run to failure");
  const wo = await read(request, `/work-orders/${p.wo.id}`);
  expect(JSON.stringify(wo)).toContain(`Change the oil ${tag}`);
  await expectHealthy(page, problems, { label: "run to failure" });
});

test("A failure report proposes a change to the plan, makes it, and says what came of it; 400 px too", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const house = await postOk(request, `${M}/positions`, { name: `Compressor house ${tag}` }); // a phone opens an asset's own row on its tree
  const p = await compressor(request, tag, house.id);
  const report = await postOk(request, `${M}/failure-reports`, { position_id: p.pos.id, title: `Bearing noise at start ${tag}`, failure_mode_id: p.mode.id });
  await page.setViewportSize({ width: 1280, height: 900 });
  const address = `/asset-register/explorer?arrange=positions&tab=reports&sel=${p.pos.id}&report=${report.id}`;
  await open(page, address);
  const detail = page.locator(".fr-detail");
  const plan = detail.getByRole("region", { name: "Changes to the plan" });
  const showPlan = async () => { // the card opens by itself once the report has an action
    const card = detail.getByRole("button", { name: "Corrective actions", exact: true });
    await expect(card).toBeVisible();
    if ((await card.getAttribute("aria-expanded")) === "false") await card.click();
  };
  await showPlan();
  await plan.getByRole("button", { name: "Propose a change…" }).click();
  const ask = page.getByRole("dialog", { name: "Propose a change to the plan" });
  await expect(ask.getByRole("radio", { name: /How often a task is done/ })).toBeChecked();
  await choose(ask.getByRole("combobox", { name: "Task" }), p.oil);
  await setEvery(ask, 250, "hours");
  await ask.getByRole("textbox", { name: /Owner/ }).fill("Priya");
  await shot(page, "report-propose-1280");
  await ask.getByRole("button", { name: "Propose it" }).click();
  await expect(ask).toHaveCount(0);
  await expect(plan).toContainText("Proposed");
  await expect(plan).toContainText("Every 250 hours");
  expect((await read(request, `/positions/${p.pos.id}`)).tasks.find((t) => t.id === p.oil).interval).toBe(500); // nothing yet
  await plan.scrollIntoViewIfNeeded();
  await shot(page, "report-proposed-1280");

  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, address);
  await showPlan();
  await expect.poll(() => sideways(page)).toBe(0);
  await plan.scrollIntoViewIfNeeded();
  await shot(page, "report-proposed-400");
  await plan.getByRole("button", { name: /^Make the change/ }).click();
  const make = page.getByRole("dialog", { name: "Make this change to the plan?" });
  await expect(make).toContainText("visits it only every 500 hours");
  // Nothing in its package gives every 250 hours: out of it is picked, and leaving it says it doesn't.
  await expect(make.getByRole("radio", { name: /Take it out of the package.*every 250 hours, next due/ })).toBeChecked();
  await expect(make.getByRole("radio", { name: /Leave it as it is.*every 500 hours: less often than every 250 hours/ })).toBeVisible();
  await expect.poll(() => sideways(page)).toBe(0);
  await shot(page, "report-make-400");
  await make.getByRole("button", { name: "Make the change" }).click();
  await expect(make).toHaveCount(0);
  await expect(plan).toContainText("Made");
  await expect(plan).toContainText("Changed to");
  await plan.scrollIntoViewIfNeeded();
  await shot(page, "report-made-400");
  expect((await read(request, `/positions/${p.pos.id}`)).tasks.find((t) => t.id === p.oil).interval).toBe(250);
  expect(JSON.stringify((await read(request, `/packages/${p.pkg.id}`)).tasks)).not.toContain(p.oil);
  await expectHealthy(page, problems, { label: "a report's change to the plan, at 400 px", root: ".tx-detail" });
});

for (const width of [1280, 400]) {
  test(`a line off a visit it's still due on says the visit is skipped, and asks about the law, at ${width} px`, async ({ page, request, problems }) => {
    const tag = `l${width}x${Date.now()}`;
    const post = (path, data) => postOk(request, `${M}${path}`, data);
    const pos = await post("/positions", { name: `Pressure vessel ${tag}` });
    const valve = await post(`/positions/${pos.id}/tasks`, { name: `Test the relief valve ${tag}`, interval: 1, unit: "months", source: "statutory" });
    const gauge = await post(`/positions/${pos.id}/tasks`, { name: `Read the gauge ${tag}`, interval: 1, unit: "months" });
    const pkg = await post("/packages", { name: `Monthly round ${tag}`, position_id: pos.id, every: 1, unit: "months", anchor: daysAgo(-5), tasks: [valve.id, gauge.id] });
    const { work_order: job } = await post(`/packages/${pkg.id}/raise`, {});
    await page.setViewportSize({ width, height: 860 });
    await open(page, `/asset-register/explorer?root=${pos.id}&sel=${pos.id}&tab=maintenance&mtask=${valve.id}`);
    const form = page.getByRole("form", { name: /^Task: / });
    await form.getByRole("spinbutton").first().fill("2");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    const ask = page.getByRole("dialog", { name: `Change how often “Test the relief valve ${tag}” is done?` });
    await ask.getByRole("radio", { name: /Leave it as it is/ }).check();
    // What's picked is worked out again, and with it which lines are ticked to begin with: read them once it's settled.
    await expect(ask.getByText("Working out the figures…")).toHaveCount(0);
    const line = ask.getByRole("checkbox", { name: `Take the task off work order #${job.number}` });
    if (!(await line.isChecked())) await line.check();
    await expect(ask).toContainText(/Its visit on .+ is then skipped\./);
    await expect(ask).toContainText("A law, a regulation or a standard requires this");
    const save = ask.getByRole("button", { name: "Save the change" });
    await expect(save).toBeDisabled();
    await expect(ask).toContainText("Tick that it may be skipped first.");
    await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `task-change-law-${width}`);
    // Left on the job, nothing is skipped and nothing is asked.
    await line.uncheck();
    await expect(ask).not.toContainText("A law, a regulation");
    await expect(save).toBeEnabled();
    await line.check();
    await ask.getByRole("checkbox", { name: "I've checked that it may be skipped" }).check();
    await save.click();
    await expect(ask).toHaveCount(0);
    expect(JSON.stringify((await read(request, `/work-orders/${job.id}`)).taken_off)).toContain(`Test the relief valve ${tag}`);
    expect((await read(request, `/tasks/${valve.id}/lsa`)).task.interval).toBe(2);
    await expectHealthy(page, problems, { label: `a skip a law asks about, at ${width} px` });
  });
}
