// A report's public page (#30): a header block (title, author or
// organisation, date; the brand bar above carries the logo), the
// introduction, then each section — its note and the item exactly as the
// item's own share page shows it (`Item`, the share page's renderer). Notes
// are plain text: blank lines start paragraphs.

import { useMemo } from "react";
import { Link } from "react-router-dom";
import { formatDate } from "../dates.js";
import { figuresDateText } from "../sharedRows.js";
import { timeWasChosen } from "../rbdCalcText.js";

import Card from "../components/ui/Card.jsx";
import ReportDesigns from "../components/ReportDesigns.jsx";
import { reportDesigns } from "../reportDesigns.js";
const sectionId = (i) => `report-s${i}`;
const fmtDate = (iso) => (iso && formatDate(iso, { long: true })) || null;

export function Paragraphs({ text, className }) {
  const parts = String(text || "").split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  if (!parts.length) return null;
  return (
    <div className={className}>
      {parts.map((p, i) => <p key={i}>{p}</p>)}
    </div>
  );
}

// Read in the app, a diagram with no time set here and none of its own says so, and where to set it:
// its reader's key figures are the lives alone.
function ReadAt({ s }) {
  const a = s.artifact;
  if (s.collection !== "rbds" || timeWasChosen(a?.evaluated_at) || !a?.analysis?.system?.sf || a.analysis.kind === "repairable" || a.analysis.any_time) return null;
  return (
    <p className="text-muted sm mt-2 mb-0 report-open">
      No time was chosen for its reliability, so its key figures are its lives. Set the time your reader needs under Edit.
    </p>
  );
}

// `openPath(section)`: where a section's item opens in the app, or null. Only the
// report read inside the app passes it (Reports › a report › View); the share page
// links nowhere.
export default function ReportView({ report, sharedBy, Item, openPath = null }) {
  const date = fmtDate(report.date);
  const sections = report.sections || [];
  const designs = useMemo(() => reportDesigns(report.sections), [report.sections]);
  return (
    <article className="report">
      <header className="report-head">
        <h1>{report.name}</h1>
        <div className="report-meta text-muted">
          {report.author ? <span>{report.author}</span> : sharedBy ? <span>Shared by {sharedBy}</span> : null}
          {date && <span>{date}</span>}
        </div>
      </header>
      <Paragraphs text={report.introduction} className="report-text report-intro" />
      {designs.length > 0 && <ReportDesigns designs={designs} idOf={sectionId} />}
      {sections.map((s, i) => (
        <section className="report-section" key={`${s.collection}-${i}`} aria-labelledby={sectionId(i)}>
          <div className="report-section-head">
            <div className="report-section-kind text-muted sm">
              {/* The report shows each item as it is now, so its reader sees when that last moved. */}
              {[s.kind, figuresDateText(s.collection, s.artifact)].filter(Boolean).join(" · ")}
              {openPath && openPath(s) && (
                <span className="report-open"> · <Link className="link quiet sm" to={openPath(s)}>Open ›</Link></span>
              )}
            </div>
            <h2 id={sectionId(i)}>{s.name || "Unavailable item"}</h2>
            <Paragraphs text={s.note} className="report-text" />
            {openPath && openPath(s) && <ReadAt s={s} />}
          </div>
          {s.artifact ? (
            <Item collection={s.collection} a={s.artifact} />
          ) : (
            <Card className="note"><p>{s.unavailable}</p></Card>
          )}
        </section>
      ))}
    </article>
  );
}
