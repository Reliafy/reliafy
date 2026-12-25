// Home (#nav): the rows of its "Needs attention" and "Recent" lists, from
// what the existing endpoints return. Each row is
// { key, kind, tone, name, url, detail, at } — the shape the "What changed"
// list draws (components/WhatChanged.jsx), so the three lists look alike.
import { rcmDetail, shortened } from "./changes.js";
import { dayText } from "./dates.js";
import { formatCount, formatNumber } from "./format.js";
import { datasetPath } from "./navigation.js";
import { limitAttention } from "./packageLimits.js";

import { partsPath, partsShown } from "./redirects.js";
import { statusLabel, stillOpen } from "./failureReports.js";
import { REQUESTS_PATH } from "./maintenanceRequests.js";
import { ORDERS_PATH, PACKAGES_PATH, dueAhead, lateWorkText, orderLateText, ordersPath, workOrderPath } from "./maintenanceOrders.js";
import { lateBy, missedText } from "./visitLate.js";

// A saved diagram in the Recent list, named as the menu names them ("RBDs").
const RBD_KIND = "RBD";

// Most rows each list shows (the counts above them are complete).
export const ATTENTION_ROWS = 6;
export const RECENT_ROWS = 8;
// Below this many items of its own, a workspace is "near-empty": Home shows
// the "Start here" cards first and large, not last and compact.
export const NEAR_EMPTY = 3;
// Below this many, it has only a little work: the Recent list isn't full yet,
// so the compact ways to start go first, under the title, not last.
export const LITTLE_WORK = RECENT_ROWS;

// Where Home puts the ways to start, from how many items of its own the
// workspace has: "large" (near-empty: the "Start here" cards, first), "first"
// (a little work: the compact row, first) or "last" (plenty: the compact row
// after the lists).
export function startersPlace(ownCount) {
  if (ownCount < NEAR_EMPTY) return "large";
  return ownCount < LITTLE_WORK ? "first" : "last";
}

// "20 Oct 2026" for a workspace date ("2026-10-20"), read as a calendar day (dates.js).
export { dayText };

const plural = (n, one, many = `${one}s`) => `${typeof n === "number" ? formatCount(n) : n} ${n === 1 ? one : many}`;

// What a task or work order is on, with what it's inside: "High-lift pump HLP-01 › Pump › Drive-end bearing".
const subjectPlace = (s) => [s?.within, s?.name].filter(Boolean).join(" › ") || null;

// Reliafy Maintenance's work, from its overview: every open work order,
// however it was raised (from a task, a package's visit or by hand), and the
// tasks due in the next 30 days with no work order open yet. Together, oldest
// due first (work orders with no due date last). A task with a work order open
// shows once, as its work order: the rows count what Maintenance.late_counts
// counts, so Home, Orders and Assets agree.
export function maintenanceRows(maintenance) {
  const today = maintenance?.today || null;
  const rows = [];
  for (const w of maintenance?.open_work_orders || []) {
    rows.push({
      key: `order-${w.id}`,
      kind: w.overdue ? "Late" : "Open",
      tone: w.overdue ? "danger" : null,
      name: `#${w.number} ${w.title}`,
      url: workOrderPath(w.id),
      detail: [w.due ? `Due ${dayText(w.due)}` : "No due date", orderLateText(w, today) || null,
        subjectPlace(w.subject), w.by_law && "required by law"].filter(Boolean).join(" · "),
      due: w.due || null,
      at: null,
    });
  }
  for (const t of maintenance?.due || []) {
    if (!t.next_due || t.open_work_order) continue;
    // Its package's visit has passed with no work order raised: how late, and how many it stands for.
    const owed = t.package?.owed_visit?.late ? t.package.owed_visit : null;
    rows.push({
      key: `due-${t.id}`,
      kind: t.overdue ? "Overdue" : "Due soon",
      tone: t.overdue ? "danger" : null,
      name: t.name,
      url: ordersPath("due"),
      // Which one: four like pumps have the same check.
      detail: [subjectPlace(t.subject), `Due ${dayText(t.next_due)}`, owed && `${lateBy(owed)} late`, missedText(owed),
        t.source === "statutory" && "required by law", "no work order yet"].filter(Boolean).join(" · "),
      due: t.next_due,
      at: null,
    });
  }
  const key = (r) => r.due || "9999-12-31";
  return rows.sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
}

// The late work in Home's words, the same as Orders and Assets say it (lateWorkText):
// "27 work orders late · 5 tasks overdue with no work order". "" with none, or no overview.
export const lateSummary = (maintenance) => lateWorkText(maintenance?.late);

// What needs the user: fleet alerts that fired and RCM decisions whose
// evidence now contradicts them (from GET /api/changes), tracked items due
// for replacement (the tracked fleets' health), and — for Maintenance
// operators — the requests nobody has answered (requestRows), critical spares short today (sparesRows), readings past their
// alarm limit (alarmRows), tasks due before their package visits them (limitAttention), every
// open work order and the tasks due with no work order yet (maintenanceRows). For an account with
// the asset tree alone, its open failure reports (reportRows). Worst first: danger, then warning, then the rest; within
// each, in the order given (the maintenance rows oldest due first).
export function attentionRows({ changes = null, tracked = [], maintenance = null, reports = [], requests = null } = {}) {
  const rows = [];
  for (const a of changes?.alerts || []) {
    rows.push({ key: `alert-${a.fleet_id}-${a.at}`, kind: "Fleet alert", tone: "warning", name: a.fleet,
      url: a.url, detail: a.text, at: a.at });
  }
  for (const e of (changes?.rcm_evidence || []).filter((x) => x.status === "contradicted")) {
    rows.push({ key: `rcm-${e.position_id}-${e.mode}-${e.evidence_url}`, kind: "RCM evidence", tone: "danger",
      name: e.position, url: e.url, detail: rcmDetail(e), at: e.at });
  }
  for (const f of (tracked || []).filter((x) => !x.is_sample)) {
    const t = f.tracking || {};
    if (t.replace > 0) {
      rows.push({ key: `track-${f.id}`, kind: "Degradation", tone: "danger", name: f.name,
        url: `/risk/${f.id}`, detail: `${plural(t.replace, "item")} past the replace threshold`, at: null });
    } else if (t.plan > 0) {
      rows.push({ key: `track-${f.id}`, kind: "Degradation", tone: "warning", name: f.name,
        url: `/risk/${f.id}`, detail: `${plural(t.plan, "item")} past the plan threshold`, at: null });
    }
  }
  rows.push(...requestRows(requests), ...sparesRows(maintenance), ...alarmRows(maintenance), ...limitAttention(maintenance), ...maintenanceRows(maintenance),
    ...reportRows(reports));
  const rank = { danger: 0, warning: 1 };
  return rows
    .map((r, i) => ({ r, i }))
    .sort((a, b) => (rank[a.r.tone] ?? 2) - (rank[b.r.tone] ?? 2) || a.i - b.i)
    .map(({ r }) => r);
}

// The problems people have reported that nobody has answered yet ({new, urgent, high}): one row for them all, in
// warning colours when any of them is urgent or high priority.
export function requestRows(requests) {
  if (!requests?.new) return [];
  const pressing = [["urgent", requests.urgent], ["high priority", requests.high]].filter(([, n]) => n);
  return [{
    key: "requests-new",
    kind: "Requests",
    tone: pressing.length ? "warning" : null,
    name: plural(requests.new, "new request"),
    url: REQUESTS_PATH,
    detail: [...pressing.map(([word, n]) => `${formatCount(n)} ${word}`), "not answered yet"].join(" · "),
    at: null,
  }];
}

// Open failure reports (GET /api/home/summary open_reports), in warning colours once one is past its
// date. One that waits on the person reading (`mine`: given to them, or an action of theirs is open)
// says so first, with what they're asked and by when (Home lists it on its own, first); any
// other says who has it and by when, how far it has got and its open actions: the hand-over's date and the
// actions' are each said with their own, in the report's own words ("1 overdue" there too).
export function reportRows(reports) {
  const said = (parts) => parts.filter(Boolean).join(" · ");
  return (reports || []).map((r) => {
    const late = r.overdue > 0;
    const due = r.next_due && `${late ? "was due" : "due"} ${dayText(r.next_due)}`;
    const acts = r.actions > 0 && `${stillOpen(r.actions, r.actions_all)}${r.actions_late ? `, ${formatCount(r.actions_late)} overdue` : ""}`;
    const by = (d) => d && `${d.late ? "was due" : "due"} ${dayText(d.on)}`;
    // Given to them, and actions of theirs in it too: each says its own date.
    const own = r.given && (r.own_actions || []).map((a) => said([`Your action: ${shortened(a.what, 130)}`, by(a.due)]));
    // Theirs to do first, then what they're asked, a line each: run together, one buried the other. The whole
    // text of both is on the report.
    const detail = r.mine
      ? [...(own || []), said([r.asked ? `For you: ${shortened(r.asked, 130)}` : "With you", r.given && r.own_actions ? by(r.given_due) : due]),
        said([r.position, statusLabel(r.status),
          r.given && acts])]
      : [r.position, r.to_look_at ? "Something to look at" : statusLabel(r.status), r.with ? `with ${[r.with, by(r.with_due)].filter(Boolean).join(", ")}` : r.status === "reported" && "with nobody yet",
        acts && r.actions_due && !r.actions_late ? `${acts}, next due ${dayText(r.actions_due)}` : acts,
        // Everything's done: what's left is to look whether it worked.
        !r.actions && r.check?.due && `check ${by({ on: r.check.due, late: late && !r.with_due })}`,
        r.reported_by && `reported by ${r.reported_by}${r.reported_on ? `, ${dayText(r.reported_on)}` : ""}`];
    return {
      key: `report-${r.id}`,
      kind: "Failure report",
      tone: late ? "warning" : null,
      mine: !!r.mine,
      name: r.name,
      url: r.path,
      detail: r.mine ? detail.join("\n") : said(detail),
      at: null,
    };
  });
}

// Whether everything "Needs attention" reads has answered, so "nothing" is
// the answer and not a guess. Each input is `undefined` while it loads:
// `changes` (GET /api/changes; null once it failed), `tracked` (the tracked
// fleets; null once they failed), `access` (whether this viewer has Reliafy
// Maintenance: true or false) and, with access, `maintenance` (the overview;
// null once it failed).
export function attentionReady({ changes, tracked, access, maintenance } = {}) {
  if (changes === undefined || tracked === undefined || access === undefined) return false;
  // access null: the check itself failed (attentionFailed says so), so nothing more is waited for.
  return access === false || access === null || maintenance !== undefined;
}

// Whether any of what "Needs attention" reads failed (null), once all have
// answered: then Home says it couldn't load what needs you, with Try again,
// never "Nothing needs you" nor the new-account welcome (an empty answer that
// would be a guess).
export function attentionFailed({ changes, tracked, access, maintenance, reports, requests } = {}) {
  return changes === null || tracked === null || access === null || reports === null || requests === null
    || (access === true && maintenance === null);
}

// The page that lists every row of a kind, by the row key's prefix.
const ATTENTION_HOMES = [
  ["order-", { to: ORDERS_PATH, label: "Orders" }],
  ["due-", { to: ordersPath("due"), label: "Due soon" }],
  ["requests-", { to: REQUESTS_PATH, label: "Requests" }],
  ["limit-", { to: PACKAGES_PATH, label: "Packages" }],
  ["track-", { to: "/risk", label: "Condition monitoring" }],
  ["alert-", { to: "/changes", label: "What changed" }],
  ["rcm-", { to: "/changes", label: "What changed" }],
];

// The page listing every critical spare short, when Parts and stock is shown (else none:
// Home's rows are the list).
const spareHome = (shown) => (shown ? { to: partsPath(), label: "Parts and stock" } : null);

// Where the rows "Needs attention" has no room for are listed in full: the
// pages ([{ to, label }], each once, in the rows' order) holding the rows
// after the first `shown`. Empty when every row is shown.
export function attentionRest(rows = [], shown = ATTENTION_ROWS, parts = partsShown()) {
  const pages = [];
  for (const r of rows.slice(shown)) {
    const home = r.key.startsWith("spare-") ? spareHome(parts)
      : ATTENTION_HOMES.find(([prefix]) => r.key.startsWith(prefix))?.[1];
    if (home && !pages.some((p) => p.to === home.to)) pages.push(home);
  }
  return pages;
}

const when = (x) => x.updated_at || x.created_at || null;

// The user's own items, most recently opened, saved or edited first (`opened`: the records opened
// on this device, recentOpened.js pagesOpened).
// ``models`` are allModels.js rows; the rest are the API lists as returned.
// The maintenance packages and tasks a user changed (`changed`, from the server)
// or opened (`opened`, remembered on this device), each once at its latest.
export function maintenanceRecent(changed = [], opened = []) {
  const latest = new Map();
  for (const r of [...(changed || []), ...(opened || [])]) {
    if (!r?.id || !r?.kind) continue;
    const key = `${r.kind}-${r.id}`;
    const had = latest.get(key);
    // The newest time; the server's name (it's current) over one remembered.
    if (!had) latest.set(key, r);
    else if (String(r.at || "") > String(had.at || "")) latest.set(key, { ...r, name: had.name, path: had.path });
  }
  return [...latest.values()];
}

const MAINTENANCE_KIND = { package: "Maintenance package", task: "Maintenance task", asset: "Asset",
  failure_report: "Failure report" };

export function recentRows({
  models = [], datasets = [], rbds = [], forecasts = [], analyses = [], tracked = [], predictions = [], maintainability = [], reports = [],
  maintenance = [], opened = [],
} = {}) {
  const own = (xs) => (xs || []).filter((x) => !x.is_sample);
  const rows = [
    ...own(models).map((m) => ({ key: `model-${m.type}-${m.id}`, kind: m.kind || "Model", name: m.name, url: m.to,
      detail: m.detail, at: m.created_at })),
    ...own(datasets).map((d) => ({ key: `ds-${d.id}`, kind: "Dataset", name: d.name, url: datasetPath(d.id),
      detail: d.n_rows != null ? plural(d.n_rows, "row") : null, at: when(d) })),
    ...own(rbds).map((r) => ({ key: `rbd-${r.id}`, kind: RBD_KIND, name: r.name, url: `/systems/b/${r.id}`,
      detail: r.n_blocks != null ? plural(r.n_blocks, "block") : null, at: when(r) })),
    ...own(forecasts).map((f) => ({ key: `fleet-${f.id}`, kind: "Failure forecast", name: f.name,
      url: `/forecasts/${f.id}`, detail: f.n_items != null ? plural(f.n_items, "item") : null, at: when(f) })),
    ...own(analyses).map((a) => ({ key: `sa-${a.id}`, kind: "Strategy analysis", name: a.name,
      url: `/strategy/analyses/${a.id}`, detail: a.headline || null, at: when(a) })),
    ...own(tracked).map((f) => ({ key: `track-${f.id}`, kind: "Tracked fleet", name: f.name,
      url: `/risk/${f.id}`, detail: f.model_name || null, at: when(f) })),
    ...own(predictions).map((p) => ({ key: `pred-${p.id}`, kind: "Reliability prediction", name: p.name,
      url: `/predictions/${p.id}`, detail: null, at: when(p) })),
    ...own(maintainability).map((p) => ({ key: `maint-pred-${p.id}`, kind: "Maintainability prediction", name: p.name,
      url: `/maintainability/${p.id}`, detail: null, at: when(p) })),
    ...own(reports).map((r) => ({ key: `report-${r.id}`, kind: "Report", name: r.title, url: `/reports?open=${r.id}`,
      detail: r.sections ? plural(r.sections.length, "section") : null, at: when(r) })),
    // Packages and tasks for a viewer with Maintenance, assets and failure reports with the tree alone.
    ...(maintenance || []).filter((r) => MAINTENANCE_KIND[r.kind]).map((r) => ({
      key: `mnt-${r.kind}-${r.id}`, kind: MAINTENANCE_KIND[r.kind], name: r.name, url: r.path,
      detail: r.detail || null, at: r.at })),
  ];
  // Opened since it was last saved: at the time it was opened.
  const openedAt = new Map((opened || []).map((r) => [r.path, r.at]));
  const last = (r) => [r.at, openedAt.get(String(r.url).split("?")[0])].filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0] || null;
  return rows.map((r) => ({ ...r, at: last(r), tone: null })).sort((a, b) => String(b.at || "").localeCompare(String(a.at || "")));
}

// ---- Role cards ---------------------------------------------------------------
//
// With roles picked (Settings › What do you do?), Home leads with each role's
// cards (navigation.js ROLES `home`), the primary role's first. Each card is
// rows in the same shape as the lists above, from what Home already loaded.

// The recent rows each "your recent …" card shows, by their key's prefix.
const RECENT_KINDS = {
  "recent-models": ["model-"],
  "recent-data": ["ds-"],
  "recent-systems": ["rbd-"],
  fleets: ["fleet-", "track-"],
};

const ofKinds = (rows, prefixes) => rows.filter((r) => prefixes.some((p) => r.key.startsWith(p)));

// A "your recent …" card's rows.
export function recentFor(card, recent = []) {
  return ofKinds(recent, RECENT_KINDS[card] || []);
}

// The recent work no role card shows already (all of it with no role cards).
export function otherRecent(cards = [], recent = []) {
  const shown = cards.flatMap((c) => RECENT_KINDS[c] || []);
  return recent.filter((r) => !shown.some((p) => r.key.startsWith(p)));
}

// Fleets: forecast alerts and tracked items due for replacement first, then
// the user's forecasts and tracked fleets, most recent first; each fleet once.
export function fleetRows(attention = [], recent = []) {
  const alerts = attention.filter((r) => r.key.startsWith("alert-") || r.key.startsWith("track-"));
  const seen = new Set(alerts.map((r) => r.url));
  return [...alerts, ...recentFor("fleets", recent).filter((r) => !seen.has(r.url))];
}

// Planner: Reliafy Maintenance's open work orders and the tasks due in the next
// 30 days with none yet, worst first (attentionRows' maintenance rows).
export function dueRows(maintenance) {
  return attentionRows({ maintenance }).filter((r) => r.key.startsWith("due-") || r.key.startsWith("order-"));
}

// The late work as two figures, in the shared wording (lateWorkText): work
// orders late (on Orders) and tasks overdue with no work order (on Due soon).
export function lateFigures(maintenance) {
  const late = maintenance?.late || {};
  return [
    { label: "work orders late", n: late.work_orders_late || 0, to: ORDERS_PATH, alert: true },
    { label: "tasks overdue with no work order", n: late.tasks_overdue_without_work_order || 0, to: ordersPath("due"), alert: true },
  ];
}

// What's due within the horizon the overview was read for, as Orders counts it (dueAhead). `to`: the due list.
export function dueFigures(maintenance, within, to) {
  const ahead = dueAhead({
    open: maintenance?.open_work_orders, due: maintenance?.due, today: maintenance?.today, days: maintenance?.horizon_days,
  });
  return [
    { label: `work orders due in ${within}`, n: ahead.orders, to: ORDERS_PATH },
    { label: `tasks due in ${within} with no work order`, n: ahead.tasks, to },
  ];
}

// Technician: open work orders due today or before, oldest first.
export function workTodayRows(maintenance) {
  const today = maintenance?.today;
  if (!today) return [];
  return (maintenance.open_work_orders || [])
    .filter((w) => w.due && w.due <= today)
    .sort((a, b) => (a.due > b.due ? 1 : a.due < b.due ? -1 : 0))
    .map((w) => ({
      key: `wo-${w.id}`,
      kind: w.due < today ? "Overdue" : "Today",
      tone: w.due < today ? "danger" : null,
      name: `#${w.number} ${w.title}`,
      url: `/maintenance/work-orders/${w.id}`,
      detail: [w.subject?.name, w.location?.name].filter(Boolean).join(" · ") || null,
      at: null,
    }));
}

// Where the critical spares short can be seen: one short, its part page; Parts and
// stock switched on, that list; otherwise null (no link: the card lists each one under its
// figures, each row opening its part), never the Assets list partsPath() falls back to.
export function shortSparesPath(maintenance, shown = partsShown()) {
  const short = maintenance?.critical_spares || [];
  if (short.length === 1 && short[0].part?.id) return `/asset-register/parts/${short[0].part.id}`;
  return shown ? partsPath() : null;
}

// Condition readings at or past an alarm limit (the overview's alarms): what reads it,
// the reading and the limit, e.g. "Pump 3 · Bearing vibration" — "7.4 mm/s on 4 Dec 2026 · high alarm 7.1".
export function alarmRows(maintenance) {
  return (maintenance?.alarms || []).map((a) => {
    const unit = a.unit ? ` ${a.unit}` : "";
    return {
      key: `alarm-${a.id}`,
      kind: "Past alarm",
      tone: "danger",
      name: a.on?.name ? `${a.on.name} · ${a.name}` : a.name,
      url: `/asset-register/points/${a.id}`,
      detail: `${formatNumber(a.reading, { sig: 4 })}${unit}${a.read_on ? ` on ${dayText(a.read_on)}` : ""} · `
        + `${a.status === "low" ? "low" : "high"} alarm ${formatNumber(a.limit, { sig: 4 })}${unit}`,
      at: null,
    };
  });
}

// Supportability / logistics: critical spares with fewer usable than kept.
export function sparesRows(maintenance) {
  return (maintenance?.critical_spares || []).map((v) => ({
    key: `spare-${v.id}`,
    kind: v.usable_on_hand > 0 ? "Low" : "None left",
    tone: v.usable_on_hand > 0 ? "warning" : "danger",
    name: `${v.part.part_number} ${v.part.name}`,
    url: v.part.id ? `/asset-register/parts/${v.part.id}` : partsPath(),
    // Said as the part page, search and parts lists say it: "keep 2 · usable 0 · short 2".
    detail: `keep ${v.min_on_hand} · usable ${v.usable_on_hand}${v.usable_on_hand < v.min_on_hand ? ` · short ${v.min_on_hand - v.usable_on_hand}` : ""}${v.position?.name ? ` · ${v.position.name}` : ""}`,
    at: null,
  }));
}

// Manager: how the RCM decisions on the asset tree stand against their
// evidence (the workspace rollup from GET /api/maintenance/rcm) and what's
// waiting on someone. Both need Reliafy Maintenance: without it (a null
// rollup, a null overview) that part is left out. Each figure links to where
// it's dealt with; `alert` ones are drawn in the danger colour when above 0.
export function waitingFigures(rollup = null, maintenance = null) {
  const figures = [];
  if (rollup) {
    const n = (key) => rollup[key] || 0;
    const rcm = "/asset-register/explorer?tab=rcm";
    figures.push(
      { label: "RCM decisions supported", n: n("supported"), to: rcm },
      { label: "contradicted by evidence", n: n("contradicted"), to: rcm, alert: true },
      { label: "without evidence", n: n("unevidenced") + n("inconclusive") + n("partly"), to: rcm },
    );
  }
  if (maintenance && maintenance.work_management === false) {
    // Work management off: no late or open work, and the proposals are on Packages.
    figures.push({ label: "changes to decide", n: (maintenance.proposals || []).length, to: PACKAGES_PATH, alert: true });
  } else if (maintenance) {
    figures.push(
      { label: "changes to decide", n: (maintenance.proposals || []).length, to: ORDERS_PATH, alert: true },
      ...lateFigures(maintenance),
      { label: "open work orders", n: (maintenance.open_work_orders || []).length, to: ORDERS_PATH },
    );
  }
  return figures;
}

// What the spares cards say with none short: nothing marked critical is not an all-clear (`critical_marked`
// counts the parts-list entries marked critical; an answer without it says nothing about how many).
export function sparesNoneShort(maintenance) {
  const marked = maintenance?.critical_marked;
  if (marked === 0) return "No critical spares marked yet, so there's no stock to check. Mark one on a position's Parts list.";
  if (!marked) return "No critical spare is short.";
  return `0 of ${marked} critical spare${marked === 1 ? "" : "s"} short.`;
}

// The figure beside them: how many are short, or that none is marked.
export function sparesFigure(maintenance, to) {
  if (maintenance?.critical_marked === 0) return { label: "critical spares marked", n: 0, to: null };
  return { label: "critical spares short", n: (maintenance?.critical_spares || []).length, to, alert: true };
}

// The "plan" card's figures (work management turned off: the maintenance plan is
// hypothetical, so no due, late or open work): what the records propose changing,
// critical spares short, and the forecasts to look at.
export function planFigures(maintenance) {
  if (!maintenance) return [];
  return [
    { label: "changes proposed", n: (maintenance.proposals || []).length, to: PACKAGES_PATH, alert: true },
    sparesFigure(maintenance, shortSparesPath(maintenance)),
    { label: "planned tasks", n: maintenance.summary?.tasks ?? 0, to: PACKAGES_PATH },
  ];
}
