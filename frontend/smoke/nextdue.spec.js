// Next due on the Explorer's Maintenance tab (Derryn, 23 Nov 2026: "Next due" is a column, blank when
// we don't know). A task by running hours, last done at a reading, on a position with a duty: the
// reading it falls due at and a date from the duty, saying so. A weekly task with no record of when
// it was last done: a dash saying why, never a date counted from today. The task's details say the
// same. Nothing from another asset.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };

function daysAgo(n) {
  const d = new Date(Date.now() - n * 86_400_000);
  return d.toISOString().slice(0, 10);
}

test("next due: hours and a date from the duty, a dash with why when it isn't known", async ({ page, request, problems }) => {
  const tag = `nd${Date.now()}`;
  const post = async (path, data, method = "post") => {
    const res = await request[method](path, { data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const pump = await post(`${M}/positions`, { name: `Due pump ${tag}` });
  const other = await post(`${M}/positions`, { name: `Other site ${tag}` });
  await post(`${M}/positions/${pump.id}/operating-plan`, { plan: { background: { kind: "shifts", shifts: [
    { days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], start: "06:00", stop: "22:00" }] } } }, "put");
  const meter = await post(`${M}/positions/${pump.id}/points`, { name: "Hour meter", kind: "counter", unit: "hours" });
  await post(`${M}/points/${meter.id}/readings`, { value: 12000, on: daysAgo(120) });
  await post(`${M}/points/${meter.id}/readings`, { value: 12340, on: daysAgo(2) });
  const service = await post(`${M}/positions/${pump.id}/tasks`, { name: `Service ${tag}`, interval: 2000, unit: "hours", last_done: daysAgo(120) });
  const inspect = await post(`${M}/positions/${pump.id}/tasks`, { name: `Inspect ${tag}`, interval: 1, unit: "weeks" });
  await post(`${M}/positions/${other.id}/tasks`, { name: `Elsewhere ${tag}`, interval: 1, unit: "months" });

  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=maintenance`);
  const svc = page.locator(`[id="tp-MT:${service.id}"] .mt-c-due span`);
  await expect(svc).toHaveText(/^\d{1,2} \w{3} \d{4}$/);
  await expect(svc).toHaveAttribute("title", /Due at 14,000 h\. Hours from the operating plan/);
  const ins = page.locator(`[id="tp-MT:${inspect.id}"] .mt-c-due span`);
  await expect(ins).toHaveText("—");
  // Why, and the date Orders and the RCM count it to.
  await expect(ins).toHaveAttribute("title", /^No record of when this was last done\. Counted from the day it was added: \d{1,2} \w{3} \d{4}$/);
  // The pump's own row: the soonest beneath it (the service).
  await expect(page.locator(`[id="tp-${pump.id}"] .mt-c-due`)).toHaveText(await svc.textContent());
  await expect(page.getByText(`Elsewhere ${tag}`)).toHaveCount(0);
  // The details say the same.
  await page.locator(`[id="tp-MT:${inspect.id}"] .tp-nm`).click();
  await expect(page.locator(".mt-due-line")).toContainText(/Next due: \d{1,2} \w{3} \d{4}, counted from the day it was added \(no record of when this was last done\)\./);
  await expectHealthy(page, problems, { label: "next due" });
});

test("a task counted in hours where nothing counts them: an hours counter is offered on the RCM tab and in the task's form, and dates it", async ({ page, request, problems }) => {
  const tag = `nc${Date.now()}`;
  const post = (path, data) => postOk(request, path, data);
  const pump = await post(`${M}/positions`, { name: `Dosing pump ${tag}` });
  const fn = await post(`${M}/positions/${pump.id}/functions`, { text: `Dose ${tag}` });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `Doses none ${tag}` });
  const fm = await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Diaphragm ruptures ${tag}`, functional_failure_id: ff.id });
  const res = await request.put(`${M}/failure-modes/${fm.id}/decision`, {
    data: { hidden: false, consequence: "operational", decision: { outcome: "fixed_interval", task: `Replace diaphragm ${tag}`, interval: 2860, interval_unit: "hours" } } });
  expect(res.ok(), await res.text()).toBeTruthy();
  const own = (await res.json()).decision.task_id;
  await page.setViewportSize({ width: 1440, height: 900 });

  // The RCM tab's task details: no counter, so no date; added there, it has one.
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=rcm&fm=${encodeURIComponent(`T:${fm.id}:${own}`)}`);
  const interval = page.getByRole("complementary", { name: "Details" }).getByRole("region", { name: "Interval", exact: true });
  await expect(interval).toContainText(`No hours counter on Dosing pump ${tag}, so it has no due date`);
  // A second limit in months still brings it up, so it isn't called undated.
  expect((await request.patch(`${M}/tasks/${own}`, { data: { also_interval: 6, also_unit: "months" } })).ok()).toBeTruthy();
  await page.reload();
  await expect(interval).toContainText(`No hours counter on Dosing pump ${tag}, so its hours aren't counted and it comes due by date only.`);
  await interval.getByRole("button", { name: "Add an hours counter…" }).click();
  const form = page.getByRole("form", { name: `Add a counter at Dosing pump ${tag}` });
  await form.getByLabel("First reading").fill("1,200");
  await form.getByRole("button", { name: "Add counter" }).click();
  await expect(form).toHaveCount(0);
  await expect(interval).not.toContainText("No hours counter");
  await expect(interval).toContainText(/\d{1,2} \w{3} \d{4}/);

  // The Maintenance tab's form, on a pump of its own: the same offer, and what's typed in the form stays.
  const lone = await post(`${M}/positions`, { name: `Lone pump ${tag}` });
  const grease = await post(`${M}/positions/${lone.id}/tasks`, { name: `Grease ${tag}`, interval: 500, unit: "hours" });
  await open(page, `/asset-register/explorer?arrange=positions&root=${lone.id}&sel=${lone.id}&tab=maintenance&mtask=${grease.id}`);
  const name = page.getByRole("textbox", { name: "What's done" });
  await expect(name).toHaveValue(`Grease ${tag}`);
  await name.fill(`Grease the head ${tag}`);
  await page.getByRole("button", { name: "Add an hours counter…" }).click();
  const group = page.getByRole("group", { name: `Add a counter at Lone pump ${tag}` });
  await group.getByLabel("First reading").fill("100");
  await group.getByLabel("First reading").press("Enter"); // adds the counter, not the task's form
  await expect(group).toHaveCount(0);
  await expect(page.locator(".mt-due-line")).toContainText(/Next due: \d{1,2} \w{3} \d{4}/);
  await expect(name).toHaveValue(`Grease the head ${tag}`); // what was typed is still there
  expect((await (await request.get(`${M}/tasks/${grease.id}/lsa`)).json()).task.name).toBe(`Grease ${tag}`);
  await expectHealthy(page, problems, { label: "an hours counter offered" });
});

test("while an interval in hours is being set where nothing counts them, the counter is offered: in the calculator's answer and in the task's form", async ({ page, request, problems }) => {
  const tag = `ni${Date.now()}`;
  const post = (path, data) => postOk(request, path, data);
  const model = await post("/api/models/from-params", { name: `Diaphragm life ${tag}`, distribution: "weibull", params: [4000, 3], unit: "hours" });
  const pump = await post(`${M}/positions`, { name: `Dosing pump ${tag}` });
  const fm = await post(`${M}/positions/${pump.id}/failure-modes`, { text: `Diaphragm ruptures ${tag}` });
  expect((await request.put(`${M}/failure-modes/${fm.id}/decision`, { data: { consequence: "operational",
    decision: { outcome: "fixed_interval", task: `Replace diaphragm ${tag}`, interval: 6, interval_unit: "months" } } })).ok()).toBeTruthy();
  const task = (await (await request.get(`${M}/positions/${pump.id}`)).json()).tasks[0];
  const said = `No hours counter on Dosing pump ${tag}, so this would have no due date.`;
  await page.setViewportSize({ width: 1440, height: 900 });
  // The task's form: months need no counter; hours do, said before Save.
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=maintenance&mtask=${task.id}`);
  const check = page.getByTestId("counter-check");
  await expect(page.getByRole("textbox", { name: "What's done" })).toBeVisible();
  await expect(check).toHaveCount(0);
  const unit = page.getByRole("form", { name: /^Task:/ }).getByRole("combobox", { name: "Unit" }).first();
  await unit.click();
  await page.getByRole("option", { name: "operating hours" }).click();
  await expect(check).toContainText(said);
  await shot(page, "counter-while-set-form-1440");
  // With a second limit in months it still comes due, and says so: typed here, and once it's saved.
  const byDate = `No hours counter on Dosing pump ${tag}, so its hours wouldn't be counted and this would come due by date only.`;
  await page.getByRole("button", { name: /^More scheduling options/ }).click();
  await page.getByLabel("Second limit", { exact: true }).fill("6");
  await expect(check).toContainText(byDate);
  expect((await request.patch(`${M}/tasks/${task.id}`, { data: { also_interval: 2, also_unit: "years" } })).ok()).toBeTruthy();
  // The calculator's answer on the RCM tab: added there, the line is gone and the interval still to use.
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}&tab=rcm&fm=${encodeURIComponent(`T:${fm.id}:${task.id}`)}`);
  await page.getByRole("button", { name: /^Calculate: how often/ }).click();
  await page.getByRole("combobox", { name: "The part's life" }).click();
  await page.getByRole("option", { name: model.name }).click();
  await page.getByLabel(/^Planned replacement/).fill("350");
  await page.getByLabel(/^Replacement after a failure/).fill("4200");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(check).toContainText(byDate);
  await check.scrollIntoViewIfNeeded();
  await shot(page, "counter-while-set-answer-1440");
  await page.setViewportSize({ width: 400, height: 860 });
  await check.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "counter-while-set-answer-400");
  await page.setViewportSize({ width: 1440, height: 900 });
  await check.getByRole("button", { name: "Add an hours counter…" }).click();
  const group = page.getByRole("group", { name: `Add a counter at Dosing pump ${tag}` });
  await group.getByLabel("First reading").fill("1200");
  await group.getByRole("button", { name: "Add counter" }).click();
  await expect(check).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Use [\d,]+ hours$/ })).toBeVisible();
  await expectHealthy(page, problems, { label: "a counter offered while an interval is set" });
});
