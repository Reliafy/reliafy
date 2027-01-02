import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getMaintenanceOverview, listMaintenanceLocations, listPlanDrafts, listPlans } from "../api.js";
import Select from "../components/Select.jsx";
import { RowActions, RowLink, rowOpen } from "../components/LibRows.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import { ListFilter, SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import { DRAFT_STATUSES, draftStatus, listedDrafts, planChoices, planDraftPath, planPath, shownPlans } from "../maintenancePlans.js";
import { PLANS_LABEL } from "../navigation.js";
import { SubjectCell } from "./MaintenanceHome.jsx";
import "./Maintenance.css";
import "./MaintenancePlans.css";

const HELP = { guide: "maintenance-plans" };
const TABS = [{ id: "plans", label: "Plans" }, { id: "drafts", label: "Drafts" }];

// Maintenance › Plans: the plans with a record (who owns each, its version, when it's next reviewed) and
// the drafts of changes. Every asset and place has a plan whether or not it has a record: "Open a plan"
// goes to any of them.
export default function MaintenancePlans() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "drafts" ? "drafts" : "plans";
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [subjects, setSubjects] = useState([]);
  const load = useCallback(() => {
    setError(null);
    Promise.all([listPlans(), listPlanDrafts()]).then(([p, d]) => setData({ plans: p.plans, drafts: d.drafts })).catch((e) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);
  // The assets and places to open; the page works without them.
  useEffect(() => {
    let live = true;
    Promise.all([getMaintenanceOverview(), listMaintenanceLocations()]).then(([o, l]) => live && setSubjects(planChoices(o.tree, l.locations)))
      .catch(() => {});
    return () => { live = false; };
  }, []);
  const waiting = data ? data.drafts.filter((d) => ["open", "sent"].includes(d.status)).length : 0;
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={PLANS_LABEL} help={HELP}
        purpose="What's done on each asset and place, how often and why, and what a year of it takes. Prepare changes as a draft and issue them together."
        primary={subjects.length > 0 ? (
          <Select ariaLabel="Open the plan of" value="" searchable onChange={(id) => id && navigate(planPath(id))}
                  options={[{ value: "", label: "Open a plan…" }, ...subjects]} />
        ) : null}
      />
      <ViewOnlyNote />
      {error ? <LoadFailed what="Couldn't load the plans." error={error} onRetry={load} /> : !data ? <Loading card /> : (
        <>
          <Tabs tabs={waiting ? TABS.map((t) => (t.id === "drafts" ? { ...t, label: `Drafts (${waiting})` } : t)) : TABS} value={tab}
                onChange={(t) => setParams(t === "plans" ? {} : { tab: t }, { replace: true })} label="Plans and drafts" idPrefix="plans" />
          <div role="tabpanel" id={panelId("plans")} aria-labelledby={tabId("plans", tab)}>
            {tab === "plans" ? <PlansTab plans={data.plans} drafts={data.drafts} navigate={navigate} /> : <DraftsTab drafts={data.drafts} navigate={navigate} />}
          </div>
        </>
      )}
    </div>
  );
}

function PlansTab({ plans, drafts, navigate }) {
  const [query, setQuery] = useState("");
  const rows = useMemo(() => shownPlans(plans, drafts, query), [plans, drafts, query]);
  if (!plans.length) {
    return (
      <EmptyState title="No plan has a record yet" level={2}
                  body="Open the plan of any asset or place above to see what's done there. Set up its record to give it an owner, review dates and numbered versions." />
    );
  }
  return (
    <>
      <SectionToolbar className="maint-filters" count={countText(rows.length, plans.length, ["plan", "plans"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search plans…" }} />
      {rows.length === 0 ? <EmptyState inline>No plan matches.</EmptyState> : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Plan</th><th>For</th><th>Owner</th><th>Version</th><th>Next review</th><th className="num">Drafts</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((p) => (
            <tr key={p.id} className="is-clickable" onClick={rowOpen(navigate, planPath(p.subject.id))}>
              <td><RowLink to={planPath(p.subject.id)}>{p.name}</RowLink></td>
              <td><SubjectCell subject={p.subject} link={false} /></td>
              <td data-label="Owner">{p.owner || <span className="text-muted">None</span>}</td>
              <td className="maint-nowrap" data-label="Version">{p.version ? <>{p.version} <span className="text-muted sm">{fmtDate(p.issued_on)}</span></> : <span className="text-muted">None yet</span>}</td>
              <td className="maint-nowrap" data-label="Next review">{p.next_review ? fmtDate(p.next_review) : <span className="text-muted">None set</span>}{p.review_due && <> <Chip tone="warning">Due</Chip></>}</td>
              <td className="num" data-label="Drafts">{p.drafts}</td>
              <RowActions item={p} to={planPath(p.subject.id)} />
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

function DraftsTab({ drafts, navigate }) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const rows = listedDrafts(drafts, status, query);
  if (!drafts.length) {
    return <EmptyState title="No drafts yet" level={2} body="Open a plan and choose Start a draft to prepare changes to it, see what they do, and issue them together." />;
  }
  return (
    <>
      <SectionToolbar className="maint-filters" count={countText(rows.length, drafts.length, ["draft", "drafts"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search drafts…" }}>
        <ListFilter label="Status" value={status} onChange={setStatus} options={DRAFT_STATUSES} />
      </SectionToolbar>
      {rows.length === 0 ? <EmptyState inline>No draft matches.</EmptyState> : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Draft</th><th>Plan</th><th>Status</th><th className="num">Changes</th><th>By</th><th>Started</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((d) => {
            const s = draftStatus(d);
            return (
              <tr key={d.id} className="is-clickable" onClick={rowOpen(navigate, planDraftPath(d.id))}>
                <td><RowLink to={planDraftPath(d.id)}>{d.number}: {d.title}</RowLink></td>
                <td>{d.plan ? d.plan.name : <span className="text-muted">None</span>}</td>
                <td><Chip tone={s.tone}>{s.text}</Chip></td>
                <td className="num" data-label="Changes">{d.count}</td>
                <td>{d.by_name || "—"}</td>
                <td className="maint-nowrap" data-label="Started">{fmtDate(d.on)}</td>
                <RowActions item={{ name: d.title }} to={planDraftPath(d.id)} />
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
    </>
  );
}
