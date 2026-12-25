import { useEffect, useId, useState } from "react";
import { holdTip } from "../../openTips.js";

// The one "?" tip (docs/design-system/components/Tip.md): a few words of
// guidance behind a small "?" disc beside a heading, shown on press (so it
// works on a phone and from the keyboard, where a hover title doesn't), as a
// help line under the heading, until it's pressed again or Escape is. `Section` and `Panel.Section` both draw it from
// here, so it looks and behaves the same everywhere.
//
//   const tip = useTip();
//   <TipButton tip="…" about="Failure modes" state={tip} />   // in the heading row
//   <TipText tip="…" state={tip} className="psec-tipText" />  // under it
export function useTip() {
  const [open, setOpen] = useState(false);
  const id = useId();
  useEffect(() => (open ? holdTip(id, () => setOpen(false)) : undefined), [open, id]);
  return { open, id, toggle: () => setOpen((o) => !o) };
}

// The disc. `about` names what the tip is about ("About failure modes" to a
// screen reader); the tip itself is also its hover title.
export function TipButton({ tip, about, state }) {
  return (
    <button type="button" className="ghost sm tip-btn" aria-expanded={state.open} aria-controls={state.id}
            aria-label={`About ${String(about).toLowerCase()}`} title={tip} onClick={state.toggle}>
      ?
    </button>
  );
}

// The words, while open. `className` places it in its context (layout only).
export function TipText({ tip, state, className = "" }) {
  if (!state.open) return null;
  return <p id={state.id} className={"field-help tip-text" + (className ? ` ${className}` : "")}>{tip}</p>;
}
