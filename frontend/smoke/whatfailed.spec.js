// What failed, said on a job that has closed: named where it wasn't, changed where it was wrong, a replacement put
// back to planned, a job closed with nothing recorded, and Performance's list of repairs that named none.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const daysAgo = (n) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const shot = async (page, name, opts = {}) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, ...opts }); };
const jobPath = (w) => `/maintenance/work-orders/${w.id}`;
// The access answer after a Pro plan has ended (backend/maintenance/access.py): everything to read, nothing to change.
const ENDED = {
  allowed: true, tree: true, graph: false, edit: false, edit_tree: true, keep_reports: true, code: "maintenance_ended",
  why: "Your Pro plan has ended. Everything is kept.", pro: true, work_orders: true,
};

// A line with a pump, its coupling inside it; the pump has two failure modes, and somebody's work on it.
async function line(request) {
  const tag = `w${Date.now() % 10_000_000}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const top = await post("/positions", { name: `Line ${tag}` });
  const pump = await post("/positions", { name: `Pump ${tag}`, parent_id: top.id });
  await post(`/positions/${pump.id}/fit`, { new_item: { name: `Unit ${tag}` }, on: daysAgo(400) });
  const mode = (text) => post(`/positions/${pump.id}/failure-modes`, { text });
  const [seal, worn] = [await mode("Seal leaking"), await mode("Bearing worn")];
  const job = async (title, on, actions, more = {}) => {
    const w = await post("/work-orders", { position_id: pump.id, title: `${title} ${tag}`, type: "corrective", opened: on, ...more });
    return post(`/work-orders/${w.id}/close`, { on, actions });
  };
  return { tag, post, top, pump, seal, worn, job };
}

for (const width of [1280, 400]) {
  test(`what failed is named on a closed job, then changed, at ${width} px`, async ({ page, request, problems }) => {
    const x = await line(request);
    const w = await x.job("Pump noisy", daysAgo(20), [{ kind: "repair", notes: "New seal fitted" }]);
    await page.setViewportSize({ width, height: 900 });
    await open(page, jobPath(w));
    await page.getByRole("button", { name: "Say what failed" }).scrollIntoViewIfNeeded();
    await shot(page, `closed-job-${width}`);
    await page.getByRole("button", { name: "Say what failed" }).click();
    const form = page.getByRole("dialog", { name: `What failed: #${w.number}` });
    await expect(form).toContainText(`Repaired it on Pump ${x.tag}`);
    await expect(form.getByText("Choose the failure mode.")).toBeVisible();
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await choose(form.getByLabel("Failure mode"), { label: "Seal leaking" });
    await shot(page, `say-what-failed-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toHaveCount(0);
    await expect(page.getByText(/^Said.* on .*: Seal leaking\. The job was closed without it\.$/)).toBeVisible();

    // It was the bearing after all; the job keeps what it said.
    await page.getByRole("button", { name: "Change what failed: Seal leaking" }).click();
    await expect(form.getByText("It says that already.")).toBeVisible();
    await choose(form.getByLabel("Failure mode"), { label: "Bearing worn" });
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(/^Changed.*, from Seal leaking to Bearing worn\.$/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Change what failed: Bearing worn" })).toBeVisible();
    await page.getByRole("button", { name: /^Change what failed/ }).scrollIntoViewIfNeeded();
    await shot(page, `changed-${width}`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems);
  });
}

test("a replacement that failed after all, and the life model fitted to what it said before", async ({ page, request, problems }) => {
  const x = await line(request);
  const swap = (n, on) => x.job(`Bearing ${n}`, daysAgo(on), [{ kind: "replace", position_id: x.pump.id, reason: "failure", failure_mode_id: x.worn.id,
                                                                new_item: { name: `Unit ${n} ${x.tag}` } }]);
  for (const [n, on] of [[2, 300], [3, 220], [4, 130]]) await swap(n, on);
  const last = await swap(5, 60);
  await x.post(`/positions/${x.pump.id}/models`, { fit: true, distribution: "weibull", failure_mode_ids: [x.worn.id] });
  await open(page, jobPath(last));
  await page.getByRole("button", { name: "Change what failed: Bearing worn" }).click();
  const form = page.getByRole("dialog", { name: `What failed: #${last.number}` });
  await expect(form.getByLabel("Which way did it fail?")).toBeVisible();
  await choose(form.getByLabel("Did it fail?", { exact: true }), "no");
  await expect(form.getByLabel("Which way did it fail?")).toHaveCount(0);
  await shot(page, "replacement-1280");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/^Changed.*, from Bearing worn to a planned replacement\.$/)).toBeVisible();
  const old = page.locator(".callout").filter({ hasText: "A life model is out of date" });
  await expect(old).toContainText("now 3 failures");
  await expect(old.getByRole("link")).toHaveAttribute("href", new RegExp(`sel=${x.pump.id}&tab=models`));
  await shot(page, "out-of-date-1280", { fullPage: true });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, jobPath(last));
  await old.scrollIntoViewIfNeeded();
  await shot(page, "out-of-date-400");
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  // It failed, and which way isn't known.
  await page.getByRole("button", { name: "Say what failed" }).click();
  await expect(form.getByLabel("Did it fail?", { exact: true })).toHaveAttribute("data-value", "yes");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/^Changed.*, from a planned replacement to a failure \(mode not known\)\.$/)).toBeVisible();
  await expectHealthy(page, problems);
});

test("a job closed with nothing recorded, on one of the assets it covers", async ({ page, request, problems }) => {
  const x = await line(request);
  const inside = await x.post("/positions", { name: `Coupling ${x.tag}`, parent_id: x.pump.id });
  const w = await x.job("Coupling slipping", daysAgo(12), []);
  await open(page, jobPath(w));
  await page.getByRole("button", { name: "Say what failed" }).scrollIntoViewIfNeeded();
  await shot(page, "nothing-recorded-job-1280");
  await page.getByRole("button", { name: "Say what failed" }).click();
  const form = page.getByRole("dialog", { name: `What failed: #${w.number}` });
  await expect(form).toContainText("closed on");
  await choose(form.getByLabel("On", { exact: true }), inside.id);
  await choose(form.getByLabel("Failure mode"), "new");
  await form.getByRole("textbox").fill("Element torn");
  await shot(page, "nothing-recorded-1280");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/: Element torn\. The job was closed with nothing recorded\.$/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Change what failed: Element torn" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Say what failed" })).toHaveCount(0);
  const modes = (await (await request.get(`${M}/positions/${inside.id}`)).json()).failure_modes;
  expect(modes.map((m) => m.text)).toEqual(["Element torn"]);
  await expectHealthy(page, problems);
});

test("Performance's list of repairs that named no failure mode opens each asking for it", async ({ page, request, problems }) => {
  const x = await line(request);
  const w = await x.job("Pump noisy", daysAgo(5), [{ kind: "repair" }]);
  const at = `/maintenance/performance?from=${daysAgo(10)}&to=${daysAgo(1)}&at=position:${x.top.id}`;
  await open(page, at);
  const up = page.getByTestId("perf-availability");
  await expect(up).toContainText("1 repair named no failure mode, so it isn't counted as a failure here.");
  await expect(up.getByRole("table")).toHaveCount(0); // nothing stopped and nothing counted: only that is said
  if (SHOTS) await up.screenshot({ path: `${SHOTS}/only-unnamed-1280.png` });
  await up.getByRole("link", { name: "1 repair", exact: true }).click();
  await page.getByRole("link", { name: new RegExp(`Pump noisy ${x.tag}`) }).click();
  const form = page.getByRole("dialog", { name: `What failed: #${w.number}` });
  await choose(form.getByLabel("Failure mode"), { label: "Seal leaking" });
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`${jobPath(w)}$`)); // asked once: Back and a reload don't ask again
  await open(page, at);
  await expect(up).toContainText("1 failure");
  await expect(up).not.toContainText("named no failure mode");
  await expectHealthy(page, problems);
});

test("somebody who can only look isn't asked", async ({ page, request }) => {
  const x = await line(request);
  const w = await x.job("Pump noisy", daysAgo(5), [{ kind: "repair" }]);
  const job = await (await request.get(`${M}/work-orders/${w.id}`)).json();
  await page.route("**/api/me/bootstrap", async (route) => {
    const got = await route.fetch();
    const body = await got.json();
    body.parts.maintenance_access = ENDED;
    await route.fulfill({ response: got, json: body });
  });
  await page.route("**/api/maintenance/access", (route) => route.fulfill({ json: ENDED }));
  await open(page, `${jobPath(w)}?failed=${job.actions[0].id}`);
  await expect(page.getByRole("heading", { name: "What was done" })).toBeVisible();
  await expect(page.getByText("Repaired it").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Say what failed" })).toHaveCount(0);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
