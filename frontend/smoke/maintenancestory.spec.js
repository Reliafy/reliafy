// One pump's story in the app, start to finish: its worn seal decided in RCM (checked every 500 hours or 6
// months), the check in a 500 hour service, the service's work order raised from Orders, the oil changed and the
// seal checked with a problem found, the repair job raised from that and the pump changed on it, the next service
// still at 1,000 hours, the failure in the pump's life data and its history, what the check came to in RCM; then an
// overhaul that starts the service again, and its dates move. backend/tests/test_maintenance_story.py is the same
// over the API, on days that pass. At 400 px nothing scrolls the page sideways. Then the same in a team whose rule
// covers every change to the plan: each waits for a yes, the work goes on as it did, and the story ends the same.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { setEvery } from "./howoften.js";
import { choose } from "./select.js";
import { asks, healthy, sendIt, team } from "./team.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const daysAgo = (n) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
const details = (page) => page.getByRole("complementary", { name: "Details" });
const row = (page, name) => page.getByRole("treegrid", { name: /and their RCM/ }).getByRole("row", { name: new RegExp(`^${name}`) });

// The access answer after a Pro plan has ended (backend/maintenance/access.py): everything to read, nothing to change.
const ENDED = {
  allowed: true, tree: true, graph: false, edit: false, edit_tree: true, keep_reports: true, code: "maintenance_ended",
  why: "Your Pro plan has ended. Everything is kept.", pro: true, work_orders: true,
};

// A pump fitted 50 days ago, now at 490 hours, with the function and the failure mode its RCM decides.
async function pump(request, tag, post = (path, data) => postOk(request, `${M}${path}`, data)) {
  const site = await post("/locations", { name: `Pump house ${tag}` });
  const pos = await post("/positions", { name: `Feed pump ${tag}`, location_id: site.id });
  await post(`/positions/${pos.id}/fit`, { new_item: { name: `Pump set ${tag}`, serial: "FP-1" }, on: daysAgo(50) });
  const meter = await post(`/positions/${pos.id}/points`, { name: "Hours run", kind: "counter", unit: "hours" });
  await post(`/points/${meter.id}/readings`, { value: 0, on: daysAgo(50) });
  await post(`/points/${meter.id}/readings`, { value: 490, on: daysAgo(1) });
  const fn = await post(`/positions/${pos.id}/functions`, { text: `Pump water ${tag}` });
  const ff = await post(`/functions/${fn.id}/failures`, { text: `No water ${tag}` });
  const mode = await post(`/positions/${pos.id}/failure-modes`, { text: `Seal worn ${tag}`, functional_failure_id: ff.id });
  return { post, site, pos, meter, mode };
}

test("a pump's year: decided, serviced, found worn, repaired, recorded, overhauled", async ({ page, request, problems }) => {
  const tag = `y${Date.now()}`;
  const p = await pump(request, tag);
  const plan = async (method, path, data) => {
    const res = await request[method](`${M}${path}`, { data });
    expect(res.ok(), `${path}: ${res.status()}`).toBeTruthy();
    return res.json();
  };
  await story({ page, tag, p, read: async (path) => (await request.get(`${M}${path}`)).json(), plan });
  await expectHealthy(page, problems);
});

test("the same pump's year in a team whose rule covers the plan", async ({ page, request, problems }) => {
  const tag = `r${Date.now()}`;
  let p;
  const t = await team(page, request, ["plan_change"], {}, async (send) => { p = await pump(request, tag, (path, data) => send("post", path, data)); });
  const read = (path) => t.send("get", path);
  let asked = 0;
  // A change to the plan made over the API waits as one made on a screen does. What it made is found by its name.
  const plan = async (method, path, data) => {
    const res = await request[method](`${M}${path}`, { data, headers: { ...t.headers, "X-Approval": "send" } });
    expect(res.status(), `${path}: ${await res.text()}`).toBe(202);
    await t.approve();
    asked += 1;
    if (!data.name) return null;
    return path === "/packages" ? (await read("/packages")).packages.find((x) => x.name === data.name)
      : (await read(`/positions/${p.pos.id}`)).tasks.find((x) => x.name === data.name);
  };
  // One saved on a screen: it says it needs approval, nothing has changed, and then somebody says yes.
  const agreed = async (again) => {
    await expect(asks(page)).toContainText("Nothing has been changed yet.");
    await shot(page, `story-held-${asked}`);
    await sendIt(page);
    await t.approve();
    asked += 1;
    await again();
  };
  try {
    await story({ page, tag, p, read, plan, agreed });
    expect(asked).toBeGreaterThan(4);
    await healthy(page, problems, "a pump's year under a rule");
  } finally {
    await t.gone();
  }
});

// `read`: a GET; `plan`: a change to the plan over the API; `agreed`: after one is saved on a screen, what gets it
// made, then the screen opened again (nothing without a rule).
async function story({ page, tag, p, read, plan, agreed = async () => {} }) {
  test.setTimeout(150_000);
  page.setDefaultTimeout(15_000);
  await page.setViewportSize({ width: 1280, height: 860 });

  // RCM: the seal worn is operational, and worth a check every 500 hours or 6 months.
  const rcm = `/asset-register/explorer?arrange=positions&sel=${p.pos.id}&tab=rcm`;
  await open(page, rcm);
  await row(page, `Failure mode: Seal worn ${tag}`).locator(".tp-nm").dblclick();
  await details(page).getByRole("radiogroup", { name: "Consequence category" }).getByRole("radio", { name: "Operational", exact: true }).click();
  await details(page).getByRole("radiogroup", { name: "Which task is worth doing?" }).getByRole("radio", { name: /Task\(s\) worth doing/ }).click();
  const add = details(page).getByRole("group", { name: "The decision's task" });
  await add.getByRole("radiogroup", { name: "Kind of task" }).getByRole("radio", { name: /On condition/ }).click();
  await add.getByRole("textbox", { name: "Task", exact: true }).fill(`Check the seal ${tag}`);
  await setEvery(add, 500, "hours");
  await add.getByRole("spinbutton", { name: "Second limit (optional)" }).fill("6");
  await choose(add.getByRole("combobox", { name: "Second limit's unit" }), "months");
  await shot(page, "story-decide");
  await add.getByRole("button", { name: "Save", exact: true }).click();
  await agreed(async () => {
    const [made] = (await read(`/failure-modes/${p.mode.id}/tasks`)).tasks;
    await open(page, `${rcm}&fm=T:${p.mode.id}:${made.id}`);
  });
  await expect(details(page).locator(".pnl-title")).toHaveText(`Check the seal ${tag}`);
  const interval = details(page).getByRole("region", { name: "Interval", exact: true });
  await expect(interval).toContainText("Every 500 hours or 6 months, whichever comes first");
  await expect(interval).not.toContainText("did it on"); // no work order has yet
  const [seal] = (await read(`/failure-modes/${p.mode.id}/tasks`)).tasks;
  expect([seal.interval, seal.also_interval, seal.also_unit]).toEqual([500, 6, "months"]);

  // In the 500 hour service with the oil.
  const oil = await plan("post", `/positions/${p.pos.id}/tasks`, { name: `Change the oil ${tag}`, interval: 500, unit: "hours" });
  const service = await plan("post", "/packages", { name: `500 h service ${tag}`, position_id: p.pos.id, every: 500, unit: "hours", anchor_reading: 0, tasks: [seal.id, oil.id] });
  const [first] = (await read(`/packages/${service.id}`)).next_visits;
  expect(first.hours).toBe(500);

  // Orders lists the visit in the pump house, and raises it, as the daily run would.
  await open(page, `/maintenance/work-orders?tab=due&location=${p.site.id}`);
  await expect(page.getByRole("link", { name: `500 h service ${tag}` })).toBeVisible();
  await shot(page, "story-due");
  await page.getByRole("button", { name: /^Create .*work order/ }).click();
  await expect(page.getByText(/^1 work order created/)).toBeVisible();
  const { open_work_order: raised } = await read(`/packages/${service.id}`);

  // The visit: the oil changed, the seal found worn.
  await p.post(`/points/${p.meter.id}/readings`, { value: 502, on: daysAgo(0) });
  await p.post(`/work-orders/${raised.id}/labour`, { hours: 2, who: "Ana", rate: 100 });
  await open(page, `/maintenance/work-orders/${raised.id}`);
  const answer = (name) => page.getByRole("radiogroup", { name: `${name} ${tag}: was it done?` });
  await answer("Change the oil").getByRole("radio", { name: "Done", exact: true }).click();
  await answer("Check the seal").getByRole("radio", { name: "Done with a problem" }).click();
  await shot(page, "story-problem");
  await page.getByRole("radio", { name: "Degraded" }).click();
  await page.getByLabel("What was wrong?").fill("Weeping at the gland");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  // The task's own failure mode is picked for it.
  await expect(page.getByText(`Degraded: Seal worn ${tag}. Weeping at the gland`)).toBeVisible();
  await page.getByRole("button", { name: "Close work order" }).click();
  const offer = page.getByRole("button", { name: "Raise a corrective work order" });
  await expect(offer).toBeVisible();
  await shot(page, "story-closed");
  await offer.click();
  await expect(page.getByText(/^corrective · open/)).toBeVisible();
  await shot(page, "story-repair");

  // The next service still waits for 1,000 hours: a repair isn't a service.
  await open(page, `/maintenance/packages/${service.id}`);
  const visits = page.getByRole("region", { name: "Next visits" });
  await expect(visits.getByRole("row").nth(1)).toContainText("at 1,000 h");
  await shot(page, "story-next");

  // The repair: the pump changed, its seal failed.
  const [repair] = (await read(`/work-orders?location_id=${p.site.id}&status=open`)).work_orders;
  await open(page, `/maintenance/work-orders/${repair.id}`);
  const field = (name) => page.getByRole("combobox", { name, exact: true });
  await choose(field("What was done"), { label: /^Replaced/ });
  await choose(field("Did it fail?"), "yes");
  await choose(field("Which way did it fail?"), { label: new RegExp(`^Seal worn ${tag}`) });
  // The new pump isn't named: it's called after the one it replaces, as the form says.
  await shot(page, "story-replace");
  await page.getByRole("button", { name: "Close work order" }).click();
  await expect(page.getByText(/^corrective · closed/)).toBeVisible();

  // The failure is in the pump's life data, under its mode; the new pump has started its own.
  await open(page, `/asset-register/positions/${p.pos.id}`);
  const lives = page.getByRole("region", { name: "Life data" });
  await expect(lives.getByRole("row", { name: new RegExp(`failed.* Seal worn ${tag}`, "i") })).toContainText("50");
  await expect(lives.getByRole("row")).toHaveCount(3); // the heading, the pump that failed and the one fitted now
  await lives.scrollIntoViewIfNeeded();
  await shot(page, "story-life");

  // RCM says which job did the check, that it found something, and what the visit came to.
  const task = `${rcm}&fm=T:${p.mode.id}:${seal.id}`;
  await open(page, task);
  const cameTo = new RegExp(`Work order #${raised.number} did it on .+ and found a problem\\. The visit took 2 h and cost \\S*200 for its 2 tasks\\.`);
  await expect(details(page)).toContainText(cameTo);
  await shot(page, "story-rcm-done");

  // The overhaul starts the service again: 500 hours on from its reading.
  const overhaul = await plan("post", `/positions/${p.pos.id}/tasks`, { name: `Overhaul the pump ${tag}`, interval: 4, unit: "years" });
  await plan("put", `/tasks/${overhaul.id}/restarts`, { links: [{ kind: "package", id: service.id }] });
  await p.post(`/points/${p.meter.id}/readings`, { value: 560, on: daysAgo(0) });
  const job = await p.post("/work-orders", { position_id: p.pos.id, title: `Overhaul ${tag}`, type: "preventive", task_id: overhaul.id });
  await open(page, `/maintenance/work-orders/${job.id}`);
  const moves = page.getByRole("region", { name: "Closing this moves" });
  await expect(moves).toContainText(`500 h service ${tag}`);
  await choose(field("What was done"), "Repaired it"); // overhauled where it stands: the pump stays
  await moves.scrollIntoViewIfNeeded();
  await shot(page, "story-overhaul");
  await page.getByRole("button", { name: "Close work order" }).click();
  await expect(page.getByText(/^preventive · closed/)).toBeVisible();
  await open(page, `/maintenance/packages/${service.id}`);
  await expect(visits.getByRole("row").nth(1)).toContainText("at 1,060 h");
  expect((await read(`/positions/${p.pos.id}`)).life_data).toHaveLength(2);
  await shot(page, "story-restarted");

  // The same on a phone: nothing wider than the screen.
  await page.setViewportSize({ width: 400, height: 860 });
  for (const [name, path] of [["package", `/maintenance/packages/${service.id}`], ["job", `/maintenance/work-orders/${raised.id}`],
    ["overhaul", `/maintenance/work-orders/${job.id}`], ["position", `/asset-register/positions/${p.pos.id}`], ["rcm", task]]) {
    await open(page, path);
    if (name === "rcm") await expect(details(page)).toContainText(cameTo);
    expect(await sideways(page), name).toBeLessThanOrEqual(0);
    await shot(page, `story-phone-${name}`);
  }
}

test("a late task: the change dialog says it's late; after a plan has ended the package is there, greyed", async ({ page, request, problems }) => {
  const tag = `v${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const pos = await post("/positions", { name: `Fan ${tag}` });
  const belt = await post(`/positions/${pos.id}/tasks`, { name: `Check the belt ${tag}`, interval: 4, unit: "weeks", start: daysAgo(10) });
  const round = await post("/packages", { name: `Four weekly round ${tag}`, position_id: pos.id, every: 4, unit: "weeks", anchor: daysAgo(0), tasks: [belt.id] }); // it was late when it went in, so it still is
  await page.setViewportSize({ width: 1280, height: 860 });
  const taskPath = `/asset-register/explorer?arrange=positions&sel=${pos.id}&tab=maintenance&mtask=${belt.id}`;
  await open(page, taskPath);
  const form = page.getByRole("complementary", { name: `Check the belt ${tag}` });
  await form.getByRole("group", { name: "How often" }).getByRole("spinbutton", { name: "How many" }).fill("8");
  await form.getByRole("button", { name: "Save", exact: true }).click();
  const ask = page.getByRole("dialog", { name: /Change how often/ });
  await expect(ask).toContainText(/\d{4}, late/);
  await shot(page, "late-dialog");
  await page.setViewportSize({ width: 400, height: 860 });
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "late-dialog-phone");
  await ask.getByRole("button", { name: "Cancel" }).click();

  // After the plan has ended the page is all there, and its buttons are greyed.
  await page.setViewportSize({ width: 1280, height: 860 });
  await page.route("**/api/me/bootstrap", async (route) => {
    const got = await route.fetch();
    const body = await got.json();
    body.parts.maintenance_access = ENDED;
    await route.fulfill({ response: got, json: body });
  });
  await page.route("**/api/maintenance/access", (route) => route.fulfill({ json: ENDED }));
  await open(page, `/maintenance/packages/${round.id}`);
  await expect(page.getByText(ENDED.why).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Raise the/ })).toBeDisabled();
  await shot(page, "ended-package");
  await expectHealthy(page, problems);
});

test("the Explorer's Measurements: a counter's row menu opens Meter replaced", async ({ page, request, problems }) => {
  const tag = `m${Date.now()}`;
  const p = await pump(request, tag);
  await page.setViewportSize({ width: 1280, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pos.id}&tab=measurements`);
  await page.getByRole("button", { name: "Actions for Hours run" }).first().click();
  await page.getByRole("menuitem", { name: "Meter replaced…" }).click();
  await expect(page.getByRole("dialog", { name: "Meter replaced: Hours run" })).toBeVisible();
  await expectHealthy(page, problems);
});
