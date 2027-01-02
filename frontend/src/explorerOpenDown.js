// The first time the Maintenance, RCM or FME(C)A tab is opened on a row, the tree opens down to the tab's
// own rows (tasks, failure modes) when they're few: with every branch closed the table beside the tree
// was empty but for its counts. Once for each row and tab (openOnTab.js says for how long): what's opened
// or closed after that is the person's own, and a tree of any size opens as it always has (openFor, openForTasks).
//
// Pure functions but for the storage, tested in explorerOpenDown.test.js.
import { isTaskRow } from "./explorerTasks.js";

// The most rows, the row itself included, that it opens out to: about what a laptop shows without scrolling.
export const FEW_ROWS = 40;

const isMode = (r) => r?.type === "mode";
// The rows that hold others of the tree or of the worksheet: a task's, a package's and a failure mode's
// own insides stay closed.
const HOLDS = new Set(["pos", "loc", "fn", "std", "nostd", "fail", "nofail", "unassigned"]);

// The keys to open under `key` so every task (`what: "tasks"`) or failure mode ("modes") below it shows,
// or null when there are none, or the rows on show would pass `max`.
export function openDown(display, key, what, max = FEW_ROWS) {
  const wanted = what === "tasks" ? isTaskRow : isMode;
  const open = new Set();
  // Whether anything wanted is at or below the row; the rows with one are the ones opened.
  const walk = (k) => {
    const r = display.rows.get(k);
    if (!r) return false;
    if (wanted(r)) return true;
    if (!HOLDS.has(r.type)) return false;
    let found = false;
    for (const c of r.kids) if (walk(c)) found = true;
    if (found) open.add(k);
    return found;
  };
  if (!walk(key)) return null;
  let rows = 1;
  for (const k of open) rows += display.rows.get(k).kids.length;
  return rows <= max ? open : null;
}

const KEY = "reliafy.treeOpened";
const KEPT = 300; // the rows remembered, the oldest forgotten first
const load = (storage) => {
  try {
    const v = JSON.parse(storage?.getItem(KEY) || "[]");
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
};
// Whether this row and tab have been opened before on this device; asking remembers them.
export function firstSight(tab, key, storage = globalThis.localStorage) {
  const id = `${tab}:${key}`;
  const seen = load(storage);
  if (seen.includes(id)) return false;
  try {
    storage?.setItem(KEY, JSON.stringify([...seen, id].slice(-KEPT)));
  } catch {
    // Not remembered on this device: it opens again next time.
  }
  return true;
}
