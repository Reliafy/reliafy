import { useEffect, useId, useRef } from "react";
import Modal from "../Modal.jsx";
import { isCapRefusal } from "../../plan.js";
import Button from "./Button.jsx";
import Callout from "./Callout.jsx";
import { formModalFooter } from "./formModalFooter.js";
import { useSendOnce } from "./useSendOnce.js";
import ProPrompt from "./ProPrompt.jsx";

// The one form in a dialog (docs/design-system/components/FormModal.md): a
// Modal with Cancel and the submit button, primary last.
//
//   title        the dialog's heading (its name for a screen reader)
//   submitLabel  the action ("Create", "Save changes"), never "OK"
//   pendingLabel what the button says while the request runs (default "Saving…")
//   onSubmit     returns a promise; a refusal shows in the dialog. Or it returns
//                nothing (a block dialog that edits the diagram in place): done
//                at once, never "Saving…"; a throw still shows in the dialog
//   canSubmit    false greys the submit
//   missing      why it's greyed, naming the field ("Give the product a name to
//                create it."): the footer's note beside the buttons, and the
//                greyed submit's accessible description
//   danger       the submit is destructive (red)
//   onClose      Cancel, ×, Escape and the overlay
//   cancelLabel  what Cancel says (default "Cancel"): "Keep it" where the submit
//                itself cancels something ("Cancel work order")
//   onBack       a step dialog (a wizard): a Back button between Cancel and the
//                submit, waiting while busy; `backLabel` names it ("Back")
//   note         what the submit will do, in the footer's note place when
//                nothing is missing ("Adds 12 failure modes.")
//   submitOnEnter  Enter in a one-line field sends it (a name-and-go dialog)
//   className    the Modal's own class (its width: modal-sm, modal-xl…)
//   start        one quieter action at the footer's start, away from the submit
//                ("Remove the phases", which asks first); or ({busy}) => it
//   children     the fields; or ({busy}) => the fields, to grey them while it saves
//
// Sent once: while it's in flight the submit is disabled and says
// `pendingLabel`, a second click, double-click or Enter sends nothing more, and
// the dialog is `locked` (Escape, × and the overlay don't close it mid-save).
// A refusal shows in one place, a danger Callout (role="alert") under the form,
// just above the footer, in the server's words, or what to do when there was
// no answer at all. A save refused at the Free plan's storage limit says so
// in the same place, with the upgrade link.
export default function FormModal({
  title, submitLabel, pendingLabel = "Saving…", onClose, onSubmit, canSubmit = true, danger = false, missing = null,
  onBack = null, backLabel = "Back", note = null, submitOnEnter = false, className, start = null, cancelLabel = "Cancel",
  children,
}) {
  const { busy, error, failure, submit } = useSendOnce(onSubmit, canSubmit);
  const f = formModalFooter({ busy, canSubmit, missing });
  const noteText = f.why || (!busy && canSubmit ? note : null);
  const showNote = f.showNote || note != null;
  // The greyed submit is described by the note that says why (as Button ties its own reason).
  const noteId = useId();
  const startAction = typeof start === "function" ? start({ busy }) : start;
  // A long form scrolls: the refusal comes into view when it shows.
  const errorRef = useRef(null);
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [error]);
  const onKeyDown = submitOnEnter ? (e) => {
    const t = e.target;
    if (e.key !== "Enter" || e.shiftKey || e.defaultPrevented || e.nativeEvent?.isComposing) return;
    if (t?.tagName !== "INPUT" || /^(checkbox|radio|button|submit|file)$/i.test(t.type || "")) return;
    e.preventDefault();
    submit();
  } : undefined;
  // Together at the end of the footer, with or without a note before them, so they don't move as it comes and goes.
  const buttons = (
    <div className="row">
      <Button variant="secondary" onClick={onClose} disabled={f.cancelDisabled}>{cancelLabel}</Button>
      {onBack && <Button variant="secondary" onClick={onBack} disabled={busy}>{backLabel}</Button>}
      <Button variant={danger ? "danger" : "primary"} onClick={submit} disabled={f.submitDisabled} aria-busy={busy || undefined}
              aria-describedby={f.why && showNote ? noteId : undefined}>{busy ? pendingLabel : submitLabel}</Button>
    </div>
  );
  return (
    <Modal
      title={title}
      locked={busy}
      onClose={onClose}
      className={className}
      footer={showNote || startAction ? (
        <>
          {startAction}
          {showNote && <span id={f.why ? noteId : undefined} className="text-muted sm" role="status">{noteText}</span>}
          {buttons}
        </>
      ) : buttons}
    >
      <div className="rcm-form" onKeyDown={onKeyDown}>{typeof children === "function" ? children({ busy }) : children}</div>
      {error && (isCapRefusal(failure) ? (
        <ProPrompt role="alert" className="mb-0" ref={errorRef}>{failure.message}</ProPrompt>
      ) : <Callout tone="danger" className="mb-0" ref={errorRef}>{error}</Callout>)}
    </Modal>
  );
}
