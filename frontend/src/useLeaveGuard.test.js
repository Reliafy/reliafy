import { test } from "node:test";
import assert from "node:assert/strict";
import { leavesPage } from "./useLeaveGuard.js";

test("a link to another page of the app leaves it; the same page or another site doesn't", () => {
  const here = new URL("https://x.test/asset-register/explorer?tab=missions");
  assert.equal(leavesPage(new URL("https://x.test/"), here), true);
  assert.equal(leavesPage(new URL("https://x.test/asset-register/explorer?tab=summary"), here), false);
  assert.equal(leavesPage(new URL("https://other.test/"), here), false);
});
