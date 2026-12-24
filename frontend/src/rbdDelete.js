import { deleteOrRemoveConfirm } from "./confirm.js";

// The RBD page's ⋯ Delete… (FLT-J02): a diagram of your own is deleted; a shared one or a sample is only
// taken out of your view (the server hides it). The page's diagram as the list has it, for the menu's
// words (DeleteMenuItem.jsx) and the confirm's (`suffix`: the sample marker in a name).
export function rbdItem(meta, suffix = null) {
  const raw = String(meta?.name || "Untitled RBD");
  return { name: suffix ? raw.replace(suffix, "") : raw, read_only: !!meta?.readOnly, is_sample: !!suffix && suffix.test(raw) };
}

// The confirm for it: the same words as the RBDs list row's (`also`: what an issue of a report keeps, issuesHolding.js).
export function rbdDeleteConfirm(meta, suffix = null, also = undefined) {
  const item = rbdItem(meta, suffix);
  return deleteOrRemoveConfirm(item, "diagram", { name: item.name, also });
}
