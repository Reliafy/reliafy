// The Explorer's Missions tab (Derryn, 23 Nov 2026): every mission here and below, each under the
// position it lives on, with its phases and their covariates; an empty position says so and offers
// New mission…; the form asks what it runs on, its start, length, calendar and starting state; the
// mission opens with its setup, its phases and its two answers as cards. Nothing scrolls sideways
// at 400 px.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SAMPLE = "sample-model-bearings-weibull";
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
// Working a mission out takes a few seconds of the server's time, and the tests beside this one ask for
// theirs together: as long as missions.spec.js waits.
const WORKED_OUT = { timeout: 30_000 };
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const nameRow = (page, text) => page.locator(".tp-row", { has: page.locator(".tp-nm", { hasText: text }) });

// How the answers were worked out is folded to a line: opened, if it isn't yet.
async function openHow(page) {
  const how = page.getByRole("button", { name: "How it's worked out" });
  await expect(how).toBeVisible();
  if ((await how.getAttribute("aria-expanded")) !== "true") await how.click();
}

test("missions tab: empty, New mission…, its setup and two answers, at desktop and 400 px", async ({ page, request, problems }) => {
  const tag = `mt${Date.now()}`;
  const site = await postOk(request, `${M}/positions`, { name: `Water site ${tag}` });
  const station = await postOk(request, `${M}/positions`, { name: `Pump station ${tag}`, parent_id: site.id });
  for (const name of ["Pump A", "Pump B"]) {
    const p = await postOk(request, `${M}/positions`, { name: `${name} ${tag}`, parent_id: station.id });
    await postOk(request, `${M}/positions/${p.id}/models`, { model_id: SAMPLE });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${station.id}&tab=missions`);
  const tabs = page.getByRole("tablist", { name: "What to show for this row" });
  await expect(tabs.getByRole("tab", { name: "Missions" })).toHaveAttribute("aria-selected", "true");
  // Nothing here yet: the table area says so, what a mission is for, New mission… and the guide.
  const landing = page.locator(".missions-landing");
  await expect(landing.getByRole("heading", { name: "No missions here" })).toBeVisible();
  await expect(landing).toContainText("saved what-if");
  await expect(landing.getByRole("link", { name: "Read the guide" }).or(landing.getByRole("button", { name: "Read the guide" }))).toBeVisible();
  await shot(page, "missions-tab-empty-desktop");

  // New mission… on the pump station: runs on an RBD built from its positions (redundancy sets kept,
  // the rest in series: 0b503447), 12 months at its own duty.
  await landing.getByRole("button", { name: /^New mission on .+…$/ }).click();
  await expect(page.getByRole("heading", { name: /New mission/ })).toBeVisible();
  await page.getByLabel("Mission name").fill(`Year of use ${tag}`);
  await expect(page.getByText("Built from its positions").first()).toBeVisible();
  // Its clock first: Calendar time, a length in months.
  await expect(page.getByRole("radiogroup", { name: "Clock" }).getByRole("radio", { checked: true })).toHaveText("Operating time");
  await page.getByRole("radio", { name: "Calendar time" }).click();
  // Its visible label finds the one box (the unit beside it has a name of its own: "Measured in").
  await page.getByLabel("Length", { exact: true }).fill("12");
  await expect(page.getByLabel("Measured in")).toHaveCount(1);
  await choose(page.getByRole("combobox", { name: "Measured in" }), "months");
  await page.getByRole("radio", { name: "Its own duty" }).click();
  // Exactly one calendar is chosen (a segmented control).
  await expect(page.getByRole("radiogroup", { name: "Calendar" }).getByRole("radio", { checked: true })).toHaveText("Its own duty");
  await page.getByRole("spinbutton", { name: "Hours a day" }).fill("8");
  await page.getByRole("spinbutton", { name: "Days a week" }).fill("5");
  await shot(page, "missions-new-form-desktop");
  await page.getByRole("button", { name: "Add the mission" }).click();

  // The mission's own details fill the table area: Set-up, Answers, Phases.
  await expect(page.getByRole("heading", { name: "Set-up" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Phases" })).toBeVisible();
  const cards = page.locator(".mission-cards");
  await expect(cards.getByRole("heading", { name: "Chance of completing" })).toBeVisible(WORKED_OUT);
  await expect(cards.getByRole("heading", { name: "Failures to expect" })).toBeVisible();
  await expect(cards).toContainText(/Mission length: /);
  await openHow(page);
  await expect(page.locator(".mission-assumed")).toContainText("Planned maintenance isn't counted yet");
  await expect(page.locator(".mission-assumed")).toContainText("Calendar time: 12 months ≈ 2,087 operating hours at 8 h a day, 5 days a week");
  await expect(page.locator(".mission-cards")).toContainText("chance of completing a 12-month mission");
  // Its one phase, the whole length, in running hours (12 months at 40 h a week), in the phase table.
  await expect(page.locator(".mission-phase-scroll .table tbody tr")).toHaveCount(1);
  // On calendar time its phase shows in months.
  await expect(page.locator(".mission-phase-scroll .table tbody tr").first()).toContainText("12 months");
  await expectHealthy(page, problems, { root: ".tx" });
  await shot(page, "missions-answers-desktop");

  // The mission is a row under the station, where it lives; the site above counts it (aggregated).
  await expect(nameRow(page, `Year of use ${tag}`)).toBeVisible();
  await page.getByRole("button", { name: "Close Mission" }).click().catch(() => {});

  // 400 px: nothing scrolls sideways, the tab and the mission alike.
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${station.id}&tab=missions`);
  await expect(nameRow(page, `Year of use ${tag}`)).toBeVisible();
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "missions-tab-phone");
  const listed = await (await request.get(`${M}/position-missions?position_ids=${station.id}`)).json();
  const rbd = listed.links.find((l) => l.rbd?.mission_rbd).rbd.id;
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${station.id}&tab=missions&mission=${rbd}:mission&on=${station.id}`);
  await expect(page.locator(".mission-cards")).toContainText("Chance of completing", WORKED_OUT);
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "missions-answers-phone");
});

test("missions tab: phases, their covariates and a schedule within a phase, as before", async ({ page, request, problems }) => {
  const tag = `mc${Date.now()}`;
  const seal = await postOk(request, `${M}/positions`, { name: `Valve seal ${tag}` });
  const link = await postOk(request, `${M}/positions/${seal.id}/models`, { model_id: "sample-model-seal-weibull-ph" });
  const made = await postOk(request, `${M}/positions/${seal.id}/missions`, {
    name: `Hot season ${tag}`, link_id: link.id, setup: { start: "2026-12-01", calendar: { linked: true }, from: "new" },
    length: { value: 30, unit: "days" },
  });
  const rbd = made.rbd.id;
  const detail = await (await request.get(`/api/rbds/${rbd}/missions/mission`)).json();
  const [first, second] = detail.covariates.map((c) => c.name);
  // Two phases: a constant value in the first; in the second, one covariate follows a schedule.
  const values1 = { [first]: 40, ...(second ? { [second]: 1 } : {}) };
  const values2 = { [first]: { expression: "40 if t < 120 else 80" }, ...(second ? { [second]: 1.5 } : {}) };
  const put = await request.put(`/api/rbds/${rbd}/missions/mission`, { data: {
    phases: [{ name: "Cool", duration: 360, values: values1 }, { name: "Hot", duration: 360, values: values2 }] } });
  expect(put.ok(), await put.text()).toBeTruthy();

  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${seal.id}&sel=${seal.id}&tab=missions`);
  const mission = nameRow(page, `Hot season ${tag}`);
  await expect(mission).toContainText("2 phases: Cool, Hot");
  await mission.locator(".tp-chev").click();
  const hot = page.locator(".tp-row", { has: page.locator(".tp-nm", { hasText: /^Hot$/ }) });
  await expect(hot).toContainText("Phase 2 of 2");
  await hot.locator(".tp-chev").click();
  await expect(nameRow(page, first).first()).toBeVisible();
  await shot(page, "missions-phases-covariates-desktop");

  // A click on the mission opens its details, filling the table area: the two answers over both
  // phases, and the phases as a compact table.
  await mission.locator(".tp-nm").click();
  await expect(page.locator(".mission-cards")).toContainText("Chance of completing", WORKED_OUT);
  await openHow(page);
  await expect(page.locator(".mission-assumed")).toContainText("2 phases");
  const table = page.locator(".mission-phase-scroll .table tbody tr");
  await expect(table).toHaveCount(2);
  await expect(table.nth(1)).toContainText("Hot");
  await expect(table.nth(1)).toContainText(/\d+(\.\d+)?%/);
  // A range of 0 to 0 reads plainly, never "between 0 and 0".
  await expect(page.locator(".mission-cards")).not.toContainText("between 0 and 0");
  await expectHealthy(page, problems, { root: ".tx" });
  await shot(page, "mission-details-desktop");

  // A phase's own details: from the mission's table, then Next / Previous and Back to the mission.
  // (Its covariates: one value, or a schedule over the phase, edited in place.)
  await table.nth(0).getByRole("button", { name: "Cool", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Phase 1 of 2 · Cool/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Covariates in this phase" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What runs in this phase" })).toBeVisible();
  await page.getByRole("button", { name: "Next phase ›" }).click();
  await expect(page.getByRole("heading", { name: /Phase 2 of 2 · Hot/ })).toBeVisible();
  await expect(page.getByLabel("Phase name")).toHaveValue("Hot");
  await expect(page.getByRole("heading", { name: "Result" })).toBeVisible();
  await expect(page.locator(".mission-phase-result-list")).toContainText("Still going");
  await expect(page.getByRole("radiogroup", { name: `One value or a schedule over the phase for ${first}` }).getByRole("radio", { checked: true })).toHaveText("Schedule");
  await expect(page.locator(".mission-cov-list")).not.toContainText("[object Object]");
  await shot(page, "phase-details-desktop");
  // Back to the mission is in the heading, at the top, wherever the panel is scrolled.
  await expect(page.getByRole("button", { name: /Back to Hot season/ })).toBeInViewport();
  await page.getByRole("button", { name: /Back to Hot season/ }).click();
  await expect(page.getByRole("heading", { name: "Phases" })).toBeVisible();
  // The tree's phase row switches the panel in place to that phase.
  await hot.locator(".tp-nm").click();
  await expect(page.getByRole("heading", { name: /Phase 2 of 2 · Hot/ })).toBeVisible();
  // Escape (or ×) closes it: the Missions table again.
  await page.getByRole("button", { name: /^Close/ }).first().click();
  await expect(page.locator(".mission-phase-scroll .table")).toHaveCount(0);

  // 400 px: each panel takes the screen; nothing scrolls sideways.
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${seal.id}&sel=${seal.id}&tab=missions&mission=${rbd}:mission&on=${seal.id}`);
  await expect(page.locator(".mission-cards")).toContainText("Chance of completing", WORKED_OUT);
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "mission-details-phone");
  await page.locator(".mission-phase-scroll .table tbody tr").nth(1).getByRole("button", { name: "Hot", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Phase 2 of 2/ })).toBeVisible();
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "phase-details-phone");
});

test("missions tab: a 10-flight-hour sortie on operating time, its phases in flight hours", async ({ page, request, problems }) => {
  const tag = `ms${Date.now()}`;
  const jet = await postOk(request, `${M}/positions`, { name: `Survey aircraft ${tag}` });
  for (const name of ["Engine 1", "Engine 2"]) {
    const p = await postOk(request, `${M}/positions`, { name: `${name} ${tag}`, parent_id: jet.id });
    await postOk(request, `${M}/positions/${p.id}/models`, { model_id: SAMPLE });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${jet.id}&sel=${jet.id}&tab=missions`);
  await page.locator(".missions-landing").getByRole("button", { name: /^New mission on .+…$/ }).click();
  await page.getByLabel("Mission name").fill(`Sortie ${tag}`);
  // Operating time: called flight hours, 10 of them; no calendar needed (folded, optional).
  await page.getByRole("textbox", { name: "Its operating hours are called" }).fill("flight hours");
  await page.getByRole("textbox", { name: "Length", exact: true }).or(page.getByRole("spinbutton", { name: "Length", exact: true })).fill("10");
  await expect(page.getByText("On the calendar (optional)")).toBeVisible();
  await expect(page.getByRole("radiogroup", { name: "Calendar" })).toBeHidden();
  await page.getByRole("button", { name: "Add the mission" }).click();
  await expect(page.getByRole("heading", { name: "Phases" })).toBeVisible();
  // Its phases: taxi 0.2, climb 0.5, cruise 8.8, descent 0.5 flight hours.
  const listed = await (await request.get(`${M}/position-missions?position_ids=${jet.id}`)).json();
  const rbd = listed.links.find((l) => l.rbd?.mission_rbd).rbd.id;
  const put = await request.put(`/api/rbds/${rbd}/missions/mission`, { data: { phases: [
    { name: "Taxi", duration: 0.2 }, { name: "Climb", duration: 0.5 }, { name: "Cruise", duration: 8.8 }, { name: "Descent", duration: 0.5 }] } });
  expect(put.ok(), await put.text()).toBeTruthy();
  await open(page, `/asset-register/explorer?arrange=positions&root=${jet.id}&sel=${jet.id}&tab=missions&mission=${rbd}:mission&on=${jet.id}`);
  const rows = page.locator(".mission-phase-scroll .table tbody tr");
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(2)).toContainText("8.8 flight hours");
  const cards = page.locator(".mission-cards");
  // Labelled figures, no interpreting sentence (#1393): its length on its clock, on both cards.
  await expect(cards.locator(".mission-card").first()).toContainText("Mission length: 10 flight hours", WORKED_OUT);
  await expect(cards.locator(".mission-card").nth(1)).toContainText("Mission length: 10 flight hours");
  await expect(cards).toContainText("chance of completing a 10-flight-hour mission");
  await openHow(page);
  await expect(page.locator(".mission-assumed")).toContainText("Operating time: 10 flight hours, no calendar needed");
  // Small figures read plainly: no scientific notation and no range of "0–0".
  await expect(cards).not.toContainText(/\de-\d/);
  await expect(cards).not.toContainText("0–0");
  await expectHealthy(page, problems, { root: ".tx" });
  await shot(page, "sortie-operating-desktop");
  await rows.nth(2).getByRole("button", { name: "Cruise", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Phase 3 of 4 · Cruise/ })).toBeVisible();
  await expect(page.getByRole("spinbutton", { name: "Duration (flight hours)" })).toHaveValue("8.8");
  await shot(page, "sortie-phase-desktop");
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${jet.id}&sel=${jet.id}&tab=missions&mission=${rbd}:mission&on=${jet.id}`);
  await expect(page.locator(".mission-cards")).toContainText("10 flight hours", WORKED_OUT);
  await expect.poll(() => sideways(page)).toBeLessThanOrEqual(0);
  await shot(page, "sortie-operating-phone");
});

// A mission covers the position it's added on and what's inside it: the New mission form says so
// before it's made ("For"), and picking the asset's top there opens the form on the whole asset.
test("new mission: its scope is said and can be widened to the whole asset", async ({ page, request, problems }) => {
  const tag = `sc${Date.now()}`;
  const top = await postOk(request, `${M}/positions`, { name: `Skid ${tag}` });
  const part = await postOk(request, `${M}/positions`, { name: `Controller ${tag}`, parent_id: top.id });
  await postOk(request, `${M}/positions/${part.id}/models`, { model_id: SAMPLE });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${top.id}&sel=${part.id}&tab=missions`);
  await page.getByRole("button", { name: /^New mission on .+…$/ }).first().click();
  const form = page.getByRole("region", { name: "New mission" });
  await expect(form).toContainText(`Only Controller ${tag} and what's inside it. Pick Skid ${tag} to cover all of it.`);
  await shot(page, "missions-new-scope-desktop");
  await choose(form.getByRole("combobox", { name: "For" }).or(form.getByLabel("For")).first(), top.id);
  await expect(page.getByRole("region", { name: "New mission" })).toContainText(`Skid ${tag} and everything inside it.`);
  await expect(page).toHaveURL(new RegExp(`[?&]sel=${top.id}`));
  await expectHealthy(page, problems, { root: ".tx" });
});

test("missions tab at 400 px with no missions: the tree is the screen, nothing scrolls sideways", async ({ page, request, problems }) => {
  const tag = `mtp${Date.now()}`;
  const site = await postOk(request, `${M}/positions`, { name: `Camp generator with a long name ${tag}` });
  await postOk(request, `${M}/positions`, { name: `Engine ${tag}`, parent_id: site.id });
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${site.id}&sel=${site.id}&tab=missions`);
  await expect(nameRow(page, `Engine ${tag}`)).toBeVisible();
  // No landing card squeezing the tree: the row's ⋯ menu has New mission… on a phone.
  await expect(page.locator(".missions-landing")).toHaveCount(0);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await expectHealthy(page, problems, { label: "missions tab empty 400 px" });
});
