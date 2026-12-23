// Share pages and guides with sign-in off (tst, the self-hosted single-user
// app): a public link opens the shared page itself, never the workspace
// behind it, without "Create free account" (there are no accounts to make);
// a report shows every kind it can hold; and /guides opens the guides.
import { test, expect, open, expectHealthy } from "./health.js";

const CSV = ["hours,failed", ...[1830, 2210, 2620, 2980, 3390, 3910, 4380].map((h) => `${h},0`),
  "4500,1", "4500,1", "4500,1"].join("\n");

async function linkTo(request, collection, artifact_id) {
  const res = await request.post("/api/public-links", { data: { collection, artifact_id } });
  expect(res.ok(), `link: ${await res.text()}`).toBeTruthy();
  return (await res.json()).token;
}

let modelToken;
let reportToken;
// Its own name in each worker: these records are made once a worker, and a row is found by its name.
const REVIEW = `Smoke share — November review ${process.pid}`;
test.beforeAll(async ({ request }) => {
  const res = await request.post("/api/models", {
    multipart: {
      name: "Smoke share — booster pump seals", distribution: "weibull", x: "hours", c: "failed", unit: "Hours",
      file: { name: "seals.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) },
    },
  });
  expect(res.ok(), `fit: ${await res.text()}`).toBeTruthy();
  const model = await res.json();
  modelToken = await linkTo(request, "models", model.id);
  // smoke/seed.js saves a fault tree and a reliability prediction (no shared sample of either).
  const firstId = async (path, key) => (await (await request.get(path)).json())[key][0].id;
  const treeId = await firstId("/api/fault-trees", "fault_trees");
  const predictionId = await firstId("/api/predictions", "predictions");
  const repair = await request.post("/api/maintainability/predictions", { data: {
    name: "Smoke share — booster pump repairs",
    inputs: { lines: [{ name: "Pump", quantity: 2, failure_rate: 135, mttr: 4 }, { name: "Coupling", quantity: 2, failure_rate: 15, mttr: 1.5 }] } } });
  expect(repair.ok(), `maintainability: ${await repair.text()}`).toBeTruthy();
  const report = await request.post("/api/reports", {
    data: {
      title: REVIEW, author: "Smoke test",
      sections: [
        { collection: "models", artifact_id: model.id, note: "The seals wear out." },
        { collection: "alt_models", artifact_id: "sample-alt-fluid" },
        { collection: "fault_trees", artifact_id: treeId },
        { collection: "reliability_predictions", artifact_id: predictionId },
        { collection: "maintainability_predictions", artifact_id: (await repair.json()).id },
      ],
    },
  });
  expect(report.ok(), `report: ${await report.text()}`).toBeTruthy();
  reportToken = await linkTo(request, "reports", (await report.json()).id);
});

const bare = async (page) => {
  // The share page only: no app menu, no account prompt, kept out of search.
  await expect(page.locator(".share-bar")).toBeVisible();
  await expect(page.locator(".sidebar, nav.side-nav, #main-content")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Create free account" })).toHaveCount(0);
  await expect(page.locator('meta[name="robots"][content="noindex"]')).toHaveCount(1);
};

test("a shared model opens its page, figures first", async ({ page, problems }) => {
  await open(page, `/p/${modelToken}`);
  expect(new URL(page.url()).pathname).toBe(`/p/${modelToken}`);
  await expect(page.getByRole("heading", { name: "Smoke share — booster pump seals" })).toBeVisible();
  // The page shows the model as it is now, so it dates its figures.
  await expect(page.getByText(/^Figures last changed \d{1,2} \w{3} \d{4}$/)).toBeVisible();
  await expect(page.getByTestId("plain-answer")).toHaveCount(0);
  await bare(page);
  await expectHealthy(page, problems, { label: "/p/<model>", root: "#root", chart: true });
});

test("a shared model explains its figures on the page, and its menu opens on a phone's screen", async ({ page, problems }) => {
  await page.setViewportSize({ width: 400, height: 850 });
  await open(page, `/p/${modelToken}`);
  await expect(page.getByText(/shared by .+ · view only/)).toBeVisible();
  // There's no Help drawer here: the meanings are in the panel, and the guide is a page of its own.
  await page.getByRole("button", { name: "What do these mean?" }).first().click();
  await expect(page.getByRole("term").filter({ hasText: /^Shape β$/ }).last()).toBeVisible();
  await expect(page.getByText("The age by which 63% have failed.")).toBeVisible();
  const guide = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Read the guide" }).click();
  await expect((await guide)).toHaveURL(/\/guides\/fit-your-first-model#reading-the-fit$/);
  await page.getByRole("button", { name: "More actions" }).click();
  const item = await page.getByRole("button", { name: "Download as Python" }).boundingBox();
  expect(item.x).toBeGreaterThanOrEqual(0);
  expect(item.x + item.width).toBeLessThanOrEqual(400);
  await expectHealthy(page, problems, { label: "/p/<model> on a phone", root: "#root", chart: true });
});

test("a shared diagram leads with its answer, and its Share says the time a link shows", async ({ page, problems, request }) => {
  const sample = await (await request.get("/api/rbds/sample-rbd-pump-station")).json();
  const made = await request.post("/api/rbds", { data: { name: "Smoke share — pump station", graph: sample.graph } });
  expect(made.ok(), `diagram: ${await made.text()}`).toBeTruthy();
  const { id } = await made.json();
  expect((await request.put(`/api/rbds/${id}/calc`, { data: { evaluate_at: 500 } })).ok()).toBeTruthy();
  // Share is a button on the diagram's page, as on a model's.
  await open(page, `/systems/b/${id}`);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Share — Smoke share — pump station" });
  await expect(dialog.getByText(/Shared pages and reports show this diagram at 500 hours/)).toBeVisible();
  await dialog.getByRole("button", { name: "Create public link" }).click();
  const url = await dialog.getByRole("textbox", { name: "Link URL" }).first().inputValue();
  await page.setViewportSize({ width: 400, height: 850 });
  await open(page, new URL(url).pathname);
  await expect(page.getByLabel("The answer")).toContainText(/Reliability over the first 500 hours \d/);
  await expect(page.getByLabel("The answer")).toBeInViewport();
  await expect(page.getByText("Importance at 500 hours")).toBeVisible();
  // No box to type a time in here, so nothing asks for one.
  await expect(page.getByText(/Running time/)).toHaveCount(0);
  await expectHealthy(page, problems, { label: "/p/<diagram>", root: "#root", chart: true });
});

test("a shared report opens with every kind it holds", async ({ page, problems }) => {
  await open(page, `/p/${reportToken}`);
  await expect(page.getByRole("heading", { name: REVIEW })).toBeVisible();
  for (const kind of ["Non-repairable model", "Accelerated life model", "Fault tree", "Reliability prediction", "Maintainability prediction"]) {
    await expect(page.locator(".report-section-kind", { hasText: kind })).toBeVisible();
  }
  await expect(page.getByText(/^Top event probability/).first()).toBeVisible();
  await expect(page.getByText("This item is no longer available.")).toHaveCount(0);
  await bare(page);
  await expectHealthy(page, problems, { label: "/p/<report>", root: "#root" });
});

test("a report is shared from its own page and from its row", async ({ page, problems }) => {
  await open(page, "/reports");
  const row = page.getByRole("row", { name: REVIEW }).first();
  await row.getByRole("button", { name: `Actions for ${REVIEW}` }).click();
  await page.getByRole("menuitem", { name: "Share…" }).click();
  const dialog = page.getByRole("dialog", { name: `Share — ${REVIEW}` });
  await expect(dialog.getByRole("textbox", { name: "Link URL" }).first()).toHaveValue(new RegExp(`/p/${reportToken}$`));
  await dialog.getByRole("button", { name: "Done" }).click();
  await row.getByRole("link", { name: REVIEW }).click();
  // Beside Print, whether it's being read or edited.
  await expect(page.getByRole("button", { name: "Print" })).toBeVisible();
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(dialog.getByRole("button", { name: "Create another link" })).toBeVisible();
  await dialog.getByRole("button", { name: "Done" }).click();
  await page.getByRole("radio", { name: "Edit" }).click();
  await page.getByLabel("Title").fill(`${REVIEW}, edited`);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await expect(dialog.getByText("Your last changes aren't saved, so a link doesn't show them yet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Done" }).click();
  // Done with the report itself, once it's saved: the report, not the list.
  await page.getByLabel("Title").fill(REVIEW);
  await page.locator(".rc-foot-actions").getByRole("button", { name: "Save changes" }).click();
  await page.locator(".rc-foot-actions").getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("radio", { name: "View" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("button", { name: "Print" })).toBeVisible();
  await expectHealthy(page, problems, { label: "a report's Share", root: "#root" });
});

test("the guides open with sign-in off", async ({ page, problems }) => {
  await open(page, "/guides");
  expect(new URL(page.url()).pathname).toBe("/guides");
  await expect(page.getByRole("heading", { name: "How to do it in Reliafy" })).toBeVisible();
  await expectHealthy(page, problems, { label: "/guides", root: "#root" });
  await open(page, "/guides/share-your-work");
  expect(new URL(page.url()).pathname).toBe("/guides/share-your-work");
  await expect(page.locator(".guide-head h1, .guide h1").first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Open the app" })).toBeVisible();
  await expectHealthy(page, problems, { label: "/guides/share-your-work", root: "#root" });
});

test("a shared report leads with the lives when nobody chose a time, and prints without cut tables or empty boxes", async ({ page, request }) => {
  const exp = (hours) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / hours }] });
  const rbd = await (await request.post("/api/rbds", { data: { name: `Printed ${Date.now()}`, graph: { unit: "Hours",
    nodes: [
      { id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
      { id: "a", type: "component", position: { x: 240, y: 0 }, data: { label: "Pump", model: exp(60000) } },
      { id: "b", type: "component", position: { x: 480, y: 0 }, data: { label: "Motor", model: exp(25000) } },
      { id: "output", type: "output", position: { x: 720, y: 0 }, data: {} },
    ],
    edges: [["input", "a"], ["a", "b"], ["b", "output"]].map(([source, target], i) => ({ id: `e${i}`, source, target })) } } })).json();
  // A line of ten: too wide for its text to be read on an upright page.
  const ids = Array.from({ length: 10 }, (_, i) => `n${i}`);
  const line = await (await request.post("/api/rbds", { data: { name: `Printed line ${Date.now()}`, graph: { unit: "Hours",
    nodes: [{ id: "input", type: "input", position: { x: 0, y: 0 }, data: {} },
      ...ids.map((id, i) => ({ id, type: "component", position: { x: 240 * (i + 1), y: 0 }, data: { label: `Block ${i + 1}`, model: exp(60000) } })),
      { id: "output", type: "output", position: { x: 2640, y: 0 }, data: {} }],
    edges: ["input", ...ids].map((source, i) => ({ id: `e${i}`, source, target: [...ids, "output"][i] })) } } })).json();
  const { items } = await (await request.get("/api/reports/items")).json();
  const joint = items.find((i) => /condition and life/i.test(i.name));
  const fit = items.find((i) => /Pump life — Weibull/i.test(i.name));
  const sections = [{ collection: "rbds", artifact_id: rbd.id }, { collection: "rbds", artifact_id: line.id }, joint, fit].map((i) => ({ collection: i.collection, artifact_id: i.artifact_id, note: "" }));
  const report = await (await request.post("/api/reports", { data: { title: "Printed", author: "", introduction: "", sections } })).json();
  const link = await (await request.post("/api/public-links", { data: { collection: "reports", artifact_id: report.id } })).json();
  try {
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(link.path);
    const first = page.locator(".rbd-calc .stat").first();
    await expect(first).toContainText("Mean life (MTTF)");
    await expect(page.locator(".rbd-calc .stat", { hasText: "no time was chosen" }).first()).toContainText("Reliability over the first");
    await expect(page.locator(".plot-fill .js-plotly-plot").first()).toBeVisible();

    await page.emulateMedia({ media: "print" });
    // Every chart fills its frame and stays inside it, every table is as wide as the box it's in, and
    // every block of a diagram is in its drawing.
    const over = () => page.evaluate(() => {
      const out = [];
      for (const f of document.querySelectorAll(".plot-fill")) {
        const p = f.querySelector(".js-plotly-plot")?.getBoundingClientRect();
        if (!p) continue;
        const r = f.getBoundingClientRect();
        if (p.bottom > r.bottom + 2) out.push("a chart runs out of its frame");
        if (f.querySelector(".main-svg").getBoundingClientRect().width < r.width - 24) out.push("a chart leaves its frame part empty");
      }
      for (const d of document.querySelectorAll(".public-rbd-canvas")) {
        const r = d.getBoundingClientRect();
        for (const n of d.querySelectorAll(".react-flow__node")) {
          const b = n.getBoundingClientRect();
          if (b.left < r.left || b.right > r.right || b.top < r.top || b.bottom > r.bottom) out.push(`cut: ${n.innerText.slice(0, 20)}`);
        }
      }
      for (const t of document.querySelectorAll("table")) {
        if (t.offsetWidth && t.getBoundingClientRect().right > t.closest(".card").getBoundingClientRect().right + 1) out.push(`cut: ${t.innerText.slice(0, 40)}`);
      }
      return out;
    });
    await expect.poll(over).toEqual([]);
    // The line's section has a landscape page: its heading and its diagram, nothing else.
    await expect(page.locator(".print-wide")).toHaveCount(2);
    await expect(page.locator(".report-section", { hasText: "Printed line" }).locator(".print-wide")).toHaveCount(2);

    // Back on screen the chart fills its frame again, and nothing is left of the paper's layout.
    await page.emulateMedia({ media: "screen" });
    await expect.poll(() => page.locator(".plot-fill").evaluateAll((els) => els.filter((e) => e.style.height).length)).toBe(0);
    await expect(page.locator(".print-wide, html.print-layout")).toHaveCount(0);
  } finally {
    await request.delete(`/api/public-links/${link.token}`);
    await request.delete(`/api/reports/${report.id}`);
    for (const { id } of [rbd, line]) await request.delete(`/api/rbds/${id}`);
  }
});
