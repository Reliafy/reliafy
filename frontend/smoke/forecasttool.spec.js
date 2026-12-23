// The quick forecast tool (Decisions › Forecasts: Spares, Hours and Cost forecast; redesigned Nov 2026 after
// Derryn's "this screen doesn't look very good. Also there is no calculate button!"). One inputs card on a
// grid, Calculate at the end of the inputs, on the left; results only after Calculate, marked stale when the inputs change; nothing
// blocks silently: Calculate says what's missing beside the field and goes there. Three views share the
// inputs and the result. At 400 px the fields stack and nothing scrolls sideways.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy } from "./health.js";
import { choose } from "./select.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const label = (page, text) => page.getByLabel(text, { exact: true });

for (const width of [1440, 400]) {
  test(`typed parameters: blocked, then Calculate, then stale (${width} px)`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height: 1000 });
    await open(page, "/forecasts/spares");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Spares forecast");
    await expect(page.getByText("Set the inputs and press")).toBeVisible();
    const calc = page.getByRole("button", { name: /^Calculate( again)?$/ });
    await expect(calc).toBeEnabled();
    // Nothing filled in: Calculate says what's missing beside the fields, and goes to the first.
    await calc.click();
    const life = page.locator("#ft-life");
    await expect(life).toContainText("Pick a saved model, or type the distribution's parameters.");
    await expect(page.locator(".field.has-error", { hasText: "Age now" })).toContainText("Enter how old it is now");
    await shot(page, `after-blocked-${width}`);
    // The owner's case: Weibull scale 100, shape 2.2, 23 old, in the default unit (hours).
    await life.getByRole("radio", { name: "Type parameters" }).click();
    await label(page, "Scale η (hours)").fill("100");
    await label(page, "Shape β").fill("2.2");
    await label(page, "Age now").fill("23");
    await expect(page.getByRole("combobox", { name: "Unit", exact: true })).toHaveAttribute("data-value", "hours");
    await calc.click();
    const answer = page.locator(".ft-result .result-summary").first();
    // Labelled: "Expected spares 99 · 91–107 · 90% two-sided", no auto-name.
    await expect(answer.locator(".stat", { hasText: "Expected spares" })).toContainText(/99\d+–\d+ · 90% two-sided/, { timeout: 30_000 });
    // One line would only say the tiles again: it's folded.
    await page.getByRole("button", { name: "How it's counted" }).click();
    await expect(page.locator(".ft-lines")).toContainText("The part: failures");
    await expect(page.locator(".ft-result")).toContainText("Enter a lead time above for how many to hold.");
    // When next is folded like By month; at about 8 a month it's said per month, not spare by spare.
    const next = page.locator(".rs-details", { hasText: "When next" });
    const nextFold = next.getByRole("button", { name: "When next" });
    await expect(nextFold).toHaveAttribute("aria-expanded", "false");
    await nextFold.click();
    await expect(next).toContainText(/About \d+ a month/);
    await shot(page, `after-typed-${width}`);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    // An input changes: the answer stays, marked stale, until Calculate again (Enter in a field calculates).
    await label(page, "Age now").fill("50");
    await expect(page.getByRole("button", { name: "Calculate again", exact: true })).toBeVisible();
    await expect(page.locator(".ft-result")).toContainText("Inputs changed: Calculate again to update this answer.");
    await label(page, "Age now").press("Enter");
    await expect(page.getByRole("button", { name: "Calculate", exact: true })).toBeVisible({ timeout: 30_000 });
    // Another view: the same inputs and the same result, shown for that view.
    await page.getByRole("radiogroup", { name: "Show" }).getByRole("radio", { name: "Costs" }).click();
    await expect(page).toHaveURL(/\/forecasts\/costs$/);
    await expect(label(page, "Age now")).toHaveValue("50");
    await expect(answer).toContainText("No costs given");
    await expectHealthy(page, problems, { label: `forecast tool typed ${width}` });
  });

  test(`a saved model and work on a schedule (${width} px)`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height: 1000 });
    await open(page, "/forecasts/costs");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Cost forecast");
    const calc = page.getByRole("button", { name: /^Calculate( again)?$/ });
    // Work on a schedule alone: no model needed.
    await choose(page.getByRole("combobox", { name: "Running" }), "week");
    await label(page, "Hours a week").fill("12");
    await label(page, "What's done").fill("Grease deck spindles");
    await label(page, "Every").fill("50");
    await page.getByLabel(/^Cost each time/).first().fill("18");
    await calc.click();
    const answer = page.locator(".ft-result .result-summary").first();
    await expect(answer.locator(".stat", { hasText: "Expected cost" })).toContainText("$216", { timeout: 30_000 });
    await expect(answer.locator(".stat", { hasText: "Times done" })).toContainText("12");
    await shot(page, `after-schedule-${width}`);
    // Add a part that fails, from a saved model: its unit comes with it, read-only.
    await page.getByRole("button", { name: "Add a part that fails" }).click();
    await page.getByRole("combobox", { name: "Model" }).click();
    await page.getByRole("option", { name: /^Bearing life — Weibull/ }).click();
    await expect(page.locator(".ft-fixed")).toContainText("(the model's)");
    await label(page, "Age now").fill("500");
    await page.getByLabel(/^Cost if it fails/).first().fill("900");
    await calc.click();
    await expect(answer).toContainText("Failures expected", { timeout: 30_000 });
    await expect(page.locator(".ft-lines")).toContainText("failures");
    await shot(page, `after-saved-${width}`);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
    // Supporting work: its worth, and the what-if "not done".
    await choose(page.getByRole("combobox", { name: "What it does to the part" }), "supports");
    await label(page, "If it isn't done: failure rate ×").fill("2");
    await choose(page.getByRole("combobox", { name: "What if it's" }), "drop");
    await calc.click();
    await expect(page.locator(".ft-worth")).toContainText("Failures avoided if done:", { timeout: 30_000 });
    await expect(page.locator(".ft-whatif-line")).toContainText("Not done:");
    await expectHealthy(page, problems, { label: `forecast tool saved ${width}` });
  });
}

for (const width of [1440, 400]) {
  test(`a constant rate asks for no age, and a repairable part for its turnaround (${width} px)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await open(page, "/forecasts/spares");
    await label(page, "Units").fill("4");
    const life = page.locator("#ft-life");
    await life.getByRole("radio", { name: "Type parameters" }).click();
    // A plain MTBF is one press from the distribution.
    await life.getByRole("button", { name: "Only have an MTBF?" }).click();
    await expect(life.getByRole("combobox", { name: "Distribution" })).toHaveAttribute("data-value", "exponential");
    await life.getByRole("textbox").first().fill("6000");
    await expect(page.locator(".field", { hasText: "Age now" })).toContainText("Makes no difference at a constant failure rate.");
    // The stock question is on the form, and Calculate says what it's missing.
    await page.getByRole("checkbox", { name: /Repairable/ }).check();
    await expect(label(page, "Lead time")).toHaveCount(0);
    await page.getByRole("button", { name: "Calculate", exact: true }).click();
    await expect(page.locator(".field.has-error", { hasText: "Repair turnaround" })).toContainText("Enter how long a repair takes.");
    await label(page, "Repair turnaround").fill("30");
    await page.getByRole("button", { name: "Calculate", exact: true }).click();
    const card = page.getByTestId("fleet-spares");
    await expect(card.locator(".stat", { hasText: "Pool" })).toContainText("2", { timeout: 30_000 });
    // The answer is brought into view under the form, with the chance at each stock drawn.
    await expect(card.locator(".stat", { hasText: "Pool" })).toBeInViewport();
    await expect(card.locator(".js-plotly-plot")).toBeVisible({ timeout: 30_000 });
    // Small chances are shown, so one more spare can be told from the next.
    await expect(card).toContainText(/running out over the repair turnaround is\s*1\.\d%/);
    await shot(page, `after-constant-rate-${width}`);
    if (width <= 400) expect(await sideways(page)).toBeLessThanOrEqual(0);
  });
}

test("a lead time keeps its own unit when the window's changes", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await open(page, "/forecasts/spares");
  const life = page.locator("#ft-life");
  await life.getByRole("radio", { name: "Type parameters" }).click();
  await life.getByRole("combobox", { name: "Distribution" }).click();
  await page.getByRole("option", { name: /^Exponential/ }).first().click();
  await life.getByRole("textbox").first().fill("6000");
  await label(page, "Lead time").fill("20");
  await expect(page.getByRole("combobox", { name: "Lead time unit" })).toHaveAttribute("data-value", "weeks");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  const card = page.getByTestId("fleet-spares");
  const again = page.getByRole("button", { name: "Calculate again", exact: true });
  // 20 weeks at 24 h a day is 3,360 h: 0.56 failures expected, so 2 held (98% enough), in either window.
  const hold = card.locator(".stat", { hasText: "Hold" }).first();
  await expect(hold).toContainText("2", { timeout: 30_000 });
  await choose(page.getByRole("combobox", { name: "Unit of the window" }), "days");
  await again.click();
  await expect(again).toHaveCount(0, { timeout: 30_000 });
  await expect(label(page, "Lead time")).toHaveValue("20");
  await expect(page.getByRole("combobox", { name: "Lead time unit" })).toHaveAttribute("data-value", "weeks");
  await expect(hold).toContainText("2");
  await expect(page.getByText(/must be from 0 to/)).toHaveCount(0);
  await expectHealthy(page, problems, { label: "lead time unit" });
});

test("parts worked out one after another sit in one table, and the form comes back after a reload", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await open(page, "/forecasts/spares");
  const life = page.locator("#ft-life");
  await life.getByRole("radio", { name: "Type parameters" }).click();
  await life.getByRole("button", { name: "Only have an MTBF?" }).click();
  const table = page.getByTestId("spares-parts");
  const work = async (part, units, mtbf, lead, stock) => {
    await page.locator("#ft-partName").fill(part);
    await label(page, "Units").fill(units);
    await life.getByRole("textbox").first().fill(mtbf);
    await label(page, "Lead time").fill(lead);
    await label(page, "In stock now").fill(stock);
    await page.getByRole("button", { name: /^Calculate/ }).click();
    await expect(page.getByTestId("fleet-spares")).toContainText(`${part}: how many to hold`, { timeout: 30_000 });
  };
  await work("Bearing A", "24", "30000", "8", "2");
  await page.getByTestId("fleet-spares").getByRole("button", { name: "+ Another part" }).click();
  // The next part starts blank on the same distribution, the cursor in its name.
  await expect(page.locator("#ft-partName")).toBeFocused();
  await expect(life.getByRole("combobox", { name: "Distribution" })).toHaveAttribute("data-value", "exponential");
  await work("Motor B", "6", "90000", "26", "0");
  // Highest chance of running out first: 0.29 expected with none held, then 1.1 expected with 2.
  const rows = table.locator("tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText(/Motor B\s*1\s*25%\s*1\s*0/);
  await expect(rows.nth(1)).toContainText(/Bearing A\s*1\s*9\.5%\s*3\s*2/);
  await expect(table).toContainText("Short: 2 of 2 parts");
  // Worked out again, a part keeps its one row.
  await work("Motor B", "6", "90000", "26", "1");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(1)).toContainText(/Motor B\s*0\s*3\.\d%\s*1\s*1/);
  await expect(table).toContainText("Short: 1 of 2 parts");
  await page.reload();
  await expect(label(page, "Units")).toHaveValue("6");
  await expect(life.getByRole("textbox").first()).toHaveValue("90000");
  await expect(rows).toHaveCount(2);
  // A row opens with what was typed for it.
  await table.getByRole("button", { name: "Bearing A", exact: true }).click();
  await expect(label(page, "Units")).toHaveValue("24");
  await expect(label(page, "Lead time")).toHaveValue("8");
  await table.getByRole("button", { name: "Remove Motor B" }).click();
  await expect(rows).toHaveCount(1);
  await expectHealthy(page, problems, { label: "parts worked out here" });
});

test("hours: the window says its last day, a job due the day after it, and months with none read 0", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await open(page, "/forecasts/hours");
  await choose(page.getByRole("combobox", { name: "Running" }), "All the time");
  await label(page, "Every").fill("2190");
  await label(page, "Hours each time").fill("2");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  const result = page.locator(".ft-result");
  await expect(result.locator(".stat", { hasText: "Times done" })).toContainText("3", { timeout: 30_000 });
  await expect(result).toContainText(/1 unit · the next 12 months, to \d+ \w+ \d{4}/);
  await expect(result).toContainText(/The next one falls due on \d+ \w+ \d{4}, the day after this forecast ends: it isn’t counted\./);
  await expect(result.getByRole("heading", { name: "Labour hours by month" })).toBeVisible();
  // Nine months with none, each with its 0, as in the table.
  await expect.poll(() => result.locator(".js-plotly-plot .bartext").evaluateAll((els) => els.filter((e) => e.textContent === "0").length)).toBe(9);
  await shot(page, "hours-none-reads-0");
  await expectHealthy(page, problems, { label: "hours forecast" });
});

test("a list of parts pasted from a spreadsheet is worked out in one go, before any part is typed", async ({ page, problems }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/forecasts/spares");
  // The empty list is on the first screen, so that the page takes many parts is seen before the form is filled in.
  const list = page.getByTestId("spares-parts");
  await expect(list.getByRole("button", { name: "Paste a list of parts" })).toBeInViewport();
  await list.getByRole("button", { name: "Paste a list of parts" }).click();
  const pane = page.getByTestId("spares-paste");
  const box = pane.getByRole("textbox").first();
  // A column it can't do without, missing: named once, with the columns open to choose it.
  await box.fill("Part\tFitted\tMTBF (h)\nFan belt\t50\t14000");
  await expect(pane).toContainText("No column found for Lead time");
  await expect(pane.getByRole("button", { name: /^Calculate/ })).toBeDisabled();
  await box.fill("Part\tPart no\tFitted\tMTBF (h)\tLead time (wks)\tStock on hand\nFan belt\tFB-12\t50\t14,000\t3\t2\n"
    + "Door roller\tDR-4\t32\t40000\t5\t4\nCapping head\tCH-1\t3\tTBC\t12\t0\nLabel roller\tLR-7\t8\t22000\t10\t0");
  await expect(pane).toContainText("3 parts read; 1 row not read");
  await expect(pane).toContainText("Row 4, Capping head (CH-1): the MTBF “TBC” isn't a number above 0");
  await pane.getByRole("button", { name: "Calculate 3 parts" }).click();
  // 8 × 1,680 h / 22,000 h = 0.61 expected with none held: 46%. 50 × 504 / 14,000 = 1.8 with 2: 27%.
  const rows = list.locator(".spares-parts tbody tr");
  await expect(rows).toHaveCount(3, { timeout: 30_000 });
  await expect(rows.nth(0)).toContainText(/Label roller \(LR-7\)\s*2\s*46%\s*2\s*0/);
  await expect(rows.nth(1)).toContainText(/Fan belt \(FB-12\)\s*2\s*27%\s*4\s*2/);
  await expect(rows.nth(2)).toContainText(/Door roller \(DR-4\)\s*0\s*under 0\.1%\s*2\s*4/);
  // The two short ones stand apart by a tag on the number; the one with enough has a plain 0.
  await expect(list.locator(".spares-parts .chip-danger")).toHaveText(["2", "2"]);
  await expect(list).toContainText("Short: 2 of 3 parts");
  // The row left out stays named until it's put away.
  await expect(pane).toContainText("3 added below; 1 left out");
  await pane.getByRole("button", { name: "Close" }).click();
  await expect(pane).toHaveCount(0);
  // A row opens in the form with what the list gave for it.
  await rows.nth(1).getByRole("button", { name: "Fan belt (FB-12)", exact: true }).click();
  await expect(label(page, "Units")).toHaveValue("50");
  await expect(label(page, "Lead time")).toHaveValue("3");
  await expect(page.locator("#ft-life").getByRole("textbox").first()).toHaveValue("14000");
  // On a phone how many it's short by and the chance of running out are seen without a swipe.
  await page.setViewportSize({ width: 400, height: 850 });
  const edge = await list.locator(".spares-parts").evaluate((el) => el.getBoundingClientRect().right);
  for (const k of [1, 2]) {
    const box2 = await rows.nth(1).locator("td").nth(k - 1).boundingBox();
    expect(box2.x + box2.width).toBeLessThanOrEqual(edge + 0.5);
  }
  await expectHealthy(page, problems, { label: "a pasted list of parts" });
});
