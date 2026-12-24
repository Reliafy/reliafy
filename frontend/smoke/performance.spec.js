// Maintenance › Performance: a line's figures for a period, each number opening the jobs it counts, an asset on its
// own, days of one's own, the export, and at 400 px.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const PAGE = "/maintenance/performance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};
const daysAgo = (n) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
const card = (page, key) => page.getByTestId(`perf-${key}`);
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// A line of a pump and a fan. The pump's five checks: three done on their day, two four days late.
// The fan: one repair, 3 hours at 80, 2 seals at 30, stopped for 2.5 hours.
async function line(request, tag) {
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const top = await post("/positions", { name: `Line ${tag}` });
  const pump = await post("/positions", { name: `Pump ${tag}`, parent_id: top.id });
  const fan = await post("/positions", { name: `Fan ${tag}`, parent_id: top.id });
  for (const [due, done] of [[50, 50], [40, 36], [30, 30], [20, 16], [10, 10]]) {
    const task = await post(`/positions/${pump.id}/tasks`, { name: `Check ${due} ${tag}`, interval: 90, unit: "days", start: daysAgo(due) });
    const w = await post("/work-orders", { position_id: pump.id, task_id: task.id, title: `Check ${due} ${tag}`, type: "preventive", due: daysAgo(due), opened: daysAgo(due + 1) });
    await post(`/work-orders/${w.id}/close`, { on: daysAgo(done) });
  }
  const fix = await post("/work-orders", { position_id: fan.id, title: `Belt slipping ${tag}`, opened: daysAgo(6) });
  await post(`/work-orders/${fix.id}/labour`, { hours: 3, who: "Sam", rate: 80, on: daysAgo(5) });
  await post(`/work-orders/${fix.id}/parts`, { part: "Belt", quantity: 2, unit_cost: 30 });
  await post(`/stops`, { work_order_id: fix.id, on: daysAgo(6), hours: 2.5 });
  await post(`/work-orders/${fix.id}/close`, { on: daysAgo(5) });
  return { top, pump, fan, fix, from: `${PAGE}?from=${daysAgo(55)}&to=${daysAgo(0)}` };
}

test("a line's figures, and the jobs behind each", async ({ page, request, problems }) => {
  const tag = `f${Date.now()}`;
  const x = await line(request, tag);
  const at = `${x.from}&at=position:${x.top.id}`;
  await open(page, at);

  // Three of five on time, worked by hand; the repair is the one not planned.
  await expect(card(page, "visits")).toContainText("3 of 5 visits on time: 60%.");
  await expect(card(page, "work")).toContainText("5 of 6 work orders planned: 83%.");
  await expect(card(page, "repair")).toContainText("Not enough yet: 1 repair, 3 h in all.");
  await expect(card(page, "downtime")).toContainText("2.5 h not planned");
  await expect(card(page, "cost").getByRole("row", { name: "In all" }).first()).toContainText("$300");
  await shot(page, "performance-line");

  // The two late ones are the two it counts, and the way back keeps what was asked.
  await card(page, "visits").getByRole("link", { name: "Late: 2. See the list" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Done on time: Late");
  await expect(page.getByText("2 visits", { exact: true })).toBeVisible();
  await expect(page.locator("tbody tr")).toHaveCount(2);
  await expect(page.locator("tbody tr").first()).toContainText("4 days late");
  await expectHealthy(page, problems);
  await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Performance" }).click();
  await expect(card(page, "visits")).toContainText("3 of 5 visits on time");
  await expect(page.getByLabel("Asset or place")).toContainText(`Line ${tag}`);

  // What it cost: its list adds up to it, and opens the job.
  await card(page, "cost").getByRole("link", { name: /^See (it|all)/ }).click();
  await expect(page.locator("tfoot")).toContainText("$240");
  await expect(page.locator("tfoot")).toContainText("$60");
  await page.getByRole("link", { name: new RegExp(`Belt slipping ${tag}`) }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`Belt slipping ${tag}`);
  await page.goBack();
  await expect(page.locator("tfoot")).toContainText("$240");

  // Who did it: Sam's three hours, and the six work orders nobody is named on.
  await open(page, at);
  const people = card(page, "people");
  await expect(people.getByRole("row", { name: /^Nobody named/ })).toContainText("3 of 5");
  await expect(people.getByRole("row", { name: "In all" })).toContainText("3 h");
  await shot(page, "performance-people");
  await people.getByRole("link", { name: "Sam, hours: 3 h. See the list" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Who did the work");
  await expect(page.getByText("1 entry · Hours logged 3 h")).toBeVisible();
  await expect(page.getByRole("link", { name: new RegExp(`Belt slipping ${tag}`) })).toBeVisible();

  // By asset: the fan on its own, with too little to give a percentage of.
  await open(page, at);
  await card(page, "assets").getByRole("link", { name: `Fan ${tag}`, exact: true }).click();
  await expect(card(page, "visits")).toContainText("No visits were due in this period.");
  await expect(card(page, "work")).toContainText("Not enough yet: 0 planned and 1 not planned.");
  await page.getByRole("navigation", { name: "Inside" }).getByRole("link", { name: `Line ${tag}` }).click();
  await expect(card(page, "work")).toContainText("5 of 6 work orders planned");
  await expectHealthy(page, problems, { chart: true });
});

test("the period, the place picked from the list, and the export", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const x = await line(request, tag);
  await open(page, PAGE);
  await expect(page.getByRole("status").filter({ hasText: "Everything" })).toBeVisible();
  const place = page.getByLabel("Asset or place");
  await expect(async () => { await choose(place, `position:${x.fan.id}`); }).toPass(); // its choices come after the figures
  await expect(card(page, "downtime")).toContainText("2.5 h not planned");
  // Days of one's own: the stop was six days ago, so a period that ends before it has none.
  await page.getByRole("group", { name: "Period" }).or(page.getByRole("radiogroup", { name: "Period" })).getByText("Custom").click();
  const to = page.getByLabel("To", { exact: true });
  await to.fill(daysAgo(7));
  await to.press("Enter");
  await expect(page.getByText("Nothing in this period")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`to=${daysAgo(7)}`));

  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export to Excel" }).click()]);
  expect(file.suggestedFilename()).toMatch(/^Performance \d{4}-\d\d-\d\d to \d{4}-\d\d-\d\d\.xlsx$/);

  // An asset nothing has happened to says so, rather than a page of noughts.
  const spare = await postOk(request, `${M}/positions`, { name: `Spare ${tag}` });
  await open(page, `${PAGE}?at=position:${spare.id}`);
  await expect(page.getByText("Nothing in this period")).toBeVisible();
  await expectHealthy(page, problems);
});

test("at 400 px: nothing scrolls the page sideways, and a list still says what it comes to", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 400, height: 860 });
  const x = await line(request, `n${Date.now()}`);
  const at = `${x.from}&at=position:${x.top.id}`;
  await open(page, at);
  await expect(card(page, "visits")).toContainText("3 of 5 visits on time");
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "performance-line-400");
  await open(page, `${at}&list=cost`);
  await expect(page.getByText("Labour $240 · Parts $60")).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems);
});
