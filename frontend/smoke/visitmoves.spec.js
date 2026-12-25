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

for (const width of [1440, 400]) {
  test(`cancelling a planned visit's work order keeps it due, or skips it, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, task } = await pump(request);
    const raise = () => postOk(request, `${M}/work-orders`, { position_id: position.id, title: `Seal check ${tag}`, type: "preventive", task_id: task.id, due: day(10) });
    const cancel = async (wo) => {
      await open(page, `/maintenance/work-orders/${wo.id}`);
      await page.getByRole("main").getByRole("button", { name: /^More/ }).first().click();
      await page.getByRole("button", { name: "Cancel work order…" }).click();
      return page.getByRole("dialog", { name: `Cancel #${wo.number}` });
    };
    await page.setViewportSize({ width, height: 900 });
    const kept = await raise();
    let dialog = await cancel(kept);
    await expect(dialog.getByText("It's still due: a new work order is raised on the next run.")).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel work order", exact: true }).click();
    await expect(dialog).toHaveCount(0);
    expect((await (await request.get(`${M}/visits/${task.id}`)).json()).due).toBe(day(10));

    const again = await raise();
    dialog = await cancel(again);
    await dialog.getByText("Skip this visit", { exact: true }).click();
    await expect(dialog.getByText("Say why.")).toBeVisible();
    await dialog.getByLabel("Why").fill("Off for overhaul");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await dialog.getByRole("button", { name: "Cancel and skip" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByText(/was skipped: Off for overhaul/).first()).toBeVisible();
    expect((await (await request.get(`${M}/visits/${task.id}`)).json()).due).toBe(day(40));
    await expectHealthy(page, problems, { label: `cancelling a visit at ${width} px` });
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

for (const width of [1440, 400]) {
  test(`editing a planned visit's work order defers it, and a repair keeps its date box, at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, task } = await pump(request);
    const wo = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: `Seal check ${tag}`, type: "preventive", task_id: task.id, due: day(10) });
    const fix = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: `Fix the leak ${tag}`, due: day(10) });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/maintenance/work-orders/${wo.id}`);
    await page.getByRole("button", { name: "Change", exact: true }).click();
    const form = page.getByRole("dialog", { name: "Edit work order" });
    const due = form.getByRole("group", { name: "Due" });
    await expect(due.getByRole("textbox")).toHaveCount(0);
    await form.getByLabel("Assigned to").fill("Jo");
    await due.getByRole("button", { name: "Defer…" }).click();
    const move = page.getByRole("dialog", { name: /^Defer / });
    await move.getByLabel("New date").first().fill(typed(day(15)));
    await move.getByLabel("New date").first().blur();
    await move.getByLabel("Why").fill("Waiting for the seal kit");
    await move.getByRole("button", { name: "Defer it" }).click();
    await expect(move).toHaveCount(0);
    // The form is still there, with what was typed and the new date; nothing of it is saved until Save.
    await expect(due.getByText(/, deferred$/)).toBeVisible();
    await expect(form.getByLabel("Assigned to")).toHaveValue("Jo");
    let seen = await (await request.get(`${M}/work-orders/${wo.id}`)).json();
    expect([seen.due, seen.assignee, seen.visit.original_due]).toEqual([day(15), "", day(10)]);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toHaveCount(0);
    seen = await (await request.get(`${M}/work-orders/${wo.id}`)).json();
    expect([seen.due, seen.assignee]).toEqual([day(15), "Jo"]);

    await open(page, `/maintenance/work-orders/${fix.id}`);
    await page.getByRole("button", { name: "Change", exact: true }).click();
    await expect(form.getByRole("button", { name: "Defer…" })).toHaveCount(0);
    await form.getByLabel("Due").first().fill(typed(day(40)));
    await form.getByLabel("Due").first().blur();
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toHaveCount(0);
    expect((await (await request.get(`${M}/work-orders/${fix.id}`)).json()).due).toBe(day(40));
    await expectHealthy(page, problems, { label: `editing a visit's work order at ${width} px` });
    for (const job of [wo, fix]) await postOk(request, `${M}/work-orders/${job.id}/cancel`, { reason: "smoke test" });
    await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
  });
}

test("one required by law goes to the working day before, and says why", async ({ page, request, problems }) => {
  const { tag, position } = await pump(request);
  // Every day is worked but the one it falls on, so its date doesn't depend on the day this runs.
  const place = await postOk(request, `${M}/locations`, { name: `Visit site ${tag}` });
  await request.put(`${M}/working-days`, { data: { location_id: place.id, moves: "after", holidays: [{ from: day(20) }],
    days: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] } });
  await request.patch(`${M}/positions/${position.id}`, { data: { location_id: place.id } });
  const task = await postOk(request, `${M}/positions/${position.id}/tasks`, {
    name: `Pressure test ${tag}`, interval: 30, unit: "days", last_done: day(-10), source: "statutory", reference: "AS/NZS 3788" });
  const seen = await (await request.get(`${M}/visits/${task.id}`)).json();
  expect([seen.due, seen.on_time_until, seen.by_law]).toEqual([day(19), day(20), "task"]);
  await open(page, `/asset-register/explorer?arrange=positions&root=${position.id}&sel=${position.id}&tab=maintenance&mtask=${task.id}`);
  await expect(page.getByText(/^Due .*, which isn't a working day\. It's required by law, a regulation or a standard, so it's on /)).toBeVisible();
  await page.getByRole("button", { name: /^Change when/ }).click();
  await expect(page.getByRole("dialog").getByText(/^Pressure test .* \(AS\/NZS 3788\)\. It never moves later/)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await expectHealthy(page, problems, { label: "one required by law" });
  await postOk(request, `${M}/positions/${position.id}/retire`, { reason: "smoke test" });
});

// Restart… by hand opens the same dialog on a task, a package and an asset, and shows what moves before it's saved.
// In December 2026 the page was lost as soon as that answer came, on all three.
for (const width of [1440, 400]) {
  test(`restart a task, a package and everything on an asset at ${width} px`, async ({ page, request, problems }) => {
    const { tag, position, task } = await pump(request);
    const other = await postOk(request, `${M}/positions/${position.id}/tasks`, { name: `Change the filter ${tag}`, interval: 60, unit: "days" });
    const pkg = await postOk(request, `${M}/packages`, { name: `Filter visit ${tag}`, position_id: position.id, every: 60, unit: "days", anchor: day(20), tasks: [other.id] });
    const wo = await postOk(request, `${M}/work-orders`, { position_id: position.id, title: `Check the seal ${tag}`, type: "preventive", task_id: task.id, due: day(10) });
    await page.setViewportSize({ width, height: 900 });
    const more = async () => { await page.getByRole("main").getByRole("button", { name: /^More/ }).first().click(); };
    const restart = async (title, moves, also = async () => {}) => {
      const dialog = page.getByRole("dialog", { name: title });
      await expect(dialog.getByRole("heading", { name: /^What moves/ })).toBeVisible();
      await expect(dialog.getByText(moves).first()).toBeVisible();
      await also(dialog);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      if (process.env.SMOKE_SHOTS_DIR) await page.screenshot({ path: `${process.env.SMOKE_SHOTS_DIR}/restart-${title.split(" ")[1]}-${width}.png` });
      await dialog.getByLabel("Why", { exact: true }).fill("Swapped by a contractor");
      await dialog.getByRole("button", { name: "Restart", exact: true }).click();
      await expect(dialog).toHaveCount(0);
    };

    await open(page, `/asset-register/explorer?arrange=positions&root=${position.id}&sel=${position.id}&tab=maintenance&mtask=${task.id}`);
    await page.getByRole("button", { name: "Restart…" }).click();
    // Its open job is offered, and holds its date; ticked to be cancelled, the date moves.
    await restart(`Restart ${task.name}`, task.name, async (dialog) => {
      await expect(dialog.getByText(/^stays/)).toBeVisible();
      await dialog.getByRole("checkbox", { name: new RegExp(`#${wo.number}`) }).check();
      await expect(dialog.getByText(/^stays/)).toHaveCount(0);
    });
    await expect.poll(async () => (await (await request.get(`${M}/work-orders/${wo.id}`)).json()).status).toBe("cancelled");

    await open(page, `/maintenance/packages/${pkg.id}`);
    await more();
    await page.getByRole("button", { name: "Restart…" }).click();
    await restart(`Restart ${pkg.name}`, pkg.name);
    await expect(page.getByText(/^Restarted .*Swapped by a contractor/).first()).toBeAttached();

    await open(page, `/asset-register/positions/${position.id}`);
    await more();
    await page.getByRole("button", { name: "Restart everything here…" }).click();
    await restart(`Restart everything on ${position.name}`, pkg.name);
    await expectHealthy(page, problems, { label: `restarts at ${width} px, ${tag}` });
    await postOk(request, `${M}/positions/${position.id}/retire`, { cascade: true, reason: "smoke test" });
  });
}
