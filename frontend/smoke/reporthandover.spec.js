// A failure report passed between people: given to someone (it leads their Home page), a dated note, the
// analysis behind it attached and opened, what will show the fix worked, an action done on an earlier day
// (repeat failures are counted from that day), who did what before the sign-off, and the whole report on
// one page to print. A failure in the history that nobody reported is on the list, with its own way to
// report it. At 400 px nothing scrolls sideways.
// Each test makes its own small plant through the API.
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (for the pull request).
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name, options = {}) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, ...options });
};
const daysAgo = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);

async function plant(request, tag) {
  const post = (path, data) => postOk(request, path, data);
  const site = await post(`${M}/locations`, { name: `Handover site ${tag}` });
  const pump = await post(`${M}/positions`, { name: `Handover pump ${tag}`, location_id: site.id });
  const seal = await post(`${M}/positions`, { name: "Mechanical seal", parent_id: pump.id });
  await post(`${M}/positions/${seal.id}/fit`, { new_item: { name: "Seal type 21", serial: `MS-${tag}` }, on: daysAgo(400) });
  return { pump, seal };
}
const report = (request, seal, body = {}) => postOk(request, `${M}/failure-reports`, {
  position_id: seal.id, title: "Seal leaking at the drive end", occurred_on: daysAgo(120), found_by: "Jo Mason", ...body,
});

const detail = (page) => page.locator(".fr-detail");
const said = (page) => page.locator(".fr-msg");
const fits = async (page, width) => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
const openReport = (page, seal, id) => open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${seal.id}&report=${id}`);
const WORKED = "Back on line 2 with both fixes in, then 3,500 running hours with no seal leak. At 20 hours a day that's 175 days, about six months; count the hours it really runs.";
const fold = (page, name) => detail(page).getByRole("button", { name, exact: true });

test("a failure report handed on: given to somebody, noted, with its analysis, and done on the day it was done", async ({ page, request, problems }) => {
  const tag = `h${Date.now()}`;
  const { pump, seal } = await plant(request, tag);
  const fr = await report(request, seal);
  await page.setViewportSize({ width: 1280, height: 900 });
  await openReport(page, seal, fr.id);
  // Which seal: the pump's name before it. Nobody has it yet.
  await expect(detail(page)).toContainText(`Handover pump ${tag} › Mechanical seal`);
  await expect(detail(page)).toContainText("With nobody yet");

  await detail(page).getByRole("button", { name: "Give to…" }).click();
  const give = page.getByRole("dialog", { name: /^Give FR-\d+ to someone/ });
  await expect(give.getByRole("button", { name: "Give it to them" })).toBeDisabled();
  await give.getByRole("textbox", { name: "Who has it next" }).fill("Dev User");
  await give.getByRole("textbox", { name: /What you're asking/ }).fill("Why does it keep losing its seal?");
  await shot(page, "handover-give");
  await give.getByRole("button", { name: "Give it to them" }).click();
  await expect(give).toHaveCount(0);
  await expect(detail(page).getByTestId("fr-asked")).toHaveText("Why does it keep losing its seal?");

  // A note: dated, under the writer's name.
  await fold(page, "Notes and questions").click();
  await detail(page).getByRole("button", { name: "Add a note" }).click();
  await detail(page).getByRole("textbox", { name: "Note" }).fill("Three seals in two years on this pump.");
  await detail(page).getByRole("button", { name: "Save note" }).click();
  await expect(said(page)).toHaveText("Note added.");
  await expect(detail(page).locator(".fr-notes")).toContainText(/Dev User · .*Three seals in two years on this pump\./);

  // The analysis: a sample model, found by name.
  await fold(page, "Investigation").click();
  await detail(page).getByRole("button", { name: "Attach an analysis…" }).click();
  const attach = page.getByRole("dialog", { name: "Attach an analysis" });
  const models = (await (await request.get("/api/models")).json()).models;
  const model = models.find((x) => x.is_sample) || models[0];
  await attach.getByRole("textbox", { name: /Find it by name/ }).fill(model.name);
  await attach.getByRole("radio").first().check();
  await shot(page, "handover-attach");
  await attach.getByRole("button", { name: "Attach", exact: true }).click();
  await expect(attach).toHaveCount(0);
  await expect(said(page)).toHaveText("Attached.");
  await expect(detail(page).locator(".fr-links").getByRole("link")).toHaveCount(1);

  // An action with a long address for its reference: it wraps, and Done is on the page.
  await fold(page, "Corrective actions").click();
  await detail(page).getByRole("textbox", { name: /What will be done/ }).fill("Fit the tungsten carbide seal and check alignment");
  await detail(page).getByRole("textbox", { name: /reference kept elsewhere/i }).fill(`https://files.example.com/jobs/${"x".repeat(120)}`);
  await detail(page).getByRole("button", { name: "Add action" }).click();
  await expect(said(page)).toHaveText("Action added. Now corrective action.");
  const actions = detail(page).locator(".fr-actions");
  const box = await actions.boundingBox();
  const pane = await detail(page).boundingBox();
  expect(box.x + box.width).toBeLessThanOrEqual(pane.x + pane.width + 1);
  // Done 90 days ago, recorded today: repeats are counted from then.
  await actions.getByRole("button", { name: "Done…" }).click();
  const done = page.getByRole("dialog", { name: "Mark this action done" });
  await done.getByLabel("Done on").fill(daysAgo(90));
  await done.getByRole("button", { name: "Mark done" }).click();
  await expect(done).toHaveCount(0);
  await fold(page, "Verification").click();
  await expect(detail(page).locator(".fr-repeat")).toContainText("90 days so far.");
  await detail(page).getByRole("button", { name: "Say what will show it worked…" }).click();
  const plan = page.getByRole("dialog", { name: "What will show it worked" });
  await plan.getByRole("textbox", { name: /How long/ }).fill(WORKED);
  await plan.getByRole("button", { name: "Save" }).click();
  await expect(plan).toHaveCount(0);
  // All of it, wrapped beside its button and not off the card's edge.
  const worked = detail(page).getByText(WORKED);
  const words = await worked.boundingBox();
  expect(words.x + words.width).toBeLessThanOrEqual(pane.x + pane.width);
  await shot(page, "handover-report", { fullPage: true });

  // Home leads with it for the person it was given to.
  await open(page, "/home");
  const mine = page.locator('[data-card="home-for-you"]');
  await expect(mine.getByRole("heading", { name: "Waiting for you" })).toBeVisible();
  const line = mine.locator("li", { hasText: `Handover pump ${tag}` });
  await expect(line).toContainText("For you: Why does it keep losing its seal?");
  await expect(line).toContainText(`Handover pump ${tag} › Mechanical seal`);
  await shot(page, "handover-home");
  await line.getByRole("link").first().click();
  await expect(detail(page).locator(".pnl-title")).toContainText("Seal leaking at the drive end");
  await expectHealthy(page, problems, { label: "a report handed on", root: ".tx" });
  // What changed: the report, with who changed it.
  await open(page, "/changes");
  await expect(page.locator("li", { hasText: `Handover pump ${tag}` }).first()).toContainText(/changes by Dev User/);
  expect(pump.id).toBeTruthy();
});

test("the report on one page to print: who did what and when, and everything it holds", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const { seal } = await plant(request, tag);
  const fr = await report(request, seal);
  await postOk(request, `${M}/failure-reports/${fr.id}/actions`, { what: "Fit the new seal", owner: "Alex Reid" });
  await page.setViewportSize({ width: 1100, height: 900 });
  await openReport(page, seal, fr.id);
  await detail(page).getByRole("button", { name: "More for this report" }).click();
  await page.getByRole("menuitem", { name: "Print or save as PDF…" }).click();
  await expect(page).toHaveURL(new RegExp(`/failure-reports/${fr.id}/print$`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Seal leaking at the drive end");
  const who = page.locator(".fr-print table").first();
  await expect(who).toContainText(/Found by\s*Jo Mason/);
  await expect(who).toContainText(/Reported by\s*Dev User/);
  await expect(who).toContainText(/Still to do\s*Alex Reid/);
  await expect(page.locator(".fr-print")).toContainText("Every change, newest first");
  // For somebody outside: without what people wrote to each other.
  await page.getByLabel("Notes and every change").click();
  await expect(page.locator(".fr-print")).not.toContainText("Every change, newest first");
  await expect(who).toContainText(/Still to do\s*Alex Reid/);
  await page.getByLabel("Notes and every change").click();
  await expectHealthy(page, problems, { label: "the printed report" });
  await shot(page, "handover-print", { fullPage: true });
  // On paper: no menu, no buttons, and nothing cut off at the side.
  await page.setViewportSize({ width: 720, height: 1000 });
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("button", { name: "Print" })).toBeHidden();
  await fits(page, 720);
  await page.emulateMedia({ media: null });
  await page.getByRole("button", { name: "Back" }).click();
  await expect(detail(page).locator(".pnl-title")).toContainText("Seal leaking at the drive end");
});

test("a failure in the history that nobody reported is listed, and reported from there", async ({ page, request }) => {
  const tag = `u${Date.now()}`;
  const { pump, seal } = await plant(request, tag);
  await postOk(request, `${M}/positions/${seal.id}/replace`, {
    new_item: { name: "Seal type 21", serial: `MS2-${tag}` }, on: daysAgo(30), reason: "failure", failure_mode_text: "Leaks at the faces",
  });
  // Another has gone in since: not the one either failure was on.
  await postOk(request, `${M}/positions/${seal.id}/replace`, { new_item: { name: "Seal type 21", serial: `MS3-${tag}` }, on: daysAgo(10), reason: "planned" });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${pump.id}`);
  const missed = page.getByRole("region", { name: "Failed, with no report" });
  await expect(missed).toContainText("Mechanical seal · Leaks at the faces");
  await expect(missed).toContainText("recorded by Dev User");
  await shot(page, "handover-unreported");
  await missed.getByRole("button", { name: "Report it…" }).click();
  const dialog = page.getByRole("dialog", { name: "New failure report" });
  await expect(dialog).toContainText(`Handover pump ${tag} › Mechanical seal`);
  // What the history says already: the item that came out that day, how it failed, the day and who recorded it.
  const item = dialog.locator(".fr-modal-item");
  await expect(item).toContainText(`serial MS-${tag}`);
  await expect(dialog.locator("select, [role=combobox]").filter({ hasText: "Leaks at the faces" })).toHaveCount(1);
  await expect(dialog.getByRole("textbox", { name: "Who found it" })).toHaveValue("Dev User");
  await shot(page, "handover-unreported-form");
  // Another day: the item that was there then.
  const when = dialog.getByLabel("When", { exact: true });
  const day = await when.inputValue();
  await when.fill(daysAgo(20));
  await expect(item).toContainText(`serial MS2-${tag}`);
  await when.fill(day);
  await expect(item).toContainText(`serial MS-${tag}`);
  await dialog.getByRole("textbox", { name: /What happened/ }).fill("Seal leaked");
  await dialog.getByRole("button", { name: "Report it" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(detail(page).locator(".pnl-title")).toContainText("Seal leaked");
  await expect(detail(page).locator(".fr-facts")).toContainText(`MS-${tag}`);
  // An action that isn't needed any more is dropped with why, which stays on it.
  await fold(page, "Corrective actions").click();
  await detail(page).getByRole("textbox", { name: "What will be done" }).fill("Order a spare");
  await detail(page).getByRole("button", { name: "Add action" }).click();
  await detail(page).getByRole("button", { name: "More for: Order a spare" }).click();
  await page.getByRole("menuitem", { name: "Drop it: not needed any more…" }).click();
  const drop = page.getByRole("dialog", { name: "Drop this action" });
  await drop.getByRole("textbox", { name: /Why it isn't needed/ }).fill("Two are on the shelf");
  await drop.getByRole("button", { name: "Drop it" }).click();
  await expect(detail(page).locator(".fr-actions")).toContainText("Dropped: Two are on the shelf");
  // The browser's Back goes to the list, which no longer has it as missed.
  await detail(page).getByRole("button", { name: "Back to the list of reports" }).click();
  await expect(page.getByRole("list", { name: "Failure reports" })).toContainText("Seal leaked");
  await expect(page.getByText("Failed, with no report")).toHaveCount(0);
  // Opened from the list, the browser's Back returns to it, with what was changed in the report.
  await page.getByRole("list", { name: "Failure reports" }).getByRole("button", { name: /Seal leaked/ }).click();
  await detail(page).getByRole("button", { name: "Edit…" }).click();
  const edit = page.getByRole("dialog", { name: /^Edit FR-/ });
  await expect(edit.getByRole("button", { name: "Move it to another position…" })).toBeVisible();
  await edit.getByRole("textbox", { name: /What happened/ }).fill("Seal dripping");
  await expect(edit.getByRole("button", { name: "Move it to another position…" })).toHaveCount(0); // it would lose the words
  await edit.getByRole("button", { name: "Save" }).click();
  await expect(edit).toHaveCount(0);
  await page.goBack();
  await expect(page.getByRole("list", { name: "Failure reports" })).toContainText("Seal dripping");
});

test("a report begun on the pump: the part picked, what's open there named, and given to somebody as it's filed", async ({ page, request, problems }) => {
  const tag = `w${Date.now()}`;
  const { pump, seal } = await plant(request, tag);
  await postOk(request, `${M}/failure-reports`, { position_id: pump.id, title: "Wet floor by the pump" });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${pump.id}`);
  await page.locator(".fr-panel").getByRole("button", { name: "New failure report", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "New failure report" });
  await expect(dialog).toContainText(/Already open here: FR-\d+ Wet floor by the pump/);
  await dialog.getByRole("combobox", { name: "Which part" }).click();
  await page.getByRole("option", { name: /Mechanical seal/ }).click();
  await expect(dialog).toContainText(`serial MS-${tag}`); // the seal's own item now
  await expect(dialog).toContainText(/Wet floor by the pump/); // on the pump it's in: still named
  await dialog.getByRole("textbox", { name: /What happened/ }).fill("Seal running dry");
  await dialog.getByRole("textbox", { name: "Give it to" }).fill("Alex Reid");
  await dialog.getByRole("textbox", { name: /What you're asking/ }).fill("How long did it run dry?");
  await shot(page, "handover-new");
  await dialog.getByRole("button", { name: "Report it" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(detail(page)).toContainText(`Handover pump ${tag} › Mechanical seal`);
  await expect(detail(page).getByTestId("fr-asked")).toHaveText("How long did it run dry?");
  // Passed on: what the last person was asked isn't what the next one is, and it stays on the report.
  await detail(page).getByRole("button", { name: "Give to…" }).click();
  const give = page.getByRole("dialog", { name: /to someone$/ });
  await expect(give.getByRole("textbox", { name: /What you're asking/ })).toHaveValue("How long did it run dry?");
  await give.getByRole("textbox", { name: "Who has it next" }).fill("Robin Vale");
  await expect(give.getByRole("textbox", { name: /What you're asking/ })).toHaveValue("");
  await give.getByRole("textbox", { name: /What you're asking/ }).fill("Why do the seals keep going?");
  await give.getByRole("button", { name: "Give it to them" }).click();
  await expect(detail(page).getByTestId("fr-asked")).toHaveText("Why do the seals keep going?");
  await expect(detail(page).locator(".fr-notes")).toContainText(/Dev User asked Alex Reid · .*How long did it run dry\?/);
  await expectHealthy(page, problems, { label: "a report begun on the pump", root: ".tx" });
  expect(seal.id).toBeTruthy();
});

test("something to look at isn't a failure until it's confirmed; at 400 px nothing scrolls sideways", async ({ page, request, problems }) => {
  const tag = `l${Date.now()}`;
  const { seal } = await plant(request, tag);
  const fr = await report(request, seal, { title: "Rattle at the guard", to_look_at: true });
  await postOk(request, `${M}/failure-reports/${fr.id}/actions`, {
    what: "Check the guard bolts", owner: "Alex Reid", work_order_ref: `https://files.example.com/${"y".repeat(90)}`,
  });
  await postOk(request, `${M}/failure-reports/${fr.id}/actions`, { what: "Listen to it with the guard off", owner: "Dev User", due: daysAgo(-3) });
  await page.setViewportSize({ width: 400, height: 860 });
  await openReport(page, seal, fr.id);
  await expect(detail(page)).toContainText("Something to look at.");
  // What's yours to do is at the top, with its button; somebody else's stays with the rest.
  const own = detail(page).getByTestId("fr-own");
  await expect(own).toContainText("Listen to it with the guard off");
  await expect(own).not.toContainText("Check the guard bolts");
  await own.getByRole("button", { name: "Done…" }).click();
  await expect(page.getByRole("dialog")).toContainText("Listen to it with the guard off");
  await page.keyboard.press("Escape");
  await fits(page, 400);
  await shot(page, "handover-phone", { fullPage: true });
  await detail(page).getByRole("button", { name: "Give to…" }).click();
  await fits(page, 400);
  await shot(page, "handover-phone-give");
  // A long question is read whole, and can be put right without starting again.
  const give = page.getByRole("dialog", { name: /to someone$/ });
  const question = "Is it safe to keep it running with this rattle over the weekend, or should somebody look at it with the guard off first?";
  await give.getByRole("textbox", { name: "Who has it next" }).fill("Robin Vale");
  await give.getByRole("textbox", { name: /What you're asking/ }).fill(question);
  await give.getByRole("button", { name: "Give it to them" }).click();
  const asked = detail(page).getByTestId("fr-asked");
  await expect(asked).toHaveText(question);
  const box = await asked.boundingBox();
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(400);
  await fits(page, 400);
  await shot(page, "handover-phone-asked");
  await detail(page).getByRole("button", { name: "Give to…" }).click();
  await expect(give.getByRole("textbox", { name: "Who has it next" })).toHaveValue("Robin Vale");
  await expect(give.getByRole("button", { name: "Save" })).toBeDisabled();
  await give.getByRole("textbox", { name: /What you're asking/ }).fill(`${question} Today, please.`);
  await give.getByRole("button", { name: "Save" }).click();
  await expect(asked).toHaveText(`${question} Today, please.`);
  await fold(page, "Every change").click();
  await expect(detail(page).locator(".fr-history")).toContainText(`Changed what Robin Vale is asked: ${question} Today, please.`);
  await detail(page).getByRole("button", { name: "It was a failure" }).click();
  await expect(said(page)).toHaveText("It counts as a failure now.");
  await expect(detail(page)).not.toContainText("Something to look at.");
  // The table whole on a phone: what was done is under who did it, not off the edge.
  await fold(page, "Who did what, and when").click();
  const did = detail(page).locator("#fr-history table");
  await expect(did).toContainText("Passed on by");
  expect(await did.evaluate((t) => t.getBoundingClientRect().right)).toBeLessThanOrEqual(400);
  await shot(page, "handover-phone-who", { fullPage: true });
  await expectHealthy(page, problems, { label: "a report to look at, at 400 px", root: ".tx-detail" });
  // Back to the list, a report opened from it, then "‹ Explorer": the tree itself, not this page again.
  await detail(page).getByRole("button", { name: /^(‹ )?Back/ }).click();
  await page.getByRole("list", { name: "Failure reports" }).getByRole("button", { name: /Rattle at the guard/ }).click();
  await expect(detail(page)).toBeVisible();
  await detail(page).getByRole("button", { name: /^(‹ )?Back/ }).click();
  await expect(page.getByRole("list", { name: "Failure reports" })).toBeVisible();
  await page.getByRole("button", { name: "‹ Explorer" }).click();
  await expect(page.getByPlaceholder("Filter: name, tag, item, serial")).toBeVisible();
  await expect(page.getByRole("button", { name: "‹ Explorer" })).toHaveCount(0);
  await open(page, `/asset-register/failure-reports/${fr.id}/print`);
  await fits(page, 400);
});

test("at 400 px a link to a report or a part opens it, not the tree, and what's seen can go on a report already open", async ({ page, request, problems }) => {
  const tag = `k${Date.now()}`;
  const { pump, seal } = await plant(request, tag);
  await postOk(request, `${M}/positions/${pump.id}/fit`, { new_item: { name: "Centrifugal pump", serial: `CP-${tag}` }, on: daysAgo(400) });
  const wet = await report(request, pump, { title: "Wet floor by the pump", description: "Mopped up twice.", occurred_on: daysAgo(1) });
  await report(request, pump, { title: "Noisy on starting", occurred_on: daysAgo(90) });
  await page.setViewportSize({ width: 400, height: 860 });
  const list = () => open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${seal.id}`);
  const dialog = page.getByRole("dialog", { name: "New failure report" });
  const begin = async () => {
    await list();
    await page.locator(".fr-panel").getByRole("button", { name: "New failure report", exact: true }).click();
    await expect(dialog).toContainText("Already open here: ");
  };
  // The form's link to a report that's open: the report.
  await begin();
  await dialog.getByRole("link", { name: /Wet floor by the pump/ }).click();
  await expect(detail(page).locator(".pnl-title")).toContainText("Wet floor by the pump");
  // Just filed: what happened comes before the row of steps.
  const top = async (loc) => (await loc.boundingBox()).y;
  expect(await top(detail(page).getByText("Mopped up twice."))).toBeLessThan(await top(detail(page).locator(".fr-standing")));
  await shot(page, "handover-phone-filed", { fullPage: true });
  // Moved to the seal: the picker's words say whose.
  await detail(page).getByRole("button", { name: "More for this report" }).click();
  await page.getByRole("menuitem", { name: "Move to another position…" }).click();
  const move = page.getByRole("dialog", { name: /^Move FR-/ });
  await move.getByRole("combobox").click();
  await page.getByRole("option", { name: new RegExp(`Mechanical seal.*${tag}`) }).click();
  await expect(move).toContainText(`In Handover pump ${tag}`);
  await move.getByRole("button", { name: "Cancel" }).click();
  // An earlier failure there: that report. The part's own page: its Summary, where Replace… is.
  await detail(page).getByRole("link", { name: /^FR-\d+$/ }).click();
  await expect(detail(page).locator(".pnl-title")).toContainText("Noisy on starting");
  await detail(page).getByRole("link", { name: `Handover pump ${tag}`, exact: true }).click();
  await expect(page.getByRole("button", { name: "Replace…" })).toBeVisible();
  await fits(page, 400);
  // The same failure, seen by somebody else: what they write goes on the open report, under their name.
  await begin();
  await dialog.getByRole("checkbox", { name: new RegExp(`^The same failure as ${wet.label}`) }).check();
  await expect(dialog.getByRole("button", { name: `Add to ${wet.label}` })).toBeDisabled();
  await dialog.getByRole("textbox", { name: /What happened/ }).fill("It's coming out at the seal");
  await dialog.getByRole("textbox", { name: /Details/ }).fill("About a cup a minute.");
  await shot(page, "handover-phone-same");
  await fits(page, 400);
  await dialog.getByRole("button", { name: `Add to ${wet.label}` }).click();
  await expect(dialog).toHaveCount(0);
  await expect(detail(page).locator(".pnl-title")).toContainText("Wet floor by the pump");
  await expect(detail(page).locator(".fr-notes")).toContainText(/Dev User · .*It's coming out at the seal\s*About a cup a minute\./);
  await expectHealthy(page, problems, { label: "a report opened from links, at 400 px", root: ".tx-detail" });
});

test("the list saves as a sheet, nobody-reported failures and all; the ranking's dates stay on coming back", async ({ page, request, problems }) => {
  const { pump, seal } = await plant(request, `s${Date.now()}`);
  await report(request, seal, { occurred_on: daysAgo(40) });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${pump.id}&tab=reports&status=all`);
  await expect(page.locator(".fr-panel")).toContainText("Seal leaking at the drive end");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
  expect(file.suggestedFilename()).toMatch(/failure reports\.csv$/);
  const rows = readFileSync(await file.path(), "utf8").split("\n");
  expect(rows[0]).toContain("Counts as a failure");
  expect(rows.some((r) => r.includes("Seal leaking at the drive end") && r.includes("Reported"))).toBeTruthy();
  // The ranking, between two dates: in the address, and there after a reload.
  await page.getByRole("radio", { name: "Ranking" }).click();
  await page.getByRole("combobox", { name: "Time window" }).selectOption("range").catch(async () => {
    await page.getByRole("combobox", { name: "Time window" }).click();
    await page.getByRole("option", { name: "Dates" }).click();
  });
  await expect(page).toHaveURL(/fview=ranking/);
  await expect(page).toHaveURL(/window=range/);
  await page.goto(page.url().replace(/#.*$/, "") + `&since=${daysAgo(60)}&until=${daysAgo(30)}`);
  await expect(page.getByText(/^1 failure( ·|$)/).first()).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(new RegExp(`since=${daysAgo(60)}`));
  await expect(page.getByText(/^1 failure( ·|$)/).first()).toBeVisible();
  await page.getByRole("radio", { name: "Reports" }).click();
  await expect(page).not.toHaveURL(/fview|window=/);
  await expectHealthy(page, problems, { label: "failure list and ranking" });
});

test("at 400 px the list's filters are behind a button, and something to look at isn't called decided", async ({ page, request, problems }) => {
  const tag = `f${Date.now()}`;
  const { seal } = await plant(request, tag);
  await report(request, seal, { title: "Rattles on starting", occurred_on: daysAgo(1), to_look_at: true });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&tab=reports&sel=${seal.id}`);
  const panel = page.locator(".fr-panel");
  await expect(panel.locator(".fr-counts")).toContainText("1 open · 1 in all (1 to look at), at this position");
  const search = panel.getByRole("searchbox", { name: "Search failure reports" }).or(panel.getByRole("textbox", { name: "Search failure reports" }));
  const button = panel.getByRole("button", { name: /^Search and filter/ });
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(search).toHaveCount(0);
  await expect(panel.getByRole("button", { name: /Rattles on starting/ })).toBeInViewport();
  await shot(page, "handover-phone-list");
  await button.click();
  await search.fill("no such words");
  await expect(panel).toContainText("Nothing matches these filters.");
  await button.click();
  await expect(search).toHaveCount(0);
  await expect(button).toHaveText("Search and filter (1 on)"); // folded, and still said
  await fits(page, 400);
  await panel.getByRole("button", { name: "Show open reports" }).click();
  await expect(panel.getByRole("button", { name: /Rattles on starting/ })).toBeVisible();
  await expect(button).toHaveText("Search and filter");
  // Wider: they're all there, with no button.
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(search).toBeVisible();
  await expect(button).toHaveCount(0);
  await expectHealthy(page, problems, { label: "the list of reports at 400 px", root: ".tx" });
});
