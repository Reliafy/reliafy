// The tree's one-line question on a new position that looks like a sibling (Dec 2026, record
// SYS-J02): "Backs up Controller? [Either will do] [Standby] [No, both needed]". Asked when a
// position is added, copied or made with Add several… next to a look-alike (lookAlike.js) and
// neither is in a redundancy set; the answer is saved as a set, so it's never asked again and the
// RBDs built from the tree agree. Dismissing it saves nothing. Pure, for the tests.

import { lookAlikesOf } from "./lookAlike.js";

// The answers, for a pair or for more. `how`: "any" (k = 1, all running), "standby" (1 running,
// the rest on cold standby, editable in Redundancy), "all" (every one needed, k = n: kept so
// nobody is asked again).
export function askChoices(n) {
  return n > 2
    ? [{ how: "any", label: "Any one will do" }, { how: "standby", label: "Standby" }, { how: "all", label: "No, all needed" }]
    : [{ how: "any", label: "Either will do" }, { how: "standby", label: "Standby" }, { how: "all", label: "No, both needed" }];
}

// The question's words: "Backs up Controller?", "Backs up Motor 1 and Motor 2?", "Backs up Motor 1 and 6 more?".
export function askText(others) {
  const names = others.map((o) => o.name || "(no name)");
  if (names.length === 1) return `Backs up ${names[0]}?`;
  if (names.length === 2) return `Backs up ${names[0]} and ${names[1]}?`;
  return `Backs up ${names[0]} and ${names.length - 1} more?`;
}

// The set an answer saves (createRedundancyGroup's body). ids: its members, the set's name in their order.
export function askBody(how, ids) {
  return { name: "", member_ids: ids, k: how === "all" ? ids.length : 1,
    mode: how === "standby" ? "standby" : "active", standby: "cold" };
}

// What the tree asks now: the newest fresh row (positions just added, newest last) with look-alike
// siblings in no set and not dismissed: {key, others: [{id, name}]}, or null.
//   rowOf(key) -> {id, name, position_class, part_id, redundancy, parent} | null
//   siblingsOf(row) -> the same, for the others inside its parent
export function treeAsk(fresh, dismissed, rowOf, siblingsOf) {
  for (let i = (fresh || []).length - 1; i >= 0; i--) {
    const key = fresh[i];
    if (dismissed?.has(key)) continue;
    const row = rowOf(key);
    if (!row || !row.parent) continue;
    const others = lookAlikesOf(row, siblingsOf(row));
    if (others.length) return { key, others };
  }
  return null;
}
