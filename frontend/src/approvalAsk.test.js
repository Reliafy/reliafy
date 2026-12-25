import test from "node:test";
import assert from "node:assert/strict";
import { SentForApproval, asOneSave, setApprovalDialog, throughApproval } from "./approvalAsk.js";

const TASK = "/api/maintenance/tasks/t1";
const HELD = { who: "Eli or Fay", says: ["“Walk round”: every 3 months"], rules: [], now: false };

// A server with a rule: what it was sent, and what it answers.
function server({ issue = () => [202, { sent_for_approval: { id: "r1" } }], together = true, refuse = () => null } = {}) {
  const calls = [];
  let drafts = 0;
  const fetchIt = async (url, opts = {}) => {
    const h = opts.headers || {};
    const how = h["X-Approval"] || null;
    calls.push([opts.method || "GET", url.replace("/api/maintenance/", ""), how, h["X-Approval-Draft"] || null, h["X-Approval-Reason"] || null]);
    const answer = (status, body, headers = {}) => new Response(JSON.stringify(body), { status, headers });
    if (url.endsWith("/withdraw")) return answer(200, {});
    if (url.endsWith("/issue")) return answer(...issue(how));
    if (refuse(url)) return answer(422, { detail: "Enter a number." });
    if (!how) return answer(409, { detail: "This needs approval.", needs_approval: HELD, together });
    if (how === "gather") {
      if (!h["X-Approval-Draft"]) drafts += 1;
      return answer(200, { id: "t1" }, { "X-Approval-Draft": h["X-Approval-Draft"] || `d${drafts}` });
    }
    return how === "send" ? answer(202, { sent_for_approval: { id: "r2" } }) : answer(200, { id: "t1" });
  };
  return { calls, fetchIt, change: (url = TASK) => throughApproval(fetchIt, url, { method: "PATCH", body: "{}" }) };
}

// The dialog, answering as told; what it was told, in order.
function dialog(t, ...answers) {
  const told = [];
  const off = setApprovalDialog({
    ask: async (held) => { told.push(["ask", held.who]); return answers.shift() ?? null; },
    sent: (r) => told.push(["sent", r.id]), made: (next) => told.push(next ? ["made", "next"] : ["made"]), done: () => told.push(["done"]),
    failed: (why, draft) => told.push(["failed", why, draft]),
  });
  t.after(off);
  return told;
}
const SEND = { how: "send", reason: "Wears faster — see report" };

test("a read, and a change no rule holds, go through untouched", async (t) => {
  const told = dialog(t);
  const seen = [];
  const fetchIt = async (url, opts) => { seen.push(opts); return new Response("{}", { status: 200 }); };
  const opts = { method: "POST", body: "{}" };
  await throughApproval(fetchIt, TASK, opts);
  await throughApproval(fetchIt, TASK, {});
  assert.equal(seen[0], opts);
  assert.deepEqual(told, []);
});

test("with no dialog on the page, a held change is refused as any other is", async () => {
  const s = server();
  assert.equal((await s.change()).status, 409);
  assert.equal(s.calls.length, 1);
});

test("a save of several requests is asked about once and sent once, whole", async (t) => {
  const told = dialog(t, SEND);
  const s = server();
  let went = 0;
  const save = asOneSave(async () => {
    await s.change();
    await s.change(`${TASK}/failure-modes/m1`);
    went += 1;
    return "saved";
  });
  await assert.rejects(save, (e) => e instanceof SentForApproval && e.sentForApproval && /Nothing has been changed/.test(e.message));
  assert.equal(went, 1, "the form's own steps carried on");
  assert.deepEqual(s.calls, [
    ["PATCH", "tasks/t1", null, null, null],
    ["PATCH", "tasks/t1", "gather", null, null],
    ["PATCH", "tasks/t1/failure-modes/m1", "gather", "d1", null],
    ["POST", "plan-drafts/d1/issue", "send", null, encodeURIComponent(SEND.reason)],
  ]);
  assert.deepEqual(told, [["ask", "Eli or Fay"], ["sent", "r1"]]);
});

test("parts of one save sent at the same moment are asked about once and gathered one by one", async (t) => {
  const told = dialog(t, SEND);
  const s = server();
  await assert.rejects(asOneSave(() => Promise.all([s.change(), s.change(`${TASK}/b`), s.change(`${TASK}/c`)])), SentForApproval);
  assert.equal(told.filter(([what]) => what === "ask").length, 1);
  assert.deepEqual(s.calls.filter((c) => c[2] === "gather").map((c) => c[3]), [null, "d1", "d1"]);
});

test("Cancel leaves the form as it was, in the server's words", async (t) => {
  dialog(t, null);
  const s = server();
  const res = await asOneSave(() => s.change());
  assert.equal(res.status, 409);
  assert.equal(s.calls.length, 1);
  // The next save starts afresh: it's asked again.
  const told = dialog(t, SEND);
  await assert.rejects(asOneSave(() => s.change()), SentForApproval);
  assert.equal(told[0][0], "ask");
});

test("a later part that's refused sends none of it, and leaves no draft behind", async (t) => {
  const told = dialog(t, SEND);
  const s = server({ refuse: (url) => url.endsWith("/bad") });
  const save = asOneSave(async () => {
    await s.change();
    const res = await s.change(`${TASK}/bad`);
    if (!res.ok) throw new Error((await res.json()).detail);
  });
  await assert.rejects(save, /Enter a number/);
  assert.deepEqual(s.calls.at(-1).slice(0, 2), ["POST", "plan-drafts/d1/withdraw"]);
  assert.deepEqual(told.at(-1), ["done"]);
});

test("a change outside any save is one of its own", async (t) => {
  const told = dialog(t, SEND);
  const s = server();
  await assert.rejects(s.change(), SentForApproval);
  assert.deepEqual(s.calls.map((c) => c[1]), ["tasks/t1", "tasks/t1", "plan-drafts/d1/issue"]);
  assert.deepEqual(told.at(-1), ["sent", "r1"]);
});

test("a visit put off waits by itself: the same request, sent again saying so", async (t) => {
  const told = dialog(t, SEND);
  const s = server({ together: false });
  await assert.rejects(asOneSave(() => s.change()), SentForApproval);
  assert.deepEqual(s.calls.map((c) => c[2]), [null, "send"]);
  assert.deepEqual(told.at(-1), ["sent", "r2"]);
});

test("done now and approved after: the save ends as if there were no rule", async (t) => {
  const told = dialog(t, { how: "now", reason: "" });
  const s = server({ issue: () => [200, {}] });
  assert.equal(await asOneSave(async () => { await s.change(); return "saved"; }), "saved");
  assert.deepEqual(told.at(-1), ["made"]);
});

test("done now, and the form goes on to a step of its own: the dialog is told, so the page isn't drawn again under it", async (t) => {
  const told = dialog(t, { how: "now", reason: "" });
  const s = server({ issue: () => [200, {}] });
  const next = () => "offered";
  assert.equal(await asOneSave(async () => { await s.change(); return next; }), next);
  assert.deepEqual(told.at(-1), ["made", "next"]);
});

test("when all of it together can't be done first, it's asked again", async (t) => {
  const told = dialog(t, { how: "now", reason: "" }, SEND);
  const issue = (how) => (how === "send" ? [202, { sent_for_approval: { id: "r1" } }] : how === "now" ? [422, { detail: "It can't." }]
    : [409, { detail: "This needs approval.", needs_approval: { ...HELD, who: "Fay" } }]);
  const s = server({ issue });
  await assert.rejects(asOneSave(() => s.change()), SentForApproval);
  assert.deepEqual(told, [["ask", "Eli or Fay"], ["ask", "Fay"], ["sent", "r1"]]);
});

test("one that can't be sent is kept as a draft, and says so", async (t) => {
  const told = dialog(t, SEND);
  const s = server({ issue: () => [409, { detail: "Walk round is already waiting for approval." }] });
  await assert.rejects(asOneSave(() => s.change()), /It wasn't sent for approval. Walk round is already waiting/);
  assert.deepEqual(told.at(-1), ["failed", "Walk round is already waiting for approval.", "d1"]);
  assert.ok(!s.calls.some((c) => c[1].endsWith("/withdraw")));
});

test("a submit that returns nothing, or throws at once, is left as it is", () => {
  assert.equal(asOneSave(() => undefined), undefined);
  assert.throws(() => asOneSave(() => { throw new Error("No name."); }), /No name/);
  assert.equal(asOneSave(() => 3), 3);
});
