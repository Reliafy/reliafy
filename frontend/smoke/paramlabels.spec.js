// Parameters on model pages are labelled by meaning, never by SurPyval's own names: a wear
// process's block table (Data tab) and a condition and life model's "Every parameter" table, plus
// the "How it was fitted" sentence reading as words with spaces between them.
import { test, expect, open, expectHealthy } from "./health.js";
import { MODEL_KINDS, kindUrl } from "./modelKinds.js";

const kind = (slug) => MODEL_KINDS.find((k) => k.slug === slug);
const RAW = /^(kind|process|alpha|beta|mu|sigma|threshold|y0|unit|level_unit|[abc]|sd_\w+|corr_\w+|\w+_effect)$/;

test("wear process: the block table labels every row by meaning", async ({ page, request, problems }) => {
  await open(page, `${await kindUrl(request, kind("wear-process"))}?tab=data`);
  const card = page.getByRole("region", { name: "As a block diagram’s wear block" });
  await expect(card.locator("td").first()).toBeVisible();
  const labels = await card.locator("table.mini-table tr td:first-child").allTextContents();
  expect(labels).toContain("How it wears");
  expect(labels).toContain("Shape α (per hour)");
  expect(labels).toContain("Rate β (per mm)");
  expect(labels).toContain("Wear limit");
  for (const l of labels) expect(l.trim()).not.toMatch(RAW);
  await expectHealthy(page, problems);
});

test("condition and life: every parameter in plain words, the fit note spaced", async ({ page, request, problems }) => {
  await open(page, `${await kindUrl(request, kind("condition-life"))}?tab=data`);
  await expect(page.locator("table.joint-params td").first()).toBeVisible();
  const names = await page.locator("table.joint-params tbody tr:not(.joint-part) td:first-child").allTextContents();
  expect(names.length).toBeGreaterThan(3);
  expect(names).toContain("Starting level a");
  expect(names.some((n) => n.startsWith("Scale η"))).toBe(true);
  for (const n of names) expect(n.trim()).not.toMatch(RAW);
  await expect(page.locator("table.joint-params code")).toHaveCount(0);
  const note = page.getByText(/^The reading follows /);
  await expect(note).toBeVisible();
  await expect(note).not.toHaveText(/value(and|the)\b|\S{2,}and the covariates/);
  await expectHealthy(page, problems);
});
