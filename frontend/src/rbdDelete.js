import { deleteOrRemoveConfirm } from "./confirm.js";

// The RBD page's ⋯ Delete… (FLT-J02): a diagram of your own is deleted; a shared one or a sample is only
// taken out of your view (the server hides it), so the entry says so.
export function rbdDeleteLabel(meta) {
  return meta?.readOnly ? "Remove from my view…" : "Delete…";
}

// The confirm for it: the same words as the RBDs list row's (`suffix`: the sample marker in a name; `also`: what
// an issue of a report keeps, issuesHolding.js).
export function rbdDeleteConfirm(meta, suffix = null, also = undefined) {
  const raw = String(meta?.name || "Untitled RBD");
  const name = suffix ? raw.replace(suffix, "") : raw;
  return deleteOrRemoveConfirm({ name, read_only: !!meta?.readOnly, is_sample: !!suffix && suffix.test(raw) }, "diagram", { name, also });
}
