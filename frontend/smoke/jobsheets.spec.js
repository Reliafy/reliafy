// Jobs on paper: one job's sheet, several with a page in front, and where they're printed from (the job's menu,
// the ticked rows on Orders, a week on the calendar, My work). What prints is read back out of the PDF the
// browser makes at A4, so a line lost at a page break fails here.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";
import { healthy, sideways, team } from "./team.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
// A picture once nothing is moving: at a phone's width the menu slides away first.
async function shot(page, name, more = {}) {
  if (!SHOTS) return;
  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running").length)).toBe(0);
  await page.screenshot({ path: `${SHOTS}/${name}.png`, ...more });
}
const paper = (page, name) => page.pdf({ format: "A4", preferCSSPageSize: true, ...(SHOTS ? { path: `${SHOTS}/${name}.pdf` } : {}) });

// A plant with a pump and a motor, a store with a shelf, and a job with something of everything on its sheet.
async function plant(request) {
  const tag = `u${(Date.now() % 46656).toString(36)}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const send = (method) => async (path, data) => {
    const res = await request[method](`${M}${path}`, { data });
    expect(res.ok(), `${path}: ${await res.text()}`).toBeTruthy();
  };
  const [put, patch] = [send("put"), send("patch")];
  const site = await post("/locations", { name: `Pump house ${tag}` });
  const store = await post("/locations", { name: `Main store ${tag}` });
  const top = await post("/positions", { name: `Water plant ${tag}`, location_id: site.id });
  const pump = await post("/positions", { name: `Feed pump ${tag}`, tag: "P-101", parent_id: top.id });
  await post(`/positions/${pump.id}/fit`, { new_item: { name: "KSB Etanorm 65", serial: `SN-${tag}` }, on: "2025-06-02" });
  const motor = await post("/positions", { name: `Motor ${tag}`, tag: "M-101", parent_id: top.id });
  const seal = await post("/parts", { part_number: `S-100-${tag}`, name: "Mechanical seal, 40 mm" });
  await post(`/parts/${seal.id}/stock`, { location_id: store.id, delta: 4, reason: "bought" });
  await put(`/parts/${seal.id}/stock-levels`, { location_id: store.id, shelf: "Rack 4, bin 12" });
  return { tag, post, put, patch, pump, motor, store, seal, top };
}

const STEPS = ["Drain the casing and tag the drain open", "Pull the coupling guard", "Check the shaft sleeve for scoring",
  "Clean the seal chamber face", "Fit the new seal dry, spring to the impeller side", "Fill and vent the casing",
  "Run for ten minutes and look for a leak", "Refit the coupling guard"];

async function fullJob(request) {
  const w = await plant(request);
  const task = await w.post(`/positions/${w.pump.id}/tasks`, {
    name: "Replace the mechanical seal", interval: 6, unit: "months", source: "statutory", reference: "AS 4024.1 cl. 5", trade: "Fitter",
    instructions: "Isolate and drain first. The seal kit is matched: use both faces from one box.\nTake the old seal to the office with its number on it.",
    checklist: [...STEPS, { text: "Leak at the gland after ten minutes", kind: "pass_fail" }, { text: "Vibration, drive end", kind: "number", unit: "mm/s", highest: 4.5 },
      { text: "Seal face condition", kind: "choice", choices: ["Clean", "Scored", "Broken"] }],
  });
  const id = task.id || task.tasks[0].id;
  await w.patch(`/tasks/${id}`, { resources: {
    labour: [{ trade: "Fitter", people: 2, hours: 3 }], tools: [{ name: "Seal puller" }, { name: "Torque wrench, 20 to 100 Nm" }],
    spares: [{ part_id: w.seal.id, qty: 1 }, { name: "O-ring, 40 mm", qty: 2 }], consumables: [{ name: "Lint-free cloth", qty: 1 }],
    access: { permits: ["Isolation permit", "Confined space entry"], isolation: "Lock out MCC 4, cubicle 12. Prove dead at the terminal box.", access_equipment: "Two-step platform" },
  } });
  const wait = await w.post("/work-orders", { position_id: w.motor.id, title: `Isolate the motor ${w.tag}`, due: day(1) });
  const job = await w.post("/work-orders", { position_id: w.pump.id, title: `Replace the seal ${w.tag}`, task_id: id, due: day(2),
                                             notes: "The crane is booked for the morning only.", type: "preventive" });
  await w.post("/work-orders/assign", { work_order_ids: [job.id], people: [{ name: "Ben Okafor" }, { name: "Acme Pumps" }] });
  await w.put(`/work-orders/${job.id}/store`, { store_id: w.store.id });
  await w.post(`/work-orders/${job.id}/links`, { other_id: wait.id, how: "waits_for" });
  return { ...w, job, wait };
}

test("one job's sheet: what's on it, on screen and on paper", async ({ page, request, problems }) => {
  const { tag, job, wait } = await fullJob(request);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/work-orders/${job.id}`);
  await page.getByRole("button", { name: "More actions" }).click();
  await page.getByRole("button", { name: "Print…" }).click();
  await expect(page).toHaveURL(new RegExp(`/work-orders/${job.id}/print$`));
  const sheet = page.getByRole("article");
  await expect(sheet.getByRole("heading", { level: 2 })).toHaveText(`#${job.number} Replace the seal ${tag}`);
  await expect(sheet.getByRole("img", { name: "A code that opens this work order" })).toBeVisible();
  for (const text of [`Water plant ${tag} › Feed pump ${tag} (P-101)`, `KSB Etanorm 65, serial SN-${tag}`, "Ben Okafor, Acme Pumps",
    "Confined space entry", "Lock out MCC 4, cubicle 12", "AS 4024.1 cl. 5", `#${wait.number} Isolate the motor ${tag}, which isn't done yet`,
    "The crane is booked", "Take the old seal to the office", ...STEPS, "at most 4.5 mm/s", "Scored", "Seal puller", "Two-step platform",
    `Main store ${tag}, Rack 4, bin 12`, "O-ring, 40 mm", "Signed"]) {
    await expect(sheet).toContainText(text);
  }
  await expectHealthy(page, problems, { label: "a job's sheet" });
  await shot(page, "sheet-1280", { fullPage: true });
  const pdf = (await paper(page, "sheet")).toString("latin1");
  expect(pdf.match(/\/Type\s*\/Page\b/g).length).toBeLessThanOrEqual(2);
  await page.setViewportSize({ width: 400, height: 860 });
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "sheet-400", { fullPage: true });
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(new RegExp(`/work-orders/${job.id}$`));
});

test("a long package's visit runs over pages and loses nothing", async ({ page, request, problems }) => {
  const { post, patch, pump, motor, tag, top } = await plant(request);
  const ids = [];
  for (const [i, at] of [pump, motor, pump, motor, pump, motor].entries()) {
    const made = await post(`/positions/${at.id}/tasks`, {
      name: `Inspection ${i + 1} of six`, interval: 3, unit: "months", trade: "Fitter",
      instructions: `Work through inspection ${i + 1} from the drive end. Compare what you find with the last visit and write down anything that has changed since.`,
      checklist: [...STEPS.map((x) => `${x} (${i + 1})`), { text: `Bearing temperature (${i + 1})`, kind: "number", unit: "°C", highest: 80 }],
    });
    const id = made.id || made.tasks.at(-1).id;
    ids.push(id);
    await patch(`/tasks/${id}`, { resources: { labour: [{ trade: "Fitter", people: 1, hours: 0.5 }], access: { permits: [`Permit ${i + 1}`], isolation: `Isolate at point ${i + 1}` } } });
  }
  const pkg = await post("/packages", { name: `Quarterly round ${tag}`, position_id: top.id, every: 3, unit: "months", anchor: day(5), tasks: ids });
  const visit = await post(`/packages/${pkg.id}/raise`, {});
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/work-orders/${visit.work_order.id}/print`);
  const sheet = page.getByRole("article");
  await expect(sheet.getByRole("heading", { level: 4 })).toHaveCount(2); // one for each place
  for (let i = 1; i <= 6; i += 1) {
    await expect(sheet).toContainText(`Inspection ${i} of six`);
    await expect(sheet).toContainText(`Isolate at point ${i}`);
    for (const x of STEPS) await expect(sheet).toContainText(`${x} (${i})`);
  }
  await expectHealthy(page, problems, { label: "a package's sheet" });
  await shot(page, "sheet-package-1280", { fullPage: true });
  await paper(page, "sheet-package");
});

test("several: the ticked rows, a week on the calendar and My work, with a page in front", async ({ page, request, problems }) => {
  const { tag, post, pump, motor } = await plant(request);
  const raise = (title, due, at = pump) => post("/work-orders", { position_id: at.id, title: `${title} ${tag}`, due });
  // The late one was due the week before, whatever day it is today.
  const jobs = [await raise("Clean the strainer", day(3)), await raise("Grease the bearings", day(3), motor), await raise("Paint the guard", day(-8))];
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/work-orders?q=${tag}`);
  await expect(page.getByText(/^3 of \d+ open$/)).toBeVisible();
  for (const w of jobs) await page.getByRole("checkbox", { name: `Tick #${w.number} ${w.title}` }).check();
  await page.getByRole("group", { name: "With the ticked rows" }).getByRole("button", { name: "Print…" }).click();
  await expect(page.getByRole("article")).toHaveCount(4);
  const front = page.getByRole("article", { name: "3 jobs" });
  await expect(front.getByRole("heading", { level: 3 })).toHaveText(["Late", /^\w{3} \d+ \w{3} \d{4}$/]);
  // The sheets come in the order the page in front lists them: the late one first.
  await expect(page.getByRole("article").nth(1).getByRole("heading", { level: 2 })).toHaveText(`#${jobs[2].number} Paint the guard ${tag}`);
  await expectHealthy(page, problems, { label: "several sheets" });
  await shot(page, "several-1280", { fullPage: true });
  await paper(page, "several");
  await page.setViewportSize({ width: 400, height: 860 });
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "several-400", { fullPage: true });
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(new RegExp(`q=${tag}`));

  // A week from the calendar, narrowed to the asset: its open jobs, and the late ones unless they're left out.
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/calendar?view=week&on=${pump.id}`);
  await page.getByRole("button", { name: "Print…" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Work for Mon /);
  await expect(page.getByRole("article").filter({ hasText: "Paint the guard" }).first()).toBeVisible();
  await page.getByRole("checkbox", { name: "With the open jobs whose day has gone" }).click();
  await expect(page.getByRole("article").filter({ hasText: "Paint the guard" })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "a week's sheets" });
});

test("a job is copied, linked with others, and starting one that waits says so first", async ({ page, request, problems }) => {
  const { tag, job, wait } = await fullJob(request);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/work-orders/${job.id}`);
  const menu = async (name) => {
    await page.getByRole("button", { name: "More actions" }).click();
    await page.getByRole("button", { name, exact: true }).click();
  };
  const related = page.getByRole("region", { name: "Related jobs" });
  await expect(related).toContainText(`Waits for: #${wait.number} Isolate the motor ${tag}`);
  await shot(page, "job-1280", { fullPage: true });

  // It warns, and never stops anybody.
  const status = page.getByRole("combobox", { name: "Status" });
  await choose(status, "in_progress");
  const asks = page.getByRole("alertdialog", { name: `Start #${job.number} now?` });
  await expect(asks).toContainText(`#${wait.number} Isolate the motor`);
  await shot(page, "start-warning-1280");
  await asks.getByRole("button", { name: "Not yet" }).click();
  await expect(status).toHaveText(/Open/);
  await choose(status, "in_progress");
  await asks.getByRole("button", { name: "Start it anyway" }).click();
  await expect(status).toHaveText(/In progress/);

  // Another link, made from here, and taken off.
  const third = await postOk(request, `${M}/work-orders`, { position_id: job.position_id || job.subject.id, title: `Coupling worn ${tag}` });
  await menu("Link another job…");
  const link = page.getByRole("dialog", { name: `Link #${job.number} with another job` });
  await choose(link.getByRole("combobox", { name: "How" }), "same_cause");
  await choose(link.getByRole("combobox", { name: "The other job" }), third.id);
  await shot(page, "link-1280");
  await link.getByRole("button", { name: "Link them" }).click();
  await expect(related).toContainText(`Same cause as: #${third.number}`);
  await related.getByRole("button", { name: `Unlink #${third.number}` }).click();
  await expect(related).not.toContainText("Same cause as");

  await menu("Copy…");
  const copy = page.getByRole("dialog", { name: `Copy #${job.number}` });
  await expect(copy).toContainText("doesn't count as a visit of the plan");
  await copy.getByLabel("What needs doing").fill(`Replace the other seal ${tag}`);
  await shot(page, "copy-1280");
  await copy.getByRole("button", { name: "Open the copy" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`Replace the other seal ${tag}`);
  await expect(related).toContainText(`Copied from: #${job.number}`);
  await expect(page.getByText("Confined space entry").first()).toBeVisible();
  await expect(page.getByText(STEPS[0])).toBeVisible();
  await page.setViewportSize({ width: 400, height: 860 });
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "job-copy-400", { fullPage: true });
  await expectHealthy(page, problems, { label: "a copied job" });
});

test("Orders keeps its filters in the address, and a view brings them back", async ({ page, request, problems }) => {
  const { tag, post, pump } = await plant(request);
  await post("/work-orders", { position_id: pump.id, title: `Seal kit ${tag}`, priority: "urgent" });
  await post("/work-orders", { position_id: pump.id, title: `Paint ${tag}` });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/maintenance/work-orders");
  await expect(page.getByRole("button", { name: "Save this view…" })).toHaveCount(0);
  await page.getByPlaceholder("Search open orders…").fill(tag);
  await expect(page).toHaveURL(new RegExp(`q=${tag}`));
  await choose(page.getByRole("combobox", { name: "Priority" }), "urgent");
  await choose(page.getByRole("combobox", { name: "Kind" }), "hand");
  await expect(page.getByText(/^1 of \d+ open$/)).toBeVisible();
  await page.getByRole("button", { name: "Save this view…" }).click();
  const form = page.getByRole("dialog", { name: "Save this view" });
  await form.getByLabel("Name").fill(`Urgent ${tag}`);
  await form.getByRole("button", { name: "Save view" }).click();
  await expect(page.getByText(`Saved the view “Urgent ${tag}”.`)).toBeVisible();
  const views = page.getByRole("combobox", { name: "Saved views" });
  await expect(views).toHaveText(new RegExp(`Urgent ${tag}`));
  await shot(page, "views-1280");

  // Another tab starts afresh; the view brings back its tab and every filter, in the box too.
  await page.getByRole("tab", { name: "Closed" }).click();
  await expect(page.getByPlaceholder("Search closed orders…")).toHaveValue("");
  await choose(views, { label: `Urgent ${tag}` });
  await expect(page.getByPlaceholder("Search open orders…")).toHaveValue(tag);
  await expect(page.getByText(/^1 of \d+ open$/)).toBeVisible();
  await page.reload();
  await expect(page.getByPlaceholder("Search open orders…")).toHaveValue(tag);
  await expect(views).toHaveText(new RegExp(`Urgent ${tag}`));
  await page.setViewportSize({ width: 400, height: 860 });
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "views-400");
  await page.getByRole("button", { name: `Actions for the view Urgent ${tag}` }).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete view" }).click();
  await expect(page.getByRole("button", { name: `Actions for the view Urgent ${tag}` })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "Orders with a saved view" });
});

test("in a team: a view for everyone, and My work's jobs on paper", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  const { me } = await t.send("get", "/approvals/settings");
  const job = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Check the gland", due: day(0) });
  const first = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Isolate the pump", due: day(0) });
  await t.send("post", "/work-orders/assign", { work_order_ids: [job.id], people: [{ uid: me }] });
  await t.send("post", `/work-orders/${job.id}/links`, { other_id: first.id, how: "waits_for" });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, "/maintenance/my-work");
  await expect(page.getByText(`Waits for #${first.number}`)).toBeVisible();
  await page.getByRole("button", { name: `Start: #${job.number} Check the gland` }).click();
  await page.getByRole("alertdialog", { name: `Start #${job.number} now?` }).getByRole("button", { name: "Start it anyway" }).click();
  await expect(page.getByText("In progress")).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "mywork-400", { fullPage: true });
  await page.getByRole("button", { name: "Print this week's" }).click();
  await expect(page.getByRole("article")).toHaveCount(2);

  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "/maintenance/work-orders?q=gland");
  await page.getByRole("button", { name: "Save this view…" }).click();
  const form = page.getByRole("dialog", { name: "Save this view" });
  await form.getByLabel("Name").fill("Glands");
  await form.getByText("Everyone in the workspace has it").click();
  await shot(page, "save-view-1280");
  await form.getByRole("button", { name: "Save view" }).click();
  await expect(page.getByRole("combobox", { name: "Saved views" })).toHaveText(/Glands/);
  expect((await t.send("get", "/work-orders/views")).views[0].everyone).toBe(true);
  await healthy(page, problems, "Orders in a team");
  await t.gone();
});
