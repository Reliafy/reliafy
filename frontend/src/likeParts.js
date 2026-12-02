// Like parts directly inside a position: "Motor 1" … "Motor 8", or positions of one
// class. The Summary offers Redundancy… where there are some, so "any 7 of the 8 motors" can be said
// from the product or position page, not only from an RBD. Pure, for the tests.
import { formatCount } from "./format.js";

const stemOf = (name) => {
  const m = /^(.*?)[\s\-_#]*\d+[A-Za-z]?$/.exec(String(name || "").trim());
  return m && m[1].trim() ? m[1].trim() : null;
};

// kids: [{name, position_class}] -> the biggest group of two or more alike, as {label, n}, or null.
// Numbered names first ("Motor 1–8": "Motor"), then a shared class.
export function likeParts(kids) {
  const groups = new Map();
  const add = (key, label) => {
    const g = groups.get(key) || { label, n: 0 };
    g.n += 1;
    groups.set(key, g);
  };
  for (const k of kids || []) {
    const stem = stemOf(k.name);
    if (stem) add(`n:${stem.toLowerCase()}`, stem);
    else if (k.position_class) add(`c:${String(k.position_class).toLowerCase()}`, k.position_class);
  }
  let best = null;
  for (const g of groups.values()) if (g.n >= 2 && (!best || g.n > best.n)) best = g;
  return best;
}

// The words beside Redundancy…: "8 alike (Motor). If fewer than all can do the job, or some wait on
// standby, say which:".
export function likePartsText(group) {
  return `${formatCount(group.n)} alike inside (${group.label}). If fewer than all can do the job, or some wait on standby, say so:`;
}
