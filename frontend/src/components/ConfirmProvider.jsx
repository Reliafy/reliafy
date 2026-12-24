import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { portalHost } from "../fullScreen.js";
import { buttonClass } from "./ui/Button.jsx";
import { asOneSave } from "../approvalAsk.js";
import { confirmDetails, normaliseConfirm, normalisePrompt, saveErrorText } from "../confirm.js";
import { SHORT_TEXT, charCount } from "../maintenanceText.js";
import { useBackdropClose } from "./backdropClose.js";
import { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Loading from "./ui/Loading.jsx";
import IconButton from "./ui/IconButton.jsx";
import { CloseIcon } from "./icons.jsx";

// The app's own confirm dialog (replaces window.confirm and window.prompt).
// Mounted once near the root; any component asks with
//   const confirm = useConfirm();
//   if (!(await confirm({ title, body, confirmLabel: "Delete diagram" }))) return;
// which resolves true only when the person presses the action button, or, for
// a name to type,
//   const ask = useAskText();
//   const name = changedText(await ask(renamePrompt({ kind: "dataset", name })), name);
// which resolves to the text typed, or null when cancelled.
//
// With `run` (and `pendingLabel`, e.g. "Adding…"), the dialog does the work
// itself: pressing the button calls run(text) (or run() for a confirm), and
// the dialog stays open, the button disabled and saying pendingLabel, until it
// settles. It resolves to what run returned; if run throws, the error shows in
// the dialog, with the text as typed, to try again or cancel. Either way the
// dialog answers once: a second click, double-click or Enter does nothing.
//
// What goes with it, under the sentence: `lines` (one each, counts in words),
// a quiet `note`, an amber `warning`. When the server has to be asked first (a
// dry run), `load` (and `loadingLabel`) fills those in once the dialog is open;
// `blocked` in its answer, or a refusal, keeps the button greyed with the reason.
// `also` adds details the answer doesn't need, when they come: the button never waits for them.
// `typeToConfirm` ({label, value}): the button waits for the name typed exactly.
// `other` ({label, value}): a third button, the way that loses nothing ("Save…"); the dialog
// resolves to its value.
const ConfirmContext = createContext(null);

export function useConfirm() {
  const ctx = useContext(ConfirmContext);
  if (!ctx) throw new Error("useConfirm needs a <ConfirmProvider> above it.");
  return ctx.confirm;
}

export function useAskText() {
  const ctx = useContext(ConfirmContext);
  if (!ctx) throw new Error("useAskText needs a <ConfirmProvider> above it.");
  return ctx.askText;
}

export function ConfirmProvider({ children }) {
  const [request, setRequest] = useState(null);
  const queue = useRef([]);
  const nextId = useRef(0);

  const enqueue = useCallback((req) => new Promise((resolve) => {
    nextId.current += 1;
    queue.current.push({ ...req, id: nextId.current, resolve });
    setRequest((current) => current || queue.current[0]);
  }), []);

  const confirm = useCallback((opts) => {
    const req = normaliseConfirm(opts);
    return enqueue(req);
  }, [enqueue]);

  const askText = useCallback((opts) => {
    const req = normalisePrompt(opts);
    return enqueue({ ...req, input: true });
  }, [enqueue]);

  const settle = useCallback((answer) => {
    const done = queue.current.shift();
    done?.resolve(answer);
    setRequest(queue.current[0] || null);
  }, []);

  const value = useMemo(() => ({ confirm, askText }), [confirm, askText]);

  return (
    <ConfirmContext.Provider value={value}>
      {children}
      {request && <ConfirmDialog key={request.id} request={request} onAnswer={settle} />}
    </ConfirmContext.Provider>
  );
}

const FOCUSABLE = 'button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

function ConfirmDialog({ request: asked, onAnswer }) {
  const id = useId();
  const box = useRef(null);
  const cancelBtn = useRef(null);
  const inputRef = useRef(null);
  const asking = !!asked.input;
  const [text, setText] = useState(asking ? asked.value : "");
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  // A dry run first: its details, or why it couldn't be read.
  const [loaded, setLoaded] = useState(asked.load ? null : {});
  const [loadFailed, setLoadFailed] = useState(null);
  const [added, setAdded] = useState(null); // what `also` found, once it's in
  const request = { ...asked, ...loaded, ...added };
  const answered = useRef(false); // set at once, before React draws the dialog again
  const cancel = useCallback(() => {
    if (answered.current) return;
    answered.current = true;
    onAnswer(asking ? null : false);
  }, [onAnswer, asking]);
  // The backdrop cancels only when the press and the release are both on it (a drag that
  // began in the box, selecting its text, and ended outside must not).
  const backdrop = useBackdropClose(cancel);
  // A box with a soft limit (a function's text): its counter.
  const limit = asking ? request.limit : null;
  const count = limit ? charCount(text, { max: limit.max, before: limit.before }) : null;
  const typeTo = request.typeToConfirm;
  const canGo = (!asking || text.trim() !== "") && !count?.blocked && !!loaded && !loadFailed && !request.blocked
    && (!typeTo || typed === typeTo.value);

  useEffect(() => {
    if (!asked.load) return undefined;
    let live = true;
    Promise.resolve().then(() => asked.load())
      .then((d) => { if (live) setLoaded(confirmDetails(d || {})); })
      .catch((err) => { if (live) setLoadFailed(saveErrorText(err, { what: "check what goes with it", offline: navigator.onLine === false })); });
    return () => { live = false; };
  }, [asked]);

  useEffect(() => {
    if (!asked.also) return undefined;
    let live = true;
    Promise.resolve().then(() => asked.also()).then((d) => { if (live) setAdded(confirmDetails(d || {})); }).catch(() => {});
    return () => { live = false; };
  }, [asked]);

  useEffect(() => {
    const before = document.activeElement;
    // Focus starts on the safe choice, or in the box with its text selected.
    if (inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    } else {
      cancelBtn.current?.focus();
    }
    // Capture on window so an Escape here doesn't also close a dialog
    // underneath (Modal listens on document).
    const onKey = (e) => {
      // A dialog opened over this one (what it does needs approval) has the keyboard.
      if (document.activeElement?.closest?.(".overlay") && !box.current?.contains(document.activeElement)) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        cancel();
      } else if (e.key === "Tab" && box.current) {
        const items = [...box.current.querySelectorAll(FOCUSABLE)];
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (!box.current.contains(document.activeElement)) {
          e.preventDefault();
          first.focus();
        } else if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (before && typeof before.focus === "function" && document.contains(before)) before.focus();
    };
  }, [cancel]);

  const onSubmit = async (e) => {
    e.preventDefault();
    if (!canGo || answered.current) return;
    answered.current = true;
    const answer = asking ? text.trim() : true;
    if (!request.run) {
      onAnswer(answer);
      return;
    }
    setBusy(true);
    setFailed(null);
    try {
      const out = await asOneSave(() => request.run(asking ? answer : undefined));
      onAnswer(out);
    } catch (err) {
      // It went for approval, and the dialog over this one says so: nothing was done.
      if (err?.sentForApproval) {
        onAnswer(asking ? null : false);
        return;
      }
      answered.current = false;
      setBusy(false);
      setFailed(saveErrorText(err, { what: request.failedWhat, offline: navigator.onLine === false }));
    }
  };

  const details = !!(request.lines?.length || request.note || request.warning || request.blocked);
  const hasBody = request.body || asking || details || typeTo || (asked.load && !loaded) || loadFailed || failed;
  const describedBy = [request.body && `${id}-body`, details && `${id}-details`].filter(Boolean).join(" ") || undefined;

  return createPortal(
    <div className="overlay confirm-overlay" {...backdrop}>
      <form
        ref={box}
        className="modal modal-sm confirm-dialog"
        role={asking ? "dialog" : "alertdialog"}
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={describedBy}
        aria-busy={(asked.load && !loaded && !loadFailed) || undefined}
        onClick={(e) => e.stopPropagation()}
        onSubmit={onSubmit}
        noValidate
      >
        <div className="modal-head">
          <h3 id={`${id}-title`}>{request.title}</h3>
          {/* A form like the others (Modal.jsx); a question is answered with its buttons. */}
          {asking && <IconButton className="modal-close" onClick={cancel} disabled={busy} label="Close"><CloseIcon /></IconButton>}
        </div>
        {hasBody && (
          <div className="modal-body">
            {request.body && <p id={`${id}-body`} className="confirm-body">{request.body}</p>}
            {asked.load && !loaded && !loadFailed && <Loading inline as="p" label={request.loadingLabel} />}
            {details && (
              <div id={`${id}-details`} className="confirm-details" data-testid="confirm-details">
                {request.lines?.length > 0 && <ul className="confirm-list">{request.lines.map((l) => <li key={l}>{l}</li>)}</ul>}
                {request.blocked && <InlineError warning role="alert">{request.blocked}</InlineError>}
                {request.warning && <InlineError warning role="note">{request.warning}</InlineError>}
                {request.note && <p className="confirm-note text-muted sm">{request.note}</p>}
              </div>
            )}
            {asking && (
              <Field label={request.label} className="confirm-field">
                <TextInput
                  ref={inputRef}
                  value={text}
                  maxLength={limit ? limit.max : SHORT_TEXT}
                  autoComplete="off"
                  spellCheck="false"
                  readOnly={busy}
                  aria-invalid={failed || count?.over ? "true" : undefined}
                  aria-describedby={count ? `${id}-count${limit.nudge ? ` ${id}-nudge` : ""}` : undefined}
                  onChange={(e) => setText(e.target.value)}
                />
              </Field>
            )}
            {typeTo && (
              <Field label={typeTo.label} className="confirm-field">
                <TextInput value={typed} autoComplete="off" spellCheck="false" readOnly={busy}
                           onChange={(e) => setTyped(e.target.value)} />
              </Field>
            )}
            {count && (
              <div className="confirm-count-row">
                {limit.nudge && <span id={`${id}-nudge`} className="confirm-nudge">{limit.nudge}</span>}
                <span id={`${id}-count`} className={"char-count" + (count.tone ? ` ${count.tone}` : "")}
                      aria-label={`${count.n} of ${count.max} characters`}>{count.text}</span>
              </div>
            )}
            {count?.over && <InlineError className="mt-2">{count.message}</InlineError>}
            {loadFailed && <InlineError className="mt-2">{loadFailed}</InlineError>}
            {failed && <InlineError className="mt-2">{failed}</InlineError>}
          </div>
        )}
        <div className="modal-foot">
          <div className="row confirm-actions">
            <button type="button" ref={cancelBtn} className={buttonClass("secondary")} onClick={cancel} disabled={busy}>
              {request.cancelLabel}
            </button>
            <button
              type="submit"
              className={buttonClass(request.destructive ? "danger" : "primary") || undefined}
              disabled={!canGo || busy}
              aria-busy={busy || undefined}
            >
              {busy ? request.pendingLabel : request.confirmLabel}
            </button>
            {request.other && (
              <button type="button" className={buttonClass("primary") || undefined} disabled={busy} onClick={() => {
                if (answered.current) return;
                answered.current = true;
                onAnswer(request.other.value);
              }}>
                {request.other.label}
              </button>
            )}
          </div>
        </div>
      </form>
    </div>,
    portalHost()
  );
}
