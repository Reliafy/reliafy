import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import useMediaQuery, { watchMedia } from "./useMediaQuery.js";
import usePhone, { PHONE_QUERY } from "./usePhone.js";

// A stand-in for window.matchMedia: one list per query, with its listeners.
function fakeWindow(matching) {
  const lists = new Map();
  const matchMedia = (query) => {
    if (!lists.has(query)) {
      const listeners = new Set();
      lists.set(query, {
        media: query,
        matches: matching.has(query),
        listeners,
        addEventListener: (type, fn) => { if (type === "change") listeners.add(fn); },
        removeEventListener: (type, fn) => { if (type === "change") listeners.delete(fn); },
      });
    }
    return lists.get(query);
  };
  return { matchMedia, lists };
}

function withWindow(win, fn) {
  const had = Object.prototype.hasOwnProperty.call(globalThis, "window");
  const before = globalThis.window;
  globalThis.window = win;
  try {
    return fn();
  } finally {
    if (had) globalThis.window = before;
    else delete globalThis.window;
  }
}

const Probe = ({ hook }) => String(hook());

test("the first render already has the window's answer", () => {
  const q = "(max-width: 899px)";
  withWindow(fakeWindow(new Set([q])), () => {
    assert.equal(renderToString(createElement(Probe, { hook: function useAsked() { return useMediaQuery(q); } })), "true");
    assert.equal(renderToString(createElement(Probe, { hook: function useWide() { return useMediaQuery("(min-width: 1500px)"); } })), "false");
  });
});

test("usePhone asks for the phone width, 720 px and under", () => {
  assert.equal(PHONE_QUERY, "(max-width: 720px)");
  withWindow(fakeWindow(new Set([PHONE_QUERY])), () => {
    assert.equal(renderToString(createElement(Probe, { hook: usePhone })), "true");
  });
  withWindow(fakeWindow(new Set()), () => {
    assert.equal(renderToString(createElement(Probe, { hook: usePhone })), "false");
  });
});

test("without window.matchMedia the hook throws, as each copy did", () => {
  withWindow({}, () => {
    assert.throws(() => renderToString(createElement(Probe, { hook: function useTiny() { return useMediaQuery("(max-width: 1px)"); } })), TypeError);
  });
});

test("watching reports each change and stops when told to", () => {
  const q = "(max-width: 720px)";
  const win = fakeWindow(new Set());
  withWindow(win, () => {
    const seen = [];
    const stop = watchMedia(q, (on) => seen.push(on));
    const list = win.lists.get(q);
    assert.deepEqual(seen, []); // nothing until the window changes
    assert.equal(list.listeners.size, 1);
    list.matches = true;
    list.listeners.forEach((fn) => fn());
    list.matches = false;
    list.listeners.forEach((fn) => fn());
    assert.deepEqual(seen, [true, false]);
    stop();
    assert.equal(list.listeners.size, 0);
  });
});
