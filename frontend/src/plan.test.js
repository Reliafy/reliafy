// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import {
  CAPPED_KINDS, FREE_CAPS, capPhrase, capReason, errorText, freeStorageLines, isCapRefusal, overCapText, whenProEnds, showProTags,
} from "./plan.js";
import { noSubsystemNote } from "./plan.js";

test("Free users see Pro tags", () => {
  assert.equal(showProTags({ billing_enabled: true, plan: "free", admin: false }), true);
  // The retired Agent plan isn't Pro: simulations still need Pro.
  assert.equal(showProTags({ billing_enabled: true, plan: "agent", admin: false }), true);
});

test("Pro users, operators and self-hosted (billing off) see none", () => {
  assert.equal(showProTags({ billing_enabled: true, plan: "pro", admin: false }), false);
  assert.equal(showProTags({ billing_enabled: true, plan: "free", admin: true }), false);
  assert.equal(showProTags({ billing_enabled: false, plan: "free", admin: false }), false);
});

test("no tags until the plan is known", () => {
  assert.equal(showProTags(null), false);
  assert.equal(showProTags(undefined), false);
});

test("storage cap reached: only at or past the plan's cap", async () => {
  const { storageCapReached } = await import("./plan.js");
  const free = (used) => ({ billing_enabled: true, plan: "free", admin: false,
    plan_caps: { reliability_predictions: 1 }, usage: { reliability_predictions: used } });
  assert.equal(storageCapReached(free(0), "reliability_predictions"), null);
  assert.deepEqual(storageCapReached(free(1), "reliability_predictions"), { used: 1, cap: 1 });
  assert.deepEqual(storageCapReached(free(2), "reliability_predictions"), { used: 2, cap: 1 });
  // Pro (no caps), operators, billing off and an unknown plan: never.
  assert.equal(storageCapReached({ ...free(5), plan: "pro", plan_caps: null }, "reliability_predictions"), null);
  assert.equal(storageCapReached({ ...free(5), admin: true }, "reliability_predictions"), null);
  assert.equal(storageCapReached({ ...free(5), billing_enabled: false }, "reliability_predictions"), null);
  assert.equal(storageCapReached(null, "reliability_predictions"), null);
  assert.equal(storageCapReached(free(5), "maintainability_predictions"), null);
});

test("the Free plan's last place is said before it's taken", async () => {
  const { lastPlaceNote } = await import("./plan.js");
  const free = (used, cap = 1) => ({ billing_enabled: true, plan: "free", admin: false, plan_caps: { rbds: cap }, usage: { rbds: used } });
  assert.equal(lastPlaceNote(free(0), "rbds"), "You can save this one. The Free plan keeps 1 RBD: for another, delete this one or go Pro.");
  assert.equal(lastPlaceNote(free(2, 3), "rbds"), "You can save this one, the last of the 3 RBDs the Free plan keeps. For another, delete one or go Pro.");
  assert.equal(lastPlaceNote(free(1), "rbds"), null);
  assert.equal(lastPlaceNote(free(1, 3), "rbds"), null);
  assert.equal(lastPlaceNote({ ...free(0), plan_caps: null }, "rbds"), null);
  assert.equal(lastPlaceNote(null, "rbds"), null);
});

// The public pricing copy reads FREE_CAPS, so it must match the server's
// defaults (backend/config.py FREE_MAX_*) and cover every capped kind
// (backend/services/billing.py CAPPED_KINDS), in the same order.
test("FREE_CAPS matches backend/config.py and billing.py", () => {
  const config = readFileSync(new URL("../../backend/config.py", import.meta.url), "utf8");
  const billing = readFileSync(new URL("../../backend/services/billing.py", import.meta.url), "utf8");
  const fromConfig = {};
  for (const m of config.matchAll(/^FREE_MAX_([A-Z_]+) = _int\("FREE_MAX_\1", (\d+)\)/gm)) {
    fromConfig[m[1].toLowerCase()] = Number(m[2]);
  }
  assert.deepEqual({ ...FREE_CAPS }, fromConfig);
  const kinds = billing.match(/CAPPED_KINDS = \(([^)]*)\)/)[1].match(/"([a-z_]+)"/g).map((k) => k.slice(1, -1));
  assert.deepEqual(Object.keys(FREE_CAPS), kinds);
  assert.deepEqual(CAPPED_KINDS.map(([k]) => k), kinds);
});

test("capPhrase counts with the right noun", () => {
  assert.equal(capPhrase("rbds"), "1 RBD");
  assert.equal(capPhrase("datasets"), "3 datasets");
  assert.equal(capPhrase("rbds", { rbds: 2 }), "2 RBDs");
  assert.equal(capPhrase("nope"), null);
  assert.equal(capPhrase("rbds", null), null);
});

test("freeStorageLines names every capped kind once, in plain words", () => {
  const lines = freeStorageLines();
  assert.deepEqual(lines, [
    "Save 3 datasets and 3 models",
    "1 RBD, 1 fault tree and 1 outage log",
    "1 reliability prediction and 1 maintainability prediction",
    "Degradation tracking: 1 degradation model and 3 tracked items",
    "1 fleet forecast and 1 RCM study",
    "5 lines in the asset tree and 5 failure reports",
  ]);
  // Follows a changed limit (the live caps from GET /api/billing).
  assert.match(freeStorageLines({ ...FREE_CAPS, rbds: 2 })[1], /^2 RBDs,/);
});

test("isCapRefusal and errorText", () => {
  const cap = Object.assign(new Error("You've reached the free-plan limit of 1 saved RBD."), { code: "cap", status: 402 });
  assert.equal(isCapRefusal(cap), true);
  // A member on Free saving in a team's workspace; not one whose team is held by the owner's plan.
  assert.equal(isCapRefusal(Object.assign(new Error("x"), { code: "member_pro_required" })), true);
  assert.equal(isCapRefusal(Object.assign(new Error("x"), { code: "team_frozen" })), false);
  assert.equal(isCapRefusal(Object.assign(new Error("x"), { code: "pro_required" })), false);
  assert.equal(isCapRefusal("You've reached the limit"), false);
  assert.equal(isCapRefusal(null), false);
  assert.equal(errorText(cap), cap.message);
  assert.equal(errorText("plain"), "plain");
  assert.equal(errorText(null), "");
});

test("the sub-system picker says when the plan keeps only the diagram being edited", () => {
  const free = { billing_enabled: true, plan_caps: { rbds: 1 } };
  assert.match(noSubsystemNote(free, 0), /^The Free plan keeps 1 RBD, this one, so only the samples/);
  assert.equal(noSubsystemNote(free, 1), null);
  assert.equal(noSubsystemNote({ billing_enabled: true, plan_caps: {} }, 0), null);
  assert.equal(noSubsystemNote({ billing_enabled: false, plan_caps: { rbds: 1 } }, 0), null);
});

test("a save greyed at the limit says what the plan keeps and what's there", () => {
  assert.equal(capReason("rbds", { used: 1, cap: 1 }), "The Free plan keeps 1 RBD, and you have 1");
  assert.equal(capReason("models", { used: 4, cap: 3 }), "The Free plan keeps 3 models, and you have 4");
  assert.equal(capReason("models", null), "");
  // A team this person can only view: why that is, not a limit.
  assert.equal(capReason("models", { viewOnly: "View only: editing this team needs a Pro plan." }), "View only: editing this team needs a Pro plan.");
});

test("over the limit after Pro: how many to delete, and that the rest stay", () => {
  assert.equal(overCapText({ used: 3, cap: 3 }), "delete one you no longer need to save another");
  assert.equal(overCapText({ used: 4, cap: 3 }),
    "delete 2 you no longer need to save another. You have 4, and they all stay");
});

test("what stays when Pro ends: the live limits and days, and nothing where there are none", () => {
  const lines = whenProEnds({ caps: { datasets: 3, models: 3, rbds: 1 }, run_days: { free: 7, pro: 90 } });
  assert.match(lines[0], /^Everything you've saved stays\./);
  assert.ok(lines.some((l) => l.includes("3 datasets, 3 models and 1 RBD")));
  assert.ok(lines.some((l) => l.includes("kept for its 90 days")));
  assert.ok(!whenProEnds({}).some((l) => l.includes("undefined")));
});

// What the app says is "part of Pro", and the row of the Free and Pro table that covers it. A new message
// adds its line here, and a row where none covers it.
const PRO_ROWS = [
  [/Comparing designs is part of Pro/, "Comparing designs"],
  [/it's part of Pro\./, "The cheapest design"],
  [/Bootstrap bounds are part of Pro/, "bootstrap bounds"],
  [/Checking by simulation is part of Pro/, "a test plan's check"],
  [/Sampling is part of Pro/, "a replacement calendar's sampling"],
  [/that's part of Pro\./, "Availability simulation"],
  [/The full simulation is part of Pro/, "Availability simulation"],
  [/Simulating the plan with your crews is part of Pro/, "Availability simulation"],
  [/Adding it to a library too is part of Pro/, "Libraries"],
  [/Webhooks are part of Pro/, "Webhooks"],
];
test("everything the app calls part of Pro has its row in the Free and Pro table", async () => {
  const { PRO_FEATURES } = await import("./plan.js");
  const src = new URL("./", import.meta.url);
  const billing = readFileSync(new URL("views/BillingPage.jsx", src), "utf8");
  assert.match(billing, /\.\.\.PRO_FEATURES/);
  const table = `${PRO_FEATURES.map((r) => r.label).join(" ")} ${[...billing.matchAll(/label: "([^"]+)"/g)].map((m) => m[1]).join(" ")}`;
  const missing = [];
  for (const file of readdirSync(src, { recursive: true }).filter((f) => f.endsWith(".jsx"))) {
    for (const [said] of readFileSync(new URL(file, src), "utf8").matchAll(/[^\n]*\b(?:is|are|it's|that's) part of Pro\b[^\n]*/g)) {
      const row = PRO_ROWS.find(([re]) => re.test(said))?.[1];
      if (!row || !table.includes(row)) missing.push(`${file}: ${said.trim()}`);
    }
  }
  assert.deepEqual(missing, []);
});
