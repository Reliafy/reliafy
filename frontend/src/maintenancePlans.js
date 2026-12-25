// Maintenance › Plans: the words and figures of an asset's or a place's plan (views/MaintenancePlan.jsx),
// of a draft of changes to it (views/MaintenancePlanDraft.jsx), and the changes a draft's forms make
// (components/PlanChangeForms.jsx). Pure: no React, so the tests can hold it.
//
// A figure nobody has entered shows as "Not entered" or a dash, never as 0: the server counts how many
// are missing (no_hours, no_cost), and a total says it leaves them out.
import { COUNTS_HEADING, COUNTS_WORDS, countsOfTiming } from "./countsFrom.js";
import { formatDate } from "./dates.js";
import { formatCount, formatDecimals } from "./format.js";
import { taskBody, unitWord } from "./howOften.js";
import { PLANS_PATH } from "./maintenanceOrders.js";
import { exactCost } from "./money.js";
import { editBody } from "./packagePage.js";
import { OUTCOME_LABEL } from "./rcmWorksheet.js";

export { PLANS_PATH };
export const PLAN_DRAFTS_PATH = `${PLANS_PATH}/drafts`;
// The plan of a position, a place, or a plan's own id; draftId: changes made there go into that draft.
export const planPath = (id, draftId = null) =>
  `${PLANS_PATH}/${encodeURIComponent(id)}${draftId ? `?draft=${encodeURIComponent(draftId)}` : ""}`;
export const planDraftPath = (id) => `${PLAN_DRAFTS_PATH}/${encodeURIComponent(id)}`;

const MISSING = "—";
export const NOT_ENTERED = "Not entered";
export const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// ---- figures -------------------------------------------------------------------------------------

// A plan's money is a sum of what was typed in, not an estimate: whole dollars, in full.
export const planMoney = (v) => exactCost(Math.abs(v) >= 100 ? Math.round(v) : v);
export const planHours = (v) => (v == null ? MISSING : `${formatDecimals(v, { max: 1 })} h`);

// A total, or "Not entered" when it's nothing but missing figures.
const total = (v, missing, fmt) => (!v && missing ? NOT_ENTERED : fmt(v));
const leftOut = (n, what) => (n ? `Leaves out ${plural(n, "task")} with no ${what} entered` : "");

// The year's four tiles. workOrders: whether work orders are used here (workManagement.js).
export function yearTiles(year, { workOrders = true } = {}) {
  if (!year) return [];
  return [
    { label: "Package visits", value: formatCount(year.visits), hint: `Tasks fall due ${plural(year.tasks, "time")} in all` },
    workOrders
      ? { label: "Work orders", value: formatCount(year.jobs), hint: "One a visit, and one for each task done on its own" }
      : null,
    { label: "Labour", value: total(year.labour_hours, year.no_hours, planHours), hint: leftOut(year.no_hours, "hours") || undefined },
    { label: "Cost", value: total(year.cost, year.no_cost, planMoney),
      hint: leftOut(year.no_cost, "cost") || (year.materials_cost ? `${planMoney(year.materials_cost)} of it parts` : undefined) },
  ].filter(Boolean);
}

const signed = (d, fmt) => (Math.abs(d) < 1e-9 ? "No change" : `${d > 0 ? "+" : "−"}${fmt(Math.abs(d))}`);

// A draft's twelve months, before and after: [{label, before, after, change, notes}]. notes {before, after, change}: what
// each figure leaves out, said under it. With no hours or cost entered for a task the draft adds, stops or moves, the
// totals differ by something else than what the draft takes or saves, so the difference isn't given.
export function beforeAfterRows(year, { workOrders = true } = {}) {
  if (!year) return [];
  const { before: b, after: a, change: c } = year;
  const row = (label, key, fmt, missing = null, what = "") => {
    const [was, now] = [total(b[key], missing && b[missing], fmt), total(a[key], missing && a[missing], fmt)];
    const known = was !== NOT_ENTERED && now !== NOT_ENTERED;
    const unknown = (missing && c?.[missing]) || 0;
    const without = (value, n) => (missing && n && value !== NOT_ENTERED ? `${plural(n, "task")} with no ${what}` : "");
    return {
      label, before: was, after: now, change: unknown ? "Not known" : known ? signed(a[key] - b[key], fmt) : MISSING,
      notes: { before: without(was, b[missing]), after: without(now, a[missing]),
        change: unknown ? `${plural(unknown, "changed task")} with no ${what}` : "" },
    };
  };
  return [
    row("Package visits", "visits", formatCount),
    workOrders ? row("Work orders", "jobs", formatCount) : null,
    row("Times a task is done", "tasks", formatCount),
    row("Labour", "labour_hours", planHours, "no_hours", "hours"),
    row("Cost", "cost", planMoney, "no_cost", "cost"),
  ].filter(Boolean);
}

const pair = (before, after, key, fmt) => {
  const show = (side) => (side == null ? MISSING : fmt(side[key]));
  const [was, now] = [show(before), show(after)];
  return { was, now, same: was === now };
};
const day = (v) => formatDate(v) || MISSING;

// What a package that has come in or gone says: it may go on elsewhere, with tasks that aren't this plan's.
export const PACKAGE_STATES = ["Now in this plan", "Out of this plan"];

// The tasks and packages whose year changes: what each was and will be.
export function changedYearRows(rows = [], [came, went] = ["New", "Taken out"]) {
  return rows.map((r) => {
    const figures = {
      times: pair(r.before, r.after, "count", formatCount), next: pair(r.before, r.after, "next", day),
      hours: pair(r.before, r.after, "hours", planHours), cost: pair(r.before, r.after, "cost", planMoney),
    };
    return {
      id: r.id, name: r.name, on: r.position?.name || "",
      state: !r.before ? came : !r.after ? went : "", tone: r.before ? "neutral" : "accent", ...figures,
      // Said when none of the figures show it: the next visit stays (its job is raised), the ones after it move.
      later: r.dates_move && Object.values(figures).every((f) => f.same) ? "later dates move" : "",
    };
  });
}

// ---- the list of plans -------------------------------------------------------------------------------

const matching = (query, ...texts) => {
  const text = texts.filter(Boolean).join(" ").toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((w) => text.includes(w));
};
const WAITING = ["open", "sent"];

// The assets (the tree's top positions) and places a plan can be opened for, as a Select's options.
export function planChoices(tree = [], locations = []) {
  const byName = (a, b) => a.label.localeCompare(b.label);
  const assets = (tree || []).map((p) => ({ value: p.id, label: p.name })).sort(byName);
  const places = (locations || []).map((l) => ({ value: l.id, label: l.display || l.name })).sort(byName);
  return [...(assets.length ? [{ heading: "Assets" }, ...assets] : []), ...(places.length ? [{ heading: "Places" }, ...places] : [])];
}

// The plans matching a search, each with how many drafts of changes to it are waiting.
export function shownPlans(plans, drafts, query = "") {
  return plans.filter((p) => matching(query, p.name, p.subject?.name, p.owner))
    .map((p) => ({ ...p, drafts: drafts.filter((d) => d.plan_id === p.id && WAITING.includes(d.status)).length }));
}

export const DRAFT_STATUSES = [
  { value: "", label: "Not issued yet" }, { value: "issued", label: "Issued" }, { value: "withdrawn", label: "Withdrawn" }, { value: "all", label: "All" },
];
export const listedDrafts = (drafts, status = "", query = "") => drafts.filter((d) =>
  (status === "all" || (status ? d.status === status : WAITING.includes(d.status))) && matching(query, String(d.number), d.title, d.plan?.name, d.by_name));

// ---- its versions --------------------------------------------------------------------------------------

// Who approved a version: [{who, on, said}], or in a few words when nobody has (note).
export function approvedBy(version) {
  const { approval, draft } = version;
  if (!approval) return { people: [], note: draft ? "Not needed" : MISSING };
  const people = approval.said.map((x) => ({ who: x.for ? `${x.by} for ${x.for}` : x.by, on: formatDate(x.on), said: x.text }));
  const note = approval.status === "approved" ? "" : approval.status === "waiting" ? "Made, waiting for approval" : "Made, not approved";
  return { people, note };
}

// ---- the plan ----------------------------------------------------------------------------------------

export const reviewText = (plan) => {
  if (!plan?.review_every) return "";
  const every = plan.review_every === 1 ? unitWord(plan.review_unit, 1) : `${plan.review_every} ${unitWord(plan.review_unit)}`;
  return `reviewed every ${every}`;
};

// The line under the page's title.
export function planMeta(page) {
  if (!page) return "";
  const { plan, covers } = page;
  const inside = [covers.positions && plural(covers.positions, "position"), covers.places && plural(covers.places, "place")]
    .filter(Boolean).join(" and ");
  if (!plan) return `Covers ${inside}`;
  return [plan.name !== page.subject.name && `for ${page.subject.name}`, plan.owner && `owner ${plan.owner}`, reviewText(plan),
    plan.next_review && `next review ${formatDate(plan.next_review)}`, `covers ${inside}`].filter(Boolean).join(" · ")
    .replace(/^./, (c) => c.toUpperCase());
}

export const TASK_SHOWS = [
  { value: "", label: "Every task" },
  { value: "overdue", label: "Overdue" },
  { value: "no-mode", label: "No failure mode" },
  { value: "no-package", label: "In no package" },
];
const SHOWS = {
  overdue: (t) => t.overdue, "no-mode": (t) => !t.modes.length, "no-package": (t) => !t.package && !t.on_event,
};

export function shownTasks(tasks, show = "", query = "") {
  return (tasks || []).filter((t) => (!SHOWS[show] || SHOWS[show](t))
    && matching(query, t.name, t.subject?.name, t.package?.name, t.reference, t.trade, ...t.modes.map((m) => m.text)));
}

// The gaps between the plan and the RCM: failure modes with no task (what was decided for each, when
// something was), tasks that say no failure mode, and tasks in no package.
export function planGaps(page) {
  return {
    modes: (page?.modes_without_task || []).map((m) => ({ ...m, decided: m.outcome ? OUTCOME_LABEL[m.outcome] || m.outcome : "" })),
    noMode: shownTasks(page?.tasks, "no-mode"), noPackage: shownTasks(page?.tasks, "no-package"),
  };
}

// ---- drafts ----------------------------------------------------------------------------------------------

const STATUS = {
  open: { text: "Draft", tone: "warning" }, sent: { text: "Waiting for approval", tone: "accent" },
  issued: { text: "Issued", tone: "success" }, withdrawn: { text: "Withdrawn", tone: "neutral" },
};
export const draftStatus = (d) => STATUS[d?.status] || { text: String(d?.status || ""), tone: "neutral" };

export function draftMeta(d) {
  if (!d) return "";
  const who = d.by_name ? ` by ${d.by_name}` : "";
  return [`Draft ${d.number}`, d.plan && `for ${d.plan.name}`, `started${who} ${formatDate(d.on)}`,
    d.issued_on && `issued${d.issued_by_name ? ` by ${d.issued_by_name}` : ""} ${formatDate(d.issued_on)}`].filter(Boolean).join(" · ");
}

const every = (n, unit) => (Number(n) === 1 ? `every ${unitWord(unit, 1)}` : `every ${formatDecimals(n)} ${unitWord(unit)}`);
// How often an action's arguments say, in words ("" when they don't).
function timing(args) {
  if (args.rule && Object.keys(args.rule).length) return args.rule.kind === "shutdowns" ? "at planned shutdowns" : "on a calendar rule";
  if (args.weekday || args.day) return "on a calendar rule";
  const n = args.interval ?? args.every;
  if (n == null) return "";
  const also = Number(args.also_interval) > 0 ? ` or ${every(args.also_interval, args.also_unit)}, whichever comes first` : "";
  return (args.unit ? every(n, args.unit) : `every ${formatDecimals(n)}`) + also;
}
const ARG_WORDS = {
  trade: "who may do it", instructions: "instructions", checklist: "steps", reference: "reference", source: "where it comes from",
  notes: "notes", season: "season", excluding: "excluded dates", start: "first due date", tolerance: "window", tasks: "which visits",
  counts_from: "what the next one counts from", resources: "what it needs", cost: "cost", visit_cost: "visit cost", outcome: "kind of task", failure_mode_id: "failure mode",
};
const TIMING_ARGS = new Set(["interval", "unit", "also_interval", "also_unit", "rule", "every", "weekday", "nth", "day", "month",
  "anchor", "clear_pattern", "timing", "counts_from", "tolerance_unit", "name"]);

// What the next one counts from, as an action's arguments say it (a package's is its timing): "the next one
// counts from the plan's dates", or "".
const lower = (s) => String(s || "").replace(/^./, (c) => c.toLowerCase());
function countsWords(args) {
  const value = args.counts_from || (args.timing ? countsOfTiming(args.timing) : null);
  return value ? `${lower(COUNTS_HEADING)} ${lower(COUNTS_WORDS[value])}` : "";
}

// What an edit changes, in words: "every 6 weeks; who may do it".
const SHORT = 40; // a longer value (instructions, notes) is named, not shown
function editWords(args, what) {
  const said = [args.name && `renamed “${args.name}”`, timing(args), countsWords(args),
    ...Object.keys(args).filter((k) => k !== what && !TIMING_ARGS.has(k)).map((k) => {
      const words = ARG_WORDS[k] || k.replaceAll("_", " ");
      return typeof args[k] === "string" && args[k] && args[k].length <= SHORT && !k.endsWith("_id") ? `${words}: ${args[k]}` : words;
    })];
  return [...new Set(said.filter(Boolean))].join("; ");
}

// A change made on a screen and held for approval is kept as that screen sent it: the action it's the
// same as, for the words.
const ON_A_SCREEN = {
  "app.update_task": "tasks.update", "app.create_task": "tasks.create", "app.create_item_task": "tasks.create",
  "app.create_location_task": "tasks.create", "app.add_failure_mode_task": "tasks.create", "app.retire_task": "tasks.retire",
  "app.restore_task": "tasks.restore", "app.create_package": "packages.create", "app.update_package": "packages.update",
  "app.add_package_task": "packages.add_task", "app.remove_package_task": "packages.remove_task",
};
// Those whose own name says too little, from a screen or as an action.
const SAID_AS = Object.fromEntries([
  ["Change what goes with a task", "app.settle_task", "tasks.settle"],
  ["Change what finishing a task restarts", "app.set_task_restarts", "tasks.set_restarts"],
  ["Start a schedule again", "app.restart_schedule", "tasks.restart"],
  ["Make a failure report's change", "app.make_plan_change", "failure_reports.make_change"],
  ["Import a sheet", "app.import_sheet", "workspace.import_history"],
  ["Close a work order", "app.close_work_order", "work_orders.close"],
].flatMap(([what, ...actions]) => actions.map((a) => [a, what])));
// One change of a draft, for people: {what (the action), subject (its name), detail}. names: {id: name}
// from the draft; a record the draft itself makes is named by the change that makes it (@ref). An
// edit is told by says, what the preview found it changes. Without that, one a screen made is told by how
// often it's done, as a screen sends its whole form.
export function changeWords(op, names = {}, changes = [], says = "") {
  const { body, _ids, ...given } = op?.args || {};
  const args = { ...given, ...(body && typeof body === "object" ? body : {}) };
  const named = (id) => {
    if (typeof id !== "string") return "";
    if (id[0] !== "@") return names[id] || "";
    return changes.find((c) => c.ref === id.slice(1).split(".")[0])?.args?.name || "";
  };
  const place = named(args.position_id || args.location_id || args.item_id);
  const [area, action] = (ON_A_SCREEN[op?.do] || String(op?.do || "")).split(".");
  const kind = { tasks: "task", packages: "package" }[area];
  if (kind) {
    const subject = named(args[`${kind}_id`]) || args.name || "";
    switch (action) {
      case "create": return { what: `Add a ${kind}`, subject: args.name || "", detail: [place && `on ${place}`, timing(args), countsWords(args)].filter(Boolean).join(", ") };
      case "update": return { what: `Change a ${kind}`, subject, detail: says || (ON_A_SCREEN[op.do] ? timing(args) : editWords(args, `${kind}_id`)) };
      case "retire": return { what: `Take a ${kind} off the plan`, subject, detail: args.reason || "" };
      case "restore": return { what: `Put a ${kind} back`, subject, detail: "" };
      case "add_task": return { what: "Put in a package", subject: named(args.task_id), detail: `into ${subject || "a package"}` };
      case "remove_task": return { what: "Take out of a package", subject: named(args.task_id), detail: `out of ${subject || "its package"}` };
      default:
    }
  }
  const first = Object.entries(args).find(([k, v]) => k.endsWith("_id") && named(v));
  const words = (t) => t.replaceAll("_", " ");
  if (SAID_AS[op?.do]) return { what: SAID_AS[op.do], subject: args.file?.file || (first ? named(first[1]) : ""), detail: "" };
  return { what: (area === "app" ? words(action || "") : `${words(area || "")}: ${words(action || "")}`).replace(/^./, (c) => c.toUpperCase()), subject: args.name || (first ? named(first[1]) : ""),
    detail: "" };
}

// A stored field's value for people to compare.
export function valueText(v) {
  if (v == null || v === "") return "None";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") return formatDecimals(v);
  if (Array.isArray(v)) return v.length ? v.map(valueText).join(", ") : "None";
  if (typeof v === "object") return Object.keys(v).length ? "Set" : "None";
  return formatDate(v) || String(v);
}
const FIELD_WORDS = {
  counts_from: COUNTS_HEADING, timing: COUNTS_HEADING, interval: "How often", unit: "Unit", every: "How often", also_interval: "Or every", also_unit: "Or every (unit)", on: "On",
  rule: "Calendar rule", cadence: "Timing", trade: "Who may do it", checklist: "Steps", instructions: "Instructions", text: "Name",
  limit_accepted: "Later than its own limit, accepted", source: "Where it comes from", outcome: "Kind of task", kind: "Kind of task", steps: "Steps", needs: "What it needs", retired: "Taken off the plan",
  due: "Due", hours: "Hours each time", cost: "Cost each time", tasks: "Tasks", links: "Linked to", window: "Window", package: "Package",
};
export const fieldWords = (f) => FIELD_WORDS[f] || String(f).replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

// What somebody else has changed since the draft's starting point: one row a field, {name, field, then,
// now, draft} in words ("draft": what this draft makes it; "" when the read didn't say).
export function conflictRows(conflicts = []) {
  return conflicts.flatMap((c) => {
    if (c.gone) return [{ id: c.id, name: c.name, field: "", then: "There", now: "Deleted", draft: "" }];
    if (c.new) return [{ id: c.id, name: c.name, field: "", then: "Not in this draft", now: "Changed by it now", draft: "" }];
    if (!c.fields.length) return [{ id: c.id, name: c.name, field: "", then: "", now: "Changed", draft: "" }];
    // How often it's done in words, in one row: a number without its unit says nothing.
    const { often } = c;
    const said = often?.then && often.now && often.then !== often.now;
    const rows = said ? [{ id: c.id, name: c.name, field: "How often", then: often.then, now: often.now, draft: often.draft || "" }] : [];
    return rows.concat(c.fields.filter((f) => !said || !often.fields.includes(f.field)).map((f) => (f.field === "links"
      ? { id: c.id, name: c.name, field: `Linked to ${f.to?.name || "another record"}`, then: valueText(f.then), now: valueText(f.now), draft: "" }
      : { id: c.id, name: c.name, field: fieldWords(f.field), then: valueText(f.then), now: valueText(f.now),
        draft: "draft" in f ? valueText(f.draft) : "" })));
  });
}

// ---- open work orders ---------------------------------------------------------------------------------------

const list = (rows) => rows.map((x) => x.name).join(", ");
// What a change to the plan does to a work order already raised, a line each.
export function jobLines(job) {
  if (job.cancel) return [`Cancelled, as nothing is left on it: ${job.removed.map((r) => `${r.name}${whyGone(r.reason)}`).join(", ")}`];
  return [
    job.added?.length && `Adds ${list(job.added)}`,
    ...(job.removed || []).map((r) => `Takes off ${r.name}${whyGone(r.reason)}`),
    ...(job.changed || []).map((r) => `${r.name}: new ${r.what.join(", ")}`),
    job.renamed && `Renamed “${job.renamed}”`,
  ].filter(Boolean);
}

export const JOB_CHOICES = [{ value: "update", label: "Update it" }, { value: "leave", label: "Leave as is" }];

// Why a line went, after its name: the reason somebody gave as they gave it, else where it went.
function whyGone(reason) {
  const [, given = ""] = /^No longer in the plan(?:: (.*))?$/s.exec(reason || "") || [null, lower(reason)];
  return given ? ` (${given})` : "";
}

// The notes on a work order's own page, newest first: what a change to the plan did to it, or what it
// would have done to one already started.
export function planChangeNotes(wo) {
  return [...(wo?.plan_changes || [])].reverse().map((c) => {
    const lines = [
      c.added?.length && `${c.left ? "Now also in the plan" : "Added"}: ${c.added.join(", ")}`,
      ...(c.removed || []).map((r) => `${c.left ? "No longer in the plan" : "Taken off"}: ${r.name}`
        + whyGone(r.reason)),
      ...(c.changed || []).map((r) => `Changed: ${r.name} (${(r.what || []).join(", ")})`),
    ].filter(Boolean);
    return {
      title: c.left ? "The plan has changed since this was started" : c.cancelled ? "Cancelled by a change to the plan" : "Updated by a change to the plan",
      lines, tone: c.left ? "warning" : "info", draft: c.draft || null, reason: c.reason || "",
      when: [formatDate(c.on), c.by_name && `by ${c.by_name}`].filter(Boolean).join(" "),
      after: c.left ? "This work order was left as it was. Finish it as raised, or change it by hand." : "",
    };
  });
}

// ---- the changes a draft's forms make --------------------------------------------------------------------------

// The How often part of a task's update, as the draft's action takes it: null clears become empty ones.
function timingArgs(how, anchor) {
  const { also_unit: alsoUnit, rule, season, excluding, ...body } = taskBody(how, anchor);
  return {
    ...body, ...(alsoUnit ? { also_unit: alsoUnit } : {}), rule: rule || {},
    ...(season === undefined ? {} : { season: season || {} }), ...(excluding === undefined ? {} : { excluding: excluding || [] }),
  };
}

// [] when nothing was changed. was / now: {name, trade, instructions, how, counts (countsFrom.js)}.
export function taskEditOps(taskId, was, now, anchor = null) {
  const args = {};
  if (now.name.trim() && now.name.trim() !== was.name) args.name = now.name.trim();
  if (now.trade.trim() !== (was.trade || "")) args.trade = now.trade.trim();
  if (now.instructions !== (was.instructions || "")) args.instructions = now.instructions;
  if (JSON.stringify(now.how) !== JSON.stringify(was.how)) Object.assign(args, timingArgs(now.how, anchor));
  if (!args.start && !was.how.firstDue) delete args.start;  // it had no first due date to take off
  if ((now.counts || "") !== (was.counts || "")) args.counts_from = now.counts;
  return Object.keys(args).length ? [{ do: "tasks.update", args: { task_id: taskId, ...args } }] : [];
}

const nextRef = (changes, base) => {
  const used = new Set(changes.map((c) => c.ref).filter(Boolean));
  for (let n = 1; ; n += 1) if (!used.has(`${base}${n}`)) return `${base}${n}`;
};

// A new task, and its place in a package. on: {id, kind}; f: {name, how, source, reference, mode, trade, package,
// counts (countsFrom.js: nothing is sent for the day it was done, the usual)}.
export function taskAddOps(on, f, changes = [], anchor = null) {
  const { also_unit: alsoUnit, also_interval: alsoInterval, rule, season, excluding, ...body } = taskBody(f.how, anchor);
  const args = {
    [on.kind === "location" ? "location_id" : "position_id"]: on.id, name: f.name.trim(), ...body,
    ...(alsoInterval ? { also_interval: alsoInterval, also_unit: alsoUnit } : {}), ...(rule ? { rule } : {}),
    source: f.source || "manual", ...(f.reference?.trim() ? { reference: f.reference.trim() } : {}),
    ...(f.trade?.trim() ? { trade: f.trade.trim() } : {}), ...(f.mode ? { failure_mode_id: f.mode } : {}),
    ...(f.counts === "plan" ? { counts_from: "plan" } : {}),
  };
  if (!args.start) delete args.start;
  if (!f.package) return [{ do: "tasks.create", args }];
  const ref = nextRef(changes, "task");
  return [{ do: "tasks.create", ref, args }, { do: "packages.add_task", args: { package_id: f.package, task_id: `@${ref}` } }];
}

export const taskRetireOps = (taskId, reason = "") =>
  [{ do: "tasks.retire", args: { task_id: taskId, ...(reason.trim() ? { reason: reason.trim() } : {}) } }];

// Move a task to another package ("" takes it out of the one it's in).
export function taskPackageOps(taskId, from, to) {
  if ((from || "") === (to || "")) return [];
  return [
    ...(from ? [{ do: "packages.remove_task", args: { package_id: from, task_id: taskId } }] : []),
    ...(to ? [{ do: "packages.add_task", args: { package_id: to, task_id: taskId } }] : []),
  ];
}

// A package's edit, from the package page's own form (packagePage.js).
export function packageEditOps(pkg, form) {
  const body = editBody(pkg, form);
  if ("visit_cost" in body && body.visit_cost == null) body.visit_cost = -1;
  if (body.timing === (pkg.timing || "fixed")) delete body.timing; // the form sends it with any new interval
  return Object.keys(body).length ? [{ do: "packages.update", args: { package_id: pkg.id, ...body } }] : [];
}

// ---- versions ---------------------------------------------------------------------------------------------------

const shown = (field, v) => (v == null || v === "" ? "None" : field === "cost" ? planMoney(v) : field === "hours" ? planHours(v)
  : field === "kind" ? OUTCOME_LABEL[v] || "Routine work" : valueText(v));

// Two versions side by side, a row a difference: {id, name, on, what, was, now}. sources: the words for
// where a task comes from.
export function compareRows(found, sources = {}, [came, went] = ["Added", "Taken out"]) {
  const row = (r, what, was = "", now = "") => ({ id: r.id, name: r.name, on: r.on || "", what, was, now });
  const said = (f, v) => (f === "source" ? sources[v] || shown(f, v) : shown(f, v));
  const wording = (f, v) => (v === undefined ? null : f === "steps" ? (v.length ? v.join("\n") : "None") : f === "needs"
    ? (Object.keys(v || {}).join(", ").replaceAll("_", " ") || "None") : v || "None");
  return [
    ...found.added.map((r) => row(r, came, "", r.every || "")),
    ...found.removed.map((r) => row(r, went, r.every || "", "")),
    ...found.changed.flatMap((r) => r.fields.map((f) => (f.wording
      ? row(r, fieldWords(f.field), wording(f.field, f.was) ?? "", wording(f.field, f.now) ?? "Changed")
      : row(r, fieldWords(f.field), said(f.field, f.was), said(f.field, f.now))))),
  ];
}
// The versions whose words weren't kept when they were made, said once the words have been asked for and matter.
export function wordsNotKept(cmp) {
  if (!cmp?.no_words?.length || !hasHiddenWording(cmp)) return "";
  const which = cmp.no_words.map((v) => `version ${v}`).join(" and ");
  return `The wording wasn't kept with ${which}, so it can't be shown.`;
}
// Whether some long text changed and its words haven't been read.
export const hasHiddenWording = (cmp) => (cmp?.tasks?.changed || []).some((r) => r.fields.some((f) => f.wording && f.now === undefined));
