import { test } from "node:test";
import assert from "node:assert/strict";
import { csrfToken, passwordProblem, toUser } from "./localAuth.js";

test("csrfToken reads its own cookie only", () => {
  assert.equal(csrfToken("a=1; reliafy_csrf=abc%3D; b=2"), "abc=");
  assert.equal(csrfToken("reliafy_csrfx=1"), "");
  assert.equal(csrfToken(""), "");
});

test("toUser maps the session view to the app's user shape", () => {
  const u = toUser({ user: { uid: "lu_1", email: "a@x.org", name: "Ada", role: "admin", must_change_password: true } });
  assert.deepEqual(u, { uid: "lu_1", email: "a@x.org", displayName: "Ada", emailVerified: true, role: "admin", mustChangePassword: true });
  assert.equal(toUser({}), null);
});

test("passwordProblem says what to fix", () => {
  assert.match(passwordProblem("short"), /at least 10/);
  assert.match(passwordProblem("a@x.org1234", undefined, "A@x.org1234"), /email/);
  assert.match(passwordProblem("long enough pw", "different"), /match/);
  assert.equal(passwordProblem("long enough pw", "long enough pw"), "");
});
