// Retiring an item class (SPC-J01, SPC-J03: classes an import made were left behind with no way
// found to remove them). The server refuses while anything uses the class (its items, its parts,
// classes inside it: POST /item-classes/{id}/retire); the list's row menu greys Retire… with the
// same reason when its counts already show a use, and asks before retiring. Pure: tested in
// itemClassRetire.test.js.

// Why this class can't be retired yet, from the list's counts (they include the classes inside),
// or null when nothing uses it.
export function retireBlocked(node) {
  if (!node) return null;
  const kids = (node.children || []).length;
  if (kids) return "Classes inside it are still in use: retire or move them first.";
  const items = Number(node.all_items) || 0;
  const parts = Number(node.all_parts) || 0;
  if (items || parts) {
    const what = [items ? `${items} item${items === 1 ? "" : "s"}` : null, parts ? `${parts} part${parts === 1 ? "" : "s"}` : null]
      .filter(Boolean).join(" and ");
    return `It's still the class of ${what}: give them another class (or none) first.`;
  }
  return null;
}

// The confirm dialog's words; `run` does the retire.
export function retireConfirm(name, run) {
  return {
    title: `Retire ${name}?`,
    body: "It leaves the list of item classes and can't be picked any more. It stays in the history.",
    confirmLabel: "Retire the class", pendingLabel: "Retiring…", failedWhat: "retire it",
    run,
  };
}
