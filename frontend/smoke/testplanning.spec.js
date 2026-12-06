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
