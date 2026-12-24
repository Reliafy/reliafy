// The app's confirm dialog: what it says. The dialog itself is
// components/ConfirmProvider.jsx (`const confirm = useConfirm();
// if (!(await confirm(deleteConfirm({ kind: "diagram", name })))) return;`).
// The browser's own window.confirm, window.alert and window.prompt are never
// used: they can't explain the consequence, can't be styled, and label the
// action "OK". A name to type (rename) asks with useAskText() and
// renamePrompt() instead of window.prompt.

// Words that don't say what the button does.
const VAGUE = new Set(["ok", "okay", "yes", "confirm", "continue", "sure"]);

// Leaving a page with changes not saved (useLeaveGuard). ``what``: "diagram", "fault tree"…
export const leaveConfirm = (what) => ({
  title: "Leave without saving?",
  body: `Your changes to this ${what} aren't saved.`,
  confirmLabel: "Leave without saving",
  cancelLabel: "Stay",
});

// Fill in defaults and check a request. The confirm button names the action
// ("Delete diagram"), never "OK".
export function normaliseConfirm(opts = {}) {
  const title = String(opts.title || "").trim();
  if (!title) throw new Error("A confirm dialog needs a title.");
  const confirmLabel = String(opts.confirmLabel || "").trim();
  if (!confirmLabel || VAGUE.has(confirmLabel.toLowerCase())) {
    throw new Error(`Label the confirm button with the action, not "${confirmLabel || "(blank)"}".`);
  }
  const typed = opts.typeToConfirm && String(opts.typeToConfirm.value ?? "") !== "" ? {
    label: String(opts.typeToConfirm.label || "").trim() || "Type the name to confirm",
    value: String(opts.typeToConfirm.value),
  } : null;
  return {
    title,
    body: opts.body ? String(opts.body) : "",
    ...confirmDetails(opts),
    confirmLabel,
    cancelLabel: String(opts.cancelLabel || "Cancel"),
    // A third way out ("Save…" beside "Leave without saving"): the dialog then answers with `value`.
    ...(opts.other?.label ? { other: { label: String(opts.other.label), value: opts.other.value ?? "other" } } : {}),
    destructive: opts.destructive !== false,
    // What goes is asked first (a dry run): `load()` resolves to the details
    // ({title, body, lines, note, warning, confirmLabel, blocked}); meanwhile the
    // dialog says `loadingLabel` and its button waits. A refusal shows in the
    // dialog and the button stays greyed.
    ...(typeof opts.load === "function"
      ? { load: opts.load, loadingLabel: String(opts.loadingLabel || "").trim() || "Checking what goes with it…" } : {}),
    // Something worth knowing that isn't needed to answer (an issue keeps a copy): `also()` resolves to the
    // same details and is added when it comes. The button never waits for it, and with no answer nothing is said.
    ...(typeof opts.also === "function" ? { also: opts.also } : {}),
    // A big delete: the button waits until the name is typed exactly.
    ...(typed ? { typeToConfirm: typed } : {}),
    // The dialog does the work itself (ConfirmProvider.jsx), its button saying
    // pendingLabel meanwhile.
    // `failedWhat`: what a refusal says couldn't be done ("Couldn't save. …").
    ...(typeof opts.run === "function"
      ? { run: opts.run, pendingLabel: String(opts.pendingLabel || "").trim() || "Saving…", failedWhat: String(opts.failedWhat || "save") } : {}),
  };
}

// The parts of a confirm under its sentence: what goes with it, a line each
// (`lines`, counts in words), a quiet `note` (it can be undone, history kept)
// and a `warning` (amber: worth reading first). `blocked`: why it can't go
// (yet), in the server's words; the button stays greyed. A dry run's answer
// (`load`) gives the same, plus `title`, `body` and `confirmLabel`.
export function confirmDetails(opts = {}) {
  const out = {};
  if (opts.title != null && String(opts.title).trim()) out.title = String(opts.title).trim();
  if (opts.body != null && opts.body !== "") out.body = String(opts.body);
  if (Array.isArray(opts.lines)) out.lines = opts.lines.map(String).filter((l) => l.trim());
  if (opts.note) out.note = String(opts.note);
  if (opts.warning) out.warning = String(opts.warning);
  if (opts.blocked) out.blocked = String(opts.blocked);
  const label = String(opts.confirmLabel || "").trim();
  if (label && !VAGUE.has(label.toLowerCase())) out.confirmLabel = label;
  return out;
}

// Fill in defaults for a question with a text box (a rename). Resolves to the
// trimmed text, or null when cancelled.
export function normalisePrompt(opts = {}) {
  const base = normaliseConfirm({ ...opts, destructive: false });
  const label = String(opts.label || "").trim();
  if (!label) throw new Error("A text question needs a label for its box.");
  // `limit` ({max, nudge, before}): a live counter under the box, the box
  // stopping at `max`, and a one-line nudge; a text saved longer before
  // (`before`) stays as it is but can't be saved changed until it's short enough.
  const limit = opts.limit && Number(opts.limit.max) > 0 ? {
    max: Number(opts.limit.max), nudge: String(opts.limit.nudge || ""), before: opts.limit.before ?? null,
  } : null;
  return { ...base, label, value: opts.value == null ? "" : String(opts.value), ...(limit ? { limit } : {}) };
}

// The text typed, trimmed; null when it's blank or unchanged (nothing to do).
export function changedText(answer, before) {
  if (answer == null) return null;
  const text = String(answer).trim();
  if (!text || text === String(before ?? "").trim()) return null;
  return text;
}

// Renaming something: the box starts on the current name.
export function renamePrompt({ kind, name }) {
  const Kind = kind.charAt(0).toUpperCase() + kind.slice(1);
  return {
    title: `Rename this ${kind}`,
    label: `${Kind} name`,
    value: name || "",
    confirmLabel: `Rename ${kind}`,
  };
}

// After a rename: take the new name and the server's new save stamp, so the
// next save isn't refused as someone else's edit.
export function afterRename(record, updated) {
  return {
    ...record,
    name: updated?.name ?? record?.name,
    updated_at: updated?.updated_at ?? record?.updated_at,
  };
}

const quoted = (name) => `“${name || "Untitled"}”`;

// Deleting something you own: it's gone for good.
export function deleteConfirm({ kind, name, extra, also }) {
  return {
    title: `Delete this ${kind}?`,
    body: `${quoted(name)} will be deleted${extra ? `, ${extra}` : ""}. This can't be undone.`,
    confirmLabel: `Delete ${kind}`,
    destructive: true,
    ...(also ? { also } : {}),
  };
}

// Removing a shared sample from your workspace: it's only hidden, and Settings
// brings it back.
export function removeSampleConfirm({ name }) {
  return {
    title: "Remove this sample?",
    body: `${quoted(name)} leaves your workspace. Other people still see it, and you can bring it back any time from Settings › Sample data.`,
    confirmLabel: "Remove sample",
    destructive: true,
  };
}

// Something someone shared with you: hiding it doesn't touch their copy.
export function removeSharedConfirm({ name }) {
  return {
    title: "Remove from your view?",
    body: `${quoted(name)} was shared with you. Removing it only hides it from you; the owner's copy stays as it is.`,
    confirmLabel: "Remove from view",
    destructive: true,
  };
}

// What a ⋯ menu's last entry says, and why it can't be used: {label, reason}. Your own is deleted; a
// sample, or something shared with you, leaves your view. ``viewOnly``: why this team's workspace can't
// be changed (treeRowMenu.js viewOnlyReason). There a team's own work reads as read-only too, but nobody
// shared it, and the server refuses the delete: so it's Delete…, greyed. (It said "was shared with you" to
// the team's owner.)
export function deleteEntry(item, viewOnly = null) {
  if (!item?.read_only) return { label: "Delete…", reason: null };
  if (viewOnly && !item.is_sample) return { label: "Delete…", reason: viewOnly };
  return { label: "Remove from my view", reason: null };
}

// The usual delete: a sample is removed (hidden), something shared with you is
// hidden from your view, and your own is deleted. `also`: what to add to that last question alone (issuesHolding.js).
export function deleteOrRemoveConfirm(item, kind, { name, extra, also } = {}) {
  const label = name ?? item.name;
  if (item.is_sample) return removeSampleConfirm({ name: label });
  if (item.read_only) return removeSharedConfirm({ name: label });
  return deleteConfirm({ kind, name: label, extra, also });
}

// ---- a change that didn't save, in plain words -------------------------------
// The browser's own words for no connection ("Failed to fetch", "Load
// failed", "NetworkError when attempting to fetch resource").
const OFFLINE = /^(failed to fetch|load failed)$|networkerror|network request failed|network error/i;

// What to say when a save (or a delete: `what`) didn't go through: with no
// connection, to check it and try again; with the server's own plain reason,
// that reason; else to try again in a moment. Never the raw "Failed to
// fetch", "Request failed (500)" or "[object Object]".
export function saveErrorText(err, { what = "save", offline = false } = {}) {
  if (err?.cancelled) return ""; // the person closed the question themselves (taskImpact.js Cancelled)
  if (err?.sentForApproval) return err.message; // not refused: it waits for somebody else (approvalAsk.js)
  const msg = String((typeof err === "string" ? err : err?.message) || "").trim();
  if (offline || !msg || OFFLINE.test(msg)) return `Couldn't ${what}. Check your connection and try again.`;
  // FastAPI's own refusals list what's wrong ([{msg, loc}]).
  const detail = err?.data?.detail;
  let reason = Array.isArray(detail) ? detail.map((d) => d?.msg).filter(Boolean).join("; ") : msg;
  if (!reason || reason === "[object Object]" || /^Request failed \(\d+\)$/.test(reason) || err?.status >= 500) {
    return `Couldn't ${what}. Try again in a moment.`;
  }
  reason = reason.replace(/^Value error,\s*/i, "");
  reason = reason.charAt(0).toUpperCase() + reason.slice(1);
  if (/^couldn['’]t /i.test(reason)) return /[.!?]$/.test(reason) ? reason : `${reason}.`;
  return `Couldn't ${what}. ${reason}${/[.!?]$/.test(reason) ? "" : "."}`;
}
