// The asset tree pane (Assets › Explorer): open and close, the
// levels, the filter that keeps the path to a match, the panel for the row
// picked, the Locations, Items and Flat arrangements, the old Positions,
// Items and Locations addresses, and the phone's slide to the panel and back.
// Each test makes its own small plant through the API.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { details, headItem, phoneTree } from "./explorer.js";
import { expectChosen } from "./select.js";

const M = "/api/maintenance";

async function plant(request, tag) {
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), `${path}: ${res.status()}`).toBeTruthy();
    return res.json();
  };
  const site = await post(`${M}/locations`, { name: `Tree site ${tag}` });
  const top = await post(`${M}/positions`, { name: `Tree plant ${tag}`, location_id: site.id });
  const line = await post(`${M}/positions`, { name: `Tree line ${tag}`, parent_id: top.id });
  const motor = await post(`${M}/positions`, { name: `Tree motor ${tag}`, parent_id: line.id, position_class: "Electric motor" });
  const seal = await post(`${M}/positions`, { name: `Tree seal ${tag}`, parent_id: motor.id, position_class: "Mechanical seal" });
  await post(`${M}/positions/${motor.id}/tasks`, { name: "Grease", interval: 1, unit: "months", last_done: "2020-01-01" });
  await post(`${M}/work-orders`, { position_id: seal.id, title: `Tree leak ${tag}` });
  // A unit fitted to the line, and a spare kept at the site. A fitting above a task restarts its
  // schedule (restart.py), so the unit went in back in 2019, before the motor was last greased:
  // the grease stays overdue.
  await post(`${M}/positions/${line.id}/fit`, { new_item: { name: `Tree unit ${tag}`, serial: `TU-${tag}` }, on: "2019-06-01" });
  const fitted = (await (await request.get(`${M}/positions/${line.id}`)).json()).fitted.item;
  const spare = await post(`${M}/items`, { name: `Tree spare ${tag}`, serial: `SP-${tag}` });
  await post(`${M}/items/${spare.id}/place`, { location_id: site.id });
  return { site, top, line, motor, seal, fitted, spare };
}

const row = (page, name) => page.getByRole("treeitem", { name: new RegExp(`^${name}`) });
// The tree's ⋯ menu beside the filter box (the levels, Show only), opened.
async function treeMenu(page) {
  const menu = page.getByRole("menu", { name: "Tree options" });
  if (!(await menu.isVisible())) await page.getByRole("button", { name: /^Tree options/ }).click();
  await expect(menu).toBeVisible();
  return menu;
}
// The Positions / Locations switch in the pane's heading.
const arrangeSwitch = (page) => page.getByRole("radiogroup", { name: "Arrange by" });
// Pick from it, and close it (Esc puts the focus back on its button).
async function fromTreeMenu(page, role, name) {
  const menu = await treeMenu(page);
  await menu.getByRole(role, { name, exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
}

test("the tree pane: open, close, levels, filter, and the panel for the row picked", async ({ page, request, problems }) => {
  const tag = `a${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.top.id}`);
  await expect(page.getByRole("heading", { name: "Explorer", exact: true })).toBeVisible();
  const tree = page.getByRole("tree", { name: "Positions" });
  await expect(tree).toBeVisible();

  // Picked from the address: the panel shows it, with what's inside rolled up.
  const top = row(page, `Tree plant ${tag}`);
  await expect(top).toHaveAttribute("aria-selected", "true");
  const panel = details(page);
  await expect(panel.getByRole("heading", { name: `Tree plant ${tag}` })).toBeVisible();
  await expect(panel.getByText("1 overdue inside")).toBeVisible();
  await expect(panel.getByText("1 open work order inside")).toBeVisible();
  // The heading's two controls, the "…" and Full screen; Open the full page is in the "…".
  await expect(page.locator(".tt-headslot .tt-actions > *")).toHaveCount(2);
  await expect(page.locator(".tt-headslot .tt-actions").getByRole("button", { name: "Full screen", exact: true })).toBeVisible();
  await expect((await headItem(page, "Open the full page"))).toHaveAttribute("href", `/asset-register/positions/${p.top.id}`);
  await page.keyboard.press("Escape");

  // Open and close with the arrow keys, and the levels.
  await top.focus();
  await expect(top).toHaveAttribute("aria-expanded", "true"); // the tops start open
  await page.keyboard.press("ArrowLeft");
  await expect(top).toHaveAttribute("aria-expanded", "false");
  await expect(row(page, `Tree line ${tag}`)).toHaveCount(0);
  await page.keyboard.press("ArrowRight");
  await expect(top).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("ArrowRight");
  await expect(row(page, `Tree line ${tag}`)).toBeFocused();
  await expect(row(page, `Tree line ${tag}`)).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("ArrowLeft");
  await expect(top).toBeFocused();
  await fromTreeMenu(page, "menuitemradio", "Open everything");
  await expect(row(page, `Tree seal ${tag}`)).toBeVisible();
  await expect(row(page, `Tree seal ${tag}`)).toHaveAttribute("aria-level", "4");
  await fromTreeMenu(page, "menuitemradio", "Open to level 1");
  await expect(row(page, `Tree line ${tag}`)).toHaveCount(0);

  // The filter keeps the path down to a match.
  await page.getByLabel("Filter the tree").fill(`Tree seal ${tag}`);
  await expect(page.getByText("1 match, shown with what they're inside")).toBeVisible();
  for (const name of ["plant", "line", "motor", "seal"]) await expect(row(page, `Tree ${name} ${tag}`)).toBeVisible();
  await row(page, `Tree seal ${tag}`).click();
  await expect(panel.getByRole("heading", { name: `Tree seal ${tag}` })).toBeVisible();
  await expect(panel.getByRole("button", { name: `Tree motor ${tag}` })).toBeVisible(); // the breadcrumb
  await expect(panel.getByRole("link", { name: new RegExp(`Tree leak ${tag}`) })).toBeVisible();
  await page.getByLabel("Filter the tree").fill("");

  // A breadcrumb, then a row in "Directly inside", picks that row in the tree.
  await panel.getByRole("button", { name: `Tree line ${tag}` }).click();
  await expect(panel.getByRole("heading", { name: `Tree line ${tag}` })).toBeVisible();
  await panel.getByRole("button", { name: `Tree motor ${tag}` }).click();
  await expect(panel.getByRole("heading", { name: `Tree motor ${tag}` })).toBeVisible();
  await expect(panel.getByText("1 overdue task")).toBeVisible();
  await expect(row(page, `Tree motor ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "the tree pane" });

  // The bare address names no asset: the Assets list, to pick one (the Explorer is always one asset).
  await open(page, "/asset-register/explorer");
  await expect(page).toHaveURL(/\/asset-register$/);
  await expect(page.getByRole("heading", { name: "Assets", level: 1 })).toBeVisible();
});

test("the Summary: facts, work as rows, what's inside sorted, and the row's own changes", async ({ page, request, problems }) => {
  const tag = `s${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.line.id}`);
  const panel = details(page);
  await expect(panel.getByRole("heading", { name: `Tree line ${tag}` })).toBeVisible();

  // Facts: a label/value card; the item fitted links to its page.
  const facts = panel.getByRole("region", { name: "Facts" });
  await expect(facts.getByRole("link", { name: `Tree unit ${tag}` })).toHaveAttribute("href", `/asset-register/items/${p.fitted.id}`);
  await expect(facts).toContainText(`Serial TU-${tag}`);

  // Directly inside: rows with their counts as chips; a row picks it in the tree.
  const inside = panel.getByRole("region", { name: "Directly inside" });
  await expect(inside.getByRole("button", { name: `Tree motor ${tag}` })).toBeVisible();
  await expect(inside.getByText("1 overdue")).toBeVisible();
  await expect(inside.getByRole("button", { name: "New position inside" })).toBeVisible();

  // The row's own changes at the foot.
  await expect(panel.getByRole("button", { name: "Rename…" })).toBeVisible();

  // The motor: its task as a row with an Overdue chip; Delete… offered (a delete takes the item out).
  await inside.getByRole("button", { name: `Tree motor ${tag}` }).click();
  await expect(panel.getByRole("heading", { name: `Tree motor ${tag}` })).toBeVisible();
  const work = panel.getByRole("region", { name: "Work" });
  await expect(work.getByText("Grease")).toBeVisible();
  await expect(work.getByText("Overdue", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: /^Delete…/ })).toBeEnabled();
  await expectHealthy(page, problems, { label: "the Summary tab" });
});

test("arranged by locations with the switch, and back by positions from the keyboard", async ({ page, request, problems }) => {
  const tag = `b${Date.now()}`;
  const p = await plant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.line.id}`);
  await expect(page.locator(".side-item.active")).toHaveText("Assets");
  // The heading: Positions / Locations (the one on shown) and «; no + button. The
  // ⋯ menu sits beside the filter box and has no Arrange by.
  const sw = arrangeSwitch(page);
  await expect(sw.getByRole("radio", { name: "Positions" })).toHaveAttribute("aria-checked", "true");
  await expect(sw.getByRole("radio", { name: "Locations" })).toHaveAttribute("aria-checked", "false");
  await expect(page.locator(".tp-title-row").getByRole("button", { name: /^New / })).toHaveCount(0);
  await expect(page.locator(".tp-search-row").getByRole("button", { name: /^Tree options/ })).toBeVisible();
  const menu = await treeMenu(page);
  await expect(menu.getByRole("menuitemradio", { name: "Locations" })).toHaveCount(0);
  await expect(menu.getByRole("menuitem", { name: "Classes" })).toHaveCount(0);
  await page.keyboard.press("Escape");

  await sw.getByRole("radio", { name: "Locations" }).click();
  await expect(page).toHaveURL(new RegExp(`/asset-register/explorer\\?arrange=locations&.*root=${p.site.id}$`));
  await expect(page.getByRole("tree", { name: "Locations" })).toBeVisible();
  await expect(sw.getByRole("radio", { name: "Locations" })).toHaveAttribute("aria-checked", "true");
  await expect(page.locator(".side-item.active")).toHaveText("Assets");
  // The position picked stays picked, shown inside its location.
  await expect(row(page, `Tree line ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expect(row(page, `Tree site ${tag}`)).toHaveAttribute("aria-expanded", "true");
  await row(page, `Tree site ${tag}`).click();
  const panel = details(page);
  await expect(panel.getByRole("heading", { name: `Tree site ${tag}` })).toBeVisible();
  await expect((await headItem(page, "Open the full page"))).toHaveAttribute("href", `/asset-register/locations/${p.site.id}`);
  await page.keyboard.press("Escape");
  await expectHealthy(page, problems, { label: "arranged by locations" });

  // The spare kept at the site is a row under it; found by serial; opened on its own page.
  await expect(row(page, `Tree spare ${tag}`)).toBeVisible();
  await page.getByLabel("Filter the tree").fill(`SP-${tag}`);
  await expect(page.getByText("1 match, shown with what they're inside")).toBeVisible();
  await row(page, `Tree spare ${tag}`).click();
  await expect(panel.getByText("Placed at")).toBeVisible();
  const full = (await headItem(page, "Open the full page"));
  await expect(full).toHaveAttribute("href", `/asset-register/items/${p.spare.id}`);
  await full.click();
  await expect(page.getByRole("heading", { name: `Tree spare ${tag}` })).toBeVisible();
  // Its breadcrumb goes back to the Explorer, by locations (where it's kept), with it picked.
  await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Explorer", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/asset-register/explorer\\?arrange=locations&sel=${p.spare.id}&root=${p.site.id}$`));
  await expect(row(page, `Tree spare ${tag}`)).toHaveAttribute("aria-selected", "true");
  await expectHealthy(page, problems, { label: "a spare by locations" });

  // From the keyboard: Tab reaches the radio that's on; ← chooses Positions, the focus stays on it.
  await row(page, `Tree site ${tag}`).click();
  await arrangeSwitch(page).getByRole("radio", { name: "Locations" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(page).toHaveURL(/arrange=positions/);
  await expect(page.getByRole("tree", { name: "Positions" })).toBeVisible();
  await expect(arrangeSwitch(page).getByRole("radio", { name: "Positions" })).toBeFocused();
  await expect(arrangeSwitch(page).getByRole("radio", { name: "Positions" })).toHaveAttribute("aria-checked", "true");
  await expectHealthy(page, problems, { label: "back by positions" });
});

test("adding at the top of the asset from the tree's last row, and the old addresses land", async ({ page, request, problems }) => {
  const tag = `d${Date.now()}`;
  const p = await plant(request, tag);
  // Positions: the last row adds a position at the top of the asset (at its place), whatever row is picked.
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.line.id}`);
  const add = page.getByRole("button", { name: `New position at Tree site ${tag}`, exact: true });
  await add.scrollIntoViewIfNeeded();
  await add.click();
  const pdialog = page.getByRole("dialog", { name: "New position" });
  await expect(pdialog).toBeVisible();
  await pdialog.getByRole("button", { name: "Cancel" }).click();
  // Locations: a location inside the asset's place.
  await arrangeSwitch(page).getByRole("radio", { name: "Locations" }).click();
  await page.getByRole("button", { name: `New location inside Tree site ${tag}`, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "New location" });
  await expectChosen(dialog.getByRole("combobox"), p.site.id);
  await dialog.getByLabel("Name").fill(`Tree new place ${tag}`);
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(dialog).toHaveCount(0);
  const made = row(page, `Tree new place ${tag}`);
  await expect(made).toHaveAttribute("aria-selected", "true");
  await expect(made).toHaveAttribute("aria-level", "2");
  // Filtering: no add row (what's added might not match).
  await page.getByLabel("Filter the tree").fill(tag);
  await expect(page.getByRole("button", { name: `New location inside Tree site ${tag}`, exact: true })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "adding at the top level" });

  // The old Positions, Items and Locations pages, with what their addresses carried
  // (Items and Flat are gone: the Items page, and by positions). One naming a row lands on that
  // row's asset alone (?root= after it: assetisolation.spec.js).
  for (const [from, want, entry] of [
    [`/asset-register/positions?sel=${p.line.id}`, `/asset-register/explorer?arrange=positions&sel=${p.line.id}`, "Assets"],
    // Naming no row: the Assets list (the Explorer is always one asset).
    ["/asset-register/positions?arrange=flat", "/asset-register", "Assets"],
    ["/asset-register/explorer?arrange=items", "/asset-register", "Assets"],
    ["/asset-register/items", "/asset-register", "Assets"],
    ["/items", "/asset-register", "Assets"],
    [`/asset-register/locations?sel=${p.site.id}`, `/asset-register/explorer?arrange=locations&sel=${p.site.id}`, "Assets"],
    ["/maintenance/items", "/asset-register", "Assets"],
  ]) {
    await open(page, from);
    await expect.poll(() => { const u = new URL(page.url()); return (u.pathname + u.search).replace(/&root=[^&]+$/, ""); }, { message: from }).toBe(want);
    await expect(page.locator(".side-item.active")).toHaveText(entry);
  }
  await expectHealthy(page, problems, { label: "old addresses" });
});

test("on a phone: the tree, then the panel, and back", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const p = await plant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.top.id}`);
  await phoneTree(page);  // a link that names a row opens its details: back to the tree
  const panel = details(page);
  await expect(page.getByRole("tree", { name: "Positions" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: `Tree plant ${tag}` })).toHaveCount(0);
  await row(page, `Tree plant ${tag}`).locator(".tp-nm").click();
  await expect(panel.getByRole("heading", { name: `Tree plant ${tag}` })).toBeVisible();
  await expect(page.getByRole("tree")).toBeHidden();
  const wide = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(wide, "the page scrolls sideways").toBeLessThanOrEqual(400);
  await page.goBack();
  await expect(page.getByRole("tree", { name: "Positions" })).toBeVisible();
  await expect(row(page, `Tree plant ${tag}`)).toBeVisible();
  // The arrow closes and opens a row without leaving the tree.
  await row(page, `Tree plant ${tag}`).locator(".tp-chev").click();
  await expect(row(page, `Tree line ${tag}`)).toHaveCount(0);
  await row(page, `Tree plant ${tag}`).locator(".tp-chev").click();
  await expect(row(page, `Tree line ${tag}`)).toBeVisible();
  await expect(page.getByRole("tree")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  // The heading: the switch and its 44 px targets; the search line: the box and ⋯ (44 px).
  for (const name of ["Positions", "Locations"]) {
    const b = await arrangeSwitch(page).getByRole("radio", { name }).boundingBox();
    expect(b.height).toBeGreaterThanOrEqual(44);
    expect(b.x + b.width).toBeLessThanOrEqual(400);
  }
  const dots = await page.getByRole("button", { name: /^Tree options/ }).boundingBox();
  expect(dots.height).toBeGreaterThanOrEqual(44);
  expect(dots.width).toBeGreaterThanOrEqual(44);
  expect(dots.x + dots.width).toBeLessThanOrEqual(400);
  // The tree's ⋯ menu: on screen, big enough to tap, and a filter in it works.
  const menu = await treeMenu(page);
  const mbox = await menu.boundingBox();
  expect(mbox.x).toBeGreaterThanOrEqual(0);
  expect(mbox.x + mbox.width).toBeLessThanOrEqual(400);
  const overdue = menu.getByRole("menuitemcheckbox", { name: "Overdue" });
  expect((await overdue.boundingBox()).height).toBeGreaterThanOrEqual(36);
  await overdue.click();
  await expect(overdue).toHaveAttribute("aria-checked", "true");
  await expect(row(page, `Tree motor ${tag}`)).toBeVisible(); // under level 2: the filter opened the way to it
  await expect(page.getByText(/shown with what they're inside · Showing only Overdue$/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(400);
  await menu.getByRole("menuitem", { name: "Reset to the usual view" }).click();
  await menu.getByRole("menuitem", { name: "Done" }).click();
  await expect(menu).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Tree options", exact: true })).toBeFocused();
  await expectHealthy(page, problems, { label: "the tree on a phone" });
});

// ---- a position's operating context on the Summary tab ------------------------------------
// The empty state, adding, editing (and cancelling), clearing, the six-line clamp
// with More / Less, a phone, and that items and the RCM tab don't get the card.
const CTX_PROMPT = "How is it used? Describe the load, the environment and the hours it runs.";

async function ctxPlant(request, tag) {
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), `${path}: ${res.status()}`).toBeTruthy();
    return res.json();
  };
  const pump = await post(`${M}/positions`, { name: `Ctx pump ${tag}`, description: "Centrifugal pump, 50 L/s" });
  await post(`${M}/positions/${pump.id}/fit`, { new_item: { name: `Ctx unit ${tag}`, serial: `CU-${tag}` }, on: "2025-06-02" });
  const fitted = (await (await request.get(`${M}/positions/${pump.id}`)).json()).fitted.item;
  return { pump, fitted };
}

const contextOf = async (request, id) => (await (await request.get(`${M}/positions/${id}`)).json()).operating_context;

test("Position inside, on a position's page: once made, its form closes on the new position's page", async ({ page, request, problems }) => {
  const tag = `in${Date.now()}`;
  const pump = await postOk(request, "/api/maintenance/positions", { name: `Dredge pump ${tag}` });
  await open(page, `/asset-register/positions/${pump.id}`);
  await page.getByRole("button", { name: "Position inside" }).click();
  const form = page.getByRole("dialog", { name: "New position" });
  await form.getByRole("textbox", { name: "Name" }).fill(`Impeller ${tag}`);
  await form.getByRole("button", { name: "Create position" }).click();
  await expect(page.getByRole("heading", { level: 1, name: `Impeller ${tag}` })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0); // left open, a second press made a second one
  await expectHealthy(page, problems, { label: "position inside" });
});

test("add, edit, cancel and clear a position's operating context", async ({ page, request, problems }) => {
  const tag = `o${Date.now()}`;
  const p = await ctxPlant(request, tag);
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  const panel = details(page);
  await expect(panel.getByRole("heading", { name: `Ctx pump ${tag}` })).toBeVisible();
  // The description stays the grey line under the name.
  await expect(panel.locator(".td-desc")).toHaveText("Centrifugal pump, 50 L/s");
  const card = panel.getByRole("region", { name: "Operating context" });
  await expect(card.getByRole("heading", { name: "Operating context" })).toBeVisible();
  await expect(card.getByText(CTX_PROMPT)).toBeVisible();
  await expect(card).not.toContainText(/duty/i);

  // Add: in place (the add row ending the section), Save, "✓ Saved", kept with its line breaks.
  await card.getByRole("button", { name: "Add the operating context", exact: true }).click();
  const box = card.getByRole("textbox", { name: "Operating context" });
  await expect(box).toBeFocused();
  await box.fill("Runs 20 hours a day.\nSalt air; summers to 35 °C.");
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await expect(card.getByRole("status")).toHaveText("✓ Saved");
  await expect(card.locator(".td-ctx-text")).toHaveText("Runs 20 hours a day.\nSalt air; summers to 35 °C.");
  await expect.poll(() => contextOf(request, p.pump.id)).toBe("Runs 20 hours a day.\nSalt air; summers to 35 °C.");
  await expect(panel.locator(".td-desc")).toHaveText("Centrifugal pump, 50 L/s");

  // Edit, then Cancel (and Esc): nothing changes.
  await card.getByRole("button", { name: /^Edit/ }).click();
  await box.fill("Something else");
  await card.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(card.locator(".td-ctx-text")).toHaveText("Runs 20 hours a day.\nSalt air; summers to 35 °C.");
  await card.getByRole("button", { name: /^Edit/ }).click();
  await box.fill("Something else again");
  await box.press("Escape");
  await expect(card.getByRole("textbox")).toHaveCount(0);
  await expect(card.getByRole("button", { name: /^Edit/ })).toBeFocused();
  expect(await contextOf(request, p.pump.id)).toBe("Runs 20 hours a day.\nSalt air; summers to 35 °C.");

  // Edit and save; still there after a reload.
  await card.getByRole("button", { name: /^Edit/ }).click();
  await box.fill("Standby pump; started weekly for an hour.");
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await expect(card.getByRole("status")).toHaveText("✓ Saved");
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  await expect(card.locator(".td-ctx-text")).toHaveText("Standby pump; started weekly for an hour.");

  // Long text: clamped, Show all shows it all, Show less folds it again.
  await card.getByRole("button", { name: /^Edit/ }).click();
  await box.fill(Array.from({ length: 12 }, (_, i) => `Line ${i + 1} about the load and the site.`).join("\n"));
  await card.getByRole("button", { name: "Save", exact: true }).click();
  const more = card.getByRole("button", { name: /^Show all/ });
  await expect(more).toBeVisible();
  const clamped = (await card.locator(".td-ctx-text").boundingBox()).height;
  await more.click();
  await expect(card.getByRole("button", { name: /^Show less/ })).toHaveAttribute("aria-expanded", "true");
  expect((await card.locator(".td-ctx-text").boundingBox()).height).toBeGreaterThan(clamped * 1.5);
  await card.getByRole("button", { name: /^Show less/ }).click();
  await expect(more).toBeVisible();

  // Clear: back to the empty state.
  await card.getByRole("button", { name: /^Edit/ }).click();
  await box.fill("");
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await expect(card.getByRole("status")).toHaveText("✓ Cleared");
  await expect(card.getByText(CTX_PROMPT)).toBeVisible();
  await expect.poll(() => contextOf(request, p.pump.id)).toBe("");
  await expectHealthy(page, problems, { label: "the operating context card" });
});

test("items don't get the card, and the RCM tab doesn't show it", async ({ page, request, problems }) => {
  const tag = `i${Date.now()}`;
  const p = await ctxPlant(request, tag);
  await request.patch(`${M}/positions/${p.pump.id}`, { data: { operating_context: `Dusty; runs on demand ${tag}.` } });
  // An item's row: a spare kept at a place, under Locations (an item with no home is in no asset).
  const loose = await (await request.post(`${M}/items`, { data: { name: `Ctx loose ${tag}` } })).json();
  const store = await (await request.post(`${M}/locations`, { data: { name: `Ctx store ${tag}` } })).json();
  await request.post(`${M}/items/${loose.id}/place`, { data: { location_id: store.id } });
  await open(page, `/asset-register/explorer?arrange=locations&sel=${loose.id}`);
  const panel = details(page);
  await expect(panel.getByRole("heading", { name: `Ctx loose ${tag}` })).toBeVisible();
  await expect(panel.getByRole("region", { name: "Operating context" })).toHaveCount(0);

  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}`);
  await expect(panel.getByRole("region", { name: "Operating context" }).getByText(`Dusty; runs on demand ${tag}.`)).toBeVisible();
  await open(page, `/asset-register/explorer?arrange=positions&sel=${p.pump.id}&tab=rcm`);
  await expect(page.getByRole("treegrid", { name: /and their RCM/ })).toBeVisible();
  await expect(page.getByText(`Dusty; runs on demand ${tag}.`)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Operating context" })).toHaveCount(0);
  await expectHealthy(page, problems, { label: "items and the RCM tab" });
});

test("on a phone: the card fits and edits in place", async ({ page, request, problems }) => {
  const tag = `p${Date.now()}`;
  const p = await ctxPlant(request, tag);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.pump.id}`);
  await page.getByRole("treeitem", { name: new RegExp(`^Ctx pump ${tag}`) }).locator(".tp-nm").click();
  const card = page.getByRole("region", { name: "Details" }).getByRole("region", { name: "Operating context" });
  await card.getByRole("button", { name: "Add the operating context", exact: true }).click();
  await card.getByRole("textbox", { name: "Operating context" }).fill("Outdoors, wet season flooding; 12 hours a day.");
  const save = card.getByRole("button", { name: "Save", exact: true });
  expect((await save.boundingBox()).height).toBeGreaterThanOrEqual(36);
  expect(await page.evaluate(() => document.documentElement.scrollWidth), "the page scrolls sideways").toBeLessThanOrEqual(400);
  await save.click();
  await expect(card.getByRole("status")).toHaveText("✓ Saved");
  await expect(card.locator(".td-ctx-text")).toHaveText("Outdoors, wet season flooding; 12 hours a day.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth), "the page scrolls sideways").toBeLessThanOrEqual(400);
  await page.goBack();
  await expect(page.getByRole("tree", { name: "Positions" })).toBeVisible();
  await expectHealthy(page, problems, { label: "the operating context card on a phone" });
});

// Add a counter… (#1006): on an asset's Summary, under Measurements, never a dialog: what it counts,
// its first reading and a line saying which parts it ages (the starter's life is in starts).
test("Add a counter… on an asset's Summary says which parts it ages and saves its first reading", async ({ page, request, problems }) => {
  const tag = `c${Date.now()}`;
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const set = await post(`${M}/positions`, { name: `Gen set ${tag}` });
  const starter = await post(`${M}/positions`, { name: `Starter ${tag}`, parent_id: set.id });
  const model = await post("/api/models/from-params", { name: `Starter life ${tag}`, distribution: "weibull", unit: "starts",
    params: [{ name: "alpha", value: 1500 }, { name: "beta", value: 1.5 }] });
  await post(`${M}/positions/${starter.id}/models`, { model_id: model.id, model_type: "model" });
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, `/asset-register/explorer?arrange=positions&root=${set.id}&sel=${set.id}`);
    if (width <= 720) await page.locator(`.tp-row[data-key="${set.id}"] .tp-nm`).click();
    const meas = page.getByRole("region", { name: "Measurements", exact: true });
    await meas.getByRole("button", { name: "Add a counter…" }).click();
    const form = page.getByRole("form", { name: `Add a counter at Gen set ${tag}` });
    await expect(page.getByRole("dialog")).toHaveCount(0);
    // The Summary's slower parts push the form down as they arrive, and an open list closes once its
    // control is out of sight: wait for them before opening it.
    await page.waitForLoadState("networkidle");
    await form.getByRole("button", { name: "Counts" }).or(form.getByLabel("Counts")).first().click();
    await page.getByRole("option", { name: "starts", exact: true }).click();
    await expect(form).toContainText(`It ages Starter ${tag}: its life is in starts.`);
    if (process.env.SMOKE_SHOTS_DIR) await form.screenshot({ path: `${process.env.SMOKE_SHOTS_DIR}/add-counter-${width}.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    // The first reading starts blank (a 0 there once took "2900" as 29,000): Add counter waits for it.
    const first = form.getByRole("textbox", { name: "First reading" });
    await expect(first).toHaveValue("");
    // Read on starts at today, written as every date on the page is ("2 Dec 2026"), never a blank dd/mm/yyyy.
    await expect(form.getByLabel("Read on")).toHaveValue(/^\d{1,2} [A-Z][a-z]{2} \d{4}$/);
    await expect(form.getByRole("button", { name: "Add counter" })).toBeDisabled();
    if (width > 720) {
      await first.click();
      await page.keyboard.type("2,900");
      await expect(form.getByRole("textbox", { name: "First reading" })).toHaveValue("2,900");
      await form.getByLabel("Read on").fill("02/06/2025");
      await form.getByLabel("Read on").press("Tab");
      await form.getByRole("button", { name: "Add counter" }).click();
      await expect(form).toHaveCount(0);
      // Listed at once, with its reading; Readings… adds a backdated one under it, with the history.
      const listed = page.getByRole("region", { name: "Measurements", exact: true });
      await expect(listed).toContainText("2,900 starts");
      await listed.getByRole("button", { name: /^Add a reading to Starts counter/ }).click();
      const add = page.getByRole("form", { name: "Add a reading to Starts counter" });
      await expect(add).toContainText("counted from the start of that day");
      await add.getByRole("textbox", { name: "Reading" }).fill("3 100");
      await add.getByLabel("Read on").fill("01/09/2025");
      await add.getByLabel("Read on").press("Tab");
      await add.getByRole("button", { name: "Add reading" }).click();
      await expect(listed).toContainText("3,100");
      await expect(listed).toContainText("read 1 Sep 2025");
      await expect(listed).toContainText("2 Jun 2025");
      await expectHealthy(page, problems, { label: "Add a counter" });
    } else {
      await form.getByRole("button", { name: "Cancel" }).click();
    }
  }
});

// The Explorer aggregates downwards: a counter on a part below shows on the position's Summary,
// under Measurements with where it lives, and Here and below counts it.
test("a counter on a part below shows on the Summary with where it lives", async ({ page, request, problems }) => {
  const tag = `cb${Date.now()}`;
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const pump = await post(`${M}/positions`, { name: `Booster pump ${tag}` });
  const seal = await post(`${M}/positions`, { name: `Seal ${tag}`, parent_id: pump.id });
  const meter = await post(`${M}/positions/${seal.id}/points`, { name: `Seal hours ${tag}`, kind: "counter", unit: "hours" });
  await post(`${M}/points/${meter.id}/readings`, { value: 2010 });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${pump.id}&sel=${pump.id}`);
  const meas = page.getByRole("region", { name: "Measurements", exact: true });
  await expect(meas).toContainText(`Seal hours ${tag}`);
  await expect(meas).toContainText("2,010 hours");
  await expect(meas.locator(".where-lives-name")).toHaveText(`Seal ${tag}`);
  await expect(meas).not.toContainText("Nothing measured here yet");
  await expect(page.getByRole("region", { name: "Here and below" })).toContainText("1 measurement point");
  await expectHealthy(page, problems, { label: "counter below on Summary" });
});

// Setup on many parts (#1011, persona runs SYS-BLD-01/03, PLN-BLD-02): one saved life on several
// positions at once, picked by a name like "Motor *", in the table area, never a dialog.
test("Use on several positions…: one life model on every motor, matched by name", async ({ page, request, problems }) => {
  const tag = `u${Date.now()}`;
  const post = async (path, data) => {
    const res = await request.post(path, { data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const drone = await post(`${M}/positions`, { name: `Drone ${tag}` });
  const motors = [];
  for (const n of [1, 2, 3]) motors.push(await post(`${M}/positions`, { name: `Motor ${n}`, parent_id: drone.id }));
  await post(`${M}/positions`, { name: "Spray pump", parent_id: drone.id });
  const model = await post("/api/models/from-params", { name: `Motor life ${tag}`, distribution: "exponential", unit: "hours",
    params: [{ name: "failure_rate", value: 0.0002 }] });
  await post(`${M}/positions/${motors[0].id}/models`, { model_id: model.id, model_type: "model" });
  for (const [width, height] of [[400, 860], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await open(page, `/asset-register/explorer?arrange=positions&root=${drone.id}&sel=${motors[0].id}&tab=models`);
    const row = page.locator(".tp-row", { has: page.locator(".tp-nm", { hasText: `Motor life ${tag}` }) });
    await row.locator(".tp-nm").click({ button: "right" });
    const menu = page.getByRole("menu").last();
    const item = menu.getByRole("menuitem", { name: "Use on several positions…" });
    if (!(await item.count())) await menu.getByRole("menuitem", { name: "More" }).click();
    await page.getByRole("menuitem", { name: "Use on several positions…" }).click();
    const pane = page.getByRole("region", { name: "Use on several positions" });
    await expect(pane).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    // Motor 1 has it already: shown, ticked and greyed.
    await expect(pane.getByRole("checkbox", { name: /^Motor 1/ })).toBeDisabled();
    await pane.getByLabel("Names like").fill("Motor *");
    await expect(pane.getByRole("checkbox", { name: /Spray pump/ })).toHaveCount(0);
    await pane.getByRole("checkbox", { name: "Every position matching (2)" }).check();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (width > 720) {
      await pane.getByRole("button", { name: "Attach to 2 positions" }).click();
      await expect(pane).toContainText(`Attached Motor life ${tag} to 2 positions.`);
      await pane.getByRole("button", { name: "Done" }).click();
      await expect(pane).toHaveCount(0);
      const res = await request.get(`${M}/position-models?within=${drone.id}`);
      const links = (await res.json()).links.filter((l) => l.model_id === model.id);
      expect(links.map((l) => l.position_id).sort()).toEqual(motors.map((m) => m.id).sort());
      await expectHealthy(page, problems, { label: "Use on several positions" });
    } else {
      await pane.getByRole("button", { name: /Back|Cancel/ }).first().click();
    }
  }
});

// The tree's last row offers Add several… beside New position inside (a product's eight motors),
// and a position with no class gets one where its costs are, then the costs (#1011).
test("Add several… from the tree's last row, and a class set where the costs are", async ({ page, request, problems }) => {
  const tag = `a${Date.now()}`;
  const res = await request.post(`${M}/positions`, { data: { name: `Dredge ${tag}` } });
  const dredge = await res.json();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${dredge.id}`);
  await page.locator(".tp-addrow-several").click();
  // A list of parts with their lives, pasted with its heading; the other way makes numbered ones.
  const list = page.getByRole("form", { name: `Add a list of parts inside Dredge ${tag}` });
  await list.getByRole("textbox", { name: "Part, row 1" }).evaluate((el, text) => {
    const data = new DataTransfer();
    data.setData("text", text);
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  }, "Part\tScale\tShape\nImpeller\t9,000\t2.1\nGearbox\t30,000\t1.6\nHull");
  await list.getByRole("button", { name: "Add 3 parts and 2 life models" }).click();
  await expect(page.getByText(`Added 3 positions and 2 life models inside Dredge ${tag}.`)).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Undone: 3 positions taken back.")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Done" }).click();
  await page.locator(".tp-addrow-several").click();
  await page.getByRole("radio", { name: "Like parts, numbered" }).click();
  await expect(page.getByRole("form", { name: `Add several positions inside Dredge ${tag}` })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  // No class yet: the costs fold asks for one, in place.
  const costs = page.locator(".class-costs");
  await costs.getByRole("button", { name: /Failure and replacement costs/ }).click();
  await costs.getByRole("combobox", { name: "Class" }).fill(`Dredge impeller ${tag}`);
  await costs.getByRole("button", { name: "Set the class" }).click();
  await expect(costs.getByRole("form", { name: `Costs of a Dredge impeller ${tag}` })).toBeVisible();
  await expectHealthy(page, problems, { label: "Class from the costs fold" });
});
