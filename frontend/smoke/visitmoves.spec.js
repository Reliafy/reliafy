// Deferring and skipping a visit from the page of its work order, its package and its task, choosing
// what dates do when a position comes back into service, and a place's own working days.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const typed = (iso) => iso.split("-").reverse().join("/");

async function pump(request, more = {}) {
  const tag = `${Date.now() % 1000000}`;
  const p = await postOk(request, `${M}/positions`, { name: `Visit pump ${tag}` });
  const task = await postOk(request, `${M}/positions/${p.id}/tasks`, {
    name: `Check the seal ${tag}`, interval: 30, unit: "days", last_done: day(-20), ...more });
  return { tag, position: p, task };
}

for (const width of [1440, 400]) {
  test(`defer a work order, put it back and skip it at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, task } = await pump(request);
    const wo = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: "Check the seal", type: "preventive", task_id: task.id, due: day(10) });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    const part = page.locator("section", { has: page.getByRole("heading", { name: "When it's due" }) });
    await part.getByRole("button", { name: "Defer…" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Pick the new date.")).toBeVisible();
    await dialog.getByLabel("New date").first().fill(typed(day(15)));
    await dialog.getByLabel("New date").first().blur();
    await dialog.getByLabel("Why").fill("Waiting for the seal kit");
    await dialog.getByRole("button", { name: "Defer it" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(part.getByText(/^Deferred from .* Waiting for the seal kit/)).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    const seen = await (await request.get(`${M}/visits/${wo.id}`)).json();
    expect([seen.original_due, seen.due, seen.count]).toEqual([day(10), day(15), 1]);

    await part.getByRole("button", { name: "Undo the deferral" }).click();
    await expect(part.getByText(/^Deferred from/)).toHaveCount(0);
    await part.getByRole("button", { name: "Skip…" }).click();
    await dialog.getByLabel("Why").fill("Off for overhaul");
    await dialog.getByRole("button", { name: "Skip it" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByText(/was skipped: Off for overhaul/).first()).toBeVisible();
    expect((await (await request.get(`${M}/work-orders/${wo.id}`)).json()).status).toBe("cancelled");
    await expectHealthy(page, problems, { label: `visit moves at ${width} px, ${tag}` });
    await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
  });
}

test("a package's next visit: defer it, and how early its job is raised", async ({ page, request, problems }) => {
  const { tag, position, task } = await pump(request);
  const pkg = await postOk(request, `${M}/packages`, { name: `Visit round ${tag}`, position_id: position.id, every: 1, unit: "months", tasks: [task.id] });
  await open(page, `/maintenance/packages/${pkg.id}`);
  await expect(page.getByText(/Its job is raised 14 days before it's due\./)).toBeVisible();
  await page.getByRole("button", { name: /^Change when/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Raise its job").fill("21");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Its job is raised 21 days before it's due\./)).toBeVisible();
  const before = await (await request.get(`${M}/visits/${pkg.id}`)).json();
  await page.getByRole("button", { name: "Defer…" }).click();
  const to = new Date(Date.parse(`${before.due}T00:00:00Z`) + 3 * 86400000).toISOString().slice(0, 10);
  await dialog.getByLabel("New date").first().fill(typed(to));
  await dialog.getByLabel("New date").first().blur();
  await dialog.getByLabel("Why").fill("Line running");
  await dialog.getByRole("button", { name: "Defer it" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText(/^moved from /).first()).toBeVisible();
  await expectHealthy(page, problems, { label: "a package's visit moved" });
  await postOk(request, `${M}/packages/${pkg.id}/retire`, { reason: "smoke test" });
  await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
});

test("back in service asks what the dates do", async ({ page, request, problems }) => {
  const { position, task } = await pump(request, { last_done: day(-60) });
  await postOk(request, `${M}/positions/${position.id}/out-of-service`, { reason: "Rebuild", start: day(-40) });
  await open(page, `/asset-register/explorer?arrange=positions&root=${position.id}&sel=${position.id}&tab=operations&plan=${position.id}`);
  await page.getByRole("button", { name: "Back in service…" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/^Out of service since .* 40 days: Rebuild\.$/)).toBeVisible();
  await dialog.getByText("Carry on", { exact: true }).click();
  await dialog.getByRole("button", { name: "Back in service", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  const seen = await (await request.get(`${M}/visits/${task.id}`)).json();
  expect(seen.due).toBe(day(10));
  await expectHealthy(page, problems, { label: "back in service" });
  await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
});

test("a place sets its own working days", async ({ page, request, problems }) => {
  const place = await postOk(request, `${M}/locations`, { name: `Visit place ${Date.now() % 1000000}` });
  await open(page, `/maintenance/locations/${place.id}`);
  await page.getByRole("button", { name: "Set its own…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Saturday").uncheck();
  await dialog.getByLabel("Sunday").uncheck();
  await dialog.getByText("Working day after").click();
  await dialog.getByRole("button", { name: "Add a holiday" }).click();
  await dialog.getByLabel("Holiday 1: date").first().fill("01/01/2027");
  await dialog.getByLabel("Holiday 1: name (optional)").fill("New Year's Day");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Monday to Friday, 1 holiday. A visit on another day moves to the working day after.")).toBeVisible();
  await expectHealthy(page, problems, { label: "a place's working days" });
});
