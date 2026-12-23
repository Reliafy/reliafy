// Failure reports (the Explorer's Failure reports tab): the closed loop from a
// report of a failure, through investigation and root cause, to corrective
// action, a check that it worked, and closure. The words, the status flow,
// the counts sentence, a row's level under the row picked, and the list's
// filters as the query the server takes.
//
// Pure functions (no React), tested in failureReports.test.js. The server's
// rules (service: what a status may move to) are repeated here only to say
// what the screen offers; the server checks again and its reason is shown.

import { formatDateTime } from "./dates.js";
import { formatCount } from "./format.js";
import { lastedText } from "./maintenanceFields.js";

// The loop in flow order, then the one outside it.
export const STATUSES = ["reported", "investigating", "corrective_action", "verifying", "closed"];
export const OPEN_STATUSES = STATUSES.slice(0, 4);
export const STATUS_LABELS = {
  reported: "Reported",
  investigating: "Investigating",
  corrective_action: "Corrective action",
  verifying: "Verifying",
  closed: "Closed",
  rejected: "Rejected",
  no_fault_found: "No fault found",
};
// The ends outside the loop: a report that doesn't count as a failure.
export const ASIDE_STATUSES = ["rejected", "no_fault_found"];
export const statusLabel = (s) => STATUS_LABELS[s] || s || "";
export const isOpen = (s) => OPEN_STATUSES.includes(s);

// The next stage of the loop (null at the end, or outside it).
export function nextStatus(status) {
  const i = STATUSES.indexOf(status);
  if (i < 0 || i >= STATUSES.length - 1) return null;
  return STATUSES[i + 1];
}

// Whether the screen offers a move from one status to another: among the
// four open ones any direction; closing needs a verification (the Close
// card, not the stepper); rejecting or no fault found from any open one; from
// closed, rejected or no fault found only back into the loop (a reopen).
export function canMoveTo(from, to, { verified = false } = {}) {
  if (from === to || !STATUS_LABELS[to]) return false;
  if (isOpen(from)) {
    if (isOpen(to) || ASIDE_STATUSES.includes(to)) return true;
    return to === "closed" && verified;
  }
  return isOpen(to);
}

// The status chips over the list: Open first (the usual), then each stage, then All.
export const STATUS_CHIPS = [
  { id: "open", label: "Open" },
  ...STATUSES.map((s) => ({ id: s, label: STATUS_LABELS[s] })),
  { id: "no_fault_found", label: "No fault found" },
  { id: "rejected", label: "Rejected" },
  { id: "all", label: "All" },
];

// The consequence of the failure, in the RCM's words (so a report compares
// with its failure mode's decision).
export const CONSEQUENCES = [
  { id: "safety", label: "Safety" },
  { id: "environmental", label: "Environmental" },
  { id: "operational", label: "Operational (output or quality)" },
  { id: "non_operational", label: "Non-operational (cost of repair only)" },
  { id: "hidden", label: "Hidden (no one noticed)" },
  { id: "", label: "Not sure" },
];
export const consequenceLabel = (c) => (CONSEQUENCES.find((x) => x.id === (c || "")) || CONSEQUENCES.at(-1)).label;
// Short, for a pill: the first word or two.
export const consequenceShort = (c) => consequenceLabel(c).replace(/\s*\(.*\)$/, "");

export const ROOT_CAUSES = [
  { id: "design", label: "Design" },
  { id: "material", label: "Material or manufacture" },
  { id: "installation", label: "Installation" },
  { id: "operation", label: "Operation" },
  { id: "maintenance", label: "Maintenance" },
  { id: "wear", label: "Wear" },
  { id: "environment", label: "Environment" },
  { id: "unknown", label: "Unknown" },
  { id: "other", label: "Other" },
];
export const rootCauseLabel = (c) => ROOT_CAUSES.find((x) => x.id === c)?.label || "";

export const RESULTS = [
  { id: "worked", label: "It worked: the failure hasn't come back" },
  { id: "not_worked", label: "It didn't work: the failure came back" },
  { id: "unclear", label: "Too early to say" },
];
export const resultLabel = (r) => ({ worked: "Worked", not_worked: "Didn't work", unclear: "Too early to say" })[r] || "";

export const ACTION_STATUSES = { open: "Open", done: "Done", dropped: "Dropped" };
export const MAX_WHYS = 7;

// What saving the Investigation card sends: only the fields changed from the
// report as it was read (`inv`), each with what was read (`base`). The server
// keeps a field left out, so two people working on different fields both keep
// their words, and it refuses a field someone else has changed since (409)
// rather than put an older copy over it. A category cleared goes as "".
export function investigationBody(inv, form) {
  const whys = (list) => (list || []).map((w) => String(w || "").trim()).filter(Boolean);
  const was = { notes: inv?.notes || "", root_cause_category: inv?.root_cause_category || "",
    root_cause: inv?.root_cause || "", whys: whys(inv?.whys) };
  const now = { notes: (form.notes || "").trim(), root_cause_category: form.category || "",
    root_cause: (form.rootCause || "").trim(), whys: whys(form.whys) };
  const body = { base: {} };
  for (const k of Object.keys(now)) {
    if (JSON.stringify(now[k]) === JSON.stringify(was[k])) continue;
    body[k] = now[k];
    body.base[k] = was[k];
  }
  return body;
}

// The stage the loop is at, for which card to fold open: the status, or
// "closed" / "rejected" (nothing to fold open; the sign-off shows instead).
export const stageOf = (report) => report?.status || "reported";

// "3 open · 7 in all, at this position and 12 inside it". `scope` is the
// server's ({kind, positions: n}; a design's: {kind: "design", items: n}); `counts` its totals ({open, ...} over the
// scope with the filters but status applied). `total` is what the status
// filter left. A location or item: "at this location" / "on this item".
// `notFailures`: how many of them don't count as a failure (no fault found, rejected, only looked at);
// `undecided`: how many of those are still to be looked at, so nobody has said yet.
export function countsSentence(counts, scope, { kind = "pos", notFailures = 0, undecided = 0 } = {}) {
  const c = counts || {};
  const all = ALL_STATUSES.reduce((t, k) => t + (c[k] || 0), 0);
  const n = (x, one, many = `${one}s`) => `${formatCount(x || 0)} ${x === 1 ? one : many}`;
  const decided = notFailures - undecided;
  const apart = [undecided && `${formatCount(undecided)} to look at`, decided && `${formatCount(decided)} not ${decided === 1 ? "a failure" : "failures"}`].filter(Boolean).join(", ");
  const head = `${formatCount(c.open || 0)} open · ${formatCount(all)} in all${apart ? ` (${apart})` : ""}`;
  const positions = Math.max(0, (scope?.positions ?? 1) - (kind === "pos" ? 1 : 0));
  let where;
  // A product's design position: the reports on the items built from the product.
  if (scope?.kind === "design") {
    const items = scope.items || 0;
    return `${head}, ${items ? `on the ${n(items, "item")} built from this product` : "no items built from this product yet"}`;
  }
  if (kind === "loc") where = positions ? `at this location (${n(positions, "position")})` : "at this location";
  else if (kind === "item") where = "on this item";
  else where = positions ? `at this position and the ${n(positions, "position")} inside it` : "at this position";
  return `${head}, ${where}`;
}

// A row's level under the row picked: the names from the scope's root down
// to the report's position, the root left out ("" when the report is at the
// root itself).
export function levelText(level) {
  return (level || []).filter(Boolean).join(" › ");
}

// The item on a report, in one line: "Pump unit 7 · serial MU-7 · part
// P-1234 KSB Etanorm", with "(no longer in the register)" when it's gone.
// A snapshot taken when the report was filed, so it's what was there then.
export function itemText(item) {
  if (!item) return "";
  const bits = [item.name || "(no name)"];
  if (item.serial) bits.push(`serial ${item.serial}`);
  if (item.part) bits.push(`part ${[item.part.part_number, item.part.name].filter(Boolean).join(" ")}`.trim());
  else if (item.item_class?.name) bits.push(item.item_class.name);
  return bits.join(" · ") + (item.exists === false ? " (no longer in the register)" : "");
}

// The repeat check, in a sentence: "No repeat failure at this position since
// 12 Oct 2026", or "2 repeat failures since 12 Oct 2026, 1 of the same
// failure mode". With actions still open it says how many, so a clean record isn't read as the
// whole fix's doing. `fmt` formats a date.
export function repeatSentence(check, fmt = (d) => d, today = null) {
  if (!check) return "";
  // Counted from a day that hasn't come (a pump due back on its line): nothing to say yet.
  if (check.since && today && check.since > today) return `Repeat failures are counted from ${fmt(check.since)}.`;
  const since = check.since ? ` since ${fmt(check.since)}${check.set ? " (the day set for the check)" : ""}` : "";
  const n = check.repeats || 0;
  const open = check.waiting ? ` ${check.waiting} ${check.waiting === 1 ? "action is" : "actions are"} still open.` : "";
  if (!n) return `No repeat failure at this position${since}.${open}`;
  const same = check.same_mode_repeats || 0;
  const head = `${n} repeat ${n === 1 ? "failure" : "failures"} at this position${since}`;
  if (!same) return `${head}, none of the same failure mode.${open}`;
  return `${head}, ${same} of the same failure mode.${open}`;
}

// What was in a position on a day, from its fitments ([{from, to, end_reason, item}]): the item a report of a failure that day is
// about, by the server's own rule (ops/failure_reports.py _item_fitted_on). On a day it was swapped
// for a failure, the one that came out. No day: what's there now.
export function itemOn(fitments, day) {
  const there = (fitments || []).filter((f) => (day ? f.from <= day && (!f.to || f.to >= day) : !f.to))
    .sort((a, b) => a.from.localeCompare(b.from));
  return (there.find((f) => f.to && f.to === day && f.end_reason === "failure") || there.at(-1))?.item || null;
}

// The actions still open, out of how many there are: "2 of 3 actions still open", "1 action still open".
export const stillOpen = (open, all = open) => (all > open ? `${formatCount(open)} of ${formatCount(all)} actions still open`
  : `${formatCount(open)} ${open === 1 ? "action" : "actions"} still open`);

// Why the report can't be closed now, in words (null: it can). The server's
// own reasons come back in `can.reasons`; without a verification there's
// nothing to sign off.
export function closeBlock(report) {
  if (!report) return null;
  if (report.can?.close) return null;
  const given = report.can?.reasons;
  if (Array.isArray(given) && given.length) return given.join(" ");
  if (typeof given === "string" && given) return given;
  if (!isOpen(report.status)) return "Reopen the report first.";
  if (!report.verification) return "Record a verification first: did the corrective action work?";
  if (report.verification.result === "not_worked") {
    return "The verification says it didn't work. Add another corrective action and verify again, or reject the report.";
  }
  return null;
}

// The list's filters as the server's query. `scope` is the row picked:
// {position_id} (and everything inside it), {location_id} or {item_id}.
export const DEFAULT_FILTERS = { status: "open", consequence: "", failure_mode_id: "", since: "", until: "", q: "", sort: "newest" };
export const SORTS = [
  { id: "newest", label: "Newest first" },
  { id: "oldest", label: "Oldest first" },
  { id: "status", label: "By stage" },
  { id: "consequence", label: "Safety first" },
  { id: "position", label: "By position" },
];
export function queryParams(filters, scope, { limit = 50, offset = 0 } = {}) {
  const f = { ...DEFAULT_FILTERS, ...(filters || {}) };
  const out = {};
  if (scope?.position_id) {
    out.position_id = scope.position_id;
    out.below = scope.below === false ? 0 : 1;
  } else if (scope?.location_id) out.location_id = scope.location_id;
  else if (scope?.item_id) out.item_id = scope.item_id;
  if (f.status && f.status !== "all") out.status = f.status;
  if (f.consequence) out.consequence = f.consequence;
  if (f.failure_mode_id) out.failure_mode_id = f.failure_mode_id;
  if (f.part_id) out.part_id = f.part_id;
  if (f.since) out.since = f.since;
  if (f.until) out.until = f.until;
  if (f.q && f.q.trim()) out.q = f.q.trim();
  if (f.sort && f.sort !== "newest") out.sort = f.sort;
  out.limit = limit;
  if (offset) out.offset = offset;
  return out;
}

// A product's design (its Failure reports tab rolls up the items built from it):
// every report, open ones first (in the loop's order), then closed and rejected.
export const DESIGN_FILTERS = { ...DEFAULT_FILTERS, status: "all", sort: "status" };

// Whether anything beyond the usual (open, newest; or a design's `defaults`) is
// filtering the list.
export function filtering(filters, defaults = DEFAULT_FILTERS) {
  const f = { ...defaults, ...(filters || {}) };
  return f.status !== defaults.status || !!f.consequence || !!f.failure_mode_id || !!f.part_id || !!f.since || !!f.until || !!(f.q && f.q.trim());
}

// How many of the list's own controls are in force (the search, the pick-lists, the dates and the order), for the
// button they're folded behind on a phone. The stage chips are never folded.
export function filtersOn(filters, q = "", defaults = DEFAULT_FILTERS) {
  const f = { ...defaults, ...(filters || {}) };
  return [f.consequence, f.failure_mode_id, f.part_id, f.since, f.until, q.trim(), f.sort !== defaults.sort].filter(Boolean).length;
}

// The built items a failure report can be filed on from a product's design
// position: the server's design roll-up items (getDesignRollup), each the position
// implementing it on one item. Retired ones left out; by serial.
// [{id (the item's position), name, serial, label}].
export function builtItemChoices(items) {
  return (items || [])
    .filter((it) => it.position?.id && !it.position.retired)
    .map((it) => ({
      id: it.position.id, name: it.position.name || "(no name)", serial: it.serial || "",
      label: it.serial ? `Serial ${it.serial}` : "(no serial)",
    }))
    .sort((a, b) => a.serial.localeCompare(b.serial, "en", { numeric: true, sensitivity: "base" }));
}

// Where a report filed from a design is, for the form's "At …": "Motor 1 on serial 0007";
// an item's own top already says its serial ("Pump skid · 0007"), so that alone.
export function builtItemPlace(choice) {
  if (!choice) return "";
  if (choice.serial && choice.name.includes(choice.serial)) return choice.name;
  return `${choice.name} on ${choice.serial ? `serial ${choice.serial}` : "an item with no serial"}`;
}

// The scope for a row of the tree: a position (and everything inside it), a
// location, or an item. null for a kind with no reports (a heading).
export function scopeOf(row) {
  if (!row) return null;
  if (row.type === "pos") return { position_id: row.key };
  if (row.type === "loc") return { location_id: row.key };
  if (row.type === "item") return { item_id: row.key };
  return null;
}

// The positions a report can be filed at from a row: a position itself (and
// every position inside it); for a location or an item, the positions in
// scope (the tree's rows inside it, and the position an item is fitted to),
// depth first. [{id, name, depth}].
export function positionsInScope(display, row) {
  if (!display || !row) return [];
  const out = [];
  const seen = new Set();
  const walk = (key, path) => {
    const r = display.rows.get(key);
    if (!r) return;
    const pos = r.type === "pos";
    const name = r.ref.name || "(no name)";
    if (pos && !seen.has(r.key)) {
      seen.add(r.key);
      out.push({ id: r.key, name, depth: path.length, path, ...(r.ref.tag ? { tag: r.ref.tag } : {}) });
    }
    for (const k of r.kids) walk(k, pos ? [...path, name] : path);
  };
  if (row.type === "item" && row.ref.fitted_to?.id) {
    seen.add(row.ref.fitted_to.id);
    out.push({ id: row.ref.fitted_to.id, name: row.ref.fitted_to.name || "(no name)", depth: 0, path: [] });
  }
  walk(row.key, []);
  return out;
}

// Who found it, by default: the signed-in person's name, else their email.
export function defaultFoundBy(user) {
  return user?.displayName || user?.name || user?.email || "";
}

// The sign-off line for a closed or rejected report: "Closed on 12 Oct 2026
// by Sam: note".
export function signOffText(kind, record, fmt = (d) => d) {
  if (!record) return "";
  const who = record.by ? ` by ${record.by}` : "";
  const when = record.on ? ` on ${fmt(record.on)}` : "";
  const note = record.note ? `: ${record.note}` : "";
  return `${kind}${when}${who}${note}`;
}

// Who added a corrective action and who finished it, for its Status cell:
// "added by Ana · done by Ben, 12 Dec 2026". A done action takes the day it was
// done; a dropped one the day it was dropped. "" when nothing is known.
export function actionWhoText(action, fmt = (d) => d) {
  if (!action) return "";
  const parts = [];
  if (action.added?.by) parts.push(`added by ${action.added.by}`);
  if (action.status === "done" || action.status === "dropped") {
    const ended = action.ended || {};
    const on = action.status === "done" ? action.done_on || ended.on : ended.on;
    // Entered on a later day than it was done: both, so nobody reads it as said at the time.
    const late = on && ended.on && ended.on > on ? `, recorded ${fmt(ended.on)}` : "";
    parts.push(`${action.status}${ended.by ? ` by ${ended.by}` : ""}${on ? `, ${fmt(on)}` : ""}${late}`);
  }
  return parts.join(" · ");
}

// The days in the log's own words, before the ":" (what somebody wrote after it stays as they wrote it).
export const changeText = (change, fmt = (d) => d) => String(change || "")
  .replace(/^(?:Given to|Changed what|What will show it worked)[^:]*/, (words) => words.replace(/\d{4}-\d{2}-\d{2}/g, (d) => fmt(d)));

// History, newest first, in the page's words (the log says "unclear" for "Too early to say", and
// "by 2027-01-22" when a report is given to somebody). `fmt`: how the page writes a day. `actions`: the
// report's, so an action recorded late says the day it was done too, not only the day it was typed.
export function historyRows(history, fmt = (d) => d, actions = []) {
  return [...(history || [])].reverse().map((h) => {
    if (h.change === "Verified: unclear") return { ...h, change: "Checked: too early to say" };
    if (/^Action done: /.test(h.change || "")) {
      const said = h.change.slice(13).split("…")[0];
      const day = String(h.at || "").slice(0, 10);
      const a = actions.find((x) => x.status === "done" && x.done_on && x.ended?.on === day && (x.what.startsWith(said) || said.startsWith(x.what)));
      return a && a.done_on !== day ? { ...h, change: `${h.change} · done on ${fmt(a.done_on)}` } : h;
    }
    const change = changeText(h.change, fmt);
    return change === h.change ? h : { ...h, change };
  });
}

// A history line's time, for the page: "1 Nov 2026, 14:05" in the viewer's time zone.
export function fmtWhen(iso) {
  if (!iso) return "";
  return formatDateTime(iso) || iso;
}

// Where a report opens from elsewhere (a work order that's its corrective action): its
// position in the Explorer, on the Failure reports tab, opened on it.
export function reportLink(r) {
  const q = new URLSearchParams({ arrange: "positions", tab: "reports", sel: r.position_id || "", report: r.id });
  return `/asset-register/explorer?${q}`;
}

// What a report does to the life data, in words ("" when the server doesn't say).
// Every status, for totals.
export const ALL_STATUSES = [...STATUSES, ...ASIDE_STATUSES];

// The positions a report filed on a built item can be at: the item's top
// position and every position inside it, top first, depth first, each with
// the way down to it (path, names above it below the top). `rows` is the
// tree's flat list ({id, name, parent_id}) for that item alone.
export function positionsWithin(rows, topId) {
  const kids = new Map();
  for (const r of rows || []) {
    if (!kids.has(r.parent_id)) kids.set(r.parent_id, []);
    kids.get(r.parent_id).push(r);
  }
  const top = (rows || []).find((r) => r.id === topId);
  if (!top) return [];
  const out = [];
  const seen = new Set();
  const walk = (r, path) => {
    if (seen.has(r.id)) return;
    seen.add(r.id);
    out.push({ id: r.id, name: r.name || "(no name)", path });
    const below = [...(kids.get(r.id) || [])].sort((a, b) => (a.name || "").localeCompare(b.name || "", "en", { numeric: true }));
    for (const c of below) walk(c, r.id === topId ? [] : [...path, r.name]);
  };
  walk(top, []);
  return out;
}

export function lifeDataText(life, fmt = (d) => d) {
  if (!life) return "";
  if (!life.counts) return life.why ? `Not in the life data: ${life.why}.` : "";
  const item = life.item?.name ? `${life.item.name}${life.item.serial ? ` (${life.item.serial})` : ""}` : "The item";
  const lasted = lastedText(life.life);
  return `In the life data: ${item} counts as failed on ${fmt(life.on)}${lasted ? `, ${lasted} fitted here` : ""}` +
    (life.replaced ? ". Its replacement ends the same life: not a second failure."
      : ". If it's replaced later for this failure, that ends the same life: not a second failure.");
}

// How long an open report has been open, for its row: "open 203 days" ("" on its first day).
export function openFor(filed, today) {
  const n = daysBetween(filed, today);
  return n > 0 ? `open ${formatCount(n)} ${n === 1 ? "day" : "days"}` : "";
}
// The failures beside the reports counted: the ranking counts both.
export const unreportedText = (n) => (n ? `${formatCount(n)} more ${n === 1 ? "failure" : "failures"} with no report` : "");
const daysBetween = (from, to) => (from && to ? Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86400000) : "");

// The list as a sheet, with the failures nobody reported under it: what a yearly summary is made from.
// `unreported`: GET /failure-reports/unreported's failures.
export function reportsCsv(list, unreported, today) {
  const days = daysBetween;
  const head = ["Report", "What happened", "Position", "Item", "Serial", "Happened", "Reported", "Status", "Counts as a failure", "Failure mode",
    "Consequence", "With", "Open actions", "Signed off", "Days from report to sign-off", "Days open so far"];
  const rows = (list || []).map((r) => [r.label, r.title, (r.level?.length ? levelText(r.level) : r.position?.name) || "", r.item?.name || "", r.item?.serial || "",
    r.occurred_on || "", r.filed_on || "", statusLabel(r.status), r.failure ? "Yes" : r.to_look_at && isOpen(r.status) ? "Not confirmed" : "No", r.failure_mode?.text || "",
    r.consequence ? consequenceLabel(r.consequence) : "", (isOpen(r.status) && r.with?.name) || "", r.open_actions || 0, r.status === "closed" ? r.closed_on || "" : "",
    r.status === "closed" ? days(r.filed_on, r.closed_on) : "", isOpen(r.status) ? days(r.filed_on, today) : ""]);
  const others = (unreported || []).map((x) => ["No report", x.how ? x.how[0].toUpperCase() + x.how.slice(1) : "", [...(x.position?.path || []).map((p) => p.name), x.position?.name].filter(Boolean).join(" › "),
    x.item || "", x.serial || "", x.on || "", "", "", "Yes", x.failure_mode || "", "", "", "", "", "", ""]);
  return [head, ...rows, ...others];
}
