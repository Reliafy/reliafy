// QR labels: a branch's from the Explorer's menu, laid out on the sheet where the paper has them, each code opening
// its own asset; one alone from an asset's page, for a label printer; a store's shelves.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";
import { sideways, team } from "./team.js";
import { qrPath } from "../src/qr.js";
import { shelfId } from "../src/labels.js";

const M = "/api/maintenance";
const MM = 96 / 25.4;

async function pump(request) {
  const tag = `q${Date.now()}`;
  const post = (path, data) => postOk(request, `${M}${path}`, data);
  const top = await post("/positions", { name: `Pump ${tag}`, tag: `P-${tag}` });
  const seal = await post("/positions", { name: `Seal ${tag}`, parent_id: top.id });
  const motor = await post("/positions", { name: `Motor ${tag}`, tag: `M-${tag}`, parent_id: top.id });
  return { tag, post, top, seal, motor };
}

// Press Print… and lay the page out as paper: where each label sits, in mm from its sheet's corner, and its code.
async function printed(page) {
  await page.getByRole("button", { name: "Print…" }).click();
  await page.emulateMedia({ media: "print" });
  const sheets = await page.locator(".labels-sheet").evaluateAll((all, mm) => all.map((s) => {
    const at = s.getBoundingClientRect();
    return [...s.querySelectorAll(".label-face")].map((l) => {
      const b = l.getBoundingClientRect(), n = (v) => Math.round((v / mm) * 10) / 10 || 0;
      return { x: n(b.left - at.left), y: n(b.top - at.top), w: n(b.width), h: n(b.height), d: l.querySelector("path").getAttribute("d"),
        words: l.querySelector(".label-words").innerText, over: l.scrollHeight > l.clientHeight + 1 || l.scrollWidth > l.clientWidth + 1 };
    });
  }), MM);
  await expect(page.locator("main")).toBeHidden(); // the sheets and nothing else
  await page.emulateMedia({ media: null });
  return sheets;
}
const near = (label, x, y) => { expect(Math.abs(label.x - x), `${label.words}: ${label.x} across`).toBeLessThan(0.3); expect(Math.abs(label.y - y), `${label.words}: ${label.y} down`).toBeLessThan(0.3); };

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => { window.print = () => { window.prints = (window.prints || 0) + 1; }; });
});

test("a branch's labels, from the Explorer, start at the top of the sheet or after the ones already used", async ({ page, request, problems }) => {
  const p = await pump(request);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/asset-register/explorer?arrange=positions&root=${p.top.id}&sel=${p.top.id}`);
  await page.getByRole("treeitem", { name: new RegExp(`Pump ${p.tag}`) }).first().click({ button: "right" });
  await page.getByRole("menuitem", { name: "More", exact: true }).click();
  await page.getByRole("menuitem", { name: "Print labels…" }).click();
  await expect(page.getByText("3 labels on 1 sheet.")).toBeVisible();
  const [sheet] = await printed(page);
  expect(await page.evaluate(() => window.prints)).toBe(1);
  const origin = new URL(page.url()).origin;
  // In the tree's order, each with its own code, on a 3 × 7 sheet of 63.5 × 38.1 mm labels.
  expect(sheet.map((l) => l.d)).toEqual([p.top, p.motor, p.seal].map((x) => qrPath(`${origin}/a/${x.id}`).d));
  expect(sheet[0].words).toContain(`P-${p.tag}`);
  expect(sheet.some((l) => l.over)).toBe(false);
  near(sheet[0], 7.25, 15.1);
  near(sheet[1], 73.25, 15.1);
  near(sheet[2], 139.25, 15.1);
  // Eight to a sheet, the first six used: two on this one, and one at the top of the next.
  await choose(page.getByRole("combobox", { name: "Size" }), "8");
  await page.getByLabel("Labels already used on the first sheet").first().fill("6");
  await expect(page.getByText("3 labels on 2 sheets.")).toBeVisible();
  const [first, second] = await printed(page);
  expect(first).toHaveLength(2);
  near(first[0], 4.65, 13.1 + 3 * 67.7);
  near(second[0], 4.65, 13.1);
  expect(second[0].words).toContain(`Seal ${p.tag}`);
  await expectHealthy(page, problems, { label: "Labels" });
});

test("one label for a label printer, and scanning it opens the asset wherever it has moved", async ({ page, request, problems }) => {
  const p = await pump(request);
  await page.setViewportSize({ width: 400, height: 860 });
  await open(page, `/asset-register/positions/${p.seal.id}`);
  await page.getByRole("button", { name: "More actions" }).first().click();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Print a label…" }).click();
  await choose(page.getByRole("combobox", { name: "Size" }), "one");
  await page.getByLabel("Width").first().fill("60");
  await page.getByLabel("Height").first().fill("40");
  await expect(page.getByText("1 label, one to a page.")).toBeVisible();
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  const [[label], ...more] = await printed(page);
  expect(more).toEqual([]);
  expect([label.x, label.y, label.w, label.h]).toEqual([0, 0, 60, 40]);
  // Renamed and moved: the same address.
  const patched = await request.patch(`${M}/positions/${p.seal.id}`, { data: { name: `Renamed ${p.tag}` } });
  expect(patched.ok()).toBeTruthy();
  await open(page, `/a/${p.seal.id}`);
  await expect(page.getByRole("heading", { level: 1, name: `Renamed ${p.tag}` })).toBeVisible();
  await expectHealthy(page, problems, { label: "a scanned label" });
  // One that's on nothing here says so.
  await open(page, "/a/nothing-has-this-id");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText(/label/i).first()).toBeVisible();
});

test("a label from another of the person's workspaces opens there", async ({ page, request, problems }) => {
  const t = await team(page, request, null);
  // Working in their own workspace when they scan it. Only then: the switch has to last.
  await page.addInitScript(() => {
    if (sessionStorage.getItem("scanned")) return;
    sessionStorage.setItem("scanned", "1");
    localStorage.setItem("reliafy.workspace", "personal");
  });
  await open(page, `/a/${t.position.id}`);
  await expect(page).toHaveURL(`/asset-register/positions/${t.position.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Transfer pump" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: /^Workspace: Approvals/ })).toBeVisible();
  await expectHealthy(page, problems, { label: "a label from another workspace" });
  await t.gone();
});

test("a store's shelves", async ({ page, request, problems }) => {
  const p = await pump(request);
  const store = await p.post("/locations", { name: `Store ${p.tag}` });
  const part = await p.post("/parts", { part_number: `BRG-${p.tag}`, name: `Bearing ${p.tag}` });
  await p.post(`/parts/${part.id}/stock`, { location_id: store.id, delta: 2, reason: "bought" });
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, `/maintenance/stores?store=${store.id}`);
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.getByRole("button", { name: "Print shelf labels…" }).click();
  await expect(page.getByText("1 label on 1 sheet.")).toBeVisible();
  const [[label]] = await printed(page);
  expect(label.d).toBe(qrPath(`${new URL(page.url()).origin}/a/${shelfId(part.id, store.id)}`).d);
  await open(page, `/a/${shelfId(part.id, store.id)}`);
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(`Bearing ${p.tag}`) })).toBeVisible();
  await expectHealthy(page, problems, { label: "a scanned shelf label" });
});
