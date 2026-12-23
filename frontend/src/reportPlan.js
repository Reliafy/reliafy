// A corrective action that changes the maintenance plan (ReportPlanChanges.jsx): a task done more or less
// often, a new task, or a new decision for the failure mode. The server keeps it on the action
// (backend/maintenance/report_plan.py) and says what came of it once it's made; this module holds the
// form, what's sent, and the words.
import { SCHEDULED } from "./decisionCheck.js";
import { dayText } from "./measuringPoint.js";
import { decisionTiming, rcmHowProblem, rcmTaskBody, takesFirstDate } from "./rcmHowOften.js";
import { OUTCOME_LABEL, everyText } from "./rcmWorksheet.js";

export const PLAN_KINDS = [
  { id: "interval", label: "How often a task is done" },
  { id: "task", label: "A new task" },
  { id: "decision", label: "A new decision" },
];

// The kinds of task offered: failure finding only for a failure nobody would notice.
export const taskKinds = (mode) => SCHEDULED.filter((k) => k !== "failure_finding" || mode?.hidden === true || mode?.consequence === "hidden")
  .map((k) => ({ id: k, label: OUTCOME_LABEL[k] }));

// Why it can't be proposed yet, in words, or null. A decision is made in its own dialog.
export function proposalWhy({ kind, taskId, how, name, outcome }) {
  if (kind === "decision") return null;
  if (kind === "interval" && !taskId) return "Choose the task.";
  if (kind === "task" && !outcome) return "Choose the kind of task.";
  if (kind === "task" && !(name || "").trim()) return "Name the task.";
  return how ? rcmHowProblem(how) : "Say how often.";
}

// The change as the server takes it. `answer`: the decision dialog's ({hidden, consequence, decision}).
export function proposalChange({ kind, task, modeId, how, name, outcome, answer, first = "" }, today) {
  if (kind === "decision") return { failure_mode_id: modeId, ...answer };
  if (kind === "task") {
    const { interval_unit: unit, ...timing } = decisionTiming(how, today, takesFirstDate(how) ? first : "");
    return { failure_mode_id: modeId, add_task: { name: name.trim(), outcome, unit, ...timing } };
  }
  return { task_id: task.id, ...rcmTaskBody(how, task, today) };
}

// Where it goes: an open action that proposes nothing yet, or a new one with who and when.
export function proposalBody(change, { actionId = "", what = "", owner = "", due = "" }) {
  if (actionId) return { change, action_id: actionId };
  return { change, ...(what.trim() ? { what: what.trim() } : {}), ...(owner.trim() ? { owner: owner.trim() } : {}), ...(due ? { due } : {}) };
}

// The report's actions that change the plan, and those that could.
export const planActions = (report) => (report?.actions || []).filter((a) => a.plan);
export const freeActions = (report) => (report?.actions || []).filter((a) => a.status === "open" && !a.plan);

// A failure mode in a position's RCM read, with its decision and tasks, or null.
export function modeInRcm(rcm, id) {
  for (const p of rcm?.positions || []) {
    const modes = [...(p.unassigned || []), ...(p.functions || []).flatMap((f) => [
      ...(f.modes || []), ...(f.failures || f.functional_failures || []).flatMap((x) => x.modes || x.failure_modes || [])])];
    const found = modes.find((m) => m.id === id);
    if (found) return found;
  }
  return null;
}

export const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

// What a proposal says, now and after: {about, now, after}.
export function planWas(plan) {
  return { about: plan.about?.name || "", now: cap(plan.from) || "–", after: cap(plan.to) || "–" };
}

// What came of a change that was made: a line for each task it was about.
export function planOutcome(plan) {
  if (plan.state !== "made") return [];
  const tasks = plan.tasks || [];
  if (!tasks.length) return [{ id: "none", text: plan.kind === "decision" ? "No task is scheduled for it." : "Its task isn't in the plan any more." }];
  return tasks.map((t) => {
    if (t.retired) return { id: t.id, name: t.name, text: "Not in the plan any more." };
    const done = t.done_since ? `Done since, last on ${dayText(t.last_done)}.` : "Not done since.";
    return { id: t.id, name: t.name, text: `${cap(t.how_often) || "No interval"} now. ${done}` };
  });
}

// Who proposed it and when, or made it.
export function planWho(plan) {
  const at = plan.made || plan.proposed || {};
  return `${plan.made ? "Made" : "Proposed"} ${at.on ? dayText(at.on) : ""}${at.by ? ` by ${at.by}` : ""}`.trim();
}

// A task in the picker: its name, and how often it's done now.
export const taskOption = (t) => [t.name, everyText({ ...t, trigger: null })].filter(Boolean).join(", ");
