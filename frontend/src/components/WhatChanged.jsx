import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getWorkspaceChanges } from "../api.js";
import { changeRows, homeChangeRows, leftOutText, sentenceParts } from "../changes.js";
import { relativeTime } from "../instrument.js";
import Chip from "./ui/Chip.jsx";
import "./WhatChanged.css";

// "What changed" (#41). Every fact comes from the server (GET /api/changes),
// computed from what Reliafy stores; nothing here is estimated.

// The computed sentence with its numbers in bold.
export function ChangesSentence({ sentence, as: Tag = "p", className = "wc-sentence" }) {
  return (
    <Tag className={className}>
      {sentenceParts(sentence).map((p, i) => (p.bold ? <b key={i}>{p.text}</b> : <span key={i}>{p.text}</span>))}
    </Tag>
  );
}

// One list of changes, most important first.
// When every row's kind is a chip (Needs attention), the kind column is as
// wide as the longest chip, not the text column's 168 px.
export function ChangeList({ rows }) {
  const chips = rows.length > 0 && rows.every((r) => r.tone);
  const widest = chips ? Math.max(...rows.map((r) => String(r.kind).length)) : 0;
  return (
    <ul className={"wc-list" + (chips ? " wc-list-chips" : "")}
        style={chips ? { "--wc-kind-w": `calc(${widest}ch + 20px)` } : undefined}>
      {rows.map((r) => (
        <li key={r.key}>
          <Link className="wc-row" to={r.url}>
            <span className="wc-kind text-muted sm">
              {r.tone ? <Chip tone={r.tone}>{r.kind}</Chip> : r.kind}
            </span>
            <span className="wc-body">
              <span className="wc-name">{r.name}</span>
              {r.detail && <span className="wc-detail text-muted sm">{r.detail}</span>}
            </span>
            {r.at && <span className="wc-when text-muted sm">{relativeTime(r.at)}</span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}

const PANEL_ROWS = 4;

// Home's panel: the last 30 days in one sentence, then the few changes that
// matter most, and a link to the full page. Hidden while the workspace has
// nothing of its own. ``data`` (GET /api/changes), when the page already has
// it; otherwise the panel fetches it. ``listed``: the addresses Home's Recent shows.
export default function WhatChangedPanel({ data: given, listed }) {
  const [fetched, setFetched] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (given !== undefined) return undefined;
    let live = true;
    getWorkspaceChanges()
      .then((d) => live && setFetched(d))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [given]);
  const data = given !== undefined ? given : fetched;
  // Nothing saved in this workspace yet: "Start here" says what to do.
  if (failed || !data || !data.counts?.items) return null;
  const all = changeRows(data);
  const rows = homeChangeRows(all, listed);
  const leftOut = leftOutText(data, all, rows, Math.min(rows.length, PANEL_ROWS));
  return (
    <section className="wc-panel" aria-labelledby="wc-title">
      <div className="recent-models-head">
        <h2 id="wc-title">What changed</h2>
        <Link className="link quiet sm" to="/changes">See all changes →</Link>
      </div>
      <div className="wc-card">
        <ChangesSentence sentence={data.sentence} />
        {rows.length > 0 && <ChangeList rows={rows.slice(0, PANEL_ROWS)} />}
        {leftOut && <p className="text-muted sm wc-left-out">{leftOut}</p>}
      </div>
    </section>
  );
}
