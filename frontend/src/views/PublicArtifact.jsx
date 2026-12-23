import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import Logo from "../components/Logo.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { useAuth } from "../AuthProvider.jsx";
import ResultView from "../components/ResultView.jsx";
import JointResultView from "../components/JointResultView.jsx";
import ModelFrame, { AnswerLine } from "../components/model/ModelFrame.jsx";
import { answerParts, sharedFigures } from "../modelFrame.js";
import AltResultView from "../components/AltResultView.jsx";
import FaultTreeResult from "../components/FaultTreeResult.jsx";
import PredictionResult from "../components/PredictionResult.jsx";
import MaintainabilityResult from "../components/MaintainabilityResult.jsx";
import { SELF_HOSTED } from "../firebase.js";
import { degradationAnswer } from "../degradationFrame.js";
import DegradationResultView from "../components/DegradationResultView.jsx";
import RecurrentResultView from "../components/RecurrentResultView.jsx";
import { recurrentAnswer } from "../recurrentResults.js";
import ReplacementResult from "../components/ReplacementResult.jsx";
import CompareResult from "../components/CompareResult.jsx";
import FfiResult from "../components/FfiResult.jsx";
import CalendarReplacementResult from "../components/CalendarReplacementResult.jsx";
import OverhaulReplaceResult from "../components/OverhaulReplaceResult.jsx";
import ReleaseResult from "../components/ReleaseResult.jsx";
import DemoTestResult from "../components/DemoTestResult.jsx";
import { SequentialResult } from "../components/SequentialTestPlan.jsx";
import { ComparisonResult } from "../components/ComparisonPlan.jsx";
import IntervalAnalysisResult from "../components/IntervalAnalysisResult.jsx";
import PreviewTable from "../components/PreviewTable.jsx";
import { publicRbdAnswer } from "../rbdCalcText.js";
import { figuresDateText, shareExpiryText, sharedRowsHeading } from "../sharedRows.js";
import PublicRbd from "../components/PublicRbd.jsx";
import ReportView from "./PublicReport.jsx";
import { PYTHON_EXPORT_TIP, downloadPublicModelPython, downloadPublicRbdPython, getPublicArtifact, unlockPublicLink } from "../api.js";
import DownloadPythonItem from "../components/model/DownloadPythonItem.jsx";
import { installPrintFit } from "../printFit.js";
import { drawChartAt } from "../chartRedraw.js";
import { rangeLevelText } from "../levels.js";
import "./Predictions.css";
import "./Maintainability.css";
import "./PublicPage.css";
import Loading from "../components/ui/Loading.jsx";
import { expectedTitle, formatCount, formatExpected, formatFailureChance, formatNumber, formatRange } from "../format.js";
import { forecastAssumptions, carriedUseText, modelDataText, warrantyLeftOutText } from "../fleetAssumptions.js";
import { formatCost, workspaceCurrency } from "../money.js";
import { showAsIssued } from "../asIssued.js";
import { issueName } from "../reportIssues.js";
import { chartBars, firstYear, rangeText } from "../fleetStrategy.js";
import { workspaceToday } from "../workspaceDate.js";
import { formatDate } from "../dates.js";
import Callout from "../components/ui/Callout.jsx";
import FleetStrategyCard from "../components/FleetStrategy.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import ForecastPeriods from "../components/ForecastPeriods.jsx";
import SparesAnswer from "../components/SparesAnswer.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import { sparesTermsText } from "../sparesPlan.js";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import Field from "../components/ui/Field.jsx";
import { TextInput } from "../components/ui/Controls.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";

import Card from "../components/ui/Card.jsx";
// Public, read-only view of a shared artifact (/p/:token) — no account
// needed. Renders the same payloads as the in-app detail pages through the
// same presentational components. This route is its own lazy chunk so the
// marketing pages don't inherit its Plotly dependency. The page is
// deliberately bare — just the brand bar and the content, no marketing nav
// or footer — because it's what an owner (or their agent) hands to a client
// or colleague. The one prompt is "Create free account" at the bar's right,
// for visitors who aren't signed in (never with sign-in off: the self-hosted
// app has no accounts to create). A model leads with its answer line (labelled
// figures and bounds; no sentence reading them). A report (#30) is several items on one
// page, each rendered by the same Body. Every share page prints cleanly
// (PublicPage.css, printFit.js).

const KIND_LABEL = {
  models: "Fitted non-repairable model",
  datasets: "Dataset",
  degradation_models: "Degradation model",
  strategy_analyses: "Strategy analysis",
  fleets: "Fleet failure forecast",
  rbds: "Reliability block diagram",
  recurrent_models: "Repairable model",
  alt_models: "Accelerated life model",
  fault_trees: "Fault tree",
  reliability_predictions: "Reliability prediction",
  maintainability_predictions: "Maintainability prediction",
  reports: "Report",
};
// A report as it is now, and an issue of one, as it was: the same page.
const REPORTS = new Set(["reports", "report_issues"]);

// The model's figures and bounds, labelled (no sentence reading them): the lives first and large, in words, since
// whoever was sent the link may not know a B10; the distribution, its shape and the data on the line under them.
function ModelAnswer({ result, split = null }) {
  const { stats, rest } = sharedFigures(answerParts(result, { split }));
  return (
    <>
      {stats.length > 0 && <ResultSummary className="mt-3 mb-2" stats={stats} />}
      <AnswerLine parts={rest} />
    </>
  );
}

const art = (data) => data.artifact || {};

const LONG_LIST = 12; // the rows a report lists before "Show them all"

// ``inApp``: a report read in the workspace, which has the forecast's cost and planned replacements as its
// own page does. The share page leaves them out, and the card says so.
function FleetView({ a, inApp }) {
  const f = a.forecast || {};
  const unit = f.unit || "";
  const today = workspaceToday();
  const carried = carriedUseText({ start: f.start_date, today });
  const returns = f.out_of_warranty != null; // a warranty limit applied: the failures counted are returns
  // How many units each row stands for, when any stands for more than one.
  const counted = (a.items || []).some((it) => Number(it.count) > 1);
  // Rates that differ between the items: each row says its own.
  const ownRates = new Set((f.per_item || []).map((r) => r.rate_used).filter((v) => v != null)).size > 1;
  // Next year's budget first, then the whole horizon. The cost only where the cost table is.
  const year = f.status === "ok" ? firstYear(f) : null;
  const money = (v) => formatCost(v, workspaceCurrency(), { sig: 3 });
  const level = rangeLevelText(f.interval_level ?? "P10–P90");
  // A long list starts with the items most likely to fail.
  const [allItems, setAllItems] = useState(false);
  const chance = Object.fromEntries((f.per_item || []).map((p) => [p.id, p.prob_any ?? 0]));
  const long = (a.items || []).length > LONG_LIST + 5;
  const items = long && !allItems ? [...a.items].sort((p, q) => (chance[q.id] ?? 0) - (chance[p.id] ?? 0)).slice(0, LONG_LIST) : a.items || [];
  return (
    <>
      {f.status === "stale" && (
        <Card className="note">{f.reason || "The linked non-repairable model is unavailable."}</Card>
      )}
      {f.status === "ok" && (
        <ResultSummary
          className="mt-4"
          stats={[
            year?.planned && { label: `Planned replacements, ${year.when}`, value: formatExpected(year.planned.expected, { approx: true }),
                               hint: rangeText(year.planned, formatExpected) && `${level}: ${rangeText(year.planned, formatExpected)}` },
            year?.failures && { label: `Failures, ${year.when}`, value: formatExpected(year.failures.expected, { approx: true }),
                                hint: rangeText(year.failures, formatExpected) && `${level}: ${rangeText(year.failures, formatExpected)}` },
            inApp && year?.cost && { label: `Cost, ${year.when}`, value: `≈ ${money(year.cost.expected)}`, hint: `${level}: ${rangeText(year.cost, money)}` },
            year ? { label: `${returns ? "Expected warranty returns" : "Expected failures"}, ${f.periods} ${f.period_label}`,
                     value: formatExpected(f.expected), title: expectedTitle(f.expected),
                     hint: `${level}: ${formatRange(f.interval?.[0], f.interval?.[1], formatExpected)}` }
              : { label: returns ? "Expected warranty returns" : "Expected failures", value: formatExpected(f.expected), title: expectedTitle(f.expected) },
            !year && { label: `Likely range (${level} two-sided)`, value: formatRange(f.interval?.[0], f.interval?.[1], formatExpected) },
            !year && { label: "Horizon", value: `${f.periods} ${f.period_label}` },
          ]}
        >
          {warrantyLeftOutText(f)}
        </ResultSummary>
      )}
      {/* The life it was worked out from, by name and data: beside a report's other models it may not be the same one. */}
      {f.status === "ok" && f.model_name && <p className="text-muted mb-0" data-testid="forecast-model">Model: <b>{f.model_name}</b>{modelDataText(f.model_split)}</p>}
      {f.status === "ok" && (
        <p className="text-muted mt-0">
          Assumes {forecastAssumptions({ settings: a.settings, items: a.items, repairable: a.model_kind === "recurrent", unit, today }).join(" · ")}
          {f.start_date ? `. From ${formatDate(f.start_date)}` : ""}
        </p>
      )}
      {f.status === "ok" && (f.warnings || []).map((w) => <Callout key={w} tone="warning" role={null}>{w}</Callout>)}
      {f.status === "ok" && (f.per_period || []).some((v) => v > 0) && (
        <Card className="mt-4">
          <h2>Expected {returns ? "returns" : chartBars(f).planned ? "failures and planned replacements" : "failures"} per {chartBars(f).word}</h2>
          <ForecastChart forecast={f} returns={returns} ranges height={300} />
          {/* Open: on paper a folded table is left out, and its figures are what a reader copies. */}
          <ForecastPeriods forecast={f} returns={returns} open />
        </Card>
      )}
      {inApp && f.status === "ok" && (f.strategy?.kind === "age" || f.strategy?.total?.cost) && (
        <FleetStrategyCard forecast={f} note="Shown here and when printed; the report’s shared link leaves this table out." />
      )}
      {f.status === "ok" && f.spares?.status === "ok" && (
        <Card className="mt-4" data-testid="shared-spares">
          <h2>Spares: how many to hold</h2>
          <p className="text-muted">{sparesTermsText(f.spares, f.period_label)}</p>
          <SparesAnswer forecast={f} />
        </Card>
      )}
      {(a.items || []).length > 0 && (
        <Card className="mt-4">
          <h2>Items</h2>
          {carried && <p className="text-muted">{carried}</p>}
          {long && (
            <p className="text-muted">
              {allItems ? `All ${formatCount(a.items.length)} items.` : `The ${LONG_LIST} most likely to fail, of ${formatCount(a.items.length)}.`}{" "}
              <button type="button" className="link" onClick={() => setAllItems(!allItems)}>{allItems ? "Show fewer" : "Show them all"}</button>
            </p>
          )}
          <ScrollCue className="table-scroll"><table className="table">
            <thead>
              <tr>
                <th>Item</th>
                {counted && <th>Units</th>}
                <th>Current use{unit ? ` (${unit})` : ""}</th>
                {ownRates && <th>Use a {String(f.period_label || "periods").replace(/s$/i, "")}{unit ? ` (${unit})` : ""}</th>}
                <th>P(failure)</th>
                <th>Expected {returns ? "returns" : "failures"}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const r = (f.per_item || []).find((p) => p.id === it.id) || {};
                return (
                  <tr key={it.id} className="is-clickable">
                    <td>{it.name}</td>
                    {counted && <td className="lib-n">{formatCount(it.count ?? 1)}</td>}
                    <td className="lib-n">{formatCount(it.current_use)}</td>
                    {ownRates && <td className="lib-n">{r.rate_used == null ? "—" : formatNumber(r.rate_used, { sig: 6 })}</td>}
                    <td className="lib-n">{formatFailureChance(r.prob_any)}</td>
                    <td className="lib-n" title={expectedTitle(r.expected)}>{formatExpected(r.expected)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table></ScrollCue>
        </Card>
      )}
    </>
  );
}

// Exported for Reports' View (a report read inside the app), which renders sections the same way.
export function Body({ collection, a, framed = false, inApp = false }) {
  switch (collection) {
    case "models": {
      // A condition and life model is shared from the models collection too.
      const view = a.kind === "joint"
        ? <JointResultView results={a.results} name={a.name} />
        // On a page of its own a fitted life opens on the Calculator, its reliability by age: whoever was sent the
        // link reads that first, and the probability plot (is it a good fit?) is a tab away.
        : <ResultView result={a.results} name={a.name} split={a.results?.split || null}
                      tab={framed && (a.results?.kind || "distribution") === "distribution" ? "calc" : undefined} />;
      // A model in a report: the same tabs, in a card of their own height. A chance per check has no
      // tabs and is only as tall as its figures.
      if (framed || a.results?.kind === "per_demand") return view;
      return <div className="mf-standalone">{view}</div>;
    }
    case "alt_models":
      // In a report only: the model's tabs (no Calculator: it asks the server).
      return <div className="mf-standalone"><AltResultView results={a.results} name={a.name} /></div>;
    case "fault_trees":
      return (
        <Card>
          {a.analysis ? <FaultTreeResult result={a.analysis} name={a.name} />
            : <p className="text-muted">{a.analysis_error || "This fault tree couldn't be analysed."}</p>}
        </Card>
      );
    case "reliability_predictions":
      return <Card><PredictionResult results={a.results} name={a.name} /></Card>;
    case "maintainability_predictions":
      return <Card><MaintainabilityResult result={a.results} shared /></Card>;
    case "degradation_models": {
      const view = <DegradationResultView results={a.results} name={a.name} timeZero={a.time_zero} />;
      // A shared page: the model frame's tabs; a model in a report: the same
      // tabs, in a card of their own height.
      return framed ? view : <div className="mf-standalone">{view}</div>;
    }
    case "recurrent_models": {
      const view = <RecurrentResultView results={a.results} name={a.name} />;
      // Framed on its own share page; in a report, the same tabs in a card of their own height.
      return framed ? view : <div className="mf-standalone">{view}</div>;
    }
    case "strategy_analyses":
      return (
        <Card>
          {a.kind === "optimal_replacement" && <ReplacementResult result={a.results} name={a.name} />}
          {a.kind === "compare_two" && <CompareResult result={a.results} name={a.name} />}
          {a.kind === "failure_finding" && <FfiResult result={a.results} />}
          {a.kind === "calendar_replacement" && <CalendarReplacementResult result={a.results} />}
          {a.kind === "overhaul_replace" && <OverhaulReplaceResult result={a.results} name={a.name} />}
          {a.kind === "release_time" && <ReleaseResult result={a.results} name={a.name} />}
          {a.kind === "demonstration_test" && <DemoTestResult result={a.results} />}
          {a.kind === "sequential_test" && <SequentialResult result={a.results} />}
          {a.kind === "comparison_test" && <ComparisonResult result={a.results} />}
          {(a.kind === "on_condition_interval" || a.kind === "failure_finding_interval") && (
            <IntervalAnalysisResult kind={a.kind} result={a.results} />
          )}
        </Card>
      );
    case "datasets":
      return (
        <Card>
          {a.preview?.length ? (
            <>
              <div className="ds-section-h">{a.measurements ? "Life data · " : ""}{sharedRowsHeading(a.preview.length, a.n_rows)}</div>
              <PreviewTable columns={a.preview_columns} rows={a.preview} className="pub-rows" />
            </>
          ) : (
            <p className="text-muted">No preview available.</p>
          )}
          {a.measurements?.preview?.length > 0 && (
            <>
              <div className="ds-section-h">Measurements · {sharedRowsHeading(a.measurements.preview.length, a.measurements.n_rows, "readings")}</div>
              <PreviewTable columns={a.measurements.preview_columns} rows={a.measurements.preview} className="pub-rows" />
            </>
          )}
        </Card>
      );
    case "fleets":
      return <FleetView a={a} inApp={inApp} />;
    case "rbds":
      return <PublicRbd a={a} />;
    default:
      return <EmptyState body="This artifact type doesn't have a public view." />;
  }
}

// A protected link's unlock token lives for the tab (sessionStorage), so a
// reload doesn't ask again; storage can be unavailable (private modes).
const unlockKey = (token) => `reliafy.unlock.${token}`;
function readUnlock(token) {
  try {
    return sessionStorage.getItem(unlockKey(token)) || null;
  } catch {
    return null;
  }
}
function storeUnlock(token, value) {
  try {
    if (value) sessionStorage.setItem(unlockKey(token), value);
    else sessionStorage.removeItem(unlockKey(token));
  } catch {
    /* the unlock still works for this page view */
  }
}

const LockIcon = () => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="4.5" y="10.5" width="15" height="10" rx="2" />
    <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
  </svg>
);

// The password prompt for a protected link. It knows nothing about what's
// behind it (the server reveals nothing before unlock), so it names nothing.
function PasswordGate({ token, onUnlocked }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const onSubmit = async (e) => {
    e.preventDefault();
    if (!password) return;
    setBusy(true);
    setError(null);
    try {
      const { unlock_token: unlock } = await unlockPublicLink(token, password.trim());
      onUnlocked(unlock);
    } catch (err) {
      setError(err.status === 401 ? "That password isn't right." : err.message);
      setBusy(false);
    }
  };

  return (
    <Card as="form" className="share-gate" onSubmit={onSubmit}>
      <div className="share-gate-icon"><LockIcon /></div>
      <h2>This share is password-protected</h2>
      <p className="text-muted">Enter the password you were sent with the link.</p>
      <Field label="Password">
        <TextInput
          type="password"
          autoFocus
          autoComplete="off"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </Field>
      {error && <Callout tone="danger">{error}</Callout>}
      <button type="submit" disabled={busy || !password}>{busy ? "Checking…" : "Unlock"}</button>
    </Card>
  );
}

export default function PublicArtifact() {
  const { token } = useParams();
  const { user, loading } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [locked, setLocked] = useState(false);
  const [unlock, setUnlock] = useState(() => readUnlock(token));

  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    setLocked(false);
    getPublicArtifact(token, unlock)
      .then((d) => {
        if (!live) return;
        showAsIssued(d.artifact?.as_of);
        setData(d);
      })
      .catch((e) => {
        if (!live) return;
        if (e.passwordRequired) {
          // No unlock yet, or it expired / the password was changed.
          if (unlock) {
            storeUnlock(token, null);
            setUnlock(null);
          }
          setLocked(true);
        } else {
          setError(e.message);
        }
      });
    return () => {
      live = false;
      showAsIssued(null);
    };
  }, [token, unlock]);

  const onUnlocked = (value) => {
    storeUnlock(token, value);
    setUnlock(value);
  };

  // Share links are private to whoever holds them: keep them out of search.
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex";
    document.head.appendChild(meta);
    return () => meta.remove();
  }, []);

  // Charts and diagrams fit the paper when the page is printed.
  useEffect(() => installPrintFit(".public-page", drawChartAt), []);

  // Name the tab after the shared artifact (the SPA shell's title is generic).
  useEffect(() => {
    if (!data?.artifact?.name) return undefined;
    const previous = document.title;
    const kind = data.artifact.issue ? issueName(data.artifact.issue) : KIND_LABEL[data.collection] || "Analysis";
    document.title = `${data.artifact.name} — ${kind} · Reliafy`;
    return () => {
      document.title = previous;
    };
  }, [data]);

  const dates = data ? [figuresDateText(data.collection, data.artifact), shareExpiryText(data.expires_at)].filter(Boolean) : [];

  return (
    <div className="landing public-page">
      <header className="landing-nav share-bar">
        <Link className="brand" to="/">
          <Logo size={26} />
          <span className="brand-name">Reliafy</span>
        </Link>
        {/* Only once auth has settled, so a signed-in viewer never sees it flash. */}
        {!SELF_HOSTED && !loading && !user && (
          <Link className="cta cta-solid" to="/login?signup">Create free account</Link>
        )}
      </header>
      <main className="public-artifact">
        {error && (
          <EmptyState level={2} title="Link unavailable" body={error} style={{ margin: "3rem auto", maxWidth: 520 }} />
        )}
        {locked && !error && <PasswordGate token={token} onUnlocked={onUnlocked} />}
        {!error && !locked && !data && (
          <div style={{ margin: "3rem auto", maxWidth: 520 }}><Loading card /></div>
        )}
        {dates.length > 0 && <p className="text-muted sm public-app share-dates">{dates.join(" · ")}</p>}
        {data && REPORTS.has(data.collection) && (
          <div className="app public-app">
            <ReportView report={data.artifact} sharedBy={data.shared_by} Item={Body} />
          </div>
        )}
        {data && data.collection === "models" && (
          // A shared model: the model page's frame, read-only (no actions).
          <ModelFrame
            className="public-app"
            crumbs={[{ label: `${art(data).kind === "joint" ? "Condition and life model" : KIND_LABEL.models} · shared by ${data.shared_by} · view only` }]}
            title={data.artifact.name}
            answer={<ModelAnswer result={art(data).kind === "joint" ? { ...art(data).results, kind: "joint" } : art(data).results}
                                 split={art(data).results?.split || null} />}
            menu={<DownloadPythonItem download={() => downloadPublicModelPython(token, unlock)} />}
          >
            <Body collection={data.collection} a={data.artifact} framed />
          </ModelFrame>
        )}
        {data && data.collection === "degradation_models" && (
          // A shared degradation model: the same frame, read-only.
          <ModelFrame
            className="public-app"
            crumbs={[{ label: `${KIND_LABEL.degradation_models} · shared by ${data.shared_by} · view only` }]}
            title={data.artifact.name}
            answer={degradationAnswer(data.artifact.results, { timeZero: data.artifact.time_zero })}
            menu={<DownloadPythonItem download={() => downloadPublicModelPython(token, unlock)} />}
          >
            <Body collection={data.collection} a={data.artifact} framed />
          </ModelFrame>
        )}
        {data && data.collection === "recurrent_models" && (
          // A shared repairable model: the model page's frame, read-only.
          <ModelFrame
            className="public-app"
            crumbs={[{ label: `${KIND_LABEL.recurrent_models} · shared by ${data.shared_by} · view only` }]}
            title={data.artifact.name}
            answer={recurrentAnswer(art(data).results || {})}
            menu={<DownloadPythonItem download={() => downloadPublicModelPython(token, unlock)} />}
          >
            <Body collection={data.collection} a={data.artifact} framed />
          </ModelFrame>
        )}
        {data && !REPORTS.has(data.collection) && data.collection !== "models" && data.collection !== "degradation_models" && data.collection !== "recurrent_models" && (
          <div className="app public-app">
            <PageHeader
              title={data.artifact.name}
              meta={<>{KIND_LABEL[data.collection] || "Analysis"} · shared by {data.shared_by} · view only</>}
              menu={data.collection === "rbds" && (
                <DownloadPythonItem download={() => downloadPublicRbdPython(token, unlock)} title={PYTHON_EXPORT_TIP} />
              )}
            >
              {data.collection === "rbds" && <AnswerLine parts={publicRbdAnswer(data.artifact)} />}
            </PageHeader>
            <Body collection={data.collection} a={data.artifact} />
          </div>
        )}
      </main>
    </div>
  );
}

