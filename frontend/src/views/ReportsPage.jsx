import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { listAllPublicLinks, listReportItems, listReports, listStrategyAnalyses } from "../api.js";
import { formatDate } from "../dates.js";
import { relativeTime } from "../instrument.js";
import { itemPath } from "../navigation.js";
import Chip from "../components/ui/Chip.jsx";
import { SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import { matches } from "../components/ListSearch.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { PlusIcon, RowActions, RowLink, SampleGroups, itemName, rowOpen } from "../components/LibRows.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import Button from "../components/ui/Button.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import { parseAdd, reportHref } from "../reportComposer.js";
import { lastEditedText } from "../rbdSaveState.js";
import Loading from "../components/ui/Loading.jsx";
import Section from "../components/ui/Section.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { ReportShareDialog } from "../components/ShareDialog.jsx";
import { ANALYSIS_KINDS } from "../analysisKinds.js";

const ReportComposer = lazy(() => import("../components/ReportComposer.jsx"));
const ReportPreview = lazy(() => import("../components/ReportPreview.jsx"));

const HELP = { guide: "share-your-work" };


const LINK_KIND = {
  models: "Non-repairable model",
  recurrent_models: "Repairable model",
  alt_models: "Accelerated life model",
  fault_trees: "Fault tree",
  reliability_predictions: "Reliability prediction",
  maintainability_predictions: "Maintainability prediction",
  degradation_models: "Degradation model",
  rbds: "Block diagram",
  strategy_analyses: "Strategy analysis",
  fleets: "Failure forecast",
  datasets: "Dataset",
  reports: "Report",
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// A list after the page's main one (ListPage.md, "Anything else … goes after the list"): a
// Section with its heading (and "All … →" beside it), then the list's bar and table on the page.
function ReportsSection({ title, all, children }) {
  return (
    <Section className="ruled section-more" headingLevel={2} title={title}
             aside={all && <Link className="link quiet sm section-all" to={all.to}>{all.label} →</Link>}>
      {children}
    </Section>
  );
}

// The workspace's reports: several saved items on one page with a title and
// notes, ready to print or share (made here, or from any item's Share dialog).
// A team's reports are the team's: every member sees them.
// Reports have no samples, so this is SectionList's bar and table without its "Samples hidden?"
// empty state: the workspace's own words for an empty list instead.
function YourReports({ rows, error, onRetry, onNew, onShare, team }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const pathOf = (r) => reportHref({ open: r.id });
  if (error) return <LoadFailed what="Couldn't load your reports." error={error} onRetry={onRetry} />;
  if (rows === null) return <Loading card />;
  if (rows.length === 0) {
    return (
      <EmptyState level={2} title="No reports yet"
                  body={`A report puts several models, diagrams, forecasts or analyses on one page, with your notes, ${team ? "for the team to read and print." : "to print or share as one link."} A failure report stays with its asset, on the History tab.`}
                  action={<button type="button" onClick={onNew}><PlusIcon /> New report</button>} help={HELP} />
    );
  }
  const shown = rows.filter((r) => matches(query, r.title, r.author, r.id));
  return (
    <>
      <SectionToolbar count={countText(shown.length, rows.length, ["report", "reports"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search the reports…" }} />
      <div className="lib list-rows maint-scroll">
        <table className="table">
          <thead>
            <tr>
              <th style={{ width: "44%" }}>Report</th>
              <th>Holds</th>
              <th className="lib-opt">Saved</th>
              <th><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id} className="is-clickable" onClick={rowOpen(navigate, pathOf(r))}>
                <td>
                  <RowLink to={pathOf(r)}>{r.title || "Untitled report"}</RowLink>
                  {r.author && <div className="text-muted sm">{r.author}</div>}
                </td>
                <td className="text-muted sm">{plural((r.sections || []).length, "item")}</td>
                <td className="text-muted sm lib-opt">{relativeTime(r.updated_at || r.created_at)}</td>
                <RowActions item={r} name={r.title || "Untitled report"} to={pathOf(r)}
                            actions={r.read_only ? [] : [
                              { id: "edit", label: "Edit", onSelect: () => navigate(reportHref({ open: r.id, edit: true })) },
                              !team && { id: "share", label: "Share…", onSelect: () => onShare(r) },
                            ].filter(Boolean)} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length === 0 && <EmptyState inline className="section-nomatch">Nothing matches.</EmptyState>}
    </>
  );
}

function SavedAnalyses() {
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    setError(null);
    listStrategyAnalyses().then((d) => setRows(d.analyses || [])).catch(setError);
  }, [attempt]);
  const open = (id) => navigate(`/strategy/analyses/${id}`);
  return (
    <ReportsSection title="Saved analyses" all={{ to: "/strategy", label: "Strategy" }}>
      {error ? <LoadFailed what="Couldn't load your saved analyses." error={error} onRetry={() => setAttempt((n) => n + 1)} />
        : rows === null ? (
        <Loading />
      ) : rows.length === 0 ? (
        <EmptyState inline>No saved analyses yet. Run a <Link to="/strategy">Strategy</Link> tool and save its result.</EmptyState>
      ) : (
        <>
          <SectionToolbar count={countText(rows.length, rows.length, ["analysis", "analyses"])} />
          <div className="lib list-rows maint-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: "36%" }}>Analysis</th>
                  <th className="lib-opt" style={{ width: 180 }}>Kind</th>
                  <th>Result</th>
                  <th className="lib-opt">Saved</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                <SampleGroups rows={rows} cols={5} render={(a) => (
                  <tr key={a.id} className="is-clickable" onClick={() => open(a.id)}>
                    <td>
                      <RowLink to={`/strategy/analyses/${a.id}`}>{itemName(a)}</RowLink>
                    </td>
                    <td className="lib-opt">{ANALYSIS_KINDS[a.kind] || a.kind}</td>
                    <td className="text-muted sm">{a.headline}</td>
                    <td className="text-muted sm lib-opt">{relativeTime(a.updated_at || a.created_at)}</td>
                    <RowActions item={a} to={`/strategy/analyses/${a.id}`} />
                  </tr>
                )} />
              </tbody>
            </table>
          </div>
        </>
      )}
    </ReportsSection>
  );
}

// Every live share link the user has made to this workspace's items, with
// what it shows. Public links are for Personal-workspace items for now.
function SharedLinks({ reports, inTeam }) {
  const navigate = useNavigate();
  const [links, setLinks] = useState(null);
  const [names, setNames] = useState({});
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    setError(null);
    listAllPublicLinks().then((d) => setLinks(d.links || [])).catch(setError);
    listReportItems().then((d) => {
      const out = {};
      for (const it of d.items || []) out[`${it.collection}:${it.artifact_id}`] = it.name;
      setNames(out);
    }).catch(() => {});
  }, [attempt]);
  const nameOf = (l) => (l.collection === "reports"
    ? (reports || []).find((r) => r.id === l.artifact_id)?.title || "Untitled report"
    : names[`${l.collection}:${l.artifact_id}`] || "Untitled");
  return (
    <ReportsSection title="Shared links">
      {error ? <LoadFailed what="Couldn't load your shared links." error={error} onRetry={() => setAttempt((n) => n + 1)} />
        : links === null ? (
        <Loading />
      ) : links.length === 0 ? (
        <EmptyState inline>{inTeam
          ? "Public links are for items in your Personal workspace for now, so this team has none. The team's reports are read here, by its members."
          : "No shared links yet. Use the Share button on a model, diagram, forecast, analysis or report to get a link anyone can open."}</EmptyState>
      ) : (
        <>
        <SectionToolbar count={countText(links.length, links.length, ["shared link", "shared links"])} />
        <div className="lib list-rows maint-scroll">
          <table className="table">
            <thead>
              <tr>
                <th style={{ width: "34%" }}>Shows</th>
                <th className="lib-opt">Kind</th>
                <th>Link</th>
                <th className="lib-opt">Made</th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {links.map((l) => {
                const inApp = itemPath(l.collection, l.artifact_id);
                return (
                  <tr key={l.token} className={inApp ? "is-clickable" : undefined} onClick={inApp ? rowOpen(navigate, inApp) : undefined}>
                    <td>
                      <div className="lib-name">
                        {inApp ? <RowLink to={inApp}>{nameOf(l)}</RowLink> : nameOf(l)}
                        {l.protected && <Chip>Password</Chip>}
                      </div>
                      {l.label && <div className="text-muted sm">{l.label}</div>}
                    </td>
                    <td className="lib-opt">{LINK_KIND[l.collection] || l.collection}</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <a href={l.path} target="_blank" rel="noreferrer">Open the shared page</a>
                      {l.expires_at && <div className="text-muted sm">until {formatDate(l.expires_at)}</div>}
                    </td>
                    <td className="text-muted sm lib-opt">{relativeTime(l.created_at)}</td>
                    <RowActions name={nameOf(l)} to={inApp || undefined}
                                actions={[{ id: "shared", label: "Open the shared page", onSelect: () => window.open(l.path, "_blank", "noreferrer") }]} />
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        </>
      )}
    </ReportsSection>
  );
}

// One report, in the page (not a dialog): View reads it as its readers will
// (and prints it); Edit is the composer. ``?open=<id>`` views it (an RCM
// decision's evidence links here), ``&edit=1`` edits it, ``?new=1`` (with
// ``&add=<collection>:<id>`` from an item's Share) starts a new one.
function OneReport({ reports, openId, editing, add, inTeam, onBack, onChanged }) {
  const navigate = useNavigate();
  const report = openId ? (reports || []).find((r) => r.id === openId) : null;
  const title = openId ? report?.title || "Report" : "New report";
  const go = (href) => navigate(href, { replace: true });
  const [sharing, setSharing] = useState(false);
  const [unsaved, setUnsaved] = useState(false);
  return (
    <div className="rc-page">
      <div className="rc-bar">
        <Link to="/reports" onClick={(e) => { e.preventDefault(); onBack(); }}>‹ All reports</Link>
        <h2 className="rc-bar-title">{title}</h2>
        {openId && (
          <div className="cluster">
            <SegmentedControl
              label="Read or change the report"
              value={editing ? "edit" : "view"}
              onChange={(v) => go(reportHref({ open: openId, edit: v === "edit" }))}
              options={[
                { value: "view", label: "View" },
                { value: "edit", label: report?.read_only ? "Details" : "Edit" },
              ]}
            />
            {report && !report.read_only && !inTeam && (
              <Button variant="secondary" size="sm" onClick={() => setSharing(true)}>Share</Button>
            )}
            {!editing && <button type="button" className="secondary sm" onClick={() => window.print()}>Print</button>}
          </div>
        )}
        {report && <p className="rc-bar-saved text-muted sm">{lastEditedText(report.updated_at, report.updated_by, "Report last edited")}</p>}
      </div>
      <Suspense fallback={<Loading card />}>
        {openId && !editing ? (
          <ReportPreview id={openId} />
        ) : (
          <ReportComposer
            key={openId || "new"}
            openId={openId}
            initial={add}
            // Done on a saved report shows it as its readers see it; Cancel on a new one goes back to the list.
            onClose={openId ? () => go(reportHref({ open: openId })) : onBack}
            onSaved={(id) => { onChanged(); if (id !== openId) go(reportHref({ open: id, edit: true })); }}
            onDeleted={() => { onChanged(); onBack(); }}
            onDirty={setUnsaved}
          />
        )}
      </Suspense>
      {sharing && report && (
        <ReportShareDialog reportId={report.id} title={report.title} unsaved={editing && unsaved} onClose={() => setSharing(false)} />
      )}
    </div>
  );
}

// Reports: what's been written up and shared, in one place: the user's
// reports (several items on one page), their saved analyses, and every live
// share link. ?open=<id> opens that report (an RCM decision's evidence links here).
export default function ReportsPage() {
  const { workspace, activeTeam } = useWorkspace() || {};
  const inTeam = Boolean(workspace && workspace !== "personal");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [reports, setReports] = useState(null);
  const [error, setError] = useState(null);
  const [sharing, setSharing] = useState(null); // the report whose row's Share… is open
  const [linksRead, setLinksRead] = useState(0); // read Shared links again once the dialog may have changed them
  const load = useCallback(() => {
    setError(null);
    listReports().then((d) => setReports(d.reports || [])).catch(setError);
  }, []);
  useEffect(() => load(), [load]);
  const openId = params.get("open") || "";
  const adding = params.get("new") === "1";
  const add = adding ? parseAdd(params.get("add")) : null;
  const back = () => { navigate("/reports"); load(); };
  if (openId || adding) {
    return (
      <div className="app">
        <OneReport reports={reports} openId={openId} editing={!openId || params.get("edit") === "1"} add={add} inTeam={inTeam}
                   onBack={back} onChanged={load} />
      </div>
    );
  }
  return (
    <div className="app">
      <SectionHeader
        title="Reports"
        purpose={inTeam
          ? "This team's reports and saved analyses, for every member."
          : "Your reports, saved analyses and everything you've shared."}
        help={HELP}
        primary={<button onClick={() => navigate(reportHref())}><PlusIcon /> New report</button>}
      />
      <YourReports rows={reports} error={error} onRetry={load}
                   onNew={() => navigate(reportHref())} onShare={setSharing} team={inTeam ? activeTeam?.name || "This team" : null} />
      <SavedAnalyses />
      <SharedLinks key={linksRead} reports={reports} inTeam={inTeam} />
      {sharing && (
        <ReportShareDialog reportId={sharing.id} title={sharing.title}
                           onClose={() => { setSharing(null); setLinksRead((n) => n + 1); }} />
      )}
    </div>
  );
}
