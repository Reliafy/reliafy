// A job on paper: what its sheet says, from GET /work-orders/sheets (backend/maintenance/job_sheets.py). The
// pages are views/JobSheets.jsx, a sheet components/jobsheet/JobSheet.jsx. Pure functions, tested in
// jobSheet.test.js.
import { partUnit } from "./partUnits.js";
import { limitsText, answerText } from "./checklistAnswers.js";
import { formatDate } from "./dates.js";
import { formatNumber } from "./format.js";
import { needsOf, needsRows, safetyOf, togetherRows } from "./jobNeeds.js";
import { byText, lineBy } from "./jobRecord.js";
import { isOpenOrder, orderLateText, workOrderPath, ORDERS_PATH } from "./maintenanceOrders.js";
import { personName, priorityOf } from "./maintenancePeople.js";
import { itemAtText } from "./maintenanceSubjects.js";
import { groupLines, lineSaid, takenOffText } from "./packageLines.js";
import { coversRows } from "./relatedJobs.js";
import { readingRows } from "./workOrderReadings.js";

export const MAX_SHEETS = 50; // printed at once (backend/maintenance/job_sheets.py)
const day = (iso) => formatDate(iso, { weekday: true });
const count = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

// ---- where they're printed from ------------------------------------------------------------------

export const sheetPath = (id) => `${workOrderPath(id)}/print`;
export const SHEETS_PATH = `${ORDERS_PATH}/print`;

// Several: {ids} (the ones ticked), or {start, end, on, trade, person, priority, late} (a calendar's days).
export function sheetsPath({ ids, ...days }) {
  const q = new URLSearchParams();
  if (ids) q.set("ids", ids.join(","));
  for (const [k, v] of Object.entries(days)) if (v != null && v !== "") q.set(k, v);
  return `${SHEETS_PATH}?${q}`;
}

// What to ask the server for, from the page's address: one job's, or as sheetsPath wrote it.
export function sheetsAsked(id, params) {
  if (id) return { ids: id };
  return Object.fromEntries(["ids", "start", "end", "on", "trade", "person", "priority", "late"]
    .map((k) => [k, params.get(k)]).filter(([, v]) => v));
}

// Whether that says which jobs: the address typed on its own doesn't.
export const picksJobs = (asked) => !!(asked.ids || (asked.start && asked.end));

// What a sheet's code opens: the job's page, by its id alone. It says nothing about the job.
export const jobAddress = (id, origin) => `${origin}${workOrderPath(id)}`;

// Under the code, for a job with photos: they aren't printed, so paper says they're there. "" for none.
export const photosText = (s) => (s.photos ? `${count(s.photos, "photo")}: open the job to see ${s.photos === 1 ? "it" : "them"}` : "");

// ---- a sheet ---------------------------------------------------------------------------------------

export const sheetName = (s) => `#${s.number} ${s.title}`;

// What the job is on, with what that's inside: "Plant › Feed pump (P-101)".
export function assetText(s) {
  if (!s.subject) return "";
  return [...(s.within || []), s.subject.name].join(" › ") + (s.tag ? ` (${s.tag})` : "");
}

const itemText = (item) => (item?.name ? item.name + (item.serial ? `, serial ${item.serial}` : "") : "");

// The facts at the top: [{label, text}], those with something to say. Who it's for and its day are always
// there, so an empty one is seen. `today`: the day it's printed, which how late it is goes by.
export function factsOf(s, today) {
  const kind = s.subject?.kind;
  const late = s.overdue ? orderLateText(s, today) || "late" : ""; // as Orders and its page say it
  return [
    { label: kind === "location" ? "Place" : kind === "item" ? "Item" : "Asset", text: assetText(s) },
    kind !== "location" && s.location && { label: "Where", text: s.location.display || s.location.path || s.location.name },
    kind === "position" && { label: "Fitted now", text: itemText(s.item) },
    kind === "item" && { label: "It's at", text: itemAtText(s.item_at) },
    { label: "For", text: (s.people || []).map(personName).join(", ") || "Nobody yet" },
    { label: "Planned for", text: s.planned_for ? day(s.planned_for) : "" },
    { label: "Due", text: s.due ? day(s.due) + (late && ` (${late})`) : s.planned_for ? "" : "No date" },
    { label: "Closed", text: s.closed && s.status === "closed" ? day(s.closed) + (s.closed_by_name ? `, by ${s.closed_by_name}` : "") : "" },
    { label: "Trade", text: s.trade },
    { label: "Priority", text: s.priority ? priorityOf(s.priority)?.label : "" },
    { label: "Package", text: s.package?.name },
    { label: "Their number", text: s.external_id },
  ].filter((r) => r && r.text);
}

// What must be in place first: {safety: safetyOf's rows and changes, law, waits, warranty}, or null.
export function beforeOf(s) {
  const safety = safetyOf(s) || { rows: [], changed: [] };
  const tasks = s.needs?.tasks || [];
  const law = tasks.filter((t) => t.why?.source === "statutory")
    .map((t) => [tasks.length > 1 ? t.name : "", t.why.reference].filter(Boolean).join(": "));
  const waits = (s.waits_for || []).map((w) => `#${w.number} ${w.title}`);
  const warranty = s.warranty ? `Under warranty until ${formatDate(s.warranty.ends_on)}. Check it before paying for the work.` : "";
  const lawful = tasks.some((t) => t.why?.source === "statutory");
  if (!safety.rows.length && !safety.changed.length && !lawful && !waits.length && !warranty) return null;
  return { ...safety, law: lawful ? law.filter(Boolean) : null, waits, warranty };
}

// A checklist line as it's drawn: {text, kind: tick | pass_fail | number | choice, boxes: [{label, on}], unit,
// limits, answer}. A tick has one box with no label; a number has none, and `answer` once it's been read.
export function lineOnPaper(c) {
  const ask = c.ask || {};
  const given = c.answer?.value;
  const base = { text: c.text, step: !!c.step, note: c.answer?.note || "", by: lineBy(c) };
  if (ask.kind === "pass_fail") {
    return { ...base, kind: ask.kind, boxes: [{ label: "Pass", on: given === "pass" }, { label: "Fail", on: given === "fail" }] };
  }
  if (ask.kind === "choice") return { ...base, kind: ask.kind, boxes: (ask.choices || []).map((x) => ({ label: x, on: given === x })) };
  if (ask.kind === "number") {
    return { ...base, kind: ask.kind, boxes: [], unit: ask.unit || "", limits: limitsText(ask), answer: answerText(c) };
  }
  return { ...base, kind: "tick", boxes: [{ label: "", on: !!c.done }] };
}

// A package's line's own needs that its sheet says beside it: the lot added up says the rest.
const OWN = ["Access equipment", "Method"];

// What to do: [{where, lines: [{name, boxes, said, permits, isolation, instructions, own, steps}]}], a package's
// by where each is; or {instructions, lines} for a job that isn't one, its checklist.
export function workOf(s) {
  const checklist = s.checklist || [];
  if (!s.package) return { instructions: s.instructions || "", lines: checklist.map(lineOnPaper) };
  return {
    instructions: s.instructions || "",
    groups: groupLines(s.lines).map((g) => ({
      key: g.key, where: g.subject?.name || "Elsewhere",
      lines: g.lines.map((line) => {
        const need = needsOf(s, line.task_id);
        return {
          key: line.task_id, name: line.name, instructions: line.instructions || "", said: lineSaid(line) || "",
          by: line.state && line.state !== "todo" ? byText(line.by_name, line.on) : "",
          boxes: [["done", "Done"], ["problem", "Done with a problem"], ["not_done", "Not done"]]
            .map(([state, label]) => ({ label, on: line.state === state })),
          permits: (need?.permits || []).join(", "), isolation: need?.isolation || "",
          own: needsRows(need).filter((r) => OWN.includes(r.label)),
          steps: (line.steps || []).map((i) => lineOnPaper(checklist[i])),
        };
      }),
    })),
    takenOff: (s.taken_off || []).map(takenOffText),
  };
}

// What the work needs, as rows [{label, text}], less the parts (partRows) and what's said before it starts.
// Several tasks' together, unless what each says of access and method differ: those are by task.
export function needOf(s) {
  const tasks = s.needs?.tasks || [];
  if (!tasks.length) return [];
  if (tasks.length === 1) return needsRows(tasks[0]).filter((r) => r.label !== "Parts");
  const own = s.package ? [] : tasks.flatMap((t) => needsRows(t).filter((r) => OWN.includes(r.label))
    .map((r) => ({ label: r.label, text: `${t.name}: ${r.text}` })));
  return [...togetherRows(s.needs).filter((r) => r.label !== "Parts"), ...own];
}

// The parts to fetch: [{number, name, quantity: "2" | "2 m", from: "Main store, Rack 4", used}].
export function partRows(s) {
  return (s.parts || []).map((p) => ({
    number: p.part_number, name: p.name,
    quantity: p.quantity == null ? "" : `${formatNumber(p.quantity, { sig: 6 })}${p.unit && p.unit !== "each" ? ` ${partUnit(p.quantity, p.unit)}` : ""}`,
    from: [p.store, p.shelf].filter(Boolean).join(", "), used: !!p.used,
  }));
}

// The readings and settings the job asks for: [{name, unit, last, limits}] (one its checklist asks for is there).
export function readingsOf(s) {
  return readingRows(s).filter((r) => r.group === "asked").map((r) => ({
    id: r.id, name: r.name, unit: r.unit, last: r.last == null ? "" : `${formatNumber(r.last, { sig: 6 })}`,
    limits: limitsText({ lowest: r.range[0], highest: r.range[1], unit: r.unit }), recorded: r.recorded,
  }));
}

const RELATED = {
  waits_for: "Waits for", waited_for_by: "Waiting for this one", repair_from: "Repair from", repair: "Repair",
  same_cause: "Same cause as", copy_of: "Copied from", done_with: "At the same stop",
};
// The other jobs it has to do with, less those it waits for that aren't done: they're said before it starts.
export const relatedOnPaper = (s) => (s.related || [])
  .filter((r) => !(s.waits_for || []).some((w) => w.id === r.id && r.how === "waits_for"))
  .map((r) => `${RELATED[r.how]} #${r.number} ${r.title}`).concat(coversRows(s).map((c) => c.text));

export const isRecord = (s) => !isOpenOrder(s); // closed or cancelled: printed as a record, with nothing to fill in

// ---- several: the page in front ------------------------------------------------------------------------

// The jobs by day, in the order they're printed: [{key, title, sheets}]. Those whose day has gone come first, and
// the ones with no date last.
export function byDay(sheets) {
  const groups = [];
  for (const s of sheets) {
    const key = s.passed ? "late" : s.day || "none";
    if (groups.at(-1)?.key !== key) {
      groups.push({ key, title: key === "late" ? "Late" : key === "none" ? "No date" : day(s.day), sheets: [] });
    }
    groups.at(-1).sheets.push(s);
  }
  return groups;
}

// The front page's title: "Work for Mon 9 to Sun 15 Nov 2026", "Work for Thu 12 Nov 2026", or "12 jobs".
export function pileTitle(read) {
  if (!read.from) return count(read.sheets.length, "job");
  if (read.from === read.to) return `Work for ${day(read.from)}`;
  return `Work for ${day(read.from)} to ${day(read.to)}`;
}

// What the pile leaves out, in words ("" when nothing): jobs past the most one printing has, and visits nobody
// has raised a job for.
export function leftOutText(read) {
  return [
    read.more > 0 && `${count(read.more, "more job")} on these days ${read.more === 1 ? "isn't" : "aren't"} here: ${MAX_SHEETS} print at once. Print fewer days, or narrow them on the calendar.`,
    read.visits > 0 && `${count(read.visits, "visit")} on these days ${read.visits === 1 ? "has" : "have"} no job yet, so ${read.visits === 1 ? "it has" : "they have"} no sheet.`,
  ].filter(Boolean).join(" ");
}
