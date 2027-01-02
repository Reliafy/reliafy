// Maintenance › Calendar: a job dragged to another day is planned for it and nothing else, a visit dragged goes
// through Defer, a team's rule holds it where it was, and the keyboard and the ⋯ menu do the same. A list on a
// phone. Work ahead: the hours each week needs beside what each trade has.
import { test, expect, open } from "./health.js";
import { choose } from "./select.js";
import { asks, day, healthy, sendIt, sent, sideways, team, typed } from "./team.js";

// A Wednesday at least ten days on, so the days beside it are always in the same week of the grid.
const WED = Array.from({ length: 7 }, (_, i) => day(10 + i)).find((d) => new Date(`${d}T00:00:00Z`).getUTCDay() === 3);
const plus = (iso, n) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
const THU = plus(WED, 1);

async function yard(page, request, what = null) {
  let guard, job;
  const t = await team(page, request, what, {}, async (send, p) => {
    guard = await send("post", `/positions/${p.id}/tasks`, { name: "Inspect the guard", interval: 28, unit: "days", trade: "Fitter", last_done: plus(WED, -28) });
    await send("patch", `/tasks/${guard.id}`, { resources: { labour: [{ trade: "Fitter", people: 2, hours: 3 }] } });
    job = await send("post", "/work-orders", { position_id: p.id, title: "Repack the gland", type: "corrective", due: WED });
    await send("post", "/work-orders", { position_id: p.id, title: "Oil leak at the flange", type: "corrective", due: day(-3) });
  });
  const on = (iso, name) => page.locator(`[data-day="${iso}"] .cal-entry`, { hasText: name });
  return { ...t, guard, job, on, cell: (iso) => page.locator(`[data-day="${iso}"]`), wo: () => t.send("get", `/work-orders/${job.id}`),
    due: async () => (await t.send("get", `/visits/${guard.id}`)).due };
}

test("a dragged job is planned for the day and keeps its due date, with an undo", async ({ page, request, problems }) => {
  const t = await yard(page, request);
  try {
    await open(page, `/maintenance/calendar?day=${WED}`);
    await expect(page.getByRole("region", { name: "Late" }).getByText("Oil leak at the flange")).toBeVisible();
    await t.on(WED, "Repack the gland").dragTo(t.cell(THU));
    await expect(t.on(THU, "Repack the gland")).toBeVisible();
    await expect(t.on(WED, "Repack the gland")).toHaveCount(0);
    await expect.poll(async () => { const w = await t.wo(); return [w.planned_for, w.due]; }).toEqual([THU, WED]);
    await page.getByRole("button", { name: "Undo", exact: true }).click();
    await expect(t.on(WED, "Repack the gland")).toBeVisible();
    await expect.poll(async () => (await t.wo()).planned_for || null).toBe(null);

    // A late job planned for a day is on it, and late still.
    await page.getByRole("region", { name: "Late" }).locator(".cal-entry", { hasText: "Oil leak" }).dragTo(t.cell(THU));
    await expect(t.on(THU, "Oil leak")).toContainText("Late, due");
    await expect(page.getByRole("region", { name: "Late" })).toHaveCount(0);
    await healthy(page, problems, "a job dragged");
  } finally {
    await t.gone();
  }
});

test("a dragged visit opens Defer on that day; under a team's rule it stays where it was", async ({ page, request, problems }) => {
  const t = await yard(page, request, ["defer_visit"]);
  try {
    await open(page, `/maintenance/calendar?day=${WED}`);
    await t.on(WED, "Inspect the guard").dragTo(t.cell(plus(WED, -1)));
    await expect(page.getByText("A visit can only move later. To do it sooner, raise its job.")).toBeVisible();
    await t.on(WED, "Inspect the guard").dragTo(t.cell(THU));
    const dialog = page.getByRole("dialog", { name: "Defer Inspect the guard" });
    await expect(dialog.getByLabel("New date").first()).toHaveValue(new RegExp(`^${Number(THU.slice(8))} \\w{3} ${THU.slice(0, 4)}$`));
    await dialog.getByLabel("Why").fill("The line runs that day");
    await dialog.getByRole("button", { name: "Defer it" }).click();
    await expect(asks(page)).toContainText("must approve it first. Nothing has been changed yet.");
    await sendIt(page);
    await expect(sent(page)).toHaveCount(0);
    await expect(t.on(WED, "Inspect the guard")).toBeVisible();
    await expect(t.on(THU, "Inspect the guard")).toHaveCount(0);
    expect(await t.due()).toBe(WED);
    await t.approve();
    expect(await t.due()).toBe(THU);
    await page.reload();
    await expect(t.on(THU, "Inspect the guard")).toBeVisible();
    await healthy(page, problems, "a visit held where it was");
  } finally {
    await t.gone();
  }
});

test("the keyboard and the menu move a job and a visit too", async ({ page, request, problems }) => {
  const t = await yard(page, request);
  try {
    await open(page, `/maintenance/calendar?view=week&day=${WED}`);
    const link = t.on(WED, "Repack the gland").getByRole("link");
    await link.focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await expect(page.locator('[role="status"]', { hasText: "Repack the gland" })).toHaveCount(1);
    await page.keyboard.press("Escape");
    expect((await t.wo()).planned_for || null).toBe(null);
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Enter");
    await expect.poll(async () => (await t.wo()).planned_for).toBe(THU);
    await expect(t.on(THU, "Repack the gland")).toBeVisible();

    // The menu, by the keyboard: the entry's ⋯, then Defer…
    await t.on(WED, "Inspect the guard").getByRole("button", { name: "Actions for Inspect the guard" }).press("Enter");
    await page.getByRole("menuitem", { name: "Defer…" }).click();
    const dialog = page.getByRole("dialog", { name: "Defer Inspect the guard" });
    await dialog.getByLabel("New date").first().fill(typed(THU));
    await dialog.getByLabel("New date").first().blur();
    await dialog.getByLabel("Why").fill("The line runs that day");
    await dialog.getByRole("button", { name: "Defer it" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(t.on(THU, "Inspect the guard")).toBeVisible();
    expect(await t.due()).toBe(THU);
    await healthy(page, problems, "moved from the keyboard and the menu");
  } finally {
    await t.gone();
  }
});

test("on a phone the days are a list, and a job is planned from its menu", async ({ page, request, problems }) => {
  const t = await yard(page, request);
  try {
    await page.setViewportSize({ width: 400, height: 860 });
    await open(page, `/maintenance/calendar?view=week&day=${WED}`);
    await expect(page.locator(".cal-grid")).toHaveCount(0);
    const line = page.locator(".cal-list .cal-entry", { hasText: "Repack the gland" });
    await line.getByRole("button", { name: /^Actions for/ }).click();
    await page.getByRole("menuitem", { name: "Plan for…" }).click();
    const dialog = page.getByRole("dialog", { name: /^Plan #\d+ Repack the gland/ });
    await dialog.getByLabel(/^Planned for/).first().fill(typed(THU));
    await dialog.getByLabel(/^Planned for/).first().blur();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(line).toContainText("Due ");
    expect((await t.wo()).planned_for).toBe(THU);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await healthy(page, problems, "the calendar on a phone");
  } finally {
    await t.gone();
  }
});

for (const width of [1280, 400]) {
  test(`the calendar says who has each thing, and narrows to a person, a group or a priority, at ${width} px`, async ({ page, request, problems }) => {
    const t = await yard(page, request);
    try {
      const { me } = await t.send("get", "/approvals/settings");
      const { id: fitters } = await t.send("post", "/approvals/groups", { name: "Fitters", people: [me] });
      await t.send("put", `/usual/${t.guard.id}`, { people: [{ group_id: fitters }], priority: "high" });
      await t.send("post", "/work-orders/assign", { work_order_ids: [t.job.id], people: [{ name: "Acme Pumps" }] });
      await t.send("post", "/work-orders/priority", { work_order_ids: [t.job.id], priority: "urgent" });
      await page.setViewportSize({ width, height: 900 });
      await open(page, `/maintenance/calendar?view=week&day=${WED}`);
      const job = page.locator(".cal-entry", { hasText: "Repack the gland" });
      const visit = page.locator(".cal-entry", { hasText: "Inspect the guard" });
      const late = page.locator(".cal-entry", { hasText: "Oil leak at the flange" });
      await expect(job).toContainText("Acme Pumps");
      await expect(job.getByText("Urgent", { exact: true })).toBeVisible();
      await expect(visit).toContainText("Anyone in Fitters");
      const [person, priority] = ["Assigned to", "Priority"].map((name) => page.getByRole("combobox", { name }));
      const shows = async (...cards) => {
        for (const c of [job, visit, late]) await expect(c).toHaveCount(cards.includes(c) ? 1 : 0);
      };
      await shows(job, visit, late);
      await choose(person, { label: "Acme Pumps" });
      await shows(job);
      await choose(person, "me"); // a group's work is everyone's in it
      await shows(visit);
      await choose(person, { label: "Anyone in Fitters" });
      await shows(visit);
      await choose(person, "nobody");
      await shows(late);
      await choose(person, { label: "Everyone" });
      await choose(priority, "urgent");
      await shows(job);
      expect(new URL(page.url()).searchParams.get("priority")).toBe("urgent");
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      // Work ahead is narrowed the same way, and its hours aren't held against the trade's.
      await t.send("put", "/calendar/hours", { hours: { Fitter: 4 } });
      await page.getByRole("tab", { name: "Work ahead" }).click();
      await expect(page.getByText("they aren't compared with part of it")).toBeVisible();
      await expect(page.getByText("2 h over")).toHaveCount(0);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await healthy(page, problems, `the calendar's people at ${width} px`);
    } finally {
      await t.gone();
    }
  });

  test(`work the stores won't have the parts for says so, at ${width} px`, async ({ page, request, problems }) => {
    const t = await yard(page, request);
    try {
      const store = await t.send("post", "/locations", { name: "Main store" });
      const seal = await t.send("post", "/parts", { part_number: "SEAL-KIT-40", name: "Mechanical seal kit", unit_cost: 100 });
      await t.send("post", `/parts/${seal.id}/stock`, { location_id: store.id, delta: 1, reason: "received" });
      await t.send("patch", `/tasks/${t.guard.id}`, { resources: { spares: [{ part_id: seal.id, qty: 3 }] } });
      await page.setViewportSize({ width, height: 900 });
      await open(page, `/maintenance/calendar?view=week&day=${WED}`);
      const visit = page.locator(".cal-entry", { hasText: "Inspect the guard" });
      await expect(visit.getByText("Short of parts", { exact: true })).toBeVisible();
      await expect(visit).toContainText("SEAL-KIT-40 short by 2");
      await expect(page.getByText("Short of parts", { exact: true })).toHaveCount(1);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      if (width > 700) { // a month's cell has no room for it: pointing at the entry says it
        await open(page, `/maintenance/calendar?day=${WED}`);
        await expect(t.on(WED, "Inspect the guard").getByRole("link")).toHaveAttribute("title", /SEAL-KIT-40 short by 2\nShort of parts$/);
        await expect(page.getByText("Short of parts", { exact: true })).toHaveCount(0);
      }
      await t.send("post", `/parts/${seal.id}/stock`, { location_id: store.id, delta: 5, reason: "received" });
      await open(page, `/maintenance/calendar?view=week&day=${WED}`);
      await expect(visit).toBeVisible();
      await expect(page.getByText("Short of parts", { exact: true })).toHaveCount(0);
      await healthy(page, problems, `short of parts on the calendar at ${width} px`);
    } finally {
      await t.gone();
    }
  });

  test(`work ahead says which week a trade has too much in, at ${width} px`, async ({ page, request, problems }) => {
    const t = await yard(page, request);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, "/maintenance/calendar?tab=ahead");
      await expect(page.getByText("6 h", { exact: true }).or(page.getByText("Fitter: 6 h")).first()).toBeVisible();
      await page.getByRole("button", { name: "Hours available…" }).click();
      const dialog = page.getByRole("dialog", { name: "Hours available" });
      await dialog.getByLabel("Fitter").fill("4");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).toHaveCount(0);
      await expect(page.getByText("2 h over").first()).toBeVisible();
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      // The week opens on the calendar.
      await page.getByRole("link", { name: / to / }).nth(1).click();
      await expect(page.getByRole("tab", { name: "Calendar" })).toHaveAttribute("aria-selected", "true");
      await healthy(page, problems, `work ahead at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}
