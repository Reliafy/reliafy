// A job's record: who closed it and what happened on it, and a wrong close put right: what was done, the day, the
// notes, or the job opened again; and what's in the way when something recorded since rests on it.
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

// A pump that went in 400 days ago, and a job on it closed 20 days ago as replaced.
async function closedJob(request, title = "Pump leaking") {
  const tag = `r${Date.now() % 10_000_000}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const get = async (path) => (await request.get(`${M}${path}`)).json();
  const pump = await post("/positions", { name: `Pump ${tag}` });
  await post(`/positions/${pump.id}/fit`, { new_item: { name: `Unit A ${tag}` }, on: daysAgo(400) });
  const seal = await post(`/positions/${pump.id}/failure-modes`, { text: "Seal worn" });
  const w = await post("/work-orders", { position_id: pump.id, title: `${title} ${tag}`, type: "corrective", notes: "Drip under the pump" });
  await post(`/work-orders/${w.id}/close`, {
    on: daysAgo(20), notes: "All done",
    actions: [{ kind: "replace", reason: "failure", failure_mode_id: seal.id, new_item: { name: `Unit B ${tag}` } }],
  });
  return { tag, post, get, pump, seal, w };
}

// Open the dialog from the job's menu.
async function correct(page, w) {
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Correct this close…" }).click();
  const form = page.getByRole("dialog", { name: `Correct the close of #${w.number}` });
  await expect(form.getByLabel("Why")).toBeVisible();
  return form;
}

for (const width of [1280, 400]) {
  test(`a job closed as replaced is put right as repaired, at ${width} px`, async ({ page, request, problems }) => {
    const x = await closedJob(request);
    await page.setViewportSize({ width, height: 900 });
    await open(page, jobPath(x.w));
    const form = await correct(page, x.w);
    await expect(form.getByLabel("Closing notes")).toHaveValue("All done");
    await expect(form.getByText("Nothing is different yet.")).toBeVisible();
    await choose(form.getByLabel("What was done", { exact: true }), "repair");
    await expect(form.getByText("Say why, for the job's history.")).toBeVisible();
    await form.getByLabel("Why").fill("The seal was changed, not the pump");
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `correct-close-${width}`);
    await form.getByRole("button", { name: "Correct the close" }).click();
    await expect(form).toHaveCount(0);
    await expect(page.getByText(/^Close corrected .*: it was repaired, not replaced\. Why: The seal was changed, not the pump\.$/)).toBeVisible();
    await expect(page.getByText(`Unit B ${x.tag}, recorded as fitted when it wasn't, is retired.`)).toBeVisible();
    expect((await x.get(`/positions/${x.pump.id}`)).fitted.item.name).toBe(`Unit A ${x.tag}`);

    await page.getByRole("button", { name: "History", exact: true }).click();
    const rows = page.getByRole("table").filter({ hasText: "What" }).last().locator("tbody tr");
    await expect(rows).toHaveCount(3);
    await expect(rows.nth(0)).toContainText("Close corrected: it was repaired, not replaced");
    await expect(rows.nth(1)).toContainText(`Replaced Unit A ${x.tag} with Unit B ${x.tag}: Seal worn`);
    await expect(rows.nth(2)).toContainText("Raised");
    await rows.nth(0).scrollIntoViewIfNeeded();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `history-${width}`);
    await page.evaluate(() => window.scrollTo(0, 0));
    await shot(page, `closed-job-${width}`, { fullPage: true });
    await expectHealthy(page, problems);
  });
}

test("a job closed by mistake is opened again, and closed as any other", async ({ page, request, problems }) => {
  const x = await closedJob(request, "The wrong pump");
  await open(page, jobPath(x.w));
  const form = await correct(page, x.w);
  await form.getByRole("radio", { name: "It isn't done: open it again" }).click();
  await expect(form).toContainText("Everything recorded when it was closed is undone");
  await form.getByLabel("Why").fill("It was the pump next to it");
  await shot(page, "open-again-1280");
  await form.getByRole("button", { name: "Open it again" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.getByText(/^Closed by mistake, and opened again .* Why: It was the pump next to it\.$/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Close it" })).toBeVisible();
  expect((await x.get(`/work-orders/${x.w.id}`)).status).toBe("open");
  await expectHealthy(page, problems);
});

for (const width of [1280, 400]) {
  test(`a later job on what it fitted is in the way, and its notes can still be changed, at ${width} px`, async ({ page, request, problems }) => {
    const x = await closedJob(request);
    const later = await x.post("/work-orders", { position_id: x.pump.id, title: `Again ${x.tag}`, type: "corrective" });
    await x.post(`/work-orders/${later.id}/close`, { on: daysAgo(5), actions: [{ kind: "replace", reason: "failure", new_item: { name: `Unit C ${x.tag}` } }] });
    await page.setViewportSize({ width, height: 900 });
    await open(page, jobPath(x.w));
    const form = await correct(page, x.w);
    await expect(form).toContainText("Only the closing notes can be changed now");
    await expect(form).toContainText(`Unit B ${x.tag}, which it fitted, came out again on`);
    await expect(form.getByRole("link", { name: `Go to #${later.number}` })).toHaveAttribute("href", jobPath(later));
    await expect(form.getByLabel("What was done", { exact: true })).toHaveCount(0);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `in-the-way-${width}`);
    await form.getByLabel("Closing notes").fill("All done. The old unit is at the workshop.");
    await form.getByLabel("Why").fill("Said where it went");
    await form.getByRole("button", { name: "Correct the close" }).click();
    await expect(page.getByText(/^Close corrected .*: the closing notes were put right\. Why: Said where it went\.$/)).toBeVisible();
    await expectHealthy(page, problems);
  });
}
