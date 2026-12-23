import { useEffect } from "react";
import { Link } from "react-router-dom";
import { trackEvent } from "../telemetry.js";
import { MCP_CONTACT } from "../appConfig.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { PasteIcon, RbdIcon, UploadIcon, WaveIcon } from "./icons.jsx";
import { SAMPLE_MODEL } from "../firstRun.js";
import { ShowMeHow } from "./Walkthrough.jsx";
import Card from "./ui/Card.jsx";
import Reason from "./ui/Reason.jsx";
import { useViewOnly } from "./ViewOnlyNote.jsx";

// First-run starts (#194). Each start reports one client event (allowlisted in
// backend/routers/telemetry.py), so first actions can be counted against
// signups. ``upload`` (#312) is only on Home's "Start here". ``saves``: it starts by saving a dataset,
// which a team you can only view doesn't take, so it's greyed there with the reason.
function starts({ sampleModelId }, { upload = false } = {}) {
  const list = [];
  if (upload) {
    list.push({
      key: "upload",
      saves: true,
      to: "/models/new?mode=data",
      icon: <UploadIcon />,
      title: "Upload a CSV or Excel file",
      body: "A column of times to failure, and a 0/1 column for units still running if you have one.",
      cta: "Upload",
      short: "Upload a file",
    });
  }
  list.push({
    key: "paste",
    saves: true,
    to: "/models/new?mode=paste",
    onClick: () => trackEvent("first_run_paste"),
    icon: <PasteIcon />,
    title: "Paste failure times",
    body: "Copy a column of times from a spreadsheet and fit a distribution, with a second column for units still running.",
    cta: "Paste data",
    short: "Paste failure times",
  });
  if (sampleModelId) {
    list.push({
      key: "sample",
      to: `/models/m/${sampleModelId}`,
      onClick: () => trackEvent("first_run_sample"),
      icon: <WaveIcon />,
      title: "Open a sample model",
      body:
        sampleModelId === SAMPLE_MODEL
          ? "A Weibull fit to 30 bearing failure times, with its probability plot and calculator."
          : "A model already fitted to sample data, with its plots and life metrics.",
      cta: "Open sample",
      short: "Open a sample model",
    });
  }
  list.push({
    key: "rbd",
    // A blank diagram, as the title says: the worked sample took people who wanted their own to one they
    // couldn't change (Dec 2026). It's the tour under the cards.
    to: "/systems/b",
    onClick: () => trackEvent("first_run_rbd"),
    icon: <RbdIcon />,
    title: "Build a block diagram",
    body: "Lay out blocks in series and parallel, each with its MTBF or a fitted model, and get the system's reliability.",
    cta: "New diagram",
    short: "Build a block diagram",
  });
  return list;
}

// The other ways in, under the starts: each named, with what you'd bring to it.
const others = ({ assets }) => [
  { to: "/models/recurrent/new", name: "Repairable models", what: "Equipment that fails, is repaired and runs again" },
  ...(assets ? [{ to: "/asset-register", name: "Assets", what: "An equipment list, or a failure to record" }] : []),
  { to: "/forecasts", name: "Forecasts", what: "A fleet's failures, and the spares to hold" },
  { to: "/strategy/test-planning", name: "Test planning", what: "How many units to test, and for how long" },
  { to: "/models/recurrent/new?start=trials", name: "Success or failure trials", what: "A design tried version by version" },
  { to: "/models/alt/new", name: "Accelerated life", what: "Units tested harder or hotter than in use" },
  { to: "/models/degradation", name: "Degradation", what: "Readings on their way to a limit" },
  { to: "/models/joint/new", name: "Condition and life", what: "Readings and failures of the same units" },
];

function AgentLine() {
  const { mcp } = useAppConfig();
  if (!mcp) {
    return (
      <p className="first-run-agent text-muted sm">
        Work from Claude or another AI agent? The MCP connector is available on request: email{" "}
        <a href={`mailto:${MCP_CONTACT}`}>{MCP_CONTACT}</a>.
      </p>
    );
  }
  return (
    <p className="first-run-agent text-muted sm">
      Work from Claude or another AI agent?{" "}
      <a href="/api-docs/mcp" onClick={() => trackEvent("first_run_agent")}>
        Connect it over MCP
      </a>
    </p>
  );
}

// Home's "Start here" (#312): upload, paste, a sample, a
// diagram. ``info`` is the first-run state (useFirstRun): the starts for an
// empty workspace, or false once the user has work of their own — then the
// starts stay, without the first-run line and the agent line.
export function StartHere({ info, sampleModelId = null }) {
  const { has } = useRoles();
  const viewOnly = useViewOnly();
  if (info === null) return null;
  const first = !!info;
  const ids = first ? info : { sampleModelId };
  return (
    <Card as="section" className="first-run" aria-labelledby="first-run-title">
      <h2 id="first-run-title">Start here</h2>
      {first && <p className="first-run-sub text-muted">Nothing saved yet. Pick one to get going.</p>}
      <div className="first-run-starts">
        {starts(ids, { upload: true }).map((s) => (viewOnly && s.saves ? (
          <Card size="inner" key={s.key} className="first-run-start is-off">
            <span className="first-run-ic">{s.icon}</span>
            <span className="first-run-start-body">
              <b>{s.title}</b>
              <Reason>{viewOnly}</Reason>
            </span>
          </Card>
        ) : (
          <Card as={Link} size="inner" key={s.key} className="first-run-start" to={s.to} onClick={s.onClick}>
            <span className="first-run-ic">{s.icon}</span>
            <span className="first-run-start-body">
              <b>{s.title}</b>
              <span className="text-muted">{s.body}</span>
            </span>
            <span className="first-run-cta">{s.cta} →</span>
          </Card>
        )))}
      </div>
      <ul className="first-run-others">
        {others({ assets: has.tree || has.maintenance }).map((o) => (
          <li key={o.to} className="stack items-start gap-0"><Link to={o.to}>{o.name}</Link><span className="text-muted sm">{o.what}</span></li>
        ))}
      </ul>
      {first && (
        <p className="first-run-more text-muted sm">
          Take a tour, on a sample:{" "}
          <ShowMeHow id="fit">Fit a model</ShowMeHow> ·{" "}
          <ShowMeHow id="replacement">Optimal replacement</ShowMeHow> ·{" "}
          <ShowMeHow id="rbd">Block diagram</ShowMeHow> ·{" "}
          <ShowMeHow id="fleet">Fleet forecast</ShowMeHow>
        </p>
      )}
      {first && <AgentLine />}
    </Card>
  );
}

// Home's compact version, once the workspace has work of its own: the same
// starts as one row of links.
export function StartHereCompact({ sampleModelId = null }) {
  const viewOnly = useViewOnly();
  return (
    <Card as="section" size="inner" pad="sm" className="first-run first-run-lite start-compact" aria-label="Start something new">
      <div className="cluster">
        <span className="first-run-lite-label">Start something new</span>
        {starts({ sampleModelId }, { upload: true }).map((s) => (viewOnly && s.saves ? (
          <span key={s.key} role="link" aria-disabled="true" aria-describedby="start-view-only" className="first-run-chip is-off">
            {s.icon}
            {s.short || s.title}
          </span>
        ) : (
          <Link key={s.key} className="first-run-chip" to={s.to} onClick={s.onClick}>
            {s.icon}
            {s.short || s.title}
          </Link>
        )))}
      </div>
      {viewOnly && <Reason id="start-view-only" under>{viewOnly} A file or pasted times can&rsquo;t be added here.</Reason>}
    </Card>
  );
}

// Activation metric: fire once, the moment a workspace shows its first
// life-data model of its own. localStorage-guarded so it reports a browser's
// first activation; storage that throws (private mode) just skips it.
const ACTIVATED_KEY = "reliafy_activated";
export function useActivation(rows) {
  const ownLife = (rows || []).some((r) => !r.is_sample && r.type === "life");
  useEffect(() => {
    if (!ownLife) return;
    try {
      if (localStorage.getItem(ACTIVATED_KEY) === "1") return;
      localStorage.setItem(ACTIVATED_KEY, "1");
    } catch {
      return;
    }
    trackEvent("activated");
  }, [ownLife]);
}
