import { test } from "node:test";
import assert from "node:assert/strict";
import { credentialText, statusOf } from "./organisation.js";

test("statusOf names only what needs saying", () => {
  assert.equal(statusOf({ password_set: true }), null);
  assert.equal(statusOf({ disabled: true, password_set: true }).label, "Disabled");
  assert.equal(statusOf({ password_set: false }).label, "Hasn't signed in yet");
  assert.equal(statusOf({ password_set: true, must_change_password: true }).label, "Temporary password");
});

test("credentialText describes a link or a temporary password", () => {
  assert.equal(credentialText({ temporary_password: "abcd-efgh" }).value, "abcd-efgh");
  const link = credentialText({ link: "https://x/set-password?token=t", link_hours: 72, emailed: false });
  assert.equal(link.label, "Sign-in link");
  assert.match(link.note, /3 days/);
  assert.match(link.note, /pass it on yourself/);
  assert.match(credentialText({ link: "l", emailed: true }).note, /emailed/);
});
