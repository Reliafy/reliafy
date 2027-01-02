import Modal from "./Modal.jsx";
import { InlineError } from "./ui/Callout.jsx";

// "Use this model": what a model can be used for, each with a line on what you get there. The same dialog for a
// non-repairable model (ModelNextSteps, which opens other tools) and a repairable one (RepairableNextSteps, which
// opens the views of its own Plan ahead tab).
//
//   steps    [{ id, label, what }], in the order offered
//   intro    one line above them
//   busy     the id of the step being opened, or null
//   note, error   a line under them
export default function UseModelDialog({ steps, intro, busy = null, note = null, error = null, onPick, onClose }) {
  return (
    <Modal title="Use this model" className="modal-sm use-model-modal" onClose={onClose} locked={!!busy}>
      <p className="text-muted use-model-intro">{intro}</p>
      <ul className="use-model-list">
        {steps.map((s) => (
          <li key={s.id}>
            <button type="button" className="use-model-step" onClick={() => onPick(s.id)} disabled={!!busy}>
              <span className="use-model-step-name">
                {busy === s.id ? "Opening…" : s.label}
                <span aria-hidden="true"> ›</span>
              </span>
              <span className="use-model-step-what text-muted sm">{s.what}</span>
            </button>
          </li>
        ))}
      </ul>
      {note && <p className="text-muted xs use-model-note">{note}</p>}
      {error && <InlineError className="use-model-note">{error}</InlineError>}
    </Modal>
  );
}
