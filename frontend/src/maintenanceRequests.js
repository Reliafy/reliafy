// Requests: somebody says what's wrong, and a planner raises a job for it, adds it to one that's open already, or
// declines it. The words and the small sums, with no React, so the tests can hold them. The server's side is
// backend/maintenance/work_requests.py.
import { matches as reportMatches } from "./fieldReports.js";

export const REQUESTS_PATH = "/maintenance/inbox";
export const requestPath = (id) => `${REQUESTS_PATH}/${encodeURIComponent(id)}`;

export const MAX_PHOTOS = 10; // on one request from the browser (work_requests.py)

export const REQUEST_STATES = [
  { value: "new", label: "New", tone: "accent" },
  { value: "taken_up", label: "Taken up", tone: "success" },
  { value: "declined", label: "Declined", tone: "neutral" },
];
export const requestState = (value) => REQUEST_STATES.find((s) => s.value === value) || REQUEST_STATES[0];
export const STATE_FILTER = [{ value: "", label: "All requests" }, ...REQUEST_STATES.map(({ value, label }) => ({ value, label }))];

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// "3 new, 12 taken up, 1 declined." The line above the list.
export function countsLine(counts = {}) {
  const parts = REQUEST_STATES.filter((s) => counts[s.value]).map((s) => `${counts[s.value]} ${s.label.toLowerCase()}`);
  return parts.length ? `${parts.join(", ")}.` : "Nobody has reported a problem.";
}

export function requestMatches(r, query) {
  return reportMatches({ title: `#${r.number} ${r.title}`, notes_preview: r.words, by_name: r.by_name,
    about: [r.on, r.answer?.work_order && { name: `#${r.answer.work_order.number} ${r.answer.work_order.title}` }].filter(Boolean) }, query);
}

// ---- what became of it ----------------------------------------------------------------------------

const STEPS = { in_progress: "under way", waiting: "waiting for parts or access" };

// Where a job has got to: "planned for 4 Jan 2027", "under way", "done 6 Jan 2027". `fmt`: a day as it's shown.
export function jobStep(job, fmt) {
  if (job.status === "closed") return `done${job.closed ? ` ${fmt(job.closed)}` : ""}`;
  if (job.status === "cancelled") return `cancelled${job.cancel_reason ? `: ${job.cancel_reason}` : ""}`;
  if (STEPS[job.status]) return STEPS[job.status];
  if (job.planned_for) return `planned for ${fmt(job.planned_for)}`;
  return job.due ? `due ${fmt(job.due)}` : "not planned yet";
}

// What became of a request, for whoever asked and for the list: {text, job, tone}. `job` is the job to link to, and
// `text` follows it: "Job #12" + "planned for 4 Jan 2027". Work orders off, or marked done with no job: `text` alone.
export function outcome(r, fmt) {
  const a = r.answer;
  if (r.state === "new") return { text: jobWaiting(r) ? "job waiting for approval" : "", job: null, tone: "accent", label: "Waiting" };
  if (r.state === "declined") return { text: a?.reason || "", job: null, tone: "neutral", label: "Declined" };
  const job = a?.work_order || null;
  if (!job) {
    return { text: r.status_note || "", job: null, ...(r.status === "done" ? { tone: "success", label: "Done" } : { tone: "neutral", label: "Taken up" }) };
  }
  if (job.status === "closed") return { text: jobStep(job, fmt), job, tone: "success", label: "Done" };
  if (job.status === "cancelled") return { text: jobStep(job, fmt), job, tone: "warning", label: "Cancelled" };
  return { text: jobStep(job, fmt), job, tone: "neutral", label: "Taken up" };
}

// "Declined by Alex Moore on 3 Jan 2027: it's by design." How somebody answered it, for the request's own page.
export function answeredText(r, fmt) {
  const a = r.answer;
  if (!a) return "";
  const by = `${a.by_name ? ` by ${a.by_name}` : ""} on ${fmt(a.on)}`;
  if (a.kind === "declined") return `Declined${by}${a.reason ? `: ${a.reason}` : "."}`;
  return a.kind === "raised" ? `Job raised${by}.` : `Added to a job that was open already${by}.`;
}

// ---- the form ---------------------------------------------------------------------------------------

// Why it can't be sent yet; null when it can. `max`: the most characters it holds.
export function reportMissing(words, max) {
  const n = String(words || "").trim().length;
  if (!n) return "Say what's wrong.";
  return n > max ? "Shorten what's wrong to send it." : null;
}

// The photos picked, no more than there's room for, and what to say about any left off.
export function withPhotos(have, picked, max = MAX_PHOTOS) {
  const files = [...have, ...picked].slice(0, max);
  const over = have.length + picked.length - files.length;
  return { files, note: over ? `A report holds ${max} photos, so ${over === 1 ? "1 was" : `${over} were`} left off.` : "" };
}

// What was sent, for the toast. `failed`: photos that didn't arrive. In a `team`, what happens next too: it waits on a
// page, and nobody is messaged (if that changes, so do these words, and the guide's).
export function sentText(number, photos, { failed = 0, team = false, priority = "normal" } = {}) {
  const sent = `Request #${number} sent${photos ? ` with ${plural(photos, "photo")}` : ""}.${failed ? ` ${plural(failed, "photo")} couldn't be sent.` : ""}`;
  if (!team) return sent;
  return priority === "urgent" ? `${sent} ${TELL_SOMEBODY} My work shows what becomes of it.`
    : `${sent} Nobody is messaged: it waits in Requests for an answer, and My work shows what becomes of it.`;
}
export const TELL_SOMEBODY = "Nobody is messaged, so tell somebody directly as well.";

// Who reported one that's still waiting, when, and on what where that isn't the asset asked about (`where`: "here",
// "inside" it, or "around": what it's part of, or the place it's in): "reported 25 Dec 2026 by Kim on Gearbox".
export function waitingText(r, fmt) {
  const on = r.where === "here" || !r.on ? "" : ` on ${r.on.name}${r.where === "around" ? ", which it's in" : ""}`;
  return `reported ${fmt(r.made_on)}${r.by_name ? ` by ${r.by_name}` : ""}${on}`;
}

// "Somebody has reported this?": nothing open and nothing waiting says nothing.
export const anyAlready = (a) => !!(a && (a.jobs?.length || a.waiting?.length));

// The job a request becomes, to start its form with. (What it says goes in the job's notes on the server.)
export const jobFrom = (r) => ({
  title: r.title || "", on_id: r.on && !r.on.retired ? r.on.id : "", priority: r.priority || "",
});

// Whose a job that came from requests is: "Reported by Sam Lee, 3 Jan 2027".
export const reportedBy = (q, fmt) => `Reported by ${q.by_name || "somebody"}, ${fmt(q.made_on)}`;

// ---- an asset's page on a phone ---------------------------------------------------------------------

const byDay = (a, b) => (a || "9999").localeCompare(b || "9999");

// The work on an asset, for somebody standing at it: {open, due}. `open`: its open jobs, the soonest first. `due`: what's
// due by `today` with no job yet, a package's tasks as the one visit they're done in: [{key, name, due, overdue,
// tasks, package?, task?}]. The view is the page's own read; each of its tasks has next_due and open_work_order.
export function workHere({ work_orders: jobs = [], tasks = [], item_tasks: itemTasks = [] } = {}, today) {
  const open = jobs.filter((w) => w.status !== "closed" && w.status !== "cancelled").sort((a, b) => byDay(a.planned_for || a.due, b.planned_for || b.due));
  const due = new Map();
  for (const t of [...tasks, ...itemTasks].sort((a, b) => byDay(a.next_due, b.next_due))) {
    if (t.open_work_order || !t.next_due || !(t.overdue || t.next_due <= today)) continue;
    const key = t.package ? `package:${t.package.id}` : `task:${t.id}`;
    const row = due.get(key) || { key, name: t.package?.name || t.name, due: t.next_due, overdue: false, tasks: 0, ...(t.package ? { package: t.package } : { task: t }) };
    due.set(key, { ...row, tasks: row.tasks + 1, overdue: row.overdue || !!t.overdue });
  }
  return { open, due: [...due.values()] };
}

// Whether a job is this person's to start: theirs, or nobody's yet.
export const mayStart = (w, uid) => !w.people?.length || w.people.some((p) => p.uid && p.uid === uid);

// ---- its last day -----------------------------------------------------------------------------------
// What a request says is deleted on a day (`deletes_soon_on`, from the server two weeks before) unless it's put on a job
// or kept. Said while there's time to do either.

// "on 4 Jan 2027", or "today" (the day itself, or one the night's run hasn't reached yet).
const lastDay = (day, today, fmt) => (day <= today ? "today" : `on ${fmt(day)}`);

// In its row: "Words deleted on 4 Jan 2027".
export const goesText = (r, today, fmt) => (r.deletes_soon_on ? `Words deleted ${lastDay(r.deletes_soon_on, today, fmt)}` : "");

// Above the list: `soon` is {count, first_on}.
export function soonText(soon, today, fmt) {
  if (!soon?.count) return "";
  const day = lastDay(soon.first_on, today, fmt);
  return soon.count === 1
    ? `1 request nobody has answered loses its words and photos ${day}. Open it to answer it or keep it.`
    : `${soon.count} requests nobody has answered lose their words and photos soon, the first ${day}. Open one to answer it or keep it.`;
}

// On the request itself. `workOrders`: the module's on, so it could go on a job.
export function goesNotice(r, { today, fmt, workOrders }) {
  if (!r.deletes_soon_on) return "";
  return `Nobody has answered this yet. Its words and photos are deleted ${lastDay(r.deletes_soon_on, today, fmt)} unless ${
    workOrders ? "they go on a job or you keep them" : "you keep them"}.`;
}

// ---- answering one ----------------------------------------------------------------------------------

// The open jobs to add a request to, for a picker: those on the asset it's about, then the rest.
export function jobChoices(near, all, name = "") {
  const row = (w, hint) => ({ value: w.id, label: `#${w.number} ${w.title}`, ...(hint ? { hint } : {}) });
  const here = new Set(near.map((w) => w.id));
  const rest = all.filter((w) => !here.has(w.id));
  return [
    ...(near.length ? [{ heading: name ? `On ${name}` : "On the same asset" }, ...near.map((w) => row(w, w.here ? "" : w.on.name))] : []),
    ...(rest.length ? [...(near.length ? [{ heading: "Other open jobs" }] : []), ...rest.map((w) => row(w, w.subject?.name))] : []),
  ];
}

// An answer holds until it's opened again; one whose job was cancelled can be answered another way at once.
const holds = (a) => !!a && a.work_order?.status !== "cancelled";

// What can be done with a request now: {raise, link, decline, reopen}. `canEdit`, `workOrders` (the module's on).
export function answersFor(r, { canEdit, workOrders }) {
  if (!canEdit || r.expired) return {};
  const answered = holds(r.answer);
  return {
    raise: !answered && workOrders, link: !answered && workOrders, decline: !answered,
    reopen: answered ? r.answer.kind !== "raised" : r.state !== "new",
  };
}

// The request for approval that a job raised from this one waits for (approvals.js's rows), or null: one that's made
// already and approved after isn't waited for. While there is one, no second job is raised (JOB_WAITS says why), and
// any other answer withdraws it (insteadText): `how` is "link", "decline" or "done".
export const jobWaiting = (r) => (r.approval?.status === "waiting" && !r.approval.after && !holds(r.answer) ? r.approval : null);
export const JOB_WAITS = "Its job is waiting for approval";
export const WAITS_ALREADY = "A job for this is waiting for approval already";
const INSTEAD = { link: "Add this to an open job", decline: "Decline this", done: "Mark this done" };
export const insteadText = (how, waits) => `${INSTEAD[how]} and that approval is withdrawn, so its job isn't raised.${
  waits.draft_id ? ` The rest of its draft goes back to ${waits.asked_by.name}.` : ""}`;
