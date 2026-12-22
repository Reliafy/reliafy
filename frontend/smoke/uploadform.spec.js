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
    await dialog.getByRole("combobox", { name: /^Time .* \(x\)$/ }).click({ timeout: 20_000 });
    await page.getByRole("option", { name: "Failure date" }).click();
    // Beside the column, whole, and scrolled to; the footer names it before asking for the next column.
    const note = dialog.locator(".xcn-issue", { hasText: "holds dates" });
    await expect(note).toContainText("Reliafy needs the time from fitting to failure");
    await expect(note).toBeInViewport({ ratio: 0.9 });
    await expect(dialog.getByText(/^Time .* \(x\): “Failure date” holds dates, not numbers\. 1 more note above\.$/)).toBeVisible();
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

// Asked for less at once: the time, its unit and how each row ended; a count or an inspection range
// shows when the file has one.
const life = (extra = "", cells = []) => csv("lives.csv", `hours,status${extra}\n`
  + [[120, "Failed"], [340, "Failed"], [560, "Running"], [700, "Running"], [815, "Failed"]]
    .map((r, i) => [...r, ...(cells[i] || [])].join(",")).join("\n") + "\n");
const newDataset = async (page, file) => {
  await open(page, "/data");
  await page.getByRole("button", { name: "New dataset" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.locator('input[type="file"]').setInputFiles(file);
  await expect(dialog.getByRole("combobox", { name: /\(x\)$/ })).toBeVisible({ timeout: 20_000 });
  return dialog;
};
const asked = (dialog) => dialog.locator(".xcn").first().getByRole("combobox").evaluateAll((els) => els.map((e) => e.getAttribute("aria-label")));

for (const width of [1440, 400]) {
  test(`a time and a status are all a plain file is asked for at ${width} px`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height: 850 });
    const dialog = await newDataset(page, life());
    expect(await asked(dialog)).toEqual(["Time to failure (x)", "Unit of the values", "Failed or still running (c)"]);
    await expect(dialog.getByRole("button", { name: "Create dataset" })).toBeEnabled();
    // The range is one line away, the count under More columns.
    await dialog.getByRole("button", { name: "Or a range, if found at an inspection" }).click();
    await expect(dialog.getByRole("combobox", { name: "Last seen working (xl)" })).toBeVisible();
    await dialog.getByRole("button", { name: /^More columns/ }).click();
    await expect(dialog.getByRole("combobox", { name: "How many units (n)" })).toBeVisible();
    await expectHealthy(page, problems, { label: `a plain file at ${width}` });
  });
}

test("a count shows already picked, and a column that may be one is offered with one tap", async ({ page, problems }) => {
  const dialog = await newDataset(page, life(",qty", [[3], [1], [12], [40], [2]]));
  await expect(dialog.getByRole("combobox", { name: "How many units (n)" })).toContainText("qty");
  await page.keyboard.press("Escape");

  const other = await newDataset(page, life(",parts", [[3], [1], [12], [40], [3]]));
  const count = other.getByRole("combobox", { name: "How many units (n)" });
  await expect(count).toContainText("none");
  await expect(other.getByText("“parts” holds whole numbers and is used as a covariate.")).toBeVisible();
  await other.getByRole("button", { name: "Use it as the count" }).click();
  await expect(count).toContainText("parts");
  await expect(other.getByText("holds whole numbers")).toHaveCount(0);
  await expect(other.getByText("Every column has a role.")).toBeVisible();
  // Taken back out by hand, the row stays where it is and asks again.
  await count.click();
  await page.getByRole("option", { name: "— none —" }).click();
  await expect(count).toBeVisible();
  await expect(other.getByRole("button", { name: "Use it as the count" })).toBeVisible();
  await expectHealthy(page, problems, { label: "a count" });
});

test("an inspection range shows picked; a blank time, or none, opens it", async ({ page, problems }) => {
  const inspected = await newDataset(page, csv("inspected.csv", "last_ok_hours,found_failed_hours\n400,600\n600,800\n1000,\n"));
  await expect(inspected.getByRole("combobox", { name: "Last seen working (xl)" })).toContainText("last_ok_hours");
  await expect(inspected.getByRole("combobox", { name: "Found failed (xr)" })).toContainText("found_failed_hours");
  await page.keyboard.press("Escape");

  const blank = await newDataset(page, csv("blank.csv", "hours,status,first_check,second_check\n120,Failed,,\n,Failed,300,400\n700,Running,,\n"));
  await expect(blank.locator(".xcn-issue", { hasText: /1 row has no value in “hours”.*give that row a range/ })).toBeVisible();
  await expect(blank.getByRole("combobox", { name: "Found failed (xr)" })).toBeVisible();
  await page.keyboard.press("Escape");

  const none = await newDataset(page, life());
  await expect(none.getByRole("combobox", { name: "Found failed (xr)" })).toHaveCount(0);
  await none.getByRole("combobox", { name: "Time to failure (x)" }).click();
  await page.getByRole("option", { name: "— pick a column —" }).click();
  await expect(none.getByRole("combobox", { name: "Found failed (xr)" })).toBeVisible();
  await expect(none.getByText("If you only know it was found failed at an inspection, give a range instead.").first()).toBeVisible();
  await expectHealthy(page, problems, { label: "a range" });
});

test("a saved count and range show when the reading is changed, and in Edit fit", async ({ page, request, problems }) => {
  const made = await (await request.post("/api/datasets/paste", { data: { name: `Counted ranges ${Date.now()}`,
    content: "seen_ok,found_bad,how_many\n400,600,3\n600,800,2\n800,1000,4\n1000,,9\n" } })).json();
  const reading = { xl: "seen_ok", xr: "found_bad", n: "how_many", unit: "Hours" };
  expect((await request.put(`/api/datasets/${made.id}/reading`, { data: { reading } })).ok()).toBe(true);
  await open(page, `/data/${made.id}`);
  await page.getByRole("button", { name: /^Change/ }).first().click();
  const change = page.getByRole("region", { name: "Change how the columns are read" });
  for (const [name, col] of [["Last seen working (xl)", "seen_ok"], ["Found failed (xr)", "found_bad"], ["How many units (n)", "how_many"]]) {
    await expect(change.getByRole("combobox", { name })).toContainText(col);
  }
  const saved = await request.post("/api/models", { multipart: { name: `Counted ranges ${Date.now()}`, dataset_id: made.id, distribution: "weibull",
    xl: "seen_ok", xr: "found_bad", n: "how_many", unit: "hours" } });
  expect(saved.ok(), await saved.text()).toBe(true);
  await open(page, `/models/m/${(await saved.json()).id}`);
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.locator(".ovm-item", { hasText: "Edit fit" }).first().click();
  const pane = page.locator(".ef-pane");
  for (const [name, col] of [["Last seen working (xl)", "seen_ok"], ["Found failed (xr)", "found_bad"], ["How many units (n)", "how_many"]]) {
    await expect(pane.getByRole("combobox", { name })).toContainText(col);
  }
  await expectHealthy(page, problems, { label: "Edit fit with a range" });
});
