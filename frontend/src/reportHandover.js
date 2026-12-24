// A failure report passed between people: who has it, who did what and when, what will show the
// fix worked, and what an attached address is. Pure functions (no React), tested in
// reportHandover.test.js; the server's side is backend/maintenance/ops/report_handover.py.

import { rootCauseLabel, isOpen, statusLabel } from "./failureReports.js";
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

// Who has the report, for its facts: {value, bound}: "You, by 22 Jan 2027" over what they're asked
// and who asked.
export function withFact(given, user, fmt = (d) => d) {
  if (!given?.name) return { value: "Nobody yet", bound: null };
  const who = isMe(given.name, user, given.uid) ? "You" : given.name;
  return {
    value: given.due ? `${who}, by ${fmt(given.due)}` : who,
    bound: `given by ${given.by || "someone"}, ${fmt(given.on)}`,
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

// What will show the fix worked, in one line, or "" when nobody has said.
export function checkPlanText(check, fmt = (d) => d) {
  if (!check) return "";
  const dates = [check.since && `counted from ${fmt(check.since)}`, check.due && `look on ${fmt(check.due)}`].filter(Boolean);
  return [check.text, dates.join(", ")].filter(Boolean).join(" · ");
}

// Who did what on a report and when, in the order it's done: [{step, what, who, on}]. What a
// person signing it off, or an auditor, reads first. A step nobody has done isn't listed.
export function whoDidWhat(report) {
  if (!report) return [];
  const rows = [];
  const add = (step, what, who, on) => rows.push({ step, what: what || "", who: who || "Not recorded", on: on || null });
  const first = (report.history || [])[0];
  if (report.found_by) add("Found by", "", report.found_by, report.occurred_on);
  add("Reported by", "", first?.by || report.found_by, report.filed_on);
  // Whoever first moved it on from Reported, or gave it to somebody, took it up.
  const taken = (report.history || []).find((h, i) => i > 0 && /^(Investigating|Given to|Corrective action|Verifying)/.test(h.change));
  if (taken) add("Taken up by", taken.change, taken.by, taken.at?.slice(0, 10));
  const inv = report.investigation;
  if (inv) add("Cause found by", [rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": "), inv.by, inv.on);
  for (const a of report.actions || []) {
    // What was asked, then what was done: they can differ. Entered on a later day: that day too.
    if (a.status === "done") {
      const on = a.done_on || a.ended?.on;
      add("Done by", [a.what, a.done_note && `Done: ${a.done_note}`].filter(Boolean).join("\n"), a.ended?.by || a.owner, on);
      if (a.ended?.on && on && a.ended.on > on) rows.at(-1).recorded = a.ended.on;
    }
    else if (a.status === "dropped") add("Dropped by", a.what, a.ended?.by, a.ended?.on);
    else add("Still to do", a.what, a.owner || "Nobody named", null);
  }
  for (const c of report.earlier_checks || []) add("Checked by", RESULT_SHORT[c.result], c.by, c.verified_on);
  const v = report.verification;
  if (v) add("Checked by", RESULT_SHORT[v.result], v.by, v.verified_on);
  const end = report.closed || report.rejected || report.no_fault_found;
  if (end && !isOpen(report.status)) add(report.status === "closed" ? "Signed off by" : `${statusLabel(report.status)} by`,
    [end.note, end.without_check && `Closed without a check that worked: ${end.without_check}`].filter(Boolean).join("\n"), end.by, end.on);
  if (isOpen(report.status) && !report.to_look_at) {
    const n = (report.actions || []).filter((a) => a.status === "open").length;
    // What's left before it can be signed: its actions, and a check that says it worked.
    const left = [n > 0 && `${formatCount(n)} ${n === 1 ? "action" : "actions"} still open`, v?.result !== "worked" && "no check that it worked yet"];
    rows.push({ step: "Signed off by", what: left.filter(Boolean).join(", "), who: "Nobody yet", on: null });
  }
  return rows;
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
  if (!closing.longest_days) return `${formatCount(closing.closed)} closed, ${closing.closed === 1 ? "" : "each "}on the day it was reported`;
  if (closing.closed === 1) return `1 closed, ${days(closing.longest_days)} from report to sign-off`;
  return `${formatCount(closing.closed)} closed, ${days(closing.median_days)} from report to sign-off (median; longest ${days(closing.longest_days)})`;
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
  analysis: "Analysis", report: "Report", document: "Document", link: "Link",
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
