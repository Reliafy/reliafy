import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { readingTime, toastClass, toastDelay, toastDismissible, toastRole } from "./toast.js";

test("a failed action interrupts; anything else waits its turn; quiet when the page speaks", () => {
  assert.equal(toastRole({}), "status");
  assert.equal(toastRole({ tone: "danger" }), "alert");
  assert.equal(toastRole({ tone: "danger", live: false }), undefined);
});

test("it goes by itself after `duration`, never while held, never with nothing to say", () => {
  assert.equal(toastDelay({ duration: 5000, message: "Saved." }), 5000);
  assert.equal(toastDelay({ duration: 5000, message: "Saved.", held: true }), null);
  assert.equal(toastDelay({ duration: 5000, message: "" }), null);
  assert.equal(toastDelay({ duration: null, message: "Saved." }), null);
  assert.equal(toastDelay({ duration: 0, message: "Saved." }), null);
});

test("the ✕ is on a box with onClose, never on a toolbar line", () => {
  const onClose = () => {};
  assert.equal(toastDismissible({ onClose }), true);
  assert.equal(toastDismissible({ placement: "inline", onClose }), true);
  assert.equal(toastDismissible({ placement: "toolbar", onClose }), false);
  assert.equal(toastDismissible({}), false);
});

test("a message longer than a toolbar's gap floats whole, for as long as it takes to read", () => {
  const long = "Added Component 4 after Flame scanner B, in series. For one beside it instead: + Add block › New block beside it.";
  assert.equal(toastClass({ placement: "toolbar", message: long }), "toast toast-toolbar is-long");
  assert.equal(toastClass({ placement: "toolbar", message: "Copied 2 blocks" }), "toast toast-toolbar");
  assert.equal(toastClass({ message: long }), "toast toast-screen"); // a box of its own already holds it
  assert.equal(readingTime("Copied 2 blocks"), 2600);
  assert.ok(readingTime(long) > 6000 && readingTime(long.repeat(9)) === 10000);
  assert.equal(readingTime("Saved. Undo", 8000), 8000);
});

test("the classes: placement, tone, empty", () => {
  assert.equal(toastClass({ message: "Hi" }), "toast toast-screen");
  assert.equal(toastClass({ placement: "inline", tone: "danger", message: "No" }), "toast toast-inline is-danger");
  assert.equal(toastClass({ placement: "toolbar", message: "" }), "toast toast-toolbar is-empty");
  assert.equal(toastClass({ placement: "nowhere", message: "x", className: "mine" }), "toast toast-screen mine");
});

// The guard: one toast. The old copies (consolidation.md, role 19) can't come back, and no new
// *-toast class family starts (README: "Never add a new class family for a job that already has one").
const src = fileURLToPath(new URL("../..", import.meta.url));
const files = (dir) => readdirSync(dir).flatMap((n) => {
  const p = join(dir, n);
  return statSync(p).isDirectory() ? files(p) : /\.(jsx?|css)$/.test(n) && !n.endsWith(".test.js") ? [p] : [];
});
const RETIRED = /\b(rcm-toast|undo-toast|pred2-toast|rbd-tb-flash)\b/;

test("no retired toast copy and no toast class of its own anywhere but ui/Toast", () => {
  const bad = [];
  for (const f of files(src)) {
    const rel = relative(src, f).split("\\").join("/");
    if (rel.startsWith("components/ui/Toast.") || rel === "components/ui/toast.js" || rel.startsWith("content/")) continue;
    const text = readFileSync(f, "utf8");
    if (RETIRED.test(text)) bad.push(`${rel}: retired toast class`);
    else if (/\.css$/.test(rel) ? /\.([a-z0-9]+-)+toast\b/.test(text) : /className=[^>]*?\b([a-z0-9]+-)+toast\b/.test(text)) bad.push(`${rel}: a toast class of its own`);
  }
  assert.deepEqual(bad, [], "use components/ui/Toast.jsx (docs/design-system/components/Toast.md)");
});
