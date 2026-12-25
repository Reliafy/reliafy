// Failure rates set side by side. Groups in one dataset: a pair whose rates swap with age is said to, and at
// what age, beside a log-rank test that can miss it. A parts-count prediction against the field: the two rates
// drawn on one scale, and on paper the parts table keeps its last column. At 1440 and 400 px.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }); };
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// Early failures in A (shape 0.8), wear-out in B (shape 2), the same scale; 300 of each at even chances.
function pumpsCsv() {
  const rows = ["supplier,hours"];
  for (const [name, shape] of [["A", 0.8], ["B", 2]]) {
    for (let i = 0; i < 300; i += 1) rows.push(`${name},${(1000 * (-Math.log((i + 0.5) / 300)) ** (1 / shape)).toFixed(1)}`);
  }
  return rows.join("\n");
}

for (const width of [1440, 400]) {
  test(`groups whose failure rates swap with age say so (${width} px)`, async ({ page, request, problems }) => {
    const ds = await postOk(request, "/api/datasets/paste", { name: `Swap ${width} ${Date.now()}`, content: pumpsCsv() });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/data/${ds.id}?compare=supplier&run=1`);
    const swaps = page.getByTestId("cg-swaps");
    await expect(swaps).toContainText(/A vs B: A fails faster up to [\d,.]+ hours, B after/, { timeout: 30_000 });
    // Two groups' figures stand side by side, neither of them past the table's edge.
    for (const table of await page.locator(".cg-across").all()) expect(await table.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    // A phone folds the settings to a line over the answer; a desktop keeps them beside it.
    if (width === 400) {
      await expect(page.getByRole("combobox", { name: "Group by" })).toHaveCount(0);
      await page.getByRole("button", { name: "Change the settings" }).click();
    }
    await expect(page.getByRole("combobox", { name: "Group by" })).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `groups-swap-${width}`);
    await expectHealthy(page, problems);
  });

  test(`a prediction against the field, drawn and printed (${width} px)`, async ({ page, request, problems }) => {
    const part = (name, rate) => ({ name, quantity: 1, rate_per_million_hours: rate });
    const made = await postOk(request, "/api/predictions", { name: `Supply board ${width} ${Date.now()}`, inputs: {
      environment: "GF", mission_time: 1000, lines: [part("Bulk capacitors", 0.2), part("Power transistors", 0.15), part("Connectors", 0.062)] } });
    await page.setViewportSize({ width, height: 900 });
    await open(page, `/predictions/${made.id}?failures=11&hours=9100000`);
    const field = page.getByTestId("prediction-field");
    await expect(field.getByRole("row", { name: /^Failures in that running time 3\.75 11$/ })).toBeVisible();
    await expect(field.locator(".js-plotly-plot")).toContainText("Predicted");
    await expect(field.locator(".js-plotly-plot")).toContainText(/Failure rate \(FIT, per ?billion hours\)/);
    // Rates given by hand have no handbook factors and no assembly: no empty columns for them.
    const lines = page.locator(".pred-scroll table");
    await expect(lines.getByRole("columnheader", { name: /^Share/ })).toBeVisible();
    await expect(lines.getByRole("columnheader", { name: /Quality|Environment|Assembly/ })).toHaveCount(0);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await shot(page, `prediction-field-${width}`);
    await expectHealthy(page, problems);
  });
}

test("every column of a prediction's parts is on the paper", async ({ page, request }) => {
  const made = await postOk(request, "/api/predictions", { name: `Control box ${Date.now()}`, inputs: { environment: "GF", mission_time: 100, lines: [
    { name: "Signal diode", record_id: "mil-hdbk-217f-n2:6-1-general-purpose-analog", quantity: 2, assembly: "Power supply" },
    { name: "Ceramic capacitor", record_id: "mil-hdbk-217f-n2:10-1-ck-11015", quantity: 10, assembly: "Power supply" }] } });
  await page.setViewportSize({ width: 703, height: 1000 }); // A4 inside 12 mm margins
  await open(page, `/predictions/${made.id}`);
  await page.emulateMedia({ media: "print" });
  const scroll = page.locator(".pred-scroll").last(); // the parts, under the assemblies
  await expect(scroll.getByRole("columnheader", { name: /^Assembly/ })).toBeVisible();
  const [box, last] = await Promise.all([scroll.boundingBox(), scroll.getByRole("columnheader", { name: /^Share/ }).boundingBox()]);
  expect(last.x + last.width).toBeLessThanOrEqual(box.x + box.width + 1);
  await shot(page, "prediction-print");
});

test("a comparison's address opens on the same comparison in somebody else's browser", async ({ page, browser, request, problems }) => {
  const rows = [["A", 120], ["A", 340], ["A", 510], ["A", 760], ["B", 900], ["B", 1300], ["B", 1700], ["B", 2100]]
    .map(([clean, h], i) => `${h},${clean},${i % 4 === 3 ? "taken out" : "leaked"}`).join("\n");
  const made = await request.post("/api/datasets/paste", { data: { name: `Seal lives ${Date.now()}`, content: `running_hours,clean,how_it_ended\n${rows}` } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const id = (await made.json()).id;
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/data/${id}?compare=`);
  const pick = async (label, option) => {
    await page.getByRole("combobox", { name: label }).click();
    await page.getByRole("option", { name: option }).first().click();
  };
  await pick(/^Group by/, /^clean/);
  await pick(/^Failed or still running/, /^how_it_ended/);
  const taken = page.getByRole("group", { name: /taken out/ });
  await page.getByRole("radiogroup", { name: "taken out means" }).getByRole("radio", { name: "Still running" }).click();
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(page.getByText(/Log-rank p-value/i).first()).toBeVisible();
  await expect(page).toHaveURL(/compare=clean/);
  const answer = await page.locator(".cg-card").innerText();
  // Nothing kept in this browser: the address says it all.
  const other = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const theirs = await other.newPage();
  await theirs.goto(page.url());
  await expect(theirs.getByText(/Log-rank p-value/i).first()).toBeVisible();
  expect(await theirs.locator(".cg-card").innerText()).toBe(answer);
  await other.close();
  // Closed, none of it stays in the address.
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/data/${id}$`));
  await expectHealthy(page, problems, { label: "a dataset after its comparison is closed" });
});
