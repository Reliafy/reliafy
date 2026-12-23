import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { approvals } from "../api.js";
import { STATUS_TONES, approvalPath, requestLine, stepText, whatText } from "../approvals.js";
import ApprovalRequest from "../components/approvals/ApprovalRequest.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { RowLink } from "../components/LibRows.jsx";
import { ListFilter, SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import { matches } from "../components/ListSearch.jsx";
import Button from "../components/ui/Button.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import { dayText } from "../dates.js";
import { APPROVALS_LABEL } from "../navigation.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import "./Maintenance.css";

const HELP = { guide: "maintenance-approvals" };
const NOUN = ["request", "requests"];
const STATUSES = [
  { value: "", label: "Every status" }, { value: "waiting", label: "Waiting" }, { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" }, { value: "sent_back", label: "Sent back" }, { value: "withdrawn", label: "Withdrawn" },
];

// Maintenance › Approvals: what waits for you, then every request the team has
// sent. ?id=<request> opens one.
export default function MaintenanceApprovals() {
  const [params] = useSearchParams();
  const id = params.get("id");
  return id ? <ApprovalRequest id={id} /> : <Requests />;
}

function Requests() {
  const { workspace } = useWorkspace();
  const navigate = useNavigate();
  const [mine, setMine] = useState(null);
  const [all, setAll] = useState(null);
  const [error, setError] = useState(null);
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const load = useCallback(() => {
    setError(null);
    Promise.all([approvals.waiting(), approvals.list(status)])
      .then(([w, l]) => { setMine(w); setAll(l); }).catch(setError);
  }, [status]);
  useEffect(() => load(), [load]);

  const header = (
    <SectionHeader section="maintenance" title={APPROVALS_LABEL} help={HELP}
                   purpose="Changes your team's rules hold until someone says yes."
                   actions={workspace !== "personal" && <Button variant="secondary" onClick={() => navigate("/team#approvals")}>Rules and groups</Button>} />
  );
  if (workspace === "personal") {
    return (
      <div className="app">{header}
        <EmptyState title="Approvals are for teams" body="They need someone other than whoever makes a change to say yes. In your personal workspace there's only you."
                    action={<Link className="link quiet" to="/team">Go to Team</Link>} />
      </div>
    );
  }
  if (error) return <div className="app">{header}<LoadFailed what="Couldn't load the approvals." error={error} onRetry={load} /></div>;
  if (!mine || !all) return <div className="app">{header}<Loading card /></div>;
  const shown = all.requests.filter((r) => matches(query, r.subject.name, r.kind_label, r.asked_by.name, r.waiting_for));
  return (
    <div className="app">
      {header}
      <p className="maint-answer">{mine.count ? `${mine.count} ${mine.count === 1 ? "request waits" : "requests wait"} for your answer.` : "Nothing waits for you."}</p>
      {mine.requests.length > 0 && (
        <Section title="Waiting for me" count={mine.count} headingLevel={2} label="Waiting for me"><RequestTable rows={mine.requests} asked /></Section>
      )}
      {mine.problems.length > 0 && (
        <Section title="Nobody can answer" count={mine.problems.length} headingLevel={2} className="ruled"
                 tip="Everyone a step asks has left, or can't open Maintenance. Add someone to the group, or send the request again with today's rules.">
          <RequestTable rows={mine.problems} why={(r) => r.stuck.join(" ")} />
        </Section>
      )}
      <Section title="Every request" headingLevel={2} className="ruled">
        <SectionToolbar count={countText(shown.length, all.requests.length, NOUN)}
                        search={{ value: query, onChange: setQuery, placeholder: "Search requests…" }}>
          <ListFilter label="Status" value={status} onChange={setStatus} options={STATUSES} />
        </SectionToolbar>
        {shown.length > 0 ? <RequestTable rows={shown} />
          : <EmptyState inline>{all.requests.length ? "Nothing matches." : status ? "No request with that status." : "Nothing has been sent for approval yet."}</EmptyState>}
      </Section>
    </div>
  );
}

// `asked`: only those waiting for you, so who they wait for goes without saying.
function RequestTable({ rows, asked = false, why = null }) {
  return (
    <div className="lib list-rows maint-scroll">
      <table className="table">
        <thead><tr><th>Change</th><th>Sent</th>{!asked && <th>Where it stands</th>}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td><RowLink to={approvalPath(r.id)}>{r.subject.name}</RowLink>
                {r.what && <div className="type-small">{whatText(r)}</div>}
                <div className="text-muted sm">{r.kind_label}{asked && stepText(r) ? ` · ${stepText(r).toLowerCase()}` : ""}</div></td>
              <td className="text-muted sm" data-label="Sent">{dayText(r.on)} by {r.asked_by.name}</td>
              {!asked && (
                <td><Chip tone={STATUS_TONES[r.status] || "neutral"}>{r.status_label}</Chip>
                  <div className="text-muted sm">{why ? why(r) : requestLine(r, { sent: false })}</div></td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
