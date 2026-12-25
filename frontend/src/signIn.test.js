import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { signInPath, startPath } from "./signIn.js";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

test("a page opened signed out is where signing in goes back to", () => {
  assert.equal(signInPath({ pathname: "/systems/b" }), "/login?next=%2Fsystems%2Fb");
  // A printed label's address, scanned by somebody who isn't signed in (labels.js).
  assert.equal(signInPath({ pathname: "/a/0a1b" }), "/login?next=%2Fa%2F0a1b");
  assert.equal(signInPath({ pathname: "/models/new", search: "?mode=paste", hash: "#x" }), "/login?next=%2Fmodels%2Fnew%3Fmode%3Dpaste%23x");
  const next = new URLSearchParams(signInPath({ pathname: "/models/new", search: "?mode=paste&a=1" }).split("?")[1]).get("next");
  assert.equal(next, "/models/new?mode=paste&a=1");
});

test("Home, or no page, needs no way back", () => {
  assert.equal(signInPath({ pathname: "/home" }), "/login");
  assert.equal(signInPath({ pathname: "/" }), "/login");
  assert.equal(signInPath(), "/login");
});

test("Get started opens the create-account form, then the page it was about", () => {
  assert.equal(startPath(null), "/login?signup");
  assert.equal(startPath(null, "/systems/b"), "/login?signup&next=%2Fsystems%2Fb");
  const q = new URLSearchParams(startPath(null, "/models/new?mode=paste").split("?")[1]);
  assert.equal(q.has("signup"), true);
  assert.equal(q.get("next"), "/models/new?mode=paste");
});

test("signed in, Get started goes straight there", () => {
  assert.equal(startPath({ uid: "u" }), "/home");
  assert.equal(startPath({ uid: "u" }, "/systems/b"), "/systems/b");
});

test("the tool a public page leads to is one the app has", () => {
  const routes = read("./AppShell.jsx");
  const starts = [...read("./productPages.jsx").matchAll(/^ {4}start: "([^"]+)"/gm)].map((m) => m[1]);
  assert.ok(starts.length >= 2);
  const dir = new URL("./content/learn/", import.meta.url);
  for (const f of readdirSync(dir)) {
    const m = /^cta_start: "([^"]+)"/m.exec(readFileSync(new URL(f, dir), "utf8"));
    if (m) starts.push(m[1]);
  }
  for (const s of starts) assert.ok(routes.includes(`path="${s.split("?")[0]}"`), s);
});
