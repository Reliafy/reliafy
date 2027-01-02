import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_SCOPES, SCOPE_LABEL, SCOPES } from "./apiTokenScopes.js";

test("a new token starts with Read only: write and ingest are opt-in", () => {
  assert.deepEqual(DEFAULT_SCOPES, ["read"]);
  assert.ok(!DEFAULT_SCOPES.includes("write") && !DEFAULT_SCOPES.includes("ingest"));
});

test("each scope says what it allows, in the tools' own words", () => {
  assert.deepEqual(SCOPES.map((s) => s.id), ["read", "write", "ingest"]);
  const hint = Object.fromEntries(SCOPES.map((s) => [s.id, s.hint]));
  assert.match(hint.read, /analyse/);
  assert.match(hint.write, /fit and save a model/);
  assert.match(hint.ingest, /can't read/);
  assert.match(hint.ingest, /new rows for a dataset/);
  assert.equal(SCOPE_LABEL.ingest, "Push data");
});
