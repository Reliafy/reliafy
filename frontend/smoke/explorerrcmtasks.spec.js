// Several tasks for one failure mode, and one task for several, on the
// Explorer's RCM tab (Assets › Explorer › RCM). Each task is a row of the tree,
// under every failure mode it serves (the fifth level); its own details change it:
// its name, how often (Change, Calculate…), what's done when found, instructions,
// its evidence, the failure modes it serves and its logistics, and Remove or Retire
// at its foot. A failure mode's step 3 ("Proactive task or default action") lists its
// tasks as plain links to their rows, with a dashed "Add a task" row that asks its kind,
// then a new task or an existing one ("New task · Existing task"), in place; the new
// task's row is picked once saved. The row menu's Add a task… opens that row (the
// decision dialog when there's no decision yet); a tap on "Which task is worth doing?"
// adopts a task linked before the decision; the mode's Task cell says "+1 task"
// without the row changing height; the decision dialog (the row menu's Change the
// decision…) shows a shared task's interval read-only; at 400 px it all fits. Each
// test makes its own small plant through the API.
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots of the details with
// several tasks and of the table rows, at 1280 and 400 px (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose, expectChosen, optionLabels } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";

async function plant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const pool = await post(`${M}/positions`, { name: `Tasks pool ${tag}` });
  const cell = await post(`${M}/positions`, { name: `Tasks cell ${tag}`, parent_id: pool.id });
  const fn = await post(`${M}/positions/${pool.id}/functions`, { text: `Keep the water balanced ${tag}`, standard: "pH 7.2-7.8" });
  const ff = await post(`${M}/functions/${fn.id}/failures`, { text: `pH above 7.8 ${tag}` });
  const acid = await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Acid under-dosed ${tag}`, functional_failure_id: ff.id });
  const cya = await post(`${M}/positions/${pool.id}/failure-modes`, { text: `Stabiliser low ${tag}`, functional_failure_id: ff.id });
  const salt = await post(`${M}/positions/${cell.id}/failure-modes`, { text: `Salinity low ${tag}` });
  const res = await request.put(`${M}/failure-modes/${acid.id}/decision`, {
    // Hidden and safety: the RCM decision diagram allows every kind of second task there.
    data: { hidden: true, consequence: "safety", decision: { outcome: "on_condition", task: `Weekly pH check ${tag}`, interval: 1, interval_unit: "weeks" } },
  });
  expect(res.ok()).toBeTruthy();
  const own = (await res.json()).decision.task_id;
  await post(`${M}/positions/${pool.id}/tasks`, { name: `Backwash the filter ${tag}`, interval: 1, unit: "months" });
  return { pool, cell, fn, ff, acid, cya, salt, own };
}

const table = (page) => page.getByRole("treegrid", { name: /and their RCM/ });
const trow = (page, name) => table(page).getByRole("row", { name: new RegExp(name) });
const dialog = (page, name) => page.getByRole("dialog", { name, exact: true });
const panel = (page) => page.getByRole("complementary", { name: "Details" });
const tasksOf = (page) => panel(page).getByRole("region", { name: "Proactive task or default action" });
const chipsOf = (page) => panel(page).locator(".pnl-status");
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
// Step 3's dashed add row, and the form it opens in place.
const addRow = (tasks) => tasks.getByRole("button", { name: "Add a task", exact: true });
const addForm = (tasks) => tasks.getByRole("group", { name: "Add a task" });
// Step 3's list of the decision's tasks: one line each, the name a link to the task's row.
const listOf = (tasks) => tasks.getByRole("list", { name: "The decision's tasks" });
const lines = (tasks) => listOf(tasks).getByRole("listitem");
const goTask = (tasks, name) => listOf(tasks).getByRole("button", { name, exact: true });
// The task's own details (its row picked): the kind, the title, its sections.
const kindOf = (page) => panel(page).locator(".pnl-kind");
const titleOf = (page) => panel(page).locator(".pnl-title");
const section = (page, name) => panel(page).getByRole("region", { name, exact: true });
const settled = async (page) => {
  await page.waitForLoadState("networkidle", { timeout: 5_000 }).catch(() => {});
  await page.waitForTimeout(250);
};
// Back to the failure mode from a task's details: its name in Serves.
const toMode = async (page, name) => {
  await section(page, "Serves").getByRole("button", { name, exact: true }).click();
  await expect(kindOf(page)).toHaveText("Failure mode");
};

test("a failure mode's tasks are rows of the tree; add one, use an existing one, change it in its details, remove it; the cell says +1 task", async ({ page, request, problems }) => {
  const tag = `t${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const acidRow = trow(page, `^Failure mode: Acid under-dosed ${tag}`);
  await expect(acidRow).toBeVisible();
  await acidRow.locator(".tp-nm").click();
  await settled(page);
  const heightBefore = (await acidRow.boundingBox()).height;
  // The failure mode opens to its task: the fifth level of the tree.
  await expect(acidRow).toHaveAttribute("aria-expanded", "false");
  await acidRow.locator(".tp-chev").click();
  const checkRow = trow(page, `^Task: Weekly pH check ${tag}`);
  await expect(checkRow).toBeVisible();
  await expect(checkRow.getByRole("gridcell").filter({ hasText: /^On condition$/ })).toHaveCount(1); // Decision: its kind
  await expect(checkRow).toContainText("every 1 week"); // Task: how often
  expect((await checkRow.boundingBox()).height).toBe(heightBefore);

  // The mode's details (a double-click on its name): step 3 lists its task as a link; no cards.
  await acidRow.locator(".tp-nm").dblclick();
  await expect(panel(page)).toBeVisible();
  let tasks = tasksOf(page);
  await expect(chipsOf(page)).toContainText("On condition");
  // Step 3 is a yes or no; the task carries its own kind, a small chip with the worth-doing test as its tooltip.
  await expect(lines(tasks)).toHaveCount(1);
  await expect(lines(tasks).first()).toContainText(`Weekly pH check ${tag}`);
  await expect(lines(tasks).first()).toContainText("every 1 week");
  const kindChip = tasks.getByRole("combobox", { name: `Kind of “Weekly pH check ${tag}”` });
  await expectChosen(kindChip, "on_condition");
  await expect(kindChip).toHaveAttribute("title", /^First choice: /);
  await expect(tasks.locator(".rim-cards")).toHaveCount(0);
  await expect(tasks.getByRole("radiogroup", { name: "Which task is worth doing?" }).getByRole("radio", { name: /Task\(s\) worth doing/ }))
    .toHaveAttribute("aria-checked", "true");

  // The link picks the task's row: its own details, the way up ending at the failure mode.
  await goTask(tasks, `Weekly pH check ${tag}`).click();
  await expect(kindOf(page)).toHaveText("Task");
  await expect(titleOf(page)).toHaveText(`Weekly pH check ${tag}`);
  await expect(checkRow).toHaveAttribute("aria-selected", "true");
  await expect(panel(page).getByRole("navigation", { name: "Inside" })).toContainText(`Acid under-dosed ${tag}`);
  await expect(chipsOf(page)).toContainText("On condition");
  await expect(chipsOf(page)).not.toContainText("every 1 week"); // how often is the Interval row's, not a chip again
  // The failure mode's grid style, "step | choice": a muted label column, one line per row. No
  // instructions (how it's done is the LSA's: Cost and needs links there) and no notes box. What the
  // interval rests on is one row with its calculation (Derryn, 23 Nov 2026); a check's outcome is pass or
  // fail unless a measurement is added.
  await expect(panel(page).locator(".rw-sl")).toHaveText(["Kind", "Interval", "Interval based on", "Then, if found", "Outcome", "Serves", "Cost and needs"]);
  await expect(panel(page).getByRole("textbox", { name: "Instructions" })).toHaveCount(0);
  await expect(panel(page).getByRole("region", { name: "Notes and rationale" })).toHaveCount(0);
  // Its kind is a small chip here too, changed on the task.
  await expectChosen(section(page, "Kind").getByRole("combobox", { name: `Kind of “Weekly pH check ${tag}”` }), "on_condition");
  // How often, as boxes where the words are; raising it on an event is the Maintenance tab's, so not here.
  await expect(section(page, "Interval").getByRole("spinbutton", { name: "Interval" })).toHaveValue("1");
  await expect(panel(page).getByRole("button", { name: "Raise it on an event instead…" })).toHaveCount(0);
  await expect(section(page, "Interval").getByRole("button", { name: /^Calculate/ })).toHaveCount(0);
  await expect(section(page, "Outcome")).toContainText("Pass or fail, found or not");
  await expect(section(page, "Outcome").getByRole("button", { name: "Add a measurement…" })).toBeVisible();
  await expect(section(page, "Interval").getByRole("group", { name: "Raised by an event" })).toHaveCount(0);
  // What's done when the check finds it: kept on Enter, and quietly after the row's name.
  const found = section(page, "Then, if found").getByRole("textbox", { name: "Then, if found:" });
  await expect(found).toHaveAttribute("placeholder", "Say what's done when the check finds it");
  await found.fill(`Dose acid by hand ${tag}`);
  await found.press("Enter");
  await expect(section(page, "Then, if found").getByRole("status").filter({ hasText: "✓ Saved" })).toBeVisible();
  await expect(checkRow.locator(".tp-on")).toHaveText(`Then, if found: Dose acid by hand ${tag}`);
  await expect(section(page, "Serves").getByRole("listitem")).toHaveCount(1);
  await expect(section(page, "Serves")).toContainText("Serves 1 failure mode here");
  await expect(section(page, "Interval based on")).toContainText("Every 1 week · not worked out yet");
  await expect(section(page, "Interval based on").getByRole("button", { name: /^Calculate/ })).toBeVisible();
  // Cost and needs: the Maintenance tab's fold-outs, filled in here (its own test below), and the way to the whole task.
  const needs = section(page, "Cost and needs");
  await expect(needs.locator(".fold-title")).toHaveText(["Labour", "Parts", "Tools, permits and method", "Cost"]);
  await expect(needs.getByRole("button", { name: "Save", exact: true })).toHaveCount(0);
  await expect(needs.getByRole("link", { name: "Open in Maintenance ›" })).toHaveAttribute("href", new RegExp(`tab=maintenance&mtask=${p.own}`));

  // Add a task (from the mode's step 3): in place, its kind first (every kind, on condition again too:
  // one kind may come more than once; it starts on one the decision doesn't have), then its name and how
  // often. No interval yet: it says so, and nothing is sent. Saved, its row is picked.
  await toMode(page, `Acid under-dosed ${tag}`);
  tasks = tasksOf(page);
  await addRow(tasks).click();
  let add = addForm(tasks);
  await expect(add).toBeVisible();
  const kinds = add.getByRole("radiogroup", { name: "Kind of task" });
  await expect(kinds.getByRole("radio")).toHaveText([/On condition/, /Replace at age/, /Failure finding/, /Redesign/]);
  await expect(kinds.getByRole("radio", { name: /Replace at age/ })).toHaveAttribute("aria-checked", "true");
  await expect(add.getByText(/What does this catch that/)).toHaveCount(0);
  let writes = 0;
  page.on("request", (r) => { if (r.method() === "PUT" && r.url().includes(`/failure-modes/${p.acid.id}/decision`)) writes += 1; });
  const name = add.getByRole("textbox", { name: "Task" });
  await name.fill(`Replace the acid pump ${tag}`);
  await name.press("Enter");
  await expect(add.getByText("Enter how often: an interval above 0.")).toBeVisible();
  expect(writes).toBe(0);
  await add.getByRole("spinbutton", { name: "Interval" }).fill("24");
  await choose(add.getByRole("combobox", { name: "Interval unit" }), "months");
  await add.getByRole("spinbutton", { name: "Interval" }).press("Enter");
  expect(writes).toBe(1);
  await expect(dialog(page, "Add a task")).toHaveCount(0); // never a dialog
  await expect(kindOf(page)).toHaveText("Task");
  await expect(titleOf(page)).toHaveText(`Replace the acid pump ${tag}`);
  await expect(chipsOf(page)).toContainText("Replace at age");
  await expect(section(page, "Interval").getByRole("spinbutton", { name: "Interval" })).toHaveValue("24");
  const pumpRow = trow(page, `^Task: Replace the acid pump ${tag}`);
  await expect(pumpRow).toHaveAttribute("aria-selected", "true");
  // A fixed-interval task has no "Then, if found".
  await expect(section(page, "Then, if found")).toHaveCount(0);
  // How often, changed where it's shown: kept on Enter.
  const every = section(page, "Interval").getByRole("spinbutton", { name: "Interval" });
  await every.fill("36");
  await every.press("Enter");
  await expect(section(page, "Interval").getByRole("status").filter({ hasText: "✓ Saved" })).toBeVisible();
  await expect(section(page, "Interval").getByRole("spinbutton", { name: "Interval" })).toHaveValue("36");
  // Its name, a click on the title: kept on Enter (the row follows).
  await titleOf(page).getByRole("button").click();
  const box = panel(page).getByRole("textbox", { name: "Task" });
  await box.fill(`Replace the dosing pump ${tag}`);
  await box.press("Enter");
  await expect(titleOf(page)).toHaveText(`Replace the dosing pump ${tag}`);
  await expect(trow(page, `^Task: Replace the dosing pump ${tag}`)).toBeVisible();

  // Use an existing task on the position: every kind still offered, starting on the one the decision
  // doesn't have yet (failure finding), then the picker. Linked, its row is picked.
  await toMode(page, `Acid under-dosed ${tag}`);
  tasks = tasksOf(page);
  await expect(chipsOf(page)).toContainText("On condition + Replace at age");
  await expect(lines(tasks)).toHaveCount(2);
  await expect(lines(tasks).nth(0)).toContainText(`Weekly pH check ${tag}`);
  await expect(lines(tasks).nth(0)).toContainText("every 1 week");
  await expect(lines(tasks).nth(1)).toContainText(`Replace the dosing pump ${tag}`);
  await expect(lines(tasks).nth(1)).toContainText("every 36 months");
  await expectChosen(tasks.getByRole("combobox", { name: `Kind of “Weekly pH check ${tag}”` }), "on_condition");
  await expectChosen(tasks.getByRole("combobox", { name: `Kind of “Replace the dosing pump ${tag}”` }), "fixed_interval");
  // One line per task, the columns aligned: kind, name, how often (no "Then, if found" here).
  const tops = await lines(tasks).evaluateAll((els) => els.map((li) => [...li.children].map((c) => Math.round(c.getBoundingClientRect().left))));
  expect(tops[0].slice(0, 3)).toEqual(tops[1].slice(0, 3));
  for (const li of await lines(tasks).all()) expect((await li.boundingBox()).height).toBeLessThan(40);
  await expect(lines(tasks).first()).not.toContainText("Then, if found");
  await addRow(tasks).click();
  add = addForm(tasks);
  await expect(add.getByRole("radiogroup", { name: "Kind of task" }).getByRole("radio"))
    .toHaveText([/On condition/, /Replace at age/, /Failure finding/, /Redesign/]);
  await expect(add.getByRole("radiogroup", { name: "Kind of task" }).getByRole("radio", { name: /Failure finding/ }))
    .toHaveAttribute("aria-checked", "true");
  await add.getByRole("radiogroup", { name: "New or existing task" }).getByRole("radio", { name: "Existing task" }).click();
  const pick = add.getByRole("combobox", { name: "Existing task" });
  await expect(pick).toBeVisible();
  const picks = await optionLabels(pick);
  expect(picks[0]).toMatch(/Choose a task/);
  expect(picks[1]).toMatch(new RegExp(`Backwash the filter ${tag} · every 1 month`));
  await choose(pick, { label: picks[1] });
  await add.getByRole("button", { name: "Link task" }).click();
  await expect(titleOf(page)).toHaveText(`Backwash the filter ${tag}`);
  await expect(chipsOf(page)).toContainText("Failure finding");
  await expect(section(page, "Then, if failed").getByRole("textbox", { name: "Then, if failed:" })).toBeVisible();

  // Remove the linked task: it serves only this mode, so it is retired (after asking), and its member
  // comes off the decision with it; the failure mode is picked again, its other two tasks kept.
  await panel(page).getByRole("button", { name: "Retire the task", exact: true }).click();
  const ask = page.getByRole("alertdialog", { name: "Remove this task?" });
  await expect(ask).toContainText("serves only this failure mode, so it is retired");
  await ask.getByRole("button", { name: "Retire the task" }).click();
  await expect(kindOf(page)).toHaveText("Failure mode");
  tasks = tasksOf(page);
  await expect(lines(tasks)).toHaveCount(2);
  await expect(trow(page, `^Task: Backwash the filter ${tag}`)).toHaveCount(0);
  await expect(chipsOf(page)).toContainText("On condition + Replace at age");

  // A second task of one kind (Derryn, 9 Nov 2026): an annual fixed-interval deep clean beside the pump swap.
  await addRow(tasks).click();
  add = addForm(tasks);
  await add.getByRole("radiogroup", { name: "Kind of task" }).getByRole("radio", { name: /Replace at age/ }).click();
  await add.getByRole("textbox", { name: "Task" }).fill(`Deep clean ${tag}`);
  await add.getByRole("spinbutton", { name: "Interval" }).fill("12");
  await choose(add.getByRole("combobox", { name: "Interval unit" }), "months");
  await add.getByRole("spinbutton", { name: "Interval" }).press("Enter");
  await expect(titleOf(page)).toHaveText(`Deep clean ${tag}`);
  // Its row menu: Open, and Retire… last (it serves only this mode).
  await trow(page, `^Task: Deep clean ${tag}`).locator(".tp-nm").click();
  await page.keyboard.press("Shift+F10");
  await expect(page.getByRole("menu").getByRole("menuitem", { name: "Open", exact: true })).toBeVisible();
  await page.getByRole("menu").getByRole("menuitem", { name: "Retire…", exact: true }).click();
  await page.getByRole("alertdialog", { name: "Remove this task?" }).getByRole("button", { name: "Retire the task" }).click();
  await expect(trow(page, `^Task: Deep clean ${tag}`)).toHaveCount(0);
  await panel(page).getByRole("button", { name: "Back to table" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // Beside the table again: each task row's Decision and Task cells (its kind; how often).
  const dosing = trow(page, `^Task: Replace the dosing pump ${tag}`);
  await expect(dosing).toContainText("Replace at age");
  await expect(dosing).toContainText("every 36 months");

  // The table: the mode's own task and "+1 task", the row no taller; the tooltip lists both.
  await expect(acidRow).toContainText(`Weekly pH check ${tag}`);
  await expect(acidRow).toContainText("+1 task");
  expect((await acidRow.boundingBox()).height).toBe(heightBefore);
  const cell = acidRow.locator(".rw-task");
  expect(await cell.getAttribute("title")).toContain(`Replace the dosing pump ${tag} · every 36 months`);

  // The server agrees.
  const rcm = await (await request.get(`${M}/rcm`)).json();
  const mode = rcm.positions.find((x) => x.id === p.pool.id).functions[0].failures[0].modes.find((x) => x.id === p.acid.id);
  expect(mode.decision.tasks.map((t) => [t.name, t.interval, t.unit, t.instructions])).toEqual([
    [`Weekly pH check ${tag}`, 1, "weeks", ""], [`Replace the dosing pump ${tag}`, 36, "months", ""]]);
  expect(mode.decision.outcomes[0].on_found).toBe(`Dose acid by hand ${tag}`);
  await expectHealthy(page, problems, { label: "rcm tasks rows" });
});

test("one task for several modes: a row under each, adopted by a tap, read-only in the decision dialog, unlinked (not retired) from Serves", async ({ page, request, problems }) => {
  const tag = `s${Date.now()}`;
  const p = await plant(request, tag);
  // The pool's weekly check also covers the chlorinator cell's salinity (a position inside the pool).
  await postOk(request, `${M}/tasks/${p.own}/failure-modes/${p.salt.id}`, {});
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.cell.id}&tab=rcm`);
  const saltRow = trow(page, `^Failure mode: Salinity low ${tag}`);
  await expect(saltRow).toBeVisible();
  // Add a task… in the row menu, with no decision yet: the decision dialog (the task is its decision).
  await saltRow.locator(".tp-nm").click();
  await page.keyboard.press("Shift+F10");
  await page.getByRole("menu").getByRole("menuitem", { name: "Add a task…" }).click();
  const decide = page.getByRole("dialog", { name: /^Decision/ });
  await expect(decide).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(decide).toHaveCount(0);
  // Its details: no decision yet (nothing chosen, the chips waiting for step 2, and why; no Decide…), the
  // task linked before it listed under its own heading, no add row.
  await saltRow.locator(".tp-nm").dblclick();
  const dlg = panel(page);
  await expect(dlg).toBeVisible();
  const tasks = tasksOf(page);
  const which = tasks.getByRole("radiogroup", { name: "Which task is worth doing?" });
  await expect(which.getByRole("radio", { checked: true })).toHaveCount(0);
  await expect(which.getByRole("radio", { name: /Task\(s\) worth doing/ })).toBeDisabled();
  await expect(tasks).toContainText("Answer step 2 first: what's worth doing depends on the consequence.");
  await expect(tasks.getByRole("button", { name: "Decide…" })).toHaveCount(0);
  await expect(tasks.getByRole("heading", { name: "Tasks linked before the decision" })).toBeVisible();
  const before = tasks.getByRole("list", { name: "Tasks linked before the decision" }).getByRole("listitem");
  await expect(before).toHaveCount(1);
  await expect(before.first()).toContainText("Serves 2 here"); // a chip at the line's right, not a sentence
  await expect(before.first().getByText("Serves 2 here")).toHaveAttribute("title", "Serves 2 failure modes on this position or inside it");
  await expect(tasks.getByRole("button", { name: /^Add a task/ })).toHaveCount(0);
  // Step 2 answered (hidden, operational): one tap on "Task(s) worth doing" decides, adopting that task
  // as the kind it is (on condition); its kind chip then makes it failure finding (offered: it's hidden).
  await dlg.getByRole("radiogroup", { name: "Hidden failure?" }).getByRole("radio", { name: "Hidden" }).click();
  await dlg.getByRole("radiogroup", { name: "Consequence category" }).getByRole("radio", { name: "Operational", exact: true }).click();
  await expect(which.getByRole("radio", { name: /Task\(s\) worth doing/ })).toBeEnabled();
  await which.getByRole("radio", { name: /Task\(s\) worth doing/ }).click();
  await expect(which.getByRole("radio", { name: /Task\(s\) worth doing/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(chipsOf(page)).toContainText("On condition");
  const sharedKind = tasks.getByRole("combobox", { name: `Kind of “Weekly pH check ${tag}”` });
  expect(await optionLabels(sharedKind)).toEqual(["On condition", "Replace at age", "Failure finding"]);
  await choose(sharedKind, "failure_finding");
  await expect(chipsOf(page)).toContainText("Failure finding");
  await expect(lines(tasks)).toHaveCount(1);
  await expect(lines(tasks).first()).toContainText(`Weekly pH check ${tag}`);
  await expectChosen(tasks.getByRole("combobox", { name: `Kind of “Weekly pH check ${tag}”` }), "failure_finding");
  await expect(tasks.getByRole("heading", { name: "Tasks linked before the decision" })).toHaveCount(0);
  // The row menu's Change the decision… (the panel never opens the dialog): the shared interval read-only, and why.
  await saltRow.locator(".tp-nm").click();
  await page.keyboard.press("Shift+F10");
  await page.getByRole("menu").getByRole("menuitem", { name: "Change the decision…" }).click();
  await expect(decide.getByRole("spinbutton", { name: /^Interval/ })).toHaveAttribute("readonly", "");
  await expect(decide.getByText(/also serves 1 other failure mode, so its name and interval are changed on the task/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(decide).toHaveCount(0);
  // Its row under the salinity mode: Serves lists both modes, each a link; the pool's is a level up.
  await saltRow.locator(".tp-nm").dblclick();
  await goTask(tasksOf(page), `Weekly pH check ${tag}`).click();
  await expect(kindOf(page)).toHaveText("Task");
  await expect(chipsOf(page)).toContainText("Serves 2 here");
  const serves = section(page, "Serves");
  await expect(serves.getByRole("listitem")).toHaveCount(2);
  await expect(serves).toContainText("Serves 2 failure modes here");
  await expect(serves.getByRole("button", { name: "Link to another failure mode…" })).toBeVisible();
  await expect(serves).toContainText(`Salinity low ${tag}`);
  await expect(serves).toContainText(`Acid under-dosed ${tag}`);
  // Remove (in this failure mode's line's ⋯): unlinked, not retired; the pool's mode keeps it.
  await expect(panel(page).getByRole("button", { name: "Remove from this failure mode", exact: true })).toBeVisible(); // the foot
  // Its line's ⋯ (design system role 10): Open, then Remove from this failure mode… last.
  await serves.getByRole("button", { name: `Actions for Salinity low ${tag}` }).click();
  await page.getByRole("menu", { name: `Actions for Salinity low ${tag}` }).getByRole("menuitem", { name: "Remove from this failure mode…" }).click();
  const ask = page.getByRole("alertdialog", { name: "Remove this task?" });
  await expect(ask).toContainText("also serves 1 other failure mode, so it stays with them");
  await ask.getByRole("button", { name: "Remove from this failure mode" }).click();
  // Back on the salinity mode, alone now: the decision's task form in place (name and interval in row 1,
  // what's done when it's found in row 2), New task or Existing task at its top.
  await expect(kindOf(page)).toHaveText("Failure mode");
  await expect(lines(tasksOf(page))).toHaveCount(0);
  const empty = tasksOf(page).getByRole("group", { name: "The decision's task" });
  await expect(empty).not.toContainText("no task does it yet");
  await expect(empty.locator(".rim-r1 .rim-trole")).toHaveText("Check it still works:");
  await expect(empty.locator(".rim-r1").getByRole("textbox", { name: "Task" })).toBeVisible();
  await expect(empty.locator(".rim-r1").getByRole("spinbutton", { name: "Interval" })).toBeVisible();
  await expect(empty.locator(".rim-r2").getByRole("textbox", { name: "Then, if failed:" })).toBeVisible();
  await expect(empty.getByRole("radiogroup", { name: "New or existing task" }).getByRole("radio", { name: "New task" }))
    .toHaveAttribute("aria-checked", "true");
  await empty.getByRole("radio", { name: "Existing task" }).click();
  await expect(empty.locator(".rim-r1").getByRole("combobox", { name: "Existing task" })).toBeVisible();
  const rcm = await (await request.get(`${M}/rcm`)).json();
  const acid = rcm.positions.find((x) => x.id === p.pool.id).functions[0].failures[0].modes.find((x) => x.id === p.acid.id);
  expect(acid.decision.tasks.map((t) => t.id)).toEqual([p.own]);
  await expectHealthy(page, problems, { label: "rcm shared task" });
});

test("at 400 px the decision's tasks, the Add a task form and a task's own sheet fit", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await plant(request, tag);
  await postOk(request, `${M}/failure-modes/${p.acid.id}/tasks`, { name: `Replace the acid pump ${tag}`, interval: 24, unit: "months" });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const row = trow(page, `^Failure mode: Acid under-dosed ${tag}`);
  await expect(row).toContainText("+1 task");
  await row.getByRole("button", { name: /^Actions for / }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: "Add a task…" }).click();
  const dlg = panel(page);
  await expect(dlg).toBeVisible();
  const tasks = tasksOf(page);
  await expect(lines(tasks)).toHaveCount(2);
  const add = addForm(tasks);
  await expect(add.getByRole("textbox", { name: "Task" })).toBeVisible();
  await expect(add.getByRole("spinbutton", { name: "Interval" })).toBeVisible();
  expect(await overflow(page)).toBe(0);
  const box = await add.boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(400.5);
  const iv = await add.getByRole("combobox", { name: "Interval unit" }).boundingBox();
  expect(iv.x + iv.width).toBeLessThanOrEqual(400.5);
  // The chip rows wrap inside the sheet.
  const chipBox = await tasks.getByRole("radiogroup", { name: "Which task is worth doing?" }).boundingBox();
  expect(chipBox.x + chipBox.width).toBeLessThanOrEqual(400.5);
  await page.keyboard.press("Escape"); // the form closes, the sheet stays
  await expect(add).toHaveCount(0);
  await expect(dlg).toBeVisible();
  await expect(lines(tasks)).toHaveCount(2);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await overflow(page)).toBe(0);
  // A task from the list: its own details, as a sheet like the others, nothing sideways.
  await goTask(tasks, `Weekly pH check ${tag}`).click();
  await expect(kindOf(page)).toHaveText("Task");
  await expect(panel(page)).toHaveClass(/sheet/);
  await expect(section(page, "Interval").getByRole("spinbutton", { name: "Interval" })).toHaveValue("1");
  expect(await overflow(page)).toBe(0);
  for (const name of ["Kind", "Interval", "Interval based on", "Then, if found", "Outcome", "Serves", "Cost and needs"]) {
    const b = await section(page, name).boundingBox();
    expect(b.x + b.width).toBeLessThanOrEqual(400.5);
  }
  // Its row in the tree, with the kind and interval on its second line.
  await expect(trow(page, `^Task: Weekly pH check ${tag}`).locator(".tt-l2")).toContainText("On condition · every 1 week");
  await expectHealthy(page, problems, { label: "rcm tasks phone" });
});

test("Interval based on, in an on-condition task's details: the calculation in place, the P-F interval alone, costs behind Show costs on a safety mode, Use writes the interval and the why", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  // The task's row, by its address (sel=T:<mode>:<task>).
  await open(page, `/asset-register/explorer?arrange=positions&sel=T:${p.acid.id}:${p.own}&tab=rcm`);
  const row = trow(page, `^Task: Weekly pH check ${tag}`);
  await expect(row).toBeVisible();
  await expect(row).toHaveAttribute("aria-selected", "true");
  await row.locator(".tp-nm").dblclick();
  await expect(kindOf(page)).toHaveText("Task");
  const kind = section(page, "Interval");
  await expect(kind.getByRole("spinbutton", { name: "Interval" })).toHaveValue("1");
  // No Calculate… beside the interval: Interval based on works it out, in place (no dialog).
  await section(page, "Interval based on").getByRole("button", { name: `Calculate: how often to do “Weekly pH check ${tag}”` }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const calc = section(page, "Interval based on").getByRole("group", { name: "Calculate the check interval" });
  await expect(calc).toBeVisible();
  // What it works out, in words, before any number.
  await expect(calc.locator(".ivc-what").first()).toHaveText("Check at least every half P-F interval to catch the warning in time. Why?");
  await calc.getByRole("button", { name: "Why?" }).click();
  await expect(calc.locator(".ivc-whytext")).toContainText("The time from that first sign to the failure is the P-F interval.");
  // A safety failure: the costs wait behind "Show costs"; the P-F interval alone gives the answer.
  await expect(calc.getByText("the task must make the risk tolerable whatever it costs", { exact: false })).toBeVisible();
  await expect(calc.getByRole("spinbutton", { name: "Cost of a check ($)" })).toHaveCount(0);
  await calc.getByRole("spinbutton", { name: "P-F interval" }).fill("10");
  await expectChosen(calc.getByRole("combobox", { name: "P-F interval unit" }), "weeks"); // the task's own unit
  await expect(calc.getByText("Assumed: every check finds it.", { exact: false })).toBeVisible();
  await calc.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(calc.locator(".ivc-answer")).toHaveText("Check every 5 weeks: half the P-F interval of 10 weeks.");
  await expect(calc.locator(".ivc-result")).toContainText("Costs only matter for whether the check pays for itself, not for the P-F interval.");
  // With the costs: the cheapest interval too, never in place of the P-F answer.
  await calc.getByRole("button", { name: "Show costs" }).click();
  await calc.getByRole("spinbutton", { name: "Failures a year, if nothing is done" }).fill("0.5");
  await calc.getByRole("spinbutton", { name: "Cost of a check ($)" }).fill("20");
  await calc.getByRole("spinbutton", { name: "Cost when found ($)" }).fill("200");
  await calc.getByRole("spinbutton", { name: "Cost of a failure ($)" }).fill("2000");
  await calc.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(calc.locator(".ivc-answer")).toContainText("The cheapest interval is 2 months");
  await expect(calc.getByRole("button", { name: "Use the cheapest, 2 months" })).toBeVisible();
  await expect(calc.locator(".ivc-facts")).toContainText("Half the P-F interval");
  await calc.getByRole("button", { name: "Use 5 weeks" }).click();
  await expect(calc).toHaveCount(0);
  await expect(kind.getByRole("spinbutton", { name: "Interval" })).toHaveValue("5");
  // The calculation linked as the decision's evidence (the task's, a plain decision's one task).
  await expect(section(page, "Interval based on")).toContainText("Supported");
  await expect(section(page, "Interval based on")).toContainText("from a P-F interval of 10 weeks");
  await expect.poll(async () => {
    const rcm = await (await request.get(`${M}/rcm`)).json();
    const mode = rcm.positions.find((x) => x.id === p.pool.id).functions[0].failures[0].modes.find((x) => x.id === p.acid.id);
    return [mode.notes?.includes("P-F 10 weeks, onset 0.5/year, inspection $20, found $200, failure $2,000 → 5 weeks (half the P-F interval)"),
      mode.decision.evidence?.type, mode.decision.status];
  }).toEqual([true, "strategy_analysis", "supported"]);
  // The why at the end of the failure mode's notes and rationale.
  await toMode(page, `Acid under-dosed ${tag}`);
  await expect(panel(page)).toContainText("Interval from the P-F calculator (");
  await panel(page).getByRole("button", { name: "Back to table" }).click();
  await expect(row).toContainText("every 5 weeks");
  await expectHealthy(page, problems, { label: "rcm interval calculator" });
});

test("how often is worked out before the task is saved, and kept with it", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  await trow(page, `^Failure mode: Stabiliser low ${tag}`).locator(".tp-nm").dblclick();
  await panel(page).getByRole("radio", { name: "Evident" }).click();
  await panel(page).getByRole("radio", { name: "Operational", exact: true }).click();
  const tasks = tasksOf(page);
  await tasks.getByRole("radio", { name: "Task(s) worth doing" }).click();
  await tasks.getByRole("radio", { name: "On condition" }).click();
  await tasks.getByRole("textbox", { name: "Task", exact: true }).fill(`Test the stabiliser ${tag}`);
  await tasks.getByRole("button", { name: "Calculate…" }).click();
  const calc = tasks.getByRole("group", { name: "Calculate the check interval" });
  await calc.getByRole("spinbutton", { name: "P-F interval" }).fill("8");
  await expectChosen(calc.getByRole("combobox", { name: "P-F interval unit" }), "weeks"); // no interval typed yet: weeks, not the form's hours
  await calc.getByRole("button", { name: "Calculate", exact: true }).click();
  await calc.getByRole("button", { name: "Use 4 weeks" }).click();
  await expect(calc).toHaveCount(0);
  await expect(tasks.getByRole("spinbutton", { name: "Interval" })).toHaveValue("4");
  await tasks.getByRole("button", { name: "Save", exact: true }).click();
  // The task's own details: how often, and the calculation it rests on, kept as its evidence.
  await expect(titleOf(page)).toHaveText(`Test the stabiliser ${tag}`);
  await expect(section(page, "Interval based on")).toContainText("Supported", { timeout: 20_000 });
  await expect(section(page, "Interval based on")).toContainText("from a P-F interval of 8 weeks");
  await expectHealthy(page, problems, { label: "worked out before saving" });
});

test("a task's labour, spare and tools are filled in from its details on the RCM tab, the spare priced there, each kept as it's left; a line not finished asks first", async ({ page, request, problems }) => {
  const tag = `n${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm&fm=${encodeURIComponent(`T:${p.acid.id}:${p.own}`)}`);
  await expect(titleOf(page)).toHaveText(`Weekly pH check ${tag}`);
  const needs = section(page, "Cost and needs");
  const kept = needs.getByRole("status").filter({ hasText: "✓ Saved" });
  const onTask = async () => (await (await request.get(`${M}/tasks/${p.own}/lsa`)).json()).task;
  // Opened with nothing in it, Labour starts on a line to fill in; a blank one is no change.
  await needs.getByRole("button", { name: /^Labour/ }).click();
  await expect(needs.getByLabel("Trade, line 1")).toHaveValue("");
  await expect(needs.getByRole("button", { name: "Save", exact: true })).toHaveCount(0); // kept as you go
  await needs.getByLabel("Trade, line 1").fill(`Fitter ${tag}`);
  // No hours yet: it can't be kept, so it says what it wants, and another row asks first.
  await expect(needs.getByRole("status").filter({ hasText: `Give the hours for Fitter ${tag} to save it.` })).toBeVisible();
  await trow(page, `^Failure mode: Stabiliser low ${tag}`).locator(".tp-nm").click();
  const ask = page.getByRole("alertdialog", { name: "Discard the changes to this task?" });
  await ask.getByRole("button", { name: "Keep editing" }).click();
  await expect(needs.getByLabel("Trade, line 1")).toHaveValue(`Fitter ${tag}`);
  // The hours typed, then the box left: kept, "✓ Saved" by the label, the line still there to go on with.
  await needs.getByLabel("Hours each, line 1").fill("1.5");
  await needs.getByLabel("Hours each, line 1").press("Tab");
  await expect(kept).toBeVisible();
  await expect.poll(async () => (await onTask()).resources.labour.map((l) => [l.trade, l.people, l.hours])).toEqual([[`Fitter ${tag}`, 1, 1.5]]);
  await expect(needs.getByLabel("Hours each, line 1")).toHaveValue("1.5");
  // One left while the save before it is still going goes next, though the focus is already in another box.
  const saving = new RegExp(`/api/maintenance/tasks/${p.own}$`);
  await page.route(saving, async (route) => {
    if (route.request().method() !== "GET") await new Promise((done) => { setTimeout(done, 700); });
    await route.continue();
  });
  await needs.getByLabel("Hours each, line 1").fill("2");
  await needs.getByLabel("Hours each, line 1").press("Tab");
  await needs.getByLabel("People, line 1").fill("2");
  await needs.getByLabel("People, line 1").press("Tab");
  await expect(needs.getByLabel("Hours each, line 1")).toBeFocused();
  await expect.poll(async () => (await onTask()).resources.labour.map((l) => [l.trade, l.people, l.hours])).toEqual([[`Fitter ${tag}`, 2, 2]]);
  await page.unroute(saving);
  // A spare typed by name has no price until it's a part: made here, from what's typed.
  await needs.getByRole("button", { name: /^Parts/ }).click();
  await needs.getByLabel("Spare, line 1").fill(`Probe kit PK-${tag}`);
  await needs.getByRole("button", { name: `Give Probe kit PK-${tag} a price…` }).click();
  const part = page.getByRole("dialog", { name: /part/i });
  await expect(part.getByLabel("Part number")).toHaveValue(`PK-${tag}`);
  await part.getByLabel("Cost each").fill("180");
  await part.getByRole("button", { name: "Add", exact: true }).click();
  await expect(needs.getByText("$180 each", { exact: true })).toBeVisible();
  // Kept before the saves are refused below, so the one refused is the tool's.
  await expect.poll(async () => (await onTask()).resources.spares.filter((x) => x.part_id).length, { timeout: 20_000 }).toBe(1);
  await needs.getByRole("button", { name: /^Tools, permits and method/ }).click();
  await needs.getByRole("button", { name: "+ Add a tool" }).click();
  await needs.getByLabel("Tool, line 1").fill("pH meter");
  // A refused save stays as typed, with why, and isn't sent again until something changes or Try again.
  let sent = 0;
  await page.route(saving, (route) => {
    if (route.request().method() === "GET") return route.continue();
    sent += 1;
    return route.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: "Refused in this test: nothing was changed." }) });
  });
  await needs.getByLabel("Tool, line 1").press("Tab");
  await expect(needs.getByRole("alert")).toContainText("Refused in this test");
  await page.waitForTimeout(1200);
  expect(sent).toBe(1);
  await expect(needs.getByLabel("Tool, line 1")).toHaveValue("pH meter");
  await page.unroute(saving);
  await needs.getByRole("button", { name: "Try again" }).click();
  await expect(needs.getByRole("alert")).toHaveCount(0);
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422/.test(x)));
  // Then another row straight away: nothing to ask, it's all kept.
  await expect.poll(async () => (await onTask()).resources.tools.length).toBe(1);
  await trow(page, `^Failure mode: Stabiliser low ${tag}`).locator(".tp-nm").click();
  await expect(titleOf(page)).toHaveText(`Stabiliser low ${tag}`);
  // Kept on the task, as the Maintenance tab has it.
  const task = await onTask();
  expect(task.resources.labour.map((l) => [l.trade, l.people, l.hours])).toEqual([[`Fitter ${tag}`, 2, 2]]);
  expect(task.resources.spares.map((x) => [x.part_number, x.qty])).toEqual([[`PK-${tag}`, 1]]);
  expect(task.resources.tools.map((x) => x.name)).toEqual(["pH meter"]);
  expect(task.cost.lsa.materials_cost).toBe(180);
  await expectHealthy(page, problems, { label: "what a task needs, on the RCM tab" });
});

test("a check's measurement: a new measuring point is made from its Outcome, and it reads it", async ({ page, request, problems }) => {
  const tag = `o${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  await trow(page, `^Failure mode: Acid under-dosed ${tag}`).locator(".tp-nm").dblclick();
  await goTask(tasksOf(page), `Weekly pH check ${tag}`).click();
  const outcome = section(page, "Outcome");
  await outcome.getByRole("button", { name: "Add a measurement…" }).click();
  await expect(outcome).toContainText("No measuring points here yet"); // it used to end here
  await outcome.getByRole("button", { name: `New measuring point on Tasks pool ${tag}…` }).click();
  const form = page.getByRole("dialog", { name: "Add a measuring point" });
  await form.getByRole("textbox", { name: "Name" }).fill(`Pool pH ${tag}`);
  await form.getByRole("textbox", { name: "Unit" }).fill("pH");
  await form.getByRole("spinbutton", { name: "Alarm above" }).fill("7.8");
  await form.getByRole("button", { name: "Add", exact: true }).click();
  await expect(outcome).toContainText(`Reads: Pool pH ${tag}, pH`);
  const pool = await (await request.get(`${M}/positions/${p.pool.id}`)).json();
  expect(pool.tasks.find((t) => t.id === p.own).resources.tools.map((x) => x.name)).toEqual([`Pool pH ${tag}`]);
  // Its labour and a tool filled in under it, in the same details: the check still reads its point (the point
  // is a tool line, and an older list of tools once went over it).
  const needs = section(page, "Cost and needs");
  const tools = async () => (await (await request.get(`${M}/tasks/${p.own}/lsa`)).json()).task.resources.tools.map((x) => x.name);
  await needs.getByRole("button", { name: /^Labour/ }).click();
  await needs.getByLabel("Trade, line 1").fill(`Technician ${tag}`);
  await needs.getByLabel("Hours each, line 1").fill("0.5");
  await needs.getByRole("button", { name: /^Tools, permits and method/ }).click();
  await expect(needs.getByLabel("Tool, line 1")).toHaveValue(`Pool pH ${tag}`); // it shows here too
  await needs.getByRole("button", { name: "+ Add a tool" }).click();
  await needs.getByLabel("Tool, line 2").fill("pH probe");
  await needs.getByLabel("Tool, line 2").press("Tab");
  await expect.poll(tools).toEqual([`Pool pH ${tag}`, "pH probe"]);
  await expect(outcome).toContainText(`Reads: Pool pH ${tag}, pH`);
  // The other way round: the point taken off leaves the tool, and the tool's box goes from here with it.
  await outcome.getByRole("button", { name: "Change…" }).click();
  await choose(outcome.getByRole("combobox", { name: "Measuring point it reads" }), "None: pass or fail");
  await outcome.getByRole("button", { name: "Save", exact: true }).click();
  await expect(outcome).toContainText("Pass or fail, found or not");
  await expect.poll(tools).toEqual(["pH probe"]);
  await expect(needs.getByLabel("Tool, line 1")).toHaveValue("pH probe");
  await expectHealthy(page, problems, { label: "a check's new measuring point" });
});

test("a task's due date in the RCM is the one Maintenance has: counted from the item fitted, or from the day it was added", async ({ page, request, problems }) => {
  const off = (await (await request.get("/api/config")).json()).work_management === false;
  const tag = `r${Date.now()}`;
  const pump = await postOk(request, `${M}/positions`, { name: `Due pump ${tag}` });
  const due = async (text, outcome, task) => {
    const fm = await postOk(request, `${M}/positions/${pump.id}/failure-modes`, { text: `${text} ${tag}` });
    const res = await request.put(`${M}/failure-modes/${fm.id}/decision`, {
      data: { hidden: false, consequence: "operational", decision: { outcome, task: `${task} ${tag}`, interval: 30, interval_unit: "days" } } });
    expect(res.ok()).toBeTruthy();
  };
  const ago = new Date(Date.now() - 100 * 864e5).toISOString().slice(0, 10);
  await postOk(request, `${M}/positions/${pump.id}/fit`, { new_item: { name: `Seal ${tag}` }, on: ago });
  await due("Seal worn", "fixed_interval", "Replace the seal");
  await due("Bearing worn", "on_condition", "Listen to the bearing");
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pump.id}&tab=rcm`);
  const at = section(page, "Interval").locator(".rim-tdue");
  for (const [mode, task, says] of [
    ["Seal worn", "Replace the seal", off ? /30 days after the item there was fitted/ : /\(overdue\), 30 days after the item there was fitted/],
    ["Bearing worn", "Listen to the bearing", /counted from the day it was added/]]) {
    await trow(page, `^Failure mode: ${mode} ${tag}`).locator(".tp-nm").dblclick();
    await goTask(tasksOf(page), `${task} ${tag}`).click();
    await expect(at).toContainText(says);
  }
  await expectHealthy(page, problems, { label: "RCM due dates" });
});

test("a task's first due date: set on Add a task (behind a link), shown and changed in its Interval row, cleared", async ({ page, request, problems }) => {
  // Work management off (SMOKE_WORK_MANAGEMENT=off): a hypothetical plan says "planned", not "due".
  const off = (await (await request.get("/api/config")).json()).work_management === false;
  const due = off ? "planned" : "due";
  const tag = `d${Date.now()}`;
  const p = await plant(request, tag);
  const year = new Date().getFullYear() + 1;
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
  const acidRow = trow(page, `^Failure mode: Acid under-dosed ${tag}`);
  await acidRow.locator(".tp-nm").dblclick();
  const tasks = tasksOf(page);
  await addRow(tasks).click();
  const add = addForm(tasks);
  // Folded: the common case stays one line.
  await expect(add.getByLabel("First due")).toHaveCount(0);
  await add.getByRole("textbox", { name: "Task" }).fill(`Raise the acid dose for summer ${tag}`);
  await add.getByRole("spinbutton", { name: "Interval" }).fill("12");
  await choose(add.getByRole("combobox", { name: "Interval unit" }), "months");
  await add.getByRole("button", { name: "Set when it's first due…" }).click();
  await add.getByLabel("First due").fill(`${year}-10-01`);
  await add.getByRole("button", { name: "Save" }).click();
  await expect(titleOf(page)).toHaveText(`Raise the acid dose for summer ${tag}`);
  const iv = section(page, "Interval");
  await expect(iv.locator(".rim-tdue")).toContainText(`First ${due} 1 Oct ${year}`);
  // Changed in place: a date box, Save.
  await iv.getByRole("button", { name: "Change…" }).click();
  const form = iv.getByRole("form", { name: "When it's first due" });
  await form.getByLabel("First due").fill(`${year}-04-01`);
  await form.getByRole("button", { name: "Save" }).click();
  await expect(iv.locator(".rim-tdue")).toContainText(`First ${due} 1 Apr ${year}`);
  // Cleared: one interval from when it was made again.
  await iv.getByRole("button", { name: "Change…" }).click();
  await iv.getByRole("button", { name: "Count from last done instead" }).click();
  await expect(iv.locator(".rim-tdue")).toContainText(`Next ${due}`);
  // A task by the calendar without a date set says its next due date too.
  await page.setViewportSize({ width: 400, height: 860 });
  // Measured once the layout has settled at the new width (the drawer and the panel move in).
  await expect.poll(() => overflow(page)).toBe(0);
  await expectHealthy(page, problems, { label: "task first due" });
});

test("screenshots of a failure mode with several tasks and the table rows (SMOKE_SHOTS_DIR)", async ({ page, request }) => {
  test.skip(!SHOTS, "only when saving screenshots");
  const tag = `shot`;
  const p = await plant(request, tag);
  await postOk(request, `${M}/failure-modes/${p.acid.id}/tasks`, {
    name: "Replace the acid pump at its rated life", interval: 24, unit: "months", outcome: "fixed_interval",
    instructions: "Swap the pump head; prime the line.",
  });
  await postOk(request, `${M}/tasks/${p.own}/failure-modes/${p.cya.id}`, {});
  for (const [w, h] of [[1280, 800], [400, 860]]) {
    await page.setViewportSize({ width: w, height: h });
    await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pool.id}&tab=rcm`);
    const row = trow(page, `^Failure mode: Acid under-dosed ${tag}`).first();
    await expect(row).toContainText("+1 task");
    await row.locator(".tp-chev").click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/rcm-tasks-rows-${w}.png` });
    if (w > 600) await row.locator(".tp-nm").dblclick();
    else {
      await row.getByRole("button", { name: /^Actions for / }).click();
      await page.getByRole("menuitem", { name: "Open", exact: true }).click();
    }
    await expect(panel(page)).toBeVisible();
    await tasksOf(page).scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/rcm-tasks-panel-${w}.png` });
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
});
