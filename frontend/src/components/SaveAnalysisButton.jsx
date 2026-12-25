import { useState } from "react";
import { Link } from "react-router-dom";
import FormModal from "./ui/FormModal.jsx";
import { saveStrategyAnalysis } from "../api.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

export const SAVED_EVENT = "reliafy:strategy-analysis-saved";

// "Save analysis" affordance shared by the strategy tools: prompts for a name,
// then persists {kind, inputs} — the server recomputes the results (saved
// analyses are evidence for RCM decisions, so the client never supplies them).
export default function SaveAnalysisButton({ kind, inputs, defaultName }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(defaultName || "");
  // The save belongs to the inputs it was made with: calculated again with others, it isn't saved yet.
  const [saved, setSaved] = useState(null); // { id, of }
  const of = JSON.stringify(inputs);

  // A refusal stays in the dialog (FormModal), the name as typed.
  const onSave = async () => {
    const doc = await saveStrategyAnalysis(name.trim(), kind, inputs);
    setSaved({ id: doc.id, of });
    setOpen(false);
    // The tool's own "Saved …" list below refreshes (SavedOfKind listens).
    window.dispatchEvent(new CustomEvent(SAVED_EVENT, { detail: { kind } }));
  };

  if (saved?.of === of) {
    return (
      <span className="saved-note text-muted sm" role="status">
        <span className="saved-note-tick" aria-hidden="true">✓</span> Saved ·{" "}
        <Link to={`/strategy/analyses/${saved.id}`}>Open analysis</Link>
      </span>
    );
  }

  return (
    <>
      <button className="secondary" onClick={() => { setName(defaultName || ""); setOpen(true); }}>
        Save analysis
      </button>
      {open && (
        <FormModal title="Save this analysis" className="modal-sm" submitLabel="Save" submitOnEnter
                   canSubmit={!!name.trim()} missing={name.trim() ? null : "Give the analysis a name to save it."}
                   onClose={() => setOpen(false)} onSubmit={onSave}>
          <Field label="Name">
            <TextInput value={name} autoFocus onChange={(e) => setName(e.target.value)} />
          </Field>
          <p className="text-muted m-0">
            Saved analyses can be linked as evidence for RCM decisions. The result
            is recomputed on the server from your inputs when saved.
          </p>
        </FormModal>
      )}
    </>
  );
}
