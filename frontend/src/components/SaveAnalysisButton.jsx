import { useState } from "react";
import { Link } from "react-router-dom";
import Modal from "./Modal.jsx";
import { saveStrategyAnalysis } from "../api.js";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

export const SAVED_EVENT = "reliafy:strategy-analysis-saved";

// "Save analysis" affordance shared by the strategy tools: prompts for a name,
// then persists {kind, inputs} — the server recomputes the results (saved
// analyses are evidence for RCM decisions, so the client never supplies them).
export default function SaveAnalysisButton({ kind, inputs, defaultName }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(defaultName || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [savedId, setSavedId] = useState(null);

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      const doc = await saveStrategyAnalysis(name.trim(), kind, inputs);
      setSavedId(doc.id);
      setOpen(false);
      // The tool's own "Saved …" list below refreshes (SavedOfKind listens).
      window.dispatchEvent(new CustomEvent(SAVED_EVENT, { detail: { kind } }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (savedId) {
    return (
      <span className="saved-note text-muted sm" role="status">
        <span className="saved-note-tick" aria-hidden="true">✓</span> Saved ·{" "}
        <Link to={`/strategy/analyses/${savedId}`}>Open analysis</Link>
      </span>
    );
  }

  return (
    <>
      <button className="secondary" onClick={() => { setName(defaultName || ""); setOpen(true); }}>
        Save analysis
      </button>
      {open && (
        <Modal
          title="Save this analysis"
          className="modal-sm"
          onClose={() => setOpen(false)}
          locked={busy}
          footer={
            <div className="row m-0 ml-auto">
              <button className="secondary" onClick={() => setOpen(false)} disabled={busy}>Cancel</button>
              <button onClick={onSave} disabled={busy || !name.trim()}>
                {busy ? "Saving…" : "Save"}
              </button>
            </div>
          }
        >
          <Field label="Name">
            <TextInput value={name} autoFocus onChange={(e) => setName(e.target.value)} />
          </Field>
          <p className="text-muted">
            Saved analyses can be linked as evidence for RCM decisions. The result
            is recomputed on the server from your inputs when saved.
          </p>
          {error && <Callout tone="danger">{error}</Callout>}
        </Modal>
      )}
    </>
  );
}
