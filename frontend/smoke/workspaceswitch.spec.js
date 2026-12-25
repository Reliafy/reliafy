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
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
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
    await expect(picker).toContainText(teams[1].name);
    await expect(page.locator(".react-flow__node").filter({ hasText: "Component 1" })).toHaveCount(0); // a blank one

    // A team has no samples: nothing waits for them.
    await page.goto("/models/new");
    await expect(page.getByText("Enter parameters")).toBeVisible();
    await expect(page.getByText("Try a sample dataset")).toHaveCount(0);

    // A saved one: the list it came from, in the other workspace.
    const skid = await request.post("/api/rbds", {
      headers: { "X-Workspace-Id": teams[1].id }, data: { name: "Client B skid", graph: { nodes: [], edges: [] } },
    });
    await page.goto(`/systems/b/${(await skid.json()).id}`);
    await expect(page.getByRole("heading", { name: "Client B skid" })).toBeVisible();
    await picker.click();
    await page.getByRole("option", { name: teams[0].name }).click();
    await expect(page).toHaveURL(/\/systems\/rbds$/);
    await expect(picker).toContainText(teams[0].name);
    await expect(page.getByText("Client B skid")).toHaveCount(0);
  } finally {
    for (const t of teams) await request.delete(`/api/teams/${t.id}`);
  }
});
