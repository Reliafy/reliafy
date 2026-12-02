import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import { ErrorNotice } from "./StorageCap.jsx";
import { isCapRefusal } from "../plan.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// Name and save the current RBD — or (``asNew``) a copy of it under a new id.
// ``initialError``: why a straight save of a named diagram failed (#303) — the
// Error itself, so a save refused at the Free limit shows the upgrade card.
// A refusal at the Free limit (now or on this save) shows that card; any other
// refusal shows in FormModal's one error place.
export default function RbdSaveModal({ initialName, onClose, onSubmit, asNew = false, initialError = null }) {
  const [name, setName] = useState(initialName || "");
  const [cap, setCap] = useState(initialError && isCapRefusal(initialError) ? initialError : null);
  const [earlier, setEarlier] = useState(initialError && !isCapRefusal(initialError) ? initialError : null);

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
    <FormModal title={asNew ? "Save as new RBD" : "Save RBD"} submitLabel={asNew ? "Save as new" : "Save RBD"} submitOnEnter
               canSubmit={!!name.trim()} missing={name.trim() ? null : "Give the RBD a name to save it."}
               note={asNew ? "A separate copy: this diagram stays as it was last saved." : "Saved RBDs can be embedded as sub-systems."}
               onClose={onClose} onSubmit={submit}>
      <ErrorNotice error={cap || earlier} />
      <Field label="Name">
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
    </FormModal>
  );
}
