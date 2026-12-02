import { useState } from "react";
import Modal from "./Modal.jsx";
import Panel from "./Panel.jsx";
import "./LifeModelModal.css";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// How many identical units a Series or Parallel block stands for: asked when the block is added
// (``initial.mode === "add"``) and from the block's Set count (n)… The same field is in the
// block's own dialog (LifeModelModal, CountField).
export const countWords = (kind) => (kind === "series"
  ? "All of them must work: the block fails at the first unit to fail."
  : "Any one of them working is enough: the block fails when the last unit fails.");

export function countError(value) {
  const num = Number(value);
  return Number.isInteger(num) && num >= 1 && num <= 1000 ? null : "Enter a whole number of units, 1 or more.";
}

// The "Identical units (n)" field, shared by this dialog and the block's.
export function CountField({ kind, value, onChange, autoFocus = false }) {
  const error = String(value).trim() === "" ? null : countError(value);
  return (
    <Field label="Identical units (n)" size="compact" help={countWords(kind)} error={error}>
      <TextInput type="number" inputMode="numeric" min="1" step="1" value={value} autoFocus={autoFocus}
                 onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

export default function CountModal({ initial, onClose, onSubmit }) {
  const [n, setN] = useState(String(initial?.n ?? 2));
  const valid = !countError(n);
  const adding = initial?.mode === "add";
  const kindName = initial?.kind === "series" ? "Series" : "Parallel";

  const footer = (
    <>
      <span className="text-muted sm">Change it later in the block's dialog.</span>
      <div className="row m-0">
        <button className="secondary" onClick={onClose}>Cancel</button>
        <button onClick={() => valid && onSubmit({ n: Number(n) })} disabled={!valid}>
          {adding ? "Add block" : "Set count"}
        </button>
      </div>
    </>
  );

  return (
    <Modal title={adding ? `Add a ${kindName.toLowerCase()} block (n identical units)` : `${initial?.label || kindName} — count`}
           onClose={onClose} footer={footer} className="rbd-block-dlg">
      <Panel.Section>
        <form onSubmit={(e) => { e.preventDefault(); if (valid) onSubmit({ n: Number(n) }); }}>
          <CountField kind={initial?.kind} value={n} onChange={setN} autoFocus />
        </form>
      </Panel.Section>
    </Modal>
  );
}
