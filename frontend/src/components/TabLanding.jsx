import { useId } from "react";
import { ShowMe } from "./SectionPage.jsx";
import Button from "./ui/Button.jsx";
import "./TabLanding.css";

// An Explorer tab's empty state for the position picked: what the tab holds, said in a line, the
// ways to add the first one, and the tab's guide. Shown where the details would be (the table
// area beside the tree), so an empty tab never shows only blank column headers.
//   title    "No missions here"
//   children the line under it (what this tab's records are for)
//   actions  [{id, label, onSelect, primary?, disabled?, reason?}]; none: `none` says why
//   none     the words when nothing can be added here (instead of the buttons)
//   guide    the guide's slug, for Read the guide
//   className the tab's own name for it ("missions-landing"), for tests to find
export default function TabLanding({ title, children, actions = [], none = null, guide = null, className = "" }) {
  const id = useId();
  return (
    <section className={`card tab-landing ${className}`.trim()} aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {children && <p>{children}</p>}
      <div className="tab-landing-actions">
        {actions.length ? actions.map((a) => (
          <Button key={a.id} variant={a.primary ? "primary" : "secondary"} disabled={!!a.disabled}
                  title={a.disabled ? a.reason : undefined} onClick={a.onSelect}>{a.label}</Button>
        )) : none ? <span className="tab-landing-none">{none}</span> : null}
        {guide && <ShowMe help={{ guide }}>Read the guide</ShowMe>}
      </div>
    </section>
  );
}
