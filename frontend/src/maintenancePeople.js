// Who does the work and how urgent it is: the words, the Orders filters and My work's lists (no React, so
// the tests can hold them). The server's side is backend/maintenance/assigned.py.

export const MY_WORK_PATH = "/maintenance/my-work";

// The most urgent first. `tone`: the chip's (Chip.md).
export const PRIORITIES = [
  { value: "urgent", label: "Urgent", tone: "danger" },
  { value: "high", label: "High", tone: "warning" },
  { value: "normal", label: "Normal", tone: "neutral" },
  { value: "low", label: "Low", tone: "neutral" },
];
export const priorityOf = (value) => PRIORITIES.find((p) => p.value === value) || null;

export const MAX_PEOPLE = 10; // on one work order, the lead included (backend/maintenance/core/limits.py)
export const MAX_TICKED = 200; // work orders changed at once

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// A group of the team's people ({group_id, name}) leads a job until one of them takes it: "anyone in Fitters".
export const groupName = (g) => `anyone in ${g.name}`;
export const personName = (p) => (p.group_id ? `${groupName(p)}${p.left ? " (nobody is in it now)" : ""}`
  : `${p.name}${p.left ? " (left the team)" : ""}`);
const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
// "Sam Lee, Robin Hart and Acme Pumps": everyone, the lead first.
export function peopleText(people = []) {
  const names = people.map(personName);
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}
// "Sam Lee +2": who leads and how many others, for a cell or a row's line.
export function leadText(people = []) {
  if (!people.length) return "";
  const lead = people[0].group_id ? capital(groupName(people[0])) : people[0].name;
  return people.length === 1 ? lead : `${lead} +${people.length - 1}`;
}
// The group I'm in that a job is waiting on somebody from; null once it's somebody's, or it isn't my group's.
export const groupToTakeFrom = (w) => (w.people?.[0]?.group_id && w.people[0].mine ? w.people[0] : null);

// Who usually does a task or a package: "Usually done by Sam Lee. Its jobs are high priority."
export function usualText({ people = [], priority = null } = {}) {
  const p = priorityOf(priority);
  return [people.length ? `Usually done by ${peopleText(people)}.` : "Nobody in particular: its jobs start with nobody.",
    p && `Its jobs are ${p.label.toLowerCase()} priority.`].filter(Boolean).join(" ");
}
export const openJobsText = (n) => plural(n, "open job");

// The people of a form as the server takes them: blank boxes left out.
export const peopleToSend = (people = []) => people
  .map((p) => (p.group_id ? { group_id: p.group_id } : p.uid ? { uid: p.uid } : { name: (p.name || "").trim() }))
  .filter((p) => p.group_id || p.uid || p.name);
const keyOf = (p) => (p.group_id ? `group:${p.group_id}` : p.uid ? `uid:${p.uid}` : `name:${p.name}`);
export const samePeople = (a = [], b = []) => peopleToSend(a).map(keyOf).join("\n") === peopleToSend(b).map(keyOf).join("\n");

// Who still has work here and isn't in the team any more: "Ben Okafor has left the team, with 2 open work orders
// and 1 task still in their name." A group that's gone, or that nobody is in now, is said the same way.
export function leftText(row) {
  const has = [row.work_orders && plural(row.work_orders, "open work order"), row.tasks && plural(row.tasks, "task"),
    row.packages && plural(row.packages, "package")].filter(Boolean);
  const list = has.length < 2 ? has.join("") : `${has.slice(0, -1).join(", ")} and ${has.at(-1)}`;
  return row.group ? `Nobody is in ${row.name} any more, with ${list} still given to it.`
    : `${row.name} has left the team, with ${list} still in their name.`;
}
// What a hand-over did: "2 work orders and 1 task given to Sam Lee."
export function handedText(counts, to) {
  const n = [counts.work_orders && plural(counts.work_orders, "work order"), counts.tasks && plural(counts.tasks, "task"),
    counts.packages && plural(counts.packages, "package")].filter(Boolean);
  const list = n.length < 2 ? n.join("") : `${n.slice(0, -1).join(", ")} and ${n.at(-1)}`;
  return to ? `${list} given to ${to}.` : `${list} left with nobody.`;
}

// ---- the Orders list's filters -------------------------------------------------------------------

export const PRIORITY_FILTER = [{ value: "", label: "Any priority" },
  ...PRIORITIES.map(({ value, label }) => ({ value, label })), { value: "none", label: "None set" }];

// rows: null while they're being read.
export const usesPeople = (rows) => (rows || []).some((w) => w.people?.length);
export const usesPriority = (rows) => (rows || []).some((w) => w.priority);

// Everyone the list can be narrowed to: me (in a team), nobody, the team, then the others on its work orders
// (typed names, and people who have left). `chosen`: the address's, kept in the list when nobody has it now.
export function personFilter(rows = [], { members = null, groups = [] } = {}, chosen = "") {
  const mine = members?.length ? [{ value: "me", label: "Me" }] : [];
  const team = [...(members || []).map((m) => ({ value: m.uid, label: m.name })),
    ...groups.map((g) => ({ value: `group:${g.id}`, label: capital(groupName(g)) }))];
  const known = new Set(team.map((o) => o.value));
  const others = new Map();
  for (const p of rows.flatMap((w) => w.people || [])) {
    const value = p.group_id ? `group:${p.group_id}` : p.uid || `name:${p.name}`;
    if (!known.has(value) && !others.has(value.toLowerCase())) others.set(value.toLowerCase(), { value, label: capital(personName(p)) });
  }
  const list = [{ value: "", label: "Everyone" }, ...mine,
    { value: "nobody", label: "Nobody" }, ...team, ...[...others.values()].sort((a, b) => a.label.localeCompare(b.label))];
  if (chosen && !list.some((o) => o.value === chosen)) {
    list.push({ value: chosen, label: chosen.startsWith("name:") ? chosen.slice(5) : "Somebody else" });
  }
  return list;
}

// Whether a work order is one of theirs (assigned.py `_narrowed`). `me`: my own uid; mine are also those for a
// group I'm in.
export function isPersons(w, person, me = null) {
  const people = w.people || [];
  if (!person) return true;
  if (person === "nobody") return !people.length;
  if (person.startsWith("name:")) return people.some((p) => !p.uid && !p.group_id && p.name.toLowerCase() === person.slice(5).toLowerCase());
  if (person.startsWith("group:")) return people.some((p) => p.group_id === person.slice(6));
  if (person === "me" && groupToTakeFrom(w)) return true;
  const uid = person === "me" ? me : person;
  return !!uid && people.some((p) => p.uid === uid);
}
export const isPriority = (w, wanted) => !wanted || (wanted === "none" ? !w.priority : w.priority === wanted);

// ---- ticked rows ----------------------------------------------------------------------------------

// The ticked ones still in the list: one closed or filtered away meanwhile isn't changed unseen.
export const stillTicked = (ticked, rows = []) => rows.filter((w) => ticked.has(w.id));
// "3 work orders now assigned to Sam Lee and Robin Hart."
export function assignedText(n, people) {
  const orders = plural(n, "work order");
  return people.length ? `${orders} now assigned to ${peopleText(people)}.` : `${orders} now assigned to nobody.`;
}
export const priorityText = (n, value) => (value ? `${plural(n, "work order")} set to ${priorityOf(value).label.toLowerCase()} priority.`
  : `No priority on ${plural(n, "work order")} now.`);
// `day`: as it's shown ("13 Nov 2026"); "" takes the date off.
export const plannedOnText = (n, day) => (day ? `${plural(n, "work order")} planned for ${day}.` : `No planned date on ${plural(n, "work order")} now.`);

// ---- My work --------------------------------------------------------------------------------------

export const MY_WORK_LISTS = [{ key: "late", title: "Late" }, { key: "this_week", title: "This week" }, { key: "later", title: "Later" }];

// "2 late, 3 more this week, 5 later."
export function myWorkText(work) {
  const [late, week, later] = MY_WORK_LISTS.map((l) => (work?.[l.key] || []).length);
  if (!late && !week && !later) return "Nothing is assigned to you.";
  return `${[late && `${late} late`, week && `${week} ${late ? "more " : ""}this week`, later && `${later} later`]
    .filter(Boolean).join(", ")}.`;
}
// What a row says beside its due date: "planned for 13 Nov" when that's a day of its own.
export const plannedText = (w, fmt) => (w.planned_for && w.planned_for !== w.due ? `planned for ${fmt(w.planned_for)}` : "");
// The requests for approval waiting for whoever is looking.
export const approvalsText = (n) => `${plural(n, "change")} ${n === 1 ? "is" : "are"} waiting for your approval`;
export const canStart = (w) => ["open", "planned", "waiting"].includes(w.status);

// ---- hours ------------------------------------------------------------------------------------------

// The rate box for hours by one person: `usual`, their usual rate where this reader is given it; `hidden`, they
// have one and it isn't this reader's to see, so there's no box.
export function rateFor(members, uid) {
  const m = uid ? (members || []).find((x) => x.uid === uid) : null;
  if (!m?.has_rate) return { usual: null, hidden: false };
  return m.rate == null ? { usual: null, hidden: true } : { usual: m.rate, hidden: false };
}
// The hours as they're sent: a member's rate only when it isn't their usual one.
export function labourToSend(f, members) {
  const who = f.who || { name: "", uid: null };
  const { usual, hidden } = rateFor(members, who.uid);
  const rate = f.rate === "" || f.rate == null || hidden ? null : Number(f.rate);
  return { hours: Number(f.hours), ...(who.uid ? { uid: who.uid } : { who: (who.name || "").trim() }),
    rate: usual != null && rate === usual ? null : rate };
}
export const privateRatesText = (n) => (n ? `Leaves out ${plural(n, "line")} of hours at a private rate.` : "");
