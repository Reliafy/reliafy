// A failure report passed between people: who has it, who did what and when, what will show the
// fix worked, and what an attached address is. Pure functions (no React), tested in
// reportHandover.test.js; the server's side is backend/maintenance/ops/report_handover.py.

import { STATUSES, isOpen, itemText, resultLabel, rootCauseLabel, statusLabel, stillOpen } from "./failureReports.js";
import { dayOf } from "./dates.js";
import { formatCount } from "./format.js";

const tidy = (s) => String(s || "").trim().replace(/\s+/g, " ");
const same = (a, b) => !!tidy(a) && tidy(a).toLowerCase() === tidy(b).toLowerCase();

// Whether a name on a report is the person signed in: their uid when they were picked from the
// team, else their name or email as typed (the server's same_person).
export function isMe(name, user, uid = null) {
  if (!user) return false;
  if (uid && user.uid) return uid === user.uid;
  return same(name, user.displayName || user.name) || same(name, user.email);
}

// "you" for the person signed in, else the name.
export const youOr = (name, user, uid = null) => (isMe(name, user, uid) ? "you" : tidy(name));

// Who has the report, for its facts: {value, bound}: "You, by 22 Jan 2027" ("was due" once it's past `today`) over
// who gave it to them; once they've done their part (`answered`), what they did and when in place of the day.
const PART_DONE = { investigated: "recorded the investigation", checked: "checked the fix" };
export function withFact(given, user, fmt = (d) => d, today = "") {
  if (!given?.name) return { value: "Nobody yet", bound: null };
  const who = isMe(given.name, user, given.uid) ? "You" : given.name;
  const from = `given by ${given.by || "someone"}, ${fmt(given.on)}`;
  const did = given.answered;
  if (did) return { value: who, bound: `${from} · ${PART_DONE[did.what] || "done"} ${fmt(dayOf(did.at))}` };
  return {
    value: given.due ? `${who}, ${today && given.due < today ? "was due" : "by"} ${fmt(given.due)}` : who,
    bound: from,
  };
}

// The way down to a position, the names above it first ("Pump set P-302 › Mechanical seal").
export function positionPath(position) {
  if (!position) return "";
  const above = (position.path || []).filter((x) => x.id !== position.id).map((x) => x.name);
  return [...above, position.name].filter(Boolean).join(" › ");
}

// Its last two names, to tell one "Mechanical seal" from another where there's little room.
export function shortPath(position) {
  return positionPath(position).split(" › ").slice(-2).join(" › ");
}

// Where one of the tree's positions ({id, name, tag, parent_id}) sits, the nearest with its tag:
// "Raw materials › Mixer 2 (MX-2)". "" at the top. A picked "Gearbox" doesn't say which mixer it's in.
export function sitsIn(rows, id) {
  const by = new Map((rows || []).map((p) => [p.id, p]));
  const above = [];
  for (let p = by.get(by.get(id)?.parent_id); p && !above.includes(p); p = by.get(p.parent_id)) above.unshift(p);
  return above.map((p, i) => (i === above.length - 1 && p.tag && p.tag !== p.name ? `${p.name} (${p.tag})` : p.name)).join(" › ");
}

// The open reports that may be about the same failure as one being written at `position`: those on it,
// on what it's in (the pump its seal is on; the whole asset only when it's straight in that) and on what's
// inside it.
export function openNear(reports, position, inside = []) {
  if (!position) return [];
  const above = (position.path || []).map((x) => x.id);
  const below = inside.some((p) => p.id === position.id && !p.path?.length) ? inside.map((p) => p.id) : [];
  const near = new Set([position.id, ...above.slice(1), ...above.slice(-1), ...below]);
  return (reports || []).filter((r) => near.has(r.position?.id));
}

// What will show the fix worked, in one line, or "" when nobody has said.
export function checkPlanText(check, fmt = (d) => d) {
  if (!check) return "";
  const dates = [check.since && `counted from ${fmt(check.since)}`, check.due && `look on ${fmt(check.due)}`].filter(Boolean);
  return [check.text, dates.join(", ")].filter(Boolean).join(" · ");
}

// Who did what on a report and when, in the order it's done: [{step, what, who, on}]. What a
// person signing it off, or an auditor, reads first. A step nobody has done isn't listed.
export function whoDidWhat(report, today = "") {
  if (!report) return [];
  const rows = [];
  // `at`: the moment, for what's done in the app itself (filed, taken up, passed on, signed off). A day somebody
  // typed (when a job was done) has none. A report brought in from elsewhere came with days alone.
  const add = (step, what, who, on, at = null) => rows.push({
    step, what: what || "", who: who || "Not recorded", on: on || null, ...(at && !/T00:00:00(\.0+)?(Z|\+00:00)$/.test(at) ? { at } : {}) });
  const first = (report.history || [])[0];
  if (report.found_by) add("Found by", "", report.found_by, report.occurred_on);
  add("Reported by", "", first?.by || report.found_by, report.filed_on, first?.at);
  // Whoever first moved it on from Reported, and each time it was passed on: looking at a report and handing it to
  // the right person is a step of its own, and isn't taking it up. Given again to whoever has it (the question put
  // another way) isn't passing it on. What was asked is with the notes.
  const later = (report.history || []).slice(1);
  const taken = later.find((h) => /^(Investigating|Corrective action|Verifying)/.test(h.change));
  const given = later.filter((h) => GIVEN.test(h.change));
  const passed = given.filter((h, i) => !i || GIVEN.exec(given[i - 1].change)[1] !== GIVEN.exec(h.change)[1]);
  // Reviewed: the first person other than who filed it to move it on from Reported, or to pass it on having been
  // given it. Somebody who only names an owner hasn't said they looked.
  const acted = later.filter((x) => x === taken || passed.includes(x));
  const had = (h) => given.some((g) => g !== h && later.indexOf(g) < later.indexOf(h) && same(GIVEN.exec(g.change)[1], h.by));
  const reviewed = acted.find((h) => h.by && !same(h.by, first?.by) && (h === taken || had(h)));
  for (const h of acted) {
    const [step, what] = h === taken ? ["Taken up by", h.change] : ["Passed on by", `To ${GIVEN.exec(h.change)[1]}`];
    add(h === reviewed ? `Reviewed and ${step[0].toLowerCase()}${step.slice(1)}` : step, what, h.by, dayOf(h.at), h.at);
  }
  // The new part, which is recorded on the position and not in the report's own list of changes.
  const since = report.fitted_since;
  if (since) add("Replaced by", itemText({ ...since.item, exists: true }), since.recorded_by, since.from);
  const inv = report.investigation;
  if (inv) add("Cause found by", [rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": "), inv.by, inv.on);
  for (const a of report.actions || []) {
    // What was asked, then what was done: they can differ. Entered on a later day: that day too.
    if (a.status === "done") {
      const on = a.done_on || a.ended?.on;
      add("Done by", [a.what, a.done_note && `Done: ${a.done_note}`].filter(Boolean).join("\n"), a.ended?.by || a.owner, on);
      if (a.ended?.on && on && a.ended.on > on) rows.at(-1).recorded = a.ended.on;
    }
    else if (a.status === "dropped") add("Dropped by", [a.what, a.done_note && `Dropped: ${a.done_note}`].filter(Boolean).join("\n"), a.ended?.by, a.ended?.on);
    else {
      add("Still to do", a.what, a.owner || "Nobody named", null);
      if (a.due) Object.assign(rows.at(-1), { due: a.due, late: !!today && a.due < today });
    }
  }
  // The check's own words too: "It worked" alone doesn't say on what, or how it was looked at.
  const checked = (c) => add("Checked by", [RESULT_SHORT[c.result], c.notes].filter(Boolean).join("\n"), c.by, c.verified_on);
  (report.earlier_checks || []).forEach(checked);
  if (report.verification) checked(report.verification);
  const end = report.closed || report.rejected || report.no_fault_found;
  // In the order of the days: on one day a person's own work comes before they pass it on, a step with no day
  // stays after the one before it, and what's still to do is last.
  let day = "", chain = 0;
  const order = rows.map((r, i) => {
    day = r.on || day;
    // Passing it on and taking it up keep the order they were recorded in.
    if (/(passed on|taken up) by$/i.test(r.step)) {
      const own = /taken up by$/i.test(r.step) ? i : rows.reduce((last, x, k) => (x.who === r.who && x.on === r.on && x.step !== r.step ? k + 0.5 : last), i);
      chain = Math.max(own, chain + 0.001);
      return { r, day, at: chain };
    }
    return { r, day: r.step === "Still to do" ? "9999" : day, at: i };
  });
  rows.splice(0, rows.length, ...order.sort((a, b) => a.day.localeCompare(b.day) || a.at - b.at).map((x) => x.r));
  if (end && !isOpen(report.status)) add(report.status === "closed" ? "Signed off by" : `${statusLabel(report.status)} by`,
    [end.note, end.without_check && `Closed without a check that worked: ${end.without_check}`].filter(Boolean).join("\n"), end.by, end.on,
    [...later].reverse().find((h) => /^(Closed|Rejected|No fault found)/.test(h.change))?.at);
  if (isOpen(report.status) && !report.to_look_at) {
    const n = (report.actions || []).filter((a) => a.status === "open").length;
    // What's left before it can be signed: its actions, and a check that says it worked.
    const left = [n > 0 && `${formatCount(n)} ${n === 1 ? "action" : "actions"} still open`, report.verification?.result !== "worked" && "no check that it worked yet"];
    rows.push({ step: "Signed off by", what: left.filter(Boolean).join(", "), who: "Nobody yet", on: null });
  }
  return rows;
}

// The day the last action was done, when the check was set to count from another day; else null.
export function otherDay(report) {
  const done = (report?.actions || []).filter((a) => a.status === "done").map((a) => a.done_on).filter(Boolean).sort().at(-1);
  const check = report?.repeat_check;
  return done && check?.set && check.since && done !== check.since ? done : null;
}

// Where a report stands, one step of the loop at a time: what's been recorded at each, by whom and
// when, before any of it is opened. [{key, label, value, bound, late, now, done}]; `key` is the card it opens
// (null: nothing to open). `late`: an open action or the check is past its day. `now`: the stage it's at.
export function standing(report, today, fmt = (d) => d) {
  if (!report) return [];
  const by = (who, on) => [who, on && fmt(on)].filter(Boolean).join(", ") || null;
  const at = STATUSES.indexOf(report.status);
  const step = (i, key, label, value, bound, more = {}) => (
    { key, label, value, bound: bound || null, late: false, now: at === i, done: workRecorded(report, STATUSES[i]) && (at < 0 || at > i), ...more });
  const inv = report.investigation;
  // Every action there was: one dropped is said, not left out of the count.
  const actions = report.actions || [];
  const dropped = actions.filter((a) => a.status === "dropped").length;
  const open = actions.filter((a) => a.status === "open");
  const late = open.filter((a) => a.due && today && a.due < today).length;
  const next = open.map((a) => a.due).filter(Boolean).sort()[0];
  const v = report.verification;
  const check = report.repeat_check;
  const days = sinceDays(check, today);
  const plan = report.check?.due;
  const repeated = (n) => `${formatCount(n)} repeat ${n === 1 ? "failure" : "failures"}`;
  const repeats = days && !v ? `${repeated(check.repeats || 0)} in ${days}` : null;
  // Said beside the count, as Verification says it: the day it counts from, who chose that day, and what isn't in
  // yet. "0 repeat failures in 178 days" on its own reads as the check done.
  const from = repeats ? `since ${fmt(check.since)}${check.set ? ", the day set for the check" : ""}` : null;
  // The fix was in on another day than the one the check counts from: both, for whoever looks.
  const lastIn = repeats && otherDay(report);
  const waiting = repeats && open.length ? stillOpen(open.length, actions.length) : null;
  // Checked, and it failed the same way since: said beside the result, whoever recorded it.
  const since = v && check?.repeats ? `${repeated(check.repeats)} since, the last on ${fmt(check.latest)}` : null;
  const end = report.closed || report.rejected || report.no_fault_found;
  const ended = !isOpen(report.status) && end;
  return [
    step(0, null, "Reported", fmt(report.filed_on), (report.history || [])[0]?.by || report.found_by, { done: true }),
    step(1, "investigation", "Investigation", inv ? rootCauseLabel(inv.root_cause_category) || "Recorded" : "Not recorded", inv && by(inv.by, inv.on)),
    step(2, "actions", "Corrective actions", !actions.length ? "None"
      : dropped ? [`${formatCount(actions.length - open.length - dropped)} done`, `${formatCount(dropped)} dropped`, open.length && `${formatCount(open.length)} open`].filter(Boolean).join(", ")
        : `${formatCount(actions.length - open.length)} of ${formatCount(actions.length)} done`,
      late ? `${formatCount(late)} overdue` : next ? `next by ${fmt(next)}` : null, { late: late > 0 }),
    step(3, "verification", "Verification", v ? resultLabel(v.result) : "Not checked",
      v ? [by(v.by, v.verified_on), since].filter(Boolean).join(" · ") : [[repeats, from].filter(Boolean).join(" "), lastIn && `last action done ${fmt(lastIn)}`, waiting, plan && `check on ${fmt(plan)}`].filter(Boolean).join(" · "), { late: !v && !ended && !!plan && !!today && plan < today }),
    step(4, ended ? null : "close", ended && report.status !== "closed" ? statusLabel(report.status) : "Sign-off", ended ? end.by || "Not recorded" : "Not signed off",
      ended ? end.on && fmt(end.on) : null, { now: !!ended, done: !!ended }),
  ];
}

const RESULT_SHORT = { worked: "It worked", not_worked: "It didn't work", unclear: "Too early to say" };

// The parts of the job the person signing off did themselves: "found it, did 1 action". "" when none:
// whether that's allowed is the site's rule, so it's said, not refused.
export function ownPart(report, user) {
  if (!report || !user) return "";
  const parts = [];
  if (isMe(report.found_by, user) || isMe((report.history || [])[0]?.by, user)) parts.push("reported it");
  if (isMe(report.investigation?.by, user)) parts.push("recorded the cause");
  const done = (report.actions || []).filter((a) => a.status === "done" && (isMe(a.owner, user) || isMe(a.ended?.by, user))).length;
  if (done) parts.push(`did ${formatCount(done)} ${done === 1 ? "action" : "actions"}`);
  if (isMe(report.verification?.by, user)) parts.push("checked the fix");
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0] || "";
}

// How long the closed reports took, for the list's counts line: "2 closed, 41 days from report to
// sign-off (median; longest 205)". "" with none closed.
export function closingText(closing) {
  if (!closing?.closed) return "";
  const days = (n) => `${formatCount(n)} ${n === 1 ? "day" : "days"}`;
  // Failures: one looked at and found to be nothing is counted under Closed, not here.
  if (!closing.longest_days) return `${formatCount(closing.closed)} ${closing.closed === 1 ? "failure closed, " : "failures closed, each "}on the day it was reported`;
  if (closing.closed === 1) return `1 failure closed, ${days(closing.longest_days)} from report to sign-off`;
  return `${formatCount(closing.closed)} failures closed. From report to sign-off: median ${days(closing.median_days)}, longest ${days(closing.longest_days)}`;
}

// What's typed in "Attach an analysis": an address, as the server keeps it (a page of this site as
// its path), or words to look for.
export function attachAsk(text, origin = "") {
  const t = String(text || "").trim();
  if (!t) return { url: null, q: "" };
  if (origin && t.toLowerCase().startsWith(`${origin.toLowerCase()}/`)) return { url: t.slice(origin.length), q: "" };
  if (/^(https?:\/\/|\/(?!\/))\S+$/i.test(t)) return { url: t, q: "" };
  return { url: null, q: t };
}

export const LINK_LABELS = {
  model: "Model", comparison: "Comparison", dataset: "Data", diagram: "Diagram", forecast: "Forecast",
  analysis: "Analysis", test_plan: "Test plan", report: "Report", document: "Document", link: "Link",
};

// The kinds a search for an analysis looks through (global_search.py KINDS).
export const ATTACH_KINDS = ["dataset", "model", "rbd", "fault_tree", "analysis"];

// Whether an address leaves the app (opens in a new tab).
export const leavesApp = (url) => /^https?:\/\//i.test(url || "");

// How long since the repeat check started: "180 days" ("" when it can't be said).
export function sinceDays(check, today) {
  const n = check?.since && today ? Math.round((Date.parse(`${today}T00:00:00Z`) - Date.parse(`${check.since}T00:00:00Z`)) / 86400000) : 0;
  return n > 0 ? `${formatCount(n)} ${n === 1 ? "day" : "days"}` : "";
}

// The notes and what each person was asked, one list in the order they were written: a question is replaced on
// the report when it's handed on, and whoever asked still wants it seen. [{id, by, at, text, to}] (`to`: who was asked).
const ASKED = /^(?:Given to (.+?)|Changed what (.+?) is asked)(?:, by \d{4}-\d{2}-\d{2})?: ([\s\S]+)$/;
export function conversation(report) {
  const notes = (report?.notes || []).map((n) => ({ id: n.id, by: n.by, at: n.at, text: n.text, to: null }));
  const asked = (report?.history || []).map((h, i) => {
    const m = ASKED.exec(h.change || "");
    return m && { id: `asked-${i}`, by: h.by, at: h.at, text: m[3], to: m[1] || m[2] };
  }).filter(Boolean);
  // A question put another way takes the place of the one it replaced.
  const said = asked.filter((a, i) => !(asked[i + 1] && asked[i + 1].to === a.to && asked[i + 1].by === a.by && sameHour(a.at, asked[i + 1].at)));
  return [...notes, ...said].sort((a, b) => String(a.at || "").localeCompare(String(b.at || "")));
}
const GIVEN = /^Given to (.+?)(?:, by \d{4}-\d{2}-\d{2})?(?:: [\s\S]+)?$/;
const sameHour = (a, b) => Math.abs(Date.parse(b) - Date.parse(a)) < 3600000;

// The report as a change answers it. Only a full read looks up who recorded the replacement, so that name is
// kept from the last read: it went from the page after a note was saved, and came back on reload.
export function keepRecorder(was, view) {
  const before = was?.fitted_since;
  const now = view?.fitted_since;
  return before?.recorded_by && now && !now.recorded_by && now.fitment_id === before.fitment_id
    ? { ...view, fitted_since: { ...now, recorded_by: before.recorded_by } } : view;
}

// Whether anything was recorded at a stage of the loop, for its step on the report.
export function workRecorded(report, stage) {
  if (stage === "investigating") {
    const inv = report.investigation;
    return !!(inv && (inv.notes || inv.root_cause || (inv.whys || []).length)) || (report.links || []).length > 0;
  }
  if (stage === "corrective_action") return (report.actions || []).length > 0;
  if (stage === "verifying") return !!report.verification;
  return true;
}

// What "Give to…" opens with: a hand-over you're correcting is filled in as it stands. One that's
// with you is empty, since what you ask next is a question of your own.
export function giveStart(given, user) {
  if (!given?.name || isMe(given.name, user, given.uid)) return { to: { name: "", uid: null }, note: "", due: "" };
  return { to: { name: given.name, uid: given.uid || null }, note: given.note || "", due: given.due || "" };
}
