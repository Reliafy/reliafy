// A maintenance plan changed through a draft: started on the asset's plan, a task's interval changed in it,
// looked at, and issued. The plan stays as it was until then. At desktop width and on a phone.
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

for (const width of [1280, 400]) {
  test(`a draft is started, filled and issued at ${width} px`, async ({ page, request, problems }) => {
    const tag = `${width}-${Date.now() % 1000000}`;
    const pump = await postOk(request, "/api/maintenance/positions", { name: `Smoke plan pump ${tag}` });
    const task = await postOk(request, `/api/maintenance/positions/${pump.id}/tasks`, { name: `Grease ${tag}`, interval: 2, unit: "weeks", start_date: "2026-01-05" });
    const plan = await postOk(request, "/api/maintenance/plans", { subject_id: pump.id, name: `Smoke plan ${tag}` });
    const everyNow = async () => {
      const read = await (await request.get(`/api/maintenance/plans/on/${pump.id}`)).json();
      return read.tasks.find((t) => t.id === task.id).every;
    };
    const was = await everyNow();
    await page.setViewportSize({ width, height: 900 });
    const fits = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);

    await open(page, `/maintenance/plans/${pump.id}`);
    await expect(page.getByRole("heading", { name: `Smoke plan ${tag}`, level: 1 })).toBeVisible();
    await fits();
    await page.getByRole("button", { name: "Start a draft" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("What it's for").fill(`Grease less often ${tag}`);
    await dialog.getByRole("button", { name: "Start the draft" }).click();
    await expect(page.getByText(/Nothing in it yet/)).toBeVisible();

    // The change goes in the draft, not on the plan.
    await page.getByRole("button", { name: `Actions for Grease ${tag}` }).click();
    await page.getByRole("menuitem", { name: "Change it…" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("spinbutton").first().fill("4");
    const counts = dialog.getByRole("group", { name: "The next one counts from" });
    await expect(counts.getByRole("radio", { name: "The day it was done" })).toHaveAttribute("aria-checked", "true");
    await counts.getByRole("radio", { name: "The plan's dates" }).click();
    await shot(page, `draft-change-${width}`);
    await dialog.getByRole("button", { name: "Add to the draft" }).click();
    await expect(page.getByText(/1 change in it so far/)).toBeVisible();
    expect(await everyNow()).toBe(was);

    // What it does, then issued as the plan's first version.
    await page.getByRole("button", { name: /^Review draft/ }).click();
    await expect(page.getByRole("heading", { name: "The next 12 months" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("heading", { name: /^Tasks that move/ })).toBeVisible();
    await expect(page.getByText("every 4 weeks, was every 2 weeks; the next one counts from the plan's dates", { exact: true })).toBeVisible();
    await fits();
    await shot(page, `draft-review-${width}`);
    await page.getByRole("button", { name: "Issue…" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel(/^Note/).fill("Agreed on the smoke test");
    await dialog.getByRole("button", { name: "Issue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Issued" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("link", { name: "Version 1" })).toBeVisible();
    expect(await everyNow()).not.toBe(was);
    // The plan's Versions tab: from which draft, with what note, and that nobody had to approve it.
    await page.getByRole("link", { name: "Version 1" }).click();
    await page.getByRole("tab", { name: "Versions" }).click();
    const row = page.locator(".plan-versions tbody tr").first();
    await expect(row).toContainText("Agreed on the smoke test");
    await expect(row.getByRole("link", { name: /^Draft \d+: / })).toBeVisible();
    await expect(row).toContainText("Not needed");
    await fits();
    await shot(page, `versions-${width}`);
    const after = await (await request.get(`/api/maintenance/tasks/${task.id}/lsa`)).json();
    expect(after.task.counts_from.value).toBe("plan");
    await expectHealthy(page, problems, { label: `issued draft at ${width} px` });
    await postOk(request, `/api/maintenance/plans/${plan.id}/retire`, { reason: "smoke test" });
    await postOk(request, `/api/maintenance/positions/${pump.id}/retire`, { reason: "smoke test" });
  });
}
