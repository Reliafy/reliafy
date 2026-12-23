// Reliafy Maintenance: what a task or work order is on. A position (the job: it
// stays with the slot), an item (it follows the serial number, into a store and to
// another position) or a location (a round, an area inspection).

export const SUBJECT_KINDS = ["position", "item", "location"];
const PATHS = { position: "positions", item: "items", location: "locations" };

// Units a task can count: a location's go by the calendar only.
export const CALENDAR_UNITS = ["days", "weeks", "months", "years"];
export const ALL_UNITS = [...CALENDAR_UNITS, "hours", "cycles", "km", "starts"];
export function taskUnits(kind) {
  return kind === "location" ? CALENDAR_UNITS : ALL_UNITS;
}

// The page a subject is on: /asset-register/items/<id>.
export function subjectPath(subject) {
  if (!subject?.id || !PATHS[subject.kind]) return null;
  return `/asset-register/${PATHS[subject.kind]}/${subject.id}`;
}

// The API path for a subject's tasks or points: /api/maintenance/items/<id>/tasks.
export function subjectApiPath(subject, what) {
  return `/api/maintenance/${PATHS[subject.kind] || "positions"}/${subject.id}/${what}`;
}

// A word for what isn't a position, shown beside its name ("item", "location").
export function subjectBadge(subject) {
  return subject && subject.kind !== "position" ? subject.kind : "";
}

// Where an item's work is now, in words: "fitted to Truck B", "in Store", "last at Area 1".
export function itemAtText(at) {
  if (!at) return "";
  if (at.how === "fitted" && at.position) {
    return `fitted to ${at.position.name}${at.location ? ` (${at.location.display || at.location.name})` : ""}`;
  }
  const where = at.location ? at.location.display || at.location.name : "";
  if (at.how === "placed") return where ? `in ${where}` : "placed";
  if (at.how === "last_at") return where ? `last at ${where}` : "not placed";
  return where;
}

// An item's task's setting for a spell in a store, in words (only for a calendar
// limit: use doesn't accrue in a store anyway).
export function whileStoredText(task) {
  if (task?.subject?.kind !== "item") return "";
  if (![task.unit, task.also_interval ? task.also_unit : null].some((u) => CALENDAR_UNITS.includes(u))) return "";
  return task.while_stored === "pause" ? "pauses while in store" : "keeps running in store";
}

// The kinds of work a work order can record: a replacement only at a position.
export function actionKinds(kinds, wo) {
  return wo?.can_replace === false ? kinds.filter((k) => k.id !== "replace") : kinds;
}

// Task kinds whose work is a check: it finds a problem, it doesn't replace anything.
const CHECK_OUTCOMES = ["on_condition", "failure_finding"];

// What a work order's close form starts at, from what the work is for. A round or an
// inspection: "inspect". A check (an on-condition or failure-finding task, or a task
// that asks for a reading): "checked" (sent as an inspection that found it OK). A
// fixed-interval task: a replacement where one can be recorded. Otherwise as before:
// a replacement at a position, a repair elsewhere. Only the form's starting point:
// the user picks what was really done. A corrective work order (a breakdown) starts
// at nothing: what was done after a breakdown varies too much to guess, and a
// guessed "Replaced it" closed in a hurry records a failure and a new item that
// never happened (the persona review, Nov 2026). The form waits for a choice.
export function defaultCloseKind(wo) {
  const atPosition = wo?.can_replace !== false;
  if (wo?.type === "corrective") return "";
  if (wo?.type === "inspection" || wo?.subject?.kind === "location") return "inspect";
  const tasks = wo?.tasks?.length ? wo.tasks : wo?.task ? [wo.task] : [];
  const read = new Set((wo?.reading_points || [])
    .filter((p) => p.task_id && (p.why || []).some((w) => w === "tool" || w === "trigger")).map((p) => p.task_id));
  const isCheck = (t) => CHECK_OUTCOMES.includes(t.outcome) || (!t.outcome && read.has(t.id));
  if (tasks.length && tasks.every(isCheck)) return "checked";
  return atPosition ? "replace" : "repair";
}

// A close form's action as the API takes it: "checked" is an inspection that found it OK.
export function closeActionKind(kind) {
  return kind === "checked" ? { kind: "inspect", finding: "ok" } : { kind };
}

// Whether a replacement on this work order starts as a failure. On a corrective work
// order (a breakdown) it starts unanswered (null): the person says whether the old
// item failed, so neither a failure nor a planned removal is recorded by default.
// Preventive and other work starts as a planned replacement.
export function defaultFailed(wo) {
  return wo?.type === "corrective" ? null : false;
}

// Why one close-form action can't be sent yet, in words for the Close button, or ""
// when it can: nothing picked under "What was done", a replacement not yet saying
// whether it failed, or a new failure mode with no words.
export function closeActionBlocker(action, { atPosition = true, modeReady = true } = {}) {
  if (!action?.kind) return "Choose what was done";
  if (action.kind === "replace" && atPosition && action.failed == null) return "Say whether it failed";
  if (!modeReady) return "Name the new failure mode";
  return "";
}

// A close form's replacement as the API takes it: why the old item came out, and its
// failure mode only when it failed.
export function replaceReason(action) {
  return action?.failed ? "failure" : "planned";
}

// What closing records for a replacement, in words, so the user sees it before closing.
export function replaceRecordText(action, wo, modeName = "") {
  const old = wo?.fitted?.item?.name;
  const where = wo?.position?.name || (wo?.subject?.kind === "position" ? wo.subject.name : "");
  const what = old ? `${old}'s time${where ? ` at ${where}` : ""}` : "The fitted item's time";
  if (!wo?.fitted) return "Nothing is fitted here, so no life ends; the new item starts its life today.";
  if (action?.failed == null) {
    const its = old ? what : "the fitted item's time";
    return `Say whether it failed: a failure ends ${its} as failed in life fits; a planned replacement counts it as still running.`;
  }
  if (action?.failed) {
    return `Records a failure: ${what} ends as a failure${modeName ? ` (${modeName})` : " (mode not known)"}. Life fits count it as failed.`;
  }
  return `Records a planned replacement: ${what} ends without a failure. Life fits count it as still running (a suspension).`;
}

// Where one close-form action is recorded: the work order's own position ("" ), or a
// position inside it (the seal inside the pump whose check this is). Returns what the
// form shows for it: what's fitted, its failure modes and parts, and its name.
export function closeTarget(wo, where) {
  const inside = (wo?.inside_positions || []).find((p) => p.id === where);
  if (inside) {
    return {
      id: inside.id, name: inside.label || inside.name, fitted: inside.fitted || null,
      failure_modes: inside.failure_modes || [], class_failure_modes: inside.class_failure_modes || [],
      suggested_parts: inside.parts_list || [], position: { id: inside.id, name: inside.label || inside.name },
      subject: { kind: "position", name: inside.label || inside.name },
    };
  }
  return {
    id: "", name: wo?.position?.name || wo?.subject?.name || "", fitted: wo?.fitted || null,
    failure_modes: wo?.failure_modes || [], class_failure_modes: wo?.class_failure_modes || [],
    suggested_parts: wo?.suggested_parts || [], position: wo?.position, subject: wo?.subject,
  };
}

// A replacement's new item as the API takes it: sent whenever a name or a serial is typed,
// so a serial typed with no name is kept (the server names the item after what it replaces).
export function newItemBody(action) {
  if (action?.kind !== "replace") return null;
  const name = (action.new_name || "").trim();
  const serial = (action.new_serial || "").trim();
  return name || serial ? { name, serial } : null;
}

// What an inspection that found it failed records, in words, before closing.
export function foundFailedText(target) {
  const item = target?.fitted?.item?.name;
  const where = target?.name ? ` at ${target.name}` : "";
  if (!target?.fitted) return `Nothing is fitted${where}, so no life is marked failed.`;
  return `Records ${item || "the fitted item"}${where} as failed some time between its last good check and this ` +
    "finding. Life fits count it as a failure in that interval.";
}

// A closed work order's findings that still need work, each with the corrective work order to raise
// (its title from what was found, the notes saying where it came from). [] when none.
//   - each line of a package's work order marked as a problem (found failed, degraded, or something
//     else), unless the line's own answer or an action given at the close replaced or repaired it;
//   - each inspection that found something failed or degraded at a position where nothing was
//     replaced or repaired on the same order.
export function followUps(wo) {
  if (!wo || wo.status !== "closed") return [];
  const acts = [...(wo.actions || [])];
  const problems = (wo.lines || []).filter((l) => l.state === "problem" && l.finding);
  // Closing records each problem as an action too: leave the actions the person gave at the close.
  for (const l of problems) {
    const at = acts.findIndex((a) => a.kind === l.finding.kind && (a.finding || null) === (l.finding.finding || null)
      && (a.position?.id || null) === (l.position_id || null) && (a.notes || "") === (l.finding.notes || ""));
    if (at >= 0) acts.splice(at, 1);
  }
  const posOf = (a) => a.position?.id || wo.position?.id || null;
  const fixed = new Set(acts.filter(isFix).map(posOf));
  const from = `Raised from work order #${wo.number}, closed ${wo.closed || ""}`;
  const out = [];
  const seen = new Set();
  for (const l of problems) {
    if (isFix(l.finding) || !l.subject || fixed.has(l.position_id)) continue;
    const found = l.finding.kind === "inspect" && FOUND[l.finding.finding] ? l.finding.finding : "problem";
    const notes = l.finding.notes || "";
    const mode = l.finding.failure_mode_text || (wo.actions || []).find((a) => a.failure_mode?.id === l.finding.failure_mode_id)?.failure_mode?.text;
    if (l.position_id) seen.add(l.position_id);
    out.push({
      key: `line:${l.task_id}`, position: { id: l.subject.id, name: l.subject.name }, finding: found, line: l.name, notes,
      body: {
        ...(l.position_id ? { position_id: l.position_id } : { location_id: l.subject.id }), type: "corrective",
        title: `Fix ${l.subject.name}: ${mode || notes || l.name}`.slice(0, 200),
        notes: `${from}: ${FOUND[found] || "a problem"} on “${l.name}”${notes ? `. ${notes}` : "."}`,
      },
    });
  }
  for (const a of acts) {
    if (a.kind !== "inspect" || !FOUND[a.finding]) continue;
    const pid = posOf(a);
    if (!pid || fixed.has(pid) || seen.has(pid)) continue;
    seen.add(pid);
    const name = a.position?.name || wo.position?.name || "";
    out.push({
      key: pid, position: { id: pid, name }, finding: a.finding,
      body: {
        position_id: pid, type: "corrective",
        title: `Fix ${name ? `${name}: ` : ""}${a.failure_mode?.text || FOUND[a.finding]}`.slice(0, 200),
        notes: `${from}: ${FOUND[a.finding]}${a.notes ? `. ${a.notes}` : "."}`,
      },
    });
  }
  return out;
}
const FOUND = { found_failed: "found failed", degraded: "found degraded" };
const isFix = (a) => a.kind === "replace" || a.kind === "repair";

// What a follow-up says beside its button: "Found failed on Pump 1, and nothing was fixed here.",
// "Problem on Pump 1 (Check the gauge: Cracked glass), and nothing was fixed here."
export function followUpText(f) {
  const what = f.finding === "found_failed" ? "Found failed" : f.finding === "degraded" ? "Found degraded" : "Problem";
  const about = f.line ? ` (${[f.line, f.notes].filter(Boolean).join(": ")})` : "";
  return `${what}${f.position.name ? ` on ${f.position.name}` : ""}${about}, and nothing was fixed here.`;
}
