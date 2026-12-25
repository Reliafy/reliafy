// Delete… on a position or a location in a tree: the words of its dialog and
// its toast, from the counts the server gives (a dry run of retire with
// cascade). A delete takes everything below the thing and never refuses (a
// product's design location keeps the positions placed there, unplaced); it
// retires the items fitted there (taken out first; one that can't be retired
// is kept, unfitted), and stored ones lose their place; its history stays in the log, and Undo (restore with cascade)
// brings the whole branch back. Pure functions, tested in treeDelete.test.js.

// The tree's row types (treeRowMenu.js) to the server's kinds.
import { formatCount } from "./format.js";
export const DELETE_KIND = { pos: "position", loc: "location" };

const n = (count, one, many = `${one}s`) => `${formatCount(count || 0)} ${count === 1 ? one : many}`;
const quoted = (s) => `“${String(s || "it").slice(0, 80)}”`;

// The positions to count in words: inside a position (not itself), or every
// one a location takes.
const positionsTaken = (c) => (c.kind === "position" ? c.positions_inside : c.positions) || 0;

// The dialog's title: "Delete “Propulsion” and everything inside it?" (just
// "Delete “Bearing”?" when nothing is inside).
export function deleteTitle(c) {
  const inside = positionsTaken(c) || c.locations_inside;
  return `Delete ${quoted(c.name)}${inside ? " and everything inside it" : ""}?`;
}

// What goes, one line each, in plain words (only the ones there are).
export function deleteLines(c) {
  const out = [];
  if (c.locations_inside) out.push(`${n(c.locations_inside, "location")} inside it`);
  const pos = positionsTaken(c);
  if (pos) out.push(c.kind === "location" ? `${n(pos, "position")} there, with everything inside them` : `${n(pos, "position")} inside it`);
  if (c.items_retired) {
    const names = (c.retired_items || []).map((x) => x && x.name).filter(Boolean);
    const shown = names.slice(0, 3).join(", ") + (names.length > 3 ? ` and ${names.length - 3} more` : "");
    // "fitted item" unless the delete also retires items kept there that carry positions.
    out.push(`Also retires ${n(c.items_retired, c.assemblies_retired ? "item" : "fitted item")}${shown ? `: ${shown}` : ""}`);
  }
  if (c.items_unfitted) {
    out.push(`${n(c.items_unfitted, "fitted item")} kept, unfitted: ${c.items_unfitted === 1 ? "it stays" : "they stay"} on the Assets list`
      + (c.positions_on_unfitted_items ? ` (with the ${n(c.positions_on_unfitted_items, "position")} on ${c.items_unfitted === 1 ? "it" : "them"})` : ""));
  }
  if (c.tasks) out.push(`${n(c.tasks, "scheduled task")}: no longer scheduled`);
  if (c.open_work_orders) out.push(`${n(c.open_work_orders, "open work order")}: cancelled`);
  if (c.work_packages) out.push(`${n(c.work_packages, "work package")}: retired`);
  if (c.functions || c.failure_modes) {
    out.push([c.functions && n(c.functions, "function"), c.failure_modes && n(c.failure_modes, "failure mode")]
      .filter(Boolean).join(" and ") + " (its RCM)");
  }
  // A product's layout (its design locations): what's placed there stays, with no place.
  if (c.positions_unplaced) out.push(`${n(c.positions_unplaced, "position")} placed there kept, with no place in the layout`);
  if (c.items_placed) out.push(`${n(c.items_placed, "item")} stored there kept, with no place now: ${c.items_placed === 1 ? "it stays" : "they stay"} on the Assets list`);
  if (c.stock_lines) out.push(`Stock recorded there: kept`);
  // Its missions (each with its own RBD) go with it, and come back with an undo.
  const missions = (c.missions || []).filter((x) => x && x.name);
  if (missions.length) {
    out.push(`${n(missions.length, "mission")} with ${missions.length === 1 ? "its RBD" : "their RBDs"}: `
      + missions.slice(0, 3).map((x) => `“${x.name}”`).join(", ") + (missions.length > 3 ? ` and ${missions.length - 3} more` : ""));
  }
  return out;
}

// The RBDs with blocks for it (built from the tree, on a position above it): they keep those
// blocks, so the dialog names them. "" with none. `rbds`: [{name, blocks}] from the dry run.
export function rbdsNote(rbds) {
  const list = (rbds || []).filter((r) => r && r.name);
  if (!list.length) return "";
  const names = list.slice(0, 3).map((r) => `“${r.name}”`).join(", ") + (list.length > 3 ? ` and ${list.length - 3} more` : "");
  return `Used in ${n(list.length, "RBD")}: ${names}. ${list.length === 1 ? "It keeps" : "They keep"} the blocks for it: `
    + "rebuild or edit the diagram to take them out.";
}

// The one sentence under the list.
export const DELETE_NOTE = "Its history stays in the log: past fitments, work orders and failures still name it. "
  + "You can undo it straight after.";

// The confirm button: "Delete 13 positions", "Delete 3 locations and 4
// positions", "Delete the position".
export function deleteButton(c) {
  if (c.kind === "position") return c.positions > 1 ? `Delete ${n(c.positions, "position")}` : "Delete the position";
  const locs = c.locations > 1 ? n(c.locations, "location") : "the location";
  return `Delete ${locs}${c.positions ? ` and ${n(c.positions, "position")}` : ""}`;
}

// The toast after it's done: "Deleted Propulsion and 12 positions inside it."
export function deletedText(c) {
  const name = c.name || "it";
  const parts = [];
  if (c.locations_inside) parts.push(n(c.locations_inside, "location"));
  const pos = positionsTaken(c);
  if (pos) parts.push(n(pos, "position"));
  if (!parts.length) return `Deleted ${name}.`;
  const where = c.kind === "location" ? "in it" : "inside it";
  return parts.length === 1 ? `Deleted ${name} and ${parts[0]} ${where}.` : `Deleted ${name}, ${parts[0]} and ${parts[1]} ${where}.`;
}

// After Undo: what came back, and anything that had changed meanwhile.
export function undoneText(answer) {
  const name = answer?.name || "It";
  const skipped = answer?.skipped || [];
  return `Undone: ${name} and everything inside it are back.${skipped.length ? ` ${skipped.join(" ")}` : ""}`;
}

// Delete or Backspace on a focused row opens the dialog: not while typing, nor
// with a modifier (Cmd+Backspace and the like are the browser's).
export function isDeleteKey(e) {
  if (e.key !== "Delete" && e.key !== "Backspace") return false;
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return false;
  return !e.target?.closest?.("input, select, textarea, [contenteditable='true']");
}

// Ctrl+Z or Cmd+Z (no Shift: that's redo), not while typing.
export function isUndoKey(e) {
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || String(e.key).toLowerCase() !== "z") return false;
  return !e.target?.closest?.("input, select, textarea, [contenteditable='true']");
}
