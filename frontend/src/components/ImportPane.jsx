import { useEffect, useRef } from "react";
import TablePane from "./TablePane.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { formModalFooter } from "./ui/formModalFooter.js";
import { useSendOnce } from "./ui/useSendOnce.js";
import { hasOpenLayer } from "../fullScreen.js";
import { isCapRefusal } from "../plan.js";
import "./ImportPane.css";
import ProPrompt from "./ui/ProPrompt.jsx";

// A spreadsheet import as work in the table's room (TablePane), not a dialog (Derryn, 3 Dec 2026:
// "table pane, not modals"): the RCM worksheet or maintenance plan in the Explorer, the tree kept
// beside it, and an RBD from Excel in place of the RBD list. Both look and behave alike: the
// heading says what it does and for what ("Import a worksheet · Conveyor C-2"), the steps (file,
// sheet, columns) scroll under it, and the footer is FormModal's (Cancel, Back, the step's action,
// the note or what's missing beside them; one error place above it; a Free-plan refusal as the
// upgrade card). × and Esc close it, asking first once there's something to lose (`dirty`); while
// a step sends, neither does. Focus goes to the heading when it opens. On a phone it takes the
// screen, with ‹ Back.
//
//   title, subject   the heading          phone   it takes the screen
//   dirty            closing asks first (a file chosen, columns matched)
//   step             the step's name: a new step starts at the top
//   submitLabel, pendingLabel, onSubmit, canSubmit, missing, onBack, note   the step, as FormModal's
//   cancelLabel      "Cancel"; "Not now" once the import is in and what's left is optional
export const IMPORT_DISCARD = {
  title: "Discard this import?",
  body: "Nothing from the file has been added yet.",
  confirmLabel: "Discard the import",
  cancelLabel: "Keep importing",
};

export default function ImportPane({
  title, subject, phone = false, dirty = false, step = null, onClose, className = "",
  submitLabel, pendingLabel = "Saving…", onSubmit, canSubmit = true, missing = null, onBack = null, backLabel = "Back", cancelLabel = "Cancel", note = null,
  children,
}) {
  const confirm = useConfirm();
  const { busy, error, failure, submit } = useSendOnce(onSubmit, canSubmit);
  const f = formModalFooter({ busy, canSubmit, missing });
  const noteText = f.why || (!busy && canSubmit ? note : null);
  const showNote = f.showNote || note != null;
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);
  const body = useRef(null);
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
    if (phone) body.current?.closest(".table-pane-phone")?.scrollTo?.(0, 0);
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps
  const errorRef = useRef(null);
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [error]);

  // × or Esc: back to the table or list, asking first when something would be lost.
  const asking = useRef(false);
  const close = async () => {
    if (busy || asking.current) return;
    if (dirty) {
      asking.current = true;
      const ok = await confirm(IMPORT_DISCARD);
      asking.current = false;
      if (!ok) return;
    }
    onClose();
  };
  const closeRef = useRef(close);
  closeRef.current = close;
  // Capture phase, so a list or menu over the pane is still seen before its own Escape takes it away.
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document)) return;
      e.preventDefault();
      closeRef.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  return (
    <TablePane title={title} subject={subject} phone={phone} busy={busy} headingRef={heading} onClose={close}
               className={"import-pane" + (className ? ` ${className}` : "")}>
      <div className="import-pane-body" ref={body}>
        {children}
        {error && (isCapRefusal(failure) ? (
          <ProPrompt role="alert" className="mb-0" ref={errorRef}>{failure.message}</ProPrompt>
        ) : <Callout tone="danger" className="mb-0" ref={errorRef}>{error}</Callout>)}
      </div>
      <div className="import-pane-foot">
        {showNote && <span className="text-muted sm import-pane-note" role="status">{noteText}</span>}
        <div className="import-pane-btns">
          <Button variant="secondary" onClick={close} disabled={f.cancelDisabled}>{cancelLabel}</Button>
          {onBack && <Button variant="secondary" onClick={onBack} disabled={busy}>{backLabel}</Button>}
          <Button variant="primary" onClick={submit} disabled={f.submitDisabled} aria-busy={busy || undefined}>{busy ? pendingLabel : submitLabel}</Button>
        </div>
      </div>
    </TablePane>
  );
}
