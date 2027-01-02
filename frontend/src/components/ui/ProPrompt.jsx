import { forwardRef } from "react";
import { Link } from "react-router-dom";
import Callout from "./Callout.jsx";
import "./ProPrompt.css";

// The one way to tell someone without Pro what Pro adds here, and where to see
// it (docs/design-system/components/ProPrompt.md). Never the warning colour:
// needing Pro isn't a fault. `proPromptGuard.test.js` fails on an upgrade link
// or "Upgrade to Pro" anywhere else in the app.

// The Pro mark itself: the violet "Pro" pill. ProTag (components/ProTag.jsx)
// draws it beside a Pro-only action; ProPrompt puts it first.
export function ProMark() {
  return <span className="pro-tag" title="Part of Pro">Pro</span>;
}

// Where every upgrade link goes, and what it says.
export const PRO_HREF = "/billing";
export const PRO_LINK_LABEL = "See what Pro adds";

// The link on its own, for the few places a box would be too much (a muted
// note under a result, a dialog's footer, the plan card in Settings):
//   look      "text" (an inline link, the default), "secondary" or "primary"
//             (the link drawn as that button, for a footer or an action row)
//   onClick   runs as well as the navigation (a dialog closing itself)
//   children  the words, when the sentence needs its own ("Pro runs the full
//             simulation"); default "See what Pro adds"
export function ProLink({ look = "text", onClick, className = "", children = PRO_LINK_LABEL }) {
  const cls = look === "text" ? "pro-link" : `pro-link-btn${look === "primary" ? " primary" : ""}`;
  return (
    // data-new-tab: with something here not saved, it opens beside this page and nothing is asked (useLeaveGuard).
    <Link className={cls + (className ? ` ${className}` : "")} to={PRO_HREF} data-new-tab="" onClick={onClick}>{children}</Link>
  );
}

// An info Callout with the Pro mark, one sentence on what Pro adds here, and a
// secondary "See what Pro adds" button.
//   title     optional, one bold line said first (after the Pro mark)
//   children  the sentence (inline content: it's wrapped in one <p>)
//   actions   other buttons that belong to it (a free quick run), before the
//             Pro button
//   mark      false leaves the Pro mark out: a note that something still works on the Free plan
//   link      false hides the Pro button (no billing to send them to)
//   onNavigate runs when the Pro button is followed (close a dialog)
//   role      default "status"; "alert" for a refused save; null for a note
//             that's there when the page opens
//   className layout only (margins, grid placement), never colour
// Any other attribute (a ref, id, data-*) goes to the Callout.
const ProPrompt = forwardRef(function ProPrompt(
  { title = null, actions = null, mark = true, link = true, onNavigate, role = "status", className = "", children = null, ...rest },
  ref,
) {
  const buttons = (actions || link) ? (
    <>
      {actions}
      {link && <ProLink look="secondary" onClick={onNavigate} />}
    </>
  ) : null;
  return (
    <Callout ref={ref} tone="info" role={role} className={"pro-prompt" + (className ? ` ${className}` : "")}
             actions={buttons} {...rest}>
      {title ? (
        <>
          <p className="callout-title">{mark && <ProMark />}{title}</p>
          {children != null && children !== false && <p>{children}</p>}
        </>
      ) : (
        <p>{mark && <ProMark />}{children}</p>
      )}
    </Callout>
  );
});

export default ProPrompt;
