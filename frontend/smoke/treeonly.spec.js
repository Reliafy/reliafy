// The Assets pages as an ordinary account: the asset tree, its failure reports and FME(C)A, without
// the rest of Maintenance. The suite's own server runs as an operator, so here the access answer is
// an ordinary account's and every route the server keeps closed answers 404, as it does for them
// (backend/tests/fixtures/maintenance_open_routes.txt, kept true by test_maintenance_open_routes.py).
//
// Each page must read nothing it's refused, and offer nothing that would be: every button and menu
// item has a line in OFFERED naming the route it writes to (null: it only opens something, or goes
// somewhere), and that route must be open. A new button fails here until it has its line.
import { readFileSync } from "node:fs";
import { test, expect, open, expectHealthy, postOk } from "./health.js";

const ROUTES = readFileSync(new URL("../../backend/tests/fixtures/maintenance_open_routes.txt", import.meta.url), "utf8")
  .trim().split("\n").map((line) => {
    const [who, method, path] = line.split(" ");
    return { who, method, path, matches: new RegExp(`^${path.replace(/\{\w+\}/g, "[^/]+")}$`) };
  });
const routeOf = (method, path) => ROUTES.find((r) => r.method === method && r.matches.test(path));

const M = "/api/maintenance";

// Answer as the server answers an ordinary account; `refused` collects what a page asked for in vain.
async function asOrdinary(page) {
  const refused = [];
  const access = { enabled: true, allowed: false, tree: true, graph: false };
  // The access answer comes with the app frame's settings, or from its own route.
  await page.route("**/api/me/bootstrap", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, parts: { ...body.parts, maintenance_access: access } } });
  });
  await page.route(`**${M}/**`, async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname === `${M}/access`) return route.fulfill({ json: access });
    if (routeOf(request.method(), pathname)?.who !== "closed") return route.continue();
    refused.push(`${request.method()} ${pathname}`);
    return route.fulfill({ status: 404, json: { detail: "Not found." } });
  });
  return refused;
}

const DELETE_PLACE = "POST /locations/{location_id}/retire";
const DELETE_POSITION = "POST /positions/{position_id}/retire";
const EDIT_POSITION = "PATCH /positions/{position_id}";
const OFFERED = {
  assets: {
    "New asset": "POST /locations",
    "Import from Excel…": "POST /hierarchy/import",
    "Export to Excel…": "GET /hierarchy/export",
    "Set a place…": EDIT_POSITION,
    "Merge into another asset…": "PATCH /locations/{location_id}",
    "Delete…": DELETE_PLACE,
    Open: null,
  },
  place: {
    "Location inside": "POST /locations",
    "Add a position here": "POST /positions",
    "Rename…": "PATCH /locations/{location_id}",
    "Print a label…": null,
    "Delete…": DELETE_PLACE,
  },
  position: {
    "Open in the Explorer": null,
    "Position inside": "POST /positions",
    "Edit position": EDIT_POSITION,
    "Print a label…": null,
    "Delete…": DELETE_POSITION,
    "Fit an item": "POST /positions/{position_id}/fit",
    Remove: "POST /positions/{position_id}/remove",
    Change: EDIT_POSITION,
    "Set location": EDIT_POSITION,
    "Add failure mode": "POST /positions/{position_id}/failure-modes",
    "Edit…": "PATCH /failure-modes/{mode_id}",
    "Add past fitment": "POST /positions/{position_id}/past-fitments",
    Fix: "PATCH /fitments/{fitment_id}",
  },
  item: {
    "Place at a location": "POST /items/{item_id}/place",
    "Move to a position": "POST /items/{item_id}/move",
    "Dates, cost and warranty": "PATCH /items/{item_id}",
    "Edit details": "PATCH /items/{item_id}",
    "Add note": "PATCH /items/{item_id}",
    "Add a position inside it": "POST /positions",
    "Print a label…": null,
    "Delete…": "POST /items/{item_id}/delete",
  },
};
// What stands for every page or row, and only shows or hides: a menu's own button, a section's or a
// column's heading, the search box.
const FURNITURE = /^(› .*|Copy ID .*|More actions|Actions|Actions for .*|More|Read the guide|Clear.*|Collapse .*|Expand .*|Hide .*|Show .*|Sort by .*|Asset|Positions|Items|All types)$/;

// Every button and menu item the page offers, each menu opened in turn.
async function offered(page) {
  const main = page.locator("main");
  const names = (scope, role) => scope.getByRole(role).evaluateAll((els) => els
    .filter((el) => el.checkVisibility() && !el.closest("[aria-hidden=true]"))
    .map((el) => (el.getAttribute("aria-label") || el.innerText || el.title || "").trim().replace(/\s+/g, " ")));
  const found = await names(main, "button");
  const menus = main.locator("button.ovm-trigger, button[aria-haspopup=menu]");
  for (let k = 0; k < await menus.count(); k += 1) {
    if (!(await menus.nth(k).isVisible())) continue;
    await menus.nth(k).click();
    const menu = page.locator(".ovm-menu:visible");
    const items = menu.locator("button, a, [role=menuitem]");
    await expect(items.first()).toBeVisible();
    found.push(...await items.evaluateAll((els) => els.map((el) => el.innerText.trim().replace(/\s+/g, " "))));
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
  }
  return [...new Set(found)].filter((n) => n && !FURNITURE.test(n));
}

// One worker, in order: the tests share the assets made here.
test.describe.configure({ mode: "default" });

let ids = {};
test.beforeAll(async ({ request }) => {
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const place = await post("/locations", { name: "Tree only depot" });
  const pump = await post("/positions", { name: "Tree only pump", location_id: place.id });
  const seal = await post("/positions", { name: "Tree only seal", parent_id: pump.id });
  const loose = await post("/positions", { name: "Tree only compressor" });
  await post(`/positions/${pump.id}/fit`, { new_item: { name: "Tree only unit", serial: "TO-1" }, on: "2026-03-02" });
  await post(`/positions/${pump.id}/failure-modes`, { text: "Bearing seizes" });
  await post(`/positions/${pump.id}/failure-modes`, { text: "Shaft shears" });
  const { items } = await (await request.get(`${M}/items`)).json();
  ids = { place: place.id, pump: pump.id, seal: seal.id, loose: loose.id, item: items.find((i) => i.serial === "TO-1").id };
});
test.afterAll(async ({ request }) => {
  await request.post(`${M}/locations/${ids.place}/retire`, { data: {} });
  await request.post(`${M}/positions/${ids.loose}/retire`, { data: {} });
});

const PAGES = {
  assets: () => "/asset-register",
  place: () => `/asset-register/locations/${ids.place}`,
  position: () => `/asset-register/positions/${ids.pump}`,
  item: () => `/asset-register/items/${ids.item}`,
};

for (const [name, path] of Object.entries(PAGES)) {
  test(`the ${name} page offers an ordinary account only what it can do`, async ({ page, problems }) => {
    const refused = await asOrdinary(page);
    await open(page, path());
    // Drawn once its record is read: until then there's little more than the way back.
    await expect.poll(() => page.locator("main").getByRole("button").count(), "the page draws").toBeGreaterThan(2);
    const buttons = await offered(page);
    expect(buttons.length, "nothing on offer: the page didn't draw").toBeGreaterThan(2);
    for (const label of buttons) {
      expect(Object.keys(OFFERED[name]), `"${label}" is on the ${name} page: give it a line in OFFERED`).toContain(label);
      const write = OFFERED[name][label];
      if (!write) continue;
      const [method, route] = write.split(" ");
      expect(ROUTES.find((r) => r.method === method && r.path === `${M}${route}`)?.who, `"${label}" (${write})`).toBe("open");
    }
    // Nor words that send it to a page or tab it hasn't got.
    await expect(page.locator("main")).not.toContainText(/RCM tab|Classes page|parts catalogue|work order|Due in/i);
    expect(refused, "read and refused").toEqual([]);
    await expectHealthy(page, problems, { label: name });
  });
}

test("an ordinary account prints labels, and scanning one opens the asset", async ({ page, problems }) => {
  const refused = await asOrdinary(page);
  await open(page, `/asset-register/labels?inside=${ids.place}`);
  await expect(page.getByRole("checkbox", { name: "Tick Tree only pump" })).toBeChecked();
  await expect(page.getByRole("button", { name: "Print…" })).toBeEnabled();
  await expectHealthy(page, problems, { label: "labels" });
  await open(page, `/a/${ids.pump}`);
  await expect(page).toHaveURL(PAGES.position());
  await expect(page.getByRole("heading", { name: "Tree only pump", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "Report a problem" })).toHaveCount(0); // the rest of Maintenance's
  expect(refused, "read and refused").toEqual([]);
});

test("an ordinary account adds, fits and edits on the full pages", async ({ page, problems }) => {
  const refused = await asOrdinary(page);
  await open(page, PAGES.position());
  // The position's own pickers read the open tree.
  await page.getByRole("button", { name: "Position inside" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Tree only pump").first()).toBeVisible();
  await dialog.getByRole("textbox", { name: /Name/ }).first().fill("Tree only motor");
  await dialog.getByRole("button", { name: "Create position" }).click();
  await expect(page.getByRole("heading", { name: "Tree only motor", level: 1 })).toBeVisible();

  await open(page, PAGES.position());
  await page.getByRole("button", { name: "Add failure mode" }).click();
  await dialog.getByRole("textbox", { name: "How it fails" }).fill("Impeller worn");
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("cell", { name: "Impeller worn", exact: true }).dblclick();
  await expect(dialog.getByRole("textbox", { name: "How it fails" })).toHaveValue("Impeller worn");
  await expect(dialog.getByText(/merge/i)).toHaveCount(0);
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Add past fitment" }).click();
  await expect(dialog).toContainText("what's fitted now stays as it is");
  await page.keyboard.press("Escape");

  await open(page, PAGES.item());
  await page.getByRole("button", { name: "Move to a position" }).click();
  await dialog.getByRole("combobox").first().click();
  await expect(page.getByRole("option", { name: /Tree only seal/ }).first()).toBeVisible();
  expect(refused).toEqual([]);
  await expectHealthy(page, problems, { label: "the full pages" });
});

test("the Explorer asks an ordinary account nothing about redundancy, and reads nothing it's refused", async ({ page, problems }) => {
  const refused = await asOrdinary(page);
  await open(page, `/asset-register/explorer?root=${ids.place}&sel=${ids.pump}`);
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByText("Directly inside")).toBeVisible();
  // A second seal beside the first: with all of Maintenance, the tree asks "Backs up Tree only seal?".
  await details.getByRole("button", { name: /New position inside/ }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox", { name: /Name/ }).first().fill("Tree only seal 2");
  await dialog.getByRole("button", { name: "Create position" }).click();
  await expect(details.getByText("Tree only seal 2")).toBeVisible();
  await expect(page.getByText(/Backs up/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Redundancy…" })).toHaveCount(0);
  expect(refused).toEqual([]);
  await expectHealthy(page, problems, { label: "the Explorer" });
});

test("an ordinary account's Maintenance address opens RCM studies", async ({ page }) => {
  await asOrdinary(page);
  await open(page, "/maintenance");
  await expect(page).toHaveURL(/\/maintenance\/rcm$/);
});

test("with all of Maintenance, the same pages have the rest", async ({ page }) => {
  await open(page, PAGES.position());
  for (const title of ["Parts", "Failure modes", "Connections and redundancy", "Documents"]) {
    await expect(page.getByRole("heading", { name: new RegExp(`^${title}`), level: 2 }).first()).toBeVisible();
  }
  await expect(page.getByRole("columnheader", { name: "Decision" })).toBeVisible();
  await open(page, PAGES.assets());
  await expect(page.getByRole("columnheader", { name: /Due in 30 days/ })).toBeVisible();
});
