// Jobs that have to do with each other, and copying one: the words the job's page, Orders, My work and the
// calendar say them in (components/RelatedJobs.jsx; backend/maintenance/job_links.py, job_copy.py). Pure functions.
import { formatDate } from "./dates.js";
import { isOpenOrder } from "./maintenanceOrders.js";

// How another job is linked, said from this one's page.
const SAID = {
  waits_for: "Waits for", waited_for_by: "Waiting for this one", repair_from: "The repair from", repair: "Its repair",
  same_cause: "Same cause as", copy_of: "Copied from", done_with: "At the same stop",
};
export const linkLabel = (how) => SAID[how] || "Linked with";

// What a person chooses from, in the order they're asked. The two said the other way round are the same link
// made from the other job: `turned`.
export const LINK_CHOICES = [
  { value: "waits_for", label: "This one waits for it", help: "Whoever starts this job is told the other isn't done yet. They can start it all the same." },
  { value: "waited_for_by", label: "It waits for this one", how: "waits_for", turned: true, help: "Whoever starts the other job is told this one isn't done yet. They can start it all the same." },
  { value: "same_cause", label: "Both have the same cause", help: "Each shows the other." },
  { value: "repair_from", label: "This one repairs what it found", help: "Each shows the other." },
  { value: "repair", label: "It repairs what this one found", how: "repair_from", turned: true, help: "Each shows the other." },
];

// What to send for a choice: {id, other_id, how}, the job that waits (or repairs) first.
export function linkToSend(id, otherId, value) {
  const choice = LINK_CHOICES.find((c) => c.value === value);
  const how = choice.how || value;
  return choice.turned ? { id: otherId, other_id: id, how } : { id, other_id: otherId, how };
}

// The choices for this job: one that's done has nothing to wait for, and nothing left waiting on it.
export const linkChoices = (wo) => (isOpenOrder(wo) ? LINK_CHOICES : LINK_CHOICES.filter((c) => (c.how || c.value) !== "waits_for"));

// The jobs it can be linked to that way, for a drop-down that's typed into. Only open ones are waited for.
export function jobsToLink(wo, jobs, how) {
  const linked = new Set((wo.related || []).filter((r) => r.how === how).map((r) => r.id));
  const waits = (LINK_CHOICES.find((c) => c.value === how)?.how || how) === "waits_for";
  return (jobs || []).filter((w) => w.id !== wo.id && !linked.has(w.id) && (!waits || isOpenOrder(w)))
    .map((w) => ({ value: w.id, label: `#${w.number} ${w.title}`,
                   hint: [w.subject?.name, w.status === "closed" ? "closed" : w.status === "cancelled" ? "cancelled" : ""].filter(Boolean).join(", ") }));
}

// Whether the page says on a line of its own which job this one was raised from: one of that job's findings, not a
// link somebody made.
export const raisedFrom = (wo) => (wo.raised_from
  && !(wo.related || []).some((r) => r.how === "repair_from" && r.by_hand && r.id === wo.raised_from.id) ? wo.raised_from : null);

// The rows of its page's Related jobs: its links, less what the page says already: the job it was raised from, and
// the repair jobs beside its own findings (follow_ups).
export function relatedRows(wo) {
  const said = new Set((wo.follow_ups || []).map((f) => f.work_order?.id).filter(Boolean));
  const from = raisedFrom(wo)?.id;
  return (wo.related || []).filter((r) => r.by_hand || !(r.how === "repair" ? said.has(r.id) : r.how === "repair_from" && r.id === from));
}

// The visits of other packages this one covers, a line each: "Covers Quarterly service's visit due 15 Nov 2027".
export const coversRows = (wo) => (wo.covered_visits || []).map((c) => ({
  key: `${c.package.id}:${c.visit_on}`, text: `Covers ${c.package.name}'s visit due ${formatDate(c.visit_on)}`,
}));

// "Waits for #12", or "Waits for #12 and 2 more": a job's row, while what it waits for isn't done. "" when nothing.
export function waitsText(w) {
  const on = w?.waits_for || [];
  if (!on.length) return "";
  return `Waits for #${on[0].number}${on.length > 1 ? ` and ${on.length - 1} more` : ""}`;
}

// What to ask before starting a job that waits for another, for useConfirm; null when it waits for nothing. It's
// a warning: whoever is at the job knows best.
export function startWarning(w) {
  const on = w?.waits_for || [];
  if (!on.length) return null;
  return {
    title: `Start #${w.number} now?`,
    body: on.length === 1 ? "It waits for a job that isn't done yet:" : "It waits for jobs that aren't done yet:",
    lines: on.map((x) => `#${x.number} ${x.title}`),
    confirmLabel: "Start it anyway", cancelLabel: "Not yet", destructive: false,
  };
}

// ---- copying ---------------------------------------------------------------------------

// What a copy brings, for the dialog: it says the asset, and that a plan's visit doesn't come with it.
export function copyNote(wo) {
  const on = wo.subject?.name ? `On ${wo.subject.name}, with` : "With";
  return `${on} the same words, steps, parts, priority and people.`
    + (wo.task || wo.package ? " It's a job of its own: it doesn't count as a visit of the plan." : "");
}

// {title, planned_for, due} as they're sent; an empty date is none.
export const copyToSend = (f) => ({ title: f.title.trim(), planned_for: f.planned_for || null, due: f.due || null });
