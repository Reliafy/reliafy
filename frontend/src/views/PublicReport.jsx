// A report's public page (#30): a header block (title, author or
// organisation, date; the brand bar above carries the logo), the
// introduction, then each section — its note and the item exactly as the
// item's own share page shows it (`Item`, the share page's renderer). Notes
// are plain text: blank lines start paragraphs.

import { Link } from "react-router-dom";
import { formatDate } from "../dates.js";
import { formatNumber } from "../format.js";
import { publicEvalTime } from "../rbdCalcText.js";

import Card from "../components/ui/Card.jsx";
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

// Read in the app, a diagram nobody has calculated at a time of their own says which time its
// figures are at, and where to change it: a pack led with "over the first 28,430 hours".
function ReadAt({ s, to }) {
  const a = s.artifact;
  if (s.collection !== "rbds" || a?.evaluated_at || !a?.analysis?.system?.sf || a.analysis.kind === "repairable" || a.analysis.any_time) return null;
  const t = publicEvalTime(null, a.analysis.time);
  return (
    <p className="text-muted sm mt-2 mb-0 report-open">
      Its figures are at {formatNumber(t)} {String(a.graph?.unit || "").toLowerCase()}, the middle of its time axis. To
      show another time, calculate it at that time on its <Link className="link" to={`${to}?tab=calc`}>Calculator tab</Link>.
    </p>
  );
}

// `openPath(section)`: where a section's item opens in the app, or null. Only the
// report read inside the app passes it (Reports › a report › View); the share page
// links nowhere.
export default function ReportView({ report, sharedBy, Item, openPath = null }) {
  const date = fmtDate(report.date);
  const sections = report.sections || [];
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
      {sections.map((s, i) => (
        <section className="report-section" key={`${s.collection}-${i}`} aria-labelledby={`report-s${i}`}>
          <div className="report-section-head">
            <div className="report-section-kind text-muted sm">
              {s.kind}
              {openPath && openPath(s) && (
                <span className="report-open"> · <Link className="link quiet sm" to={openPath(s)}>Open ›</Link></span>
              )}
            </div>
            <h2 id={`report-s${i}`}>{s.name || "Unavailable item"}</h2>
            <Paragraphs text={s.note} className="report-text" />
            {openPath && openPath(s) && <ReadAt s={s} to={openPath(s)} />}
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
