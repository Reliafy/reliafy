import { deleteEntry } from "../confirm.js";
import { useViewOnly } from "./ViewOnlyNote.jsx";

// The last entry of a saved thing's ⋯ menu: deletes your own, or takes a sample, or something shared
// with you, out of your view. In a team you can only view it's a delete, greyed, with why. ``label``
// is the page's own words for it where they differ.
export default function DeleteMenuItem({ item, onDelete, label = null, disabled = false }) {
  const { label: words, reason } = deleteEntry(item, useViewOnly());
  return (
    <button type="button" className="ovm-item danger" onClick={onDelete} disabled={disabled || !!reason}>
      {reason ? words : label || words}
      {reason && <span className="ovm-why">{reason}</span>}
    </button>
  );
}
