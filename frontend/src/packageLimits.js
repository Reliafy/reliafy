// A task's own interval and second limit, checked against its package's visits (the server's
// own_limit and visited_often on a package's tasks and on a task; PackageLimits.jsx draws them, and
// Home counts the ones nobody has answered). No date is worked out here, and none moves for a check.
import { formatDate } from "./dates.js";
import { packagePath } from "./maintenanceOrders.js";

// A package's tasks (or one task, as [task]) by what there is to say:
//   ask       a visit comes later than the task's own limit allows, and nobody has answered
//   accepted  the same, accepted with a reason
//   unknown   its next visit is at a reading, and nothing says when that is
//   often     visited far more often than its own interval asks
export function limitRows(tasks = []) {
  const out = { ask: [], accepted: [], unknown: [], often: [] };
  for (const t of tasks || []) {
    if (t.retired) continue;
    const own = t.own_limit;
    if (own?.late && own.accepted) out.accepted.push(t);
    else if (own?.late) out.ask.push(t);
    else if (own) out.unknown.push(t);
    if (t.visited_often) out.often.push(t);
  }
  return out;
}
export const nothingToSay = (rows) => Object.values(rows).every((list) => list.length === 0);

// Where a task is, when that isn't the package's own position: two positions often have a task of the
// same name, and only this tells them apart ("Cooling fan"; "Pump A › Motor", inside another).
export function taskPlace(task, pkg) {
  const at = task?.subject;
  if (!at?.name || at.id === pkg?.subject?.id) return "";
  return at.within && at.within !== pkg?.subject?.name ? `${at.within} › ${at.name}` : at.name;
}
export const taskNamed = (task, pkg) => [task.name, taskPlace(task, pkg)].filter(Boolean).join(" on ");

// The warning's first line: how many tasks need an answer.
export function askTitle(n) {
  return n === 1 ? "1 task comes due before the package visits it" : `${n} tasks come due before the package visits them`;
}
export function oftenTitle(n) {
  return n === 1 ? "1 task is visited more often than it needs" : `${n} tasks are visited more often than they need`;
}

// What was accepted: "Accepted 23 Dec 2026: low hours this year".
export function acceptedText(own) {
  const a = own?.accepted;
  if (!a) return "";
  return `Accepted${a.on ? ` ${formatDate(a.on)}` : ""}${a.reason ? `: ${a.reason}` : ""}`;
}

// The PATCH that puts a task on every 2nd (3rd…) visit: the server's own setting, sent as it came.
export const oftenBody = (task) => ({ tasks: [task.visited_often.setting] });

// Said after tasks were added to a package: which of them come due before it visits them.
export function addedNote(pkg, ids = []) {
  const added = new Set(ids);
  const late = limitRows(pkg?.tasks).ask.filter((t) => added.has(t.task_id));
  if (!late.length) return "";
  return late.length === 1 ? `${late[0].name} comes due before its next visit: the package shows the choices.`
    : `${late.length} of them come due before their next visit: the package shows the choices.`;
}

// Home's "Needs attention": each task its package visits too late, not accepted, opening its package.
export function limitAttention(maintenance) {
  return (maintenance?.package_limits || []).map((x) => ({
    key: `limit-${x.task.id}`,
    kind: "Visit too late",
    tone: "warning",
    name: x.task.name,
    url: packagePath(x.package.id),
    detail: `${x.text} · ${x.package.name}`,
    at: null,
  }));
}

// Left off its visit: which one, why, and that it's still to do ("Not done on the visit of
// 15 Jan 2027: no access. It goes on the next one.").
export function leftOffText(task) {
  const x = task?.left_off;
  if (!x) return "";
  return `Not done on the visit of ${formatDate(x.visit_on)}${x.reason ? `: ${x.reason}` : ""}. It goes on the next one.`;
}
