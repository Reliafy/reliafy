// The Explorer's Pin this branch and Focus.
import { isMissionRow } from "../../explorerMissions.js";
import { isModelRow } from "../../explorerModels.js";
import { isRcmRow, positionOf } from "../../explorerRcm.js";
import { canPin, crumbAction, inBranch } from "../../treePin.js";
import { focusNoun, isolateItems } from "../../treeRowMenu.js";
import {
  canIsolate, depthWords, focusFrom, focusKind, focusKinds, focusShown, isolateIncompleteOpen, isolateKindOpen, isolateOpen, levelsBelow,
} from "../../treeIsolate.js";

// Pin this branch, and Focus (the rest of the tree closed around a row).
export function pinAndFocus(scope) {
  const {
    phone, tab, tasksOn, tableOn, mode, pushQuery, setSelected, setLevelBy, setScrollTo, setRcmFocus, focusBy, setFocusBy, say, announce, whole,
    pinKey, display, setPinNote, open, focus, setOpenSet,
  } = scope;
  // Pin a branch: the address says so (Back undoes it). The selection stays
  // when it's inside the branch, else it's the pinned row; with `select`, the
  // pinned row is picked.
  const pinTo = (key, { select = false, state } = {}) => {
    if (!canPin(whole.rows.get(key), mode)) return;
    setPinNote(null);
    const keep = select || focus == null || !inBranch(whole, focus, key) ? key : focus;
    if (keep !== focus) {
      setRcmFocus(null);
      setSelected((s) => ({ ...s, [mode]: keep }));
    }
    const kr = whole.rows.get(keep);
    pushQuery((q) => {
      q.set("pin", key);
      q.set("sel", isRcmRow(kr) ? positionOf(kr) : keep);
    }, state);
  };
  // The whole tree again; with `select`, that row picked.
  const unpin = ({ select = null } = {}) => {
    setPinNote(null);
    if (select != null) {
      setRcmFocus(null);
      setSelected((s) => ({ ...s, [mode]: select }));
    }
    pushQuery((q) => q.delete("pin"));
  };
  // A crumb in the panel's heading: inside the branch it's picked; above it,
  // the pin moves up to it (one step at a time), or, for one of the pane's own
  // headings or the whole tree's one top row, the whole tree shows with it picked.
  const crumbGo = (key, select) => {
    const act = crumbAction(pinKey ? display : null, whole, mode, key);
    if (act === "select") return select(key);
    if (act === "pin") return pinTo(key, { select: true, state: phone && !tableOn ? { treeDetail: key } : undefined });
    return unpin({ select: key });
  };
  const above = pinKey ? (key) => !display.rows.has(key) : null;
  const pinItem = (r) => (canPin(r, mode)
    ? [r.key === pinKey ? { id: "unpin", label: "Show whole tree" } : { id: "pin", label: "Pin this branch" }] : []);
  // On the RCM tab a row can go five levels deep (down to the tasks): its menu offers them.
  const focusOn = focusShown(focusBy[mode], display);
  // Focus ›: What (the kinds of row the tab's table has inside this row) and Depth (as deep as it goes).
  const isolateItem = (r) => isolateItems(display.rows.get(r.key) || r, {
    can: canIsolate(display.rows.get(r.key) || r, mode, canPin), levels: levelsBelow(display, r.key),
    focused: !!focusOn, noun: focusNoun(tab, { tasks: tasksOn }), kinds: tableOn ? focusKinds(tab, display, r.key) : [],
  });
  const dropFocus = () => setFocusBy((f) => (f[mode] ? { ...f, [mode]: null } : f));
  // Clear focus: what was open before the first Focus, back again (the rows picked stay picked).
  const clearFocus = () => {
    if (!focusOn) return;
    setOpenSet(new Set(focusOn.before));
    dropFocus();
    if (focus != null) setScrollTo({ key: focus, at: Date.now() });
    announce("Focus cleared: the tree is open as it was before.");
  };
  // Isolate: the rest of the tree closed, this row opened `depth` levels
  // below it, picked and brought into view; said to screen readers.
  // Focus on incomplete rows: the way to what's still to finish under this row
  // (functions with no functional failure, failures with no failure mode,
  // modes with no decision) opened, the rest closed; the first one picked.
  const isolateIncomplete = (r) => {
    const row = display.rows.get(r.key);
    if (!row) return;
    const { open: next, rows: found } = isolateIncompleteOpen(display, open, r.key);
    const name = row.ref.name || row.ref.text || "this row";
    if (!found.length) {
      announce(`Nothing incomplete under ${name}.`);
      say(`Nothing incomplete under ${name}: every function has a functional failure and every failure mode a decision.`);
      return;
    }
    setLevelBy((l) => ({ ...l, [mode]: null }));
    setFocusBy((f) => ({ ...f, [mode]: focusFrom(f[mode], row.key, `incomplete rows under ${name}`, open) }));
    setOpenSet(next);
    const first = found[0];
    setRcmFocus(first.key);
    setSelected((x) => ({ ...x, [mode]: positionOf(first) }));
    setScrollTo({ key: first.key, at: Date.now() });
    announce(`Collapsed the rest of the tree: ${found.length} incomplete row${found.length === 1 ? "" : "s"} under ${name}.`);
  };
  // Focus <a kind>: the way down to those rows opened (they stay closed), the rest of the tree closed.
  const isolateKindAt = (r, id) => {
    const row = display.rows.get(r.key);
    const kind = focusKind(tab, id);
    if (!row || !kind) return;
    setLevelBy((l) => ({ ...l, [mode]: null }));
    const name = row.ref.name || row.ref.text || "(no name)";
    setFocusBy((f) => ({ ...f, [mode]: focusFrom(f[mode], row.key, name, open) }));
    setOpenSet(isolateKindOpen(display, open, r.key, kind.types));
    setRcmFocus(null);
    setSelected((x) => ({ ...x, [mode]: isRcmRow(row) || isModelRow(row) || isMissionRow(row) ? positionOf(row) : row.key }));
    setScrollTo({ key: row.key, at: Date.now() });
    announce(`Collapsed the rest of the tree; the ${kind.label} under ${name} shown.`);
  };
  const isolateAt = (r, depth) => {
    const row = display.rows.get(r.key);
    if (!row) return;
    const next = isolateOpen(display, open, r.key, depth);
    setLevelBy((l) => ({ ...l, [mode]: null }));
    setFocusBy((f) => ({ ...f, [mode]: focusFrom(f[mode], row.key, row.ref.name || row.ref.text || "(no name)", open) }));
    setOpenSet(next);
    if (isRcmRow(row) || isModelRow(row) || isMissionRow(row)) {
      setRcmFocus(row.key);
      setSelected((x) => ({ ...x, [mode]: positionOf(row) }));
    } else {
      setRcmFocus(null);
      setSelected((x) => ({ ...x, [mode]: row.key }));
    }
    setScrollTo({ key: row.key, at: Date.now() });
    const name = row.ref.name || row.ref.text || "(no name)";
    announce(row.kids.length ? `Collapsed the rest of the tree; ${name} opened ${depthWords(depth)}.` : `Collapsed the rest of the tree around ${name}.`);
  };
  Object.assign(scope, {
    pinTo, unpin, crumbGo, above, pinItem, focusOn, isolateItem, dropFocus, clearFocus, isolateIncomplete, isolateKindAt, isolateAt,
  });
}
