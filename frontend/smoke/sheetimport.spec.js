// Another system's sheet brought in from the Orders page: work orders with their own headings and codes.
// The columns are suggested, the codes explained, every row checked, and then it all goes in: the closed
// ones closed, and the ones still open into the Open list. The same file again has nothing to import, and a
// file with a mistake says which row and column to fix. At 1280 px, and at 400 px where the pane takes the
// screen. The sheets are invented.
import { test, expect, open, expectHealthy, postOk } from "./health.js";
import { choose } from "./select.js";

const M = "/api/maintenance";
const SHOTS = process.env.SMOKE_SHOTS_DIR || ""; // where to keep a picture of the check, when asked
const HEAD = "Order;Functional Loc.;Order Type;Description;Created on;Actual finish date;Activity code;Total act.costs";
const csv = (name, rows, head = HEAD) => ({ name, mimeType: "text/csv", buffer: Buffer.from([head, ...rows].join("\r\n")) });

const pane = (page) => page.locator(".sheet-import");

async function toColumns(page, file) {
  await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
  await expect(pane(page)).toBeVisible();
  await page.getByRole("radio", { name: "Work orders", exact: true }).click();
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
    await expect(pane(page)).toContainText("Brings in 2 closed work orders.");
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
    await expect(pane(page)).toContainText("No new work orders. 2 are here already.");
    await expect(pane(page).getByRole("button", { name: "Import", exact: true })).toBeDisabled();
  });
}

const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);

// The day somebody switches: the closed work orders and the backlog on one sheet, one of them for a planned task here.
for (const width of [1280, 400]) {
  test(`open work orders come into the Open list, one linked to its planned task, at ${width} px`, async ({ page, request, problems }) => {
    await page.setViewportSize({ width, height: 860 });
    const tag = `o${width}x${Date.now()}`;
    const pump = await postOk(request, `${M}/positions`, { name: `Backlog pump ${tag}` });
    await postOk(request, `${M}/positions/${pump.id}/tasks`, { name: `Grease the bearings ${tag}`, interval: 1, unit: "months", last_done: day(-20) });
    const file = csv("backlog.csv", [
      `${tag}-1;Backlog pump ${tag};Belt changed ${tag};${day(-30)};COMP;${day(-28)};;;;`,
      `${tag}-2;Backlog pump ${tag};Seal weeping ${tag};${day(-9)};WMATL;;${day(12)};High;Sam Hill ${tag};`,
      `${tag}-3;Backlog pump ${tag};Monthly grease ${tag};${day(-4)};WAPPR;;${day(5)};;;Grease the bearings ${tag}`,
      `${tag}-4;Backlog pump ${tag};Paint it ${tag};${day(-4)};CAN;;;;;`,
    ], "Order;Functional Loc.;Description;Created on;Status;Actual finish date;Basic fin. date;Priority;Person responsible;Planned task");
    const check = async () => {
      await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
      await page.getByRole("radio", { name: "Work orders", exact: true }).click();
      await pane(page).locator("input[type=file]").setInputFiles(file);
      // Nothing to explain: the usual words are known, and the planned finish isn't taken for the finish.
      await expect(pane(page).getByRole("combobox", { name: /^Due / })).toContainText("Basic fin. date");
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/${width}-backlog-columns.png` });
      await pane(page).getByRole("button", { name: "Check every row" }).click();
    };
    await open(page, "/maintenance/work-orders");
    await check();
    await expect(pane(page)).toContainText("Brings in 1 closed work order and 2 open ones. 1 cancelled one is left out.");
    await expect(pane(page)).toContainText("Linked to the planned task it names");
    await expect(pane(page)).toContainText(`Nobody here goes by this name, so it's kept as typed and the work isn't in anybody's My work: Sam Hill ${tag} (1 work order).`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/${width}-backlog-preview.png` });
    await pane(page).getByRole("button", { name: "Import", exact: true }).click();
    await expect(pane(page)).toHaveCount(0);

    // In the Open list, found by the number people know it by.
    await page.getByPlaceholder("Search open orders…").fill(`${tag}-2`);
    await expect(page.getByText(`Seal weeping ${tag}`).first()).toBeVisible();
    await expect(page.getByText(`Monthly grease ${tag}`)).toHaveCount(0);
    const { work_orders: all } = await (await request.get(`${M}/work-orders?status=open`)).json();
    const seal = all.find((w) => w.external_id === `${tag}-2`);
    expect([seal.status, seal.due, seal.priority, seal.assignee]).toEqual(["waiting", day(12), "high", `Sam Hill ${tag}`]);
    await open(page, `/maintenance/work-orders/${seal.id}`);
    await expect(page.getByText(`${tag}-2 in the other system`).first()).toBeVisible();
    await expectHealthy(page, problems);

    // The app raises no second one for the task the sheet's work order is for.
    const { due } = await (await request.get(`${M}/due?horizon_days=30`)).json();
    const greased = due.find((t) => t.name === `Grease the bearings ${tag}`);
    expect(greased.open_work_order.id).toBe(all.find((w) => w.external_id === `${tag}-3`).id);

    // Again: all of it is here.
    await open(page, "/maintenance/work-orders");
    await check();
    await expect(pane(page)).toContainText("No new work orders. 3 are here already.");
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
  "Work orders": [HEAD, "7001;Plant > Pump;Corrective;Seal changed;2024-03-01;2024-03-04;yes;10"],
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
      await page.getByRole("radio", { name: kind, exact: true }).click();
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
