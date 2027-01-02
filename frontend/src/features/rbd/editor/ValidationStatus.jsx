// The RBD toolbar's check: the diagram's validation as a chip that opens the full list.
import { useCallback, useRef, useState } from "react";
import useMenuDismiss from "../../../components/useMenuDismiss.js";
import ValidationPanel, { emptyStatus } from "../../../components/RbdValidation.jsx";
import { modelsToAdd } from "../../../rbdReadiness.js";
import { Caret } from "./icons.jsx";
import { useKeepOnScreen } from "./ToolbarMenu.jsx";

// Validation runs by itself a moment after each change (#314): the toolbar shows its answer as
// a chip, "✓ Valid", "+ 1 model to add", "! 1 warning" or "✕ 2 problems", toned by the worst item, that opens the
// full check. It never stops a save: a half-built diagram saves as it is and the chip says
// what's left to do.
export default function ValidationStatus({ validation, stale, validating, onValidate, onOpenBlock = null, onMakeRepeat = null,
                           onSeparate = null, onAllNeeded = null }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useMenuDismiss(open, close, ref);
  const popRef = useRef(null);
  useKeepOnScreen(open, popRef);

  if (validating || !validation || stale) {
    return (
      <span className="rbd-valid-toggle is-checking" role="status" title="Checking the diagram after your change">
        <span className="rbd-valid-icon" aria-hidden="true">…</span>
        <span className="rbd-valid-text">Checking…</span>
      </span>
    );
  }
  const errors = validation.errors?.length || 0;
  const warnings = validation.warnings?.length || 0;
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const toAdd = modelsToAdd(validation);
  // [tone, icon, words, the count that stays beside the icon on a phone, the accessible name]
  const [tone, icon, text, count, name] = validation.empty
    ? ["todo", emptyStatus(validation).icon, emptyStatus(validation).text, null, emptyStatus(validation).text]
    : toAdd
    ? ["todo", "+", `${plural(toAdd, "model")} to add`, toAdd, `${plural(toAdd, "model")} to add`]
    : !validation.valid
    ? ["bad", "✕", errors ? plural(errors, "problem") : "Not valid", errors || null, errors ? plural(errors, "problem") : "Diagram not valid"]
    : warnings
    ? ["caveat", "!", plural(warnings, "warning"), warnings, plural(warnings, "warning")]
    : ["ok", "✓", "Valid", null, "Diagram valid"];
  return (
    <div className="ovm rbd-tb-menu rbd-valid-menu" ref={ref}>
      <button
        type="button"
        className={`rbd-valid-toggle is-${tone}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={name}
        title={`${name}: click for the list`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="rbd-valid-icon" aria-hidden="true">{icon}</span>
        {count != null ? (
          <>
            <span className="rbd-valid-count" aria-hidden="true">{count}</span>
            <span className="rbd-valid-text" aria-hidden="true">{text.replace(/^\d+/, "")}</span>
          </>
        ) : (
          <span className="rbd-valid-text" aria-hidden="true">{text}</span>
        )}
        <span className="rbd-tb-caret"><Caret /></span>
      </button>
      <div className="ovm-menu rbd-valid-pop" hidden={!open} ref={popRef}>
        <ValidationPanel validation={validation} stale={false} onMakeRepeat={onMakeRepeat} onSeparate={onSeparate} onAllNeeded={onAllNeeded}
          onOpenBlock={onOpenBlock ? (id) => { setOpen(false); onOpenBlock(id); } : null} />
        <button type="button" className="secondary sm" onClick={() => onValidate()}>
          Check again
        </button>
      </div>
    </div>
  );
}
