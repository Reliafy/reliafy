import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { getHomeSummary, listDueTasks } from "../api.js";
import { cardFailed, homeFromSummary } from "../homeSummary.js";
import { SAMPLE_MODEL, useFirstRun } from "../firstRun.js";
import { TYPE_LABEL } from "../modelRows.js";
import {
  ATTENTION_ROWS, RECENT_ROWS, attentionFailed, attentionReady, attentionRest, attentionRows, dueRows, fleetRows,
  lateFigures, lateSummary, maintenanceRecent, otherRecent, planFigures, recentFor, recentRows, sparesFigure, sparesNoneShort, sparesRows,
  startersPlace, waitingFigures, workTodayRows,
} from "../home.js";
import { PACKAGES_PATH } from "../maintenanceOrders.js";
import { APPROVALS_PATH, waitingRows } from "../approvals.js";
import { APPROVALS_LABEL, RBDS_LABEL, RBDS_PATH, homeCards } from "../navigation.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { openedRecently, pagesOpened } from "../recentOpened.js";
import { SectionHeader } from "../components/SectionPage.jsx";
import { RolesCard } from "../components/RolePicker.jsx";
import { StartHere, StartHereCompact, useActivation } from "../components/FirstRun.jsx";
import WhatChangedPanel, { ChangeList } from "../components/WhatChanged.jsx";
import UnsavedFitReminder from "../components/UnsavedFitReminder.jsx";
import TeamInvites from "../components/TeamInvites.jsx";
import Loading from "../components/ui/Loading.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { partsPath, partsShown } from "../redirects.js";
import {
  DUE_HORIZON_KEY, ORDERS_PATH, dueDays, dueHorizonOf, dueHorizonParams, dueWithinText, ordersPath,
} from "../maintenanceOrders.js";
import { rememberHorizon, rememberedHorizon } from "../horizon.js";
import DueHorizon from "../components/DueHorizon.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";

const CARD_ROWS = 5;

// What a Maintenance card says when its work couldn't be read: not "nothing
// due", which would be a guess.
const NO_OVERVIEW = <>Couldn't load the maintenance work. <Link to={ORDERS_PATH}>Open Maintenance</Link> to see it.</>;

// One of Home's lists: a heading (with a link to the whole list, or a note),
// then rows in the "What changed" style, or `empty` when there are none.
// While `loading`, placeholder rows: the empty sentence is only for an answer
// that has arrived. `failed` ({ text, onRetry }): part of what it reads
// couldn't be loaded: the error card (LoadFailed) with Try again, then any
// rows that did load, and never the empty sentence.
function HomeList({ id, title, note, all, rows, empty, loading = false, failed = null, children }) {
  return (
    <section className="wc-panel home-list" aria-labelledby={id} data-card={id}>
      <div className="recent-models-head">
        <h2 id={id}>{title}</h2>
        {note && <span className="home-note text-muted">{note}</span>}
        {all && <Link className="link quiet sm" to={all.to}>{all.label} →</Link>}
      </div>
      {failed && !loading && <LoadFailed error={failed.text} onRetry={failed.onRetry} />}
      {(loading || !failed || rows.length > 0 || children) && (
        <div className="wc-card">
          {children}
          {loading ? <Loading label={`Loading ${title}…`} />
            : rows.length > 0 ? <ChangeList rows={rows} /> : !failed && empty && <EmptyState inline className="home-note">{empty}</EmptyState>}
        </div>
      )}
    </section>
  );
}

// Home before its lists are in: it doesn't yet know which sections it will
// have, so grey cards with no headings.
function HomeWaiting() {
  return (
    <div className="view-loading" role="status">
      <span className="sr-only">Loading…</span>
      {[4, 6].map((rows) => (
        <section className="wc-panel home-list" key={rows} aria-hidden="true">
          <div className="recent-models-head"><span className="wait-bar home-wait-title" /></div>
          <div className="wc-card"><Loading rows={rows} label={null} /></div>
        </section>
      ))}
    </div>
  );
}

// "6 of 35 · Show all 35", then where the other rows are listed; shown all, "Show fewer". The rest
// may have no page of their own (a critical spare with Parts and stock off, SPC-J07), so they open here.
function AttentionNote({ rows, all, onAll }) {
  const pages = attentionRest(rows);
  if (all) {
    return <button type="button" className="link quiet" onClick={() => onAll(false)}>Show fewer</button>;
  }
  return (
    <>
      {ATTENTION_ROWS} of {rows.length}
      {" · "}
      <button type="button" className="link quiet" onClick={() => onAll(true)}>Show all {rows.length}</button>
      {pages.length > 0 && " · the rest are also in "}
      {pages.map((p, i) => (
        <Fragment key={p.to}>
          {i > 0 && (i === pages.length - 1 ? " and " : ", ")}
          <Link to={p.to}>{p.label}</Link>
        </Fragment>
      ))}
    </>
  );
}

// Figures in a row (each { label, n, to, alert }), for the at-a-glance cards.
function Figures({ items }) {
  return (
    <ul className="home-figures">
      {items.map((f) => (
        <li key={f.label}>
          {/* A figure with nowhere to show its rows (to null) is plain: never a link to a page that doesn't list them. */}
          {f.to ? (
            <Link to={f.to} className={"home-figure" + (f.alert && f.n > 0 ? " alert" : "")}>
              <span className="home-figure-n">{f.n}</span>
              <span className="home-figure-label">{f.label}</span>
            </Link>
          ) : (
            <span className={"home-figure" + (f.alert && f.n > 0 ? " alert" : "")}>
              <span className="home-figure-n">{f.n}</span>
              <span className="home-figure-label">{f.label}</span>
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

// A role's card (navigation.js ROLES `home`), from what Home loaded. Cards
// that need Reliafy Maintenance draw nothing without it.
function RoleCard({ card, recent, attention, maintenance, rcm, has, failedParts, onRetry, horizon, onHorizon }) {
  // Maintenance's overview (or the check for it) failed: the one error state, with Try again.
  const overviewFailed = maintenance === null ? { text: "Couldn't load your maintenance work.", onRetry } : null;
  // A list it's drawn from couldn't be read: its error card, never "No models of your own yet".
  const listFailed = cardFailed(card, failedParts) ? { text: "Couldn't load this list.", onRetry } : null;
  const id = `home-${card}`;
  const first = (rows) => rows.slice(0, CARD_ROWS);
  switch (card) {
    case "recent-models":
      return (
        <HomeList id={id} title="Your recent models" all={{ to: "/models", label: "Models" }}
                  rows={first(recentFor(card, recent))} failed={listFailed}
                  empty={<>No models of your own yet. <Link to="/models/new">Fit some data</Link>.</>} />
      );
    case "recent-data":
      return (
        <HomeList id={id} title="Your recent data" all={{ to: "/data", label: "Data" }}
                  rows={first(recentFor(card, recent))} failed={listFailed}
                  empty={<>No datasets of your own yet. <Link to="/data">Upload or paste some</Link>.</>} />
      );
    case "recent-systems":
      return (
        <HomeList id={id} title={`Your recent ${RBDS_LABEL}`} all={{ to: RBDS_PATH, label: RBDS_LABEL }}
                  rows={first(recentFor(card, recent))} failed={listFailed}
                  empty={<>No block diagrams of your own yet. <Link to="/systems/b">Build one</Link>.</>} />
      );
    case "fleets":
      return (
        <HomeList id={id} title="Your fleets" all={{ to: "/forecasts", label: "Forecasts" }}
                  rows={first(fleetRows(attention, recent))} failed={listFailed}
                  empty={<>No fleet forecasts of your own yet. <Link to="/forecasts?new=1">Forecast one</Link>.</>} />
      );
    case "due": {
      if (!has.maintenance) return null;
      const due = dueRows(maintenance);
      // The horizon this answer was read for, in words ("30 days", "6 weeks").
      const within = dueWithinText(maintenance?.horizon_days, horizon);
      const dueList = ordersPath("due", dueHorizonParams(horizon));
      return (
        <HomeList id={id} title="Due and at risk" all={{ to: dueList, label: "Maintenance" }}
                  rows={first(due)} loading={maintenance === undefined} failed={overviewFailed}
                  empty={maintenance ? `No open work orders and nothing due in the next ${within}.` : NO_OVERVIEW}>
          {maintenance && (
            <div className="home-horizon">
              <DueHorizon value={horizon} onChange={onHorizon} />
            </div>
          )}
          {maintenance && (
            <Figures items={[
              ...lateFigures(maintenance),
              { label: `due in ${within}`, n: (maintenance.due || []).length, to: dueList },
              sparesFigure(maintenance, partsShown() ? partsPath() : null),
              { label: "changes proposed", n: (maintenance.proposals || []).length, to: ORDERS_PATH },
            ]} />
          )}
        </HomeList>
      );
    }
    case "work-today": {
      if (!has.maintenance) return null;
      const open = maintenance?.open_work_orders || [];
      return (
        <HomeList id={id} title="Today's work orders"
                  all={{ to: ORDERS_PATH, label: maintenance ? `All ${open.length} open` : "Maintenance" }}
                  rows={first(workTodayRows(maintenance))} loading={maintenance === undefined} failed={overviewFailed}
                  empty={!maintenance ? NO_OVERVIEW : open.length ? "Nothing due today." : "No open work orders."} />
      );
    }
    case "plan":
      // Work management turned off (workManagement.js): the hypothetical plan and its risk,
      // in place of what's due and the technician's work.
      if (!has.maintenance) return null;
      return (
        <HomeList id={id} title="Maintenance plan and risk" all={{ to: "/forecasts", label: "Forecasts" }}
                  rows={first(sparesRows(maintenance))} loading={maintenance === undefined} failed={overviewFailed}
                  empty={maintenance ? sparesNoneShort(maintenance) : NO_OVERVIEW}>
          {maintenance && <Figures items={planFigures(maintenance)} />}
          {maintenance && (
            <p className="home-note text-muted">
              The plan is hypothetical: <Link to={PACKAGES_PATH}>its packages</Link> and tasks feed the forecasts.
            </p>
          )}
        </HomeList>
      );
    case "spares":
      if (!has.maintenance) return null;
      return (
        <HomeList id={id} title="Critical spares short" all={partsShown() ? { to: partsPath(), label: "Parts and stock" } : null}
                  rows={first(sparesRows(maintenance))} loading={maintenance === undefined} failed={overviewFailed}
                  empty={maintenance ? sparesNoneShort(maintenance) : NO_OVERVIEW} />
      );
    case "waiting": {
      // The RCM on the asset tree and the maintenance overview: both are
      // Reliafy Maintenance's, so the card draws nothing without it.
      if (!has.maintenance) return null;
      const figures = waitingFigures(rcm, maintenance);
      return (
        <HomeList id={id} title="Targets and what's waiting" all={{ to: "/reports", label: "Reports" }} rows={[]}
                  loading={!figures.length && (rcm === undefined || maintenance === undefined)} failed={overviewFailed}
                  empty={figures.length ? null : NO_OVERVIEW}>
          {figures.length > 0 && <Figures items={figures} />}
        </HomeList>
      );
    }
    default:
      return null;
  }
}

// Home: where the app opens. With roles picked (Settings › What do you do?),
// it leads with each role's cards, the primary role's first. Then what
// changed across every section, what needs attention, the rest of the user's
// recent work, and the ways to start (home.js `startersPlace`): large and
// first for a new or near-empty workspace, one compact row otherwise, first
// while there is only a little work and last once there is plenty.
//
// Each section draws placeholder rows until its own answer is in; an empty
// sentence ("Nothing needs you right now.") is only ever an answer.
export default function HomePage() {
  const { roles, offer, has } = useRoles();
  // Work management turned off (workManagement.js): the plan card instead of the to-do ones.
  const workManagement = useWorkManagementOn();
  // Everything Home shows comes in one request (homeSummary.js): undefined while
  // it's on its way. Each piece follows the old reads' rules: `lists` null until
  // in; `changes`, `maintenance` and `rcm` undefined while loading and null when
  // they couldn't be read; `access` whether this viewer has Reliafy Maintenance
  // (null when that couldn't be told: "Needs attention" then says it couldn't
  // load, with Try again). Without Maintenance its pieces stay undefined.
  const [summary, setSummary] = useState(undefined);
  // "Needs attention" shown in full, in place ("Show all N").
  const [allAttention, setAllAttention] = useState(false);
  // How far ahead "Due and at risk" looks: this viewer's choice (the same one as Orders' Due
  // soon and the Assets list), else 30 days. A new choice reads only what's due again.
  const [horizon, setHorizon] = useState(() => dueHorizonOf(rememberedHorizon(DUE_HORIZON_KEY)));
  const days = useRef(dueDays(horizon));
  const [dueFor, setDueFor] = useState(null); // {days, due}: read for a choice made after Home loaded
  const changeHorizon = (h) => {
    setHorizon(h);
    rememberHorizon(DUE_HORIZON_KEY, h);
    const d = dueDays(h);
    days.current = d;
    listDueTasks(d).then((r) => days.current === d && setDueFor({ days: d, due: r.due || [] })).catch(() => {});
  };
  // Try again: each press reads everything again.
  const [attempt, setAttempt] = useState(0);
  const retry = () => {
    setSummary(undefined);
    setDueFor(null);
    setAttempt((n) => n + 1);
  };

  useEffect(() => {
    let live = true;
    getHomeSummary(days.current).then((d) => live && setSummary(d)).catch(() => live && setSummary(null));
    return () => {
      live = false;
    };
  }, [attempt]);

  const home = useMemo(() => (summary === undefined ? null : homeFromSummary(summary)), [summary]);
  const lists = home ? home.lists : null;
  const changes = home ? home.changes : undefined;
  const access = home ? home.access : undefined;
  const loaded = home ? home.maintenance : undefined;
  // What's due for a horizon chosen after Home loaded, in place of the summary's.
  const maintenance = loaded && dueFor ? { ...loaded, due: dueFor.due, horizon_days: dueFor.days } : loaded;
  const rcm = home ? home.rcm : undefined;
  const failedParts = home ? home.failedParts : [];

  useActivation(lists?.models);

  const { workspace } = useWorkspace() || {};
  // Maintenance packages and tasks changed or opened lately; with the asset tree alone, the assets and reports changed.
  const recentMaintenance = maintenanceRecent(home?.maintenanceRecent, access ? openedRecently(workspace) : []);
  const recent = lists
    ? recentRows({ ...lists, models: lists.models.map((m) => ({ ...m, kind: TYPE_LABEL[m.type] })), maintenance: recentMaintenance,
        opened: pagesOpened(workspace) })
    : [];
  const ownCount = recent.length;
  // A list that failed makes the count a guess: no new-account welcome then.
  const firstRun = useFirstRun(lists && !lists.failed ? ownCount > 0 : undefined, home?.firstRunLists || null);
  // Where the ways to start go, once the lists say how much work there is.
  const place = lists && !lists.failed ? startersPlace(ownCount) : null;
  const lifeSamples = (lists?.models || []).filter((r) => r.is_sample && r.type === "life");
  const sampleModelId = (lifeSamples.find((r) => r.id === SAMPLE_MODEL) || lifeSamples[0])?.id || null;
  const tracked = lists ? (lists.trackedFailed ? null : lists.tracked) : undefined;
  // A team's changes waiting for this person's yes; nothing for a team with no approvals.
  const approvalRows = waitingRows(home?.approvals);
  const reports = home?.openReports;
  const attention = attentionRows({ changes, tracked, maintenance, reports, requests: home?.requests });
  const attentionIn = attentionReady({ changes, tracked, access, maintenance });
  // Something it reads failed (or the lists Home is built from): say so, with Try again.
  const attentionError = attentionIn && (attentionFailed({ changes, tracked, access, maintenance, reports, requests: home?.requests }) || lists?.failed);
  const late = maintenance ? lateSummary(maintenance) : "";

  // The roles' cards, and what they already show (left out of the lists below).
  const cards = homeCards(roles, { workManagement })
    .filter((c) => has.maintenance || !["due", "work-today", "spares", "waiting", "plan"].includes(c));
  const cardShows = (r) => (cards.includes("due") && (r.key.startsWith("due-") || r.key.startsWith("order-")))
    || (cards.includes("fleets") && (r.key.startsWith("alert-") || r.key.startsWith("track-")))
    || (cards.includes("spares") && r.key.startsWith("spare-"));
  // What waits on this person by name (a report given to them, an action of theirs) leads the page.
  const forYou = attention.filter((r) => r.mine);
  const needs = attention.filter((r) => !r.mine && !cardShows(r));
  const rest = otherRecent(cards, recent);
  const recentWork = rest.length > 0 && (
    <HomeList id="home-recent" title={rest.length < recent.length ? "Other recent work" : "Recent"}
              rows={rest.slice(0, RECENT_ROWS)}
              failed={cardFailed("recent", failedParts) ? { text: "Couldn't load all of your work.", onRetry: retry } : null}
              note="Your work, most recently opened or edited first" />
  );

  return (
    <div className="app home">
      <SectionHeader
        title="Home"
        purpose={"Turn failure data into reliability models and decisions. Home shows "
          + (cards.length
            ? "what your roles look at first, then what changed and what needs you."
            : "what changed, what needs you and where to start.")}
      />

      {/* An invitation is answered here, where the bar's chip leads. */}
      <TeamInvites className="home-slot" />

      {/* A fit left without saving, with its one-click save (#434). */}
      <UnsavedFitReminder />

      {lists === null ? (
        <HomeWaiting />
      ) : (
        <>
          {forYou.length > 0 && <HomeList id="home-for-you" title="Waiting for you" rows={forYou} />}

          {/* A few things saved already: they come before the ways to start another. */}
          {place === "large" && ownCount > 0 && recentWork}

          {place === "large" && (firstRun === null
            ? <div className="wc-card home-start-wait"><Loading label="Loading the ways to start…" /></div>
            : <StartHere info={firstRun} sampleModelId={sampleModelId} />)}
          {place === "first" && (
            <div className="home-start-first"><StartHereCompact sampleModelId={sampleModelId} /></div>
          )}

          {/* Asked once, of a new user, after the ways to start; Settings
              keeps the picker. */}
          {offer && <RolesCard offer />}

          {cards.map((card) => (
            <div key={card} className="home-slot">
              <RoleCard card={card} recent={recent} attention={attention} maintenance={maintenance}
                        horizon={horizon} onHorizon={changeHorizon}
                        rcm={rcm} has={has} failedParts={failedParts} onRetry={retry} />
            </div>
          ))}

          {/* The panel hides itself for a workspace with nothing of its own,
              so only one with work waits for it. */}
          {changes === undefined
            ? ownCount > 0 && <HomeList id="home-changes" title="What changed" rows={[]} loading />
            : changes === null
              ? <HomeList id="home-changes" title="What changed" rows={[]}
                          failed={{ text: "Couldn't load what changed.", onRetry: retry }} />
              : <WhatChangedPanel data={changes} listed={rest.slice(0, RECENT_ROWS).map((r) => r.url)} />}

          {(approvalRows.length > 0 || failedParts.includes("approvals")) && (
            <HomeList id="home-approvals" title="Waiting for me" rows={approvalRows}
                      all={{ to: APPROVALS_PATH, label: APPROVALS_LABEL }}
                      failed={failedParts.includes("approvals") ? { text: "Couldn't load what waits for your approval.", onRetry: retry } : null} />
          )}
          {/* "Nothing" before every source has answered would be a guess. */}
          <HomeList id="home-attention" title="Needs attention" rows={allAttention ? needs : needs.slice(0, ATTENTION_ROWS)}
                    loading={!attentionIn}
                    failed={attentionError ? { text: "Couldn't load what needs you.", onRetry: retry } : null}
                    note={attentionIn && needs.length > ATTENTION_ROWS
                      ? <AttentionNote rows={needs} all={allAttention} onAll={setAllAttention} /> : null}
                    empty="Nothing needs you right now.">
            {/* The late work in the words Orders and Assets use. */}
            {attentionIn && late && <p className="home-note home-late">{late}</p>}
          </HomeList>

          {place !== "large" && recentWork}

          {place === "last" && <StartHereCompact sampleModelId={sampleModelId} />}
        </>
      )}
    </div>
  );
}
