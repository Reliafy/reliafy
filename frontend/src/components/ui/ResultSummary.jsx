import { useState } from "react";
import { hasNote } from "./resultNote.js";
import Fold from "./Fold.jsx";
import Callout from "./Callout.jsx";
import StatTile from "./StatTile.jsx";
import "./ResultSummary.css";

// A result's key figures, first: at most four labelled tiles (StatTile), then (outside this
// component) one chart, then the rest folded under ResultDetails. Numbers only: the app never
// writes a sentence that interprets the outcome; what a quantity means belongs in the guide.
//
//   stats     [{ label, value, hint?, tone? }] — at most 4, values formatted by the caller
//             (format.js: formatNumber / formatPercent). A factual state is a tile too
//             ("Minimum cost rate: Run to failure"), never advice.
//   tone      "neutral" | "caveat": caveat when the note says whether the method holds (few
//             failures, placeholder lives, bounds unavailable); it then shows as a warning Callout
//   children  an optional short note under the tiles: method, assumptions, basis or a warning
//   wt        a guided walkthrough's anchor (walkthroughs.js)
export default function ResultSummary({ tone = "neutral", stats = [], children, className, wt }) {
  const tiles = stats.filter(Boolean).slice(0, 4);
  const caveat = tone === "caveat";
  const note = hasNote(children);
  return (
    <section className={"result-summary" + (className ? " " + className : "")} aria-label="Result" data-wt={wt}>
      {tiles.length > 0 && (
        <div className="stats rs-stats">
          {tiles.map((s, i) => <StatTile key={i} {...s} />)}
        </div>
      )}
      {note && (caveat
        ? <Callout tone="warning" role={null} className="mt-2 mb-0">{children}</Callout>
        : <p className="text-muted sm mt-2 mb-0">{children}</p>)}
    </section>
  );
}

// The words of a node, for a name: "More columns late entry, item" from its JSX.
function textOf(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  return textOf(node.props?.children);
}

// Secondary figures and method notes, folded away under "Details": the shared Fold.
//   summary   the fold's label ("Details" by default)
//   rows      [{ label, value }] — shown as a two-column list (optional)
//   children  anything else (notes, a table)
//   open      open to begin with; it opens again whenever this turns true (a field inside in
//             use), and never closes under someone typing when it turns false
export function ResultDetails({ summary = "Details", rows = [], children, open = false }) {
  const [shown, setShown] = useState(open);
  const [was, setWas] = useState(open);
  if (open !== was) {
    setWas(open);
    if (open) setShown(true);
  }
  return (
    <Fold className="rs-details" title={summary} label={textOf(summary)} open={shown} onToggle={setShown}>
      <div className="rs-details-body">
        {rows.length > 0 && (
          <dl className="rs-dl">
            {rows.filter(Boolean).map((r, i) => (
              <div key={i}>
                <dt>{r.label}</dt>
                <dd>{r.value}</dd>
              </div>
            ))}
          </dl>
        )}
        {children}
      </div>
    </Fold>
  );
}
