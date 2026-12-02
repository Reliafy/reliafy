import { useRef, useState } from "react";

// What a failed send says: the server's own words, or what to do when there
// was no answer at all (no connection).
export function sendErrorText(err) {
  const msg = err?.message || "";
  return !msg || msg === "Failed to fetch" || /NetworkError|Load failed/i.test(msg)
    ? "Couldn't save. Check your connection and try again." : msg;
}

// A form's send, wherever the form is drawn (a dialog, a panel beside the tree):
// sent once while it's in flight, a refusal kept in the server's words (or what
// to do when there was no answer at all). {busy, error, submit}.
export function useSendOnce(onSubmit, canSubmit = true) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inFlight = useRef(false);
  const submit = async () => {
    if (inFlight.current || !canSubmit) return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      await onSubmit();
    } catch (err) {
      setError(sendErrorText(err));
    }
    // A step that keeps the form open (check, then import) needs the button back.
    inFlight.current = false;
    setBusy(false);
  };
  return { busy, error, submit };
}
