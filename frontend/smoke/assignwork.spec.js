// Who does the work, how urgent it is, and several work orders changed together: Orders' tick boxes and
// filters, the work order's page, and a package that says who usually does it.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";
import { healthy, sideways, team } from "./team.js";

const M = "/api/maintenance";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

async function seeded(request) {
  const tag = `a${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const pump = await post("/positions", { name: `Pump ${tag}` });
  const raise = (title, due) => post("/work-orders", { position_id: pump.id, title: `${title} ${tag}`, due: day(due) });
  const orders = [await raise("Clean the strainer", 3), await raise("Grease the bearings", 5), await raise("Paint the guard", 9)];
  return { tag, post, pump, orders };
}

test("several work orders are given to somebody and set to a priority together", async ({ page, request, problems }) => {
  const { tag, orders } = await seeded(request);
  const who = `Acme ${tag}`;
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/maintenance/work-orders");
  await page.getByPlaceholder("Search open orders…").fill(tag);
  await expect(page.getByText(/^3 of \d+ open$/)).toBeVisible();
  const tick = (w) => page.getByRole("checkbox", { name: `Tick #${w.number} ${w.title}` });
  await expect(page.getByRole("group", { name: "With the ticked rows" })).toHaveCount(0);
  await tick(orders[0]).check();
  await tick(orders[1]).check();
  const bar = page.getByRole("group", { name: "With the ticked rows" });
  await expect(bar.getByText("2 ticked")).toBeInViewport();

  await bar.getByRole("button", { name: "Assign…" }).click();
  const dialog = page.getByRole("dialog", { name: "Assign 2 work orders" });
  // Nothing chosen changes nothing.
  await expect(dialog.getByRole("button", { name: "Assign", exact: true })).toBeDisabled();
  await dialog.getByRole("textbox", { name: "Assigned to" }).fill(who);
  await dialog.getByRole("button", { name: "Assign", exact: true }).click();
  await expect(page.getByText(`2 work orders now assigned to ${who}.`)).toBeVisible();
  await expect(page.getByRole("cell", { name: who })).toHaveCount(2);
  await expect(bar).toHaveCount(0);

  await tick(orders[0]).check();
  await bar.getByRole("button", { name: "Priority…" }).click();
  await choose(page.getByRole("dialog").getByRole("combobox", { name: "Priority" }), "urgent");
  await page.getByRole("dialog").getByRole("button", { name: "Set priority" }).click();
  const row = page.getByRole("row", { name: new RegExp(orders[0].title) });
  await expect(row.getByText("Urgent")).toBeVisible();

  // The two filters, kept in the address.
  await choose(page.getByRole("combobox", { name: "Assigned to" }), { label: who });
  await expect(page.getByText(/^2 of \d+ open$/)).toBeVisible();
  await choose(page.getByRole("combobox", { name: "Priority" }), "urgent");
  await expect(page.getByText(/^1 of \d+ open$/)).toBeVisible();
  expect(new URL(page.url()).searchParams.get("priority")).toBe("urgent");
  await expectHealthy(page, problems, { label: "Orders, several changed together" });
});

test("a work order on a phone: who it's assigned to and its priority, then hours by somebody", async ({ page, request, problems }) => {
  const { tag, orders } = await seeded(request);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/maintenance/work-orders/${orders[0].id}`);
  await expect(page.getByText("Not assigned")).toBeVisible();
  await page.getByRole("button", { name: "Change", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Edit work order" });
  await dialog.getByRole("textbox", { name: "Assigned to" }).fill(`Sam ${tag}`);
  await dialog.getByRole("button", { name: "Add somebody else" }).click();
  await dialog.getByRole("textbox", { name: "With" }).fill(`Robin ${tag}`);
  await choose(dialog.getByRole("combobox", { name: "Priority" }), "high");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(`Assigned to Sam ${tag} and Robin ${tag}`)).toBeVisible();
  await expect(page.getByText("High", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Log labour" }).click();
  await page.getByLabel("Hours", { exact: true }).fill("2");
  await page.getByRole("textbox", { name: "Who" }).fill(`Sam ${tag}`);
  await page.getByLabel("Hourly rate").fill("50");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("cell", { name: "2 h at $50.00" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "a work order's people on a phone" });
});

test("a package's jobs start with who usually does them", async ({ page, request, problems }) => {
  const { tag, post, pump } = await seeded(request);
  const task = await post(`/positions/${pump.id}/tasks`, { name: `Check ${tag}`, interval: 1, unit: "months" });
  const pkg = await post("/packages", { name: `Round ${tag}`, position_id: pump.id, every: 1, unit: "months", anchor: day(4), tasks: [task.id] });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/packages/${pkg.id}`);
  const section = page.getByRole("region", { name: "Who does it" });
  await expect(section.getByText("Nobody in particular: its jobs start with nobody.")).toBeVisible();
  await section.getByRole("button", { name: "Change…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Usually done by" }).fill(`Tom ${tag}`);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(section.getByText(`Usually done by Tom ${tag}.`)).toBeVisible();
  const { work_order: job } = await post(`/packages/${pkg.id}/raise`, {});
  await open(page, `/maintenance/work-orders/${job.id}`);
  await expect(page.getByText(`Assigned to Tom ${tag}`)).toBeVisible();
  await expectHealthy(page, problems, { label: "a package's usual people" });
});

for (const width of [1280, 400]) {
  test(`a group's job that's short of parts says both, everywhere, at ${width} px`, async ({ page, request, problems }) => {
    const t = await team(page, request, null);
    try {
      const { me } = await t.send("get", "/approvals/settings");
      const group = await t.send("post", "/approvals/groups", { name: "Mechanical fitters", people: [me] });
      const store = await t.send("post", "/locations", { name: "Northside main store" });
      const part = await t.send("post", "/parts", { part_number: "SEAL-KIT-40", name: "Mechanical seal kit", unit_cost: 100 });
      await t.send("post", `/parts/${part.id}/stock`, { location_id: store.id, delta: 1, reason: "received" });
      const raise = (title) => t.send("post", "/work-orders", { position_id: t.position.id, title, due: day(4) });
      const [job, plain] = [await raise("Replace the leaking mechanical seal"), await raise("Clean the strainer")];
      await t.send("post", "/work-orders/assign", { work_order_ids: [job.id, plain.id], people: [{ group_id: group.id }] });
      await t.send("post", "/work-orders/priority", { work_order_ids: [job.id], priority: "urgent" });
      await t.send("put", `/work-orders/${job.id}/store`, { store_id: store.id });
      await t.send("put", `/work-orders/${job.id}/planned-parts/${part.id}`, { quantity: 3 });
      await page.setViewportSize({ width, height: 900 });
      const fits = async () => expect(await sideways(page)).toBeLessThanOrEqual(0);

      // My work: the group's, and short, on this one only.
      await open(page, "/maintenance/my-work");
      const mine = page.getByRole("listitem").filter({ hasText: job.title });
      await expect(mine.getByText("Short of parts")).toBeVisible();
      await expect(mine).toContainText("for anyone in Mechanical fitters");
      await expect(mine).toContainText("SEAL-KIT-40 short by 2");
      await expect(page.getByText("Short of parts")).toHaveCount(1);
      await fits();
      await healthy(page, problems, `My work, short of parts, at ${width} px`);

      // Stores says the same of the same job.
      await open(page, "/maintenance/stores?tab=short&days=30");
      await expect(page.getByRole("row").filter({ hasText: "SEAL-KIT-40" })).toContainText(job.title);
      await fits();

      await open(page, `/maintenance/work-orders/${job.id}`);
      await expect(page.getByText("Assigned to anyone in Mechanical fitters")).toBeVisible();
      await expect(page.getByRole("row").filter({ hasText: "SEAL-KIT-40" }).getByText("2 short")).toBeVisible();
      await fits();
      await healthy(page, problems, `a group's job, short of parts, at ${width} px`);

      // Enough arrive, and nobody is told it's short any more.
      await t.send("post", `/parts/${part.id}/stock`, { location_id: store.id, delta: 2, reason: "received" });
      await open(page, "/maintenance/my-work");
      await expect(mine).toBeVisible();
      await expect(page.getByText("Short of parts")).toHaveCount(0);
    } finally {
      await t.gone();
    }
  });
}
