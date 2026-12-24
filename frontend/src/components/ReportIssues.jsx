import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { deleteReportIssue, issueReport, listReportIssues } from "../api.js";
import { formatDate } from "../dates.js";
import { deleteBlocked, issueName, sinceText } from "../reportIssues.js";
import { reportHref } from "../reportComposer.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { RowActions, RowLink, rowOpen } from "./LibRows.jsx";
import LoadFailed from "./LoadFailed.jsx";
import ProTag from "./ProTag.jsx";
import { IssueShareDialog } from "./ShareDialog.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import Section from "./ui/Section.jsx";
import Toast from "./ui/Toast.jsx";

// The issues of a report: numbered, dated copies of its page that never change. On the report's own page
// (Reports › a report), its Issue… button and the list of its issues. An issue's own page is in ReportsPage.jsx.

const MAX_NOTE = 200; // the server's (services/report_issues.py)
const FIRST = 5; // how many issues show before "Show all"

// A report's issues as the server lists them, read again after one is made or deleted. ``reportId`` null reads nothing.
export function useReportIssues(reportId) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    if (!reportId) return undefined;
    let live = true;
    setError(null);
    listReportIssues(reportId).then((d) => live && setData(d), (e) => live && setError(e));
    return () => { live = false; };
  }, [reportId, asked]);
  const reload = useCallback(() => setAsked((n) => n + 1), []);
  return { data, error, reload };
}

// Issue…: the page as it reads now, kept with the next number, today's date and a note.
export function IssueDialog({ reportId, onClose, onIssued }) {
  const [note, setNote] = useState("");
  return (
    <FormModal title="Issue this report" submitLabel="Issue" pendingLabel="Issuing…" submitOnEnter className="modal-sm" onClose={onClose}
               onSubmit={async () => onIssued(await issueReport(reportId, note.trim()))}>
      <div className="stack gap-3">
        <p className="m-0">Keeps this page as it reads now, with the next issue number and today's date. A link to an issue always shows that issue.</p>
        <Field label="Note (optional)" help="Shown on the issue, to whoever reads it.">
          <TextInput value={note} maxLength={MAX_NOTE} placeholder="e.g. Third draft, for the site to check" autoFocus onChange={(e) => setNote(e.target.value)} />
        </Field>
        <p className="text-muted sm m-0">
          An issue keeps its own copy of the data. Deleting a model or a dataset doesn't take it out of an issue; deleting the issue does.
        </p>
      </div>
    </FormModal>
  );
}

// The button on the report's bar. Without Pro it says so in the page, before anything is typed.
export function IssueButton({ reportId, issues, onPro, onIssued }) {
  const [open, setOpen] = useState(false);
  if (!issues.data?.can_issue && !issues.data?.pro_needed) return null;
  return (
    <>
      <Button variant="secondary" size="sm" onClick={() => (issues.data.pro_needed ? onPro() : setOpen(true))}>
        Issue…{issues.data.pro_needed && <> <ProTag always /></>}
      </Button>
      {open && (
        <IssueDialog reportId={reportId} onClose={() => setOpen(false)} onIssued={(issue) => { setOpen(false); onIssued(issue); }} />
      )}
    </>
  );
}

// Asks, then deletes: true once it's gone.
export function useDeleteIssue(reportId) {
  const confirm = useConfirm();
  return (issue) => confirm({
    title: `Delete issue ${issue.number}?`,
    body: "Its page is deleted and every link to it stops working. The report itself stays, and the number isn't used again. You can't undo this.",
    confirmLabel: "Delete issue",
    pendingLabel: "Deleting…",
    failedWhat: "delete it",
    run: async () => { await deleteReportIssue(reportId, issue.id); return true; },
  });
}

function IssueRow({ issue, reportId, blocked, canShare, onShare, onDelete }) {
  const navigate = useNavigate();
  const to = reportHref({ open: reportId, issue: issue.id });
  return (
    <tr className="is-clickable" onClick={rowOpen(navigate, to)}>
      <td><RowLink to={to}>{issueName(issue)}</RowLink></td>
      <td>{formatDate(issue.date)}</td>
      <td className="text-muted sm">{issue.by}</td>
      <td className="rc-issue-note">{issue.note}</td>
      <RowActions name={`issue ${issue.number}`} to={to}
                  actions={canShare ? [{ id: "share", label: "Share…", onSelect: () => onShare(issue) }] : []}
                  onDelete={() => onDelete(issue)} deleteReason={deleteBlocked(blocked)} />
    </tr>
  );
}

// Above the report: whether it has changed since its last issue, and its issues, newest first.
// ``expected``: how many the Reports list says there are, so a wait shows only where there's something to wait for.
export default function ReportIssues({ reportId, issues, expected = 0, canShare, pro, made, onMadeClosed, onChanged }) {
  const { data, error, reload } = issues;
  const [all, setAll] = useState(false);
  const [sharing, setSharing] = useState(null);
  const askDelete = useDeleteIssue(reportId);
  const navigate = useNavigate();
  const rows = data?.issues || [];
  const since = sinceText(data?.changed);
  const onDelete = async (issue) => {
    if (!(await askDelete(issue))) return;
    reload();
    onChanged();
  };
  const shown = all ? rows : rows.slice(0, FIRST);
  return (
    <div className="rc-issues">
      {pro && (
        <ProPrompt title="Issue a report with Pro.">
          An issue is a numbered, dated copy of the report that never changes, with its own link. The report, its live link and printing are free.
        </ProPrompt>
      )}
      {error && <LoadFailed what="Couldn't load this report's issues." error={error} onRetry={reload} />}
      {!data && !error && expected > 0 && <Loading inline as="p" label="Loading the issues…" />}
      {since && <Callout tone="info" role={null} title={since.title}><p>{since.names}</p></Callout>}
      {rows.length > 0 && (
        <Section title="Issues" count={rows.length} headingLevel={2}>
          <div className="lib list-rows maint-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Issue</th>
                  <th>Date</th>
                  <th>Issued by</th>
                  <th style={{ width: "50%" }}>Note</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {shown.map((issue) => (
                  <IssueRow key={issue.id} issue={issue} reportId={reportId} blocked={data.delete_blocked} canShare={canShare}
                            onShare={setSharing} onDelete={onDelete} />
                ))}
              </tbody>
            </table>
          </div>
          {shown.length < rows.length && <Button variant="link" onClick={() => setAll(true)}>Show all {rows.length} issues</Button>}
        </Section>
      )}
      {sharing && <IssueShareDialog issue={sharing} onClose={() => setSharing(null)} />}
      {made && (
        <Toast key={made.id} message={`Kept as issue ${made.number}.`} duration={12000} onClose={onMadeClosed}
               action={{ label: "Open it", onSelect: () => navigate(reportHref({ open: reportId, issue: made.id })) }} />
      )}
    </div>
  );
}
