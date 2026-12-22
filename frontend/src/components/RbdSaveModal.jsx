import { useEffect, useState } from "react";
import { getBilling, getWorkspace } from "../api.js";
import FormModal from "./ui/FormModal.jsx";
import { ErrorNotice, NewCapNotice, useCapReached } from "./StorageCap.jsx";
import { capReason, isCapRefusal, lastPlaceNote } from "../plan.js";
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

  // The Free plan's last place, said before it's taken. Not read: the dialog stands without it.
  const [last, setLast] = useState(null);
  useEffect(() => {
    if (getWorkspace() !== "personal") return undefined; // a team's has no limits
    let live = true;
    getBilling().then((b) => live && setLast(lastPlaceNote(b, "rbds"))).catch(() => {});
    return () => { live = false; };
  }, []);

  const full = useCapReached("rbds"); // no place left for it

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
               canSubmit={!full && !!name.trim()} missing={full ? capReason("rbds", full) : name.trim() ? null : "Give the RBD a name to save it."}
               note={asNew ? "A separate copy: this diagram stays as it was last saved." : "Saved RBDs can be embedded as sub-systems."}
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
