// Issues of a report: a numbered, dated copy of its page that never changes. Made, listed, read, shared and
// deleted from the report; still whole when the model in it has gone; and asking the server for nothing
// once it's open. An issue saved by an earlier version of the app still draws.
import { readFileSync } from "node:fs";
import { inflateSync } from "node:zlib";
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const tag = () => `${process.pid}-${Date.now() % 1e6}`;

async function aReport(request, name) {
  const model = await postOk(request, "/api/models/from-params",
    { name: `Fan bearings ${name}`, distribution: "weibull", params: [5200, 2.1], unit: "Hours" });
  const sections = [
    { collection: "models", artifact_id: model.id, note: "The bearings wear out." },
    { collection: "strategy_analyses", artifact_id: "sample-strategy-bearing-replacement" },
    { collection: "rbds", artifact_id: "sample-rbd-pump-station" },
  ];
  const body = { title: `Fan review ${name}`, author: "Smoke test", introduction: "The first words.", sections };
  const report = await postOk(request, "/api/reports", body);
  return { model, report, body };
}

// Every tab and chooser of the page pressed; what the page asked the server for meanwhile.
async function askedWhilePressing(page) {
  const asked = [];
  const hear = (req) => { if (new URL(req.url()).pathname.startsWith("/api/") && !/\/metrics\//.test(req.url())) asked.push(req.url()); };
  page.on("request", hear);
  const tabs = page.locator(".report [role=tab]");
  for (let i = 0; i < await tabs.count(); i += 1) {
    if (await tabs.nth(i).isVisible()) await tabs.nth(i).click();
  }
  // A new time typed is read off the curves the issue kept.
  const boxes = page.locator('.report input[type="number"]:visible, .report input[inputmode="decimal"]:visible');
  for (let i = 0; i < Math.min(await boxes.count(), 6); i += 1) {
    if (await boxes.nth(i).isEditable()) await boxes.nth(i).fill("700");
  }
  await page.waitForTimeout(1200); // the pages wait up to half a second before they ask
  page.off("request", hear);
  return asked;
}

test("a report is issued, changes, and its issue stays as it was", async ({ page, problems, request }) => {
  const name = tag();
  const { model, report, body } = await aReport(request, name);
  await open(page, `/reports?open=${report.id}`);
  await expect(page.getByRole("region", { name: "Issues" })).toHaveCount(0);
  await page.getByRole("button", { name: "Issue…" }).click();
  const dialog = page.getByRole("dialog", { name: "Issue this report" });
  await expect(dialog.getByText(/Deleting a model or a dataset doesn't take it out of an issue/)).toBeVisible();
  await dialog.getByLabel("Note", { exact: true }).fill("Sent to the plant");
  await dialog.getByRole("button", { name: "Issue", exact: true }).click();
  await expect(page.getByText("Kept as issue 1.")).toBeVisible();
  const issues = page.getByRole("region", { name: "Issues" });
  await expect(issues.getByRole("row", { name: /Issue 1 .*Sent to the plant/ })).toBeVisible();
  await expect(issues.getByRole("columnheader", { name: "Issued by" })).toBeVisible();
  await expect(page.getByText(/^Changed since issue/)).toHaveCount(0);

  // The report is rewritten and its model deleted.
  expect((await request.put(`/api/reports/${report.id}`, { data: { ...body, introduction: "Other words." } })).ok()).toBeTruthy();
  expect((await request.delete(`/api/models/${model.id}`)).ok()).toBeTruthy();
  await open(page, `/reports?open=${report.id}`);
  await expect(page.getByText("Changed since issue 1")).toBeVisible();
  await expect(page.getByText(`Introduction, Fan bearings ${name}`)).toBeVisible();
  await expect(page.getByText("Other words.")).toBeVisible();

  await issues.getByRole("link", { name: "Issue 1" }).click();
  await expect(page).toHaveURL(/&issue=/);
  await expect(page.getByText("The first words.")).toBeVisible();
  await expect(page.getByRole("heading", { name: `Fan bearings ${name}` })).toBeVisible();
  await expect(page.locator(".report-head")).toContainText(/Issue 1/);
  await expect(page.locator(".report-head")).toContainText("Sent to the plant");
  // Who issued it, as that and not as an approval.
  await expect(page.getByText(/^Issued \d{1,2} \w{3} \d{4} by .+\. An issue keeps its own copy of the data.* It isn't an approval\.$/)).toBeVisible();
  await expectHealthy(page, problems, { label: "an issue", chart: true });
  expect(await askedWhilePressing(page)).toEqual([]);

  // Its own link, said to be to the issue; the report's, to the live report.
  await page.getByRole("button", { name: "Share", exact: true }).click();
  const share = page.getByRole("dialog", { name: new RegExp(`^Share — Fan review ${name}, issue 1$`) });
  await expect(share.getByText(/These links open issue 1, as it was on/)).toBeVisible();
  await expect(share.getByTestId("share-page-data")).toHaveText(/a life model's failure times, a dataset's rows/); // what a reader sees
  await share.getByRole("button", { name: "Create public link" }).click();
  const url = await share.getByLabel("Link URL").inputValue();
  await expect(share.locator(".pl-link")).toContainText("Issue 1");
  await share.getByRole("button", { name: "Done" }).click();
  await page.getByRole("link", { name: "‹ Back to the report" }).click();
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(page.getByRole("dialog").getByText(/These links open the live report/)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Done" }).click();

  await open(page, new URL(url).pathname);
  await expect(page.getByText("The first words.")).toBeVisible();
  await expect(page.locator(".report-head")).toContainText("Sent to the plant");
  await expectHealthy(page, problems, { label: "an issue's link", root: "#root", chart: true });
  expect(await askedWhilePressing(page)).toEqual([]);
  expect(problems).toEqual([]);

  // Everything shared: the link says which issue it opens. The list of reports, its last one.
  await open(page, "/reports");
  await expect(page.getByRole("row", { name: new RegExp(`Fan review ${name}, issue 1 Issue of a report`) })).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(`^Fan review ${name} .*Issue 1 · `) })).toBeVisible();

  // Deleted, its link ends; the report stays.
  await open(page, `/reports?open=${report.id}`);
  await issues.getByRole("button", { name: "Actions for issue 1" }).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await page.getByRole("button", { name: "Delete issue" }).click();
  await expect(issues).toHaveCount(0);
  expect((await request.get(`/api/public/${new URL(url).pathname.split("/").pop()}`)).status()).toBe(404);
});

test("what an issue keeps is said where a report is edited, shared and looked for, and where its items are deleted", async ({ page, request }) => {
  const name = tag();
  const { model, report } = await aReport(request, name);
  const march = `Fan review ${name}`;
  const edit = `/reports?open=${report.id}&edit=1`;
  const title = page.getByLabel("Title", { exact: true });

  // No link and no issue: only the report changes.
  await open(page, edit);
  await title.fill(`${march}, draft`);
  await expect(page.getByText("Save your changes to update the report.", { exact: true })).toBeVisible();

  // Share: Issue… is there, and what it makes is what's shared.
  await open(page, `/reports?open=${report.id}`);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Issue…" }).click();
  const issuing = page.getByRole("dialog", { name: "Issue this report" });
  await issuing.getByLabel("Note", { exact: true }).fill("Sent to the plant in March");
  await issuing.getByRole("button", { name: "Issue", exact: true }).click();
  const share = page.getByRole("dialog", { name: `Share — ${march}, issue 1` });
  await expect(share.getByText(/These links open issue 1, as it was on/)).toBeVisible();
  await share.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("region", { name: "Issues" }).getByRole("row", { name: /Issue 1 .*Sent to the plant in March/ })).toBeVisible();

  // Edited with only the issue out: the shared page isn't what changes.
  await open(page, edit);
  await title.fill(`Fan review ${name}, June`);
  await expect(page.getByText(/^Save your changes to update the report\. Issue 1 \(\d{1,2} \w{3} \d{4}\) doesn't change\.$/)).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText(/^Saved\. .* Issue 1 \(.*\) doesn't change\.$/)).toBeVisible();
  // With a live link too, both are said.
  await page.getByRole("button", { name: "Share", exact: true }).click();
  const live = page.getByRole("dialog", { name: `Share — Fan review ${name}, June` });
  await live.getByRole("button", { name: "Create public link" }).click();
  await expect(live.locator(".pl-link")).toContainText("Live report");
  await live.getByRole("button", { name: "Share issue 1…" }).click();
  await share.getByRole("button", { name: "Done" }).click();
  await title.fill(`Fan review ${name}, June again`);
  await expect(page.getByText(/^Save your changes to update the shared page\. Issue 1 \(.*\) doesn't change\.$/)).toBeVisible();

  // Found by the words it was sent under, which are said.
  await open(page, "/reports");
  const search = page.getByRole("searchbox", { name: "Search the reports…" });
  await search.fill("plant in march");
  await expect(page.getByRole("row", { name: new RegExp(`^Fan review ${name}, June .*Issue 1: ${march} · Sent to the plant in March`) })).toBeVisible();

  // The question before its model is deleted. It can be answered while that's still being looked up.
  let answer;
  const held = new Promise((go) => { answer = go; });
  await page.route("**/api/reports/issues/holding**", async (route) => { await held; await route.continue(); });
  await open(page, `/models/m/${model.id}`);
  await page.getByRole("button", { name: "More actions" }).click();
  await page.locator(".ovm-item", { hasText: /^Delete/ }).click();
  const ask = page.getByRole("alertdialog", { name: "Delete this model?" });
  await expect(ask.getByRole("button", { name: "Delete model" })).toBeEnabled();
  await expect(ask.getByText(/keeps its own copy/)).toHaveCount(0);
  answer();
  await expect(ask.getByText(`Issue 1 of “Fan review ${name}, June” keeps its own copy of what it shows.`)).toBeVisible();
  await ask.getByRole("button", { name: "Cancel" }).click();
});

test("in a read-only team, an issue's Delete is greyed and says why", async ({ page, request }) => {
  const { report } = await aReport(request, tag());
  const issue = await postOk(request, `/api/reports/${report.id}/issues`, { note: "" });
  // The app without sign-in has no teams: the server's answer for one whose owner's Pro has ended.
  const readOnly = { can_issue: false, can_delete: false, read_only: true, delete_blocked: "team_frozen" };
  await page.route(`**/api/reports/${report.id}/issues**`, async (route) => {
    const answer = await route.fetch();
    await route.fulfill({ response: answer, json: { ...(await answer.json()), ...readOnly } });
  });
  for (const at of ["", `&issue=${issue.id}`]) {
    await open(page, `/reports?open=${report.id}${at}`);
    await page.getByRole("button", { name: "Actions for issue 1" }).click();
    const del = page.getByRole("menuitem", { name: /^Delete…/ });
    await expect(del).toBeDisabled();
    await expect(page.getByText("The team owner's Pro plan has ended, so this team is read-only. Its issues can be deleted once it's renewed.")).toBeVisible();
    await page.keyboard.press("Escape");
  }
});

test("looking for approval or a version finds issuing a report, said as a copy", async ({ page }) => {
  await open(page, "/home");
  await page.getByRole("button", { name: "Search everything" }).click();
  const dialog = page.getByRole("dialog", { name: "Search" });
  for (const words of ["approve", "sign off", "version"]) {
    await dialog.getByRole("combobox", { name: "Search everything" }).fill(words);
    await expect(dialog.getByRole("option", { name: /^Issue a report A dated copy that doesn't change, to share or print\. No sign-off or acceptance is recorded, except on a failure report$/ })).toBeVisible();
  }
  await dialog.getByRole("option", { name: /^Issue a report/ }).click();
  await expect(page).toHaveURL(/\/reports$/);
});

test("the question before a report is deleted says how many issues go with it", async ({ page, problems, request }) => {
  const { report } = await aReport(request, tag());
  for (const note of ["", "Second"]) await postOk(request, `/api/reports/${report.id}/issues`, { note });
  await open(page, `/reports?open=${report.id}&edit=1`);
  await page.getByRole("button", { name: "Delete report…" }).click();
  await expect(page.getByText(/Its 2 issues are deleted with it/)).toBeVisible();
  await page.getByRole("button", { name: "Delete report", exact: true }).click();
  await expect(page).toHaveURL(/\/reports$/);
  expect((await request.get(`/api/reports/${report.id}/issues`)).status()).toBe(404);
  await expectHealthy(page, problems, { label: "/reports" });
});

// The same stored document backend/tests/test_reports.py opens: one of every kind of item, as an issue was saved
// on 23 December 2026. Code that can't draw it can't draw the issues people already have.
const KEPT = new URL("../../backend/tests/fixtures/report_issue_v1.json", import.meta.url);

test("an issue saved by an earlier version still draws, on the day and in the currency it was made", async ({ page, problems, request }) => {
  const { document: kept } = JSON.parse(readFileSync(KEPT, "utf8"));
  const artifact = JSON.parse(inflateSync(Buffer.from(kept.page, "base64")));
  // A link that's there, answered with the stored issue.
  const { report } = await aReport(request, tag());
  const { path, token } = await postOk(request, "/api/public-links", { collection: "reports", artifact_id: report.id });
  await page.clock.setFixedTime(new Date("2031-05-01T09:00:00Z"));
  await page.route(`**/api/public/${token}`, (route) => route.fulfill({ json: {
    collection: "report_issues", shared_by: "Smoke test", expires_at: null,
    artifact: { ...artifact, issue: { number: kept.number, date: kept.date, note: kept.note } } } }));
  await open(page, path);
  await expect(page.locator(".report-head")).toContainText(/Issue 1/);
  await expect(page.locator(".report-head")).toContainText("23 December 2026");
  await expect(page.locator(".report-section-head h2")).toHaveText(artifact.sections.map((s) => s.name));
  await expect(page.getByText(/isn't available|Something went wrong/)).toHaveCount(0);
  const text = await page.locator(".report").innerText();
  expect(text).toContain("Long-run cost (€)"); // its money and its clock, not the reader's
  expect(text).toContain("Last edited 24 Dec 2026, 06:43");
  expect(text).not.toMatch(/2031|\bago\b/);
  await expectHealthy(page, problems, { label: "a kept issue", root: "#root", chart: true });
  expect(await askedWhilePressing(page)).toEqual([]);
  expect(problems).toEqual([]);
});
