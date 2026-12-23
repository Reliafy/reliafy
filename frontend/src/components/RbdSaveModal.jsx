import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import { ErrorNotice, NewCapNotice, usePlaces } from "./StorageCap.jsx";
import { capReason, isCapRefusal } from "../plan.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// Name and save the current RBD — or (``asNew``) a copy of it under a new id.
// ``toShare``: saved because Share was pressed: a link needs something kept to point at.
// ``initialError``: why a straight save of a named diagram failed (#303) — the
// Error itself, so a save refused at the Free limit shows the upgrade card.
// A refusal at the Free limit (now or on this save) shows that card; any other
// refusal shows in FormModal's one error place.
export default function RbdSaveModal({ initialName, onClose, onSubmit, asNew = false, toShare = false, initialError = null }) {
  const [name, setName] = useState(initialName || "");
  const [cap, setCap] = useState(initialError && isCapRefusal(initialError) ? initialError : null);
  const [earlier, setEarlier] = useState(initialError && !isCapRefusal(initialError) ? initialError : null);

  // No place left for it, or the Free plan's last one, said before it's taken.
  const { hit: full, last } = usePlaces("rbds");

  const submit = async () => {
    setCap(null);
    setEarlier(null);
    try {
      await onSubmit(name.trim());
    } catch (e) {
      if (isCapRefusal(e)) { setCap(e); return; }
      throw e;
    }
  };

  return (
    <FormModal title={asNew ? "Save as new RBD" : toShare ? "Save the RBD to share it" : "Save RBD"} submitLabel={asNew ? "Save as new" : toShare ? "Save and share" : "Save RBD"} submitOnEnter
               canSubmit={!full && !!name.trim()} missing={full ? capReason("rbds", full) : name.trim() ? null : "Give the RBD a name to save it."}
               note={asNew ? "A separate copy: this diagram stays as it was last saved." : toShare ? "Next: make the link." : "Saved RBDs can be embedded as sub-systems."}
               onClose={onClose} onSubmit={submit}>
      {!cap && <NewCapNotice kind="rbds" hit={full} />}
      <ErrorNotice error={cap || earlier} />
      <Field label="Name">
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      {last && <p className="text-muted sm mb-0">{last}</p>}
    </FormModal>
  );
}
