// What happens to a fit that's left: its set-up is there on the way back, by dataset, with a way to start
// again, and the dialog that asks says so; the paste box's one-click fix goes on by itself.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const LIVES = ["hours,censored", ...[312, 420, 506, 618, 702, 845, 910, 1120].map((x) => `${x},0`), "1200,1", "1200,1"].join("\n");

for (const width of [1440, 400]) {
  test(`a fit's set-up comes back with Back, and Start again clears it (${width} px)`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 850 });
    const ds = await postOk(request, "/api/datasets/paste", { name: `Set-up ${width} ${Date.now()}`, content: LIVES,
      reading: { x: "hours", c: "censored", unit: "Hours" } });
    try {
      await open(page, `/models/new?dataset=${ds.id}`);
      const lfp = page.getByRole("checkbox", { name: /Limited failure population/ });
      await page.getByRole("button", { name: /Advanced fit options/ }).click();
      await lfp.check();
      await page.getByRole("link", { name: "Non-repairable", exact: true }).first().click();
      const ask = page.getByRole("alertdialog", { name: "Leave this fit?" });
      await expect(ask).toContainText("fit the same dataset again and it's as you left it");
      await ask.getByRole("button", { name: "Leave the fit" }).click();
      await expect(page).toHaveURL(/\/models\/life$/);
      // The address moves before the page does: gone back at once, the fit was never left.
      // (Not "no Fit to data": an open dialog hides the page's headings from the query.)
      await expect(page.getByRole("heading", { level: 1 })).not.toHaveText("Fit to data");
      await page.evaluate(() => window.history.back());
      await expect(page.getByText("What you set for this dataset earlier is back.")).toBeVisible({ timeout: 20_000 });
      await expect(lfp).toBeChecked(); // its options open, not folded over it
      await page.getByRole("button", { name: "Start again" }).click();
      await expect(lfp).not.toBeChecked();
      await expect(page.getByText("What you set for this dataset earlier is back.")).toHaveCount(0);
      await open(page, `/models/new?dataset=${ds.id}`);
      await expect(page.getByRole("button", { name: /^Fit Weibull/ })).toBeVisible({ timeout: 20_000 });
      await expect(page.getByText("What you set for this dataset earlier is back.")).toHaveCount(0);
      await expectHealthy(page, problems, { label: `a fit's set-up at ${width}` });
    } finally {
      await request.delete(`/api/datasets/${ds.id}`);
    }
  });
}

test("leaving a fit that isn't saved says the browser keeps it, and Models has it", async ({ page, request, problems }) => {
  const ds = await postOk(request, "/api/datasets/paste", { name: `Left fit ${Date.now()}`, content: LIVES,
    reading: { x: "hours", c: "censored", unit: "Hours" } });
  try {
    await open(page, `/models/new?dataset=${ds.id}`);
    await page.getByRole("button", { name: /^Fit Weibull/ }).click();
    await expect(page.getByText("This fit isn't saved yet.")).toBeVisible({ timeout: 30_000 });
    await page.getByRole("link", { name: "Home", exact: true }).first().click();
    const ask = page.getByRole("alertdialog", { name: "Leave without saving this fit?" });
    await expect(ask).toContainText("This browser keeps your latest fit on the Models page");
    await ask.getByRole("button", { name: "Leave without saving" }).click();
    await expect(page).toHaveURL(/\/home$/);
    await open(page, "/models");
    await expect(page.getByText("You left a fit without saving it")).toBeVisible();
    await expectHealthy(page, problems, { label: "a fit left" });
  } finally {
    await request.delete(`/api/datasets/${ds.id}`);
  }
});

test("pasted times where only some lines have a flag: the fix goes on to the model by itself", async ({ page, request, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Paste or type", { exact: true }).first().click();
  await expect(page.getByText("give every line a second value")).toBeVisible();
  await page.getByRole("textbox").last().fill("120\n340\n560\n800 1\n900 1");
  await page.getByRole("button", { name: /^Use these values/ }).click();
  await page.getByRole("button", { name: "Add 0 (failed) to the 3 lines without a flag" }).click();
  await expect(page.getByRole("button", { name: /^Fit Weibull/ })).toBeVisible({ timeout: 20_000 });
  await expectHealthy(page, problems, { label: "a pasted list mended" });
  const sets = await (await request.get("/api/datasets")).json();
  for (const d of (sets.datasets || sets).filter((x) => /^Pasted/i.test(x.name))) await request.delete(`/api/datasets/${d.id}`);
});
