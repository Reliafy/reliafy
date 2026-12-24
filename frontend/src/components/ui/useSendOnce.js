import { useRef, useState } from "react";
import { asOneSave } from "../../approvalAsk.js";

// What a failed send says: the server's own words, or what to do when there
// was no answer at all (no connection).
export function sendErrorText(err) {
  if (err?.cancelled) return null; // closed without saving (taskImpact.js Cancelled): nothing to say
  const msg = err?.message || "";
  return !msg || msg === "Failed to fetch" || /NetworkError|Load failed/i.test(msg)
    ? "Couldn't save. Check your connection and try again." : msg;
}

// A form's send, wherever the form is drawn (a dialog, a panel beside the tree):
// sent once while it's in flight, a refusal kept in the server's words (or what
// to do when there was no answer at all). {busy, error, failure, submit}:
// `failure` is the refusal itself (its `code` says a Free plan limit, say).
// All it sends is one save, for a change that needs approval (approvalAsk.js).
// `onSubmit` may also be synchronous (no promise): then it's never busy.
// One that resolves to a function has it called once the save is over, and not
// when it went for approval instead: "Saved", closing, what to offer next.
export function useSendOnce(onSubmit, canSubmit = true) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [failure, setFailure] = useState(null);
  const inFlight = useRef(false);
  const submit = async () => {
    if (inFlight.current || !canSubmit) return;
    setError(null);
    setFailure(null);
    // A submit that edits in place (a block dialog's Apply) returns no promise:
    // it's done at once, with no busy wording; one that throws shows its words.
    let result;
    try {
      result = asOneSave(onSubmit);
    } catch (err) {
      setError(sendErrorText(err));
      setFailure(err || null);
      return;
    }
    if (!result || typeof result.then !== "function") return;
    inFlight.current = true;
    setBusy(true);
    try {
      const after = await result;
      if (typeof after === "function") after();
    } catch (err) {
      setError(sendErrorText(err));
      setFailure(err || null);
    }
    // A step that keeps the form open (check, then import) needs the button back.
    inFlight.current = false;
    setBusy(false);
  };
  return { busy, error, failure, submit };
}
