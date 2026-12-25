// "The next one counts from": the day it was done or the plan's dates, on a task, on its work order
// before it's closed, and on a package.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
// Work required by law: its job asks who inspected it and the result before it's closed (legalwork.spec.js).
async function inspected(page) {
  await page.getByLabel("Who inspected or did it").fill("Harbour Inspections");
  await page.getByRole("radio", { name: "Passed", exact: true }).click();
}
const LATER = "Count from the day it was done instead";

async function pump(request, more = {}) {
  const tag = `${Date.now() % 1000000}`;
  const p = await postOk(request, `${M}/positions`, { name: `Plan pump ${tag}` });
  const task = await postOk(request, `${M}/positions/${p.id}/tasks`, {
    name: `Test the valve ${tag}`, interval: 30, unit: "days", last_done: day(-20), source: "statutory", ...more });
  return { tag, position: p, task };
}
const read = async (request, id) => (await (await request.get(`${M}/tasks/${id}/lsa`)).json()).task;
const panel = (position, task) => `/asset-register/explorer?arrange=positions&root=${position.id}&sel=${position.id}&tab=maintenance&mtask=${task.id}`;

for (const width of [1280, 400]) {
  test(`a task counts from the plan's dates, and closing it early says so, at ${width} px`, async ({ page, request, problems }) => {
    const { position, task } = await pump(request);
    await page.setViewportSize({ width, height: 900 });
    await open(page, panel(position, task));
    const form = page.getByRole("form", { name: `Task: ${task.name}` });
    await form.getByText("More scheduling options").click();
    const field = form.getByRole("group", { name: "The next one counts from" });
    await expect(field.getByRole("radio", { name: "The day it was done" })).toHaveAttribute("aria-checked", "true");
    await field.getByRole("radio", { name: "The plan's dates" }).click();
    await expect(field.getByText(/^Done .*: next .*, 32 days after it was done\.$/)).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect.poll(async () => (await read(request, task.id)).counts_from.value).toBe("plan");
    expect((await read(request, task.id)).next_due).toBe(day(10));

    // Its work order, closed today: ten days early, so its next is 40 days on.
    const wo = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: "Test the valve", type: "preventive", task_id: task.id, due: day(10) });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    await expect(page.getByText(/^Next due .*: 40 days after it was done\./)).toBeVisible();
    await page.getByRole("button", { name: LATER }).click();
    await expect(page.getByText(/from now on it counts from the day it was done/)).toBeVisible();
    await page.getByRole("button", { name: "Keep the plan's dates" }).click();
    await page.getByRole("button", { name: LATER }).click();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await choose(page.getByLabel("What was done"), "checked");
    await inspected(page);
    await page.getByRole("button", { name: "Close work order" }).click();
    await expect.poll(async () => (await read(request, task.id)).counts_from.value).toBe("done");
    expect((await read(request, task.id)).next_due).toBe(day(30));
    await expectHealthy(page, problems, { label: `what the next one counts from at ${width} px` });
    await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
  });
}

test("a package has the same choice, and its tasks follow it", async ({ page, request, problems }) => {
  const { tag, position, task } = await pump(request);
  const pkg = await postOk(request, `${M}/packages`, { name: `Plan round ${tag}`, position_id: position.id, every: 30, unit: "days", tasks: [task.id] });
  await open(page, `/maintenance/packages/${pkg.id}`);
  await page.getByRole("button", { name: /^Edit/ }).first().click();
  const field = page.getByRole("group", { name: "The next one counts from" });
  await expect(field.getByRole("radio", { name: "The plan's dates" })).toHaveAttribute("aria-checked", "true");
  await field.getByRole("radio", { name: "The day it was done" }).click();
  await expect(field.getByText(/^Done .*: next /)).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect.poll(async () => (await (await request.get(`${M}/packages/${pkg.id}`)).json()).timing).toBe("from_last_visit");

  await open(page, panel(position, task));
  const form = page.getByRole("form", { name: `Task: ${task.name}` });
  await form.getByText("More scheduling options").click();
  await expect(form.getByText("The day it was done, as set on its package:")).toBeVisible();
  await expect(form.getByRole("group", { name: "The next one counts from" })).toHaveCount(0);
  await form.getByRole("link", { name: pkg.name }).last().click();
  await expect(page.getByRole("heading", { name: pkg.name })).toBeVisible();
  await expectHealthy(page, problems, { label: "what a package's next one counts from" });
  await postOk(request, `${M}/packages/${pkg.id}/retire`, { reason: "smoke test" });
  await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
});

test("a repair that did a legally required task as well says its next one is late, and can count from today", async ({ page, request, problems }) => {
  const { tag, position, task } = await pump(request, { counts_from: "plan" });
  const wo = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: `Valve sticking ${tag}`, type: "corrective" });
  await page.setViewportSize({ width: 400, height: 900 });
  await open(page, `/maintenance/work-orders/${wo.id}`);
  await choose(page.getByLabel("What was done"), "repair");
  await page.getByRole("checkbox", { name: new RegExp(`^Test the valve ${tag}`) }).check();
  await expect(page.getByText(/Next due .*: 40 days after it was done\./)).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: LATER }).click();
  await expect(page.getByText(/from now on it counts from the day it was done/)).toBeVisible();
  await inspected(page);
  await page.getByRole("button", { name: "Close work order" }).click();
  await expect.poll(async () => (await read(request, task.id)).counts_from.value).toBe("done");
  expect((await read(request, task.id)).next_due).toBe(day(30));
  await expectHealthy(page, problems, { label: "a repair that did a required task as well" });
  await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
});
