// Add a backup… on a position's ⋯ menu (Dec 2026, record SYS-J02): copies of the position beside it
// and the redundancy set they make with it, in one action, with Undo. The pane asks how many in all
// and how they share; the server names the copies ("Controller" gets "Controller 2", "Pump 1" gets
// "Pump 2", "Fan A" gets "Fan B": bulk_setup.backup_names) and copies what's inside, the class and the
// life models. A position already in a set: one more member of that set instead. Pure, for the tests.

export const MAX_TOTAL = 12; // the server's MAX_BACKUP_TOTAL

export const SHARE = [
  { value: "active", title: "Any 1 of them running", body: "all run at once; any one can do the job" },
  { value: "standby", title: "Duty and standby", body: "one runs, the others wait (cold standby, editable in Redundancy)" },
];

// What the pane starts from. mark: the position's set on the tree (row.redundancy) or null.
export function backupStart(mark) {
  return mark ? { total: String((mark.n || 2) + 1), mode: mark.mode || "active" } : { total: "2", mode: "active" };
}

// Why it can't be added yet, or null. have: how many there are now (1, or the set's members).
export function backupProblem(total, have = 1) {
  const n = Number(total);
  if (!Number.isInteger(n) || n <= have || n > MAX_TOTAL) return `How many in all is a whole number from ${have + 1} to ${MAX_TOTAL}.`;
  return null;
}

// The line said once it's added: "Added Controller 2: any 1 of 2 running." / "Added Pump 3 to Pumps."
export function backupDoneText(out) {
  const names = (out.positions || []).map((p) => p.name);
  const list = names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  if (!out.undo?.created) return `Added ${list} to ${out.set?.name || "the set"}.`;
  const n = out.set?.n || names.length + 1;
  return `Added ${list}: ${out.mode === "standby" ? `1 running, ${n - 1} on cold standby` : `any 1 of ${n} running`}.`;
}
