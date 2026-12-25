// Report a problem, and what becomes of it: from a scanned label on a phone, with a photo; a job raised from it with
// its words, priority and photo; a second report added to that job; one declined, and why, in My work. Then somebody
// who may only view: they report, and nothing else on the page is offered. At 400 px nothing scrolls sideways.
//
// With SMOKE_SHOTS_DIR set, it saves screenshots.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";
import { asks, day, healthy, sendIt, sideways, team } from "./team.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const M = "/api/maintenance";
const PHONE = { width: 400, height: 860 }, DESK = { width: 1280, height: 900 };
// A one pixel image, for a photo.
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC", "base64");
// The access answer for a team's member without Pro (backend/maintenance/access.py). What the server then refuses is in
// backend/tests/test_work_requests_access.py.
const VIEWER = {
  allowed: true, tree: true, graph: false, edit: false, edit_tree: false, keep_reports: false, report: true, code: "member_pro_required",
  why: "Editing in a team needs your own Pro subscription.", pro: false, work_orders: true,
};
const form = (page) => page.getByRole("dialog", { name: "Report a problem" });
const report = (page) => page.getByRole("button", { name: "Report a problem", exact: true });
const words = (page) => form(page).getByRole("textbox", { name: "What's wrong?" });

test("scanned on a phone, reported with a photo, raised as a job, and seen in My work", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  await page.setViewportSize(PHONE);
  await open(page, `/a/${t.position.id}`);
  await expect(page).toHaveURL(new RegExp(`/asset-register/positions/${t.position.id}$`));
  await report(page).click();
  await expect(form(page).getByRole("button", { name: "Send", exact: true })).toBeDisabled(); // one thing is needed
  await words(page).fill("Seal leaking\nAbout a cup a day");
  await form(page).getByRole("radio", { name: "High" }).click();
  await form(page).locator("input[type=file]").setInputFiles({ name: "seal.png", mimeType: "image/png", buffer: PNG });
  await expect(form(page).getByRole("button", { name: "Take photo 1 off" })).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Request #1 sent with 1 photo. Nobody is messaged")).toBeVisible();
  // It's on the page for the next person who scans the label.
  const reported = page.getByRole("region", { name: /Reported, not answered yet/ });
  await expect(reported.getByRole("link", { name: /Seal leaking/ })).toContainText("High");

  // The planner sees it's new, and raises the job.
  await page.setViewportSize(DESK);
  await open(page, "/maintenance/inbox");
  await expect(page.getByRole("navigation").getByRole("link", { name: /^Requests/ })).toContainText("1");
  await page.getByRole("link", { name: "#1 Seal leaking" }).click();
  await expect(page.getByText("About a cup a day")).toBeVisible();
  await expect(page.getByRole("main").getByText("High", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Raise a job…" }).click();
  const raise = page.getByRole("dialog", { name: "Raise a job from request #1" });
  await expect(raise.getByRole("textbox", { name: "What needs doing" })).toHaveValue("Seal leaking");
  await raise.getByRole("textbox", { name: "What needs doing" }).fill("Replace the seal");
  await raise.getByRole("button", { name: "Raise the job" }).click();
  await page.getByRole("button", { name: "Open the job" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Replace the seal/ })).toBeVisible();
  await expect(page.getByText(/^Reported by .+: request #1\.$/)).toBeVisible();
  await expect(page.getByText("About a cup a day")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Open photo 1 of 1/ })).toBeVisible();
  const job = (await t.send("get", "/requests")).requests[0].answer.work_order;
  await t.send("post", "/work-orders/planned", { work_order_ids: [job.id], planned_for: day(4) });

  // Whoever reported it: where its job has got to.
  await page.setViewportSize(PHONE);
  await open(page, "/maintenance/my-work");
  const mine = page.getByRole("region", { name: /What you reported/ });
  await expect(mine.getByRole("link")).toContainText(`job #${job.number}, planned for`);
  await expect(mine.getByText("Taken up")).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await healthy(page, problems, "My work with a report");
  await t.gone();
});

test("a report on a part, or on the place, shows where its asset is scanned, and an urgent one says to tell somebody", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  const hall = await t.send("post", "/locations", { name: "Filling hall" });
  const conveyor = await t.send("post", "/positions", { name: "Outfeed conveyor", location_id: hall.id });
  const gearbox = await t.send("post", "/positions", { name: "Gearbox", parent_id: conveyor.id });
  await t.send("post", "/requests", { key: "smoke-hall-report", words: "Oil on the floor", on_id: hall.id });
  await page.setViewportSize(PHONE);
  await open(page, `/a/${gearbox.id}`);
  await report(page).click();
  await words(page).fill("Grinding noise");
  await form(page).getByRole("radio", { name: "Urgent" }).click();
  await expect(form(page).getByText("Nobody is messaged, so tell somebody directly as well.")).toBeVisible();
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(/^Request #2 sent\. Nobody is messaged, so tell somebody directly/)).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/report-sent-400.png` });

  // The label on the conveyor: what's been said about the gearbox and the hall, on its page and in the form.
  await open(page, `/a/${conveyor.id}`);
  const reported = page.getByRole("region", { name: /Reported, not answered yet/ });
  await expect(reported.getByRole("link", { name: /Grinding noise/ })).toContainText("on Gearbox");
  await expect(reported.getByRole("link", { name: /Oil on the floor/ })).toContainText("on Filling hall, which it's in");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/reported-phone-400.png` });
  await report(page).click();
  await expect(form(page).getByText("Already open on or around Outfeed conveyor.")).toBeVisible();
  await expect(form(page).getByRole("link", { name: "Grinding noise" })).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/report-form-400.png` });
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await form(page).getByRole("button", { name: "Cancel" }).click();

  // Home tells whoever answers them.
  await open(page, "/");
  await expect(page.getByRole("link", { name: /2 new requests/ })).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/home-requests-400.png` });
  await healthy(page, problems, "Home with new requests");
  await t.gone();
});

test("closing a job: something on another asset is reported without losing what's typed", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  const job = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Replace the seal", due: day(3) });
  await page.setViewportSize(DESK);
  await open(page, `/maintenance/work-orders/${job.id}`);
  const notes = page.getByRole("textbox", { name: /^Closing notes/ });
  await notes.fill("Done, no leaks");
  await page.getByText("Found something on another asset?").scrollIntoViewIfNeeded();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/close-job-1280.png` });
  await page.getByText("Found something on another asset?").getByRole("button", { name: "Report a problem" }).click();
  await words(page).fill("Chain worn");
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Request #1 sent.")).toBeVisible();
  await expect(notes).toHaveValue("Done, no leaks");
  await healthy(page, problems, "a job being closed");
  await t.gone();
});

test("reported twice: the second is added to the job, a third is declined and opened again", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  const job = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Replace the seal", due: day(3) });
  await page.setViewportSize(DESK);
  await open(page, `/asset-register/positions/${t.position.id}`);
  await report(page).click();
  // What's open already is said while it's written, and never in the way.
  await expect(form(page).getByRole("link", { name: `#${job.number} Replace the seal` })).toBeVisible();
  await words(page).fill("Seal still leaking");
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Request #1 sent.")).toBeVisible();

  await open(page, "/maintenance/inbox");
  await page.getByRole("link", { name: "#1 Seal still leaking" }).click();
  await page.getByRole("button", { name: `Add to job #${job.number}` }).click();
  await expect(page.getByText(`Request #1 added to job #${job.number}.`)).toBeVisible();
  await expect(page.getByRole("link", { name: `Job #${job.number} Replace the seal` })).toBeVisible();

  // From nowhere in particular, then declined from the list.
  await open(page, "/maintenance/my-work");
  await report(page).click();
  await words(page).fill("Drips when it lifts");
  await expect(form(page).getByRole("combobox", { name: /On which asset or place/ })).toBeVisible();
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Request #2 sent.")).toBeVisible();
  await expect(page.getByRole("region", { name: /What you reported/ }).getByText("Waiting")).toBeVisible();
  await open(page, "/maintenance/inbox");
  const row = page.getByRole("row", { name: /#2 Drips when it lifts/ });
  await row.getByRole("button", { name: /^Actions for/ }).click();
  await page.getByRole("menuitem", { name: "Decline…" }).click();
  const no = page.getByRole("dialog", { name: "Decline request #2" });
  await expect(no.getByRole("button", { name: "Decline", exact: true })).toBeDisabled();
  await no.getByRole("textbox", { name: "Why?" }).fill("It's meant to.");
  await no.getByRole("button", { name: "Decline", exact: true }).click();
  await expect(page.getByText("Request #2 declined.")).toBeVisible();
  await expect(row).toContainText("It's meant to.");
  await choose(page.getByRole("combobox", { name: "Status" }), "declined");
  await expect(page.getByRole("row", { name: /#1/ })).toHaveCount(0);
  await page.getByRole("link", { name: "#2 Drips when it lifts" }).click();
  await page.getByRole("button", { name: "Open again" }).click();
  await expect(page.getByRole("button", { name: "Raise a job…" })).toBeEnabled();
  await healthy(page, problems, "a request opened again");
  await t.gone();
});

test("near its last day a request says when its words go, and keeping it is one press", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  const made = await t.send("post", "/requests", { words: "Seal weeping", on_id: t.position.id, key: `soon-${Date.now()}` });
  const last = day(9);
  // The server says so from 14 days before (test_work_requests.py); here its answers are as they'd be then.
  let kept = false;
  await page.route(/\/api\/maintenance\/requests(\?|$)/, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    if (!body.requests || kept) return route.fulfill({ response: res });
    body.requests = body.requests.map((r) => ({ ...r, deletes_soon_on: last }));
    return route.fulfill({ response: res, json: { ...body, deletes_soon: { count: 1, first_on: last } } });
  });
  await page.route(new RegExp(`/api/maintenance/requests/${made.id}$`), async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    kept = kept || body.keep;
    return route.fulfill({ response: res, json: kept ? body : { ...body, deletes_soon_on: last } });
  });
  for (const size of [DESK, PHONE]) {
    await page.setViewportSize(size);
    await open(page, "/maintenance/inbox");
    await expect(page.getByText(/^1 request nobody has answered loses its words and photos on .+\. Open it to answer it or keep it\.$/)).toBeVisible();
    await expect(page.getByRole("row", { name: /Seal weeping/ })).toContainText(/Words deleted on \d/);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
  }
  await choose(page.getByRole("combobox", { name: "Status" }), "declined");
  await expect(page.getByText(/loses its words/)).toHaveCount(0);

  await open(page, `/maintenance/inbox/${made.id}`);
  const notice = page.getByText(/^Nobody has answered this yet\. Its words and photos are deleted on .+ unless they go on a job or you keep them\.$/);
  await expect(notice).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Keep it", exact: true }).click();
  await expect(page.getByText("Kept until you say otherwise.")).toBeVisible();
  await expect(notice).toHaveCount(0);
  await healthy(page, problems, "a request that's kept");
  await t.gone();
});

test("a rule on new jobs holds one raised from a request", async ({ page, request, problems }) => {
  const t = await team(page, request, ["raise_job"]);
  const made = await t.send("post", "/requests", { key: `smoke-${Date.now()}`, words: "Seal leaking", on_id: t.position.id });
  await page.setViewportSize(DESK);
  await open(page, `/maintenance/inbox/${made.id}`);
  await page.getByRole("button", { name: "Raise a job…" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Raise the job" }).click();
  await expect(asks(page)).toBeVisible();
  await sendIt(page);
  await expect(page.getByText("New", { exact: true })).toBeVisible();
  await t.approve();
  await open(page, `/maintenance/inbox/${made.id}`);
  await expect(page.getByRole("link", { name: /^Job #1 Seal leaking/ })).toBeVisible();
  await healthy(page, problems, "a request whose job was approved");
  await t.gone();
});

for (const [width, size] of [[1280, DESK], [400, PHONE]]) {
  test(`while a request's job waits for approval no second one is raised, and any other answer says so, at ${width} px`, async ({ page, request, problems }) => {
    const shot = async (name) => {
      expect(await sideways(page), `${name} scrolls sideways`).toBeLessThanOrEqual(0);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/requestheld-${name}-${width}.png`, fullPage: true });
    };
    const t = await team(page, request, ["raise_job"]);
    const job = await t.send("post", "/work-orders", { position_id: t.position.id, title: "Replace the seal", due: day(3) });
    const made = await t.send("post", "/requests", { key: `smoke-${width}-${Date.now()}`, words: "Seal leaking", on_id: t.position.id });
    await page.setViewportSize(size);
    await open(page, `/maintenance/inbox/${made.id}`);
    await page.getByRole("button", { name: "Raise a job…" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Raise the job" }).click();
    await sendIt(page);

    // Raising another is greyed, and says why.
    await expect(page.getByRole("button", { name: "Raise a job…" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Raise a job…" })).toHaveAccessibleDescription("Its job is waiting for approval");
    // The other answers say what's waiting first. So does the short way onto a job that's open.
    const waiting = "A job for this is waiting for approval already";
    await page.getByRole("button", { name: "More actions" }).click();
    await page.getByRole("button", { name: "Mark it done…" }).click();
    const mark = page.getByRole("alertdialog", { name: `Mark request #${made.number} done?` });
    await expect(mark).toContainText(`${waiting}. Mark this done and that approval is withdrawn, so its job isn't raised.`);
    await shot("done");
    await mark.getByRole("button", { name: "Cancel" }).click();
    const no = page.getByRole("dialog", { name: `Decline request #${made.number}` });
    await page.getByRole("button", { name: "Decline…" }).click();
    await expect(no).toContainText(waiting);
    await expect(no.getByRole("link", { name: /^Waiting for .+, sent .+ by .+/ })).toBeVisible();
    await expect(no).toContainText("Decline this and that approval is withdrawn, so its job isn't raised.");
    await shot("decline");
    await no.getByRole("button", { name: "Cancel" }).click();
    const add = page.getByRole("dialog", { name: `Add request #${made.number} to an open job` });
    await page.getByRole("button", { name: "Add to an open job…" }).click();
    await expect(add).toContainText(waiting);
    await expect(add.getByRole("button", { name: "Add to the job" })).toBeDisabled();
    await add.getByRole("button", { name: "Cancel" }).click();
    await page.getByRole("button", { name: `Add to job #${job.number}` }).click();
    await expect(add).toContainText(waiting);
    await expect(add.getByRole("combobox", { name: "Which job?" })).toContainText("Replace the seal");
    await shot("add");
    await add.getByRole("button", { name: "Cancel" }).click();

    // The list says it, and so does its row's menu.
    await open(page, "/maintenance/inbox");
    const row = page.getByRole("row", { name: /Seal leaking/ });
    await expect(row).toContainText("job waiting for approval");
    await row.getByRole("button", { name: /^Actions for/ }).click();
    await expect(page.getByRole("menuitem", { name: /^Raise a job…/ })).toBeDisabled();
    await shot("list");
    await page.getByRole("menuitem", { name: "Add to an open job…" }).click();
    await expect(add).toContainText(waiting);
    await choose(add.getByRole("combobox", { name: "Which job?" }), job.id);
    await add.getByRole("button", { name: "Add to the job" }).click();
    await expect(page.getByText(`Request #${made.number} added to job #${job.number}.`)).toBeVisible();

    // Its approval has closed by itself, and whoever sent it reads why: on the request, and in the list of approvals.
    const why = new RegExp(`^Approval withdrawn: request #${made.number} was added to job #${job.number} by .+`);
    await open(page, `/maintenance/inbox/${made.id}`);
    await expect(page.getByRole("link", { name: why })).toBeVisible();
    await shot("closed");
    await open(page, "/maintenance/approvals");
    await expect(page.getByText("Nothing waits for you.")).toBeVisible();
    await expect(page.getByRole("row", { name: /Seal leaking/ })).toContainText(/Withdrawn: request #\d+ was added to job #\d+ by /);
    await shot("approvals");
    await page.getByRole("link", { name: "Seal leaking" }).click();
    await expect(page.getByText(/^Request #\d+ was added to job #\d+ by .+, so what it asked for can't be done any more\.$/)).toBeVisible();
    await shot("approval");
    expect((await t.send("get", "/work-orders")).work_orders.map((w) => w.id)).toEqual([job.id]);
    await healthy(page, problems, "requests, one with a job waiting");
    await t.gone();
  });
}

test("a job raised among a draft's changes waits too, and declining the request gives the draft back", async ({ page, request, problems }) => {
  const t = await team(page, request, ["raise_job"]);
  const made = await t.send("post", "/requests", { key: `smoke-${Date.now()}`, words: "Seal leaking", on_id: t.position.id });
  const draft = await t.send("post", "/plan-drafts", { title: "Transfer pump changes", changes: [
    { do: "requests.raise_job", args: { request_id: made.id } },
    { do: "tasks.update", args: { task_id: t.task.id, interval: 60 } }] });
  const issued = await request.post(`${M}/plan-drafts/${draft.id}/issue`, { headers: { ...t.headers, "X-Approval": "send" }, data: {} });
  expect(issued.status(), await issued.text()).toBe(202);
  for (const [width, size] of [[1280, DESK], [400, PHONE]]) {
    await page.setViewportSize(size);
    await open(page, `/maintenance/inbox/${made.id}`);
    await expect(page.getByRole("button", { name: "Raise a job…" })).toBeDisabled();
    await page.getByRole("button", { name: "Decline…" }).click();
    await expect(page.getByRole("dialog")).toContainText(/that approval is withdrawn, so its job isn't raised\. The rest of its draft goes back to .+\./);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/requestheld-indraft-${width}.png`, fullPage: true });
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  }
  await t.send("post", `/requests/${made.id}/decline`, { reason: "It's by design" });
  for (const [width, size] of [[1280, DESK], [400, PHONE]]) {
    await page.setViewportSize(size);
    await open(page, `/maintenance/plans/drafts/${draft.id}`);
    await expect(page.getByRole("link", { name: new RegExp(`^Approval withdrawn: request #${made.number} was declined by .+`) })).toBeVisible();
    await expect(page.getByText("Change it and issue it again, or withdraw it.")).toBeVisible();
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/requestheld-draftback-${width}.png`, fullPage: true });
  }
  await healthy(page, problems, "a draft whose approval closed by itself");
  await t.gone();
});

test("somebody who may only view reports a problem, and is offered nothing else", async ({ page, request, problems }) => {
  const pump = await postOk(request, `${M}/positions`, { name: `Pump v${Date.now()}` });
  await page.route("**/api/me/bootstrap", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.parts.maintenance_access = VIEWER;
    await route.fulfill({ response: res, json: body });
  });
  await page.route(`**${M}/access`, (route) => route.fulfill({ json: VIEWER }));
  await page.setViewportSize(PHONE);
  await open(page, `/asset-register/positions/${pump.id}`);
  await expect(page.getByText("You can still report a problem.")).toBeVisible();
  await expect(page.getByRole("button", { name: "New work order" })).toBeDisabled();
  await report(page).click();
  await words(page).fill("Seal leaking");
  await form(page).getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(/^Request #\d+ sent\.$/)).toBeVisible();
  const id = (await (await request.get(`${M}/requests?on_id=${pump.id}`)).json()).requests[0].id;
  await open(page, `/maintenance/inbox/${id}`);
  for (const name of ["Raise a job…", "Decline…", "Add to an open job…"]) await expect(page.getByRole("button", { name })).toBeDisabled();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems, { label: "a request, view only" });
});
