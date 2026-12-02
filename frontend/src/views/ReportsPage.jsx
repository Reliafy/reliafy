import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { listAllPublicLinks, listReportItems, listReports, listStrategyAnalyses } from "../api.js";
import { formatDate } from "../dates.js";
import { relativeTime } from "../instrument.js";
import { itemPath } from "../navigation.js";
import Chip from "../components/ui/Chip.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { PlusIcon, SampleGroups, itemName } from "../components/LibRows.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import { parseAdd, reportHref } from "../reportComposer.js";
import Loading from "../components/ui/Loading.jsx";
import Panel from "../components/Panel.jsx";
import "../components/HomePanel.css";

const ReportComposer = lazy(() => import("../components/ReportComposer.jsx"));
const ReportPreview = lazy(() => import("../components/ReportPreview.jsx"));

const HELP = { guide: "share-your-work" };

const ANALYSIS_KIND = {
  optimal_replacement: "Optimal replacement",
  compare_two: "Two-model comparison",
  failure_finding: "Failure finding",
  demonstration_test: "Demonstration test",
  sequential_test: "Sequential test",
  on_condition_interval: "Check interval (P-F)",
  failure_finding_interval: "Test interval",
};

const LINK_KIND = {
  models: "Non-repairable model",
  recurrent_models: "Repairable model",
  alt_models: "Accelerated life model",
  fault_trees: "Fault tree",
  reliability_predictions: "Reliability prediction",
  degradation_models: "Degradation model",
  rbds: "Block diagram",
  strategy_analyses: "Strategy analysis",
  fleets: "Failure forecast",
  datasets: "Dataset",
  reports: "Report",
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// One list on the page: an inline Panel (its title, "All … →" at the right) with the table in a
// section of its own.
function ReportsPanel({ title, all, children }) {
  return (
    <Panel mode="inline" className="home-panel reports-panel" title={title} headingLevel={2}
           aside={all && <Link className="home-panel-all" to={all.to}>{all.label} →</Link>}>
      <Panel.Section label={title}>{children}</Panel.Section>
    </Panel>
  );
}

// The workspace's reports: several saved items on one page with a title and
// notes, ready to print or share (made here, or from any item's Share dialog).
// A team's reports are the team's: every member sees them.
function YourReports({ rows, error, onRetry, onOpen, onNew, team }) {
  return (
    <ReportsPanel title={team ? `${team}'s reports` : "Your reports"}>
      {error ? <LoadFailed what="Couldn't load your reports." error={error} onRetry={onRetry} /> : rows === null ? (
        <Loading card />
      ) : rows.length === 0 ? (
        <div className="card empty">
          <p>
            No reports yet. A report puts several models, diagrams, forecasts or analyses on one page, with
            your notes, {team ? "for the team to read and print." : "to print or share as one link."}
          </p>
          <button type="button" onClick={onNew}><PlusIcon /> New report</button>
        </div>
      ) : (
        <div className="lib maint-scroll">
          <table className="lib-table">
            <thead>
              <tr>
                <th style={{ width: "44%" }}>Report</th>
                <th>Holds</th>
                <th className="lib-opt">Saved</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="lib-row" onClick={() => onOpen(r.id)}>
                  <td>
                    <button type="button" className="linkish lib-name" onClick={(e) => { e.stopPropagation(); onOpen(r.id); }}>
                      {r.title || "Untitled report"}
                    </button>
                    {r.author && <div className="lib-date">{r.author}</div>}
                  </td>
                  <td className="lib-date">{plural((r.sections || []).length, "item")}</td>
                  <td className="lib-date lib-opt">{relativeTime(r.updated_at || r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ReportsPanel>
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
    <ReportsPanel title="Saved analyses" all={{ to: "/strategy", label: "Strategy" }}>
      {error ? <LoadFailed what="Couldn't load your saved analyses." error={error} onRetry={() => setAttempt((n) => n + 1)} />
        : rows === null ? (
        <Loading card />
      ) : rows.length === 0 ? (
        <div className="card empty"><p>No saved analyses yet. Run a <Link to="/strategy">Strategy</Link> tool and save its result.</p></div>
      ) : (
        <div className="lib maint-scroll">
          <table className="lib-table">
            <thead>
              <tr>
                <th style={{ width: "36%" }}>Analysis</th>
                <th className="lib-opt" style={{ width: 180 }}>Kind</th>
                <th>Result</th>
                <th className="lib-opt">Saved</th>
              </tr>
            </thead>
            <tbody>
              <SampleGroups rows={rows} cols={4} render={(a) => (
                <tr key={a.id} className="lib-row" onClick={() => open(a.id)}>
                  <td>
                    <Link className="lib-name lib-link" to={`/strategy/analyses/${a.id}`} onClick={(e) => e.stopPropagation()}>
                      {itemName(a)}
                    </Link>
                  </td>
                  <td className="lib-opt">{ANALYSIS_KIND[a.kind] || a.kind}</td>
                  <td className="lib-date">{a.headline}</td>
                  <td className="lib-date lib-opt">{relativeTime(a.updated_at || a.created_at)}</td>
                </tr>
              )} />
            </tbody>
          </table>
        </div>
      )}
    </ReportsPanel>
  );
}

// Every live share link the user has made to this workspace's items, with
// what it shows. Public links are for Personal-workspace items for now.
function SharedLinks({ reports, inTeam }) {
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
    <ReportsPanel title="Shared links">
      {error ? <LoadFailed what="Couldn't load your shared links." error={error} onRetry={() => setAttempt((n) => n + 1)} />
        : links === null ? (
        <Loading card />
      ) : links.length === 0 ? (
        <div className="card empty">
          {inTeam ? (
            <p>
              Public links are for items in your Personal workspace for now, so this team has none.
              The team's reports are read here, by its members.
            </p>
          ) : (
            <p>No shared links yet. Use the Share button on a model, diagram, forecast, analysis or report to get a link anyone can open.</p>
          )}
        </div>
      ) : (
        <div className="lib maint-scroll">
          <table className="lib-table">
            <thead>
              <tr>
                <th style={{ width: "34%" }}>Shows</th>
                <th className="lib-opt">Kind</th>
                <th>Link</th>
                <th className="lib-opt">Made</th>
              </tr>
            </thead>
            <tbody>
              {links.map((l) => {
                const inApp = itemPath(l.collection, l.artifact_id);
                return (
                  <tr key={l.token}>
                    <td>
                      <div className="lib-name">
                        {inApp ? <Link to={inApp}>{nameOf(l)}</Link> : nameOf(l)}
                        {l.protected && <Chip>Password</Chip>}
                      </div>
                      {l.label && <div className="lib-date">{l.label}</div>}
                    </td>
                    <td className="lib-opt">{LINK_KIND[l.collection] || l.collection}</td>
                    <td>
                      <a href={l.path} target="_blank" rel="noreferrer">Open the shared page</a>
                      {l.expires_at && <div className="lib-date">until {formatDate(l.expires_at)}</div>}
                    </td>
                    <td className="lib-date lib-opt">{relativeTime(l.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </ReportsPanel>
  );
}

// One report, in the page (not a dialog): View reads it as its readers will
// (and prints it); Edit is the composer. ``?open=<id>`` views it (an RCM
// decision's evidence links here), ``&edit=1`` edits it, ``?new=1`` (with
// ``&add=<collection>:<id>`` from an item's Share) starts a new one.
function OneReport({ reports, openId, editing, add, onBack, onChanged }) {
  const navigate = useNavigate();
  const report = openId ? (reports || []).find((r) => r.id === openId) : null;
  const title = openId ? report?.title || "Report" : "New report";
  const go = (href) => navigate(href, { replace: true });
  return (
    <div className="rc-page">
      <div className="rc-bar">
        <Link to="/reports" onClick={(e) => { e.preventDefault(); onBack(); }}>‹ All reports</Link>
        <h2 className="rc-bar-title">{title}</h2>
        {openId && (
          <div className="rc-bar-acts">
            <SegmentedControl
              label="Read or change the report"
              value={editing ? "edit" : "view"}
              onChange={(v) => go(reportHref({ open: openId, edit: v === "edit" }))}
              options={[
                { value: "view", label: "View" },
                { value: "edit", label: report?.read_only ? "Details" : "Edit" },
              ]}
            />
            {!editing && <button type="button" className="secondary sm" onClick={() => window.print()}>Print</button>}
          </div>
        )}
      </div>
      <Suspense fallback={<Loading card />}>
        {openId && !editing ? (
          <ReportPreview id={openId} />
        ) : (
          <ReportComposer
            key={openId || "new"}
            openId={openId}
            initial={add}
            onClose={onBack}
            onSaved={(id) => { onChanged(); if (id !== openId) go(reportHref({ open: id, edit: true })); }}
            onDeleted={() => { onChanged(); onBack(); }}
          />
        )}
      </Suspense>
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
        <OneReport reports={reports} openId={openId} editing={!openId || params.get("edit") === "1"} add={add}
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
      <YourReports rows={reports} error={error} onRetry={load} onOpen={(id) => navigate(reportHref({ open: id }))}
                   onNew={() => navigate(reportHref())} team={inTeam ? activeTeam?.name || "This team" : null} />
      <SavedAnalyses />
      <SharedLinks reports={reports} inTeam={inTeam} />
    </div>
  );
}
