// A team handed to another member, by two people in two browsers: the owner makes the offer, the
// member accepts it on Home, and the old owner leaves. The member has no Pro, so both read first that
// the team will be read-only, and what she then sees in it as its owner is checked. Then an offer turned down, and one taken back while the member has it open.
//
// They need their own server (fixtures/two_people.py), on SMOKE_PEOPLE_PORT (default SMOKE_PORT + 1).
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (for the pull request).
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { PRO_PRICE } from "../src/pricing.js";
import { test, expect } from "./health.js";

test.describe.configure({ mode: "serial" }); // one server, started once

const PORT = Number(process.env.SMOKE_PEOPLE_PORT || Number(process.env.SMOKE_PORT || 8765) + 1);
const BASE = `http://127.0.0.1:${PORT}`;
const PRICE = `${PRO_PRICE.amount} ${PRO_PRICE.per}`;
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

let server;
test.beforeAll(async () => {
  test.setTimeout(120_000);
  const keep = ["PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "VIRTUAL_ENV"].filter((k) => process.env[k]);
  server = spawn(process.env.SMOKE_PYTHON || "python3", [fileURLToPath(new URL("fixtures/two_people.py", import.meta.url)), String(PORT)],
    { env: Object.fromEntries(keep.map((k) => [k, process.env[k]])), stdio: ["ignore", "ignore", "inherit"] });
  await expect(async () => {
    expect((await fetch(`${BASE}/api/health`)).ok).toBe(true);
  }).toPass({ timeout: 110_000 });
});
test.afterAll(() => { server?.kill(); });

// Sam's or Mia's browser, in the team's workspace when one is given. `problems`: what went wrong behind the page.
async function browserOf(browser, who, { team = null, ...options } = {}) {
  const context = await browser.newContext({ baseURL: BASE, ...options });
  await context.addCookies([{ name: "smoke_as", value: who, url: BASE }]);
  if (team) await context.addInitScript((id) => { localStorage.getItem("reliafy.workspace") || localStorage.setItem("reliafy.workspace", id); }, team);
  const page = await context.newPage();
  const problems = [];
  page.on("pageerror", (err) => problems.push(err.message));
  page.on("response", (res) => { if (res.status() >= 500) problems.push(`${res.status()} ${res.url()}`); });
  // `within`: the team whose workspace the call works in (default: their own).
  const api = async (method, path, data, within = null) => {
    const res = await context.request.fetch(`/api${path}`, { method, ...(data ? { data } : {}),
      headers: within ? { "X-Workspace-Id": within.id } : {} });
    expect(res.ok(), `${method} ${path}: ${res.status()}`).toBe(true);
    return res.json();
  };
  return { context, page, api, problems };
}

// Sam's team, with Mia in it.
async function teamOfTwo(sam, mia, name) {
  const team = await sam.api("POST", "/teams", { name });
  await sam.api("POST", `/teams/${team.id}/members`, { email: "mia@example.org" });
  await mia.api("POST", `/teams/invites/${team.id}/accept`);
  return team;
}
const inTheTeam = (who, team) => who.context.addInitScript((id) => localStorage.setItem("reliafy.workspace", id), team.id);
const rowMenu = async (page, name) => page.getByRole("button", { name: `Actions for ${name}` }).click();
const fits = (page) => expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

test("the owner offers the team, the member accepts, and the old owner leaves", async ({ browser }) => {
  const sam = await browserOf(browser, "sam");
  const mia = await browserOf(browser, "mia");
  const team = await teamOfTwo(sam, mia, "North quarry");
  await inTheTeam(sam, team);

  await sam.page.goto("/team");
  await expect(sam.page.getByRole("heading", { name: "North quarry" })).toBeVisible();
  // An owner can't leave yet, and the menu says what to do first.
  await sam.page.getByRole("button", { name: "More actions" }).click();
  await expect(sam.page.getByRole("button", { name: /Leave team/ })).toBeDisabled();
  await expect(sam.page.getByText("Make another member the owner first")).toBeVisible();
  await sam.page.keyboard.press("Escape");

  await rowMenu(sam.page, "Mia");
  await sam.page.getByRole("menuitem", { name: "Make owner…" }).click();
  const box = sam.page.getByRole("alertdialog", { name: "Make Mia the owner?" });
  await expect(box).toContainText("Mia has to accept first");
  await expect(box).toContainText("You stay in the team as a member");
  await expect(box).toContainText("This team will be read-only for everyone until Mia has Pro.");
  await shot(sam.page, "team-offer-box");
  await box.getByRole("button", { name: "Send the offer" }).click();
  await expect(box).toHaveCount(0);
  await expect(sam.page.getByText("Waiting for Mia to answer")).toBeVisible();
  await expect(sam.page.getByText("Asked to be owner")).toBeVisible();
  await shot(sam.page, "team-offer-waiting");

  // Mia, in her own workspace: the chip leads to Home, which says it all.
  await mia.page.goto("/models");
  await mia.page.getByRole("button", { name: "Team offer" }).click();
  await expect(mia.page).toHaveURL(/\/home$/);
  const offer = mia.page.getByRole("region", { name: "North quarry" });
  await expect(offer).toContainText("Sam asks you to be its owner");
  await expect(offer).toContainText("This team will be read-only for everyone until you have Pro.");
  await expect(offer).toContainText(`Pro is ${PRICE}`);
  await expect(offer).toContainText("each other member who edits needs their own, and viewing is free");
  await expect(offer.getByRole("link", { name: "See what Pro adds" })).toHaveAttribute("href", "/billing");
  await shot(mia.page, "team-offer-home");
  await mia.page.setViewportSize({ width: 400, height: 860 });
  await fits(mia.page);
  await mia.page.setViewportSize({ width: 1280, height: 900 });
  await offer.getByRole("button", { name: "Accept" }).click();

  // She owns it now: its page, its settings, and the way to Pro.
  await expect(mia.page).toHaveURL(/\/team$/);
  await expect(mia.page.getByLabel("Invite by email")).toBeVisible();
  await expect(mia.page.getByText("This team is read-only for everyone until you have Pro.")).toBeVisible();
  await expect(mia.page.getByRole("button", { name: "Team offer" })).toHaveCount(0);

  // Sam is a member, and leaves.
  await sam.page.reload();
  await expect(sam.page.getByLabel("Invite by email")).toHaveCount(0);
  await expect(sam.page.getByText("This team is read-only until its owner has Pro.")).toBeVisible();
  await sam.page.getByRole("button", { name: "More actions" }).click();
  await sam.page.getByRole("button", { name: "Leave team" }).click();
  const leaving = sam.page.getByRole("alertdialog", { name: "Leave North quarry?" });
  await expect(leaving).toContainText("Everything in North quarry stays with the team");
  await leaving.getByRole("button", { name: "Leave team" }).click();
  await expect(sam.page).toHaveURL(/\/home$/);
  const after = await mia.api("GET", `/teams/${team.id}`);
  expect(after.members.map((m) => [m.name, m.role])).toEqual([["Mia", "owner"]]);
  expect([...sam.problems, ...mia.problems]).toEqual([]);
  await sam.context.close();
  await mia.context.close();
});

test("an offer turned down on the team's page, and one taken back before it's answered", async ({ browser }) => {
  const sam = await browserOf(browser, "sam", { viewport: { width: 400, height: 860 } });
  const mia = await browserOf(browser, "mia", { viewport: { width: 400, height: 860 } });
  const team = await teamOfTwo(sam, mia, "South quarry");
  await inTheTeam(sam, team);
  await inTheTeam(mia, team);
  const send = async () => {
    await rowMenu(sam.page, "Mia");
    await sam.page.getByRole("menuitem", { name: "Make owner…" }).click();
    await sam.page.getByRole("button", { name: "Send the offer" }).click();
    await expect(sam.page.getByText("Waiting for Mia to answer")).toBeVisible();
  };

  await sam.page.goto("/team");
  await send();
  await fits(sam.page);
  await mia.page.goto("/team");
  const offer = mia.page.getByRole("region", { name: "South quarry" });
  await fits(mia.page);
  await offer.getByRole("button", { name: "Decline" }).click();
  await expect(offer).toHaveCount(0);
  await sam.page.reload();
  await expect(sam.page.getByRole("heading", { name: "South quarry" })).toBeVisible();
  await expect(sam.page.getByText("Waiting for Mia to answer")).toHaveCount(0);

  await send();
  await mia.page.reload();
  await expect(offer).toBeVisible();
  await sam.page.getByRole("button", { name: "Take the offer back" }).click();
  await expect(sam.page.getByText("Waiting for Mia to answer")).toHaveCount(0);
  await offer.getByRole("button", { name: "Accept" }).click();
  await expect(mia.page.getByRole("alert").filter({ hasText: "There's no offer of this team waiting" })).toBeVisible();
  const after = await sam.api("GET", `/teams/${team.id}`);
  expect(after.role).toBe("owner");
  expect([...sam.problems, ...mia.problems]).toEqual([]);
  await sam.context.close();
  await mia.context.close();
});

// A pump as a diagram.
const PUMP = {
  repairable: false, unit: "Hours",
  nodes: [
    { id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
    { id: "a", type: "component", position: { x: 200, y: 0 },
      data: { label: "Pump", model: { source: "params", distribution: "Weibull", distribution_id: "weibull",
        params: [{ name: "alpha", value: 5000 }, { name: "beta", value: 2 }] } } },
    { id: "output", type: "output", position: { x: 400, y: 0 }, data: {} },
  ],
  edges: [{ id: "e1", source: "input", target: "a" }, { id: "e2", source: "a", target: "output" }],
};

test("an owner without Pro sees the team's work as the team's, and what can't be saved is greyed with why", async ({ browser }) => {
  const sam = await browserOf(browser, "sam");
  const mia = await browserOf(browser, "mia");
  const team = await teamOfTwo(sam, mia, "West quarry");
  const rbd = await sam.api("POST", "/rbds", { name: "Pump skid", graph: PUMP }, team);
  // A model copied in from Sam's own library, which nobody else can open.
  const life = { name: "Seal life", distribution: "weibull", params: PUMP.nodes[1].data.model.params, unit: "hours" };
  const model = await sam.api("POST", "/models/from-params", life);
  const library = await sam.api("POST", "/libraries", { name: "Sam's seals" });
  const { entry } = await sam.api("POST", `/libraries/${library.id}/entries`, { model_id: model.id });
  const copy = (await sam.api("POST", `/libraries/${library.id}/entries/${entry.id}/use`, {}, team)).model;
  const { members } = await sam.api("GET", `/teams/${team.id}`);
  await sam.api("POST", `/teams/${team.id}/offer`, { member_uid: members.find((m) => m.name === "Mia").uid });
  await mia.api("POST", `/teams/${team.id}/offer/accept`);
  await inTheTeam(sam, team);
  await inTheTeam(mia, team);
  const why = "View only: this team is read-only until you have Pro.";
  const { page } = mia;

  // The diagram: nothing to add, copy or delete, and nobody "shared it" with her. A change can still be tried.
  await page.goto(`/systems/b/${rbd.id}`);
  await expect(page.getByRole("button", { name: "Add block" })).toBeDisabled();
  await expect(page.getByText(`${why} You can try a change to a block`)).toBeVisible();
  await page.getByRole("button", { name: "More actions" }).click();
  for (const name of [/^Save as new…/, /^Delete…/]) {
    await expect(page.getByRole("button", { name })).toBeDisabled();
    await expect(page.getByRole("button", { name })).toContainText(why);
  }
  await expect(page.getByText("Remove from my view")).toHaveCount(0);
  await shot(page, "team-view-only-diagram");
  await page.keyboard.press("Escape");
  await page.locator(".react-flow__node").filter({ hasText: "Pump" }).dblclick();
  await expect(page.getByRole("button", { name: "Try it, not saved" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 400, height: 860 });
  await fits(page);
  await page.setViewportSize({ width: 1280, height: 900 });

  await page.goto("/systems/rbds");
  await rowMenu(page, "Pump skid");
  await expect(page.getByRole("menuitem", { name: /^Delete…/ })).toHaveAttribute("aria-disabled", "true");
  await page.keyboard.press("Escape");

  await page.goto("/home");
  const start = page.getByRole("region", { name: "Start here" });
  await expect(start.getByRole("link", { name: "Build a block diagram" })).toBeVisible();
  for (const name of ["Upload a CSV or Excel file", "Paste failure times"]) {
    await expect(start.getByText(name)).toBeVisible();
    await expect(start.getByRole("link", { name })).toHaveCount(0);
  }
  await expect(start.getByText(why)).toHaveCount(2);
  await page.setViewportSize({ width: 400, height: 860 });
  await expect(start.getByText(why).first()).toBeVisible(); // where the cards are cut to their names
  await fits(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  await shot(page, "team-view-only-home");

  // The copied model says where it came from; only Sam, whose private library it is, reads its name.
  await page.goto(copy.url);
  await expect(page.locator(".from-library")).toHaveText("From a private library");
  await expect(page.getByText("Sam's seals")).toHaveCount(0);
  await sam.page.goto(copy.url);
  await expect(sam.page.locator(".from-library").getByRole("link", { name: "Sam's seals" })).toBeVisible();

  // Beside Members: whose Pro counts, at the app's own price. Removing somebody says what stays.
  await page.goto("/team");
  await expect(page.getByText(`Each person who edits needs their own Pro plan (${PRICE})`)).toBeVisible();
  await rowMenu(page, "Sam");
  await page.getByRole("menuitem", { name: "Remove from team…" }).click();
  await expect(page.getByRole("alertdialog", { name: "Remove Sam from West quarry?" })).toContainText("What they made here stays in the team");
  await page.keyboard.press("Escape");
  expect([...sam.problems, ...mia.problems]).toEqual([]);
  await sam.context.close();
  await mia.context.close();
});
