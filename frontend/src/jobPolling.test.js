import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { POLL_FIRST_MS, POLL_MAX_FAILURES, POLL_MAX_MS, nextPollDelay, pollJob, waitForJob } from "./jobPolling.js";

// Lets the awaits inside one poll settle (setImmediate is not mocked).
const settle = () => new Promise((r) => setImmediate(r));
const lost = () => Object.assign(new Error("Not found"), { status: 404 });

function clock(t) {
  mock.timers.enable({ apis: ["setTimeout"] });
  t.after(() => mock.timers.reset());
  return async (ms) => {
    mock.timers.tick(ms);
    await settle();
  };
}

test("the waits: 1.5 s first, 1.3 times longer each time, 6 s at most", () => {
  assert.equal(POLL_FIRST_MS, 1500);
  assert.equal(POLL_MAX_MS, 6000);
  assert.equal(POLL_MAX_FAILURES, 6);
  assert.equal(nextPollDelay(1500), 1950);
  assert.equal(nextPollDelay(1950), Math.min(1950 * 1.3, 6000));
  assert.equal(nextPollDelay(5000), 6000);
  assert.equal(nextPollDelay(6000), 6000);
  // The same number the pages worked out for themselves.
  let own = 1500;
  let shared = POLL_FIRST_MS;
  for (let i = 0; i < 12; i += 1) {
    own = Math.min(own * 1.3, 6000);
    shared = nextPollDelay(shared);
    assert.equal(shared, own);
  }
});

test("nothing is asked before 1.5 s; then each ask waits 1.3 times longer", async (t) => {
  const tick = clock(t);
  let asks = 0;
  const stop = pollJob(async () => { asks += 1; return { status: "running" }; }, () => false, () => assert.fail("gave up"));
  await tick(1499);
  assert.equal(asks, 0);
  await tick(1);
  assert.equal(asks, 1);
  await tick(1949);
  assert.equal(asks, 1);
  await tick(1);
  assert.equal(asks, 2);
  await tick(1950 * 1.3 - 1);
  assert.equal(asks, 2);
  await tick(1);
  assert.equal(asks, 3);
  for (let i = 0; i < 10; i += 1) await tick(6000); // never slower than every 6 s
  assert.equal(asks, 13);
  stop();
});

test("each answer goes to onView; true ends the polling, anything else keeps it going", async (t) => {
  const tick = clock(t);
  const views = [{ status: "queued" }, { status: "running" }, { status: "done", result: 7 }];
  const seen = [];
  let asks = 0;
  pollJob(async () => views[asks++], (view) => {
    seen.push(view.status);
    if (view.status === "done") return true;
    return undefined; // a page that falls through without returning keeps polling
  }, () => assert.fail("gave up"));
  for (let i = 0; i < 6; i += 1) await tick(6000);
  assert.deepEqual(seen, ["queued", "running", "done"]);
  assert.equal(asks, 3);
});

test("a lost job (404) gives up at once", async (t) => {
  const tick = clock(t);
  let asks = 0;
  const gaveUp = [];
  pollJob(async () => { asks += 1; throw lost(); }, () => assert.fail("no view"), (err) => gaveUp.push(err.status));
  for (let i = 0; i < 4; i += 1) await tick(6000);
  assert.equal(asks, 1);
  assert.deepEqual(gaveUp, [404]);
});

test("six failed asks in a row give up; an answer in between starts the count again", async (t) => {
  const tick = clock(t);
  let asks = 0;
  const gaveUp = [];
  // Five failures, one answer, then failures for good.
  pollJob(async () => {
    asks += 1;
    if (asks === 6) return { status: "running" };
    throw new Error(`down ${asks}`);
  }, () => false, (err) => gaveUp.push(err.message));
  for (let i = 0; i < 11; i += 1) await tick(6000);
  assert.deepEqual(gaveUp, []); // asks 7–11 are only five in a row
  await tick(6000);
  assert.deepEqual(gaveUp, ["down 12"]);
  for (let i = 0; i < 3; i += 1) await tick(6000);
  assert.equal(asks, 12);
});

test("an error thrown while handling an answer counts as a failed ask", async (t) => {
  const tick = clock(t);
  let asks = 0;
  const gaveUp = [];
  pollJob(async () => { asks += 1; return { status: "running" }; }, () => { throw new Error("handler"); }, (err) => gaveUp.push(err.message));
  for (let i = 0; i < 8; i += 1) await tick(6000);
  // The answer resets the count before it is handled, so this never reaches six.
  assert.equal(asks, 8);
  assert.deepEqual(gaveUp, []);
});

test("after stopping, no callback is called: not for a pending timer, nor an ask in flight", async (t) => {
  const tick = clock(t);
  let asks = 0;
  let release;
  const seen = [];
  const stop = pollJob(() => { asks += 1; return new Promise((r) => { release = r; }); },
    (view) => { seen.push(view); return false; }, () => seen.push("gave up"));
  await tick(1500);
  assert.equal(asks, 1);
  stop(); // while the ask is in flight
  release({ status: "done" });
  await settle();
  for (let i = 0; i < 3; i += 1) await tick(6000);
  assert.equal(asks, 1);
  assert.deepEqual(seen, []);

  const stopEarly = pollJob(async () => { asks += 1; return {}; }, () => false, () => {});
  stopEarly(); // before the first ask
  await tick(6000);
  assert.equal(asks, 1);
});

test("waitForJob: a failed job rejects with its error and is never asked about again", async (t) => {
  const tick = clock(t);
  const getView = mock.fn(async () => ({ status: "failed", error: "No interval meets the target." }));
  const out = waitForJob(getView).then(() => "resolved", (e) => e.message);
  await tick(POLL_FIRST_MS);
  for (let i = 0; i < 20; i += 1) await tick(POLL_MAX_MS);
  assert.equal(await out, "No interval meets the target.");
  assert.equal(getView.mock.callCount(), 1);
});

test("waitForJob: done resolves with the result; cancelled rejects; a stale run resolves null", async (t) => {
  const tick = clock(t);
  const views = [{ status: "running" }, { status: "done", result: { ok: 1 } }];
  const done = waitForJob(async () => views.shift());
  await tick(POLL_FIRST_MS);
  await tick(nextPollDelay(POLL_FIRST_MS));
  assert.deepEqual(await done, { ok: 1 });

  const cancelled = waitForJob(async () => ({ status: "cancelled" })).catch((e) => e.message);
  await tick(POLL_FIRST_MS);
  assert.equal(await cancelled, "The calculation was cancelled.");

  let live = true;
  const stale = waitForJob(async () => ({ status: "running" }), { isLive: () => live });
  await tick(POLL_FIRST_MS);
  live = false;
  await tick(nextPollDelay(POLL_FIRST_MS));
  assert.equal(await stale, null);
});
