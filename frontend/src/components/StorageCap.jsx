import { forwardRef, useEffect, useState } from "react";
import { getBilling } from "../api.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import Button from "./ui/Button.jsx";
import { isRetryable, plainLoadError } from "./loadFailed.js";
import { errorText, isCapRefusal, storageCapReached } from "../plan.js";

// A list page's note when the Free plan's storage limit for ``kind`` is used
// up: what the limit is, that Pro removes it, and the Pro link (ProPrompt). ``one`` and
// ``many`` name the item ("saved reliability prediction"). ``refreshKey``
// re-reads the count (after a delete). Shows nothing on Pro or self-hosted.
export function StorageCapNotice({ kind, one, many, refreshKey = 0 }) {
  const config = useAppConfig();
  const [hit, setHit] = useState(null);
  useEffect(() => {
    if (!config.billing) return undefined;
    let alive = true;
    getBilling().then((b) => { if (alive) setHit(storageCapReached(b, kind)); }).catch(() => {});
    return () => { alive = false; };
  }, [config.billing, kind, refreshKey]);
  if (!hit) return null;
  return (
    <ProPrompt>
      You've reached the free-plan limit of {hit.cap} {hit.cap === 1 ? one : many}. Pro has unlimited{" "}
      {many.replace(/^saved /, "")}, or delete one you no longer need to save another. Shared samples don't count.
    </ProPrompt>
  );
}

// A refused save past the cap (the server's 402 ``code: "cap"``): its message
// as a ProPrompt (role="alert"). Anything else renders nothing. ``className``
// is for layout; a ``ref`` reaches the box (to scroll it into view).
export const CapRefusal = forwardRef(function CapRefusal({ error, className = "" }, ref) {
  if (!isCapRefusal(error)) return null;
  return <ProPrompt ref={ref} role="alert" className={className}>{error.message}</ProPrompt>;
});

// A page's or dialog's error that turns a refused save past the cap into the
// upgrade card (CapRefusal) and shows anything else as a danger Callout, or as
// one line of InlineError with ``inline`` (beside the button that failed).
// ``error`` is an Error (keep the object: its ``code`` says which) or a
// string; ``className`` and ``style`` are for layout only. ``onRetry`` (a fit, a run): when the
// request never got an answer or the server failed ("Failed to fetch", a 500), the plain words
// plainLoadError gives and a Try again button that runs it again (greyed while ``busy``); a refusal
// the server wrote for people is shown as it is, with no Try again (SWR-J08).
export function ErrorNotice({ error, inline = false, className = "", style, onRetry = null, busy = false }) {
  if (!error) return null;
  if (isCapRefusal(error)) return <CapRefusal error={error} />;
  if (onRetry && isRetryable(error)) {
    return (
      <Callout tone="danger" className={className} style={style}
               actions={<Button variant="secondary" onClick={onRetry} disabled={busy}>Try again</Button>}>
        {plainLoadError(error)}
      </Callout>
    );
  }
  if (inline) return <InlineError className={className} style={style}>{errorText(error)}</InlineError>;
  return <Callout tone="danger" className={className} style={style}>{errorText(error)}</Callout>;
}
