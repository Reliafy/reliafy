import { test } from "node:test";
import assert from "node:assert/strict";
import { guardedClose, leavesPage } from "./useLeaveGuard.js";

test("a link to another page of the app leaves it; the same page or another site doesn't", () => {
  const here = new URL("https://x.test/asset-register/explorer?tab=missions");
  assert.equal(leavesPage(new URL("https://x.test/"), here), true);
  assert.equal(leavesPage(new URL("https://x.test/asset-register/explorer?tab=summary"), here), false);
  assert.equal(leavesPage(new URL("https://other.test/"), here), false);
});

test("a dialog's own close asks first only once something's typed, and closes only on a yes (DES-J10)", async () => {
  const run = async (typed, answer) => {
    let asked = 0;
    let closed = 0;
    await guardedClose({ current: typed }, () => { asked += 1; return Promise.resolve(answer); }, () => { closed += 1; })();
    return { asked, closed };
  };
  assert.deepEqual(await run(false, false), { asked: 0, closed: 1 });
  assert.deepEqual(await run(true, false), { asked: 1, closed: 0 });
  assert.deepEqual(await run(true, true), { asked: 1, closed: 1 });
});

test("the RBD block dialog's Escape, Cancel and × go through the guard (DES-J10)", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./components/LifeModelModal.jsx", import.meta.url), "utf8");
  assert.match(src, /const close = guardedClose\(typed,/);
  assert.match(src, /<FormModal title=\{.*initial\?\.label \|\| "Block"\} onClose=\{close\}/);
});

test("the plans open beside a half-filled form: nothing asked, nothing lost", async () => {
  const { opensBeside } = await import("./useLeaveGuard.js");
  const opened = [];
  const held = [];
  const e = { preventDefault: () => held.push("default"), stopPropagation: () => held.push("others") };
  const win = { open: (...a) => opened.push(a) };
  assert.equal(opensBeside({ href: "https://x.test/models", dataset: {} }, e, win), false);
  assert.deepEqual([opened, held], [[], []]);
  assert.equal(opensBeside({ href: "https://x.test/billing", dataset: { newTab: "" } }, e, win), true);
  assert.deepEqual([opened, held], [[["https://x.test/billing", "_blank", "noopener"]], ["default", "others"]]);
});
