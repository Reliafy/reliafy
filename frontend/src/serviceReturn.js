// Back in service (backend/maintenance/service_return.py): what each task's date does for the time its
// equipment was out, one choice for all of them or for any one. Pure functions, tested in
// serviceReturn.test.js.
import { formatDate } from "./dates.js";

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const CHOICE_WORDS = { keep: "Keep the date", carry_on: "Carry on", restart: "Start again" };

// How many can do something other than keep their date.
export const choosable = (view) => (view?.tasks || []).filter((t) => !t.only_keep).length;

// The three choices for all of them, each saying what it would do here.
export function returnChoices(view) {
  const n = view.due_now;
  return [
    { value: "keep", title: "Keep the dates", body: n
      ? `${plural(n, "task")} came due while it was out. ${n === 1 ? "It's" : "They're"} due now, by the original date.`
      : "None came due while it was out, so nothing changes." },
    { value: "carry_on", title: "Carry on", body: `The time out doesn't count: each date moves on by ${plural(view.days, "day")}.` },
    { value: "restart", title: "Start again", body: `What came due while it was out is due ${formatDate(view.back)}, and counts from when it's done.` },
  ];
}

// Each task's row with what it does (`what`) and the date that gives: its own choice (`own`), else the
// one for all. Start again for all is only for those that came due; by law, by use and in a package keep.
export function returnRows(view, choice, own = {}) {
  return (view?.tasks || []).map((t) => {
    const wanted = own[t.task_id] || (choice === "restart" && !t.due_now ? "keep" : choice);
    const what = t.only_keep || !t.choices?.[wanted] ? "keep" : wanted;
    return { ...t, what, date: t.choices?.[what] || t.due };
  });
}

// The choices one task has, as options with their dates.
export const rowChoices = (row) => Object.keys(CHOICE_WORDS).filter((k) => row.choices?.[k])
  .map((k) => ({ value: k, label: `${CHOICE_WORDS[k]}: ${formatDate(row.choices[k])}` }));

// What's sent: the choice for all, and the tasks that differ from it.
export function returnBody(view, choice, own = {}) {
  const all = returnRows(view, choice);
  const tasks = Object.fromEntries(returnRows(view, choice, own)
    .filter((r, i) => r.what !== all[i].what).map((r) => [r.task_id, r.what]));
  return { choice, ...(Object.keys(tasks).length ? { tasks } : {}) };
}

// The dialog's first line: how long it was out.
export const outText = (view) => `Out of service since ${formatDate(view.from)}, ${plural(view.days, "day")}${view.reason ? `: ${view.reason}` : ""}.`;

// What's said once it's back.
export function backText(name, rows, back) {
  const due = rows.filter((r) => r.date && r.date <= back).length;
  return `${name} is back in service.${due ? ` ${plural(due, "task is", "tasks are")} due now.` : ""}`;
}
