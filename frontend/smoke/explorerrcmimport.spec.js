// An FMEA / RCM worksheet imported onto a position from the Explorer's RCM tab
// (the position row's menu, or the heading's ⋯ menu): upload, columns,
// preview, "Add to <position>", and the rows on the RCM tab. Importing it again
// adds nothing. The heading's ⋯ menu also downloads the position's RCM as CSV.
// It opens in the table area, the tree beside it (a pane, not a dialog); a phone: the row's ⋯
// button, and the pane takes the 400 px screen.
// The worksheet is smoke/fixtures/rcm-worksheet.csv (invented).
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { headItem } from "./explorer.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
const CSV = { name: "conveyor-fmea.csv", mimeType: "text/csv",
  buffer: readFileSync(new URL("./fixtures/rcm-worksheet.csv", import.meta.url)) };
// The same rows in a workbook, under a title row: the sheet step guesses the header.
const XLSX = { name: "conveyor-fmea.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  buffer: readFileSync(new URL("./fixtures/rcm-worksheet.xlsx", import.meta.url)) };

const table = (page) => page.getByRole("treegrid", { name: /and their RCM/ });
const trow = (page, name) => table(page).getByRole("row", { name: new RegExp(name) });
const rowMenu = (page, name) => page.getByRole("menu", { name: new RegExp(`^Actions for ${name}`) });
// The import pane: its heading says what and for which position ("Import a worksheet · <name>").
const dialogFor = (page, name) => page.getByRole("region", { name: "Import a worksheet" })
  .filter({ has: page.getByRole("heading", { name: `Import a worksheet · ${name}` }) });

async function chooseFile(page, name, file = CSV) {
  const d = dialogFor(page, name);
  await expect(d).toBeVisible();
  await d.locator("input[type=file]").setInputFiles(file);
  return d;
}

test("import a worksheet onto a position from the RCM tab, then again: nothing more", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  const tag = `i${Date.now()}`;
  const name = `Import conveyor ${tag}`;
  const pos = await postOk(request, `${M}/positions`, { name });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pos.id}&tab=rcm`);
  await expect(table(page)).toBeVisible();

  // The position row's menu.
  await trow(page, `^${name}`).locator(".tt-tree, .tt-l1").first().click({ button: "right" });
  const menu = rowMenu(page, name);
  await expect(menu.getByRole("menuitem", { name: "Import worksheet…" })).toBeVisible();
  await expect(menu.getByRole("menuitem", { name: "Export CSV" })).toBeVisible();
  await shot(page, "rcm-import-1-row-menu-1280");
  await menu.getByRole("menuitem", { name: "Import worksheet…" }).click();

  // A CSV goes straight to the columns; the preview says what it adds.
  const d = await chooseFile(page, name);
  await expect(page.getByRole("dialog")).toHaveCount(0); // a pane, the tree kept beside it
  await expect(trow(page, `^${name}`)).toBeVisible();
  const result = d.getByTestId("rcm-import-result");
  await expect(result).toContainText("Adds 2 functions · 3 functional failures · 4 failure modes · 3 tasks");
  await expect(d.locator(".import-pane-note")).toHaveText("Adds 2 functions · 3 functional failures · 4 failure modes · 3 tasks.");
  // Every column matched by name: one line says so, and opens to change them.
  const columns = d.getByRole("button", { name: /^Columns/ });
  await expect(columns).toContainText(/All \d+ matched by name/);
  await expect(d.getByText("Severity", { exact: true })).toHaveCount(0);
  await columns.click();
  await expect(d.getByText("Severity", { exact: true }).first()).toBeVisible();
  await result.scrollIntoViewIfNeeded();
  await shot(page, "rcm-import-2-preview-1280");
  await d.getByRole("button", { name: `Add to “${name}”` }).click();
  await expect(d).toHaveCount(0);
  // Too long for the heading's one line: cut short there, over no row, and read whole with Show all.
  const said = `Added 2 functions, 3 functional failures, 4 failure modes, 3 tasks to “${name}”.`;
  await expect(page.locator(".tt-msg")).toContainText(said);
  await expect(page.locator(".toast-msg")).toHaveCount(0);
  await shot(page, "rcm-import-3-said-1280");
  await page.locator(".tt-msg").getByRole("button", { name: "Show all" }).click();
  await expect(page.locator(".toast-msg")).toHaveText(said);
  await page.locator(".toast-screen").getByRole("button", { name: "Dismiss" }).click();

  // The rows are on the RCM tab, the position opened down to its failure modes.
  await expect(trow(page, "^Function: Move grain from the pit to the silo")).toBeVisible();
  await expect(trow(page, "^Failure mode: Belt torn")).toBeVisible();
  await expect(trow(page, "^Failure mode: Pull-wire switch stuck")).toBeVisible();
  await expect(trow(page, "^Failure mode: Head pulley bearing seizes")).toContainText("Replace at age");
  await shot(page, "rcm-import-3-rows-1280");

  // Again, from the heading's ⋯ menu: nothing new, so nothing to add.
  await (await headItem(page, "Import worksheet…")).click();
  const again = await chooseFile(page, name);
  await expect(again.getByTestId("rcm-import-result")).toContainText(`Nothing new: it's all on ${name} already.`);
  await expect(again.getByTestId("rcm-import-result")).toContainText("Already there, left as they are: 2 functions · 3 functional failures · 4 failure modes.");
  await expect(again.getByRole("button", { name: `Add to “${name}”` })).toBeDisabled();
  await expect(again.locator(".import-pane-note")).toHaveText("Nothing new to add.");
  // Esc with a file chosen asks first; Keep importing leaves it as it was.
  await page.keyboard.press("Escape");
  const ask = page.getByRole("alertdialog", { name: "Discard this import?" });
  await expect(ask).toBeVisible();
  await ask.getByRole("button", { name: "Keep importing" }).click();
  await expect(again.getByTestId("rcm-import-result")).toBeVisible();
  await again.getByRole("button", { name: "Back" }).click();
  await page.keyboard.press("Escape");
  await expect(again).toHaveCount(0);

  // Export CSV: the same columns the import reads.
  const exportCsv = await headItem(page, "Export CSV");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    exportCsv.click(),
  ]);
  expect(download.suggestedFilename()).toBe(`${name} RCM.csv`);
  const text = readFileSync(await download.path(), "utf8");
  // The FME(C)A's 21 columns sit between Consequence and Decision (blank for an unscored mode).
  const fmea = "Cause,Local effect,Next higher effect,Detection method,Severity,Occurrence,Detection,RPN,Action priority,Recommended action,Owner,Due date,"
    + "Action status,Failure rate,Time unit,Rate source,Mode ratio,Loss probability,Operating time,Mode criticality,Severity class";
  expect(text.split("\n")[0]).toBe("Position,Function,Function notes,Performance standard,Standard notes,Standard working,Functional failure,"
    + "Functional failure notes,Caused by (below),Failure mode,Effects,"
    + `Consequence,${fmea},Decision,Run-to-failure basis,Task,Interval,Interval unit,On found,Next one counts from,Evidence check,Failure mode notes,Evidence,What the evidence shows,`
    + "Labour hours,Trade,Tools,Spares,Consumables,Permits,Downtime hours,Cost each time,"
    + "Measuring point,Measuring unit,Alarm above,Alarm below,P-F interval,Time to act,Cost worked out,Not in that cost");
  // The sheet's Severity column is read as the score now (7), not kept as a note.
  expect(text).toContain(`${name},Move grain from the pit to the silo,,At least 40 t/h,,,Moves no grain,,,Belt torn,Line stops,`
    + `Operational,,,,,7${",".repeat(17)}On condition,,Walk the belt and look for damage,1,weeks,,`);

  await expectHealthy(page, problems, { label: "rcm worksheet import", root: ".tx" });
});

test("a pump's exported RCM goes on a like pump, each row at the same place inside it", async ({ page, request, problems }) => {
  const tag = `l${Date.now()}`;
  const make = async (path, data) => {
    const res = await request.post(`/api/maintenance/${path}`, { data });
    expect(res.ok()).toBeTruthy();
    return res.json();
  };
  const pumps = [];
  for (const n of [1, 2]) {
    const top = await make("positions", { name: `Pump set ${n} ${tag}` });
    const seal = await make("positions", { name: "Mechanical seal", parent_id: top.id });
    await make(`positions/${seal.id}/failure-modes`, { text: "Seal faces worn" }); // nothing decided yet
    pumps.push({ top, seal });
  }
  const csv = ["Position,Function,Functional failure,Failure mode,Consequence,Decision,Task,Interval,Interval unit",
    `Pump set 1 ${tag},Pump water,Delivers less,Shaft bends,Operational,,,,`,
    `Pump set 1 ${tag} › Mechanical seal,,,Seal faces worn,Operational,On condition,Check the seal ${tag},11,days`].join("\n");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pumps[1].top.id}&tab=rcm`);
  await page.getByRole("button", { name: `Actions for Pump set 2 ${tag}` }).first().click();
  const direct = page.getByRole("menuitem", { name: "Import worksheet…" });
  if (!(await direct.count())) await page.getByRole("menuitem", { name: "More", exact: true }).hover();
  // The entry says it takes the other pump's export.
  await expect(direct).toContainText("a like position's export");
  await direct.click();
  await page.locator("input[type=file][aria-label='Worksheet file']").setInputFiles({ name: "Pump set 1 RCM.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  const said = page.getByTestId("rcm-import-result");
  await expect(said).toContainText(`The sheet is for “Pump set 1 ${tag}”: each row goes on the same place in Pump set 2 ${tag}.`);
  await expect(said).toContainText("1 decision on a failure mode already there");
  await expect(page.getByTestId("rcm-import-positions")).toContainText("Mechanical seal — 1 decision · 1 task");
  await page.getByRole("button", { name: new RegExp(`^Add to “Pump set 2 ${tag}`) }).click();
  await expect(said).toHaveCount(0);
  const seal = await (await request.get(`/api/maintenance/positions/${pumps[1].seal.id}`)).json();
  expect(seal.tasks.map((t) => [t.name, t.interval, t.unit])).toEqual([[`Check the seal ${tag}`, 11, "days"]]);
  const first = await (await request.get(`/api/maintenance/positions/${pumps[0].seal.id}`)).json();
  expect(first.tasks).toEqual([]);
  await expectHealthy(page, problems, { label: "a like pump's RCM" });
});

test("a like position's checks: what isn't brought is said, and its own measuring points are added from there", async ({ page, request, problems }) => {
  const tag = `v${Date.now()}`;
  const [one, two] = [`P-01 Pump ${tag}`, `P-02 Pump ${tag}`];
  const from = await postOk(request, `${M}/positions`, { name: one });
  const to = await postOk(request, `${M}/positions`, { name: two });
  const fn = await postOk(request, `${M}/positions/${from.id}/functions`, { text: "Pump water" });
  const ff = await postOk(request, `${M}/functions/${fn.id}/failures`, { text: "Delivers none" });
  const mode = await postOk(request, `${M}/positions/${from.id}/failure-modes`, { text: "Bearing wears", functional_failure_id: ff.id });
  const worked = await postOk(request, "/api/strategy/analyses", { name: `Bearing: check interval ${tag}`, kind: "on_condition_interval",
    inputs: { pf_interval: 8, pf_unit: "weeks", act_time: 1 } });
  expect((await request.put(`${M}/failure-modes/${mode.id}/decision`, { data: { consequence: "operational", decision: {
    outcome: "on_condition", task: "Vibration check", interval: 4, interval_unit: "weeks", evidence: { type: "strategy_analysis", id: worked.id } } } })).ok()).toBeTruthy();
  const point = await postOk(request, `${M}/positions/${from.id}/points`, { name: "P-01-VIB", kind: "condition", unit: "mm/s", alarm_above: 7.1 });
  const taskOn = async (id) => (await (await request.get(`${M}/positions/${id}`)).json()).tasks[0];
  const check = await taskOn(from.id);
  expect((await request.patch(`${M}/tasks/${check.id}`, { data: { resources: { tools: [{ name: "P-01-VIB", qty: 1, note: "", point_id: point.id }] } } })).ok()).toBeTruthy();

  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${from.id}&tab=rcm`);
  const [download] = await Promise.all([page.waitForEvent("download"), (await headItem(page, "Export CSV")).click()]);
  const csv = readFileSync(await download.path(), "utf8");
  expect(csv).toContain("P-01-VIB,mm/s,7.1,,8 weeks,1 week");

  await open(page, `/asset-register/explorer?arrange=positions&sel=${to.id}&tab=rcm`);
  await (await headItem(page, "Import worksheet…")).click();
  const d = await chooseFile(page, two, { name: `${one} RCM.csv`, mimeType: "text/csv", buffer: Buffer.from(csv) });
  const left = d.getByTestId("rcm-import-left");
  await expect(left).toContainText("P-01-VIB, alarm above 7.1 mm/s — read by “Vibration check”");
  await expect(left).toContainText(`Bearing: check interval ${tag}`);
  await left.scrollIntoViewIfNeeded();
  await shot(page, "rcm-import-8-left-1440");
  await page.setViewportSize({ width: 400, height: 860 });
  await left.scrollIntoViewIfNeeded();
  await shot(page, "rcm-import-8-left-400");
  await d.getByRole("button", { name: /^Add to “P-02/ }).click();
  await expect(d.getByRole("textbox", { name: "Name" })).toHaveValue("P-02-VIB");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rcm-import-9-points-400");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(d.getByRole("button", { name: "Not now" })).toBeVisible();
  await shot(page, "rcm-import-9-points-1440");
  expect((await (await request.get(`${M}/positions/${to.id}`)).json()).measurement_points || []).toEqual([]); // nothing by itself
  await d.getByRole("button", { name: "Add 1 measuring point" }).click();
  await expect(d).toHaveCount(0);
  const lsa = await (await request.get(`${M}/tasks/${(await taskOn(to.id)).id}/lsa`)).json();
  expect(lsa.points.map((p) => [p.name, p.unit])).toEqual([["P-02-VIB", "mm/s"]]);
  expect(lsa.task.resources.tools.map((t) => [t.name, t.point_id])).toEqual([["P-02-VIB", lsa.points[0].id]]);

  // The copied check says how its interval was worked out, from the notes that came with it.
  const copied = (await (await request.get(`${M}/tasks/${(await taskOn(to.id)).id}/lsa`)).json());
  await open(page, `/asset-register/explorer?arrange=positions&sel=${to.id}&tab=rcm&fm=T:${copied.modes[0].id}:${copied.task.id}`);
  await expect(page.getByRole("group", { name: "Interval based on" })).toContainText("Every 4 weeks · from a P-F interval of 8 weeks, time to act 1 week, in its notes");
  await expect(page.getByText("Reads: P-02-VIB, mm/s")).toBeVisible();
  await page.getByRole("group", { name: "Interval based on" }).scrollIntoViewIfNeeded();
  await shot(page, "rcm-import-10-basis-1440");
  await page.getByRole("button", { name: /^Calculate: how often/ }).click(); // started from those notes
  await expect(page.getByRole("spinbutton", { name: "P-F interval" }).or(page.getByRole("textbox", { name: "P-F interval" }))).toHaveValue("8");
  await expectHealthy(page, problems, { label: "a like position's measuring points", root: ".tx" });
});

test("an export's names come back as they were entered, from the CSV and from the Excel file", async ({ page, request, problems }) => {
  const tag = `n${Date.now()}`;
  const names = ["=1+1 cracks", "+24 V lost", "-2 level leak", "@home fault", "'A' seal worn", "-5"].map((n) => (n === "-5" ? n : `${n} ${tag}`));
  const from = await postOk(request, `${M}/positions`, { name: `=Pump ${tag}` });
  const fn = await postOk(request, `${M}/positions/${from.id}/functions`, { text: `+24 V to the pump ${tag}` });
  for (const text of names) {
    const mode = await postOk(request, `${M}/positions/${from.id}/failure-modes`, { text, function_id: fn.id });
    const res = await request.patch(`${M}/failure-modes/${mode.id}`, { data: { severity: 7, effects: text } });
    expect(res.ok()).toBeTruthy();
  }
  // What was entered on a position: [failure mode, effects, severity].
  const entered = async (id) => {
    const { positions: [p] } = await (await request.get(`${M}/positions/${id}/rcm?scope=this`)).json();
    return p.functions.map((f) => [f.text, f.modes.map((m) => [m.text, m.effects, m.severity])]);
  };
  await page.setViewportSize({ width: 1440, height: 900 });
  // The workbook is the FME(C)A tab's.
  for (const [label, tab, mimeType] of [["Export CSV", "rcm", "text/csv"], ["Export Excel", "fmea", XLSX.mimeType]]) {
    await open(page, `/asset-register/explorer?arrange=positions&sel=${from.id}&tab=${tab}`);
    const item = await headItem(page, label);
    const [download] = await Promise.all([page.waitForEvent("download"), item.click()]);
    const like = await postOk(request, `${M}/positions`, { name: `Like pump ${label} ${tag}` });
    const res = await request.post(`${M}/positions/${like.id}/rcm/import`, { multipart: {
      file: { name: download.suggestedFilename(), mimeType, buffer: readFileSync(await download.path()) } } });
    const said = await res.json();
    expect(said.errors, label).toEqual([]);
    expect(await entered(like.id), label).toEqual(await entered(from.id));
    expect((await entered(like.id))[0][1], label).toEqual(names.map((n) => [n, n, 7]));
  }
  await expectHealthy(page, problems, { label: "an export's names" });
});

test("a phone: the row's ⋯ menu imports a workbook, and the pane fits 400 px", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 400, height: 860 });
  const tag = `p${Date.now()}`;
  const name = `Phone conveyor ${tag}`;
  const pos = await postOk(request, `${M}/positions`, { name });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pos.id}&tab=rcm`);
  const row = page.getByRole("row", { name: new RegExp(`^${name}`) }).or(page.getByRole("treeitem", { name: new RegExp(`^${name}`) }));
  await row.first().getByRole("button", { name: /^Actions for / }).click();
  const menu = rowMenu(page, name);
  await expect(menu.getByRole("menuitem", { name: "Import worksheet…" })).toBeVisible();
  await shot(page, "rcm-import-4-row-menu-400");
  await menu.getByRole("menuitem", { name: "Import worksheet…" }).click();
  const d = await chooseFile(page, name, XLSX);
  await d.getByRole("button", { name: "Next: map columns" }).click(); // a workbook: its sheet and header row first
  await expect(d.getByTestId("rcm-import-result")).toContainText("Adds 2 functions · 3 functional failures · 4 failure modes · 3 tasks");
  await d.getByTestId("rcm-import-result").scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rcm-import-5-preview-400");
  await d.getByRole("button", { name: `Add to “${name}”` }).click();
  await expect(d).toHaveCount(0);
  await expect(page.getByText("Belt torn").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await shot(page, "rcm-import-6-rows-400");
  await expectHealthy(page, problems, { label: "rcm worksheet import on a phone", root: ".tx" });
});

// A plain maintenance plan (tasks only, no failure modes): each row a task on the position. The
// RCM heading's chip counts the tasks that serve no failure mode, and opens them on the
// Maintenance tab, its From filter on "Added directly: no failure mode".
const PLAN = { name: "plan.csv", mimeType: "text/csv", buffer: Buffer.from(
  "Task ID,Task,Task type,Interval,Interval unit,Labour hours,Trade,Failure mode\n"
  + "PM-01,Inspect muffler for cracks,On condition,25,hours,0.3,Technician,\n"
  + "PM-02,Measure belt tension,On condition,50,hours,0.4,Technician,\n"
  + "PM-03,Replace spark plugs,Fixed interval,100,hours,0.5,Technician,\n") };

test("a plain plan imports as tasks, and the RCM heading counts those with no failure mode", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  const name = `Plan module ${Date.now()}`;
  const pos = await postOk(request, `${M}/positions`, { name });
  await open(page, `/asset-register/explorer?arrange=positions&root=${pos.id}&sel=${pos.id}&tab=rcm`);
  await expect(table(page)).toBeVisible();
  await (await headItem(page, "Import worksheet…")).click();
  const d = await chooseFile(page, name, PLAN);
  const result = d.getByTestId("rcm-import-result");
  await expect(result).toContainText("Adds 0 failure modes · 3 tasks");
  await expect(d.getByTestId("rcm-import-tasks")).toContainText("PM-01 · Inspect muffler for cracks");
  await shot(page, "rcm-import-7-plain-plan-1280");
  await d.getByRole("button", { name: `Add to “${name}”` }).click();
  await expect(d).toHaveCount(0);
  const gap = page.getByTestId("rcm-gap-chip");
  await expect(gap).toHaveText("3 tasks not linked to a failure mode");
  await gap.click();
  await expect(page).toHaveURL(/tab=maintenance/);
  const tasks = page.getByRole("treegrid");
  await expect(tasks.getByRole("row", { name: /Inspect muffler for cracks/ })).toBeVisible();
  await expect(tasks.getByRole("row", { name: /Replace spark plugs/ })).toBeVisible();
  await expectHealthy(page, problems, { label: "plain plan import", root: ".tx" });
});
