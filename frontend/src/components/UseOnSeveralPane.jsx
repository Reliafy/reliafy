import { useState } from "react";
import TablePane from "./TablePane.jsx";
import UseOnPositions from "./UseOnPositions.jsx";

// Use on several positions… (#1011) on a life model's row of the Explorer's Modelling tab, in the
// table area (the tree kept beside it): UseOnPositions, for the tree on show.
//
//   position {id, name}  where the row is   link  the model row (model_id, model_type, its name)
//   places [{id, name, path, has}]: useOnSeveral.placesFor
//   onDone(null, text), onDirty, onSaving, phone, headingRef, onClose: TablePane's (paneProps)
export default function UseOnSeveralPane({ position, link, places, phone = false, headingRef = null, onClose, onDone, onDirty, onSaving }) {
  const model = link.model?.name || link.name || "this model";
  const [busy, setBusy] = useState(false);
  return (
    <TablePane title="Use on several positions" subject={model} phone={phone} headingRef={headingRef} onClose={onClose} busy={busy}>
      <UseOnPositions model={model} link={link} places={places} intro={`${model} on other positions as well as ${position.name}.`}
                      onClose={onClose} onDone={(text) => onDone(null, text)} onDirty={onDirty}
                      onSaving={(on) => { setBusy(on); onSaving?.(on); }} />
    </TablePane>
  );
}
