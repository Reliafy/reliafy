import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { getFailureReport } from "../api.js";
import { fmtWhen, historyRows, isOpen, lifeDataText, reportLink, statusLabel } from "../failureReports.js";
import { conversation, positionPath, standing, withFact } from "../reportHandover.js";
import { workspaceToday } from "../workspaceDate.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import usePageTitle from "../components/usePageTitle.js";
import { Actions, Attached, Investigation, Notes, ReportFacts, Standing, Verification, WhoDidWhat } from "../components/FailureReportCards.jsx";
import { StopList } from "../components/AssetStops.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import Button from "../components/ui/Button.jsx";
import { Checkbox } from "../components/ui/Controls.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import "./Maintenance.css";
import "../components/FmeaPanels.css";
import "../components/FailureReports.css";

// What somebody was asked is printed whole with the notes: here, only that the report was handed on.
const withoutAsked = (change) => String(change || "").replace(/^((?:Given to|Changed what)[^:]*): [\s\S]*$/, "$1");

// One failure report on paper (/asset-register/failure-reports/:id/print): who has it and where it stands,
// what happened, then everything the report holds, all of it open, for somebody with no account here (an
// auditor, a supplier). Opened from the report's ⋯ menu; Print prints it, or saves it as a PDF.
export default function FailureReportPrint() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { activeTeam } = useWorkspace() || {};
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [notes, setNotes] = useState(true); // what people wrote to each other: not always for an outsider
  useEffect(() => {
    let live = true;
    setReport(null);
    setError(null);
    getFailureReport(id).then((r) => live && setReport(r), (e) => live && setError(e.message));
    return () => { live = false; };
  }, [id]);
  usePageTitle(report ? `${report.label} ${report.title}` : "Failure report");
  const from = useLocation().state?.back;
  const today = workspaceToday();
  const back = () => navigate(from || (report ? reportLink({ id: report.id, position_id: report.position?.id }) : "/asset-register/explorer"));
  const life = report && lifeDataText(report.life_data, fmtDate);
  const talk = conversation(report);
  const held = report && isOpen(report.status) ? withFact(report.with, null, fmtDate, today) : null;
  return (
    <div className="app fm-print fr-print">
      <div className="fm-print-head">
        <div>
          <h1>{report ? `${report.label} ${report.title}` : "Failure report"}</h1>
          {report && <p className="text-muted m-0">{positionPath(report.position)}</p>}
          {report && <p className="text-muted m-0">Failure report · {statusLabel(report.status)}{activeTeam?.name ? ` · ${activeTeam.name}` : ""} · printed {fmtDate(today)}</p>}
        </div>
        <div className="fm-print-acts">
          <Checkbox label="Notes and every change" checked={notes} onChange={(e) => setNotes(e.target.checked)} />
          <Button variant="secondary" onClick={back}>Back</Button>
          <Button onClick={() => window.print()} disabled={!report}>Print</Button>
        </div>
      </div>
      {error ? <LoadFailed what="Couldn't load the report." error={error} /> : !report ? <Loading card /> : (
        <div className="stack">
          {held && <p className="m-0">{report.with?.name ? <>With <strong>{held.value}</strong>{held.bound ? ` · ${held.bound}` : ""}</> : "With nobody yet"}</p>}
          <Standing steps={standing(report, today, fmtDate)} />
          <Section title="What happened">
            {report.description && <p className="fr-pre">{report.description}</p>}
            <ReportFacts report={report} />
            {life && <p className="text-muted m-0">{life}</p>}
          </Section>
          <Section title="Who did what, and when"><WhoDidWhat report={report} today={today} brief /></Section>
          {report.stops?.length > 0 && (
            <Section title="Asset stopped"><StopList of={{ report_id: report.id }} stops={report.stops} usual={report.position?.id} /></Section>
          )}
          <Section title="Investigation"><Investigation report={report} /><Attached report={report} /></Section>
          <Section title="Corrective actions"><Actions report={report} today={today} /></Section>
          <Section title="Verification"><Verification report={report} today={today} /></Section>
          {notes && talk.length > 0 && <Section title="Notes and questions"><Notes notes={talk} all /></Section>}
          {notes && <Section title="Every change, newest first">
            <ul className="fr-history">
              {historyRows(report.history, fmtDate, report.actions).map((h, i) => (
                <li key={i}><span className="text-muted sm">{fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ""} · </span>{withoutAsked(h.change)}</li>
              ))}
            </ul>
          </Section>}
        </div>
      )}
    </div>
  );
}
