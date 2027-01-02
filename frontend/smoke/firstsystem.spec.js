// A first system, start to finish on a new diagram: the block's life asked for as it's added, Enter
// calculating, the chart's marker staying with the answer on show, and Share saving what isn't saved yet.
import { test, expect, open, expectHealthy } from "./health.js";

test("two pumps in parallel: added, given a life, calculated with Enter and shared, from one unsaved diagram", async ({ page, problems, request }) => {
  await open(page, "/systems/b");
  // Nothing drawn yet: nothing to share.
  await expect(page.getByRole("button", { name: "Share", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item", { hasText: /^Parallel \(n/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Add block" }).click();
  // Straight on to the pumps' name and life: no double-click on the block first.
  await dialog.getByLabel("Block name").fill("Pump");
  await dialog.getByLabel(/^Mean life/).first().fill("5000");
  await dialog.getByRole("button", { name: "Save block" }).click();
  await expect(page.locator(".react-flow__node", { hasText: "Pump" })).toContainText("either is enough");
  // The next part from the keyboard alone: its stand-in name typed over, Enter to save.
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item", { hasText: /^Component/ }).click();
  await expect(dialog.getByLabel("Block name")).toBeFocused();
  await page.keyboard.type("Valve");
  await dialog.getByLabel(/^Mean life/).first().fill("1000000000");
  await expect(dialog.getByRole("button", { name: "Save block" })).toBeEnabled();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".react-flow__node", { hasText: "Valve" })).toBeFocused();
  // A third left empty with Escape: the keyboard is on the block, and Delete takes it away.
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item", { hasText: /^Component/ }).click();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(".react-flow__node", { hasText: "No failure data" })).toBeFocused();
  await page.keyboard.press("Delete");
  await expect(page.locator(".react-flow__node", { hasText: "No failure data" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Calculator" }).click();
  const time = page.getByLabel(/^Running time/).first();
  await time.fill("1000");
  await time.press("Enter");
  // 1 − (1 − e^(−0.2))² = 96.71%
  const answer = page.locator(".rbd-key-figures").first();
  await expect(answer).toContainText("Reliability over the first 1,000", { timeout: 30_000 });
  await expect(answer).toContainText("96.71");
  await expect(answer).toContainText("with no repairs");
  await expect(page.getByText("Nothing is repaired: a block that fails stays failed.")).toBeVisible();
  // One pump alone, e^(−0.2), beside the pair: where the answer comes from.
  await expect(page.getByRole("region", { name: "Parts in series" }).getByRole("row", { name: /^Pump/ })).toContainText(/1 of 2\s*81\.87%\s*96\.71%/);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(dialog).toContainText("Save the RBD to share it");
  await dialog.getByLabel("Name").fill("Two pumps, shared from new");
  await dialog.getByRole("button", { name: "Save and share" }).click();
  // The Share box, on the saved diagram, with nothing else to press.
  await expect(dialog.getByRole("button", { name: "Create public link" })).toBeVisible();
  await expect(page).toHaveURL(/\/systems\/b\/[^/]+$/);
  const id = new URL(page.url()).pathname.split("/").pop();
  await expectHealthy(page, problems, { label: "a first system" });
  await request.delete(`/api/rbds/${id}`);
});

// On a phone what's above the canvas (a notice, the setup bar) takes from its height after the diagram is
// fitted: the diagram is fitted again, so a new one's In node isn't left under the zoom buttons.
test("a new diagram on a phone stays clear of the zoom buttons when its canvas gets shorter", async ({ page }) => {
  await page.setViewportSize({ width: 400, height: 1000 });
  await open(page, "/systems/b");
  const node = page.locator(".react-flow__node-input").first();
  await expect(node).toBeVisible();
  await page.waitForTimeout(500);
  await page.setViewportSize({ width: 400, height: 800 });
  await expect.poll(async () => {
    const buttons = await page.locator(".rbd-builder .react-flow__controls").boundingBox();
    const at = await node.boundingBox();
    return at.y + at.height <= buttons.y;
  }).toBe(true);
});
