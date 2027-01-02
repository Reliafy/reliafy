// A problem somebody reports, all the way to paper: its job held by an approval rule, then on the calendar and in My
// work with the parts it's short of, printed from both, copied and linked. And the Maintenance menu it's reached from.
// At 400 px nothing scrolls sideways. With SMOKE_SHOTS_DIR set, it saves screenshots.
import { test, expect, open } from "./health.js";
import { asks, day, healthy, sendIt, sideways, team } from "./team.js";

const SHOTS = process.env.SMOKE_SHOTS_DIR || "";
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC", "base64");

// What a request waits for stands clear of the lines above it and below it: all three measured at one moment, once
// the page has settled.
async function spaced(page) {
  await expect(async () => {
    const [above, notice, below] = await page.evaluate((all) => all.map((s) => document.querySelector(s).getBoundingClientRect().toJSON()),
      [".page-header", ".appr-line", ".maint-record > .pnl-sec"]);
    expect(notice.top - above.bottom).toBeGreaterThanOrEqual(12);
    expect(below.top - notice.bottom).toBeGreaterThanOrEqual(12);
  }).toPass({ timeout: 10_000 });
}

for (const width of [1280, 400]) {
  test(`a reported problem's job, held, planned, printed, copied and linked, at ${width} px`, async ({ page, request, problems }) => {
    const shot = async (name) => {
      expect(await sideways(page), `${name} scrolls sideways`).toBeLessThanOrEqual(0);
      if (!SHOTS) return;
      await expect.poll(() => page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running").length)).toBe(0);
      await page.screenshot({ path: `${SHOTS}/requestpaper-${name}-${width}.png`, fullPage: true });
    };
    const t = await team(page, request, ["raise_job"]);
    try {
      const { me } = await t.send("get", "/approvals/settings");
      const made = await t.send("post", "/requests", { key: `smoke-${width}-${Date.now()}`, words: "Seal leaking\nAbout a cup a day", on_id: t.position.id, priority: "high" });
      const photo = await request.post(`/api/maintenance/requests/${made.id}/photos/photo-${width}-${Date.now()}`, { headers: { ...t.headers, "content-type": "image/png" }, data: PNG });
      expect(photo.ok(), await photo.text()).toBeTruthy();

      // Raising its job waits for approval, and the request says so.
      await page.setViewportSize({ width, height: 900 });
      await open(page, `/maintenance/inbox/${made.id}`);
      await page.getByRole("button", { name: "Raise a job…" }).click();
      await page.getByRole("dialog").getByRole("button", { name: "Raise the job" }).click();
      await expect(asks(page)).toBeVisible();
      await sendIt(page);
      await expect(page.getByText("New", { exact: true })).toBeVisible();
      await spaced(page);
      await shot("held");
      expect((await t.send("get", "/work-orders")).work_orders).toEqual([]);
      await t.approve();

      // Its job is this week's, somebody's, and short of a part.
      const { work_order: job } = (await t.send("get", `/requests/${made.id}`)).answer;
      const store = await t.send("post", "/locations", { name: "Main store" });
      const seal = await t.send("post", "/parts", { part_number: "SEAL-KIT-40", name: "Mechanical seal kit", unit_cost: 100 });
      await t.send("post", `/parts/${seal.id}/stock`, { location_id: store.id, delta: 1, reason: "received" });
      await t.send("put", `/work-orders/${job.id}/planned-parts/${seal.id}`, { quantity: 3 });
      await t.send("post", "/work-orders/planned", { work_order_ids: [job.id], planned_for: day(0) });
      await t.send("post", "/work-orders/assign", { work_order_ids: [job.id], people: [{ uid: me }] });

      // My work: the job, printing this week's, and what I reported, on one page.
      await open(page, "/maintenance/my-work");
      await expect(page.getByRole("button", { name: "Report a problem", exact: true })).toBeVisible();
      await expect(page.getByRole("region", { name: /What you reported/ }).getByRole("link")).toContainText(`job #${job.number}, planned for`);
      await expect(page.getByText("Short of parts", { exact: true })).toBeVisible();
      await shot("mywork");
      await page.getByRole("button", { name: "Print this week's" }).click();
      const sheet = page.getByRole("article").filter({ hasText: "About a cup a day" });
      await expect(sheet).toContainText("Request 1");
      await expect(sheet).toContainText("SEAL-KIT-40");
      await expect(sheet.locator("img")).toHaveCount(0); // its photo is on the job's page, which the code opens
      await expect(sheet.getByRole("figure")).toContainText("1 photo: open the job to see it");
      await shot("paper");
      if (width > 1100) { // the menu is its full width beside the paper, opened afresh too
        await open(page, page.url().replace(/^https?:\/\/[^/]+/, ""));
        await expect(sheet).toBeVisible();
        await expect.poll(async () => (await page.locator(".sidebar").boundingBox()).width).toBe(206);
      }
      await page.getByRole("button", { name: "Back", exact: true }).click();
      await expect(page).toHaveURL(/\/maintenance\/my-work$/);

      // The same from the calendar's week.
      await open(page, "/maintenance/calendar?view=week");
      await expect(page.locator(".cal-entry", { hasText: "Seal leaking" })).toContainText("Short of parts");
      await shot("calendar");
      await page.getByRole("button", { name: "Print…" }).click();
      await expect(page.getByRole("article").filter({ hasText: "About a cup a day" })).toBeVisible();

      // A copy says where it came from and answers no request; the job keeps its request and its photo.
      await open(page, `/maintenance/work-orders/${job.id}`);
      await expect(page.getByText(/^Reported by .+: request #1\.$/)).toBeVisible();
      await expect(page.getByRole("button", { name: /^Open photo 1 of 1/ })).toBeVisible();
      await expect(page.getByText("also on Request 1")).toBeVisible();
      await page.getByRole("button", { name: "More actions" }).click();
      await page.getByRole("button", { name: "Copy…", exact: true }).click();
      await page.getByRole("dialog", { name: `Copy #${job.number}` }).getByRole("button", { name: "Open the copy" }).click();
      const related = page.getByRole("region", { name: "Related jobs" });
      await expect(related).toContainText(`Copied from: #${job.number}`);
      await expect(page.getByText(/^Reported by/)).toHaveCount(0);
      const copy = page.url().split("/").pop();
      await t.send("post", `/work-orders/${job.id}/links`, { other_id: copy, how: "waits_for" });
      await open(page, `/maintenance/work-orders/${job.id}`);
      await expect(related).toContainText("Waits for: #2");
      await expect(page.getByText(/^Reported by .+: request #1\.$/)).toBeVisible();
      await shot("job");

      // The menu has them all.
      if (width < 700) await page.getByRole("button", { name: "Menu", exact: true }).click();
      const menu = width < 700 ? page.getByRole("dialog", { name: "Menu" }) : page.locator('nav[aria-label="Main"]');
      for (const name of ["Orders", "Calendar", "Requests", "Performance"]) await expect(menu.getByRole("link", { name, exact: true })).toBeInViewport();
      await shot("menu");
      await healthy(page, problems, `a request's job at ${width} px`);
    } finally {
      await t.gone();
    }
  });
}
