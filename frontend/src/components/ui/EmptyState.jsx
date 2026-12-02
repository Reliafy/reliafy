import { useId } from "react";
import { Link } from "react-router-dom";
import { ShowMe } from "../SectionPage.jsx";
import Button from "./Button.jsx";
import "./EmptyState.css";

// The one empty state: what a list, tab, panel or page shows when it has
// nothing yet. Guideline: docs/design-system/components/EmptyState.md.
// A failed load is never an empty state (LoadFailed), and nothing shows it
// before the answer is in (Loading).
//
// Two forms:
//
//   block (the default): a heading that says there's nothing here, one line on
//   what goes here, the ways to add the first one, a sample and the guide.
//     title    "No models yet" (a heading at `level`, 3 by default)
//     body     the line under it
//     children anything more (a short list, a small form), after the line;
//              plain text here is drawn as the line
//     actions  [{id, label, onSelect, primary?, disabled?, reason?}]: buttons,
//              at most one primary; a disabled one keeps its reason as tooltip
//     action   ready-made controls for the same row (a Link, a menu button)
//     none     the words in place of the buttons when nothing can be added here
//     guide    a guide's slug, for "Read the guide" (or help: {walkthrough?, guide?}
//              for the tour; guideLabel changes the link's words)
//     sample   {to, label}: a link to a sample to open (or a ready-made node)
//     more     a quiet last line ("Samples hidden? Restore them in Settings")
//     art      a small picture above the heading (decorative, hidden from readers)
//     card     false inside a card or pane that already draws one
//     status   true where it appears in place of something (role="status")
//     label    the region's name when it must stay the same whatever the title
//              says (aria-label, in place of naming it by the heading)
//
//   inline: one quiet line for a small spot (a cell, a short card, a list with
//   no matches). `as` is the element ("p"; "li", "span", "div"); the words are
//   `children` (or `body`, or `title`).
export default function EmptyState({
  title = null, body = null, children = null, actions = [], action = null, none = null,
  guide = null, help = null, guideLabel = null, sample = null, more = null, art = null,
  inline = false, as = null, card = true, level = 3, status = false, label = null, className = "", style,
}) {
  const id = useId();
  if (inline) {
    const Tag = as || "p";
    return (
      <Tag className={cx("empty-state-inline", className)} role={status ? "status" : undefined} style={style}>
        {children ?? body ?? title}
      </Tag>
    );
  }
  const Tag = as || (title ? "section" : "div");
  const H = `h${Math.min(Math.max(level, 2), 4)}`;
  const guideHelp = help || (guide ? { guide } : null);
  const sampleNode = sample && sample.to
    ? <Link className="empty-state-sample" to={sample.to}>{sample.label || "Open a sample"}</Link>
    : sample;
  const hasRow = actions.length > 0 || action || none || guideHelp || sampleNode;
  return (
    <Tag className={cx("empty-state", card && "card", className)} style={style}
         aria-label={label || undefined}
         aria-labelledby={!label && title && Tag === "section" ? id : undefined} role={status ? "status" : undefined}>
      {art && <div className="empty-state-art" aria-hidden="true">{art}</div>}
      {title && <H id={id} className="empty-state-title">{title}</H>}
      {body && <p className="empty-state-body">{body}</p>}
      {typeof children === "string" ? <p className="empty-state-body">{children}</p> : children}
      {hasRow && (
        <div className="empty-state-actions">
          {actions.map((a) => (
            <Button key={a.id} variant={a.primary ? "primary" : "secondary"} disabled={!!a.disabled}
                    title={a.disabled ? a.reason : undefined} onClick={a.onSelect}>{a.label}</Button>
          ))}
          {action}
          {!actions.length && !action && none && <span className="empty-state-none">{none}</span>}
          {sampleNode}
          {guideHelp && <ShowMe help={guideHelp}>{guideLabel || undefined}</ShowMe>}
        </div>
      )}
      {more && <p className="empty-state-more">{more}</p>}
    </Tag>
  );
}

// The quiet last line of a section's empty list: samples can be hidden in
// Settings, and the section's guide.
export function SamplesHidden({ help = null }) {
  return (
    <>
      Samples hidden? <Link to="/settings">Restore the sample data in Settings</Link>
      {help && <> · <ShowMe help={help} /></>}
    </>
  );
}

function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}
