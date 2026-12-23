// A fleet forecast (Forecasts › a forecast): "Use the … still-running units" takes every unit in the
// model's data, a row with a count standing for that many units, so a warranty table's 2,872 units in the
// field forecast about 720 returns in six months (not the first 500's). A model typed from parameters has
// no running units, and its forecast page logs no error. A horizon that isn't a whole number of a new
// period stays as typed, and the page says why. Each test makes its own model through the API.
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy } from "./health.js";

// (age in months, returned, still in the field): six monthly shipments.
const WARRANTY = [
  [1, 4, 0], [2, 7, 0], [3, 9, 0], [4, 10, 0], [5, 14, 0], [6, 12, 450],
  [1, 3, 0], [2, 6, 0], [3, 9, 0], [4, 12, 0], [5, 11, 470],
  [1, 5, 0], [2, 4, 0], [3, 7, 0], [4, 10, 460],
  [1, 3, 0], [2, 9, 0], [3, 11, 480],
  [1, 4, 0], [2, 5, 515],
  [1, 2, 497],
];

function warrantyCsv() {
  const rows = ["age_months,status,count"];
  for (const [age, failed, running] of WARRANTY) {
    if (failed) rows.push(`${age},0,${failed}`);
    if (running) rows.push(`${age},1,${running}`);
  }
  return `${rows.join("\n")}\n`;
}

async function fleetOn(request, modelId, name) {
  const res = await request.post("/api/fleet/fleets", { data: { name, model_id: modelId } });
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()).id;
}

test("forecast: every still-running unit in the model's data is forecast", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const res = await request.post("/api/models", {
    multipart: {
      name: `Warranty ${tag}`, distribution: "weibull", x: "age_months", c: "status", n: "count", unit: "months",
      file: { name: "warranty.csv", mimeType: "text/csv", buffer: Buffer.from(warrantyCsv()) },
    },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const fid = await fleetOn(request, (await res.json()).id, `Warranty fleet ${tag}`);
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/forecasts/${fid}`);
  // The page's own next step leads; the model's units may be another fleet's, and it says so.
  await expect(page.getByRole("button", { name: "Add item" })).not.toHaveClass(/secondary/);
  await expect(page.getByText(/take them only if they're the fleet you're forecasting/)).toBeVisible();
  await page.getByRole("button", { name: /^Use the 2872 still-running units/ }).first().click();
  await expect(page.getByText("6 items · 2,872 units")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Units" })).toBeVisible();
  await page.getByLabel(/^Usage per month/).fill("1");
  await page.getByLabel("Horizon").fill("6");
  await page.getByRole("button", { name: /Save & forecast/ }).first().click();
  // The hand figure: each unit's chance of failing in six months given its age, added up, about 720.
  const answer = page.locator('[data-wt="fleet-answer"] .stat', { hasText: /Expected failures, next/ }).first().locator(".v");
  await expect(answer).toBeVisible({ timeout: 30_000 });
  const n = Number((await answer.innerText()).match(/≈ ([\d,]+)/)[1].replace(/,/g, ""));
  expect(n).toBeGreaterThan(680);
  expect(n).toBeLessThan(780);
  // Worked out, its settings fold to the line that says them, so the answer is the first thing on the page.
  await expect(page.getByLabel(/^Usage per month/)).toHaveCount(0);
  await expect(page.locator('[data-wt="fleet-assume"]')).toContainText("1 month of use a month per item · 6 months");
  await page.getByRole("button", { name: "Change settings" }).click();
  await expect(page.getByLabel(/^Usage per month/)).toHaveValue("1");
  // Share is a button on the page, as on a model's and a diagram's.
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(page.getByRole("dialog", { name: `Share — Warranty fleet ${tag}` })).toBeVisible();
  await expectHealthy(page, problems, { label: "fleet forecast, every unit" });
});

test("forecast: a model typed from parameters has no running units and logs no error", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const res = await request.post("/api/models/from-params", {
    data: { name: `Typed ${tag}`, distribution: "weibull", unit: "months",
            params: [{ name: "alpha", value: 16 }, { name: "beta", value: 2 }] },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const fid = await fleetOn(request, (await res.json()).id, `Typed fleet ${tag}`);
  const answers = [];
  page.on("response", (r) => { if (r.url().includes("/running-units")) answers.push(r.status()); });
  await open(page, `/forecasts/${fid}`);
  await expect.poll(() => answers.length).toBeGreaterThan(0);
  expect(answers.every((s) => s === 200)).toBeTruthy();
  await expect(page.getByRole("button", { name: /still-running units/ })).toHaveCount(0);

  // A horizon of 5 months isn't a whole number of years: it stays 5 months, and the page says why.
  await page.getByLabel(/^Usage per month/).fill("1");
  await page.getByLabel("Horizon").fill("5");
  const period = page.getByLabel("Period");
  await period.fill("years");
  await expect(page.getByTestId("fleet-period-note")).toContainText("5 months isn't a whole number of years");
  await period.blur();
  await expect(period).toHaveValue("months");
  await expect(page.getByLabel("Horizon")).toHaveValue("5");
  await expect(page.getByLabel(/^Usage per month/)).toHaveValue("1");
  // 12 months is exactly 1 year (singular), with the usage a year exact.
  await page.getByLabel("Horizon").fill("12");
  await period.fill("years");
  await expect(page.getByLabel("Horizon")).toHaveValue("1");
  await expect(page.getByLabel(/^Usage per year/)).toHaveValue("12");
  await expect(page.getByText(/1 year ·|· 1 year\b/).first()).toBeVisible();
  await expectHealthy(page, problems, { label: "fleet forecast, typed model" });
});

// Returns where a few hidden failures are known only between two inspections, and two failure modes
// in one population. The file's ages are read as the time without being asked, a two-group life drives the
// forecast, and the warranty limit is on the form (not under Advanced) and on the shared copy.
test("forecast: warranty returns from a two-group life, and what its shared copy says", async ({ page, request, problems }) => {
  const rows = ["serial,age_months,last_ok_months,found_failed_months,status"];
  let k = 0;
  const add = (n, line) => { for (let i = 0; i < n; i += 1) { k += 1; rows.push(`S${k},${line}`); } };
  for (let m = 1; m <= 24; m += 1) add(18, `${m + 0.5},,,Running`); // 11 ages (198 units) are still inside 12 months
  for (const m of [0.5, 1, 2, 3, 5, 8, 12, 16]) add(4, `${m},,,Failed`);
  for (const m of [18, 20, 21, 22, 23, 23.5, 24]) add(6, `${m},,,Failed`);
  add(6, ",18,24,Failed");
  const up = await request.post("/api/datasets", { multipart: { name: `Returns ${Date.now()}`,
    file: { name: "returns.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) } } });
  expect(up.ok(), await up.text()).toBeTruthy();
  const ds = await up.json();
  expect([ds.reading.x, ds.reading.xl, ds.reading.xr]).toEqual(["age_months", "last_ok_months", "found_failed_months"]);
  const fit = await request.post("/api/models", { multipart: { name: "Returns, two groups", distribution: "mixture", dataset_id: ds.id,
    x: "age_months", xl: "last_ok_months", xr: "found_failed_months", c: "status", c_map: JSON.stringify({ Failed: 0, Running: 1 }),
    unit: "Months", mixture: "2", mixture_distribution: "weibull" } });
  expect(fit.ok(), await fit.text()).toBeTruthy();
  const model = await fit.json();
  await open(page, `/forecasts?new=1&model=${model.id}`);
  await page.getByRole("dialog").getByRole("button", { name: "Create forecast" }).click();
  await page.waitForURL(/\/forecasts\/\w+$/);
  await expect(page.getByLabel(/^Usage per month/)).toHaveValue("1"); // months of life pass by themselves
  await page.getByRole("combobox", { name: "Counting method" }).click();
  await page.getByRole("option", { name: /^First failures only/ }).click();
  await page.getByLabel(/^Warranty: months in service/).fill("12");
  await page.getByRole("button", { name: /^Use the 432 still-running units/ }).first().click();
  await page.getByRole("button", { name: /^Save & forecast/ }).first().click();
  await expect(page.locator('[data-wt="fleet-answer"]')).toBeVisible({ timeout: 30_000 });
  const line = page.locator('[data-wt="fleet-assume"]');
  await expect(line).toContainText("first failures only · warranty 12 months in service");
  await expect(page.getByText(/isn't a supported/)).toHaveCount(0);
  const fid = page.url().match(/forecasts\/(\w+)/)[1];
  const link = await (await request.post("/api/public-links", { data: { collection: "fleets", artifact_id: fid } })).json();
  await open(page, link.path);
  await expect(page.getByText(/first failures only · warranty 12 months in service/)).toBeVisible();
  await expectHealthy(page, problems, { label: "shared warranty forecast", chart: true });
});

// A life already known, typed in from the new forecast's own form, then the months as a table that adds up.
test("forecast: from a typed shape and scale to a month-by-month table", async ({ page, request, problems }) => {
  const name = `Drives sold ${Date.now()}`;
  await open(page, "/forecasts?new=1"); // Home's "Forecast one": the form, with no model named in the link
  await page.getByRole("dialog").getByLabel("Name").fill(name);
  await page.getByRole("dialog").getByRole("link", { name: "Enter its shape and scale" }).click();
  await expect(page.getByLabel("Model name")).toHaveValue(`${name}: life`);
  await page.getByRole("combobox", { name: /unit/i }).first().fill("Months");
  await page.keyboard.press("Tab");
  await page.getByLabel(/^Scale/).fill("60");
  await page.getByLabel(/^Shape/).fill("1.4");
  await page.getByRole("button", { name: "Create model" }).click();
  await expect(page.getByRole("dialog").getByLabel("Name")).toHaveValue(name);
  await page.getByRole("dialog").getByRole("button", { name: "Create forecast" }).click();
  await page.waitForURL(/\/forecasts\/\w+$/);
  const id = page.url().split("/").pop();
  const items = Array.from({ length: 12 }, (_, i) => ({ id: `b${i + 1}`, name: `Batch ${i + 1}`, count: 500, current_use: i + 1 }));
  const put = await request.put(`/api/fleet/fleets/${id}/items`, { data: {
    settings: { periods: 12, period_label: "months", default_rate: 1, method: "renewals", warranty_periods: 18 }, items } });
  expect(put.ok(), await put.text()).toBeTruthy();
  const { forecast } = await put.json();
  await open(page, `/forecasts/${id}`);
  await expect(page.locator('[data-wt="fleet-answer"]')).toContainText("Expected warranty returns");
  await expect(page.locator('[data-wt="fleet-answer"]')).toContainText("Warranty ends during the forecast: 3,000 units.");
  await page.getByRole("button", { name: "Month by month" }).click();
  const rows = page.getByTestId("fleet-periods").locator("tbody tr");
  await expect(rows).toHaveCount(12);
  await expect(rows.last().locator("td").last()).toHaveText(Math.round(forecast.expected).toLocaleString("en-US"));
  await expectHealthy(page, problems, { label: "fleet forecast, month by month" });
  // ", or a failure rate" opens on a constant rate's one box.
  await open(page, "/forecasts?new=1");
  await page.getByRole("dialog").getByRole("link", { name: "a failure rate" }).click();
  await expect(page.getByLabel(/^Failure rate/)).toBeVisible();
  await expect(page.getByLabel(/^Shape/)).toHaveCount(0);
  // The rate's own words give the unit; a bare number asks for it by name.
  await page.getByLabel("Model name").fill(`Controller ${Date.now()}`);
  const create = page.getByRole("button", { name: "Create model" });
  await page.getByLabel(/^Failure rate/).fill("40");
  await expect(create).toBeDisabled();
  await expect(page.getByText("Enter the failure rate (a number).")).toHaveCount(0);
  await page.getByLabel(/^Failure rate/).fill("40 per million hours");
  await expect(page.getByRole("combobox", { name: "Unit of the times" })).toHaveValue("Hours");
  await expect(page.getByText("MTBF 25,000 hours")).toBeVisible();
  await expect(create).toBeEnabled();
});

// The stock settings are there with the items, before the first save, so one Save gives both answers.
test("forecast: a new one asks for its spares with its items", async ({ page, request, problems }) => {
  const made = await request.post("/api/models/from-params", { data: { name: `New fleet life ${Date.now()}`, distribution: "weibull", unit: "hours",
    params: [{ name: "alpha", value: 3000 }, { name: "beta", value: 2.2 }] } });
  const fid = await fleetOn(request, (await made.json()).id, `New fleet ${Date.now()}`);
  await open(page, `/forecasts/${fid}`);
  const spares = page.getByTestId("fleet-spares");
  await expect(spares).toHaveCount(0); // nothing to stock for yet
  await page.getByLabel(/^Usage per month/).fill("125");
  await page.getByRole("button", { name: "Add item" }).click();
  await page.getByPlaceholder("e.g. Truck 07").fill("Drive tyres");
  await expect(spares.getByText("Optional: set the lead time and it's worked out with the forecast, on Save & forecast.")).toBeVisible();
  await spares.getByLabel(/^Lead time/).fill("1");
  await page.getByRole("button", { name: "Save & forecast" }).click();
  await expect(spares.getByText("Reorder at", { exact: true }).first()).toBeVisible();
  await expect(spares).toHaveCount(1);
  await expectHealthy(page, problems, { label: "a new fleet forecast's spares" });
});

// A repair pool isn't bought by the year: nothing asks for its lead time or calls its demand a need.
test("forecast: a repair pool's spares are what goes for repair", async ({ page, request, problems }) => {
  const res = await request.post("/api/models/from-params", { data: { name: `Exchange cells ${Date.now()}`, distribution: "weibull", unit: "hours",
    params: [{ name: "alpha", value: 3000 }, { name: "beta", value: 2.2 }] } });
  const fid = await fleetOn(request, (await res.json()).id, `Exchange pool ${Date.now()}`);
  const saved = await request.put(`/api/fleet/fleets/${fid}/items`, { data: { items: [{ name: "Cells", current_use: 0, count: 12 }],
    settings: { periods: 24, period_label: "months", default_rate: 125, spares: { repairable: true, turnaround: 1.5, stock: 1 } } } });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  await open(page, `/forecasts/${fid}`);
  const card = page.getByTestId("fleet-spares");
  await expect(card.getByText("Sent for repair over the forecast")).toBeVisible();
  await expect(card.getByText("Needed over the forecast")).toHaveCount(0);
  await expect(card.getByText(/what to order and buy/)).toHaveCount(0);
  await expect(card.getByLabel(/^Repair turnaround/)).toHaveValue("1.5");
  await expect(card.getByLabel(/^Lead time/)).toHaveCount(0);
  await expect(card.getByText(/reorder at|repair each/i)).toHaveCount(0);
  await expectHealthy(page, problems, { label: "fleet forecast, a repair pool" });
});

test("forecast: its spares answer is on the shared page, and it changes to a refit keeping its items", async ({ page, request, problems }) => {
  const tag = `m${Date.now()}`;
  const life = async (name, alpha) => {
    const res = await request.post("/api/models/from-params", { data: { name: `${name} ${tag}`, distribution: "weibull", unit: "hours",
      params: [{ name: "alpha", value: alpha }, { name: "beta", value: 2.2 }] } });
    expect(res.ok(), await res.text()).toBeTruthy();
    return (await res.json()).id;
  };
  const fid = await fleetOn(request, await life("Tyres", 3000), `Tyre fleet ${tag}`);
  await life("Tyres refit", 2700);
  const saved = await request.put(`/api/fleet/fleets/${fid}/items`, { data: { items: [{ name: "Drive tyres", current_use: 0, count: 32 }],
    settings: { periods: 60, period_label: "months", default_rate: 125, spares: { lead_time: 1, service_level: 0.95, unit_cost: 420 } } } });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  // Its stock by month: only the months it changes, with every month a press away, and "one for one" as the tile says.
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/forecasts/${fid}`);
  const stock = page.getByTestId("fleet-spares").locator(".spares-by-period-fold");
  await stock.getByRole("button", { name: "Stock to hold by month" }).click();
  expect(await stock.locator("tbody tr").count()).toBeLessThan(8);
  await expect(stock.locator("tbody tr").last()).toContainText("one for one");
  await stock.getByRole("button", { name: "Show every month" }).click();
  await expect(stock.locator("tbody tr")).toHaveCount(60);
  const link = await request.post("/api/public-links", { data: { collection: "fleets", artifact_id: fid } });
  await page.setViewportSize({ width: 400, height: 850 });
  await open(page, `/p/${(await link.json()).token}`);
  const spares = page.getByTestId("shared-spares");
  await expect(spares.getByText("0 → 4", { exact: true })).toBeVisible();
  await expect(spares.getByText("Lead time 1 month")).toBeVisible();
  // The chart has its likely ranges, as in the app, and a phone reads the items' last column without scrolling.
  await expect(page.getByText("Whiskers: each year’s likely range (90%).")).toBeVisible();
  const items = page.getByRole("columnheader", { name: "Expected failures" }).last();
  const head = await items.boundingBox();
  expect(head.x + head.width).toBeLessThanOrEqual(400 - 16);
  await expect(spares.getByText(/\$/)).toHaveCount(0); // what a part costs stays in the app
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/forecasts/${fid}`);
  await expect(page.getByTestId("fleet-spares").getByText("$0 → $1,680")).toBeVisible();
  await page.getByRole("button", { name: "More actions" }).last().click();
  await page.getByRole("button", { name: /^Change model…/ }).click();
  const dialog = page.getByRole("dialog", { name: "Change the model" });
  await dialog.getByRole("combobox").click();
  await page.getByRole("option", { name: new RegExp(`Tyres refit ${tag}`) }).click();
  await dialog.getByRole("button", { name: "Change and forecast" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("link", { name: `Tyres refit ${tag}` })).toBeVisible();
  await expect(page.getByText(/^Model changed since .+Last figure ≈/)).toBeVisible();
  await expect(page.getByText("1 item · 32 units")).toBeVisible();
  await expectHealthy(page, problems, { label: "fleet forecast, another model" });
});

test("forecast: items with rates of their own are said so on the shared page", async ({ page, request, problems }) => {
  const res = await request.post("/api/models/from-params", { data: { name: `Tread ${Date.now()}`, distribution: "weibull", unit: "hours",
    params: [{ name: "alpha", value: 3000 }, { name: "beta", value: 2.2 }] } });
  const fid = await fleetOn(request, (await res.json()).id, `Four deliveries ${Date.now()}`);
  const saved = await request.put(`/api/fleet/fleets/${fid}/items`, { data: { settings: { periods: 12, period_label: "months", default_rate: 125 },
    items: [null, 93.75, 62.5, 31.25].map((rate, i) => ({ name: `Batch ${i + 1}`, current_use: 0, count: 8, rate })) } });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  const link = await (await request.post("/api/public-links", { data: { collection: "fleets", artifact_id: fid } })).json();
  await page.setViewportSize({ width: 400, height: 850 });
  await open(page, link.path);
  await expect(page.getByText(/31\.25 to 125 hours of use a month, by item \(4 rates\)/)).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Use a month (hours)" })).toBeAttached();
  await expect(page.getByRole("row", { name: /^Batch 2/ })).toContainText("93.75");
  await expectHealthy(page, problems, { label: "shared forecast, rates of their own", chart: true });
});

test("forecast: a report read in the app has the cost by year, and its shared link doesn't", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const made = await request.post("/api/models/from-params", { data: {
    name: `Pump life ${tag}`, distribution: "weibull", unit: "Years",
    params: [{ name: "alpha", value: 28 }, { name: "beta", value: 2.6 }] } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const fid = await fleetOn(request, (await made.json()).id, `Pump plan ${tag}`);
  const start = `${new Date().getUTCFullYear() + 1}-07-01`;
  const saved = await request.put(`/api/fleet/fleets/${fid}/items`, { data: {
    settings: { period_label: "years", periods: 10, default_rate: 1, start_date: start, strategy: "age", replace_at: 31,
      failure_cost: 102000, planned_cost: 42000, spares: { lead_time: 3 } },
    items: [{ name: "Fitted 1996", current_use: 30, count: 400 }, { name: "Fitted 2016", current_use: 10, count: 200 }] } });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  const { spares } = (await saved.json()).forecast;
  expect(spares.hold).toBeGreaterThan(60); // past here the curve once had every second stock

  // On a phone the ten years' costs and their ranges fit their card, and each stock has its own chance.
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/forecasts/${fid}`);
  await expect(page.getByTestId("fleet-use-carried")).toContainText("as it is today");
  const years = page.getByTestId("fleet-strategy-years");
  await expect(years.locator("tbody tr")).toHaveCount(10);
  expect(await years.evaluate((t) => t.scrollWidth - t.parentElement.clientWidth)).toBeLessThanOrEqual(1);
  const held = page.getByTestId("spares-whatif");
  const chances = [];
  for (const stock of [spares.hold - 1, spares.hold]) {
    await page.getByLabel("If we hold").fill(String(stock));
    await expect(held).toContainText(`with ${stock} held`);
    chances.push(Number((await held.locator("b").innerText()).match(/[\d.]+/)[0]));
  }
  expect(chances[0]).toBeGreaterThan(chances[1]);
  expect(chances[1]).toBeLessThanOrEqual(5);

  await page.setViewportSize({ width: 1440, height: 900 });
  const report = await request.post("/api/reports", { data: { title: `Budget ${tag}`, sections: [{ collection: "fleets", artifact_id: fid }] } });
  expect(report.ok(), await report.text()).toBeTruthy();
  const rid = (await report.json()).id;
  await open(page, `/reports?open=${rid}`);
  await expect(page.getByTestId("fleet-strategy")).toContainText("Cost");
  await expect(page.getByTestId("fleet-strategy")).toContainText("shared link leaves this table out");
  // Next year's budget leads, before the whole horizon.
  const lead = page.getByRole("region", { name: "Result" }).first();
  await expect(lead).toContainText(/Failures, \d{4}–\d{2} \(Jul to Jun\).*Cost, \d{4}–\d{2} \(Jul to Jun\)≈ \$/s);
  const link = await request.post("/api/public-links", { data: { collection: "reports", artifact_id: rid } });
  expect(link.ok(), await link.text()).toBeTruthy();
  await open(page, `/p/${(await link.json()).token}`);
  await expect(page.getByRole("heading", { name: `Pump plan ${tag}` })).toBeVisible();
  await expect(page.getByTestId("fleet-strategy")).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("$");
  // Its chart has each month's range, as the owner's page has.
  await expect(page.locator(".js-plotly-plot .errorbar").first()).toBeAttached();
  await expect(page.getByText(/^Whiskers: each .* likely range/)).toBeVisible();
  await expectHealthy(page, problems, { label: "a shared report's forecast" });
});

// A copy opens on the same page as the one it was copied from, and its forecast takes a while to work out. The
// first one's form must not wait there to be typed in: what was typed was lost when the copy arrived, and Save
// then kept the copy's old settings.
test("forecast: what's typed after Duplicate and Rename is what's saved", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const model = await (await request.post("/api/models/from-params", {
    data: { name: `Typed ${tag}`, distribution: "weibull", unit: "months",
            params: [{ name: "alpha", value: 40 }, { name: "beta", value: 2 }] },
  })).json();
  const fid = await fleetOn(request, model.id, `Pumps ${tag}`);
  const filled = await request.put(`/api/fleet/fleets/${fid}/items`, { data: {
    settings: { period_label: "months", periods: 120, default_rate: 1, method: "renewals" },
    items: [{ name: "P1", current_use: 12 }, { name: "P2", current_use: 30 }] } });
  expect(filled.ok(), await filled.text()).toBeTruthy();

  let release;
  const held = new Promise((done) => { release = done; });
  await page.route(/\/api\/fleet\/fleets\/\w+$/, async (route) => {
    if (route.request().method() === "GET" && !route.request().url().endsWith(fid)) await held;
    return route.continue();
  });
  await open(page, `/forecasts/${fid}`);
  await page.getByRole("button", { name: "Change settings" }).click();
  await expect(page.getByLabel("Horizon")).toHaveValue("120");
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Duplicate" }).click();
  await page.waitForURL((u) => /\/forecasts\/\w+$/.test(u.pathname) && !u.pathname.endsWith(fid));
  await expect(page.getByLabel("Horizon")).toHaveCount(0); // the first one's form is gone while the copy loads
  release();

  await expect(page.getByRole("heading", { level: 1 })).toContainText("copy");
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Rename…" }).click();
  const ask = page.getByRole("dialog", { name: "Rename this forecast" });
  await ask.getByRole("textbox").fill(`Budget ${tag}`);
  await ask.getByRole("button", { name: "Rename forecast" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`Budget ${tag}`);
  await page.getByRole("button", { name: "Change settings" }).click();
  await page.getByLabel("Horizon").fill("24");
  await page.getByRole("button", { name: /^Save & forecast/ }).first().click();
  await expect(page.getByText(/next 24 months/i).first()).toBeVisible({ timeout: 30_000 });
  const copy = page.url().match(/forecasts\/(\w+)/)[1];
  const saved = await (await request.get(`/api/fleet/fleets/${copy}`)).json();
  expect([saved.name, saved.settings.periods]).toEqual([`Budget ${tag}`, 24]);
  await expectHealthy(page, problems, { label: "a renamed copy of a forecast" });
});

test("forecast: its CSV is for a spreadsheet or for a script, and its name has no long dash", async ({ page, request, problems }) => {
  const { fleets } = await (await request.get("/api/fleet/fleets")).json();
  const sample = fleets.find((f) => f.is_sample);
  await open(page, `/forecasts/${sample.id}`);
  const file = async (item) => {
    await page.getByRole("button", { name: "Export CSV" }).click();
    const [got] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: item }).click()]);
    return { name: got.suggestedFilename(), text: readFileSync(await got.path(), "utf8") };
  };
  const sheet = await file(/^For a spreadsheet/);
  expect(sheet.name).toMatch(/^[ -~]+forecast\.csv$/);
  expect(sheet.text).toContain("Month by month");
  expect(sheet.text).not.toMatch(/_p5|rate_per_period/);
  const script = await file(/^For a script/);
  expect(script.text.replace("\ufeff", "")).toMatch(/^item,/);
  expect(script.text).toContain(sheet.text.replace("\ufeff", "").trim().slice(0, 400));
  await expectHealthy(page, problems, { label: "a forecast's CSV" });
});
