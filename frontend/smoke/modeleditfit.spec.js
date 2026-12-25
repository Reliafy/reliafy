// Edit fit on a model page (EditFitPane.jsx): a pane beside the model's tabs, never a dialog, so the
// plot and the numbers stay in view while the columns change. A refit redraws the page with the new
// numbers straight away (no reload) and the pane stays open; × closes it, asking first when there
// are changes not yet refitted. On a phone it takes the screen, with ‹ Back.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const LIVES = "hours,cycles,censored\n120,900,0\n340,2100,0\n500,2600,1\n610,3900,0\n800,4100,0\n950,5200,1\n1100,6100,0\n1300,7000,0\n";
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function fitted(request, name) {
  const ds = await postOk(request, "/api/datasets/paste", { name: `${name} lives`, content: LIVES });
  const res = await request.post("/api/models", { multipart: {
    name, distribution: "weibull", dataset_id: ds.id, x: "hours", c: "censored", unit: "hours",
  } });
  expect(res.ok()).toBeTruthy();
  return { ds, model: await res.json() };
}

async function openEditFit(page) {
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.locator(".ovm-item", { hasText: "Edit fit" }).first().click();
  const pane = page.locator(".ef-pane");
  await expect(pane).toBeVisible();
  await expect(pane.getByRole("heading", { name: /^Edit fit · / })).toBeFocused();
  await expect(page.locator(".modal, [role=dialog]")).toHaveCount(0);
  return pane;
}

for (const width of [1280, 400]) {
  test(`Edit fit refits beside the model, the numbers updating without a reload (${width} px)`, async ({ page, request, problems }) => {
    const name = `Gearbox ${Date.now()}`;
    const { ds, model } = await fitted(request, name);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, `/models/m/${model.id}`);
      const answer = page.locator(".mf-answer").first();
      await expect(answer).toContainText("B10");
      const before = await answer.innerText();
      // Marks this page load: a reload would lose it.
      await page.evaluate(() => { window.__editFitLoad = "kept"; });

      const pane = await openEditFit(page);
      // The rows are named as on the upload.
      await expect(pane).toContainText("Time to failure (x)");
      await expect(pane).toContainText("Failed or still running (c)");
      if (width > 720) {
        // Beside the plot, not over it.
        const plot = await page.locator(".mf-split-main").boundingBox();
        const box = await pane.boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(plot.x + plot.width - 1);
        await expect(page.getByRole("tab", { name: "Probability plot" })).toBeVisible();
      } else {
        await expect(pane.getByRole("button", { name: /^Back/ })).toBeVisible();
      }
      expect(await sideways(page)).toBeLessThanOrEqual(0);

      await choose(pane.getByRole("combobox", { name: "Time to failure (x)" }), "cycles");
      await pane.getByLabel("Unit of the values").fill("cycles");
      await pane.getByRole("button", { name: "Refit & update" }).click();
      await expect(pane).toContainText("Refitted. The page shows the new fit.", { timeout: 30_000 });
      await expect(answer).not.toHaveText(before);
      await expect(answer).toContainText("cycles");
      expect(await page.evaluate(() => window.__editFitLoad)).toBe("kept");
      const saved = await (await request.get(`/api/models/${model.id}`)).json();
      expect(saved.spec.mapping.x).toBe("cycles");

      // Nothing changed since the refit: it closes at once.
      await pane.getByRole("button", { name: "Close", exact: true }).click();
      await expect(pane).toHaveCount(0);

      // A change not yet refitted asks first.
      const again = await openEditFit(page);
      await choose(again.getByRole("combobox", { name: "Time to failure (x)" }), "hours");
      await again.getByRole("heading", { name: /^Edit fit · / }).focus();
      await page.keyboard.press("Escape");
      const ask = page.getByRole("dialog").or(page.getByRole("alertdialog"));
      await expect(ask).toContainText("Discard these changes?");
      await ask.getByRole("button", { name: "Keep editing" }).click();
      await expect(again).toBeVisible();
      await again.getByRole("button", { name: "Cancel" }).click();
      await page.getByRole("button", { name: "Discard the changes" }).click();
      await expect(again).toHaveCount(0);
      await expectHealthy(page, problems, { label: "Edit fit pane" });
    } finally {
      await request.delete(`/api/models/${model.id}`);
      await request.delete(`/api/datasets/${ds.id}`);
    }
  });
}

// Leaving with changes not refitted was silent (the menu, a reload, a phone's Back): the block dialog asks, and so does this.
for (const width of [1280, 400]) {
  test(`Leaving Edit fit with changes asks first, and a phone's Back closes the pane, not the page (${width} px)`, async ({ page, request }) => {
    const { ds, model } = await fitted(request, `Leaving ${Date.now()}`);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, "/models/life");
      await page.locator(`a[href="/models/m/${model.id}"]`).first().click();
      await expect(page.locator(".mf-answer").first()).toContainText("B10");
      const here = page.url();
      const goBack = () => page.evaluate(() => window.history.back());
      const asks = page.getByRole("alertdialog", { name: "Discard these changes?" });

      let pane = await openEditFit(page);
      if (width < 720) {
        await goBack();
        await expect(pane).toHaveCount(0);
        expect(page.url()).toBe(here);
        pane = await openEditFit(page);
      }
      await pane.getByLabel("Unit of the values").fill("cycles");
      await goBack();
      await expect(asks).toBeVisible();
      expect(page.url()).toBe(here);
      await page.getByRole("button", { name: "Keep editing" }).click();
      await expect(pane.getByLabel("Unit of the values")).toHaveValue("cycles");
      if (width > 720) {
        await page.getByRole("link", { name: "Reports", exact: true }).first().click();
        await expect(asks).toBeVisible();
        await page.getByRole("button", { name: "Keep editing" }).click();
      }
      await goBack();
      await page.getByRole("button", { name: "Discard the changes" }).click();
      await expect(pane).toHaveCount(0);
      if (width < 720) expect(page.url()).toBe(here);
      else await expect(page).toHaveURL(/\/models\/life/);
    } finally {
      await request.delete(`/api/models/${model.id}`);
      await request.delete(`/api/datasets/${ds.id}`);
    }
  });
}

test("Rename gives the focus back to the ⋯ button it came from", async ({ page, request }) => {
  const { ds, model } = await fitted(request, `Renamed ${Date.now()}`);
  try {
    await open(page, `/models/m/${model.id}`);
    await page.getByRole("button", { name: "More actions" }).first().click();
    await page.locator(".ovm-item", { hasText: /^Rename/ }).first().click();
    await expect(page.getByRole("dialog").getByRole("textbox")).toBeFocused();
    await page.getByRole("dialog").getByRole("textbox").fill("Seal life, second batch");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Seal life, second batch");
    await expect(page.getByRole("button", { name: "More actions" }).first()).toBeFocused();
  } finally {
    await request.delete(`/api/models/${model.id}`);
    await request.delete(`/api/datasets/${ds.id}`);
  }
});
