// A degradation model from readings to tracked items: who reaches the threshold first, each with its lower
// bound, and every fitted item tracked in one press rather than typed in one by one.
import { test, expect, open, expectHealthy, postOk } from "./health.js";

// Six walls thinning towards 8 mm, each at its own rate, read at 4, 8 and 12 years (a little gauge scatter).
const RATES = [0.31, 0.24, 0.2, 0.17, 0.22, 0.27];
const walls = (times) => "spool,years,thickness_mm\n" + RATES.flatMap((b, k) => times.map((t, j) =>
  `SP-0${k + 1},${t},${(12.6 - b * t + 0.03 * Math.sin(5 * k + 3 * j)).toFixed(3)}`)).join("\n");

async function model(request, name, times, x = "years") {
  const res = await request.post("/api/degradation/models", { multipart: {
    name, i: "spool", x, y: "thickness_mm", threshold: "8", path: "best", unit: "Years", measurement_unit: "mm",
    file: { name: `${name}.csv`, mimeType: "text/csv", buffer: Buffer.from(walls(times).replace("years", x)) },
  } });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

test("the items soonest at the threshold, with a lower bound, then all of them tracked in one press", async ({ page, request, problems }) => {
  const m = await model(request, `Walls ${Date.now()}`, [4, 8, 12]);
  await open(page, `/models/degradation/${m.id}`);
  const first = page.getByLabel("First of these items to reach the threshold");
  await expect(first.getByText("SP-01")).toBeVisible();
  await expect(first.getByText(/^≥ .* years · 90% one-sided$/).first()).toBeVisible();
  await page.getByRole("button", { name: "All 6 items ›" }).click();
  const rows = page.locator(".deg-crossings tbody tr");
  await expect(rows).toHaveCount(6);
  await expect(rows.first()).toContainText("SP-01");
  await expect(page.getByRole("columnheader", { name: "At least (90%)" })).toBeVisible();

  const fleet = await postOk(request, "/api/fleet/tracked", { name: `Circuit ${Date.now()}`, model_id: m.id });
  await open(page, `/risk/${fleet.id}`);
  await page.getByRole("button", { name: "Track the model's 6 items" }).click();
  await expect(page.locator(".trk-item")).toHaveCount(6, { timeout: 20_000 });
  await expect(page.locator(".trk-item").first()).toHaveText("SP-01");
  await expect(page.getByRole("button", { name: /^Track the model/ })).toHaveCount(0);

  // Two columns from a spreadsheet fill the rows of another item.
  await page.getByRole("button", { name: "Register item" }).click();
  const boxes = page.getByRole("group", { name: "Initial measurements" }).locator("input");
  await boxes.first().focus();
  await page.evaluate(() => {
    const data = new DataTransfer();
    data.setData("text", "4\t11.66\n8\t10.62");
    document.activeElement.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await expect(boxes).toHaveCount(4);
  await expect(boxes.nth(3)).toHaveValue("10.62");
  await expectHealthy(page, problems, { label: "tracked from the model" });
});

test("a survey at a time: the form sees the readings fall, and one that reads too thick is left out of the fit", async ({ page, request, problems }) => {
  // The first rows are all the first survey's: no item's direction shows in them. SP-02 reads thicker at 8 years.
  const rows = [4, 8, 12].flatMap((t) => RATES.map((b, k) =>
    `SP-0${k + 1},${t},${k === 1 && t === 8 ? 12.31 : (12.6 - b * t + 0.03 * Math.sin(5 * k + t)).toFixed(3)}`));
  const res = await request.post("/api/datasets", { multipart: {
    reading: JSON.stringify({ i: "spool", x: "age_years", m: "thickness_mm", unit: "Years", m_unit: "mm" }),
    file: { name: `Surveys ${Date.now()}.csv`, mimeType: "text/csv", buffer: Buffer.from(`spool,age_years,thickness_mm\n${rows.join("\n")}`) } } });
  expect(res.ok(), await res.text()).toBeTruthy();
  const ds = await res.json();
  await open(page, `/models/degradation/new?dataset=${ds.id}`);
  await expect(page.getByRole("radio", { name: "falls to" })).toBeChecked();
  const check = page.getByRole("group", { name: "Readings to leave out of this fit" });
  await expect(check).toContainText("1 of 18 readings moves away from the threshold.");
  await check.getByRole("checkbox", { name: /^SP-02 at 8 years: 12.31 mm, against/ }).check();
  await expect(check).toContainText("1 left out of this fit.");
  await page.getByLabel("Failure threshold").fill("8");
  await page.getByRole("button", { name: "Fit and save" }).click();
  await expect(page.getByText(/6 items, 17 readings, 1 left out/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("SP-02 at 8 years (12.31 mm)")).toBeVisible();
  expect((await (await request.get(`/api/datasets/${ds.id}`)).json()).n_rows).toBe(18);
  await expectHealthy(page, problems, { label: "a reading left out" });
});

test("two readings an item: a straight line, a point for each and no range, at 400 px", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 400, height: 850 });
  const m = await model(request, `Walls twice ${Date.now()}`, [4, 8]);
  await open(page, `/models/degradation/${m.id}?tab=data`);
  await expect(page.getByText(/^Two readings an item leave no scatter/)).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "At least (90%)" })).toHaveCount(0);
  await expect(page.getByText(/the only shape two readings an item can settle/)).toBeVisible();
  await expectHealthy(page, problems, { label: "two readings an item" });
});

test("ages from one start are dates too: when each item gets there, and its chance by a day of your own", async ({ page, request, problems }) => {
  const m = await model(request, `Walls since ${Date.now()}`, [4, 8, 12], "Years since 2012");
  await open(page, `/models/degradation/${m.id}?tab=data`);
  // The column says which day the ages count from.
  await expect(page.getByLabel("Time 0 is")).toHaveValue("1 Jan 2012");
  const first = page.locator(".deg-crossings tbody tr").first();
  await expect(first).toContainText(/14\.\d+[A-Z][a-z]{2} 2026/);
  await page.getByLabel("Reached by").fill("31 Dec 2027");
  await page.getByLabel("Reached by").press("Enter");
  await expect(page.getByRole("columnheader", { name: "Chance by 31 Dec 2027" })).toBeVisible();
  await expect(page.getByText(/^By 31 Dec 2027: chance at least one has reached it > 99.9%/)).toBeVisible({ timeout: 20_000 });
  await expect(first).toHaveClass(/is-highlighted/);
  await expect(page.locator(".deg-crossings tbody tr").last()).toContainText("< 0.1%");
  // The Paths chart takes the same dates: the browser keeps the day asked about, the model the day they count from.
  await page.reload();
  await expect(page.getByLabel("Reached by")).toHaveValue("31 Dec 2027");
  await page.getByRole("tab", { name: "Paths" }).click();
  await expect(page.locator(".js-plotly-plot").first()).toContainText("31 Dec 2027");
  await expect(page.locator(".js-plotly-plot .xtitle").first()).toHaveText("Date");
  await expect(page.getByLabel("First of these items to reach the threshold")).toContainText(/years · [A-Z][a-z]{2} 2026/);
  await page.getByRole("tab", { name: "Data" }).click();
  const kept = page.waitForResponse((r) => r.request().method() === "PATCH" && r.ok());
  await page.getByLabel("Time 0 is").fill("1 Jan 2013");
  await page.getByLabel("Time 0 is").press("Enter");
  await kept;
  await expect(first).toContainText(/14\.\d+[A-Z][a-z]{2} 2027/);
  expect((await (await request.get(`/api/degradation/models/${m.id}`)).json()).time_zero).toBe("2013-01-01");
  await expectHealthy(page, problems, { label: "dates beside the times" });
});
