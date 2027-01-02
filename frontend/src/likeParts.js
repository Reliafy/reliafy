// Like parts directly inside a position: "Motor 1" … "Motor 8", "Controller" and "Controller 2", or
// positions of one class or part (lookAlike.js, the one look-alike rule). The Summary offers
// Redundancy… where there are some, so "any 7 of the 8 motors" can be said from the product or
// position page, not only from an RBD. Pure, for the tests.
import { formatCount } from "./format.js";
import { lookAlikeGroups, nameParts } from "./lookAlike.js";

// A group's label: the name they share ("Motor"), else their class, else the first one's name.
function labelOf(group) {
  const [stem] = nameParts(group[0].name);
  if (stem && group.every((k) => nameParts(k.name)[0] === stem)) {
    const name = String(group[0].name || "");
    const at = name.toLowerCase().indexOf(stem);
    return at >= 0 ? name.slice(at, at + stem.length) : stem;
  }
  const cls = group[0].position_class;
  if (cls && group.every((k) => String(k.position_class || "").toLowerCase() === String(cls).toLowerCase())) return cls;
  return group[0].name;
}

// kids: [{name, position_class, part_id?}] -> the biggest group of two or more alike, as {label, n}, or null.
export function likeParts(kids) {
  const [best] = lookAlikeGroups(kids);
  return best ? { label: labelOf(best), n: best.length } : null;
}

// The words beside Redundancy…: "8 alike (Motor). If fewer than all can do the job, or some wait on
// standby, say which:".
export function likePartsText(group) {
  return `${formatCount(group.n)} alike inside (${group.label}). If fewer than all can do the job, or some wait on standby, say so:`;
}
