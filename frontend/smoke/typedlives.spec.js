// New dataset › Type it in: five lives typed as text (SurPyval's notation),
// read back live as they are typed, saved as an ordinary dataset and fitted
// with a Weibull; the dataset page's "Show as text" gives the same text back.
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (desktop and 400 px, for the pull request).
import { test, expect, open, expectHealthy } from "./health.js";
import { choose } from "./select.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shots = async (page, name) => {
  if (!SHOTS) return;
  await page.screenshot({ path: `${SHOTS}/${name}-1280.png` });
  const size = page.viewportSize();
  await page.setViewportSize({ width: 400, height: 860 });
  await page.screenshot({ path: `${SHOTS}/${name}-400.png`, fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await page.setViewportSize(size);
};

test("type five lives in, create the dataset and fit a Weibull", async ({ page, problems }) => {
  await open(page, "/data");
  await page.getByRole("button", { name: "New dataset" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Type it in" }).click();
  await expect(dialog.getByRole("radio", { name: "Type it in" })).toHaveAttribute("aria-checked", "true");
  const name = `Typed seals ${Date.now()}`;
  await dialog.getByLabel("Dataset name").fill(name);
  const lives = dialog.getByRole("textbox", { name: "Lives", exact: true });
  // A mistake says where, in SurPyval's words.
  await lives.fill("120, 31O");
  await expect(dialog.getByRole("alert")).toContainText("Entry 2");
  await lives.fill("120, 310, [400, 450], 620, 1000+");
  await expect(dialog.getByText("5 units: 3 failed, 1 in a window 400–450, 1 still running at 1,000")).toBeVisible();
  // The lifetimes, drawn as the dataset's page will draw them, redrawn as the text changes.
  const lifetimes = dialog.getByTestId("lifetimes-summary");
  await expect(lifetimes).toContainText("Not saved yet");
  await expect(lifetimes).toContainText("5 units");
  await expect(dialog.locator(".lt .js-plotly-plot, .lt svg").first()).toBeVisible();
  await lives.fill("120, 310, [400, 450], 620, 1000+, 1100+");
  await expect(lifetimes).toContainText("6 units");
  await lives.fill("120, 310, [400, 450], 620, 1000+");
  await expect(lifetimes).toContainText("5 units");
  const create = dialog.getByRole("button", { name: "Create dataset" });
  await expect(create).toBeDisabled(); // no unit yet
  await dialog.getByRole("combobox", { name: "Unit of the times" }).fill("hours");
  await expect(create).toBeEnabled();
  await dialog.getByText("What can I type?").click();
  await expect(dialog.getByText("still running at 1000 (hasn't failed yet)")).toBeVisible();
  await expectHealthy(page, problems, { label: "typed lives" });
  await shots(page, "type-it-in");
  await create.click();

  await expect(page).toHaveURL(/\/data\/[0-9a-f]{32}$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await page.getByRole("button", { name: "Show as text" }).click();
  await expect(page.getByRole("textbox", { name: "The data as text" })).toHaveValue("120, 310, [400, 450], 620, 1000+");
  await expectHealthy(page, problems, { label: "typed dataset" });
  await shots(page, "show-as-text");

  await page.getByRole("button", { name: "Fit a model" }).click();
  await expect(page.locator('[data-wt="reading-summary"]')).toContainText("xl");
  await page.getByRole("button", { name: "Fit Weibull" }).click();
  await expect(page.getByText("Shape β").first()).toBeVisible({ timeout: 30_000 });
  await expectHealthy(page, problems, { label: "fit of typed lives", chart: true });
});

// An exponential life typed in (#1010, MNE-BLD-01): MTBF first everywhere, with the failure rate it
// means shown under it. A 2,500 typed as a failure rate (an MTBF of 0.0004 h) is warned about, with
// one click to take it as the MTBF; the model saves with a mean life of 2,500, never 0.0004.
const sidewaysPx = (page) => page.evaluate(() => document.documentElement.scrollWidth);

// 11 failures in 9.1 million unit-hours: a rate with its exact interval, in FIT too, then beside a prediction.
test("an exponential from failures in a total running time has its bounds, and a prediction sits beside the field", async ({ page, request, problems }) => {
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, "/models/new?mode=params");
    await page.getByLabel("Model name").fill(`Field rate ${width} ${Date.now()}`);
    await choose(page.getByRole("combobox", { name: "Distribution" }), "exponential");
    await page.getByRole("combobox", { name: "Unit of the times" }).fill("hours");
    await page.getByRole("button", { name: "Give failures in a total time instead" }).click();
    await page.getByLabel("Failures", { exact: true }).fill("0");
    await expect(page.getByText("With no failures there's no rate to estimate")).toBeVisible();
    await expect(page.getByRole("button", { name: "Create model" })).toBeDisabled();
    await page.getByLabel("Failures", { exact: true }).fill("11");
    await page.getByLabel("Total running time").fill("9.1 million");
    await expect(page.getByText("MTBF 827,273 hours")).toBeVisible();
    expect(await sidewaysPx(page)).toBeLessThanOrEqual(width);
    await page.getByRole("button", { name: "Create model" }).click();
    await expect(page).toHaveURL(/\/models\/m\//, { timeout: 30_000 });
    await expect(page.locator("body")).toContainText("11 failures in 9,100,000 hours");
    await expect(page.locator("body")).toContainText("677.9–2,001");
    await expectHealthy(page, problems, { label: "Exponential from a total time", chart: true });
  }
  const lines = [["Capacitors", 0.152], ["MOSFETs", 0.108], ["The rest", 0.152]]
    .map(([name, rate]) => ({ name, quantity: 1, rate_per_million_hours: rate }));
  const saved = await (await request.post("/api/predictions", { data: { name: `PSU board ${Date.now()}`, inputs: { lines, environment: "GB" } } })).json();
  await open(page, `/predictions/${saved.id}`);
  const field = page.getByTestId("prediction-field");
  await field.getByLabel("Failures seen").fill("11");
  await field.getByLabel("Total running time").fill("9.1 million");
  await field.getByRole("button", { name: "Compare" }).click();
  await expect(field.getByRole("row", { name: /^FIT/ })).toContainText("4121,209(677.9–2,001)");
  await expect(field.getByRole("row", { name: /^A year, per 100 units/ })).toContainText("0.3611.06(0.594–1.75)");
  await expect(field.getByRole("row", { name: /^Field ÷ predicted/ })).toContainText("2.934(1.645–4.856)");
  // The address keeps it: a reload shows the same table.
  await page.reload();
  await expect(page.getByTestId("prediction-field").getByRole("table")).toContainText("1,209");
  for (const width of [400, 1440]) {
    await page.setViewportSize({ width, height: 860 });
    await expect.poll(() => sidewaysPx(page)).toBeLessThanOrEqual(width); // once the charts have drawn at the new width
  }
  await expectHealthy(page, problems, { label: "Prediction beside the field", chart: true });
  // Back through the menu, without the address: still there. Then the counts become a model without typing them again.
  await open(page, new URL(page.url()).pathname);
  await expect(page.getByTestId("prediction-field").getByRole("table")).toContainText("1,209");
  await page.getByRole("link", { name: "enter it as a model" }).click();
  await expect(page.getByLabel("Failures", { exact: true })).toHaveValue("11");
  await expect(page.getByText(/MTBF 827,273 hours/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Create model" })).toBeEnabled();
});

test("New model › Enter parameters: an exponential takes its MTBF first and warns a rate that can't be meant", async ({ page, problems }) => {
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, "/models/new");
    await page.getByRole("radio", { name: /Enter parameters/ }).click();
    await page.getByLabel("Model name").fill(`Avionics MTBF ${width} ${Date.now()}`);
    await choose(page.getByRole("combobox", { name: "Distribution" }), "exponential");
    await page.getByRole("combobox", { name: "Unit of the times" }).fill("flight hours");
    // One box, the MTBF (#1013: no radios); the rate it means shows under it.
    await expect(page.getByRole("radio", { name: /^MTBF/ })).toHaveCount(0);
    const mtbf = page.getByRole("textbox", { name: /^MTBF \(mean flight hours between failures\)/ });
    await mtbf.fill("2500");
    await expect(page.getByText("Failure rate 0.0004 per flight hour")).toBeVisible();
    await expect(page.getByTestId("exp-life-odd")).toHaveCount(0);
    // The persona's slip: 2,500 given as a failure rate. Warned, and one click puts it right.
    await page.getByRole("button", { name: "Give a failure rate instead" }).click();
    await page.getByRole("textbox", { name: /^Failure rate \(failures per flight hour\)/ }).fill("2500");
    const odd = page.getByTestId("exp-life-odd");
    await expect(odd).toContainText("2,500 failures every flight hour is an MTBF of 0.0004 flight hours");
    expect(await sidewaysPx(page)).toBeLessThanOrEqual(width);
    await odd.getByRole("button", { name: "Use 2500 as the MTBF" }).click();
    await expect(page.getByRole("button", { name: "Give a failure rate instead" })).toBeVisible();
    await expect(mtbf).toHaveValue("2500");
    await expect(odd).toHaveCount(0);
    if (width > 720) {
      await page.getByRole("button", { name: "Create model" }).click();
      await expect(page).toHaveURL(/\/models\/m\//, { timeout: 30_000 });
      await expect(page.locator("body")).toContainText(/2,500 flight hours/);
      await expect(page.locator("body")).not.toContainText("0.0004 flight hours");
      await expectHealthy(page, problems, { label: "Exponential from its MTBF" });
    }
  }
});

test("New model › Count failures in a running time gives a constant rate with its bounds", async ({ page, problems }) => {
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, "/models/new");
    await page.getByRole("radio", { name: /Count failures in a running time/ }).click();
    await expect(page.getByRole("heading", { name: "Failures in a running time" })).toBeVisible();
    await page.getByRole("button", { name: "fit to data" }).click(); // with a row for each unit: the other way in
    await expect(page.getByRole("heading", { name: "Fit to data" })).toBeVisible();
    await open(page, "/models/new?mode=params&life=counts");
    await page.getByLabel("Model name").fill(`Relief valves ${width} ${Date.now()}`);
    await page.getByLabel("Failures", { exact: true }).fill("3");
    await page.getByLabel("Total running time").fill("2 million");
    expect(await sidewaysPx(page)).toBeLessThanOrEqual(width);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/new-model-counts-${width}.png` });
    await page.getByRole("button", { name: "Create model" }).click();
    await expect(page).toHaveURL(/\/models\/m\//, { timeout: 30_000 });
    await expect(page.locator("body")).toContainText("3 failures in 2,000,000 hours");
    await expect(page.locator("body")).toContainText("1,500"); // FIT: 3 over 2 million hours
    await expectHealthy(page, problems, { label: "a rate from a count", chart: true });
  }
});

test("the Calculator draws a warranty's failures against the burn-in before it", async ({ page, request, problems }) => {
  const made = await (await request.post("/api/models/from-params", { data: { name: `Weak joints ${Date.now()}`, distribution: "weibull",
    unit: "hours", params: [200, 0.6], extras: { p: 0.05 } } })).json();
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, `/models/m/${made.id}?tab=calc`);
    await choose(page.getByRole("combobox", { name: "Function" }), "ff");
    await page.getByRole("textbox", { name: "Age now", exact: true }).fill(""); // the tab keeps what the first width typed
    await page.getByRole("textbox", { name: "At age", exact: true }).fill("5000");
    const answer = page.locator(".calc-answer");
    await expect(answer).toContainText("4.99%");
    await expect(page.getByRole("radiogroup", { name: "Chart over" })).toHaveCount(0); // only given an age now
    await page.getByRole("textbox", { name: "Age now", exact: true }).fill("300");
    await expect(answer).toContainText("1.44%");
    await page.getByRole("radiogroup", { name: "Chart over" }).getByRole("radio", { name: "Age now" }).click();
    const chart = page.locator(".calc-main .js-plotly-plot");
    await expect(chart).toContainText("Age now (hours)");
    await expect(chart).toContainText(/Probability of failure over a further ?5,000 hours/);
    // Pointing anywhere along it reads the curve.
    const plot = chart.locator(".nsewdrag").first();
    await plot.hover({ position: { x: 150, y: 60 } });
    await plot.hover({ position: { x: 153, y: 64 } });
    await expect(chart.locator(".hovertext").first()).toContainText(/Age now [\d,.]+ hours · [\d.]+%/);
    // What a model from parameters has beside them is with them.
    await expect(page.locator(".calc-params-panel")).toContainText("Share that can ever fail, p5%");
    expect(await sidewaysPx(page)).toBeLessThanOrEqual(width);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/calculator-over-age-${width}.png` });
    await expectHealthy(page, problems, { label: "calculator over the age now", chart: true });
  }
});
