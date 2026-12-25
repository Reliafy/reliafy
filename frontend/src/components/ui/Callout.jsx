import { forwardRef } from "react";
import "./Callout.css";

// The one box for an error, a warning or a note inside a page or panel
// (docs/design-system/components/Callout.md). A failed load is never a
// callout (that's LoadFailed); a field's error is Field's `error`; a notice for
// the whole app is NoticeBanner.
//
//   tone      "danger" (something failed or can't be done), "warning" (it
//             worked, but read this first) or "info" (a note)
//   title     optional, one line, said first
//   children  what happened, then what to do next
//   actions   optional buttons under the words
//   role      defaults: danger "alert" (announced at once), warning "status"
//             (announced politely), info none. Pass role={null} for a static
//             note that's there when the page opens, or "note".
//   className layout only (margins, grid placement), never colour
//
// The glyph (✕ ! i) says the tone as well as the colour does.
const GLYPH = { danger: "✕", warning: "!", info: "i" };
const ROLE = { danger: "alert", warning: "status", info: undefined };

const Callout = forwardRef(function Callout(
  { tone = "info", title = null, actions = null, role, className = "", children, ...rest },
  ref,
) {
  const t = GLYPH[tone] ? tone : "info";
  const r = role === undefined ? ROLE[t] : role || undefined;
  return (
    <div ref={ref} className={`callout callout-${t}` + (className ? ` ${className}` : "")} role={r} {...rest}>
      <span className="callout-glyph" aria-hidden="true">{GLYPH[t]}</span>
      <div className="callout-body">
        {title && <p className="callout-title">{title}</p>}
        {children}
        {actions && <div className="callout-actions actions items-stretch">{actions}</div>}
      </div>
    </div>
  );
});

export default Callout;

// One line of error text beside the action or control it's about (a button
// that failed, a picker that couldn't list): red, 12 px, the round "!" before
// it, role="alert". Give it an `id` and point the control's aria-describedby at
// it when it belongs to a control. `as="span"` inside a line of text or a flex
// row, `as="ul"` for a list of reasons (each an <li>). It is the same look as
// a Field's error (Field renders one).
//
//   warning   true: the amber line for a value that's allowed but probably not
//             what was meant (role="status"), the same shape
export function InlineError({ id, as: Tag = "p", warning = false, className = "", role, children, ...rest }) {
  if (children == null || children === false || children === "") return null;
  const r = role === undefined ? (warning ? "status" : "alert") : role || undefined;
  return (
    <Tag id={id} className={(warning ? "field-warning" : "field-error") + (className ? ` ${className}` : "")} role={r} {...rest}>
      {children}
    </Tag>
  );
}
