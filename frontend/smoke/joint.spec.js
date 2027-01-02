// Condition and life: a fleet's two files uploaded together, and its running units ranked over a stretch of
// the reader's own.
import { readFileSync } from "node:fs";
import { expect, expectHealthy, open, test } from "./health.js";

const FEED = "/models/joint/sample-joint-feed-pumps";

// Twelve gearboxes' lives and their readings, uploaded together; ``late`` adds a reading 400 h past GB-01's life.
async function uploadFleet(page, late = false) {
  const lives = ["gearbox,hours,status"];
  const reads = ["gearbox,hours,vibration", ...(late ? ["GB-01,3537,14"] : [])];
  for (let i = 1; i <= 12; i += 1) {
    const id = `GB-${String(i).padStart(2, "0")}`;
    lives.push(`${id},${3000 + 137 * i},${i % 3 ? "failed" : "running"}`);
    for (const t of [500, 1500, 2500]) reads.push(`${id},${t},${(10 + i + t / 200).toFixed(1)}`);
  }
  await open(page, "/models/joint/new");
  await page.getByRole("button", { name: /Upload or paste a new dataset/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("input[type=file]").first().setInputFiles({ name: "lives.csv", mimeType: "text/csv", buffer: Buffer.from(lives.join("\n")) });
  await expect(dialog.getByText("Time to failure").first()).toBeVisible({ timeout: 20_000 });
  await dialog.locator(".ds-meas input[type=file]").setInputFiles({ name: "readings.csv", mimeType: "text/csv", buffer: Buffer.from(reads.join("\n")) });
  await expect(dialog.getByText("which item (unit, pump, tag) each row belongs to")).toBeVisible();
  await dialog.getByRole("button", { name: /Create dataset/ }).click();
  await expect(page.getByRole("button", { name: /^Fit model/ })).toBeEnabled({ timeout: 20_000 });
}

test("two files of one fleet: the id is read as the item, so the next page asks for nothing", async ({ page, problems }) => {
  await uploadFleet(page);
  await expect(page.getByText(/Pick a column for/)).toHaveCount(0);
  await expectHealthy(page, problems);
});

test("a reading after its unit's age is left out in one press, and put back", async ({ page, problems }) => {
  await uploadFleet(page, true);
  const refused = page.waitForResponse((r) => r.url().includes("/api/joint/check") && r.status() === 422);
  await page.getByRole("button", { name: "Check data" }).click();
  await refused;
  await expect(page.getByText(/GB-01 \(a reading at 3537, its age is 3137\)/)).toBeVisible();
  await page.getByRole("button", { name: "Leave those readings out" }).click();
  await expect(page.getByText(/1 reading\(s\) after their unit's age left out: GB-01/)).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Put them back" }).click();
  await expect(page.getByRole("button", { name: "Leave those readings out" })).toBeVisible();
  // The browser logs the two refusals.
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422/.test(x)));
  await expectHealthy(page, problems, { label: "late readings left out" });
});

test("running units ranked over a stretch of your own, and a unit looked at the same way", async ({ page, problems }) => {
  await open(page, FEED);
  const card = page.locator(".mf-joint-risk > .mf-scroll-card");
  await expect(card.getByText(/highest chance of failing in the next \d+ days first/)).toBeVisible();
  const own = page.getByLabel("or in the next");
  await own.fill("45");
  await own.press("Enter");
  await expect(card.getByText("highest chance of failing in the next 45 days first")).toBeVisible({ timeout: 30_000 });
  await expect(card.getByRole("columnheader", { name: "Fails in next 45 days" })).toBeVisible();
  await expect(card.getByRole("columnheader", { name: /^Fails in next/ })).toHaveCount(1);
  await expect(page.locator(".joint-unit-sum").getByRole("row", { name: /^45 days / })).toContainText("%");
  // The line under the name goes by the same stretch.
  await expect(page.getByText(/highest risk: unit \S+, .* in the next 45 days/)).toBeVisible();
  // Back to one of the usual three.
  await card.getByRole("radio", { name: "30 days" }).click();
  await expect(own).toHaveValue("");
  await expect(card.getByRole("columnheader", { name: /^Fails in next/ })).toHaveCount(3);
  // The ranking has the height: more units than two in view.
  expect((await card.boundingBox()).height).toBeGreaterThan(350);
  // Every stretch in the download, whatever the page shows.
  const [file] = await Promise.all([page.waitForEvent("download"), card.getByRole("button", { name: /running units as CSV/ }).click()]);
  expect((readFileSync(await file.path(), "utf8").split("\n")[0].match(/Chance of failing in the next/g) || []).length).toBe(3);
  await page.setViewportSize({ width: 400, height: 850 });
  await expect(card.getByRole("columnheader", { name: /^Fails in next/ })).toHaveCount(1);
  // The life left is in view too, its unit in the heading.
  const left = await card.getByRole("columnheader", { name: "Median life left (days)" }).boundingBox();
  const frame = await card.boundingBox();
  expect(left.x + left.width).toBeLessThanOrEqual(frame.x + frame.width + 1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems);
});

test("a unit entered at an earlier age says what the model was fitted to, and the ? opens this model's guide", async ({ page, problems }) => {
  await open(page, `${FEED}?tab=calc`);
  await page.getByLabel(/^Age now/).fill("40");
  await page.getByLabel(/^Readings so far/).fill("0 2.1\n20 2.6");
  await page.getByRole("button", { name: "Predict" }).click();
  await expect(page.getByText(/^Fitted to data up to [\d,.]+ days\. For what was known at this age/)).toBeVisible({ timeout: 30_000 });
  await page.getByLabel(/^Age now/).fill("100000");
  await page.getByLabel(/^Readings so far/).fill("");
  await page.getByRole("button", { name: "Predict" }).click();
  await expect(page.getByText(/^Fitted to data up to/)).toHaveCount(0, { timeout: 30_000 });
  await page.getByRole("button", { name: /^(Help|Guides)/ }).first().click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: /condition/i }).first()).toBeVisible();
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422/.test(x)));
  await expectHealthy(page, problems, { label: "an earlier age" });
});
