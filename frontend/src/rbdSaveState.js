// Whether the diagram on the canvas differs from the one last saved (or
// opened): the full-screen editor shows it, since the page's title bar is out
// of sight there.

import { formatDateTime } from "./dates.js";

// Under "Save as new…" in both ⋯ menus: it's how a revision is kept, since autosave writes over this one.
export const SAVE_AS_NEW_HINT = "Keeps this one as it was last saved. You carry on in the copy.";

const round = (v) => (Number.isFinite(v) ? Math.round(v * 2) / 2 : v);

// What a save keeps, as a string to compare: blocks (place and settings),
// connections and the diagram's own settings. Selection, sizes and drag state
// are left out: they change without changing the diagram.
export function rbdSaveSnapshot({ nodes = [], edges = [], ...rest } = {}) {
  const ns = nodes.map((n) => ({
    id: n.id,
    type: n.type,
    x: round(n.position?.x),
    y: round(n.position?.y),
    parent: n.parentNode ?? n.parentId ?? null,
    data: n.data ?? null,
  }));
  const es = edges.map((e) => ({
    s: e.source,
    t: e.target,
    sh: e.sourceHandle ?? null,
    th: e.targetHandle ?? null,
    data: e.data ?? null,
  }));
  const settings = Object.keys(rest).sort().map((k) => [k, rest[k] ?? null]);
  try {
    return JSON.stringify({ ns, es, settings });
  } catch {
    // Something that can't be written as JSON: treat the diagram as changed.
    return String(Math.random());
  }
}

// The same without the Design and Targets tabs' settings: what Undo steps through. A price typed on
// the Design tab is saved with the diagram, but an Undo on the canvas that took it back would show
// nothing happening.
export function rbdStepSnapshot({ tab_settings: _tabs, ...graph } = {}) {
  return rbdSaveSnapshot(graph);
}

// Changed since it was opened or saved. `rebasing`: a diagram has just been
// loaded and its snapshot is still to be taken (an effect after this render),
// so the render in between compares the new diagram with the old snapshot and
// would call it changed. Told to the Explorer's pane, that one render made Esc
// ask "Discard your changes?" about a diagram nobody had touched.
export function rbdDirty({ tracked = true, rebasing = false, graph, savedSnap }) {
  if (!tracked || rebasing || savedSnap == null) return false;
  return rbdSaveSnapshot(graph) !== savedSnap;
}

// Whether the open diagram saves itself: autosave on (``pref``), a diagram the user saved, named
// and can write, and not ``held``. A design or intervals applied from the Design tab hold it:
// "Apply to diagram" says nothing is saved, so the saved diagram stays as it was until the user
// saves (Save writes it here, Save as new keeps it as a copy) or undoes back to it.
export function autosaveActive({ pref, savedId, readOnly, name, held = false }) {
  return !!pref && !!savedId && !readOnly && !!String(name || "").trim() && !held;
}

// The words for the status: { text, tone, icon, title, action } (icon: "saved" | "saving" | "warn" | "dot", the status on a phone, where the words are for screen readers). Tone is a hint for the styling
// only; the text says it. `autosave`: the diagram saves itself (on, and it's the user's to
// write), with `saveState` the autosaver's ("idle" | "pending" | "saving" | "failed") and
// `error` a failed save's. `action`: what the status offers ("retry", "view" when nothing can be saved, or "copy" when someone
// else saved the diagram meanwhile and trying again can't work). `viewOnly`: why nothing can be saved
// in this workspace (treeRowMenu.js viewOnlyReason), said before anything is changed.
export function rbdSaveStatus({ savedId, readOnly, dirty, autosave = false, saveState = "idle", error = null, held = false,
  viewOnly = null }) {
  if (viewOnly) {
    return { text: dirty ? "View only: changes aren't saved" : "View only", tone: dirty ? "todo" : "plain", icon: "dot", action: "view",
      title: `${viewOnly} You can try changes here; they aren't saved.` };
  }
  if (!savedId) {
    return { text: "Not saved yet", tone: "todo", icon: "dot", title: "This diagram hasn't been saved. Save keeps it." };
  }
  if (readOnly) {
    return dirty
      ? { text: "Unsaved changes", tone: "todo", icon: "dot", title: "A sample or shared diagram: save a copy to keep your changes." }
      : { text: "Read only", tone: "plain", icon: "dot", title: "A sample or shared diagram: save a copy to change it." };
  }
  if (autosave) {
    if (saveState === "failed") {
      const conflict = error?.status === 409 || error?.code === "conflict";
      return conflict
        ? { text: "Couldn't save", tone: "bad", icon: "warn", action: "copy",
          title: "Someone else saved this diagram since you opened it. Save a copy to keep your changes." }
        : { text: "Couldn't save", tone: "bad", icon: "warn", action: "retry",
          title: `${error?.message ? `${String(error.message).replace(/\.?$/, ".")} ` : ""}Your changes are still here: retry.` };
    }
    if (saveState === "saving" || saveState === "pending" || dirty) {
      return { text: "Saving…", tone: "plain", icon: "saving", title: "Saving your changes." };
    }
    return { text: "Saved", tone: "ok", icon: "saved", title: "Every change saves itself. Undo with Ctrl+Z (⌘Z on a Mac)." };
  }
  if (held && dirty) {
    return { text: "Not saved", tone: "todo", icon: "dot",
      title: "An applied design is on the canvas, not saved. Save keeps it in this diagram; Save as new keeps it as a copy." };
  }
  return dirty
    ? { text: "Unsaved changes", tone: "todo", title: "Changed since the last save. Autosave is off." }
    : { text: "Saved", tone: "ok", icon: "saved", title: "No changes since the last save." };
}

// When and by whom a saved diagram itself was last changed ({at, by}), from the server's row: a save
// that only kept what was typed on its Design or Targets tab isn't an edit.
export const editedOf = (saved) => ({ at: saved?.edited_at || saved?.updated_at || null,
  by: (saved?.edited_at ? saved.edited_by : saved?.updated_by) || null });

// The diagram's page header: "Last edited 11 Dec 2026, 09:30 by Sam", as fleets and RCM studies say who
// edited them last. "" for a diagram not saved yet. ``lead``: a report says "Report last edited", as each
// diagram in it has a date of its own.
export function lastEditedText(updatedAt, updatedBy = null, lead = "Last edited") {
  const when = updatedAt ? formatDateTime(updatedAt) : "";
  if (!when && !updatedBy) return "";
  return [lead, when, updatedBy ? `by ${updatedBy}` : ""].filter(Boolean).join(" ");
}
