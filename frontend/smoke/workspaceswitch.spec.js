// Changing workspace (a team for each client): the open diagram gives way to the list, work not saved
// is asked about first, and the list of workspaces stays on the screen.
import { test, expect, open, postOk } from "./health.js";

test("one client's diagram doesn't stay on the screen under the next client's name", async ({ page, request }) => {
  const teams = [];
  for (const name of ["Workspace switch, long client name A", "Workspace switch, long client name B"]) {
    teams.push(await postOk(request, "/api/teams", { name }));
  }
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, "/home");
    const picker = page.locator(".nav-workspace-select");
    await picker.click();
    const list = page.getByRole("listbox");
    await expect(list).toBeVisible();
    const box = await list.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(1440);
    await page.getByRole("option", { name: teams[0].name }).click();
    await expect(picker).toContainText(teams[0].name);
    await expect(page).toHaveURL(/\/home$/);

    // A diagram started here, not saved.
    await page.goto("/systems/b");
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item").and(page.getByRole("button", { name: /^Component$/ })).click();
    await expect(page.locator(".react-flow__node").filter({ hasText: "Component 1" })).toHaveCount(1);
    await picker.click();
    await page.getByRole("option", { name: teams[1].name }).click();
    const ask = page.getByRole("alertdialog");
    await expect(ask).toBeVisible();
    await ask.getByRole("button", { name: /Cancel|Stay|Keep/ }).first().click();
    await expect(picker).toContainText(teams[0].name);
    await picker.click();
    await page.getByRole("option", { name: teams[1].name }).click();
    await ask.getByRole("button", { name: /Leave without/ }).click();
    await expect(page).toHaveURL(/\/systems\/rbds$/);
    await expect(picker).toContainText(teams[1].name);
  } finally {
    for (const t of teams) await request.delete(`/api/teams/${t.id}`);
  }
});
