import Modal from "../Modal.jsx";
import Button from "./Button.jsx";
import Callout from "./Callout.jsx";
import { formModalFooter } from "./formModalFooter.js";
import { useSendOnce } from "./useSendOnce.js";

// The one form in a dialog (docs/design-system/components/FormModal.md): a
// Modal with Cancel and the submit button, primary last.
//
//   title        the dialog's heading (its name for a screen reader)
//   submitLabel  the action ("Create", "Save changes"), never "OK"
//   pendingLabel what the button says while the request runs (default "Saving…")
//   onSubmit     returns a promise; a refusal shows in the dialog
//   canSubmit    false greys the submit
//   missing      why it's greyed, naming the field ("Give the product a name to
//                create it."): the footer's note and the button's tooltip
//   danger       the submit is destructive (red)
//   onClose      Cancel, ×, Escape and the overlay
//
// Sent once: while it's in flight the submit is disabled and says
// `pendingLabel`, a second click, double-click or Enter sends nothing more, and
// the dialog is `locked` (Escape, × and the overlay don't close it mid-save).
// A refusal shows in one place, a danger Callout (role="alert") under the form,
// just above the footer, in the server's words, or what to do when there was
// no answer at all.
export default function FormModal({ title, submitLabel, pendingLabel = "Saving…", onClose, onSubmit, canSubmit = true, danger = false, missing = null, children }) {
  const { busy, error, submit } = useSendOnce(onSubmit, canSubmit);
  const f = formModalFooter({ busy, canSubmit, missing });
  const buttons = (
    <>
      <Button variant="secondary" onClick={onClose} disabled={f.cancelDisabled}>Cancel</Button>
      <Button variant={danger ? "danger" : "primary"} onClick={submit} disabled={f.submitDisabled} aria-busy={busy || undefined}
              title={f.why || undefined}>{busy ? pendingLabel : submitLabel}</Button>
    </>
  );
  return (
    <Modal
      title={title}
      locked={busy}
      onClose={onClose}
      footer={f.showNote ? (
        <>
          <span className="text-muted sm" role="status">{f.why}</span>
          <div className="row">{buttons}</div>
        </>
      ) : buttons}
    >
      <div className="rcm-form">{children}</div>
      {error && <Callout tone="danger" className="mb-0">{error}</Callout>}
    </Modal>
  );
}
