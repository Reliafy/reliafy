import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { getFailureReport } from "../api.js";
import { consequenceLabel, fmtWhen, historyRows, itemText, lifeDataText, reportLink, statusLabel } from "../failureReports.js";
import { positionPath } from "../reportHandover.js";
import { workspaceToday } from "../workspaceDate.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import usePageTitle from "../components/usePageTitle.js";
import { Actions, Attached, Investigation, Notes, Verification, WhoDidWhat } from "../components/FailureReportCards.jsx";
import { StopList } from "../components/AssetStops.jsx";
import { PanelFacts } from "../components/Panel.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import Button from "../components/ui/Button.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import "./Maintenance.css";
import "../components/FmeaPanels.css";
import "../components/FailureReports.css";

// One failure report on paper (/asset-register/failure-reports/:id/print): what failed, who did what and
// when, then everything the report holds, all of it open, for somebody with no account here (an auditor,
// a supplier). Opened from the report's ⋯ menu; Print prints it, or saves it as a PDF.
export default function FailureReportPrint() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { activeTeam } = useWorkspace() || {};
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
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
  return (
    <div className="app fm-print fr-print">
      <div className="fm-print-head">
        <div>
          <h1>{report ? `${report.label} ${report.title}` : "Failure report"}</h1>
          {report && <p className="text-muted m-0">{positionPath(report.position)}</p>}
          {report && <p className="text-muted m-0">Failure report · {statusLabel(report.status)}{activeTeam?.name ? ` · ${activeTeam.name}` : ""} · printed {fmtDate(today)}</p>}
        </div>
        <div className="fm-print-acts">
          <Button variant="secondary" onClick={back}>Back</Button>
          <Button onClick={() => window.print()} disabled={!report}>Print</Button>
        </div>
      </div>
      {error ? <LoadFailed what="Couldn't load the report." error={error} /> : !report ? <Loading card /> : (
        <div className="stack">
          <PanelFacts facts={[
            { key: "when", label: "Happened", value: fmtDate(report.occurred_on), bound: `reported ${fmtDate(report.filed_on)}` },
            { key: "item", label: "Item", value: itemText(report.item) || "None fitted at the time" },
            report.fitted_since && { key: "since", label: "Fitted since", value: itemText({ ...report.fitted_since.item, exists: true }), bound: `from ${fmtDate(report.fitted_since.from)}` },
            { key: "mode", label: "Failure mode", value: report.failure_mode?.text || "Not known" },
            { key: "consequence", label: "Consequence", value: consequenceLabel(report.consequence) },
            report.duplicates?.length > 0 && { key: "also", label: "Also reported as", value: report.duplicates.map((d) => `${d.label} ${d.title}`).join(", ") },
          ].filter(Boolean)} />
          <Section title="Who did what, and when"><WhoDidWhat report={report} /></Section>
          {(report.description || life) && (
            <Section title="What happened">
              {report.description && <p className="fr-pre">{report.description}</p>}
              {life && <p className="text-muted m-0">{life}</p>}
            </Section>
          )}
          {report.stops?.length > 0 && (
            <Section title="Asset stopped"><StopList of={{ report_id: report.id }} stops={report.stops} usual={report.position?.id} /></Section>
          )}
          <Section title="Investigation"><Investigation report={report} /></Section>
          {report.links?.length > 0 && <Section title="Analyses"><Attached report={report} /></Section>}
          <Section title="Corrective actions"><Actions report={report} today={today} /></Section>
          <Section title="Verification"><Verification report={report} today={today} /></Section>
          {report.notes?.length > 0 && <Section title="Notes"><Notes report={report} /></Section>}
          <Section title="Every change, newest first">
            <ul className="fr-history">
              {historyRows(report.history).map((h, i) => (
                <li key={i}><span className="text-muted sm">{fmtWhen(h.at)}{h.by ? ` · ${h.by}` : ""} · </span>{h.change}</li>
              ))}
            </ul>
          </Section>
        </div>
      )}
    </div>
  );
}
