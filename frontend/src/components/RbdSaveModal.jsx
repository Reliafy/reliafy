import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import Button from "./ui/Button.jsx";
import { CapDialog, ErrorNotice, LastPlaceNote, NewCapNotice, usePlaces } from "./StorageCap.jsx";
import { isCapRefusal } from "../plan.js";
import { RBD_PICTURE_EVENT } from "../rbdBuilderOps.js";
import { RBDS_PATH } from "../navigation.js";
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

  const title = asNew ? "Save as new RBD" : toShare ? "Save the RBD to share it" : "Save RBD";
  if (full) {
    // The picture needs no saving, and is drawn from the canvas behind this.
    const picture = () => { onClose(); window.dispatchEvent(new CustomEvent(RBD_PICTURE_EVENT, { detail: "png" })); };
    return (
      <CapDialog title={title} onClose={onClose} closeLabel="Keep working"
                 list={full.viewOnly ? null : { to: RBDS_PATH, label: "Open your RBDs to delete one" }}
                 actions={<Button variant="secondary" onClick={picture}>Download picture</Button>}>
        <NewCapNotice kind="rbds" hit={full} can="draw one and calculate it here" />
      </CapDialog>
    );
  }
  return (
    <FormModal title={title} className="modal-sm" submitLabel={asNew ? "Save as new" : toShare ? "Save and share" : "Save RBD"} submitOnEnter
               canSubmit={!!name.trim()} missing={name.trim() ? null : "Give the RBD a name to save it."}
               note={asNew ? "A separate copy: this diagram stays as it was last saved." : toShare ? "Next: make the link." : "Saved RBDs can be embedded as sub-systems."}
               onClose={onClose} onSubmit={submit}>
      {!cap && <NewCapNotice kind="rbds" hit={null} />}
      {!cap && <LastPlaceNote last={last} />}
      <ErrorNotice error={cap || earlier} />
      <Field label="Name">
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
    </FormModal>
  );
}
