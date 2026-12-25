// Strategy › Test planning: every tab computes a plan and draws it, and the
// old Demonstration test address lands on the Demonstration tab with its
// query string. (The pages themselves are opened by pages.spec.js.)
import { test, expect, open, expectHealthy, DEPLOYED } from "./health.js";

test("the old demonstration-test address opens the Demonstration tab, keeping its requirement", async ({ page, problems }) => {
  await open(page, "/strategy/demonstration-test?b=10&life=1000&conf=90&unit=hours");
  await expect(page).toHaveURL(/\/strategy\/test-planning\?b=10&life=1000&conf=90&unit=hours$/);
  await expect(page.getByRole("tab", { name: "Demonstration" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByLabel("B-life (% failed)")).toHaveValue("10");
  await expectHealthy(page, problems, { label: "redirected demonstration test" });
});

test("Demonstration: an MTBF test that stops at a failure", async ({ page, problems }) => {
  await open(page, "/strategy/test-planning");
  await page.getByRole("radio", { name: "MTBF (constant rate)" }).click();
  await page.getByRole("radio", { name: "At the last failure allowed" }).click();
  await page.getByLabel("Failures allowed").fill("2");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(page.getByText(/Run to failure number/).first()).toBeVisible({ timeout: 20_000 });
  await expectHealthy(page, problems, { label: "failure-terminated test", chart: true });
});

// 45 units with one failure: 91.6% shown at 90%, and 66.5% confidence in a 95% target.
test("Demonstration: each option's total test time, and a plan's figures carried into the finished test", async ({ page, problems }) => {
  await open(page, "/strategy/test-planning");
  // A finished test read on its own starts with no target; back on the plan the example is there again.
  await page.getByRole("radio", { name: "Read a finished test" }).click();
  await expect(page.getByLabel("Target reliability", { exact: true })).toHaveValue("");
  await page.getByRole("radio", { name: "Plan it" }).click();
  await expect(page.getByLabel("Target reliability", { exact: true })).toHaveValue("95");
  await page.getByLabel("Mission time", { exact: true }).fill("5000");
  await page.getByLabel("Test length per unit (× mission)").fill("1.5");
  await page.getByLabel("Weibull shape β").fill("2");
  await page.getByRole("button", { name: "Calculate" }).click();
  await page.getByText("Details", { exact: true }).first().click();
  const plan = page.locator("tr.is-selected").first();
  await expect(plan).toContainText("20 · 150,000 hours", { timeout: 20_000 });
  await page.getByRole("radio", { name: "Read a finished test" }).click();
  await expect(page.getByText("Filled in from your plan: check the units tested and the test length")).toBeVisible();
  await expectHealthy(page, problems, { label: "demonstration plan", chart: true });
});

test("Demonstration: a finished test read back, saved, and opened again to change", async ({ page, problems }) => {
  await open(page, "/strategy/test-planning");
  await page.getByRole("radio", { name: "Read a finished test" }).click();
  await page.getByLabel("Units tested").fill("45");
  await page.getByLabel("Failures seen").fill("1");
  await page.getByLabel("Target reliability", { exact: true }).fill("95");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  const answer = page.getByTestId("plan-answer");
  await expect(answer).toContainText("≥ 91.6%", { timeout: 20_000 });
  await expect(answer).toContainText("66.5%");
  await expect(answer).toContainText("Not met");
  await expect(answer).toContainText("More units to reach it, none failing: 32 (77 in all)");
  await expectHealthy(page, problems, { label: "finished test", chart: true });

  // A changed input marks the answer until it is calculated again.
  await page.getByLabel("Failures seen").fill("0");
  await expect(page.getByText("Inputs changed: Calculate again to update this answer.")).toBeVisible();
  await page.getByRole("button", { name: "Calculate again" }).click();
  await expect(answer).toContainText("≥ 95.0%");
  await expect(page.getByText(/Inputs changed/)).toHaveCount(0);

  if (DEPLOYED) return;
  const id = await page.evaluate(async () => {
    const r = await fetch("/api/strategy/analyses", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Smoke finished test", kind: "demonstration_test",
        inputs: { finished: true, method: "mtbf", mtbf: 500, confidence: 0.9, test_time: 1945, failures: 2, unit: "hours" } }) });
    return (await r.json()).id;
  });
  await open(page, `/strategy/analyses/${id}`);
  await expect(page.getByText("1,945 hours").first()).toBeVisible();
  await page.getByRole("link", { name: /Open in Test planning/ }).click();
  await expect(page.getByLabel("Total test time, all units")).toHaveValue("1945");
  await expect(page.getByTestId("plan-answer")).toContainText("≥ 365 hours");
  await expectHealthy(page, problems, { label: "saved test opened again" });
});

const TABS = [
  ["Sequential test", "/strategy/test-planning/sequential", /Good design, on average/],
  ["Life test", "/strategy/test-planning/life", /Precision/],
  ["Accelerated test", "/strategy/test-planning/accelerated", /Lowest stress/],
  ["Comparison", "/strategy/test-planning/comparison", /Operating time after|Failures needed/],
];

for (const [tab, path, answer] of TABS) {
  test(`${tab}: computes a plan and draws it`, async ({ page, problems }) => {
    await open(page, "/strategy/test-planning");
    await page.getByRole("tab", { name: tab }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    // Tabs stay mounted once visited (#822): wait for this tab's render, or Calculate can
    // resolve to the Demonstration tab's button just before it is hidden.
    await expect(page.getByRole("tab", { name: tab })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("button", { name: "Calculate", exact: true }).click();
    await expect(page.locator(".result-summary:visible").first()).toContainText(answer, { timeout: 30_000 });
    await expectHealthy(page, problems, { label: `${tab} plan`, chart: true });
  });
}

test("Life test: the simulation check runs (billing is off locally)", async ({ page, problems }) => {
  await open(page, "/strategy/test-planning/life");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await page.getByRole("button", { name: /^Simulate this test/ }).click();
  await expect(page.locator(".tp-sim-out")).toContainText(/Simulated tests/, { timeout: 60_000 });
  await expectHealthy(page, problems, { label: "life test simulation", chart: true });
});

// Percentage fields (the 18 Oct UX review): typed as a percentage, checked in
// percent before anything is computed, and a value of 1 or less questioned
// ("Did you mean 99%?") instead of taken as a tiny percentage. Plus the
// workspace's currency symbol on the Strategy tools' costs.
test("Test planning: 150% gets a message in percent and Calculate waits", async ({ page, problems }) => {
  await open(page, "/strategy/test-planning");
  await page.getByLabel("Target reliability").fill("150");
  await expect(page.getByText("Enter a percentage above 0 and below 100, e.g. 95.")).toBeVisible();
  await expect(page.getByText(/between 0 and 1\b/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Calculate", exact: true })).toBeDisabled();
  await page.getByLabel("Target reliability").fill("95");
  await expect(page.getByRole("button", { name: "Calculate", exact: true })).toBeEnabled();
  await expectHealthy(page, problems, { label: "test planning percent check" });
});

test("Failure finding: 0.99 asks 'Did you mean 99%?' and computes only once answered", async ({ page, problems }) => {
  await open(page, "/strategy/failure-finding");
  // The page opens on "Saved model" with none chosen: pick the sample, which has a mean life.
  await page.getByRole("combobox", { name: /: saved model$/ }).click();
  await page.getByRole("option", { name: /^Bearing life — Weibull/ }).click();
  const field = page.getByLabel("Target availability");
  await field.fill("0.99");
  await expect(page.getByText("Did you mean 99%?")).toBeVisible();
  await expect(page.getByRole("button", { name: "Calculate", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Use 99%" }).click();
  await expect(field).toHaveValue("99");
  await expect(page.getByRole("button", { name: "Calculate", exact: true })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await expect(page.locator(".result-summary .stat .k").first()).toContainText("99%", { timeout: 20_000 });
  // Keeping the small value is a choice, said with the % sign.
  await field.fill("0.99");
  await page.getByRole("button", { name: "Keep 0.99%" }).click();
  await expect(field).toHaveValue("0.99%");
  // The answer on show was for 99%: the run button says so.
  await expect(page.getByRole("button", { name: "Calculate again", exact: true })).toBeEnabled();
  await expectHealthy(page, problems, { label: "failure finding percent check" });
});

test("Settings: the currency symbol labels replacement costs", async ({ page, problems }) => {
  test.skip(DEPLOYED, "writes a setting");
  await open(page, "/settings");
  // The Currency card's own form (Settings has other Save buttons).
  const form = page.locator("form").filter({ has: page.getByLabel("Currency symbol") });
  await form.getByLabel("Currency symbol").fill("€");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByText("Saved.")).toBeVisible();
  await open(page, "/strategy/replacement");
  await expect(page.getByText("Planned replacement cost (€)")).toBeVisible();
  await open(page, "/settings");
  await form.getByLabel("Currency symbol").fill("$");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByText("Saved.")).toBeVisible();
  await expectHealthy(page, problems, { label: "currency symbol" });
});

// The interval in use now, priced beside the optimum. By hand: Weibull 1,370.5 h, 1.86, $300 planned and
// $2,400 a failure: the lowest cost rate is $1.26 an hour at 530 h; at 1,000 h it is $1.43, 14% above it.
test("Replacement: the interval in use now is priced, marked on the curve and saved", async ({ page, problems }) => {
  await open(page, "/strategy/replacement");
  await page.getByRole("radio", { name: "Type parameters" }).click();
  await page.getByLabel(/Scale η/).fill("1370.5");
  await page.getByLabel(/Shape β/).fill("1.86");
  await page.getByRole("textbox", { name: "Unit of the model's times" }).fill("hours");
  await page.getByLabel(/^Planned replacement cost/).fill("300");
  await page.getByLabel(/^Unplanned \(failure\) cost/).fill("2400");
  const calculate = page.getByRole("button", { name: "Calculate", exact: true });
  await calculate.click();
  const result = page.locator(".result-summary:visible").first();
  await expect(result).toContainText(/Optimal replacement age\s*530 hours/, { timeout: 20_000 });
  await expect(result).not.toContainText("now");
  await page.getByRole("spinbutton", { name: "Interval now" }).fill("1000");
  await page.getByRole("button", { name: "Calculate again" }).click();
  // Either symbol: the currency test above, which can run beside this one, switches the account to € for a moment.
  await expect(result).toContainText(/Cost rate now vs the optimum\s*\+14%\s*[$€]1\.43 per hour at 1,000 hours/);
  await expect(page.locator(".js-plotly-plot:visible").first()).toContainText("Now 1,000");
  await expectHealthy(page, problems, { label: "replacement with the interval now", chart: true });
  // Saved, it reads back with its interval, and the tool opens again with it.
  await page.getByRole("button", { name: "Save analysis" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("link", { name: "Open analysis" }).click();
  await expect(page.getByText("Interval now").first()).toBeVisible();
  await expect(page.getByText("Cost rate now vs the optimum").first()).toBeVisible();
  await expectHealthy(page, problems, { label: "saved replacement with the interval now", chart: true });
});
