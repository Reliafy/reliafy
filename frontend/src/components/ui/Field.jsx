import { Children, cloneElement, createContext, isValidElement, useContext, useEffect, useId, useRef, useState } from "react";
import { InlineError } from "./Callout.jsx";

// A form field (#UI): the label, an "optional" marker beside it, a slot at the
// label's right end (a character counter, or "✓ Saved" for 2 s after a save),
// the control, then one line under it: an error (red, with a round "!" and
// role="alert") or else the help. Never both.
//
//   label     the words over the control (the control's accessible name)
//   optional  true: "optional" beside the label, quieter, not in brackets (and
//             not part of the control's name)
//   help      one line of help (12 px, muted), wired to the control
//   error     the reason a value isn't kept; the control is marked invalid
//   count     a node at the label's end (e.g. <CharCount>), aria-hidden
//   saved     a number that changes on each save: "✓ Saved" shows for 2 s
//   as        "div" (default) or "fieldset" for a group (comparator + value + unit)
//   title     a tooltip on the whole field (label and control)
//   size      "md" (default) or "compact": a dense panel's field (an RBD block, a settings
//             rail). The label stays above; the control is control-sm (28 px) and the label,
//             gap and help tighten to match. TextInput, TextArea, Select and QuantityInput
//             inside it take the size from the field.
//
// The control is the child. TextInput, TextArea and Select read the field's
// ids from context; a bare <input>, <select> or <textarea> child gets them
// cloned on. Anything else (a group) uses useField() itself.
const FieldContext = createContext(null);
export const useField = () => useContext(FieldContext);

export function SavedMark({ saved }) {
  const [show, setShow] = useState(false);
  const first = useRef(saved);
  useEffect(() => {
    if (!saved || saved === first.current) return undefined;
    setShow(true);
    const t = setTimeout(() => setShow(false), 2000);
    return () => clearTimeout(t);
  }, [saved]);
  return show ? <span className="field-saved" role="status">✓ Saved</span> : null;
}

const NATIVE = new Set(["input", "select", "textarea"]);

export default function Field({
  label, optional = false, help = null, error = null, count = null, saved = 0, as = "div", className = "", id: forced, children, labelHidden = false, size = "md", title,
}) {
  const auto = useId();
  const id = forced || `f${auto}`;
  const helpId = `${id}-help`;
  const describedBy = error || help ? helpId : undefined;
  // A group (fieldset) names its controls itself: they don't take its id.
  const compact = size === "compact";
  const ctx = { id: as === "fieldset" ? undefined : id, describedBy, invalid: !!error, size: compact ? "compact" : "md" };
  const kids = Children.map(children, (c) => (isValidElement(c) && typeof c.type === "string" && NATIVE.has(c.type)
    ? cloneElement(c, {
      id: c.props.id || ctx.id,
      "aria-describedby": c.props["aria-describedby"] || describedBy,
      "aria-invalid": c.props["aria-invalid"] ?? (error ? "true" : undefined),
      ...(compact && c.props.className?.split(" ").includes("ctl") ? { className: `${c.props.className} ctl-sm` } : {}),
    })
    : c));
  const Tag = as === "fieldset" ? "fieldset" : "div";
  const Label = as === "fieldset" ? "legend" : "label";
  return (
    <FieldContext.Provider value={ctx}>
      {/* A group takes its name from its label (the legend sits inside the head, so it's named by id). */}
      <Tag className={"field" + (compact ? " field-compact" : "") + (error ? " has-error" : "") + (className ? ` ${className}` : "")}
           aria-labelledby={as === "fieldset" ? `${id}-label` : undefined} title={title}>
        <span className={"field-head" + (labelHidden ? " sr-only" : "")}>
          <span className="field-name">
            <Label className="field-label" id={as === "fieldset" ? `${id}-label` : undefined} htmlFor={as === "fieldset" ? undefined : id}>{label}</Label>
            {/* Beside the label, not in it: the control's name stays the label's words. */}
            {optional && <span className="field-opt">optional</span>}
          </span>
          {/* Always there, so "✓ Saved" can show on the first save too. */}
          <span className="field-aside">
            <SavedMark saved={saved} />
            {count && <span aria-hidden="true">{count}</span>}
          </span>
        </span>
        {kids}
        {error ? (
          <InlineError id={helpId}>{error}</InlineError>
        ) : help ? (
          <p id={helpId} className="field-help">{help}</p>
        ) : null}
      </Tag>
    </FieldContext.Provider>
  );
}
