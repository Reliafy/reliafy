// Products and Items: the product's page (the tree on its design, its
// facts and sections on the product's Summary, no maintenance tabs), Build an item
// (check first: the positions it will make; then build; the same serial again
// is refused in plain words), the item's page, the failure reports rolled up
// across the items, linking to each on its item, and the Items list with its
// filters. The Assets list leaves the products' trees out. At 400 px nothing
// scrolls the page sideways. smoke/seed.js adds the smoke test pump skid first (there is
// no ready-made product to add: nothing on Products, Assets or the Explorer offers one).
//
// With SMOKE_SHOTS_DIR set, it also saves screenshots there (for the pull request).
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { EXPLORER_PARTS_CLASSES_TABS } from "../src/explorerTabs.js";
import { SMOKE_PRODUCT } from "./seed.js";
import { focusItem, subItem } from "./explorer.js";

// One after another: building an item writes its tree in steps, and the Assets list is checked meanwhile.
test.describe.configure({ mode: "serial" });

const M = "/api/maintenance";
const NAME = new RegExp(`^${SMOKE_PRODUCT}`);
const seeded = async (request) => {
  const { products } = await (await request.get(`${M}/products`)).json();
  const product = products.find((p) => p.name === SMOKE_PRODUCT);
  expect(product, "the seeded smoke test pump skid").toBeTruthy();
  return product;
};
const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const shot = async (page, name) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};
const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
// A tab of the panel: on a phone the tabs row shows whole tabs only, so one
// out of view is reached with the row's right arrow, as a person would.
const pickTab = async (page, name) => {
  const tab = page.getByRole("tab", { name, exact: true });
  await expect(page.getByRole("tab", { name: "Summary", exact: true })).toBeVisible();
  for (let i = 0; i < 6; i++) {
    try {
      await tab.click({ timeout: 1500 });
      break;
    } catch {
      await page.getByRole("button", { name: "Scroll tabs right" }).first().click();
    }
  }
  return expect(tab).toHaveAttribute("aria-selected", "true");
};

for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`Products at ${width} px: the seeded product, the tree on its design, Build an item, the item and the reports roll-up`, async ({ page, request, problems }) => {
    test.setTimeout(300000);
    await page.setViewportSize({ width, height });
    const w = width;
    const phone = width < 600;
    // The seeded pump skid (smoke/seed.js), opened from the Products list.
    const product = await seeded(request);
    await open(page, "/products");
    await expect(page.getByRole("heading", { name: "Products", level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: /Survey quadcopter/ })).toHaveCount(0);
    await shot(page, `${w}-products-landing`);
    await page.getByRole("link", { name: SMOKE_PRODUCT, exact: true }).first().click();
    await expect(page).toHaveURL(new RegExp(`/products/${product.id}(\\?|$)`));

    // The product's page is the tree on its design, as Assets › Explorer is:
    // no page header or page tabs, the tree's title the product's name.
    await expect(page.locator(".tp-title")).toContainText(SMOKE_PRODUCT);
    await expect(page.getByRole("tab", { name: "Functional structure" })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Items", exact: true })).toHaveCount(0);
    await expect(page.locator(".pp-head")).toHaveCount(0);
    await expect(page.getByRole("treeitem", { name: /^Drive/ }).first()).toBeVisible();
    await expect(page.getByRole("treeitem", { name: /^Pump station|^Depot conveyor/ })).toHaveCount(0);
    // The Positions / Locations switch (its layout is the design's locations), opening on Positions;
    // the tree's last row adds inside the product.
    await expect(page.getByRole("radiogroup", { name: "Arrange by" }).getByRole("radio", { name: "Positions" })).toHaveAttribute("aria-checked", "true");
    // No Classes there: nothing is fitted in a design (an asset's own tree has it).
    await expect(page.getByRole("radiogroup", { name: "Arrange by" }).getByRole("radio", { name: "Classes" })).toHaveCount(0);
    await expect(page.locator(".tp-addrow")).toHaveText(new RegExp(`^\\+New position inside ${SMOKE_PRODUCT}`));
    // At most one h1: the product's row's name.
    expect(await page.getByRole("heading", { level: 1 }).count()).toBeLessThanOrEqual(1);
    if (phone) await page.getByRole("treeitem", { name: NAME }).first().click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText(SMOKE_PRODUCT);
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
    // The product's own row is headed "Product" (its design's positions stay "Position").
    await expect(page.locator(".tt-kind").first()).toHaveText("Product");
    // A design has no maintenance of its own: no Signals tab. Parts and Classes are hidden tabs for
    // now (the parts list is the Summary's Bill of materials).
    await expect(page.getByRole("tab", { name: "RCM" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Parts", exact: true })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Classes" })).toHaveCount(0);
    // A product has its own Field reports tab: the reports on the items built from it (in the row
    // or folded into "⋯ N", whose name lists it).
    await expect(page.getByRole("tab", { name: /Field reports/ })).toHaveCount(1);
    await expect(page.getByRole("tab", { name: "Signals" })).toHaveCount(0);
    // The product's facts, in place of an asset's (nothing fitted, no location, no work).
    const facts = page.getByRole("region", { name: "Facts", exact: true });
    await expect(facts).toContainText("Revision");
    await expect(facts).toContainText("SMOKE-SKID");
    await expect(facts).not.toContainText("Location");
    await expect(page.getByRole("region", { name: "Work", exact: true })).toHaveCount(0);
    await shot(page, `${w}-product-structure`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // Built items: on the product's Summary; Build an item checks first, then builds.
    // Its own count is the first: Revisions, a section inside it, has one too.
    const built = page.getByRole("region", { name: "Built items", exact: true });
    // The count shows once the items have loaded. On a busy CI runner (four workers on one
    // server) that request has taken over 10 s, so wait for it to finish first.
    await expect(built.getByText("Loading…")).toHaveCount(0, { timeout: 45_000 });
    await expect(built.locator(".psec-count").first()).toHaveText(/^\d+$/);
    const before = Number(await built.locator(".psec-count").first().textContent());
    expect(before).toBeGreaterThanOrEqual(3);
    await built.scrollIntoViewIfNeeded();
    await shot(page, `${w}-product-items`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    const serial = `S${width}-${Date.now() % 100000}`;
    await built.getByRole("button", { name: "Build an item…" }).click();
    const dialog = page.getByRole("dialog", { name: /Build an item/ });
    await dialog.getByLabel("Serial number").fill(serial);
    // The day it was built (#1003): no default, so its parts don't count as new today.
    await dialog.getByRole("textbox", { name: "Built on", exact: true }).fill("02/06/2025");
    await dialog.getByRole("textbox", { name: "Built on", exact: true }).press("Tab");
    await dialog.getByRole("button", { name: "Check" }).click();
    await expect(dialog).toContainText(/\d+ positions/);
    await expect(dialog).toContainText("fitted new at the top on 2 Jun 2025");
    await expect(dialog.locator(".pp-paths")).toContainText(`· ${serial} › Drive › Motor 1`);
    await shot(page, `${w}-build-dry-run`);
    await dialog.getByRole("button", { name: "Build item" }).click();
    await expect(dialog).toBeHidden({ timeout: 120000 }); // copies the design's tree: slow on a busy machine
    await expect(built.locator(".psec-count").first()).toHaveText(String(before + 1), { timeout: 60000 });
    await expect(page.locator(".pp-said")).toContainText(`Built ${SMOKE_PRODUCT}`);
    // Several at once: a run of serials, checked together and built one after another.
    await built.getByRole("button", { name: "Build an item…" }).click();
    await dialog.getByLabel("Serial number").fill(`${serial}-01 to ${serial}-03`);
    await dialog.getByRole("checkbox", { name: "Date unknown" }).check();
    await dialog.getByRole("button", { name: "Check" }).click();
    await expect(dialog).toContainText(`3 items: ${serial}-01, ${serial}-02, ${serial}-03`, { timeout: 30000 });
    await shot(page, `${w}-build-several`);
    await dialog.getByRole("button", { name: "Build 3 items" }).click();
    await expect(dialog).toBeHidden({ timeout: 120000 });
    await expect(built.locator(".psec-count").first()).toHaveText(String(before + 4), { timeout: 60000 });
    await expect(page.locator(".pp-said")).toContainText(`Built 3 items (${serial}-01, ${serial}-02 and ${serial}-03)`);
    // The same serial again: refused, in plain words.
    await built.getByRole("button", { name: "Build an item…" }).click();
    await dialog.getByLabel("Serial number").fill(serial);
    await dialog.getByRole("checkbox", { name: "Date unknown" }).check();
    await dialog.getByRole("button", { name: "Check" }).click();
    await expect(dialog).toContainText(`Serial ${serial} is already used by an item of`);
    await dialog.getByRole("button", { name: "Cancel" }).click();
    problems.length = 0; // the refusal's 422 is the page working, not an error

    // Failure reports: rolled up across the items on the Summary, each with its item and place in the design.
    const rollup = page.getByRole("region", { name: "Failure reports on the built items" }).locator(".pp-rollup");
    await expect(rollup).toContainText("2 reports across the items, 2 open");
    await expect(rollup).toContainText("Drive › Motor 1");
    await expect(rollup).toContainText("A report is about an item");
    await rollup.scrollIntoViewIfNeeded();
    await shot(page, `${w}-product-reports`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // Analyses of this design: its RBD, built from its tree.
    const analyses = page.getByRole("region", { name: "Analyses of this design" });
    await expect(analyses.getByRole("link", { name: `${SMOKE_PRODUCT} (from the tree)` })).toBeVisible();
    await analyses.scrollIntoViewIfNeeded();
    await shot(page, `${w}-product-analysis`);

    // A report opens on its item's tree, on the Failure reports tab.
    await rollup.getByRole("link", { name: /^FR-/ }).first().click();
    await expect(page).toHaveURL(/\/asset-register\/explorer\?.*root=.*tab=reports/);
    await expect(page.locator(".fr-detail")).toBeVisible();
    await shot(page, `${w}-report-on-item`);

    // The parts list: the product's Summary holds it as its Bill of materials (the tree's Parts tab is
    // hidden for now, so an earlier ?tab=parts lands on the Summary), with no stock.
    await open(page, `/products/${product.id}?tab=parts`);
    await expect(page).not.toHaveURL(/view=parts/);
    if (phone) await page.getByRole("treeitem", { name: NAME }).first().click();
    await expect(page.getByRole("tab", { name: "Parts", exact: true })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Summary", exact: true })).toHaveAttribute("aria-selected", "true");
    const bom = page.getByRole("region", { name: "Bill of materials", exact: true });
    await bom.scrollIntoViewIfNeeded();
    await expect(bom.getByRole("link", { name: "SMOKE-M30" }).first()).toBeVisible();
    // No stock columns and nothing installed: the bill of materials as designed.
    await expect(bom.getByRole("heading", { name: "Quantities rolled up" })).toBeVisible();
    await expect(bom.getByRole("columnheader", { name: "On hand" })).toHaveCount(0);
    await expect(bom.getByRole("columnheader", { name: /^Installed/ })).toHaveCount(0);
    await shot(page, `${w}-product-parts`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);

    // An item built from it, from the product's Built items: its tree, with its hours and missions, and its own
    // page (Its details) beside it: under Items, with its product.
    await open(page, `/products/${product.id}?tab=items`);
    await expect(page).not.toHaveURL(/tab=items/);
    if (phone) await page.getByRole("treeitem", { name: NAME }).first().click();
    const own = page.getByRole("region", { name: "Built items", exact: true }).getByRole("row", { name: /0007/ });
    await expect(own.getByRole("link", { name: "0007", exact: true })).toHaveAttribute("href", /\/asset-register\/explorer\?arrange=positions&root=/);
    await own.getByRole("link", { name: "Its details" }).click();
    await expect(page).toHaveURL(/\/asset-register\/items\//);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("· 0007");
    await expect(page.getByRole("link", { name: "Its tree", exact: true })).toBeVisible();
    await shot(page, `${w}-item-page`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await expectHealthy(page, problems, { label: `products ${w}` });
  });
}

// The seeded pump skid's functional structure's FME(C)A tab works as on the Explorer (scored rows, the row menus of a design,
// Focus on incomplete rows, the print view and back), at both widths.
for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`a product's FME(C)A at ${width} px`, async ({ page, request, problems }) => {
    test.setTimeout(120000);
    await page.setViewportSize({ width, height });
    const product = await seeded(request);
    // Motor 1 picked (its row in view): it holds the design's two scored failure modes.
    const { positions } = await (await request.get(`${M}/tree`)).json();
    const drive = positions.find((p) => p.name === "Drive" && p.parent_id === product.id);
    const motor = positions.find((p) => p.name === "Motor 1" && p.parent_id === drive?.id);
    expect(motor, "the pump skid's Motor 1").toBeTruthy();
    await open(page, `/products/${product.id}?view=fmea&sel=${motor.id}`);
    await expect(page.getByRole("tab", { name: "FME(C)A" })).toHaveAttribute("aria-selected", "true");
    if (width < 600) {
      // A phone: the tree, the FME(C)A tab picked; nothing scrolls the page sideways.
      await expect(page.getByText(SMOKE_PRODUCT).first()).toBeVisible();
      await shot(page, `${width}-product-fmea`);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      await expectHealthy(page, problems, { label: `product fmea ${width}` });
      return;
    }
    const table = page.getByRole("treegrid", { name: /and their FME\(C\)A/ });
    await expect(table).toBeVisible();
    // A position's row sums up its own failure modes: Motor 1's two, both scored.
    await expect(table.getByRole("row", { name: /^Motor 1/ }).first()).toContainText("2 of 2 scored");
    await shot(page, `${width}-product-fmea`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    // The design's top row: its FME(C)A menu, with no failure report (a report is about an item).
    const top = table.getByRole("row", { name: NAME }).first();
    await top.locator(".tt-tree").click({ button: "right" });
    const menu = page.getByRole("menu", { name: new RegExp(`^Actions for ${SMOKE_PRODUCT}`) });
    // As on the Explorer's FME(C)A tab: the general section, Add function, Import worksheet… (Export CSV and
    // Print view under More ›), Delete… last.
    await expect(menu.getByRole("menuitem")).toHaveText(["Open", /^Rename…/, /^Move to…/, "Focus", "Pin this branch", "Copy link", "Add function", /^Import worksheet…/, "More", "Delete…"]);
    await page.keyboard.press("Escape");
    // The RCM tab: Focus on incomplete rows on the design (the winding mode has no decision, on purpose).
    await page.getByRole("tab", { name: "RCM" }).click();
    const rcm = page.getByRole("treegrid", { name: /and their RCM/ });
    await rcm.getByRole("row", { name: NAME }).first().locator(".tt-tree").click({ button: "right" });
    await (await focusItem(page, menu, "Focus on incomplete rows")).click();
    await expect(page.locator(".sr-only[role='status']")).toContainText(new RegExp(`Collapsed the rest of the tree: \\d+ incomplete rows? under ${SMOKE_PRODUCT}`));
    await expect(rcm.getByRole("row", { name: /^Failure mode: / }).first()).toBeVisible();
    await shot(page, `${width}-product-rcm-incomplete`);
    // The print view of a design position, from the FME(C)A tab, and Back to the product's tab.
    await page.getByRole("tab", { name: "FME(C)A" }).click();
    await top.locator(".tt-tree").click({ button: "right" });
    await (await subItem(page, menu, "More", "Print view")).click();
    await expect(page).toHaveURL(new RegExp(`/asset-register/positions/${product.id}/fmea$`));
    const sheet = page.locator(".fm-print table");
    await expect(sheet).toBeVisible();
    await expect(sheet.getByRole("row", { name: /Bearing seizure/ }).first()).toContainText("216");
    await shot(page, `${width}-product-fmea-print`);
    await page.getByRole("button", { name: "Back" }).click();
    await expect(page).toHaveURL(new RegExp(`/products/${product.id}\\?.*view=fmea`));
    await expectHealthy(page, problems, { label: `product fmea ${width}` });
  });
}

test("Assets leaves the products' designs and items' trees out", async ({ page, request, problems }) => {
  const places = await (await request.get(`${M}/places`)).json();
  const tree = await (await request.get(`${M}/tree`)).json();
  const inProducts = tree.positions.filter((p) => p.design || p.design_position_id).map((p) => p.id);
  expect(inProducts.length).toBeGreaterThan(0);
  for (const id of inProducts) expect(places.not_placed.position_ids).not.toContain(id);
  for (const [width, height] of [[1440, 900], [400, 860]]) {
    await page.setViewportSize({ width, height });
    // The Explorer is always one asset: each place's tree leaves them out too.
    // A place with positions in it (other tests add empty places, in any order).
    const withTree = places.places.find((pl) => (pl.positions || 0) > 0);
    expect(withTree, "a place with positions in it").toBeTruthy();
    await open(page, `/asset-register/explorer?arrange=positions&root=${withTree.id}`);
    await expect(page.getByRole("treeitem").first()).toBeVisible();
    await expect(page.getByRole("treeitem", { name: NAME })).toHaveCount(0);
    await open(page, "/asset-register");
    await expect(page.getByRole("heading", { name: "Assets", level: 1 })).toBeVisible();
    await shot(page, `${width}-assets-landing`);
  }
  await expectHealthy(page, problems, { label: "assets without products" });
});

// No ready-made product anywhere on Assets: not in its ⋯ menu, not on its empty page.
test("Assets offers no ready-made product", async ({ page, problems }) => {
  await open(page, "/asset-register");
  await expect(page.getByRole("heading", { name: "Assets", level: 1 })).toBeVisible();
  // Its ⋯ menu has the Excel import and export (every asset's tree), and no ready-made product.
  await page.locator(".section-header").getByRole("button", { name: "More actions" }).click();
  await expect(page.locator(".ovm-menu .ovm-item")).toHaveText(["Import from Excel…", "Export to Excel…"]);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: /Survey quadcopter|sample truck/ })).toHaveCount(0);
  await page.route("**/api/maintenance/places", (route) => route.fulfill({
    json: { places: [], not_placed: { positions: 0, items: 0, position_ids: [] }, horizon_days: 30 } }));
  // Items built from products are listed on Assets too: none here, whatever other tests built.
  await page.route("**/api/maintenance/items/of-products*", (route) => route.fulfill({ json: { items: [] } }));
  for (const [width, height] of [[1440, 900], [400, 860]]) {
    await page.setViewportSize({ width, height });
    await open(page, "/asset-register");
    const empty = page.locator(".empty-state");
    await expect(empty).toContainText("No assets yet");
    await expect(empty).not.toContainText(/quadcopter|sample/i);
    await expect(empty.getByRole("button", { name: "New asset" })).toBeVisible();
    await shot(page, `${width}-assets-empty`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
  }
  await expectHealthy(page, problems, { label: "assets with no ready-made product" });
});

// With no products (the read answered empty here), the page says what a product is and offers New product and the guide.
test("the Products empty state offers New product and the guide", async ({ page, problems }) => {
  await page.route("**/api/maintenance/products", (route) => (route.request().method() === "GET"
    ? route.fulfill({ json: { products: [] } }) : route.continue()));
  await page.route("**/api/maintenance/items/overview*", (route) => route.fulfill({
    json: { items: [], total: 0, limit: 100, offset: 0 } }));
  for (const [width, height] of [[1440, 900], [400, 860]]) {
    await page.setViewportSize({ width, height });
    await open(page, "/products");
    const empty = page.locator(".empty-state");
    await expect(empty).toContainText("No products yet");
    await expect(empty.getByRole("button", { name: "New product" })).toBeVisible();
    await expect(empty).not.toContainText(/quadcopter/i);
    await expect(empty.getByRole("button", { name: "How products and items work" })).toBeVisible();
    await shot(page, `${width}-products-empty`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
  }
  await expectHealthy(page, problems, { label: "empty products" });
});

// Assets and Products: two landing pages of one shape (RegisterList), and the
// asset tree's Parts and stock and Classes tabs (they were pages of their
// own; hidden for now, EXPLORER_PARTS_CLASSES_TABS), each scoped to the row picked, with "Show all" for everything.
// smoke/seed.js puts a plain position in the smoke-test depot.
for (const [width, height] of [[1440, 900], [400, 860]]) {
  test(`Assets and Products landing pages share one shape at ${width} px`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height });
    const shape = {};
    for (const [path, title, action, first] of [
      ["/asset-register", "Assets", "New asset", "Asset"],
      ["/products", "Products", "New product", "Product"],
    ]) {
      await open(page, path);
      await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
      // The main action top right, one search, the counts line, one table.
      await expect(page.getByRole("button", { name: action }).first()).toBeVisible();
      await expect(page.getByRole("searchbox")).toHaveCount(1);
      await expect(page.locator(".section-tablebar .count")).toHaveText(/\d/);
      await expect(page.locator(".reg-list table")).toHaveCount(1);
      await expect(page.locator(".reg-list table thead th").first()).toHaveText(first);
      await expect(page.locator(".reg-list table tbody tr.is-clickable").first()).toBeVisible();
      // No links line under the header (Parts and stock and Classes are tabs of the tree, hidden for now).
      await expect(page.getByRole("navigation", { name: "The asset register" })).toHaveCount(0);
      shape[path] = await page.evaluate(() => {
        const t = document.querySelector(".reg-list table");
        const nums = [...t.querySelectorAll("thead th")].slice(1).map((th) => Math.round(th.getBoundingClientRect().width));
        return { nums, headerAction: !!document.querySelector(".page-head button, header button") };
      });
      await shot(page, `${width}-landing-${title.toLowerCase()}`);
      expect(await sideways(page)).toBeLessThanOrEqual(0);
    }
    if (width > 600) {
      // The number columns are the same width on both (the meaning differs: maintenance on Assets, the design on Products).
      const a = shape["/asset-register"].nums;
      const p = shape["/products"].nums;
      expect(Math.abs(a[0] - p[1])).toBeLessThanOrEqual(2);
    }
    await expectHealthy(page, problems, { label: `landing pages ${width}` });
  });

  test(`Parts and stock and Classes are hidden tabs of the asset tree at ${width} px`, async ({ page, problems }) => {
    test.skip(EXPLORER_PARTS_CLASSES_TABS, "the tabs are shown: the test below covers them");
    await page.setViewportSize({ width, height });
    await open(page, "/asset-register");
    await page.getByRole("link", { name: "Smoke test depot", exact: true }).click();
    await expect(page).toHaveURL(/\/asset-register\/explorer\?arrange=locations&root=[^&]+&sel=/); // the asset alone
    // On a phone the panel is its own screen: the tabs head it.
    if (width < 600) {
      await page.getByRole("treeitem", { name: /^Smoke test depot\b/ }).click();
    }
    // A location has Summary, Maintenance, Monitoring, RCM, FME(C)A and History; not Parts and stock
    // or Classes. History is in the row or folded into "⋯ N" (whose name lists it).
    await expect(page.getByRole("tab", { name: "Summary" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("tab", { name: /History/ }).first()).toBeVisible();
    await expect(page.getByRole("tab", { name: "Parts and stock" })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Classes" })).toHaveCount(0);
    await shot(page, `${width}-tabs-without-parts-classes`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    // An address that names a hidden tab shows Summary.
    const sel = new URL(page.url()).searchParams.get("sel");
    await open(page, `/asset-register/explorer?arrange=locations&sel=${sel}&tab=parts&scope=all`);
    if (width < 600) await page.getByRole("treeitem", { name: /^Smoke test depot\b/ }).click();
    await expect(page.getByRole("tab", { name: "Summary" })).toHaveAttribute("aria-selected", "true");
    await expectHealthy(page, problems, { label: `tabs without parts and classes ${width}`, root: width < 600 ? ".td" : "main" });
  });

  test(`Parts and stock and Classes are tabs of the asset tree at ${width} px`, async ({ page, problems }) => {
    test.skip(!EXPLORER_PARTS_CLASSES_TABS, "the tabs are hidden for now");
    await page.setViewportSize({ width, height });
    await open(page, "/asset-register");
    await page.getByRole("link", { name: "Smoke test depot", exact: true }).click();
    await expect(page).toHaveURL(/\/asset-register\/explorer\?arrange=locations&root=[^&]+&sel=/); // the asset alone
    const sel = new URL(page.url()).searchParams.get("sel");
    // On a phone the panel is its own screen: the tabs head it.
    if (width < 600) {
      await page.getByRole("treeitem", { name: /^Smoke test depot\b/ }).click();
    }
    await pickTab(page, "Parts and stock");
    await expect(page).toHaveURL(/tab=parts/);
    const parts = page.locator(".td-tab-page");
    await expect(parts.locator(".count")).toContainText(/(part|parts) at Smoke test depot and inside it|Parts and stock/);
    await expect(parts.getByLabel("Show all parts")).not.toBeChecked();
    await expect(parts.getByRole("button", { name: "New part" })).toBeVisible();
    await shot(page, `${width}-tab-parts`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await parts.getByLabel("Show all parts").click(); // the address holds it: a controlled box, so click, then wait
    await expect(parts.getByLabel("Show all parts")).toBeChecked();
    await expect(page).toHaveURL(/scope=all/);
    await expect(parts.locator(".count")).toContainText("in the catalogue");
    await expect(parts.getByRole("link", { name: "SMOKE-PUMP" }).first()).toBeVisible();
    await shot(page, `${width}-tab-parts-all`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await parts.getByLabel("Show all parts").click(); // the address holds it: a controlled box, so click, then wait
    await expect(parts.getByLabel("Show all parts")).not.toBeChecked();

    await pickTab(page, "Classes");
    await expect(page).toHaveURL(/tab=classes/);
    const classes = page.locator(".td-tab-page");
    await expect(classes.locator(".count")).toContainText("Classes used at Smoke test depot and inside it");
    await expect(classes.getByRole("heading", { name: "Position classes" })).toBeVisible();
    await expect(classes.getByRole("heading", { name: "Item classes" })).toHaveCount(0);
    await shot(page, `${width}-tab-classes`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    await classes.getByLabel("Show all classes").click(); // the address holds it: a controlled box, so click, then wait
    await expect(classes.getByLabel("Show all classes")).toBeChecked();
    await expect(classes.locator(".count")).toContainText("Every class in the register");
    await expect(classes.getByRole("heading", { name: "Item classes" })).toBeVisible();
    // A class opens its panel (the address says which, so a link opens it too).
    await classes.getByRole("button", { name: "Smoke test pump", exact: true }).click();
    await expect(page).toHaveURL(/class=Smoke(%20|\+)test(%20|\+)pump/);
    await expect(page.getByRole("heading", { name: "Smoke test pump: pooled life data" })).toBeVisible();
    await shot(page, `${width}-tab-classes-all`);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    expect(sel).toBeTruthy();
    // On a phone the panel is the screen (the tree, with its title, is behind it).
    await expectHealthy(page, problems, { label: `parts and classes tabs ${width}`, root: width < 600 ? ".td" : "main" });
  });
}

// Make an RBD from this structure, again: the RBD made before is never overwritten unasked. Open it
// (the default), make a new copy, or rebuild it, which says what is lost first.
test("making the product's RBD again asks first and opens the existing one", async ({ page, request, problems }) => {
  test.setTimeout(120000);
  const product = await seeded(request);
  const first = await postOk(request, `${M}/positions/${product.id}/rbd`, {});
  await open(page, `/products/${product.id}`);
  const section = page.locator("#design-analysis");
  await section.getByRole("button", { name: "Make an RBD from this structure" }).click();
  const choice = section.getByRole("group", { name: "An RBD from this structure exists" });
  await expect(choice.getByRole("button", { name: "Open the existing RBD" })).toBeVisible({ timeout: 20000 });
  await expect(choice.getByRole("button", { name: "Make a new copy" })).toBeVisible();
  await choice.getByRole("button", { name: /Rebuild it \(replaces your edits\)/ }).click();
  const confirm = page.getByRole("alertdialog", { name: "Rebuild the RBD from the structure?" });
  await expect(confirm).toContainText("Everything changed on it since it was made is lost");
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await choice.getByRole("button", { name: "Open the existing RBD" }).click();
  await expect(page).toHaveURL(new RegExp(`/systems/b/${first.rbd_id}`));
  await expectHealthy(page, problems, { label: "make the product's RBD again" });
});
