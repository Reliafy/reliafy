// RBDs: every tab of every sample diagram, a calculation, and the importers
// (BlockSim, Open-PSA, Galileo, Excel) through the RBDs page's Import button.
import { autoLayoutNodes } from "../src/features/rbd/editor/autoLayout.js";
import { existsSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose, expectChosen } from "./select.js";

const fixture = (name) => fileURLToPath(new URL(`fixtures/${name}`, import.meta.url));

test("every tab of every sample RBD", async ({ page, request, problems }) => {
  const { rbds } = await (await request.get("/api/rbds")).json();
  const samples = rbds.filter((r) => r.is_sample);
  expect(samples.length).toBeGreaterThan(0);
  for (const rbd of samples) {
    await open(page, `/systems/b/${rbd.id}`);
    const tablist = page.getByRole("tablist", { name: "Diagram views" });
    const names = await tablist.getByRole("tab").allInnerTexts();
    expect(names.length, `${rbd.id}: no tabs`).toBeGreaterThan(1);
    for (const name of names) {
      await test.step(`${rbd.id} › ${name}`, async () => {
        const tab = tablist.getByRole("tab", { name, exact: true });
        await tab.click();
        await expect(tab).toHaveAttribute("aria-selected", "true");
        await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
        await expectHealthy(page, problems, { label: `${rbd.id} › ${name}` });
      });
    }
  }
});

test("calculate a sample RBD", async ({ page, problems }) => {
  await open(page, "/systems/b/sample-rbd-pump-station");
  await page.getByRole("tab", { name: "Calculator" }).click();
  await page.locator('[data-wt="rbd-calculate"]').click();
  const panel = page.locator(".rbd-calc-panel").first();
  // The tables under the answer are folded, each with its own answer on the line, and stay as left.
  const sets = panel.getByRole("button", { name: /Path sets and cut sets/ });
  await expect(sets).toContainText("2 path sets, 2 cut sets · Single point of failure: PLC controller", { timeout: 30_000 });
  await expect(panel.getByRole("button", { name: /Importance at/ })).toContainText("Most to gain: PLC controller");
  await expect(panel.locator(".rbd-importance table")).toHaveCount(0);
  await sets.click();
  await expect(panel.getByText("Minimal cut sets")).toBeVisible();
  await page.locator('[data-wt="rbd-calculate"]').click();
  await expect(panel.getByText("Minimal cut sets")).toBeVisible();
  await expect(panel.getByText(/MTTF/).first()).toBeVisible();
  await expectHealthy(page, problems, { label: "calculated RBD", chart: true });
});

// The BlockSim examples are ReliaSoft's copyright, so they aren't in the
// repository: backend/scripts/fetch_rbd_import_fixtures.py downloads them.
const BLOCKSIM_DIR = fileURLToPath(new URL("../../backend/tests/fixtures/external/blocksim/", import.meta.url));
const blocksim = () => {
  const files = existsSync(BLOCKSIM_DIR) ? readdirSync(BLOCKSIM_DIR).filter((f) => /\.(rsgz|rsr)\d+$|\.rsrp$/.test(f)) : [];
  const file = files.includes("blocksim_example1_V20.rsgz20") ? "blocksim_example1_V20.rsgz20" : files[0];
  return file && BLOCKSIM_DIR + file;
};

const IMPORTS = [
  { format: "Galileo", file: () => fixture("pump-train.dft"), blocks: 4 },
  { format: "Open-PSA", file: () => fixture("cooling.xml"), blocks: 5 },
  { format: "Excel", file: null, blocks: 2 }, // the template the app offers
  { format: "BlockSim", file: blocksim, blocks: 2 },
];

for (const { format, file, blocks } of IMPORTS) {
  test(`import an RBD from ${format}`, async ({ page, request, problems }) => {
    let upload;
    if (file) {
      upload = file();
      test.skip(!upload, "No BlockSim example here: run backend/scripts/fetch_rbd_import_fixtures.py");
    } else {
      const res = await request.get("/api/rbds/import/template.xlsx");
      expect(res.ok()).toBeTruthy();
      upload = { name: "reliafy-rbd-template.xlsx", mimeType: "application/octet-stream", buffer: await res.body() };
    }
    await open(page, "/systems/rbds");
    await page.locator('input[type="file"]').setInputFiles(upload);
    await page.waitForURL(/\/systems\/b$/, { timeout: 30_000 });
    await expect(page.locator(".react-flow__node").nth(blocks - 1)).toBeVisible();
    await expectHealthy(page, problems, { label: `${format} import` });
  });
}

test("import a line of standby groups: the repair times given are kept, and the note goes once it's Repairable", async ({ page }) => {
  await open(page, "/systems/rbds");
  await page.locator('input[type="file"]').setInputFiles(fixture("standby-line.xlsx"));
  await page.waitForURL(/\/systems\/b$/, { timeout: 30_000 });
  const note = page.locator(".rbd-import-note");
  await expect(note).toContainText("not every block has a repair time (missing: “Gearboxes”). The times given are kept");
  const pumps = page.locator(".react-flow__node").filter({ hasText: "Pumps" });
  // The counts are what's changed from run to run: they aren't cut off by the block's width.
  await expect(pumps).toContainText("4 running + 3 spares");
  await page.getByRole("button", { name: /Non-repairable/ }).click();
  await page.getByRole("radio", { name: "Repairable", exact: true }).click();
  await expect(pumps).toContainText("MTTR 720 h");
  // With its repair line too, the box grows: no line of any group is squeezed, or cut at the end.
  await expect.poll(() => page.locator(".rbd-standby").locator(".rbd-block-sub, .rbd-block-model").evaluateAll((lines) => lines
    .filter((el) => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth).map((el) => el.textContent))).toEqual([]);
  await expect(page.locator(".react-flow__node").filter({ hasText: "Gearboxes" })).toContainText("No repair time");
  await expect(note).toContainText("Imported from Excel");
  await expect(note).not.toContainText("Imported as non-repairable");
});

// Full screen: the toolbar and canvas cover the screen, and every dialog,
// list and menu opened there shows inside it (they render in a portal, which
// would otherwise be hidden behind the full-screen part).
const inFull = (page, selector) =>
  page.evaluate((sel) => {
    const full = document.querySelector(".rbd-builder.is-full");
    const el = document.querySelector(sel);
    return !!(full && el && full.contains(el));
  }, selector);
const nativeFull = (page) => page.evaluate(() => document.fullscreenElement?.classList.contains("rbd-builder") ?? false);
const noFullscreenApi = () => {
  for (const k of ["requestFullscreen", "webkitRequestFullscreen"]) {
    delete Element.prototype[k];
    delete HTMLElement.prototype[k];
  }
  for (const k of ["exitFullscreen", "webkitExitFullscreen"]) delete Document.prototype[k];
};
// A new block opens its own dialog: Escape leaves it empty, as someone sketching would.
const leaveEmpty = async (page) => {
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
};
const addComponent = async (page) => {
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item").and(page.getByRole("button", { name: "Component", exact: true })).click();
  await leaveEmpty(page);
};

test("full screen: edit, open dialogs and save without leaving it", async ({ page, problems }) => {
  await open(page, "/systems/b");
  const nodes = page.locator(".react-flow__node");
  await expect(nodes.first()).toBeVisible(); // counted once drawn
  const before = await nodes.count();
  await addComponent(page); // made before entering: still there after
  await expect(nodes).toHaveCount(before + 1);

  // Full screen is in the toolbar, its icon with the words as its name.
  const toggle = page.locator(".rbd-toolbar").getByRole("button", { name: "Full screen", exact: true });
  await expect(toggle).toHaveAttribute("title", "Full screen (F)");
  await toggle.click();
  await expect.poll(() => nativeFull(page)).toBe(true);
  await expect(page.getByRole("button", { name: "Exit full screen" })).toBeVisible();
  await expect(page.locator(".rbd-save-status")).toContainText("Not saved yet");
  const box = await page.locator(".rbd-builder").boundingBox();
  expect(box.width).toBe(1280);
  expect(box.height).toBe(900);

  // Add a block and open its dialog, with a dropdown in it, inside full screen.
  await addComponent(page);
  await expect(nodes).toHaveCount(before + 2);
  await nodes.filter({ hasText: "Component 2" }).dblclick();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await inFull(page, ".overlay")).toBe(true);
  await page.getByRole("dialog").getByRole("combobox").first().click();
  await expect(page.getByRole("listbox")).toBeVisible();
  expect(await inFull(page, ".sel-menu")).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // The diagram's settings, a popover off the toolbar, open inside full screen.
  await page.getByRole("button", { name: /^Diagram settings/ }).click();
  const settings = page.getByRole("dialog", { name: "Diagram settings" });
  await expect(settings).toBeVisible();
  expect(await inFull(page, ".rbd-settings-pop")).toBe(true);
  await settings.getByRole("radio", { name: /Non-repairable/ }).click();
  await page.keyboard.press("Escape");
  await expect(settings).toBeHidden();

  // Save: the name dialog shows, and the first save keeps full screen and the canvas.
  // Not saved yet: one Save… button; once saved, autosave keeps each change.
  await page.getByRole("button", { name: "Save…", exact: true }).click(); // the first save asks for a name
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  expect(await inFull(page, ".overlay")).toBe(true);
  await dialog.locator("input").first().fill("Full screen smoke");
  await dialog.locator("input").first().press("Enter");
  await page.waitForURL(/\/systems\/b\/[\w-]+$/);
  await expect(page.locator(".rbd-save-status")).toContainText("Saved");
  await expect.poll(() => nativeFull(page)).toBe(true);
  await expect(nodes).toHaveCount(before + 2);
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await addComponent(page);
  await expect(page.locator(".rbd-save-status")).toContainText("Saved", { timeout: 10_000 });
  await expect(page.getByRole("button", { name: /^Save/ })).toHaveCount(0); // autosave: no Save button

  // Out again: the browser's full screen ends, focus is back on the button,
  // and every block is still there.
  await page.getByRole("button", { name: "Exit full screen" }).click();
  await expect.poll(() => nativeFull(page)).toBe(false);
  await expect(page.locator(".rbd-builder.is-full")).toHaveCount(0);
  await expect(toggle).toBeFocused();
  await expect(nodes).toHaveCount(before + 3);
  await expect(page.locator(".portal-host")).toHaveCount(1);
  expect(await page.evaluate(() => document.querySelector(".portal-host").parentElement === document.body)).toBe(true);
  // F goes in and out too (the browser's own exit is picked up the same way).
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await page.keyboard.press("f");
  await expect.poll(() => nativeFull(page)).toBe(true);
  await page.evaluate(() => document.exitFullscreen());
  await expect(page.locator(".rbd-builder.is-full")).toHaveCount(0);
  await expectHealthy(page, problems, { label: "full screen" });
});

// Autosave: a saved diagram keeps each change by itself; Undo and Redo step back and forward
// (and the step back is saved too). Off (⋯ › Autosave), Save is back and leaving asks first.
test("autosave keeps each change, Undo takes it back, and off it asks before leaving", async ({ page, request, problems }) => {
  await open(page, "/systems/b");
  const nodes = page.locator(".react-flow__node");
  const status = page.locator(".rbd-save-status");
  await addComponent(page);
  await expect(status).toContainText("Not saved yet");
  await page.getByRole("button", { name: "Save…", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("input").first().fill(`Autosave smoke ${Date.now()}`);
  await dialog.locator("input").first().press("Enter");
  await page.waitForURL(/\/systems\/b\/[\w-]+$/);
  const id = page.url().split("/").pop();
  const blocksSaved = async () => ((await (await request.get(`/api/rbds/${id}`)).json()).graph.nodes || []).length;
  const opened = await blocksSaved();
  await expect(status).toContainText("Saved");

  // A change saves itself.
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await addComponent(page);
  await expect.poll(blocksSaved, { timeout: 10_000 }).toBe(opened + 1);
  await expect(status).toContainText("Saved");

  // Undo (Ctrl+Z) takes it back, and that is saved too; Redo puts it back.
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await page.keyboard.press("ControlOrMeta+z");
  await expect(nodes).toHaveCount(opened);
  await expect.poll(blocksSaved, { timeout: 10_000 }).toBe(opened);
  await page.getByRole("button", { name: "Redo" }).click();
  await expect(nodes).toHaveCount(opened + 1);
  await expect.poll(blocksSaved, { timeout: 10_000 }).toBe(opened + 1);

  // Off: Save is back, the status says what's unsaved, and a link away asks first.
  // (The diagram's own menu: the side menu has a More too.)
  await page.getByRole("main").getByRole("button", { name: "More", exact: true }).click();
  // How to keep this one as it was, since every change is written over it.
  await expect(page.getByRole("button", { name: "Save as new… Keeps this one as it was last saved. You carry on in the copy." })).toBeVisible();
  await page.getByRole("menuitemcheckbox", { name: /Autosave/ }).click();
  try {
    await addComponent(page);
    await expect(status).toContainText("Unsaved changes");
    await page.waitForTimeout(2000);
    expect(await blocksSaved()).toBe(opened + 1); // not saved by itself
    await page.getByRole("link", { name: "Home" }).first().click();
    const ask = page.getByRole("alertdialog").or(page.getByRole("dialog")).filter({ hasText: "Leave without saving?" });
    await expect(ask).toBeVisible();
    await ask.getByRole("button", { name: "Stay" }).click();
    await expect(page).toHaveURL(new RegExp(`/systems/b/${id}$`));
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(status).toContainText("Saved");
    expect(await blocksSaved()).toBe(opened + 2);
    // Saved from the question itself, then on to the page asked for.
    await addComponent(page);
    await expect(status).toContainText("Unsaved changes");
    await page.getByRole("link", { name: "Home" }).first().click();
    await ask.getByRole("button", { name: "Save and leave" }).click();
    await expect(page).toHaveURL(/\/home$/);
    expect(await blocksSaved()).toBe(opened + 3);
  } finally {
    // The preference is the account's: put it back for the other tests.
    await request.put("/api/me/editor-preferences", { data: { autosave: true } });
  }
  await expectHealthy(page, problems, { label: "autosave and undo" });
});

test("full screen without the browser's Fullscreen API (iPhone): covers the page", async ({ page, problems }) => {
  await page.addInitScript(noFullscreenApi);
  await open(page, "/systems/b/sample-rbd-pump-station");
  const nodes = page.locator(".react-flow__node");
  await expect(nodes.first()).toBeVisible();
  const count = await nodes.count();
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await page.keyboard.press("F");
  const builder = page.locator(".rbd-builder.is-full");
  await expect(builder).toBeVisible();
  expect(await nativeFull(page)).toBe(false);
  await expect(page.locator("html.full-screen-lock")).toHaveCount(1);
  const box = await builder.boundingBox();
  expect([box.x, box.y, box.width, box.height]).toEqual([0, 0, 1280, 900]);
  await expect(page.locator(".rbd-save-status")).toContainText("Read only");

  // Escape closes the dialog first, then leaves full screen.
  await addComponent(page);
  await expect(nodes).toHaveCount(count + 1);
  await nodes.filter({ hasText: "Component" }).last().dblclick();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await inFull(page, ".overlay")).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(builder).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".rbd-builder.is-full")).toHaveCount(0);
  await expect(page.locator("html.full-screen-lock")).toHaveCount(0);
  await expect(nodes).toHaveCount(count + 1);
  // ...and the button.
  await page.getByRole("button", { name: "Full screen", exact: true }).click();
  await expect(builder).toBeVisible();
  await page.getByRole("button", { name: "Exit full screen" }).click();
  await expect(page.locator(".rbd-builder.is-full")).toHaveCount(0);
  await expectHealthy(page, problems, { label: "full screen fallback" });
});

test("full screen on a phone (400 px): no sideways scroll, big enough to tap", async ({ page, problems }) => {
  await page.setViewportSize({ width: 400, height: 860 });
  await page.addInitScript(noFullscreenApi);
  await open(page, "/systems/b/sample-rbd-pump-station");
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  // One row on a phone: Full screen is in ⋯, the status and the check are icons (named in words).
  const bar = page.locator(".rbd-toolbar");
  await expect(bar.getByRole("button", { name: "Full screen", exact: true })).toBeHidden();
  await expect(bar.getByRole("button", { name: "Add block" })).toBeVisible();
  await expect(bar.locator(".rbd-save-status")).toHaveAttribute("title", /./);
  await expect(bar.locator(".rbd-save-text")).toBeAttached();
  await expect(bar.getByRole("button", { name: /Diagram valid|problem|warning|Nothing to check|Not connected/ })).toBeVisible({ timeout: 15_000 });
  const tops = await bar.locator(":scope > div > *:visible").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().top)));
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(40); // one row
  const more = bar.getByRole("button", { name: "More", exact: true });
  expect((await more.boundingBox()).height).toBeGreaterThanOrEqual(40);
  await more.click();
  await page.getByRole("button", { name: "Full screen", exact: true }).click();
  await expect(page.locator(".rbd-builder.is-full")).toBeVisible();
  const exit = page.getByRole("button", { name: "Exit full screen" });
  await expect(exit).toBeVisible();
  const size = await exit.boundingBox();
  expect(size.height).toBeGreaterThanOrEqual(40);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await addComponent(page);
  await page.locator(".react-flow__node").filter({ hasText: "Component" }).last().dblclick();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await exit.click();
  await expect(page.locator(".rbd-builder.is-full")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "More", exact: true })).toBeFocused();
  await expectHealthy(page, problems, { label: "full screen at 400 px" });
});

// A mistyped or old diagram link says so, rather than opening a blank builder
// that looks like a lost diagram.
test("an unknown diagram id says it isn't there", async ({ page }) => {
  await open(page, "/systems/b/no-such-diagram");
  await expect(page.getByRole("heading", { name: "Diagram not found" })).toBeVisible();
  await expect(page.getByRole("link", { name: "See your RBDs" })).toBeVisible();
});

// On a phone a sample diagram fits the canvas on load: no block starts off
// either edge.
test("a sample diagram fits a phone's canvas", async ({ page }) => {
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, "/systems/b/sample-rbd-instrument-air-design");
  const pane = page.locator(".react-flow").first();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.waitForTimeout(800); // the fit animates (300 ms)
  const box = await pane.boundingBox();
  const nodes = await page.locator(".react-flow__node").evaluateAll((els) => els.map((e) => {
    const r = e.getBoundingClientRect();
    return [r.left, r.right];
  }));
  expect(nodes.length).toBeGreaterThan(3);
  for (const [l, r] of nodes) {
    expect(l).toBeGreaterThanOrEqual(box.x - 2);
    expect(r).toBeLessThanOrEqual(box.x + box.width + 2);
  }
});

// Five substations on a ring with a tie line: two of them connected, all of them, and three of them.
test("a network asks whether two points, every point or some of them stay connected", async ({ page, request, problems }) => {
  const at = [[200, 40], [520, 0], [760, 140], [620, 320], [300, 320]];
  const nodes = [
    { id: "input", type: "input", position: { x: 0, y: 150 }, data: { label: "Input" } },
    { id: "output", type: "output", position: { x: 900, y: 150 }, data: { label: "Output" } },
    ...at.map(([x, y], i) => ({ id: `j${i + 1}`, type: "knode", position: { x, y }, data: { n: 1, k: 2, label: `Z${i + 1}` } })),
  ];
  const edges = [];
  for (const [a, b, rate] of [[1, 2, 0.05], [2, 3, 0.05], [3, 4, 0.05], [4, 5, 0.05], [5, 1, 0.05], [1, 3, 0.08]]) {
    const id = `line${a}${b}`;
    nodes.push({ id, type: "component", position: { x: 100 * a, y: 60 * b }, data: { label: `Z${a}-Z${b}`,
      model: { source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: rate }] } } });
    edges.push({ id: `${id}a`, source: `j${a}`, target: id }, { id: `${id}b`, source: id, target: `j${b}` });
  }
  const graph = { nodes, edges, unit: "Years", repairable: false, network: { source: "j1", target: "j4" } };
  const saved = await (await request.post("/api/rbds", { data: { name: `Ring ${Date.now()}`, graph } })).json();
  // Autosave on for this page, whatever the test beside it has just set for the shared user.
  await page.route("**/api/me/editor-preferences", (route) => (route.request().method() === "GET"
    ? route.fulfill({ json: { autosave: true } }) : route.continue()));
  await open(page, `/systems/b/${saved.id}?tab=calc`);
  const panel = page.locator(".rbd-network");
  await panel.getByLabel("At t").fill("1");
  await expect(panel).toContainText("99.47%");
  await expect(panel).toContainText("Z1 to Z4 connected");
  await choose(panel.getByRole("combobox", { name: "Stay connected" }), "all");
  await expect(panel).toContainText("98.98%");
  await expect(panel).toContainText("Z1, Z2, Z3, Z4 and Z5 all connected");
  await choose(panel.getByRole("combobox", { name: "Stay connected" }), "some");
  // Input and Output aren't wired in, so they aren't offered.
  await expect(page.getByRole("checkbox", { name: "Input" })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Z3", exact: true }).uncheck();
  await page.getByRole("checkbox", { name: "Z5", exact: true }).uncheck();
  await expect(panel).toContainText("99.22%");
  // What each line would add, and the groups that part them: the most to gain first.
  await page.getByText("Importance and details").click();
  await expect(panel.locator("tbody tr").first()).toContainText("Z");
  await expect(panel.getByRole("columnheader", { name: /Points gained/ })).toBeVisible();
  await expect(panel).toContainText("What parts them");
  await expect(panel).toContainText("One block alone (N-1): none"); // a ring: any one line can go
  await expect(panel).toContainText("Nothing is repaired");
  // The question and its time come back with the diagram, and the list says it's a network.
  await expect.poll(async () => (await (await request.get(`/api/rbds/${saved.id}`)).json()).graph.tab_settings?.network?.t).toBe("1");
  await open(page, `/systems/b/${saved.id}?tab=calc`);
  await expect(panel.getByLabel("At t")).toHaveValue("1");
  await expect(panel).toContainText("99.22%");
  await page.setViewportSize({ width: 400, height: 860 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "a network's points", chart: true });
  await page.setViewportSize({ width: 1280, height: 860 });
  await open(page, "/systems");
  await expect(page.getByRole("row", { name: new RegExp(saved.name) }).getByText("Network", { exact: true })).toBeVisible();
  // Its shared page shows the same answer, at the same time.
  const link = await (await request.post("/api/public-links", { data: { collection: "rbds", artifact_id: saved.id } })).json();
  await open(page, `/p/${link.token}`);
  await expect(page.getByText("Reliability at 1 year 99.22%")).toBeVisible();
  await expect(panel).toContainText("Z1, Z2 and Z4 all connected");
  await expect(page.locator(".react-flow__node-input")).toHaveCount(0); // never wired in: nothing to show
  await page.getByText("Importance and details").click();
  await expect(panel.getByRole("row", { name: /Z2 to Z4/ })).toContainText("99.25%");
  // On a phone both columns of the pairs are in view.
  await page.setViewportSize({ width: 400, height: 860 });
  const chance = await panel.getByRole("row", { name: /Z2 to Z4/ }).getByRole("cell").nth(1).boundingBox();
  expect(chance.x + chance.width).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "a network's shared page", chart: true });
});

test("New network on the RBDs page starts one, and its two ends can be named", async ({ page }) => {
  await open(page, "/systems/rbds");
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.locator(".ovm-item", { hasText: "New network" }).click();
  await expect(page.getByRole("button", { name: /Diagram settings/ })).toContainText("Network");
  const end = page.locator(".react-flow__node-input");
  await end.click();
  await page.keyboard.press("F2");
  await page.getByLabel("Block name").fill("Plant");
  await page.keyboard.press("Enter");
  await expect(end).toContainText("Plant");
  await end.click({ button: "right" });
  await page.getByText("Rename…").click();
  await page.getByLabel("Block name").fill("Works");
  await page.keyboard.press("Enter");
  await expect(end).toContainText("Works");
});

// An empty network canvas says how to bring in a list of lines, and a file chosen there opens at once. In and
// Out, which a network made of its own points doesn't use, aren't drawn beside it.
test("a network starts from a list of its lines", async ({ page, request, problems }) => {
  const res = await request.get("/api/rbds/import/template.xlsx");
  await open(page, "/systems/b?kind=network");
  await expect(page.getByText("one row per line: Name, From, To")).toBeVisible();
  await page.getByLabel("A list of lines in Excel").setInputFiles({ name: "lines.xlsx", mimeType: "application/octet-stream", buffer: await res.body() });
  await expect(page.getByText("Imported from Excel")).toBeVisible();
  await expect(page.locator(".react-flow__node-component").first()).toBeVisible();

  const line = (id) => ({ id, type: "component", position: { x: 200, y: 60 }, data: { label: id, model: { source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.05 }] } } });
  const graph = {
    unit: "Years", network: { source: "S", target: "H" },
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 200 }, data: {} }, { id: "output", type: "output", position: { x: 600, y: 200 }, data: {} },
      { id: "S", type: "knode", position: { x: 60, y: 80 }, data: { n: 1, label: "S" } }, { id: "H", type: "knode", position: { x: 480, y: 80 }, data: { n: 1, label: "H" } }, line("S-H")],
    edges: [{ id: "e1", source: "S", target: "S-H" }, { id: "e2", source: "S-H", target: "H" }],
  };
  const saved = await postOk(request, "/api/rbds", { name: `One line ${Date.now()}`, graph });
  await open(page, `/systems/b/${saved.id}`);
  await expect(page.locator('.react-flow__node[data-id="S-H"]')).toBeVisible();
  await expect(page.locator(".react-flow__node-input, .react-flow__node-output")).toHaveCount(0);
  await expect(page.getByText(/connected ·/)).toHaveCount(0); // "2 blocks aren't connected": S and H are the ends
  await page.getByRole("tab", { name: "Outage history" }).click();
  await expect(page.getByText("An outage history is for block diagrams")).toBeVisible();
  await expectHealthy(page, problems, { label: "a network from a list" });
});

// Lines that work both ways are drawn straight between what they join; a diagram still in the columns an
// import gave it is placed as a network when it's made one, and its points keep the sheet's names.
test("an imported diagram made a network is drawn by what joins what", async ({ page, request }) => {
  const line = (id, a, b) => [{ id, type: "component", data: { label: id, model: { source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.05 }] } } },
    [{ source: a, target: id }, { source: id, target: b }]];
  const lines = [["Z1-Z2", "Z1", "Z2"], ["Z2-Z3", "Z2", "Z3"], ["Z3-Z4", "Z3", "Z4"], ["Z4-Z1", "Z4", "Z1"]].map((l) => line(...l));
  const graph = {
    unit: "Years",
    nodes: [{ id: "input", type: "input", data: { label: "Input" } }, { id: "output", type: "output", data: { label: "Output" } },
      ...["Z1", "Z2", "Z3", "Z4"].map((id) => ({ id, type: "knode", data: { label: id, n: 1 } })), ...lines.map((l) => l[0])],
    edges: [...lines.flatMap((l) => l[1]), { source: "input", target: "Z1" }, { source: "Z3", target: "output" }]
      .map((e) => ({ ...e, id: `${e.source}>${e.target}` })),
  };
  graph.nodes = autoLayoutNodes(graph.nodes, graph.edges);
  const saved = await (await request.post("/api/rbds", { data: { name: `Loop ${Date.now()}`, graph } })).json();
  await open(page, `/systems/b/${saved.id}`);
  await expect(page.locator(".rbd-junction-name", { hasText: "Z2" })).toBeVisible();
  const at = (id) => page.locator(`.react-flow__node[data-id="${id}"]`).evaluate((n) => {
    const [x, y] = n.style.transform.match(/-?[\d.]+/g).map(Number);
    return [x + n.offsetWidth / 2, y + n.offsetHeight / 2];
  });
  const middle = async (id, a, b) => {
    const [m, p, q] = [await at(id), await at(a), await at(b)];
    return Math.hypot(m[0] - (p[0] + q[0]) / 2, m[1] - (p[1] + q[1]) / 2);
  };
  await page.getByRole("button", { name: /Diagram settings/ }).click();
  await page.getByRole("radio", { name: "Network", exact: true }).click();
  for (const [id, a, b] of [["Z1-Z2", "Z1", "Z2"], ["Z2-Z3", "Z2", "Z3"], ["Z3-Z4", "Z3", "Z4"], ["Z4-Z1", "Z4", "Z1"]]) {
    await expect.poll(() => middle(id, a, b)).toBeLessThan(8);
  }
  const [ends, z1, m] = [await page.locator(".react-flow__edge.rbd-link path").first().getAttribute("d"), await at("Z1"), await at("Z1-Z2")];
  expect(ends).toMatch(/^M [-\d.]+,[-\d.]+ L [-\d.]+,[-\d.]+$/);
  expect(z1).not.toEqual(m);
});

// A new diagram built from the Add block menu alone is connected: the first
// block goes between Input and Output, "add after" keeps Output ahead of the
// chain, and "new block beside it" merges the pair through a junction into Output.
test("a new diagram built with Add block is connected from Input to Output", async ({ page, problems }) => {
  await open(page, "/systems/b");
  const nodes = page.locator(".react-flow__node");
  const menuItem = async (name) => {
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item").and(page.getByRole("button", { name })).click();
    await leaveEmpty(page);
  };
  await menuItem(/^Component$/);
  await expect(nodes.filter({ hasText: "Component 1" })).toHaveCount(1);
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);
  await menuItem("New block after it (in series)");
  await expect(nodes.filter({ hasText: "Component 2" })).toHaveCount(1);
  await menuItem("New block beside it (in parallel)");
  await expect(nodes.filter({ hasText: "Component 3" })).toHaveCount(1);
  await expect(page.locator(".react-flow__node-knode")).toHaveCount(1);

  // Output stays to the right of every block.
  const right = await nodes.evaluateAll((els) => els.map((e) => ({
    out: e.classList.contains("react-flow__node-output"), x: e.getBoundingClientRect().left,
    r: e.getBoundingClientRect().right,
  })));
  const out = right.find((n) => n.out);
  for (const n of right.filter((x) => !x.out)) expect(n.r).toBeLessThanOrEqual(out.x + 1);

  // The check runs by itself: the blocks have no models yet, but nothing is left unconnected.
  const status = page.locator(".rbd-valid-menu .rbd-valid-toggle");
  await expect(status).toContainText("3 models to add", { timeout: 15_000 });
  await expect(status).not.toContainText("Nothing to check");
  await status.click();
  const check = page.locator(".rbd-check").first();
  await expect(check).toBeVisible();
  await expect(check).not.toContainText(/Not connected|Nothing feeds into|don't lead anywhere|not on any path|not wired between/);
  await expectHealthy(page, problems, { label: "new diagram built with Add block" });
});

// The Maintenance plan (a repairable diagram): one table under the canvas, edited in place. A
// replacement in running time converts through the block's Runs (blank: all the time); at phone
// width the table scrolls inside its card, never the page.
test("the maintenance plan edits planned work and duty in place", async ({ page, problems }) => {
  await open(page, "/systems/b");
  await addComponent(page);
  await page.getByRole("button", { name: /^Diagram settings/ }).click();
  const settings = page.getByRole("dialog", { name: "Diagram settings" });
  await settings.getByRole("radio", { name: /^Repairable/ }).click();
  await settings.getByLabel("Time unit").fill("Hours");
  await settings.getByRole("switch", { name: "Show the maintenance plan" }).click();
  await page.keyboard.press("Escape");
  const plan = page.getByRole("region", { name: "Maintenance plan" });
  await expect(plan).toBeVisible();
  // The plan starts under the canvas: every zoom button stays whole above it.
  const lowestZoom = page.locator(".rbd-canvas .react-flow__controls-button").last();
  await expect.poll(async () => {
    const [button, below] = [await lowestZoom.boundingBox(), await plan.boundingBox()];
    return button.y + button.height <= below.y;
  }).toBe(true);
  await choose(plan.getByLabel("Component 1: task"), "age");
  await choose(plan.getByLabel("Component 1: counted in"), "operating");
  await plan.getByLabel("Component 1: every").fill("500");
  // Runs blank is "all the time" since #829: running time is calendar time, nothing to fix.
  await expect(plan.locator(".rbd-plan-problem")).toHaveCount(0);
  await plan.getByLabel("Component 1: runs, % of the time").fill("25");
  await expect(plan.locator(".rbd-plan-problem")).toHaveCount(0);
  await expect(plan).toContainText("= 2,000 h on the calendar at Runs 25%");
  await expect(page.locator(".rbd-chip", { hasText: "25%" })).toBeVisible();
  // A proof test takes running hours too (#365): the unit stays with the interval.
  await choose(plan.getByLabel("Component 1: task"), "test");
  await expectChosen(plan.getByLabel("Component 1: counted in"), "operating");
  await expect(plan).toContainText("= 2,000 h on the calendar at Runs 25%");
  await expect(page.locator(".rbd-chip", { hasText: "running" })).toBeVisible();
  await page.setViewportSize({ width: 400, height: 860 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "maintenance plan" });
});

// A repairable model as a block (#367): its "Repairs and replacement" section says whether the model
// wears out, pre-fills the suggested rule and says how the long-run availability is worked out.
test("a block written by a script opens on its own numbers", async ({ page, request, problems }) => {
  const block = (id, x, params) => ({ id, type: "component", position: { x, y: 0 }, data: { label: id, model: { kind: "parametric", distribution_id: "weibull", params } } });
  const saved = await (await request.post("/api/rbds", { data: { name: "From a script", graph: { unit: "hours",
    nodes: [{ id: "in", type: "input", position: { x: 0, y: 0 }, data: {} },
            block("Seal", 200, [{ name: "alpha", value: 3200 }, { name: "beta", value: 2 }]),
            block("Motor", 400, { alpha: 30000, beta: 1.2 }), // a mapping, which the page once couldn't open
            { id: "out", type: "output", position: { x: 600, y: 0 }, data: {} }],
    edges: [["in", "Seal"], ["Seal", "Motor"], ["Motor", "out"]].map(([source, target]) => ({ id: `${source}-${target}`, source, target })) } } })).json();
  try {
    for (const [name, eta, beta] of [["Seal", "3200", "2"], ["Motor", "30000", "1.2"]]) {
      await open(page, `/systems/b/${saved.id}`);
      await page.locator(".react-flow__node-component").filter({ hasText: name }).dblclick();
      const dialog = page.getByRole("dialog");
      await expect(dialog.getByRole("radio", { name: "Type parameters" })).toBeChecked();
      await expect(dialog.getByRole("textbox", { name: /η/ })).toHaveValue(eta);
      await expect(dialog.getByRole("textbox", { name: /β/ })).toHaveValue(beta);
    }
    await expectHealthy(page, problems, { label: "a script's diagram" });
  } finally {
    await request.delete(`/api/rbds/${saved.id}`);
  }
});

test("a repairable model's block: repairs and replacement", async ({ page, request, problems }) => {
  const doc = await (await request.get("/api/recurrent/models/sample-rec-compressors")).json();
  const model = {
    kind: "repairable", source: "saved", modelId: doc.id, name: doc.name, form: doc.spec?.model_id || "crow_amsaa",
    params: (doc.results.params || []).map((p) => ({ name: p.name, value: p.value })), unit: doc.results.unit,
  };
  const repair = { source: "params", distribution: "Exponential", distribution_id: "exponential",
                   params: [{ name: "failure_rate", value: 0.1 }] };
  const graph = {
    repairable: true, unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
            { id: "c", type: "component", position: { x: 200, y: 0 },
              data: { label: "Compressor", model, repair, costs: { repair: 800, replace: 25000 } } },
            { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
    edges: [{ id: "a", source: "input", target: "c" }, { id: "b", source: "c", target: "output" }],
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke repairable block", graph } })).json();
  await open(page, `/systems/b/${id}`);
  await page.locator(".react-flow__node", { hasText: "Compressor" }).first().dblclick();
  const section = page.getByRole("region", { name: "Repairs and replacement" });
  await expect(section.getByText(/Replacement needed: this model's failure rate rises with age/)).toBeVisible({ timeout: 20_000 });
  await expect(section.getByText("Suggested", { exact: true })).toBeVisible();
  // Crow-AMSAA with a replacement rule is worked out exactly since RePyability 0.19, so free.
  await expect(section.getByText("Its long-run availability is worked out without simulation.")).toBeVisible();
  await expectHealthy(page, problems, { label: "repairable model block" });
  await request.delete(`/api/rbds/${id}`);
});

// Structure on a repairable diagram ("Base frame", no repair time) blocks Calculate; Never fails in
// its settings leaves it out of the model, and the diagram checks out.
test("a block that never fails is left out of a repairable diagram from its settings", async ({ page, request, problems }) => {
  const exp = (rate) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential",
                           params: [{ name: "failure_rate", value: rate }] });
  const graph = {
    repairable: true, unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
            { id: "p", type: "component", position: { x: 200, y: 0 }, data: { label: "Pump", model: exp(0.001), repair: exp(0.1) } },
            { id: "f", type: "component", position: { x: 400, y: 0 }, data: { label: "Base frame", model: exp(0.0001) } },
            { id: "output", type: "output", position: { x: 600, y: 0 }, data: { label: "Output" } }],
    edges: [{ id: "a", source: "input", target: "p" }, { id: "b", source: "p", target: "f" },
            { id: "c", source: "f", target: "output" }],
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke never fails", graph } })).json();
  await open(page, `/systems/b/${id}`);
  await page.locator(".react-flow__node", { hasText: "Base frame" }).first().dblclick();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/Never fails/).check();
  await expect(dialog.getByText(/It counts as always working/)).toBeVisible();
  await expect(dialog.getByText("Repair-time distribution (time to repair)")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Save block" }).click();
  await expect(dialog).toHaveCount(0);
  const check = await (await request.post("/api/rbds/validate", { data: { graph: { ...graph,
    nodes: graph.nodes.map((n) => (n.id === "f" ? { ...n, data: { ...n.data, state: "working" } } : n)) } } })).json();
  expect(check.valid).toBe(true);
  await expect(page.locator(".rbd-valid-menu .rbd-valid-toggle")).toContainText(/Valid/, { timeout: 15_000 });
  await expectHealthy(page, problems, { label: "never fails block" });
  await request.delete(`/api/rbds/${id}`);
});

// k-of-n vote nodes are judged by the wires into them: needing more than are wired in is
// refused by the one check, naming the node; needing all of two adds no redundancy, which the
// node says with a one-click "Make it 1 of 2".
test("vote nodes: more needed than wired is refused, all-must-work is flagged and fixed in one click", async ({ page, request, problems }) => {
  const exp = { source: "params", distribution: "Exponential", distribution_id: "exponential",
                params: [{ name: "failure_rate", value: 0.001 }] };
  const block = (id, label, x, y) => ({ id, type: "component", position: { x, y }, data: { label, model: exp } });
  const graph = {
    unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 80 }, data: { label: "Input" } },
            block("s1", "Software 1", 180, 0), block("s2", "Software 2", 180, 160),
            { id: "v1", type: "knode", position: { x: 420, y: 60 }, data: { label: "Software", n: 2, k: 2 } },
            block("w1", "Workstation 1", 660, 80),
            { id: "v2", type: "knode", position: { x: 900, y: 60 }, data: { label: "Workstations", n: 2, k: 3 } },
            { id: "output", type: "output", position: { x: 1140, y: 80 }, data: { label: "Output" } }],
    edges: [["input", "s1"], ["input", "s2"], ["s1", "v1"], ["s2", "v1"], ["v1", "w1"], ["w1", "v2"], ["v2", "output"]]
      .map(([source, target]) => ({ id: `${source}-${target}`, source, target })),
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke vote nodes", graph } })).json();
  await open(page, `/systems/b/${id}`);
  const two = page.locator(".react-flow__node-knode", { hasText: "Workstations" });
  await expect(two.locator(".rbd-knode.invalid")).toContainText("Needs 2 working inputs; 1 is wired in");
  const pair = page.locator(".react-flow__node-knode", { hasText: "Software" }).first();
  await expect(pair.locator(".rbd-knode.warn")).toContainText("All 2 must work: no redundancy");
  const status = page.locator(".rbd-valid-menu .rbd-valid-toggle");
  await expect(status).toContainText(/problem/, { timeout: 15_000 });
  await status.click();
  const check = page.locator(".rbd-check").first();
  await expect(check).toContainText("Vote node “Workstations” needs at least 2 inputs for 2-of-n; it has 1");
  await expect(check).toContainText("“Software” is 2 of 2: both must work, so this pair adds no redundancy. Did you mean 1 of 2?");
  if (process.env.SMOKE_SHOTS) await page.screenshot({ path: `${process.env.SMOKE_SHOTS}/vote-nodes-invalid-and-warning.png` });
  await page.keyboard.press("Escape");

  await pair.getByRole("button", { name: "Make it 1 of 2" }).click();
  await expect(page.locator(".react-flow__node-knode .rbd-knode.warn")).toHaveCount(0);
  // The editor's own vote setting never offers more than is wired in, and starts at 1.
  await two.dblclick();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("(of 1 wired in)")).toBeVisible();
  await dialog.getByRole("spinbutton").fill("1");
  await dialog.getByRole("button", { name: "Update" }).click();
  // One input, needs 1: allowed (a pass-through), only noted.
  await expect(status).not.toContainText(/problem/, { timeout: 15_000 });
  await expect(status).toContainText(/Valid|warning/);
  if (process.env.SMOKE_SHOTS) await page.screenshot({ path: `${process.env.SMOKE_SHOTS}/vote-nodes-fixed.png` });
  await expectHealthy(page, problems, { label: "vote nodes" });
  await request.delete(`/api/rbds/${id}`);
});

test("a standby block as plants run it: words, units that differ, refusal and simulate", async ({ page, request, problems }) => {
  const weibull = (alpha, beta) => ({ source: "params", distribution: "Weibull", distribution_id: "weibull",
                                      params: [{ name: "alpha", value: alpha }, { name: "beta", value: beta }] });
  const graph = {
    unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: { label: "Input" } },
            { id: "s", type: "standby", position: { x: 200, y: 0 },
              data: { label: "Cooling pumps", model: weibull(8000, 2), k: 2, spares: 1, dormancy: 0.3, cold: false,
                      startProb: 0.95 } },
            { id: "output", type: "output", position: { x: 400, y: 0 }, data: { label: "Output" } }],
    edges: [{ id: "a", source: "input", target: "s" }, { id: "b", source: "s", target: "output" }],
  };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke standby as plants run it", graph } })).json();
  await open(page, `/systems/b/${id}`);
  await page.locator(".react-flow__node", { hasText: "Cooling pumps" }).first().dblclick();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("2 running, 1 warm spare ageing at 30% while waiting; each spare starts 95% of the time.")).toBeVisible();
  // Warm Weibull spares with two running: RePyability's plain refusal and the offer.
  await expect(dialog.getByText(/warm standby with 2 units running can be worked out exactly only/)).toBeVisible({ timeout: 20_000 });
  const save = dialog.getByRole("button", { name: "Save block" });
  await expect(save).toBeDisabled();
  await dialog.getByLabel(/Simulate this block/).check();
  await expect(save).toBeEnabled();
  // Units that differ: a spare on its own model.
  await dialog.getByText("Units that differ").click();
  await expect(dialog.getByText("Running unit 1")).toBeVisible();
  // exact: "Every spare: which model" holds the words "Spare: which model" too.
  await dialog.getByRole("radiogroup", { name: "Spare: which model", exact: true })
    .getByRole("radio", { name: "Its own" }).click();
  await expect(dialog.getByText("Spare's non-repairable model")).toBeVisible();
  // Another spare: the words follow.
  await dialog.locator(".standby-settings input[type=number]").nth(1).fill("2");
  await expect(dialog.getByText("2 running, 2 warm spares ageing at 30% while waiting; each spare starts 95% of the time.")).toBeVisible();
  await save.click();
  await expect(page.locator(".react-flow__node", { hasText: "simulated" })).toBeVisible();
  await expectHealthy(page, problems, { label: "standby as plants run it" });
  await request.delete(`/api/rbds/${id}`);
});

// A new diagram never saved: the box takes a figure as quoted, the first save says where the answer
// is, and the importance table has the block to improve first on top (Dec 2026).
test("a new diagram: figures as quoted, Save from the leaving question, the weakest block first", async ({ page, problems }) => {
  await open(page, "/systems/b");
  for (const [name, life] of [["Steady", "12 years"], ["Weak", "35 per million hours"]]) {
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item", { hasText: /^Component/ }).click();
    const dlg = page.getByRole("dialog");
    await expect(dlg.getByText("As quoted: 26,500, 11 years, 5e-4 per hour or 85 per million hours.")).toBeVisible();
    await dlg.getByLabel("Block name").fill(name);
    // A failure rate typed bare, on the first block of an empty diagram too: asked about, as a rate per hour.
    await dlg.getByLabel(/^Mean life/).fill("5e-4");
    await expect(dlg.getByTestId("mean-looks-like-rate")).toContainText("5e-4 per hour = a mean life of 2,000 hours");
    await dlg.getByLabel(/^Mean life/).fill(life);
    await dlg.getByRole("button", { name: "Save block" }).click();
    await expect(dlg).toHaveCount(0);
  }
  await page.getByRole("tab", { name: "Calculator" }).click();
  await page.getByRole("spinbutton", { name: /^Running time/ }).first().fill("8760");
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  await page.locator(".rbd-importance .fold-head").click();
  await expect(page.locator(".rbd-importance tbody tr").first()).toContainText("Weak");
  await page.getByRole("link", { name: "Home" }).first().click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Save…" }).click();
  const save = page.getByRole("dialog");
  await save.getByRole("textbox").first().fill("Smoke quoted figures");
  await save.getByRole("button", { name: /^Save/ }).click();
  await expect(page.getByText("Saved. Its reliability is on the Calculator tab.")).toBeVisible();
  await expectHealthy(page, problems, { label: "a new diagram from quoted figures" });
});

// A target split before any block has a life: Equal runs at once, and the methods that need lives
// say which blocks have none.
test("targets for a diagram with no block data", async ({ page, problems }) => {
  await open(page, "/systems/b");
  // Empty, the tab says when a target can be set and where it's kept.
  await page.getByRole("tab", { name: "Targets" }).click();
  await expect(page.getByText("Add blocks between Input and Output to set a target for it")).toBeVisible();
  await expect(page.getByText(/^The target is saved with the diagram\. Right-click the canvas/)).toBeVisible();
  await page.getByRole("button", { name: "Go to the Builder" }).click();
  for (let i = 0; i < 2; i += 1) {
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item", { hasText: /^Component/ }).click();
    await leaveEmpty(page);
  }
  await expect(page.getByRole("button", { name: "2 models to add" })).toBeVisible();
  await page.getByRole("tab", { name: "Targets" }).click();
  await page.getByRole("button", { name: "Allocate" }).click();
  await expect(page.locator(".rbd-targets-result tbody tr")).toHaveText([/Component 1\s*99\.5\d*%/, /Component 2\s*99\.5\d*%/]);
  await page.getByRole("spinbutton", { name: /^Mission time/ }).fill("500");
  await page.getByRole("button", { name: "Allocate" }).click();
  await expect(page.locator(".rbd-targets-result")).toContainText("As a mean life (h)");
  const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download the targets as CSV" }).click()]);
  expect(csv.suggestedFilename()).toBe("reliability targets.csv");
  await page.getByRole("combobox", { name: "Method" }).click();
  await page.getByRole("option", { name: "Cost-based" }).click();
  await expect(page.getByRole("button", { name: "Allocate" })).toBeDisabled();
  await expect(page.getByText(/these have no life yet: Component 1, Component 2\./)).toBeVisible();
  // The table on show was the other method's.
  await expect(page.locator(".rbd-targets-result")).toContainText("The settings have changed since: allocate again to update.");
  // One block bought in at a fixed 98%, the other still empty: the time is still asked for, and with none
  // typed there's no mean life (it was worked out over one hour, unsaid).
  await page.getByRole("tab", { name: "Builder" }).click();
  await page.locator(".react-flow__node-component").first().dblclick();
  await page.getByRole("dialog").getByText("Fixed reliability", { exact: true }).click();
  await page.getByRole("textbox", { name: /^Chance it works/ }).fill("99.8%");
  await page.getByRole("dialog").getByRole("button", { name: "Save block" }).click();
  await page.getByRole("tab", { name: "Targets" }).click();
  await page.getByRole("combobox", { name: "Method" }).click();
  await page.getByRole("option", { name: "Equal" }).click();
  const time = page.getByRole("spinbutton", { name: /^Mission time/ });
  await time.fill("");
  await page.getByRole("button", { name: "Allocate" }).click();
  await expect(page.locator(".rbd-targets-result tbody tr")).toHaveCount(2);
  await expect(page.locator(".rbd-targets-result")).not.toContainText("As a mean life");
  await time.fill("500");
  await page.getByRole("button", { name: "Allocate" }).click();
  await expect(page.locator(".rbd-targets-result tbody tr", { hasText: "Component 2" })).toContainText(/\d{2,3},\d00/);
  // Both fixed: no time to ask for. A load-sharing block with nothing set brings it back.
  await page.getByRole("tab", { name: "Builder" }).click();
  await page.locator(".react-flow__node-component").nth(1).dblclick();
  await page.getByRole("dialog").getByText("Fixed reliability", { exact: true }).click();
  await page.getByRole("textbox", { name: /^Chance it works/ }).fill("99.8%");
  await page.getByRole("dialog").getByRole("button", { name: "Save block" }).click();
  await page.getByRole("tab", { name: "Targets" }).click();
  await expect(page.getByRole("button", { name: "Allocate" })).toBeVisible();
  await expect(time).toHaveCount(0);
  await page.getByRole("tab", { name: "Builder" }).click();
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item", { hasText: /^Load-sharing/ }).click();
  await expect(page.locator(".react-flow__node-loadshare")).toHaveCount(1);
  await page.getByRole("tab", { name: "Targets" }).click();
  await expect(time).toBeVisible();
  await expectHealthy(page, problems, { label: "targets with no block data" });
});

// A bought-in block held at what it is, the rest with no life yet: the others share the target equally, on
// the diagram too, and a target the held block puts out of reach says which block and at what.
test("a target shared among the blocks that aren't held", async ({ page, request, problems }) => {
  const at = (i) => ({ x: 200 + 220 * i, y: 80 });
  const ids = ["input", "c", "p", "v", "output"];
  const saved = await postOk(request, "/api/rbds", {
    name: `Bought-in controller ${Date.now()}`,
    graph: {
      unit: "Hours",
      nodes: [{ id: "input", type: "input", position: { x: 0, y: 100 }, data: {} }, { id: "output", type: "output", position: at(3), data: {} },
        { id: "c", type: "component", position: at(0), data: { label: "Controller", model: { kind: "per_demand", source: "params", reliability: 0.98 } } },
        { id: "p", type: "component", position: at(1), data: { label: "Pump" } }, { id: "v", type: "component", position: at(2), data: { label: "Valve" } }],
      edges: ids.slice(1).map((id, i) => ({ id: `e${i}`, source: ids[i], target: id })),
    },
  });
  await open(page, `/systems/b/${saved.id}`);
  // One click outlines a block and says how to open it; the menu that adds one beside it stays on the screen.
  await page.locator(".react-flow__node-component", { hasText: "Controller" }).click();
  await expect(page.getByText("Double-click Controller to open it · right-click for more")).toBeVisible();
  await page.getByRole("button", { name: "Add block" }).click();
  const last = page.locator(".rbd-add-menu .ovm-item").last();
  await last.scrollIntoViewIfNeeded();
  await expect(last).toBeInViewport({ ratio: 1 });
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "Targets" }).click();
  const targets = page.locator(".rbd-targets");
  await targets.getByLabel("Target reliability").fill("95");
  await targets.getByRole("button", { name: /Settings for each block/ }).click();
  await expect(targets.getByLabel("Fix Pump")).toBeDisabled();
  await targets.getByLabel("Fix Controller").check();
  await targets.getByRole("button", { name: "Allocate" }).click();
  // √(0.95 / 0.98) = 98.46%, shown as 98.5%
  await expect(targets.locator(".rbd-targets-result tbody tr", { hasText: "Valve" })).toContainText("98.5%");
  await expect(targets.locator(".rbd-targets-diagram")).toContainText("fixed at 98.0%");
  await expect(targets.locator(".rbd-targets-diagram")).toContainText("needs 98.5%");
  await expect(targets).toContainText("the target is met when every block meets its own figure");
  // Too wide to read whole on a phone: it opens at its start and says there's more.
  await expect(targets.getByText("Drag the drawing to see the rest")).toHaveCount(0);
  await page.setViewportSize({ width: 400, height: 800 });
  await targets.getByLabel("Target reliability").fill("94");
  await targets.getByRole("button", { name: "Allocate" }).click();
  await expect(targets.getByText("Drag the drawing to see the rest")).toBeVisible();
  await targets.getByLabel("Target reliability").fill("99");
  await targets.getByRole("button", { name: "Allocate" }).click();
  await expect(targets).toContainText("Controller is fixed at 98.0%, and the system can't be better than that.");
  // The refusal is the answer (a 422): the browser logs it.
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422 .*\/rbds\/allocate/.test(x)));
  await expectHealthy(page, problems, { label: "a target with a block held" });
});

// One-shot blocks alone: no running time is asked for or shown, and a design's target
// is a percentage. Changing the target takes the old answer, and its Apply, away.
test("a diagram of one-shot blocks: no time asked, a target typed as 98", async ({ page, problems }) => {
  await open(page, "/systems/b");
  for (const chance of ["95%", "90%"]) {
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item", { hasText: /^Component/ }).click();
    // The second block opens on the form the first one used.
    if (chance === "95%") await page.getByRole("dialog").getByText("Fixed reliability", { exact: true }).click();
    await page.getByRole("textbox", { name: /^Chance it works/ }).fill(chance);
    await page.getByRole("dialog").getByRole("button", { name: "Save block" }).click();
  }
  await page.getByRole("tab", { name: "Calculator" }).click();
  await expect(page.getByRole("spinbutton", { name: /^Running time/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  const calculator = page.locator(".rbd-calc-panel").first();
  await expect(calculator).toContainText("85.5%");
  await expect(calculator).not.toContainText("No mean life");
  await expect(calculator).toContainText("each one’s reliability, MTTF and B-lives"); // it named 0.15 hours, a time nobody typed
  await calculator.getByRole("button", { name: "Set one on the Targets tab" }).click();
  await expect(page.getByRole("tab", { name: "Targets" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: "Design" }).click();
  const design = page.locator(".rbd-design");
  await expect(design.getByLabel(/^Mission time/)).toHaveCount(0);
  await design.getByText("Cheapest to reach a target").click();
  await design.getByLabel("Target reliability").fill("98");
  await design.getByRole("button", { name: "Find design" }).click();
  await expect(design).toContainText("Cheapest design reaching 98");
  await expect(design.getByRole("button", { name: "Apply to diagram" })).toBeVisible();
  await design.getByLabel("Target reliability").fill("0.97");
  await expect(design).toContainText("Did you mean 97%?");
  await expect(design.getByRole("button", { name: "Apply to diagram" })).toHaveCount(0);
  // The fault tree says the same thing, and leaves the page as a picture and a table with nothing saved.
  await page.getByRole("tab", { name: "Fault tree" }).click();
  const tree = page.locator(".rbd-fault-tree");
  await expect(tree).toContainText("Added up, the cut sets come to 0.15; the top event is 0.145.");
  for (const [button, file] of [[/fault tree as PNG$/, /fault tree\.png$/], [/fault tree as SVG$/, /fault tree\.svg$/], [/cut sets as CSV$/, /cut sets\.csv$/]]) {
    const [saved] = await Promise.all([page.waitForEvent("download"), tree.getByRole("button", { name: button }).click()]);
    expect(saved.suggestedFilename()).toMatch(file);
  }
  await expectHealthy(page, problems, { label: "a diagram of one-shot blocks" });
});

// What was typed on the Design and Targets tabs stays with the diagram (prices
// and targets were gone after a reload, and the mission time came back as another). Undo on the canvas
// passes over it. Both tabs wait for a mission time rather than fill one in.
test("the Design and Targets tabs' settings are saved with the diagram", async ({ page, request, problems }) => {
  const block = (id, x) => ({ id, type: "component", position: { x, y: 100 }, data: { label: id,
    model: { source: "params", distribution_id: "weibull", params: [{ name: "alpha", value: 10000 }, { name: "beta", value: 2 }] } } });
  const graph = { unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 100 }, data: { label: "In" } }, block("Pump", 200), block("Motor", 400),
      { id: "output", type: "output", position: { x: 600, y: 100 }, data: { label: "Out" } }],
    edges: [["input", "Pump"], ["Pump", "Motor"], ["Motor", "output"]].map(([source, target]) => ({ id: `${source}-${target}`, source, target })) };
  const made = await (await request.post("/api/rbds", { data: { name: `Kept settings ${Date.now()}`, graph } })).json();
  await open(page, `/systems/b/${made.id}`);
  await page.getByRole("tab", { name: "Design" }).click();
  const design = page.locator(".rbd-design");
  await expect(design.getByRole("button", { name: "Find design" })).toBeDisabled();
  await expect(design.getByText("Type a mission time first")).toBeVisible();
  await design.getByLabel(/^Mission time/).fill("1000");
  await design.getByLabel("Pump: unit cost").fill("6000");
  await design.getByLabel("Motor: unit cost").fill("2000");
  await design.getByText("Cheapest to reach a target").click();
  await design.getByLabel("Target reliability").fill("99.9999999");
  await design.getByRole("button", { name: "Find design" }).click();
  await expect(design.locator(".callout, [role=alert]").first()).toBeVisible({ timeout: 20_000 });
  // The refusal goes with the question it was about.
  await design.getByLabel("Target reliability").fill("99.9");
  await expect(design.locator(".callout, [role=alert]")).toHaveCount(0);
  await design.getByRole("button", { name: "Find design" }).click();
  await expect(design.locator(".rbd-design-result")).toContainText("(target 0.999)", { timeout: 20_000 });
  await page.getByRole("tab", { name: "Targets" }).click();
  const targets = page.locator(".rbd-targets");
  await targets.getByLabel(/^Mission time/).fill("800");
  await targets.getByLabel("Target reliability").fill("99.5");
  await targets.getByRole("button", { name: "Allocate" }).click();
  await expect(targets.locator(".rbd-targets-result")).toContainText("Cost-based", { timeout: 20_000 });
  await page.getByRole("tab", { name: "Builder" }).click();
  await expect(page.getByRole("button", { name: /^Undo/ }).first()).toBeDisabled();
  await expect.poll(async () => (await (await request.get(`/api/rbds/${made.id}`)).json()).graph.tab_settings?.targets?.target,
                    { timeout: 20_000 }).toBe("99.5");
  await page.reload();
  await page.getByRole("tab", { name: "Design" }).click();
  await expect(design.getByLabel("Pump: unit cost")).toHaveValue("6000");
  await expect(design.getByLabel(/^Mission time/)).toHaveValue("1000");
  await expect(design.getByLabel("Target reliability")).toHaveValue("99.9");
  await page.getByRole("tab", { name: "Targets" }).click();
  await expect(targets.getByLabel(/^Mission time/)).toHaveValue("800");
  // The refusal asked for above was the answer (a 422): the browser logs it.
  problems.splice(0, problems.length, ...problems.filter((x) => !/status of 422 .*\/rbds\/design/.test(x)));
  await expectHealthy(page, problems, { label: "the tabs' settings after a reload" });
  await request.delete(`/api/rbds/${made.id}`);
});

// "2 of 3" in one step: the count and how many must work, then one name and one model for
// all three, typed as the chance they fail, as safety data gives it.
test("two of three added in one step, with a chance of failing", async ({ page, problems }) => {
  await open(page, "/systems/b");
  await page.getByRole("button", { name: "Add block" }).click();
  await page.locator(".ovm-item", { hasText: /^Parallel \(n/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Identical units (n)").fill("3");
  await dialog.getByLabel("How many must work").fill("3");
  await expect(dialog.getByRole("button", { name: "Add block" })).toBeDisabled();
  await dialog.getByLabel("How many must work").fill("2");
  await dialog.getByRole("button", { name: "Add block" }).click();
  await dialog.getByLabel("Block name").fill("Sensor");
  await dialog.getByText("Fixed reliability", { exact: true }).click();
  await dialog.getByText("Fails", { exact: true }).click();
  await dialog.getByRole("textbox", { name: /^Chance it fails/ }).fill("5");
  await dialog.getByRole("button", { name: "Save block" }).click();
  await expect(page.locator(".react-flow__node-component")).toHaveText([/Sensor 1.*95%/, /Sensor 2.*95%/, /Sensor 3.*95%/]);
  await expect(page.locator(".rbd-knode")).toHaveText(/2oo3.*2 of 3 must work/);
  // The right-click menu stays at the block when the canvas is drawn again under it (here the
  // toolbar's note going): it used to jump to the page's top left corner.
  await page.locator(".react-flow__node-component").first().click({ button: "right" });
  const menu = page.getByRole("menu", { name: "Actions for the block" });
  const opened = await menu.boundingBox();
  await expect(page.getByText("Added 3 blocks side by side, 2 of 3 needed")).toHaveCount(0, { timeout: 15_000 });
  expect(await menu.boundingBox()).toEqual(opened);
  expect(opened.x).toBeGreaterThan(200);
  await page.keyboard.press("Escape");
  // A figure typed as a chance of failing opens as one: it read back as "Works 95".
  await page.locator(".react-flow__node-component").first().dblclick();
  await expect(dialog.getByRole("textbox", { name: /^Chance it fails/ })).toHaveValue("5");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  // 1 − (3 × 0.95² × 0.05 + 0.95³) = 0.00725
  await page.getByRole("tab", { name: "Fault tree" }).click();
  await expect(page.locator(".rbd-fault-tree")).toContainText("0.00725");
  await expectHealthy(page, problems, { label: "two of three in one step" });
});

// A new diagram asks whether its blocks are repaired, and an availability says how it was found and
// what the other blocks do while one is down.
test("a new diagram with repairs: asked at the start, exact said beside the figure", async ({ page, problems }) => {
  await open(page, "/systems/b");
  await page.getByRole("radio", { name: "Is repaired" }).click();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await expect(page.getByRole("button", { name: /^Diagram settings: Hours · Repairable/ })).toBeVisible();
  for (const [name, life, repair] of [["Feeder", "2000", "24"], ["Crusher", "5000", "48"]]) {
    await page.getByRole("button", { name: "Add block" }).click();
    await page.locator(".ovm-item", { hasText: /^Component/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Block name").fill(name);
    await dialog.getByLabel(/^Mean life/).first().fill(life);
    await dialog.getByLabel(/^Mean repair time/).first().fill(repair);
    await dialog.getByRole("button", { name: "Save block" }).click();
  }
  await page.getByRole("tab", { name: "Calculator" }).click();
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  // 2000/2024 × 5000/5048 = 97.87%
  const answer = page.locator(".rbd-answer").first();
  await expect(answer).toContainText("97.87%");
  await expect(answer).toContainText("Exact");
  await expect(answer).toContainText("While one block is down the others keep running");
  await expectHealthy(page, problems, { label: "a new repairable diagram" });
});

test("a block says where its figures came from", async ({ page, request, problems }) => {
  const model = { kind: "parametric", distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: 900 }, { name: "beta", value: 2 }] };
  const graph = { mode: "non-repairable", unit: "hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
      { id: "a", type: "component", position: { x: 200, y: 0 }, data: { label: "Seal", model } },
      { id: "output", type: "output", position: { x: 400, y: 0 }, data: {} }],
    edges: [{ id: "e1", source: "input", target: "a" }, { id: "e2", source: "a", target: "output" }] };
  const made = await request.post("/api/rbds", { data: { name: `Source smoke ${Date.now()}`, graph } });
  expect(made.ok()).toBeTruthy();
  const { id } = await made.json();
  try {
    await open(page, `/systems/b/${id}`);
    const seal = page.locator(".react-flow__node-component");
    await seal.dblclick();
    await page.getByLabel("Where the figures came from").fill("Maker's datasheet, p. 4");
    await page.getByRole("button", { name: "Save block" }).click();
    await expect(seal.locator("[title*=\"From: Maker's datasheet, p. 4\"]").first()).toBeAttached();
    const saved = async () => (await (await request.get(`/api/rbds/${id}`)).json()).graph.nodes.find((n) => n.id === "a").data;
    await expect.poll(async () => (await saved()).model_source).toBe("Maker's datasheet, p. 4");
    expect((await saved()).model.params).toEqual(model.params);
    // Emptied, it goes; the life stays.
    await seal.dblclick();
    await page.getByLabel("Where the figures came from").fill("");
    await page.getByRole("button", { name: "Save block" }).click();
    await expect.poll(async () => (await saved()).model_source ?? null).toBe(null);
    await expectHealthy(page, problems, { label: "a block's source" });
  } finally {
    await request.delete(`/api/rbds/${id}`);
  }
});

// The outage timeline's numbers: when each outage started and ended and how long it was, in the diagram's
// unit (they were the drawn bars' milliseconds, with no dates).
test("the outage timeline's table gives each outage's start, end and hours", async ({ page, request, problems }) => {
  const graph = { repairable: true, unit: "Hours", nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
    { id: "p", type: "component", position: { x: 200, y: 0 }, data: { label: "Pump" } },
    { id: "output", type: "output", position: { x: 400, y: 0 }, data: {} }],
  edges: [{ id: "a", source: "input", target: "p" }, { id: "b", source: "p", target: "output" }] };
  const { id } = await (await request.post("/api/rbds", { data: { name: "Smoke outage table", graph } })).json();
  const csv = "asset,start,end\nPump,2026-02-03 08:00,2026-02-05 14:00\nPump,2026-03-10 00:00,2026-03-10 06:30\n";
  const saved = await request.post(`/api/rbds/${id}/outage-logs`, { data: { csv, name: "Outages", window_start: "2026-01-01", window_end: "2026-04-01" } });
  expect(saved.ok(), await saved.text()).toBeTruthy();
  await open(page, `/systems/b/${id}`);
  await page.getByRole("tab", { name: "Outage history" }).click();
  await page.getByRole("button", { name: /^Show .* as a table$/ }).first().click();
  // Under the system's own ups and downs, which are drawn first.
  const table = page.getByRole("dialog").locator("table", { has: page.getByRole("columnheader", { name: "Block" }) });
  await expect(table.getByRole("columnheader")).toHaveText(["Block", "Start", "End", "Down (hours)"]);
  await expect(table.getByRole("row").nth(1)).toContainText(/Pump.*3 Feb 2026, 08:00.*5 Feb 2026, 14:00.*54/);
  await expect(table.getByRole("row").nth(2)).toContainText(/10 Mar 2026.*10 Mar 2026, 06:30.*6\.5/);
  await expectHealthy(page, problems, { label: "outage timeline table" });
  await request.delete(`/api/rbds/${id}`);
});
