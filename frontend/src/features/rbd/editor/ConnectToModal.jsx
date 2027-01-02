// The RBD editor's "Connect to › Another block…" dialog.
import { useState } from "react";
import Select from "../../../components/Select.jsx";
import FormModal from "../../../components/ui/FormModal.jsx";
import Field from "../../../components/ui/Field.jsx";

// Connect to › Another block… (more blocks than fit in the menu): the block
// to draw a line to, picked from a searchable list.
export default function ConnectToModal({ from, targets, onClose, onConnect }) {
  const [target, setTarget] = useState("");
  return (
    <FormModal title={`Connect ${from} to`} submitLabel="Connect" canSubmit={!!target}
               missing={target ? null : "Choose the block to connect to."}
               onClose={onClose} onSubmit={() => { onConnect(target); }}>
      <Field label="Block">
        <Select options={targets.map((t) => ({ value: t.id, label: t.label }))} value={target} onChange={setTarget}
                placeholder="Choose a block" searchable autoFocus />
      </Field>
    </FormModal>
  );
}
