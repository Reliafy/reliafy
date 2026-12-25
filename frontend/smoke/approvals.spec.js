// A team's rule holds a change: the save becomes "This needs approval", sending it changes nothing yet,
// and the last yes makes it. On a task in the Explorer, one save that's a new task and what it needs, a
// visit put off, and one that somebody else got to first.
import { test, expect, open } from "./health.js";
import { choose } from "./select.js";
import { M, asks, day, healthy, panel, sendIt, sent, sideways, team, typed } from "./team.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };

for (const width of [1280, 400]) {
  test(`a task's new interval waits for approval, then is made, at ${width} px`, async ({ page, request, problems }) => {
    const t = await team(page, request, ["plan_change"]);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, t.at(`&mtask=${t.task.id}`));
      const every = panel(page).getByRole("spinbutton").first();
      await every.fill("45");
      await panel(page).getByRole("button", { name: "Save", exact: true }).click();
      await expect(asks(page)).toContainText("must approve it first. Nothing has been changed yet.");
      await expect(asks(page)).toContainText("every 45 days");
      expect(await sideways(page)).toBeLessThanOrEqual(0);

      // Cancel: the form still has it.
      await asks(page).getByRole("button", { name: "Cancel" }).click();
      await expect(asks(page)).toHaveCount(0);
      await expect(every).toHaveValue("45");
      await panel(page).getByRole("button", { name: "Save", exact: true }).click();
      await asks(page).getByLabel("Reason").fill("The last six came back clean");
      await asks(page).getByRole("button", { name: "Send for approval" }).click();
      await expect(sent(page)).toContainText("Nothing changes until it's approved");
      expect(await t.interval()).toBe(30);
      await sent(page).getByRole("button", { name: "Done" }).click();
      // The page is read again: as the plan still is, and what waits.
      await expect(every).toHaveValue("30");
      const line = panel(page).getByRole("link", { name: /^Waiting for / });
      await expect(line).toBeVisible();

      await line.click();
      await expect(page.getByText("The last six came back clean")).toBeVisible();
      await page.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.locator(".chip, .badge").getByText("Approved").first()).toBeVisible();
      expect(await t.interval()).toBe(45);
      await open(page, t.at(`&mtask=${t.task.id}`));
      await expect(every).toHaveValue("45");
      await expect(panel(page).getByRole("link", { name: /^Approved by / })).toBeVisible();
      await healthy(page, problems, `an approved interval at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}

for (const width of [1280, 400]) {
  test(`one change taken back isn't offered to be sent again: it says to make it again, at ${width} px`, async ({ page, request, problems }) => {
    const t = await team(page, request, ["plan_change"]);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, t.at(`&mtask=${t.task.id}`));
      await panel(page).getByRole("spinbutton").first().fill("45");
      await panel(page).getByRole("button", { name: "Save", exact: true }).click();
      await sendIt(page);
      await panel(page).getByRole("link", { name: /^Waiting for / }).click();
      await expect(page.getByRole("button", { name: "Send again…" })).toBeVisible();
      await page.getByRole("button", { name: "Withdraw…" }).click();
      const sure = page.getByRole("alertdialog");
      await expect(sure).toContainText("make the change again");
      await sure.getByRole("button", { name: "Withdraw", exact: true }).click();
      await expect(page.locator("main")).toContainText("If the change is still wanted, make it again.");
      await expect(page.getByRole("button", { name: "Send again…" })).toHaveCount(0);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await shot(page, `withdrawn-one-change-${width}`);
      expect(await t.interval()).toBe(30);
      await healthy(page, problems, `one change taken back at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}

test("a new task and its cost are one request, and both are there once it's approved", async ({ page, request, problems }) => {
  const t = await team(page, request, ["plan_change"]);
  try {
    await open(page, t.at(""));
    await page.getByRole("button", { name: /Add a task|Add task/ }).first().click();
    const form = page.getByRole("form", { name: "Add a task" });
    await form.getByPlaceholder("e.g. Inspect the guard").fill("Grease the bearings");
    await form.getByRole("spinbutton").first().fill("3");
    await form.getByRole("button", { name: "Cost", exact: true }).click();
    await form.getByRole("spinbutton", { name: /^Each time/ }).fill("40");
    await form.getByRole("button", { name: "Add task", exact: true }).click();
    await expect(asks(page)).toContainText("Grease the bearings");
    await asks(page).getByRole("button", { name: "Send for approval" }).click();
    await expect(sent(page)).toBeVisible();
    await sent(page).getByRole("link", { name: "See the request" }).click();
    await expect(page.getByRole("heading", { name: /^New task “Grease the bearings”: every 3 months/ })).toBeVisible();
    const names = async () => (await t.send("get", `/plans/on/${t.position.id}`)).tasks.map((x) => x.name);
    expect(await names()).toEqual(["Check the seal"]);
    // What it does to the plan, from the request.
    await page.getByRole("link", { name: "The next 12 months, before and after" }).click();
    await expect(page.getByText(/It can't be changed meanwhile/)).toBeVisible();
    await expect(page.getByRole("cell", { name: "Add a task" })).toBeVisible();
    await page.getByRole("link", { name: /^Waiting for / }).click();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect.poll(names).toEqual(expect.arrayContaining(["Check the seal", "Grease the bearings"]));
    await healthy(page, problems, "a new task approved");
  } finally {
    await t.gone();
  }
});

test("a visit put off waits, and stays due on its first date until then", async ({ page, request, problems }) => {
  const t = await team(page, request, ["defer_visit"]);
  try {
    await open(page, t.at(`&mtask=${t.task.id}`));
    await panel(page).getByRole("button", { name: "Defer…" }).click();
    const dialog = page.getByRole("dialog", { name: /^Defer / });
    await dialog.getByLabel("New date").first().fill(typed(day(13)));
    await dialog.getByLabel("New date").first().blur();
    await dialog.getByLabel("Why").fill("Waiting for the seal kit");
    await dialog.getByRole("button", { name: "Defer it" }).click();
    await expect(asks(page).getByLabel("Reason")).toHaveValue("Waiting for the seal kit");
    await asks(page).getByRole("button", { name: "Send for approval" }).click();
    await expect(sent(page)).toBeVisible();
    await sent(page).getByRole("button", { name: "Done" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const due = async () => (await t.send("get", `/visits/${t.task.id}`)).due;
    expect(await due()).toBe(day(10));
    await panel(page).getByRole("link", { name: /^Waiting for / }).click();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect.poll(due).toBe(day(13));
    await healthy(page, problems, "an approved deferral");
  } finally {
    await t.gone();
  }
});

test("where the rule allows it, it's done now and approved after", async ({ page, request, problems }) => {
  const t = await team(page, request, ["plan_change"], { after: true });
  try {
    await open(page, t.at(`&mtask=${t.task.id}`));
    await panel(page).getByRole("spinbutton").first().fill("45");
    await panel(page).getByRole("button", { name: "Save", exact: true }).click();
    await asks(page).getByRole("radio", { name: /Now, approve it after/ }).click();
    await asks(page).getByRole("button", { name: "Do it now" }).click();
    await expect(asks(page)).toHaveCount(0);
    // Saved, as any other save: it says so, and the task is closed for good, not just while the page is read again.
    await expect(page.getByText("Saved Check the seal.")).toBeVisible();
    await expect(panel(page)).toHaveCount(0);
    await expect(page).not.toHaveURL(/mtask=/);
    await open(page, t.at(`&mtask=${t.task.id}`));
    await expect(panel(page).getByRole("spinbutton").first()).toHaveValue("45");
    await expect(panel(page).getByRole("link", { name: /^Done already, waiting for / })).toBeVisible();
    expect(await t.interval()).toBe(45);
    await healthy(page, problems, "done now, approved after");
  } finally {
    await t.gone();
  }
});

test("done now: the same interval is still offered for the same task on an identical position", async ({ page, request, problems }) => {
  let twin;
  const t = await team(page, request, ["plan_change"], { after: true }, async (send, position) => {
    const on = async (name) => {
      const at = await send("post", "/positions", { name, parent_id: position.id });
      const mode = await send("post", `/positions/${at.id}/failure-modes`, { text: "Runs dry" });
      const task = await send("post", `/positions/${at.id}/tasks`, { name: "Grease it", interval: 30, unit: "days", last_done: day(-20) });
      await send("post", `/tasks/${task.id}/failure-modes/${mode.id}`, {});
      return { at, mode, task };
    };
    twin = [await on("Motor A"), await on("Motor B")];
  });
  const now = async () => {
    await asks(page).getByRole("radio", { name: /Now, approve it after/ }).click();
    await asks(page).getByRole("button", { name: "Do it now" }).click();
    await expect(asks(page)).toHaveCount(0);
  };
  const interval = async (task) => (await t.send("get", `/tasks/${task.id}/lsa`)).task.interval;
  try {
    await open(page, `/asset-register/explorer?root=${t.position.id}&sel=${twin[0].at.id}&tab=maintenance&mtask=${twin[0].task.id}`);
    await panel(page).getByRole("spinbutton").first().fill("45");
    await panel(page).getByRole("button", { name: "Save", exact: true }).click();
    await now();
    const offer = page.getByRole("group", { name: "The same task on identical positions" });
    await expect(offer).toContainText("Motor B has “Grease it” every 30 days");
    await expect(page.getByRole("row").filter({ hasText: "Grease it" }).first()).toContainText("45 days"); // the table beside it, already
    expect(await interval(twin[1].task)).toBe(30);
    await offer.getByRole("button", { name: "Apply to Motor B" }).click();
    await now(); // a change of its own, which the rule covers too
    await expect(offer).toHaveCount(0);
    await expect.poll(() => interval(twin[1].task)).toBe(45);
    expect(await interval(twin[0].task)).toBe(45);
    await expect(panel(page)).toHaveCount(0);

    // The same from its failure mode, on the RCM tab: the new interval shows, and the offer with it. (Approved
    // first: one change to a thing waits at a time.)
    await t.approve();
    await open(page, `/asset-register/explorer?root=${t.position.id}&sel=T:${twin[0].mode.id}:${twin[0].task.id}&tab=rcm`);
    await page.getByRole("rowheader", { name: /^Task: Grease it/ }).click();
    await page.getByRole("button", { name: "Change how often to do “Grease it”" }).click();
    const row = page.getByRole("region", { name: "Interval", exact: true });
    await row.getByRole("spinbutton").first().fill("60");
    await row.getByRole("button", { name: "Save", exact: true }).click();
    await now();
    await expect(offer).toContainText("Motor B has “Grease it” every 45 days");
    await expect(row).toContainText("Every 60 days");
    await healthy(page, problems, "done now, and on its twin");
  } finally {
    await t.gone();
  }
});

test("approved, but somebody changed the same thing first: its author takes that in and makes it", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  try {
    const { me } = await t.send("get", "/approvals/settings");
    const draft = await t.send("post", "/plan-drafts", { title: "Check it less often", changes: [
      { do: "tasks.update", args: { task_id: t.task.id, interval: 45 } }] });
    const rule = await t.send("post", "/approvals/rules", { rule: { what: ["plan_change"], own: true, steps: [{ people: [me], need: "any" }] } });
    await open(page, `/maintenance/plans/drafts/${draft.id}`);
    await page.getByRole("button", { name: "Issue…" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Issue", exact: true }).click();
    await asks(page).getByRole("button", { name: "Send for approval" }).click();
    await sent(page).getByRole("button", { name: "Done" }).click();
    await expect(page.getByText(/It can't be changed meanwhile/)).toBeVisible();
    // Somebody else's change, before there was a rule to hold it.
    const saved = (await t.send("get", "/approvals/settings")).rules.find((r) => r.what.includes("plan_change"));
    await t.send("delete", `/approvals/rules/${saved.id}?rev=${saved.rev}`);
    await t.send("patch", `/tasks/${t.task.id}`, { interval: 60 });
    expect(rule).toBeTruthy();
    await page.getByRole("link", { name: /^Waiting for / }).click();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByText("Approved, but the change isn't made yet")).toBeVisible();
    await open(page, `/maintenance/plans/drafts/${draft.id}`);
    await expect(page.getByText("Approved, but not made yet")).toBeVisible();
    await page.getByRole("button", { name: "Preview it again with these in" }).click();
    await page.getByRole("button", { name: "Make it now" }).click();
    await expect(page.getByRole("heading", { name: "Issued", exact: true })).toBeVisible();
    expect(await t.interval()).toBe(45);
    await healthy(page, problems, "a draft made after its approval");
  } finally {
    await t.gone();
  }
});

test("a failure report's change waits as one with what it does to the package and the open job", async ({ page, request, problems }) => {
  let x;
  const t = await team(page, request, ["plan_change"], {}, async (send, position) => {
    const post = (path, data) => send("post", path, data);
    const grease = await post(`/positions/${position.id}/tasks`, { name: "Grease the bearings", interval: 1, unit: "months" });
    const belt = await post(`/positions/${position.id}/tasks`, { name: "Check the belt", interval: 1, unit: "months" });
    const pkg = await post("/packages", { name: "Monthly service", position_id: position.id, every: 1, unit: "months", anchor: day(5), tasks: [grease.id, belt.id] });
    const { work_order: job } = await post(`/packages/${pkg.id}/raise`, {});
    const report = await post("/failure-reports", { position_id: position.id, title: "Bearing ran hot" });
    await post(`/failure-reports/${report.id}/plan-changes`, { change: { task_id: grease.id, interval: 3, unit: "months" } });
    x = { grease, pkg, job, report };
  });
  try {
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${t.position.id}&report=${x.report.id}`);
    const detail = page.locator(".fr-detail");
    const plan = detail.getByRole("region", { name: "Changes to the plan" });
    const show = async () => {
      const card = detail.getByRole("button", { name: "Corrective actions", exact: true });
      await expect(card).toBeVisible();
      if ((await card.getAttribute("aria-expanded")) === "false") await card.click();
    };
    const taskNow = async () => (await t.send("get", `/tasks/${x.grease.id}/lsa`)).task.interval;
    await show();
    await plan.getByRole("button", { name: /^Make the change/ }).click();
    const make = page.getByRole("dialog", { name: "Make this change to the plan?" });
    await expect(make.getByRole("radio", { name: /every 3rd visit/ })).toBeChecked();
    const line = make.getByRole("checkbox", { name: `Take the task off work order #${x.job.number}` });
    if (!(await line.isChecked())) await line.check();
    await make.getByRole("button", { name: "Make the change" }).click();
    await expect(asks(page)).toContainText("“Grease the bearings”: every 3 months, was every month");
    await expect(asks(page)).toContainText("Bearing ran hot");
    await shot(page, "report-change-asks-1280");
    await sendIt(page, "Greased far too often");
    // Nothing is made, and the report says so.
    await show();
    await expect(plan).toContainText("Proposed");
    await expect(page.getByText("Changed the plan.")).toHaveCount(0);
    expect(await taskNow()).toBe(1);
    expect(JSON.stringify(await t.send("get", `/packages/${x.pkg.id}`))).not.toMatch(/"every_nth":\s*3/);
    // One request with all of it; the last yes makes all of it.
    const [request_] = (await t.send("get", "/approvals/waiting")).requests;
    await open(page, `/maintenance/approvals?id=${request_.id}`);
    await expect(page.getByText("Greased far too often")).toBeVisible();
    await expect(page.locator("main")).toContainText("Monthly service");
    await shot(page, "report-change-request-1280");
    await t.approve();
    expect(await taskNow()).toBe(3);
    expect(JSON.stringify(await t.send("get", `/packages/${x.pkg.id}`))).toMatch(/"every_nth":\s*3/);
    expect(JSON.stringify((await t.send("get", `/work-orders/${x.job.id}`)).taken_off || [])).toContain("Grease the bearings");
    await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${t.position.id}&report=${x.report.id}`);
    await show();
    await expect(plan).toContainText("Made");
    await healthy(page, problems, "a report's change approved");
  } finally {
    await t.gone();
  }
});

for (const width of [1280, 400]) {
  test(`a sheet of tasks says it needs approval, waits with its file and comes in on the yes, at ${width} px`, async ({ page, request, problems }) => {
    const t = await team(page, request, ["plan_change"]);
    try {
      await page.setViewportSize({ width, height: 860 });
      await open(page, "/maintenance/work-orders");
      const pane = page.locator(".sheet-import");
      const bring = async () => {
        await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
        await page.getByRole("radio", { name: "Maintenance plan" }).click();
        await pane.locator("input[type=file]").setInputFiles({ name: "plan.csv", mimeType: "text/csv", buffer: Buffer.from(
          ["position,name,interval,unit", "Transfer pump,Grease the bearings,3,months", "Transfer pump,Check the belt,1,months"].join("\r\n")) });
        await pane.getByRole("button", { name: "Check every row" }).click();
      };
      await bring();
      await expect(pane).toContainText(/Bringing it in needs approval: .+\. Nothing goes in until then\./);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await shot(page, `import-needs-approval-${width}`);
      await pane.getByRole("button", { name: "Import", exact: true }).click();
      await expect(asks(page)).toContainText("New task “Check the belt”: every month");
      await shot(page, `import-asks-${width}`);
      await sendIt(page);
      const names = async () => (await t.send("get", `/plans/on/${t.position.id}`)).tasks.map((x) => x.name).sort();
      expect(await names()).toEqual(["Check the seal"]);
      await t.approve();
      expect(await names()).toEqual(["Check the belt", "Check the seal", "Grease the bearings"]);
      // The same sheet again: it's all there, so there's nothing to ask.
      await open(page, "/maintenance/work-orders");
      await bring();
      await expect(pane).toContainText("2 already here");
      await expect(pane).not.toContainText("needs approval");
      await healthy(page, problems, `an import approved at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}

for (const width of [1280, 400]) {
  test(`a rule that starts at a cost says what it doesn't hold, at ${width} px`, async ({ page, request, problems }) => {
    const t = await team(page, request, null);
    try {
      await page.setViewportSize({ width, height: 900 });
      await open(page, "/team");
      await page.getByRole("button", { name: /Add a rule/ }).first().click();
      const form = page.locator(".appr-form");
      await form.getByRole("checkbox", { name: "Changing a plan" }).check();
      await expect(form).toContainText("Changes with no known cost aren't held by it.");
      await form.getByRole("textbox", { name: /Costing at least/ }).fill("1000");
      await shot(page, `rule-cost-hint-${width}`);
      // Tried with no cost, it says why the rule doesn't hold it.
      await choose(form.getByRole("combobox", { name: "Step 1 asks" }), "people");
      await form.getByRole("checkbox", { name: /Dev User/ }).first().check();
      const tried = form.locator(".appr-try");
      await tried.getByRole("textbox", { name: "Cost" }).fill("");
      await tried.getByRole("button", { name: "Try it" }).click();
      await expect(tried).toContainText("This rule starts at a cost, and this change has none, so it doesn't hold it.");
      await tried.getByRole("status").first().scrollIntoViewIfNeeded();
      await shot(page, `rule-try-no-cost-${width}`);
      await tried.getByRole("textbox", { name: "Cost" }).fill("1000");
      await tried.getByRole("button", { name: "Try it" }).click();
      await expect(tried).toContainText("This change would wait.");
      await expect(tried).not.toContainText("starts at a cost");
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await healthy(page, problems, `a rule with a cost at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}

// The cost a rule goes by has every hour in it; nobody is shown more than the cost without private rates.
for (const width of [1280, 400]) {
  test(`closing a job a cost rule holds says what it goes by, and so does the request, at ${width} px`, async ({ page, request, problems }) => {
    const said = /cost \$40, and with any labour at private rates it reaches this rule's \$5,000/i;
    const t = await team(page, request, null);
    try {
      const { me } = await t.send("get", "/approvals/settings");
      await t.send("put", `/people/${me}/rate`, { rate: 124.5 });
      const job = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Rebuild the pump end", due: day(2) });
      await t.send("post", `/work-orders/${job.id}/labour`, { uid: me, hours: 60 });
      await t.send("post", `/work-orders/${job.id}/costs`, { description: "Gaskets", amount: 40 });
      await t.send("post", "/approvals/rules", { rule: { what: ["close_job"], when: { cost_from: 5000 }, own: true, steps: [{ people: [me], need: "any" }] } });
      await page.setViewportSize({ width, height: 900 });
      await open(page, `/maintenance/work-orders/${job.id}`);
      await choose(page.getByLabel("What was done"), "repair");
      await page.getByRole("button", { name: "Close work order" }).click();
      await expect(asks(page)).toContainText(said);
      await expect(asks(page)).not.toContainText("7,");
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await shot(page, `cost-held-${width}`);
      await sendIt(page);
      const [waits] = (await t.send("get", "/approvals/waiting")).requests;
      await open(page, `/maintenance/approvals?id=${waits.id}`);
      await expect(page.getByText(said)).toBeVisible();
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await shot(page, `cost-request-${width}`);
      await healthy(page, problems, `a request for a costly job at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}
