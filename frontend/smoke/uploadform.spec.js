// The upload form every fit and the Data section share: a file of dates has its days worked out in
// the form; closing it half done asks first; and at the Free plan's limit of saved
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
    // The columns wait behind a link while the days are still to be added.
    await dialog.getByRole("button", { name: "Or pick the columns yourself" }).click({ timeout: 20_000 });
    await dialog.getByRole("combobox", { name: /^Time .* \(x\)$/ }).click();
    await page.getByRole("option", { name: "Failure date" }).click();
    // Beside the column, whole, and scrolled to; the footer names it before asking for the next column.
    const note = dialog.locator(".xcn-issue", { hasText: "holds dates" });
    await expect(note).toContainText("Add the days with “Get the days from the dates” above");
    await expect(note).toBeInViewport({ ratio: 0.9 });
    await expect(dialog.getByText(/^Time .* \(x\): “Failure date” holds dates: add the days from them above\. 1 more note above\.$/)).toBeVisible();
    // The preview calls it a date, as the note does.
    await expect(dialog.getByRole("columnheader", { name: /Failure date/ })).toContainText("date");
    await expect(dialog.getByRole("columnheader", { name: /Work order/ })).toContainText("text");
    await expectHealthy(page, problems, { label: `a date as the time at ${width}` });
  });
}

const panel = (dialog) => dialog.getByRole("region", { name: "Get the days from the dates" });

for (const width of [1440, 400]) {
  test(`failure dates become days since a start date, and fit a repairable model, at ${width} px`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 850 });
    await open(page, "/models/recurrent/new");
    await page.getByText("Fit to event data", { exact: true }).first().click();
    await page.getByText("Upload a file", { exact: true }).first().click();
    await page.locator('input[type="file"]').first().setInputFiles(DATED);
    const dialog = page.getByRole("dialog");
    const days = panel(dialog);
    await expect(days.getByText("The first date in the file is 26 Feb 2024.")).toBeVisible({ timeout: 20_000 });
    await expect(days.getByRole("button", { name: "Add the days" })).toBeDisabled();
    // A record that ends before its last failure is refused by name, and nothing changes.
    await days.getByLabel("Start date").fill("1/1/2024");
    await days.getByLabel("Last day of the record").fill("1/8/2024");
    await days.getByLabel("Last day of the record").press("Tab");
    await days.getByRole("button", { name: "Add the days" }).click();
    await expect(days.getByText("The last date, 14 Nov 2024, is after the end of the record.")).toBeVisible();
    await days.getByLabel("Last day of the record").fill("31/12/2024");
    await days.getByLabel("Last day of the record").press("Tab");
    await days.getByRole("button", { name: "Add the days" }).click();
    await expect(dialog.getByText("Added “Days since 1 Jan 2024” to 4 rows.")).toBeVisible({ timeout: 20_000 });
    await expect(days).toHaveCount(0);
    await expect(dialog.getByRole("columnheader", { name: /Days since 1 Jan 2024/ })).toBeVisible();
    const name = `Dated ${width} ${Date.now()}`;
    await dialog.getByLabel("Dataset name").fill(name);
    await dialog.getByRole("button", { name: "Create dataset" }).click();
    await expect(dialog).toHaveCount(0, { timeout: 20_000 }); // saved: the form says the same reading before it is
    // The reading it leaves is a repairable one: one item, its days, the record's end.
    await expect(page.getByText("Record ends at = 365 days")).toBeVisible({ timeout: 20_000 });
    await expectHealthy(page, problems, { label: `days from dates at ${width}` });
    const sets = await (await request.get("/api/datasets")).json();
    const made = (sets.datasets || sets).find((d) => d.name === name);
    expect(made.tags).toContain("Repairable");
    await request.delete(`/api/datasets/${made.id}`);
  });
}

test("fitted and failed dates become each unit's life, and no failure date is still running", async ({ page, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv("pumps.csv",
    "Tag,Fitted,Failed\nP1,01/02/2024,03/04/2024\nP2,01/02/2024,\nP3,05/03/2024,06/07/2024"));
  const dialog = page.getByRole("dialog");
  const days = panel(dialog);
  await expect(days.getByRole("combobox", { name: "Counted from" })).toContainText("on the same row", { timeout: 20_000 });
  // Dates that read both ways say which way they're read, and can be turned round.
  await expect(days.getByText("Dates are read day first: 03/04/2026 is 3 Apr 2026.")).toBeVisible();
  await days.getByRole("combobox", { name: "Days up to" }).click();
  await page.getByRole("option", { name: "Failed" }).click();
  await days.getByLabel("Still running on").fill("1/6/2024");
  await days.getByLabel("Still running on").press("Tab");
  await days.getByRole("button", { name: "Add the days" }).click();
  await expect(dialog.getByText("Added “Days from Fitted to Failed” to 3 rows, 1 of them still running.")).toBeVisible({ timeout: 20_000 });
  await expect(dialog.getByRole("cell", { name: "running", exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Create dataset" })).toBeEnabled();
  await expectHealthy(page, problems, { label: "lives from dates" });
});

test("units in service before the first removal on file are counted, and read as late entries", async ({ page, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv("removals.csv",
    "Unit,Installed,Removed\nA,2025-01-01,2026-01-11\nB,2025-12-22,2026-02-01\nC,2026-01-21,2026-03-02\nD,2024-06-01,2026-03-20"));
  const dialog = page.getByRole("dialog");
  const days = panel(dialog);
  await expect(days.getByTestId("d2d-in-before")).toHaveText("Went in before the first Removed on file (11 Jan 2026): 3 of 4.", { timeout: 20_000 });
  await days.getByLabel("First day of the record").fill("1/1/2026");
  await days.getByLabel("First day of the record").press("Tab");
  await days.getByRole("button", { name: "Add the days" }).click();
  await expect(dialog.getByText("and “Observed from (days)”: 3 in service before the record started")).toBeVisible({ timeout: 20_000 });
  await expect(dialog.getByRole("columnheader", { name: /Observed from \(days\)/ })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Create dataset" })).toBeEnabled();
  await expectHealthy(page, problems, { label: "late entries from dates" });
});

test("days since the one before: the life fit says they're all one machine, and the repairable fit adds them up", async ({ page, request, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv("k101.csv", "Item,Failure date\n"
    + ["2024-02-26", "2024-07-20", "2024-08-21", "2024-11-14", "2024-11-15", "2025-01-30"].map((d) => `K-101,${d}`).join("\n")));
  const dialog = page.getByRole("dialog");
  const days = panel(dialog);
  // One date column and one machine down the file: counted from the failure before it, with nothing to set.
  await expect(days.getByRole("combobox", { name: "Counted from" })).toContainText("The failure before it, for the same Item", { timeout: 20_000 });
  await expect(days.getByText("The first failure has nothing before it, so it's left out.")).toBeVisible();
  const name = `Gaps ${Date.now()}`;
  await dialog.getByLabel("Dataset name").fill(name);
  // The form's own button adds them on the way.
  await dialog.getByRole("button", { name: "Add the days and create" }).click();
  const note = page.getByText("All 5 rows are K-101");
  await expect(note).toBeVisible({ timeout: 20_000 });
  // The note stays on the result, and its button carries the data across (leaving a fit asks first
  // only for a link away; this is the way on).
  await page.getByRole("button", { name: "Fit Weibull" }).click();
  await expect(page.getByText("This fit isn't saved yet.")).toBeVisible({ timeout: 30_000 });
  await expect(note).toBeVisible();
  await page.getByRole("button", { name: "Fit a repairable model" }).click();
  await expect(page).toHaveURL(/\/models\/recurrent\/new\?dataset=/);
  // The app made that column, so it adds the days up without asking, and says so.
  await expect(page.getByText("Days since the failure before summed").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/^The times between failures were added up/)).toBeVisible();
  await expect(page.getByText(/^Counted from: \d{1,2} \w{3} \d{4}, the first failure, which is day 0\. The 5 failures after it/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Sum the gaps" })).toHaveCount(0);
  // One machine: no systems to choose between, and the usual model is a line to open.
  await expect(page.getByRole("radiogroup", { name: "Which systems" })).toHaveCount(0);
  await expect(page.getByRole("radiogroup", { name: "Kind of model" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^How it's modelled/ })).toBeVisible();
  // The dates run beside the days, so the end of the record can be given as a date.
  await page.getByLabel("Or the date it ended").fill("31 Mar 2025");
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("When the record ended", { exact: true })).toHaveValue("399");
  await page.getByRole("button", { name: /^Fit Crow/ }).click();
  await expect(page.getByLabel("Model name")).toBeVisible({ timeout: 30_000 });
  // A fit not saved: the menu asks before leaving.
  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  const ask = page.getByRole("alertdialog", { name: "Leave without saving this fit?" });
  await ask.getByRole("button", { name: "Keep fitting" }).click();
  await expect(page).toHaveURL(/\/models\/recurrent\/new/);
  await expectHealthy(page, problems, { label: "one machine's gaps" });
  const sets = await (await request.get("/api/datasets")).json();
  // Once: the file's dataset and the one with its gaps added up.
  const made = (sets.datasets || sets).filter((x) => x.name.startsWith(name));
  expect(made.map((d) => d.name).sort()).toEqual([name, `${name} (gaps summed)`]);
  for (const d of made) await request.delete(`/api/datasets/${d.id}`);
});

test("three columns to read: the item is in the open, and what a date list doesn't need stays folded", async ({ page, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(DATED);
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Or pick the columns yourself" }).click({ timeout: 20_000 });
  await expect(dialog.getByRole("combobox", { name: /\(i\)$/ })).toBeVisible();
  await expect(dialog.getByRole("button", { name: /^More columns/ })).toHaveAttribute("aria-expanded", "false");
  await expect(dialog.getByRole("button", { name: /^Or (a range|each row)/ })).toHaveAttribute("aria-expanded", "false");
  await expectHealthy(page, problems, { label: "three columns" });
});

test("pasted values: the heading and blank lines are said to be left out", async ({ page, request }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Paste or type", { exact: true }).first().click();
  await page.getByRole("textbox").last().fill("Hours\n120\n340\n\n560\n610");
  await page.getByRole("button", { name: /^Use these values|^Use/ }).first().click();
  await expect(page.getByText("Not counted as values: line 1 (“Hours”) as the heading, and 1 blank line.")).toBeVisible({ timeout: 20_000 });
  const sets = await (await request.get("/api/datasets")).json();
  for (const d of (sets.datasets || sets).filter((x) => /^Pasted/i.test(x.name))) await request.delete(`/api/datasets/${d.id}`);
});

test("Escape asks before a chosen file is thrown away, and closes at once with nothing chosen", async ({ page }) => {
  await open(page, "/data");
  await page.getByRole("button", { name: /New dataset/ }).first().click();
  const dialog = page.getByRole("dialog").first();
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: /New dataset/ }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(DATED);
  await expect(dialog.getByText("failures.csv")).toBeVisible({ timeout: 20_000 });
  await page.keyboard.press("Escape");
  const ask = page.getByRole("alertdialog", { name: "Discard this dataset?" });
  await expect(ask).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(ask).toHaveCount(0);
  await expect(dialog.getByText("failures.csv")).toBeVisible();
  await page.keyboard.press("Escape");
  await ask.getByRole("button", { name: /Discard/ }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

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
}

for (const fit of FITS) {
  test(`${fit[0]} says the datasets are used up before a file is picked`, async ({ page, problems }) => {
    await freePlan(page, 3);
    await uploadStep(page, fit);
    const notice = page.locator(".pro-prompt", { hasText: LIMIT });
    await expect(notice).toContainText("You can still fit a dataset under Saved data.");
    // The life fit takes no file at the limit: the note stands where the box was, and the button says what's left.
    if (fit[0].startsWith("/models/new")) {
      await expect(page.locator(".dropzone")).toHaveCount(0);
      await expect(page.getByText("Choose Saved data to continue")).toBeVisible();
    } else await expect(page.locator(".dropzone")).toBeVisible();
    await expect(notice.getByRole("link", { name: "your datasets" })).toHaveAttribute("href", "/data");
    await expectHealthy(page, problems, { label: `${fit[0]} at the limit` });
  });
}

test("the condition and life page's upload dialog says it too, and under the limit nothing does", async ({ page, problems }) => {
  await freePlan(page, 3);
  await open(page, "/models/joint/new");
  await page.getByRole("button", { name: "Upload or paste a new dataset…" }).click();
  await expect(page.getByRole("dialog").locator(".pro-prompt", { hasText: LIMIT })).toBeVisible();
  await expect(page.getByRole("dialog").getByRole("textbox")).toHaveCount(0); // no form that can't be sent
  await page.unrouteAll({ behavior: "wait" });
  await freePlan(page, 2);
  await uploadStep(page, FITS[0]);
  await expect(page.locator(".pro-prompt")).toHaveCount(0);
  await expectHealthy(page, problems, { label: "under the limit" });
});

// Said before the work: the page where a new model starts, and the dialog that would save a diagram.
test("a new model and a new diagram say up front that they can't be saved at the limit", async ({ page, problems }) => {
  await page.route("**/api/config", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), billing: true } });
  });
  const caps = { models: 3, rbds: 1 };
  await page.route("**/api/billing", (route) => route.fulfill({ json: {
    billing_enabled: true, admin: false, plan: "free", plan_caps: caps, caps, usage: { models: 3, rbds: 1 },
  } }));
  await open(page, "/models/new");
  await expect(page.locator(".pro-prompt")).toContainText("limit of 3 models, so a new one can't be saved. You can still make one");
  await open(page, "/systems/b");
  await expect(page.locator(".pro-prompt")).toContainText("limit of 1 RBD, so a new one can't be saved");
  await page.getByRole("button", { name: /^Save/ }).first().click();
  // The ways on, not a form that can't be sent.
  const dialog = page.getByRole("dialog", { name: "Save RBD" });
  await expect(dialog.locator(".pro-prompt")).toContainText("limit of 1 RBD, so a new one can't be saved");
  await expect(dialog.getByRole("textbox")).toHaveCount(0);
  await expect(dialog.getByRole("link", { name: "Open your RBDs to delete one" })).toHaveAttribute("href", "/systems/rbds");
  await expect(dialog.getByRole("button", { name: "Download picture" })).toBeVisible();
  await dialog.getByRole("button", { name: "Keep working" }).click();
  await expect(dialog).toHaveCount(0);
  await expectHealthy(page, problems, { label: "a new diagram at the limit" });
});

// The same words in the same place, with the way to the plans, whichever dialog takes the last place.
test("the save that takes the Free plan's last place says so first in its dialog", async ({ page, problems }) => {
  await page.route("**/api/config", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), billing: true } });
  });
  const caps = { datasets: 3, rbds: 1, fault_trees: 1, fleets: 1 };
  await page.route("**/api/billing", (route) => route.fulfill({ json: {
    billing_enabled: true, admin: false, plan: "free", plan_caps: caps, caps, usage: { datasets: 2, rbds: 0, fault_trees: 0, fleets: 0 },
  } }));
  for (const [path, button, name, words] of [
    ["/systems/b", /^Save/, "Save RBD", "The Free plan keeps 1 RBD"],
    ["/systems/fault-trees/new", "Save", "Save fault tree", "The Free plan keeps 1 fault tree"],
    ["/forecasts", "New forecast", "New fleet forecast", "The Free plan keeps 1 fleet forecast"],
    ["/data", "New dataset", "New dataset", "the last of the 3 datasets the Free plan keeps"],
  ]) {
    await open(page, path);
    await page.getByRole("button", { name: button }).first().click();
    const dialog = page.getByRole("dialog", { name });
    const note = dialog.locator(".modal-body .pro-prompt");
    await expect(note, name).toContainText(words);
    await expect(note.getByRole("link", { name: "See what Pro adds" }), name).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Close", exact: true }), name).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog, name).toHaveCount(0);
  }
  await expectHealthy(page, problems, { label: "the last place" });
});

test("a run that isn't there says how long runs are kept, and Try again isn't offered", async ({ page }) => {
  const retention = { days: 7, plan: "free", free_days: 7, pro_days: 90,
    text: "Runs are kept for 7 days on the free plan. Pro keeps them for 90 days." };
  await page.route("**/api/rbd-runs?*", (route) => route.fulfill({ json: { runs: [], more: false, kept_days: 7, retention } }));
  await open(page, "/systems/runs/gone-123");
  await expect(page.getByText("This run isn't there any more, or isn't yours.")).toBeVisible();
  await expect(page.locator(".pro-prompt")).toContainText(retention.text);
  await expect(page.locator(".pro-prompt").getByRole("link", { name: "See what Pro adds" })).toHaveAttribute("href", "/billing");
  await expect(page.getByRole("link", { name: "See all simulation runs" })).toHaveAttribute("href", "/systems/runs");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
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

test("a paste of dates goes on to the form that works the days out, and its dataset takes the model's name", async ({ page, request, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Paste or type", { exact: true }).first().click();
  await page.locator("textarea").first().fill(["Tag\tFitted\tFailed", "P-1\t14/03/2024\t02/06/2024", "P-2\t18/03/2024\t01/09/2024",
    "P-3\t02/04/2024\t28/07/2024", "P-4\t11/04/2024\t30/12/2024", "P-5\t15/04/2024\t09/10/2024"].join("\n"));
  await page.getByRole("button", { name: "Use these values" }).click();
  await expect(page.getByText(/This paste holds dates/)).toBeVisible();
  await page.getByRole("button", { name: "Get the days from the dates" }).click();
  await expect(panel(page.getByRole("dialog"))).toBeVisible({ timeout: 20_000 });
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  // The paste is still in its box: nothing's lost, so nothing is asked.
  await expect(page.locator("textarea").first()).toHaveValue(/P-1/);
  // Lengths of time: used as they are, saved for the day, then named after the model saved from them.
  await page.locator("textarea").first().fill("80\n167\n117\n263\n177");
  await page.getByRole("button", { name: "Use these values" }).click();
  await page.getByRole("combobox", { name: "Unit of the times" }).fill("Days");
  await page.getByRole("button", { name: /^Fit Weibull/ }).click();
  const name = `Smoke paste ${Date.now()}`;
  await page.getByRole("textbox", { name: /name/i }).first().fill(name, { timeout: 20_000 });
  await page.getByRole("button", { name: "Save this model" }).click();
  await expect.poll(async () => (await (await request.get("/api/datasets")).json()).datasets.some((d) => d.name === `${name}, pasted values`))
    .toBe(true);
  await expectHealthy(page, problems, { label: "a paste of dates" });
});

test("rows entered twice are named under the table, before the button", async ({ page, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv("seals.csv", ["Serial,Life,Status", "S07,1200,failed", "S08,3400,still fitted",
    "S08,3400,still fitted", "S09,960,failed", "S10,2100,failed"].join("\n")));
  const dialog = page.getByRole("dialog");
  const note = dialog.getByText("Row 3 repeats an earlier row exactly (S08), so it is counted twice.");
  await expect(note).toBeInViewport({ timeout: 20_000 });
  await dialog.getByRole("button", { name: "Leave out the repeated rows" }).click();
  await expect(note).toHaveCount(0);
  await expect(dialog.getByText("Left out 1 row. The dataset is saved without it.")).toBeVisible();
  await expectHealthy(page, problems, { label: "repeated rows on upload" });
});

test("a saved model's calculator opens on the time last asked about", async ({ page, problems }) => {
  await open(page, "/models/m/sample-model-pumps-weibull?tab=calc");
  await page.getByRole("textbox", { name: "At age", exact: true }).fill("12");
  await expect(page.locator(".calc-answer")).toContainText("at 12 months");
  await open(page, "/models/m/sample-model-pumps-weibull?tab=calc");
  await expect(page.locator(".calc-answer")).toContainText("at 12 months");
  await expectHealthy(page, problems, { label: "the calculator reopened", chart: true });
});

// 158 returns at six whole-month ages were read as exact ages and forecast 747, where the same
// returns as "during that month" forecast 454. The form sees the heap and asks; the ranges are what's fitted.
for (const width of [1440, 400]) {
  test(`failures counted by the month: the form asks what an age means, at ${width} px`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, "/models/new?mode=data");
    await page.getByText("Upload a file", { exact: true }).first().click();
    const name = `returns-${width}-${Date.now()}`;
    await page.locator('input[type="file"]').first().setInputFiles(csv(`${name}.csv`,
      "age_months,status,units\n1,F,5\n2,F,8\n3,F,9\n4,F,12\n4,S,300\n5,S,280\n6,S,310"));
    const box = page.getByRole("region", { name: "Whole months: exact ages, or ranges?" });
    await expect(box).toContainText("34 failures at 4 whole ages, 1 to 4 months", { timeout: 20_000 });
    await expect(box.getByRole("button", { name: "Read as ranges" })).toBeDisabled();
    await box.getByRole("combobox", { name: "An age of 3 means" }).click();
    await page.getByRole("option", { name: "During month 3: between 2 and 3 months" }).click();
    await box.getByRole("button", { name: "Read as ranges" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("34 failures are read as ranges, from “age_months from” to “age_months to”.")).toBeVisible();
    await expect(box).toHaveCount(0);
    // The line under the statuses counts rows, since a row stands for many units.
    await expect(dialog.getByText("Read as 4 rows failed · 3 rows still running")).toBeVisible();
    await dialog.getByRole("button", { name: /^(Create|Save) (the )?dataset|^Continue|^Use/ }).first().click();
    await expect.poll(async () => {
      const all = (await (await request.get("/api/datasets")).json()).datasets;
      const d = all.find((x) => x.name === name);
      return d ? (await (await request.get(`/api/datasets/${d.id}`)).json()).reading : null;
    }).toMatchObject({ x: "", xl: "age_months from", xr: "age_months to", c: "status", n: "units" });
    await expectHealthy(page, problems, { label: `whole months at ${width}` });
  });
}

// Success or failure trials: the trials are the clock and each block's failures its count, with no column to change.
test("a file of trials and failures fits as counts, and one with no system column is asked about before the save", async ({ page, problems }) => {
  const pick = async (name, text) => {
    await open(page, "/models/recurrent/new");
    await page.getByText("Fit to event data", { exact: true }).first().click();
    await page.getByText("Upload a file", { exact: true }).first().click();
    await page.locator('input[type="file"]').first().setInputFiles({ name, mimeType: "text/csv", buffer: Buffer.from(text) });
    return page.getByRole("dialog");
  };
  let form = await pick("phase1.csv", "test_hours,failure_mode\n22.1,C\n83.4,C\n118.4,A\n173.9,D\n216.7,C\n");
  await form.getByLabel(/^No status column/).check();
  await expect(form.getByRole("button", { name: "Create dataset" })).toBeDisabled();
  await form.getByLabel(/^No item column/).check();
  // One design's test: its failure modes are read, as a machine's would be.
  await expect(form.getByRole("combobox", { name: /^Failure mode/ })).toContainText("failure_mode");
  await expect(form.getByRole("button", { name: "Create dataset" })).toBeEnabled();

  form = await pick("igniter.csv", "item,trials,failures\nigniter,20,8\nigniter,40,5\nigniter,60,4\nigniter,80,2\nigniter,100,2\n");
  await expect(form.getByLabel("No status column: each row counts its failures")).toBeChecked();
  await form.getByRole("button", { name: "Create dataset" }).click();
  await expect(page.getByRole("radio", { name: "Counts at inspections" })).toBeChecked();
  await page.getByRole("button", { name: /^Fit Crow/ }).click();
  await expect(page.getByText(/8\.37/).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("reliability now 88.0% a trial (78.6% to 93.3%, 90% two-sided)")).toBeVisible();
  await expectHealthy(page, problems, { label: "growth from trials", chart: true });
});

// Which supplier is worse: from the fit page to the comparison, which is there again on coming back.
test("a supplier column leads from the fit to a comparison, kept on coming back and named in Share", async ({ page, problems }) => {
  const rows = ["A", "B"].flatMap((s, k) => Array.from({ length: 12 }, (_, i) => `${s}${i},${s},${20 + i * 5 - k * 9},${i < 8 ? "Failed" : "Running"}`));
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv(`two-suppliers-${Date.now()}.csv`, `serial,supplier,months,status\n${rows.join("\n")}`));
  await page.getByRole("dialog").getByRole("button", { name: "Create dataset" }).click({ timeout: 20_000 });
  await expect(page.getByText("A life for each supplier, side by side:")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("link", { name: "compare the groups ›" }).click();
  const card = page.locator(".cg-card");
  await expect(card.getByText("Log-rank p-value")).toBeVisible({ timeout: 30_000 });
  // A shorter window, compared: that's the comparison to come back to.
  await card.getByLabel("Compare up to").fill("30");
  await card.getByRole("button", { name: "Compare again" }).click();
  await expect(card.getByText(/Failed by 30 months, B/).first()).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Reports" }).first().click();
  await expect(page).toHaveURL(/\/reports/);
  await page.goBack();
  await expect(card.getByText(/Failed by 30 months, B/).first()).toBeVisible({ timeout: 30_000 });
  await expect(card.getByLabel("Compare up to")).toHaveValue("30");
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.locator(".ovm-item", { hasText: "Share" }).first().click();
  await expect(page.getByRole("dialog")).toContainText("The comparison isn't included");
  await expectHealthy(page, problems, { label: "compare from the fit" });
});

test("a growth plan is entered as an MTBF and a growth rate", async ({ page, problems }) => {
  await open(page, "/models/recurrent/new");
  await page.getByText("From parameters", { exact: true }).click();
  await page.getByLabel("Model name").fill("Growth plan");
  await page.getByRole("radio", { name: "MTBF and growth rate" }).click();
  await page.getByLabel("First phase, test time").fill("200");
  await page.getByLabel("Average MTBF in it").fill("120");
  await page.getByLabel("Planned test time, in all").fill("1000");
  await expect(page.getByText("Enter a growth rate between 0 and 1 (a number).")).toBeVisible();
  await page.getByLabel("Growth rate", { exact: true }).fill("0.35");
  await expect(page.getByText(/MTBF at 1,000.*324.3/)).toBeVisible();
  await expectHealthy(page, problems, { label: "growth plan form" });
});

// Units first watched when they were already old, and rows that stand for several: the comparison counts both.
test("comparing groups counts each unit from the age it was first watched, and says so", async ({ page, problems }) => {
  const rows = ["HX-8", "KV-10"].flatMap((m, k) => Array.from({ length: 40 }, (_, i) =>
    `${m},${(i * 7) % 60},${70 + ((i * 13) % 90) + k * 12},${i % 3 ? 0 : 1},${1 + (i % 4)}`));
  await open(page, "/data");
  await page.getByRole("button", { name: /New dataset/ }).click();
  await page.locator('input[type="file"]').first().setInputFiles(csv(`drives-${Date.now()}.csv`, `model,entry_age_days,exit_age_days,failed,count\n${rows.join("\n")}`));
  await page.getByRole("button", { name: "Create dataset" }).click({ timeout: 20_000 });
  await expect(page).toHaveURL(/\/data\/[^?]+$/, { timeout: 30_000 });
  await page.goto(`${page.url()}?compare=model&run=1`);
  const card = page.locator(".cg-card");
  const line = card.getByText(/still running \(from “failed”\)/);
  await expect(line).toContainText("with “count” units a row, each watched from “entry_age_days”", { timeout: 30_000 });
  // A model's drives run side by side: the column is their group, not one unit's stretches of life.
  await expect(card.getByText("has several rows here")).toHaveCount(0);
  await expect(card.getByRole("rowheader", { name: /^Failures a year\s*\(90% CI\)$/ })).toBeVisible();
  const before = await card.getByTestId("cg-weibull").innerText();
  await card.getByRole("combobox", { name: "Observed from" }).click();
  await page.getByRole("option", { name: "— all from new —" }).click();
  await card.getByRole("button", { name: "Compare again" }).click();
  await expect(line).not.toContainText("each watched from", { timeout: 30_000 });
  // How many units that counts from new, beside the answer.
  await expect(card.getByText(/entered late in this data/)).toBeVisible();
  expect(await card.getByTestId("cg-weibull").innerText()).not.toBe(before);
  await expectHealthy(page, problems, { label: "compare with entry ages", chart: true });
});

// Cracks found at inspections: compared by the window each lies in, with the boxes never found cracked still running.
test("groups whose failures were found at inspections are compared by the windows", async ({ page, problems }) => {
  const rows = ["coastal", "inland"].flatMap((r, k) => Array.from({ length: 40 }, (_, i) => {
    const seen = 100_000 * (1 + ((i * 7) % (6 + 4 * k)));
    const crack = k === 0 || i % 5 !== 0;
    return `${r[0]}${i},${r},${crack ? seen : 1_000_000},${crack ? seen + 100_000 : ""},${crack ? "cracked" : "no crack"}`;
  }));
  await open(page, "/data");
  await page.getByRole("button", { name: /New dataset/ }).click();
  await page.locator('input[type="file"]').first().setInputFiles(csv(`axle-boxes-${Date.now()}.csv`, `axle_box,route,km_last_clear,km_found_cracked,finding\n${rows.join("\n")}`));
  await page.getByRole("button", { name: "Create dataset" }).click({ timeout: 20_000 });
  await expect(page).toHaveURL(/\/data\/[^?]+$/, { timeout: 30_000 });
  const at = page.url();
  await page.goto(`${at}?compare=route&run=1`);
  const card = page.locator(".cg-card");
  await expect(card.getByText("Read as 72 found failed between “km_last_clear” and “km_found_cracked”, 8 still running.")).toBeVisible({ timeout: 30_000 });
  await expect(card.getByText("Log-rank p-value")).toBeVisible();
  await expect(card.getByRole("rowheader", { name: /^Failed by/ }).first()).toBeVisible();
  await expect(card.getByRole("rowheader", { name: /Average life/ })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "compare inspections", chart: true });
  // By the found age alone, the boxes still running have none: the answer says how many it left out.
  await card.getByRole("combobox", { name: "Found failed by" }).click();
  await page.getByRole("option", { name: "— the exact time is known —" }).click();
  await card.getByRole("combobox", { name: "Time column" }).click();
  await page.getByRole("option", { name: "km_found_cracked" }).click();
  await card.getByRole("button", { name: "Compare again" }).click();
  await expect(card.getByText(/8 rows left out: no time, or no group\./)).toBeVisible({ timeout: 30_000 });
  // The models that need exact ages say so in the list.
  await page.goto(`/models/new?dataset=${at.split("/").pop()}`);
  await page.getByText("Regression on Z", { exact: false }).first().click();
  await page.getByRole("combobox", { name: "Model", exact: true }).click();
  await expect(page.getByRole("option", { name: /Cox PH.*needs exact failure ages/ }).first()).toBeDisabled();
});

test("install and replaced years become ages, and a blank one is still running", async ({ page, problems }) => {
  await open(page, "/models/new?mode=data");
  await page.getByText("Upload a file", { exact: true }).first().click();
  await page.locator('input[type="file"]').first().setInputFiles(csv("register.csv", "position,site,install_year,replaced_year\n"
    + "PS-01,North,2003,2021\nPS-01,North,2021,\nPS-02,South,1998,2015\nPS-02,South,2015,\nPS-03,North,2001,2009\nPS-03,North,2009,2020\n"));
  const dialog = page.getByRole("dialog");
  const ages = dialog.getByRole("region", { name: "Get the ages from the years" });
  await expect(ages.getByText("2 rows have no replaced_year: read as still running in this year.")).toBeVisible({ timeout: 20_000 });
  // No year is taken for an age: the time waits to be picked.
  await dialog.getByRole("button", { name: "Or pick the columns yourself" }).click();
  await expect(dialog.getByRole("combobox", { name: /^Time .* \(x\)$/ })).toContainText("pick a column");
  await ages.getByLabel("Still running in").fill("2026");
  await ages.getByRole("button", { name: "Add the ages" }).click();
  await expect(dialog.getByText("Added “Years from install_year to replaced_year” to 6 rows, 2 of them still running.")).toBeVisible({ timeout: 20_000 });
  await expect(dialog.getByText("Read as 4 failed · 2 still running")).toBeVisible();
  await dialog.getByRole("button", { name: "Create dataset" }).click();
  await expect(page.getByText("Years from install_year to replaced_year (years)").first()).toBeVisible({ timeout: 20_000 });
  await expectHealthy(page, problems, { label: "ages from years" });
});
