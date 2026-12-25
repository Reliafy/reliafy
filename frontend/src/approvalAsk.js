// A change an approval rule holds. The server answers 409 and writes nothing
// (backend/maintenance/approvals/gate.py); every request that writes comes past
// here (api/core.js), so no form has to know about rules. Whoever is saving is
// asked once, in the one dialog (components/approvals/NeedsApproval.jsx), whether
// to send it for approval, and the same request then goes again saying so.
//
// One save on a screen can be several requests: a new task, then its cost, then
// the failure modes it's for. asOneSave() marks where a save starts and ends
// (every FormModal, useSendOnce and useConfirm `run` does). Once the first of them
// is held and sent, it and the rest are gathered in a draft on the server, each
// answering as if it had been made, and the draft is sent when the save ends: the
// people asked see all of it, and it's made whole or not at all.

const DRAFTS = "/api/maintenance/plan-drafts/";
const SENT = "Sent for approval. Nothing has been changed yet.";

let dialog = null;
let save = null;

// The dialog, once it's on the page: {ask(held), sent(request), made(next), done(),
// failed(words, draftId)}, ask resolving to {how: "send" | "now", reason}, or null
// for Cancel. `next`: the form goes on to a step of its own now. Returns what takes it off again. With none (a page outside the app)
// a held change is refused in the server's words.
export function setApprovalDialog(d) {
  dialog = d;
  return () => { if (dialog === d) dialog = null; };
}

// What a save throws once its changes have gone for approval: nothing was made,
// so whatever would come next (say it's saved, open the new record) doesn't run.
export class SentForApproval extends Error {
  constructor(message = SENT) {
    super(message);
    this.sentForApproval = true;
  }
}

const newSave = () => ({ answer: null, asking: null, draft: null, turn: Promise.resolve(), fetchIt: null, workspace: null });

// Run one save, start to end. What it returns or throws is `run`'s, except once
// it has been sent for approval. A `run` that returns no promise is left as it is.
export function asOneSave(run) {
  if (save) return run(); // part of one already
  const mine = newSave();
  save = mine;
  let out;
  try {
    out = run();
  } catch (err) {
    save = null;
    throw err;
  }
  if (!out || typeof out.then !== "function") {
    save = null;
    return out;
  }
  return ended(mine, out);
}

// Whether what's being saved now is on its way to be approved: once a part of it is refused none of it is
// sent, so the whole save fails (it isn't left half done, with the rest to try again).
export const inApproval = () => !!save?.answer;

const over = (mine) => { if (save === mine) save = null; };

async function ended(mine, out) {
  let result;
  try {
    result = await out;
  } catch (err) {
    over(mine);
    // A later part was refused, so none of it is sent: the form still has it all.
    if (mine.answer) await giveUp(mine);
    throw err;
  }
  over(mine);
  if (mine.answer) await finish(mine, typeof result === "function");
  return result;
}

const said = ({ how, reason }) => ({ "X-Approval": how, ...(reason ? { "X-Approval-Reason": encodeURIComponent(reason) } : {}) });
const read = (res) => res.clone().json().catch(() => ({}));

// A request on its way out. `fetchIt(url, opts)` sends it and resolves to the
// Response; so does this, except for a change sent for approval on its own.
export async function throughApproval(fetchIt, url, opts = {}) {
  if (["GET", "HEAD"].includes((opts.method || "GET").toUpperCase())) return fetchIt(url, opts);
  const mine = save;
  if (mine?.answer) return gathered(mine, url, opts);
  const res = await fetchIt(url, opts);
  if (res.status !== 409 || !dialog) return res;
  const { needs_approval: held, together } = await read(res);
  if (!held) return res;
  if (!together) {
    const answer = await dialog.ask(held);
    return answer ? alone(fetchIt, url, opts, answer) : res;
  }
  // Two parts of one save held at once are asked about once.
  const whole = mine || newSave();
  whole.asking ||= dialog.ask(held);
  const answer = await whole.asking;
  if (!answer) {
    whole.asking = null;
    return res;
  }
  Object.assign(whole, { answer, fetchIt, workspace: opts.workspace });
  const out = await gathered(whole, url, opts);
  if (!mine) await (out.ok ? finish(whole) : giveUp(whole));
  return out;
}

// One thing that's no plan change (a visit put off, a job closed): it waits by itself.
async function alone(fetchIt, url, opts, answer) {
  const res = await fetchIt(url, { ...opts, headers: { ...opts.headers, ...said(answer) } }).catch((err) => { dialog?.done(); throw err; });
  if (res.status !== 202) {
    dialog?.done();
    return res;
  }
  dialog?.sent((await read(res)).sent_for_approval);
  throw new SentForApproval();
}

// Put it in the save's draft, one at a time: the first opens it, the rest name it.
function gathered(mine, url, opts) {
  const next = mine.turn.then(async () => {
    const res = await mine.fetchIt(url, { ...opts, headers: {
      ...opts.headers, "X-Approval": "gather", ...(mine.draft ? { "X-Approval-Draft": mine.draft } : {}) } });
    mine.draft = res.headers.get("X-Approval-Draft") || mine.draft;
    return res;
  });
  mine.turn = next.catch(() => {});
  return next;
}

const toDraft = (mine, what, headers = {}) => mine.fetchIt(`${DRAFTS}${encodeURIComponent(mine.draft)}/${what}`, {
  method: "POST", body: "{}", headers: { "Content-Type": "application/json", ...headers },
  ...(mine.workspace ? { workspace: mine.workspace } : {}),
});

// The save is over: send what it gathered. `next`: it ended in a function, its form's next step (useSendOnce).
async function finish(mine, next = false) {
  if (!mine.draft) { // nothing it held was a change after all
    dialog?.done();
    return;
  }
  for (;;) {
    let res, data;
    try {
      res = await toDraft(mine, "issue", said(mine.answer));
      data = await read(res);
      // All of it together meets a rule that doesn't allow doing it first: ask again, saying so.
      if (!res.ok && mine.answer.how === "now") {
        res = await toDraft(mine, "issue");
        data = await read(res);
      }
    } catch {
      data = {};
    }
    if (res?.status === 202) {
      dialog?.sent(data.sent_for_approval);
      throw new SentForApproval();
    }
    if (res?.ok) {
      dialog?.made(next);
      return;
    }
    if (data.needs_approval && mine.answer.how === "now") {
      const answer = await dialog?.ask(data.needs_approval);
      if (answer) {
        mine.answer = answer;
        continue;
      }
      await giveUp(mine);
      throw new SentForApproval("Nothing has been changed: this needs approval.");
    }
    const why = data.detail || "Couldn't reach the server. Check your connection and try again.";
    dialog?.failed(why, mine.draft);
    throw new SentForApproval(`It wasn't sent for approval. ${why}`);
  }
}

// None of it is sent. The draft goes too: it held only this.
async function giveUp(mine) {
  if (mine.draft) await toDraft(mine, "withdraw").catch(() => {});
  dialog?.done();
}
