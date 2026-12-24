import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { listRequests } from "../api.js";
import { RowActions, RowLink, rowOpen } from "../components/LibRows.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { ViewOnlyNote, useViewOnly } from "../components/MaintenanceDoor.jsx";
import { fmtDate, today } from "../components/MaintenanceParts.jsx";
import { PriorityChip } from "../components/PeopleParts.jsx";
import ReportProblem from "../components/ReportProblem.jsx";
import RequestAnswer from "../components/RequestAnswers.jsx";
import { ListFilter, SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Toast from "../components/ui/Toast.jsx";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { contentsText } from "../fieldReports.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { JOB_WAITS, STATE_FILTER, answersFor, countsLine, goesText, jobWaiting, outcome, requestMatches, requestPath, soonText } from "../maintenanceRequests.js";
import { REQUESTS_LABEL } from "../navigation.js";
import { requestsChanged } from "../useRequestCount.js";
import "./Maintenance.css";

const HELP = { guide: "maintenance-requests" };
const MOST = 500; // rows in one read

// Maintenance › Requests: the problems people have reported, in the browser or from a phone, the new ones first and
// the most urgent of those at the top. Each is answered with a job of its own, by adding it to one that's open, or
// by declining it with a reason. A row opens the request: all it says, with its photos.
export default function MaintenanceRequests() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const state = STATE_FILTER.some((s) => s.value === params.get("state")) ? params.get("state") || "" : "";
  const [query, setQuery] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [answering, setAnswering] = useState(null); // {how, request}
  const [said, setSaid] = useState(null);
  const viewOnly = useViewOnly();
  const workOrders = useWorkManagementOn();
  const load = useCallback(() => {
    setError(null);
    return listRequests({ ...(state ? { state } : {}), limit: MOST }).then(setData, (e) => setError(e.message));
  }, [state]);
  useEffect(() => {
    setData(null);
    load();
  }, [load]);
  const answered = (text, job) => {
    setAnswering(null);
    setSaid({ text, job, at: Date.now() });
    requestsChanged();
    load();
  };
  const rows = data?.requests || [];
  const shown = rows.filter((r) => requestMatches(r, query));
  // Said where the ones it's about are listed.
  const soon = !state || state === "new" ? soonText(data?.deletes_soon, today(), fmtDate) : "";
  const actions = (r) => {
    const can = answersFor(r, { canEdit: !viewOnly, workOrders });
    const ask = (how) => () => setAnswering({ how, request: r });
    return [can.raise && { id: "raise", label: "Raise a job…", onSelect: ask("raise"), ...(jobWaiting(r) ? { disabled: true, reason: JOB_WAITS } : {}) }, can.link && { id: "link", label: "Add to an open job…", onSelect: ask("link") },
      can.decline && { id: "decline", label: "Decline…", onSelect: ask("decline") }].filter(Boolean);
  };
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={REQUESTS_LABEL} help={HELP} purpose="Problems people have reported, and what became of each."
                     primary={<ReportProblem variant="primary" onSent={load} />} />
      <ViewOnlyNote report />
      {error ? <LoadFailed what="Couldn't load the requests." error={error} onRetry={load} /> : !data ? <Loading card /> : (
        <>
          <p className="maint-answer">{countsLine(data.counts)}</p>
          {soon && <Callout tone="warning" role={null}><p className="m-0">{soon}</p></Callout>}
          <SectionToolbar className="maint-filters" count={`${countText(shown.length, rows.length, ["request", "requests"])}${data.total > rows.length ? ` (the first ${rows.length} of ${data.total})` : ""}`}
                          search={{ value: query, onChange: setQuery, placeholder: "Search requests…" }}>
            <ListFilter label="Status" value={state} options={STATE_FILTER}
                        onChange={(v) => setParams((p) => { const next = new URLSearchParams(p); if (v) next.set("state", v); else next.delete("state"); return next; }, { replace: true })} />
          </SectionToolbar>
          {!rows.length ? (
            state ? <EmptyState inline>No requests like that.</EmptyState> : (
              <EmptyState level={2} title="Nothing reported yet" guide={HELP.guide}
                          body="Anyone in the workspace can report a problem: from an asset, from here, or by scanning a label on it. What they send waits here." />
            )
          ) : !shown.length ? <EmptyState inline>No request matches.</EmptyState> : (
            <div className="lib list-rows maint-scroll"><table className="table">
              <thead><tr><th>Request</th><th>On</th><th>Reported</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>{shown.map((r) => (
                <tr key={r.id} className="is-clickable" onClick={rowOpen(navigate, requestPath(r.id))}>
                  <td className="request-name"><RowLink to={requestPath(r.id)}>#{r.number} {r.title}</RowLink>
                    {r.state === "new" && r.priority !== "normal" && <> <PriorityChip priority={r.priority} /></>}</td>
                  <td className="text-muted sm">{r.on?.name || "—"}</td>
                  <td className="text-muted sm">{fmtDate(r.made_on)}{r.by_name ? ` by ${r.by_name}` : ""}{contentsText(r) && ` · ${contentsText(r)}`}</td>
                  <td><Outcome request={r} /></td>
                  <RowActions name={`request #${r.number}`} to={requestPath(r.id)} actions={actions(r)} />
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </>
      )}
      <RequestAnswer how={answering?.how} request={answering?.request} onClose={() => setAnswering(null)} onDone={answered} />
      {said && <Toast key={said.at} message={said.text} onClose={() => setSaid(null)}
                      action={said.job && workOrders ? { label: "Open the job", onSelect: () => navigate(workOrderPath(said.job.id)) } : null} />}
    </div>
  );
}

// Where it has got to: "New", and the day its words go once that's near; "Taken up", job #12, planned for 4 Jan 2027;
// "Declined", and why.
function Outcome({ request }) {
  const o = outcome(request, fmtDate);
  return (
    <>
      <Chip tone={o.tone}>{request.state === "new" ? "New" : o.label}</Chip>
      {(o.job || o.text) && (
        <span className="text-muted sm"> {o.job && <Link to={workOrderPath(o.job.id)} onClick={(e) => e.stopPropagation()}>Job #{o.job.number}</Link>}
          {o.job && o.text ? ", " : ""}{o.text}</span>
      )}
      {request.deletes_soon_on && <> <Chip tone="warning">{goesText(request, today(), fmtDate)}</Chip></>}
    </>
  );
}
