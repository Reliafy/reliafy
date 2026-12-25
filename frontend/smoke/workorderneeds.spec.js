// A work order says first what must be in place (permits, isolation), and it can be edited and
// cancelled while the work is under way, on a phone too. A visit's line answered "Done with a
// problem" says what was found, and offers a repair job once the visit is closed.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

test("a job in progress on a phone: permits first, and its menu edits and cancels it", async ({ page, request, problems }) => {
  const tag = `n${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const pump = await post("/positions", { name: `Pump ${tag}` });
  const task = await post(`/positions/${pump.id}/tasks`, { name: `Change seal ${tag}`, interval: 6, unit: "months" });
  const r = await request.patch(`${M}/tasks/${task.id}`, { data: { resources: { access: {
    permits: ["Confined space"], isolation: "Lock out MCC-3 cubicle 4, close and tag valves V-101 and V-102",
  } } } });
  expect(r.ok(), await r.text()).toBeTruthy();
  const wo = await post("/work-orders", { task_id: task.id, type: "preventive" });
  await post(`/work-orders/${wo.id}/status`, { status: "in_progress" });

  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/maintenance/work-orders/${wo.id}`);
  await expect(page.getByText("Before you start")).toBeInViewport();
  await expect(page.getByText("Permit: Confined space")).toBeInViewport();
  await expect(page.getByText(/^Isolation: Lock out MCC-3/)).toBeInViewport();
  await page.getByRole("button", { name: "More actions" }).click();
  await expect(page.getByRole("button", { name: "Edit work order…" })).toBeInViewport({ ratio: 1 });
  await page.getByRole("button", { name: "Cancel work order…" }).click();
  // Only one button in the question says Cancel: the other keeps the work order.
  const keep = page.getByRole("dialog").getByRole("button", { name: "Keep it", exact: true });
  await expect(page.getByRole("dialog").getByRole("button", { name: "Cancel", exact: true })).toHaveCount(0);
  await keep.click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText(/in progress · opened/)).toBeVisible();
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Cancel work order…" }).click();
  await page.getByRole("button", { name: "Cancel work order", exact: true }).click();
  await expect(page.getByText(/^Cancelled /)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "work order cancelled on a phone" });
});

test("a visit's line found failed offers a repair job once the visit is closed", async ({ page, request, problems }) => {
  const tag = `v${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  // A place of its own: raising what's due there leaves the other tests' work alone.
  const site = await post("/locations", { name: `Site ${tag}` });
  const plant = await post("/positions", { name: `Station ${tag}`, location_id: site.id });
  const pump = await post("/positions", { name: `Pump ${tag}`, parent_id: plant.id });
  const task = async (name) => (await post(`/positions/${pump.id}/tasks`, { name: `${name} ${tag}`, interval: 1, unit: "months" })).id;
  const tasks = [await task("Check seal"), await task("Grease")];
  const pkg = await post("/packages", { name: `Visit ${tag}`, position_id: plant.id, every: 1, unit: "months", day: 1, anchor: day(-40), tasks });
  await post("/work-orders/generate", { horizon_days: 40, location_id: site.id });
  const { work_orders: generated } = await (await request.get(`${M}/work-orders`)).json();
  const visit = generated.find((w) => w.package?.id === pkg.id);
  expect(visit, "the package's visit was raised").toBeTruthy();

  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/work-orders/${visit.id}`);
  const answer = (name) => page.getByRole("radiogroup", { name: `${name} ${tag}: was it done?` });
  await answer("Grease").getByRole("radio", { name: "Done", exact: true }).click();
  await answer("Check seal").getByRole("radio", { name: "Done with a problem" }).click();
  await page.getByRole("radio", { name: "Found failed" }).click();
  await page.getByLabel("What was wrong?").fill("Leaking");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Found failed: Leaking")).toBeVisible();
  await page.getByRole("button", { name: "Close work order" }).click();
  const offer = page.getByRole("button", { name: "Raise a corrective work order" });
  await expect(offer).toHaveCount(1);
  await offer.click();
  await expect(page.getByRole("heading", { level: 1 })).not.toContainText(`Visit ${tag}`);
  await expect(page.getByText(new RegExp(`^corrective · open`))).toBeVisible();
  const repairAt = new URL(page.url()).pathname;
  // The repair job says where it came from, and the visit, read again, says what was raised.
  await page.getByRole("link", { name: `#${visit.number} ${visit.title}` }).click();
  const raised = page.getByText(/^Raised: #\d+$/);
  await expect(raised).toBeVisible();
  await page.reload();
  await expect(raised.getByRole("link")).toHaveAttribute("href", repairAt);
  await expect(offer).toHaveCount(0);
  // Cancelled: the finding still needs a job, so it's offered again.
  await post(`/work-orders/${repairAt.split("/").pop()}/cancel`, {});
  await page.reload();
  await expect(offer).toHaveCount(1);
  // Someone else raises it while this page is open: their job comes back, and the page says so.
  const { follow_ups: [finding] } = await (await request.get(`${M}/work-orders/${visit.id}`)).json();
  const theirs = await post(`/work-orders/${visit.id}/follow-ups`, { key: finding.key });
  await offer.click();
  await expect(page.getByText(`#${theirs.number} was already raised for this, so no second job was made.`)).toBeVisible();
  await expect(raised).toHaveText(`Raised: #${theirs.number}`);
  await expectHealthy(page, problems, { label: "visit with a problem" });
});
