// Another system's sheet brought in from the Orders page: closed work orders with their own headings
// and codes. The columns are suggested, the codes explained, every row checked, and then it all goes
// in, closed. The same file again has nothing to import, and a file with a mistake says which row and
// column to fix. At 1280 px, and at 400 px where the pane takes the screen. The sheets are invented.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const HEAD = "Order;Functional Loc.;Order Type;Description;Created on;Actual finish date;Activity code;Total act.costs";
const csv = (name, rows) => ({ name, mimeType: "text/csv", buffer: Buffer.from([HEAD, ...rows].join("\r\n")) });

const pane = (page) => page.locator(".sheet-import");

async function toColumns(page, file) {
  await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
  await expect(pane(page)).toBeVisible();
  await page.getByRole("radio", { name: "Closed work orders" }).click();
  await pane(page).locator("input[type=file]").setInputFiles(file);
  await expect(pane(page).getByRole("button", { name: "Check every row" })).toBeVisible();
  await choose(pane(page).getByLabel("What ZP1 means", { exact: true }), { label: "Corrective" });
  await choose(pane(page).getByLabel("What REPL means", { exact: true }), { label: "The item was replaced" });
}

for (const width of [1280, 400]) {
  test(`closed work orders come in once, closed, at ${width} px`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 860 });
    const tag = `s${width}x${Date.now()}`;
    await postOk(request, `${M}/positions`, { name: `Sheet pump ${tag}` });
    const row = (n, finish) => `${tag}-${n};Sheet pump ${tag};ZP1;Seal changed ${n} ${tag};2024-03-0${n};${finish};REPL;1.250,50`;
    const file = csv("closed.csv", [row(1, "2024-03-04"), row(2, "2024-03-09")]);

    await open(page, "/maintenance/work-orders");
    await toColumns(page, file);
    await pane(page).getByRole("button", { name: "Check every row" }).click();
    await expect(pane(page)).toContainText("2 new rows, 0 already here");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await pane(page).getByRole("button", { name: "Import", exact: true }).click();
    await expect(pane(page)).toHaveCount(0);

    // In, closed, on the day the sheet gives, under a number of the app's own.
    const list = await (await request.get(`${M}/work-orders?status=done`)).json();
    const mine = list.work_orders.filter((w) => w.title.endsWith(tag));
    expect(mine.map((w) => [w.title, w.status]).sort()).toEqual([1, 2].map((n) => [`Seal changed ${n} ${tag}`, "closed"]));
    expect(new Set(mine.map((w) => w.number)).size).toBe(2);
    await open(page, `/maintenance/work-orders/${mine[0].id}`);
    await expect(page.getByText(/in the other system/).first()).toBeVisible();
    await expectHealthy(page, problems);

    // Again: every row is known by its number, so there's nothing to import.
    await open(page, "/maintenance/work-orders");
    await toColumns(page, file);
    await pane(page).getByRole("button", { name: "Check every row" }).click();
    await expect(pane(page)).toContainText("0 new rows, 2 already here");
    await expect(pane(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();
  });
}

test("a sheet with a mistake says which row and column to fix, and nothing goes in", async ({ page, request }) => {
  const tag = `m${Date.now()}`;
  await postOk(request, `${M}/positions`, { name: `Sheet fan ${tag}` });
  const file = csv("mistakes.csv", [
    `${tag}-1;Sheet fan ${tag};ZP1;Belt changed ${tag};2024-03-01;2024-03-04;REPL;10`,
    `${tag}-2;No such place ${tag};ZP1;Belt changed ${tag};2024-03-01;2024-03-05;REPL;10`,
    `${tag}-3;Sheet fan ${tag};ZP1;Belt changed ${tag};2024-03-08;2024-03-02;REPL;10`,
  ]);
  await open(page, "/maintenance/work-orders");
  await toColumns(page, file);
  await pane(page).getByRole("button", { name: "Check every row" }).click();
  await expect(pane(page)).toContainText("Nothing was imported.");
  const rows = pane(page).locator(".sheet-import-problems tbody tr");
  await expect(rows).toHaveCount(2); // both at once, not the first one only
  await expect(rows.nth(0)).toContainText(/Row.3/);
  await expect(rows.nth(0)).toContainText("Functional Loc.");
  await expect(rows.nth(1)).toContainText(/Row.4/);
  await expect(pane(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();
  const list = await (await request.get(`${M}/work-orders?status=done`)).json();
  expect(list.work_orders.filter((w) => w.title.endsWith(tag))).toHaveLength(0);
});

test("the import opens from an asset's tree options, with the table's room to work in", async ({ page, request, problems }) => {
  await page.setViewportSize({ width: 1280, height: 860 });
  const top = await postOk(request, `${M}/positions`, { name: `Sheet site t${Date.now()}` });
  await open(page, `/asset-register/explorer?arrange=positions&root=${top.id}`);
  await page.locator(".tm-trigger").click();
  await page.getByRole("menuitem", { name: "Import from another system…" }).click();
  await expect(pane(page)).toBeVisible();
  await expect(page.getByRole("radio", { name: "Items and failures" })).toBeChecked();
  // Its columns and problems are tables: it isn't squeezed into the narrow details panel.
  expect((await pane(page).boundingBox()).width).toBeGreaterThan(600);
  await expect(page.locator(".tp-row").filter({ hasText: top.name }).first()).toBeVisible(); // the tree stays beside it
  await expectHealthy(page, problems);
});

// What's painted at the middle of each of the footer's buttons (and of a phone's ‹ Back), with the
// preview's header row scrolled right behind it: the control itself, or the class of what covers it.
async function coveredBehind(page, edge) {
  return pane(page).evaluate((el, where) => {
    const mid = (n) => { const b = n.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
    const scroller = el.closest(".table-pane-phone") || document.scrollingElement;
    const head = el.querySelector(".import-pane-body .table-sticky thead th");
    const controls = where === "foot" ? [...el.querySelectorAll(".import-pane-btns > button")] : [el.querySelector(".table-pane-back")];
    return controls.map((c) => {
      scroller.scrollTop += mid(head).y - mid(c).y;
      const at = mid(c);
      const hit = document.elementFromPoint(at.x, at.y);
      const table = head.closest(".preview-wrap").getBoundingClientRect();
      const behind = Math.abs(mid(head).y - at.y) < 3 && table.left < at.x && at.x < table.right;
      return { name: c.innerText.trim(), behind, seen: c.contains(hit) ? "itself" : hit?.className || hit?.tagName };
    });
  }, edge);
}

const KINDS = {
  "Items and failures": ["Functional Loc.;Equipment;Description;Manufacturer;Start-up date;Date removed;Failure text", "Plant > Pump;1001;Pump 65;Acme;2020-02-03;2022-04-05;Seal leaking"],
  "Closed work orders": [HEAD, "7001;Plant > Pump;Corrective;Seal changed;2024-03-01;2024-03-04;yes;10"],
  "Parts and stock": ["Material;Material description;Manufacturer;Storage location;Unrestricted stock;Reorder point;Moving price", "M-1;Seal kit;Acme;Main store;4;2;55"],
  "Maintenance plan": ["Maintenance item;Functional loc.;Item text;Cycle;Cycle unit;Last completion;Next planned date", "8001;Plant > Pump;Check the seal;3;months;2026-02-03;2026-05-03"],
};

// Short screens and a few rows, so there's enough to scroll for the preview to reach both ends.
for (const [width, height] of [[1280, 600], [400, 480]]) {
  test(`the preview scrolls under the import's footer, never over it, at ${width} px`, async ({ page, problems }) => {
    await page.setViewportSize({ width, height });
    await open(page, "/maintenance/work-orders");
    await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
    for (const [kind, [head, line]] of Object.entries(KINDS)) {
      await page.getByRole("radio", { name: kind }).click();
      await pane(page).locator("input[type=file]").setInputFiles({ name: "sheet.csv", mimeType: "text/csv", buffer: Buffer.from([head, ...Array(6).fill(line)].join("\r\n")) });
      await expect(pane(page).getByText(/Mapped preview/)).toBeVisible();
      const clear = (name) => ({ name, behind: true, seen: "itself" });
      expect(await coveredBehind(page, "foot"), kind).toEqual(["Cancel", "Back", "Check every row"].map(clear));
      if (width === 400) {
        expect((await coveredBehind(page, "head")).map((c) => [c.behind, c.seen]), kind).toEqual([[true, "itself"]]);
        // Full-width buttons have their words in the middle.
        const off = await pane(page).locator(".import-pane-btns > button").evaluateAll((all) => all.map((b) => {
          const words = document.createRange();
          words.selectNodeContents(b);
          const [w, box] = [words.getBoundingClientRect(), b.getBoundingClientRect()];
          return Math.abs(w.x + w.width / 2 - (box.x + box.width / 2));
        }));
        expect(Math.max(...off), kind).toBeLessThan(2);
      }
      await pane(page).locator(".import-pane-btns").getByRole("button", { name: "Back" }).click();
    }
    await expectHealthy(page, problems);
  });
}
