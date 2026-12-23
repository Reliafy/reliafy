import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createBackGuard, stepsMoved } from "./backGuard.js";

// A browser's window: entries with the router's numbers, and listeners called in the order added.
function browser(paths, start) {
  const listeners = [];
  const win = {
    at: start, log: [],
    get location() { return { pathname: paths[win.at] }; },
    history: {
      get state() { return { idx: win.at }; },
      go(n) { win.at += n; win.fire(); },
    },
    addEventListener: (_, fn) => listeners.push(fn),
    fire() {
      let stopped = false;
      const e = { stopImmediatePropagation: () => { stopped = true; } };
      for (const fn of listeners) if (!stopped) fn(e);
    },
  };
  win.guard = createBackGuard(win);
  win.addEventListener("popstate", () => win.log.push(win.location.pathname)); // the router
  return win;
}
const later = () => new Promise((r) => setTimeout(r, 5));

const at = (paths, i) => () => ({ pathname: paths[i], idx: i });

test("Back with unsaved work puts the address back, asks, and goes only on a yes", async () => {
  const paths = ["/home", "/models", "/models/new"];
  const win = browser(paths, 2);
  let dirty = true;
  let answer = false;
  let asked = 0;
  const stop = win.guard.hold({ at: at(paths, 2), isDirty: () => dirty, ask: async () => { asked += 1; return answer; } });
  win.history.go(-1);
  await later();
  assert.deepEqual([win.location.pathname, asked, win.log], ["/models/new", 1, []]); // stayed, and the router never heard
  answer = true;
  win.history.go(-2); // two entries at once (the Back button's list)
  await later();
  assert.deepEqual([win.location.pathname, asked, win.log], ["/home", 2, ["/home"]]);
  // Saved: Back is the browser's own again.
  win.at = 2; dirty = false;
  win.history.go(-1);
  await later();
  assert.deepEqual([asked, win.log], [2, ["/home", "/models"]]);
  stop();
});

test("a move inside the page (its tabs) isn't held, and a page with nothing to lose isn't asked", async () => {
  const paths = ["/models", "/systems/b", "/systems/b"];
  const win = browser(paths, 2);
  let asked = 0;
  const guard = { at: at(paths, 2), isDirty: () => true, ask: async () => { asked += 1; return true; } };
  const stops = [win.guard.hold(guard), win.guard.hold({ ...guard, isDirty: () => false })];
  win.history.go(-1);
  await later();
  assert.deepEqual([asked, win.log], [0, ["/systems/b"]]);
  win.at = 2;
  win.history.go(-2);
  await later();
  assert.deepEqual([asked, win.location.pathname], [1, "/models"]);
  stops.forEach((s) => s());
});

test("an open dialog is asked before its page, and a no to either stays", async () => {
  const paths = ["/systems", "/systems/b"];
  const win = browser(paths, 1);
  const asked = [];
  let pageSays = false;
  win.guard.hold({ at: at(paths, 1), isDirty: () => true, ask: async () => { asked.push("page"); return pageSays; } });
  win.guard.hold({ at: at(paths, 1), isDirty: () => true, ask: async () => { asked.push("dialog"); return true; } });
  win.history.go(-1);
  await later();
  assert.deepEqual([asked, win.location.pathname], [["dialog", "page"], "/systems/b"]);
  pageSays = true;
  win.history.go(-1);
  await later();
  assert.equal(win.location.pathname, "/systems");
});

test("the listener is on the window before the router's: main.jsx loads it", () => {
  assert.match(readFileSync(new URL("./main.jsx", import.meta.url), "utf8"), /^import "\.\/backGuard\.js";/m);
});

test("how far a move went comes from the router's numbers, else it's one step Back", () => {
  assert.equal(stepsMoved(3, 1), -2);
  assert.equal(stepsMoved(3, 4), 1);
  assert.equal(stepsMoved(3, undefined), -1);
});

test("Back while a link's or an Escape's question is up doesn't ask a second one", async () => {
  const paths = ["/home", "/data"];
  const win = browser(paths, 1);
  let asked = 0;
  win.guard.hold({ at: at(paths, 1), isDirty: () => true, ask: async () => { asked += 1; return true; } });
  let answer;
  const question = win.guard.question(() => new Promise((r) => { answer = r; }));
  win.history.go(-1);
  await later();
  assert.deepEqual([win.location.pathname, asked], ["/data", 0]); // held, with the one question still up
  assert.equal(await win.guard.question(async () => true), false); // and no third way to ask it twice
  answer(true);
  assert.equal(await question, true);
  win.history.go(-1); // answered: Back asks as before
  await later();
  assert.deepEqual([win.location.pathname, asked], ["/home", 1]);
});

test("leaving another way (changing workspace) asks everything open that has something to lose", async () => {
  const paths = ["/models/new"];
  const win = browser(paths, 0);
  const asked = [];
  let answer = true;
  const hold = (name, dirty) => win.guard.hold({ at: at(paths, 0), isDirty: () => dirty, ask: async () => { asked.push(name); return answer; } });
  assert.equal(await win.guard.leave(), true); // nothing open
  hold("page", true); hold("saved pane", false); hold("dialog", true);
  assert.equal(await win.guard.leave(), true);
  assert.deepEqual(asked, ["dialog", "page"]);
  answer = false;
  assert.equal(await win.guard.leave(), false);
  assert.deepEqual(asked, ["dialog", "page", "dialog"]); // a no ends it
  assert.deepEqual(win.log, []); // the address never moved
});
