// A team's rule holds a change: the save becomes "This needs approval", sending it changes nothing yet,
// and the last yes makes it. On a task in the Explorer, one save that's a new task and what it needs, a
// visit put off, and one that somebody else got to first.
import { test, expect, open, expectHealthy } from "./health.js";

const M = "/api/maintenance";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const typed = (iso) => iso.split("-").reverse().join("/");
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// A team of one, whose rules let the author approve their own (the smoke server has one person).
async function team(page, request, what, rule = {}) {
  const made = await (await request.post("/api/teams", { data: { name: `Approvals ${Date.now() % 1000000}` } })).json();
  const headers = { "X-Workspace-Id": made.id };
  const send = async (method, path, data) => {
    const res = await request[method](`${M}${path}`, { headers, data });
    expect(res.ok(), `${method} ${path}: ${res.status()} ${await res.text()}`).toBeTruthy();
    return res.json();
  };
  const position = await send("post", "/positions", { name: "Transfer pump" });
  const task = await send("post", `/positions/${position.id}/tasks`, { name: "Check the seal", interval: 30, unit: "days", last_done: day(-20) });
  const { me } = await send("get", "/approvals/settings");
  if (what) await send("post", "/approvals/rules", { rule: { what, steps: [{ people: [me], need: "any" }], own: true, ...rule } });
  await page.addInitScript((id) => localStorage.setItem("reliafy.workspace", id), made.id);
  const at = (more) => `/asset-register/explorer?root=${position.id}&sel=${position.id}&tab=maintenance${more}`;
  return { send, position, task, at, interval: async () => (await send("get", `/tasks/${task.id}/lsa`)).task.interval,
    gone: () => request.delete(`/api/teams/${made.id}`) };
}

// The browser logs a held change's 409 as an error; anything else is one.
async function healthy(page, problems, label) {
  problems.splice(0, problems.length, ...problems.filter((p) => !/status of 409 \(Conflict\)/.test(p)));
  await expectHealthy(page, problems, { label });
}
const panel = (page) => page.getByRole("form", { name: /^Task: / });
const asks = (page) => page.getByRole("dialog", { name: "This needs approval" });
const sent = (page) => page.getByRole("dialog", { name: "Sent for approval" });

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
    await expect(panel(page)).toHaveCount(0); // saved, as any other save
    await open(page, t.at(`&mtask=${t.task.id}`));
    await expect(panel(page).getByRole("spinbutton").first()).toHaveValue("45");
    await expect(panel(page).getByRole("link", { name: /^Done already, waiting for / })).toBeVisible();
    expect(await t.interval()).toBe(45);
    await healthy(page, problems, "done now, approved after");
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
