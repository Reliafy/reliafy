import { test } from "node:test";
import assert from "node:assert/strict";
import { isNotFound, plainLoadError } from "./loadFailed.js";

test("a missing item reads as not found", () => {
  for (const m of ["Not found.", "Fleet not found.", "Dataset not found", "NOT FOUND"]) {
    assert.equal(isNotFound(m), true, m);
  }
});

test("other failures stay errors", () => {
  for (const m of ["Request failed (500)", "Not authenticated", "Failed to fetch", "", null, undefined]) {
    assert.equal(isNotFound(m), false, String(m));
  }
});

test("a 404 Error reads as not found", () => {
  const e = new Error("Gone"); e.status = 404;
  assert.equal(isNotFound(e), true);
});

test("raw server and browser messages become plain words", () => {
  for (const m of ["Internal Server Error", "Request failed (500)", "Bad Gateway", "Service Unavailable",
    "[object Object]", "Traceback (most recent call last)", "", null, undefined]) {
    const text = plainLoadError(m);
    assert.match(text, /went wrong on our side/, String(m));
  }
  for (const m of ["Failed to fetch", "Load failed", "NetworkError when attempting to fetch resource."]) {
    assert.match(plainLoadError(m), /couldn't be reached/, m);
  }
});

test("a 5xx keeps plain words whatever its detail says", () => {
  const e = new Error("KeyError: 'x'"); e.status = 500;
  assert.match(plainLoadError(e), /went wrong on our side/);
});

test("a sentence written for people is kept", () => {
  for (const m of ["Not a member of this workspace.", "Simulations need Pro."]) {
    assert.equal(plainLoadError(m), m);
  }
  const e = new Error("Not authenticated"); e.status = 401;
  assert.equal(plainLoadError(e), "Not authenticated");
});

test("isRetryable: no answer or a server failure can be tried again; a refusal written for people can't (SWR-J08)", async () => {
  const { isRetryable } = await import("./loadFailed.js");
  assert.equal(isRetryable(new TypeError("Failed to fetch")), true);
  assert.equal(isRetryable("Failed to fetch"), true);
  assert.equal(isRetryable(Object.assign(new Error("Internal Server Error"), { status: 500 })), true);
  assert.equal(isRetryable("Request failed (502)"), true);
  const refusal = Object.assign(new Error("The data show no reliability growth for Goel-Okumoto (NHPP) to fit."), { status: 422 });
  assert.equal(isRetryable(refusal), false);
  assert.equal(isRetryable("Pick a dataset first."), false);
});

test("every fit page offers Try again on a fit that got no answer, in plainLoadError's words (SWR-J08)", async () => {
  const { readFileSync } = await import("node:fs");
  const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
  for (const f of ["./FitFlow.jsx", "../views/RecurrentNewPage.jsx", "../views/AltNewPage.jsx",
    "../views/DegradationNewPage.jsx", "../views/JointNewPage.jsx"]) {
    assert.match(read(f), /<ErrorNotice error=\{error\} onRetry=\{retry\?\.error === error \?/, f);
    assert.match(read(f), /setRetry\(\{ error: err[ ,]/, f);
  }
  const notice = read("./StorageCap.jsx");
  assert.match(notice, /onRetry && isRetryable\(error\)/);
  assert.match(notice, /\{plainLoadError\(error\)\}/);
  assert.match(notice, />Try again<\/Button>/);
});
