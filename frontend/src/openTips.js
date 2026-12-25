// The "?" tips open on the page (components/ui/Tip.jsx), and Escape: it closes the one last opened and nothing
// round it, so reading what a column means and pressing Escape doesn't shut the pane or dialog the column is in.
// One listener, on the window's capture phase, added as the app loads: a pane adds its own when it opens, so
// this one is always asked first.
import { OPEN_LAYERS, isTyping } from "./fullScreen.js";

const open = new Map(); // the id of a tip's words -> what closes it, the last opened last

// Keep a tip while it's open; the answer forgets it.
export function holdTip(id, close) {
  open.set(id, close);
  return () => { open.delete(id); };
}

const FOLLOWING = 4; // Node.DOCUMENT_POSITION_FOLLOWING

// Is something Escape closes (a dialog, a list, a menu) open over the tip's words? The dialog the words are in
// isn't, nor one under it.
export function coveredBy(words, layers) {
  const own = words.closest(OPEN_LAYERS);
  return layers.some((layer) => !layer.contains(words) && (!own || !!(own.compareDocumentPosition(layer) & FOLLOWING)));
}

// The id of the tip this key press closes, or null: the last opened of those on the screen now (one scrolled out
// of view, or in a tab that's hidden, would take the press and show nothing for it).
export function tipToClose(e, ids, doc, height) {
  if (e.key !== "Escape" || e.defaultPrevented) return null;
  const layers = [...doc.querySelectorAll(OPEN_LAYERS)];
  return [...ids].reverse().find((id) => {
    const words = doc.getElementById(id);
    const box = words?.getBoundingClientRect();
    return !!box && box.height > 0 && box.bottom > 0 && box.top < height && !coveredBy(words, layers);
  }) ?? null;
}

if (typeof window !== "undefined") {
  window.addEventListener("keydown", (e) => {
    const id = tipToClose(e, open.keys(), document, window.innerHeight);
    if (id == null) return;
    open.get(id)();
    e.preventDefault();
    // A field being typed in still has its own Escape (a cell keeps its old text).
    if (!isTyping(e)) e.stopImmediatePropagation();
  }, true);
}
