import { useEffect, useState } from "react";
import { viewReport } from "../api.js";
import { noTimeChosen } from "../rbdCalcText.js";
import { sharedChanged } from "../sharedChanged.js";
import { IssueDialog, useReportIssues } from "./ReportIssues.jsx";
import Modal from "./Modal.jsx";
import ProTag from "./ProTag.jsx";
import { IssueShareDialog, PublicLinks, SharedData } from "./ShareDialog.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";

// A page that doesn't change, from the box whose links do: Share for the report's last issue, or Issue… where
// it has none. ``unsaved``: an issue keeps the report as it's saved, so none is made of changes not saved yet.
function OrAnIssue({ data, unsaved, onShare, onIssue }) {
  const last = data?.issues?.[0];
  const [pro, setPro] = useState(false);
  if (!last && (unsaved || !(data?.can_issue || data?.pro_needed))) return null;
  return (
    <>
      <div className="cluster mb-2">
        <span className="text-muted">For a page that doesn't change:</span>
        {last
          ? <Button variant="secondary" size="sm" onClick={() => onShare({ ...last })}>Share issue {last.number}…</Button>
          : <Button variant="secondary" size="sm" onClick={() => (data.pro_needed ? setPro(true) : onIssue())}>
              Issue…{data.pro_needed && <> <ProTag always /></>}
            </Button>}
      </div>
      {pro && <ProPrompt title="Issue a report with Pro.">An issue is a numbered, dated copy of the report that never changes, with its own link.</ProPrompt>}
    </>
  );
}

// A report's Share: its public links alone (a report has no sharing by email). Beside Print on the report
// and in its row's ⋯ on Reports. ``onIssued``: an issue was made from here.
export default function ReportShareDialog({ reportId, title, unsaved = false, onClose, onIssued = null }) {
  const [error, setError] = useState(null);
  const issues = useReportIssues(reportId);
  const [step, setStep] = useState(null); // "issue", or the issue whose own links are shown instead
  // The diagrams whose readers see no reliability, said before the link is made. Without an answer, nothing is.
  const [noTime, setNoTime] = useState([]);
  useEffect(() => {
    let live = true;
    viewReport(reportId).then((r) => { if (live) setNoTime((r.sections || []).filter(noTimeChosen).map((s) => s.name)); }).catch(() => {});
    return () => { live = false; };
  }, [reportId]);
  if (step === "issue") {
    return <IssueDialog reportId={reportId} onClose={() => setStep(null)} onIssued={(issue) => { setStep(issue); sharedChanged(); onIssued?.(issue); }} />;
  }
  if (step) return <IssueShareDialog issue={step} onClose={onClose} />;
  return (
    <Modal title={`Share — ${title || "Untitled report"}`} className="modal-sm share-modal" onClose={onClose}
           footer={<><span /><Button variant="secondary" onClick={onClose}>Done</Button></>}>
      {unsaved && <Callout tone="warning">Your last changes aren't saved, so a link doesn't show them yet.</Callout>}
      {noTime.length > 0 && (
        <Callout title="No reliability among the key figures" className="mt-2">
          <p>No running time is chosen for {noTime.join(" or ")}, so the report leads with its lives there. To show its
            reliability, set the time your reader needs under Edit.</p>
        </Callout>
      )}
      {error && <Callout tone="danger" className="mt-2">{error}</Callout>}
      <PublicLinks collection="reports" artifactId={reportId} onError={setError} openable of="Live report" about={<>
        These links open the live report. Anyone with a link can view it, no account needed, and can't change it. It
        shows <SharedData collection="reports" />the analyses it relies on too, always as they are now: your later changes appear on it. You can revoke a link at any time.</>}
        below={<OrAnIssue data={issues.data} unsaved={unsaved} onShare={setStep} onIssue={() => setStep("issue")} />} />
    </Modal>
  );
}
