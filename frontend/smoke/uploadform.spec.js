// The upload form every fit and the Data section share: a date picked as the time says what to work
// out instead, in view and first in the footer; and at the Free plan's limit of saved
// datasets each fit's source step says so before a file is picked.
import { test, expect, open, expectHealthy } from "./health.js";

const csv = (name, text) => ({ name, mimeType: "text/csv", buffer: Buffer.from(text) });
const DATED = csv("failures.csv", "Item,Failure date,Work order\n"
  + ["2024-02-26", "2024-07-20", "2024-08-21", "2024-11-14"].map((d, i) => `K-101,${d},WO-${40210 + i}`).join("\n"));

for (const width of [1440, 400]) {
  test(`a date picked as the time says what to do now, in view at ${width} px`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height: 850 });
    await open(page, "/models/new?mode=data");
    await page.getByText("Upload a file", { exact: true }).first().click();
    await page.locator('input[type="file"]').first().setInputFiles(DATED);
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "x", exact: true }).click({ timeout: 20_000 });
    await page.getByRole("option", { name: "Failure date" }).click();
    // Beside the column, whole, and scrolled to; the footer names it before asking for the next column.
    const note = dialog.locator(".xcn-issue", { hasText: "holds dates" });
    await expect(note).toContainText("Reliafy needs the time from fitting to failure");
    await expect(note).toBeInViewport({ ratio: 0.9 });
    await expect(dialog.getByText("“Failure date” holds dates, not numbers (beside x; 1 more note above).")).toBeVisible();
    // The preview calls it a date, as the note does.
    await expect(dialog.getByRole("columnheader", { name: /Failure date/ })).toContainText("date");
    await expect(dialog.getByRole("columnheader", { name: /Work order/ })).toContainText("text");
    await expectHealthy(page, problems, { label: `a date as the time at ${width}` });
  });
}

// Each fit that saves an upload as a dataset, and how to reach its source step.
const FITS = [
  ["/models/new?mode=data"],
  ["/models/recurrent/new", "Fit to event data"],
  ["/models/alt/new"],
  ["/models/degradation/new"],
];

// The Free plan with ``used`` of its three datasets saved.
async function freePlan(page, used) {
  await page.route("**/api/config", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), billing: true } });
  });
  await page.route("**/api/billing", (route) => route.fulfill({ json: {
    billing_enabled: true, admin: false, plan: "free", plan_caps: { datasets: 3 }, caps: { datasets: 3 }, usage: { datasets: used },
  } }));
}
const LIMIT = "You've reached the free-plan limit of 3 saved datasets.";

async function uploadStep(page, [path, first]) {
  await open(page, path);
  if (first) await page.getByText(first, { exact: true }).first().click();
  await page.getByText("Upload a file", { exact: true }).first().click();
  await expect(page.locator(".dropzone")).toBeVisible();
}

for (const fit of FITS) {
  test(`${fit[0]} says the datasets are used up before a file is picked`, async ({ page, problems }) => {
    await freePlan(page, 3);
    await uploadStep(page, fit);
    const notice = page.locator(".pro-prompt", { hasText: LIMIT });
    await expect(notice).toContainText("You can still fit a dataset under Saved data.");
    await expect(notice.getByRole("link", { name: "your datasets" })).toHaveAttribute("href", "/data");
    await expectHealthy(page, problems, { label: `${fit[0]} at the limit` });
  });
}

test("the condition and life page's upload dialog says it too, and under the limit nothing does", async ({ page, problems }) => {
  await freePlan(page, 3);
  await open(page, "/models/joint/new");
  await page.getByRole("button", { name: "Upload or paste a new dataset…" }).click();
  await expect(page.getByRole("dialog").locator(".pro-prompt", { hasText: LIMIT })).toBeVisible();
  await page.unrouteAll({ behavior: "wait" });
  await freePlan(page, 2);
  await uploadStep(page, FITS[0]);
  await expect(page.locator(".pro-prompt")).toHaveCount(0);
  await expectHealthy(page, problems, { label: "under the limit" });
});
