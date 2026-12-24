import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { getForecastLines, getOperatingPlan, quickForecast } from "../api.js";
import ToolPage, { RunButton } from "../components/ToolPage.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import Chip from "../components/ui/Chip.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import Section from "../components/ui/Section.jsx";
import Button from "../components/ui/Button.jsx";
import Field from "../components/ui/Field.jsx";
import InputGroup, { Addon } from "../components/ui/InputGroup.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { Checkbox, TextInput, TextArea } from "../components/ui/Controls.jsx";
import { DateInput } from "../components/ui/DateTimeInput.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import Select from "../components/Select.jsx";
import ResultSummary, { ResultDetails } from "../components/ui/ResultSummary.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import ModelPicker from "../components/ModelPicker.jsx";
import ForecastFromPosition from "../components/ForecastFromPosition.jsx";
import { SparesOut } from "../components/FleetSparesCard.jsx";
import SparesField from "../components/SparesField.jsx";
import SparesParts from "../components/SparesParts.jsx";
import SparesRiskChart from "../components/SparesRiskChart.jsx";
import Plot from "../components/Plot.jsx";
import { ACCENT, INK } from "../plotTheme.js";
import { costLabel, formatCost, workspaceCurrency } from "../money.js";
import { csvFileName, downloadCsv } from "../csv.js";
import { unitInText } from "../components/unitText.js";
import { VIEWS, backLink, fromParam, parseAges, viewOf, whenNext, whenText } from "../sparesForecast.js";
import {
  ageless, BLANK, BLANK_WORK, CALENDAR_WINDOW, EFFECTS, HOURS_WINDOW, ON_REPLACE, PART_UNITS, RUNNING, WHATIFS, WORK_UNITS, answerOf, noFailureTile,
  changeText, formWindowWords, isCalendar, heldFor, isHours, kindWords, lineCells, problems, requestOf, seriesOf, viewKey, windowUnits, windowToWords, windowWords, nextDueText,
} from "../quickForecast.js";
import { formatCount, formatDecimals, formatNumber, formatRange, roundSig } from "../format.js";
import usePhone from "../usePhone.js";
import { formatDate, formatMonth } from "../dates.js";
import { workspaceToday as today } from "../workspaceDate.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { periodLabel } from "../positionForecast.js";
import { assumes24hText, byPeriodCsv, cells, countText, headline, holdGap, holdRows, holdSpan, hourColumns, hoursText, metaLine, notCountedLines, planCompareRows, spanToDay, tableRows, tidyMoney, runningWords, windowLastDay, windowNote, RANGE_NOTE, windowProblem, hoursCount, countedColumns, countedText, enoughText } from "../forecastLines.js";
import { SERVICE_LEVELS, levelText } from "../sparesPlan.js";
import { PARTS_KEY, keepPart, partRow } from "../sparesParts.js";
import { formFromPlan, planFromForm } from "../operatingPlan.js";
import { OtherUse, PlanKind, SetRunsFirst } from "../components/OperatingPlanPane.jsx";
import "./ForecastTool.css";
import { typedNumber } from "../typedNumber.js";
import useAnswerInView from "../useAnswerInView.js";
import { keepTyped, lastTyped } from "../typedMemory.js";
import { LEVEL, LEVEL_TEXT } from "../levels.js";
import Loading from "../components/ui/Loading.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Fold from "../components/ui/Fold.jsx";

// Decisions › Forecasts › Spares, Hours and Cost forecast: one quick forecast tool (forecast plan step 1,
// Nov 2026; quickForecast.js says what each part does). One inputs card on a grid: units, running and the
// horizon; then two equal sections, work on a schedule and a part that fails (either can be added or
// removed); More options; and Calculate, bottom right (Derryn, Nov 2026: "there is no calculate button!").
// Results appear only after Calculate, and say "Inputs changed: Calculate again" when the inputs move on.
// Nothing blocks silently: pressed with something missing, Calculate says it beside the field and goes
// there. Each view asks only its own "each time" and "if it fails"; switching views keeps the inputs and
// shows that view of the same result. A scratch pad: nothing is saved. Opened from an Explorer node
// (Open in ›, ?from=) it shows that node's forecast by owner instead.

const HELP = { guide: "forecast-tools" };
const sig3 = (v) => formatNumber(v, { sig: 3 });

function Lines({ out, view, money }) {
  const key = viewKey(view);
  const head = key === "hours" ? "Hours" : key === "cost" ? "Cost" : "Spares";
  return (
    <ScrollCue className="maint-scroll ft-scroll ft-lines">
      <table className="table">
        <caption className="sr-only">The forecast by task and failure</caption>
        <thead><tr><th scope="col">Task or failure</th><th scope="col" className="num">Times</th><th scope="col" className="num">{head}</th><th scope="col">How it&apos;s counted</th></tr></thead>
        <tbody>{out.lines.map((l) => {
          const c = lineCells(l, view, money);
          return (
            <tr key={l.id}>
              <th scope="row">
                <span className="ft-owner">{l.owner_kind === "failure" ? `${l.owner}: failures` : l.owner}</span>
                <span className="ft-owner-meta text-muted xs">{l.owner_kind === "failure" ? "If it fails (corrective)"
                  : l.replaces ? `Replaces the part every ${formatDecimals(l.every.value)} ${l.every.unit}`
                    : `Every ${formatDecimals(l.every.value)} ${l.every.unit}`}</span>
                {l.note && <span className="ft-owner-meta text-muted xs">{l.note}</span>}
              </th>
              <td className="num">{c.times}</td>
              <td className="num">{c.amount ?? <span className="ft-gap" title={c.gap || ""}>{c.gap ? "not given" : "—"}</span>}</td>
              <td><span className="ft-kind text-muted xs">{kindWords(l)}</span></td>
            </tr>
          );
        })}</tbody>
      </table>
    </ScrollCue>
  );
}

// A view's figure in words: "12 h", "$640", "3".
const valueText = (key, money) => (key === "hours" ? (v) => `${sig3(v)} h` : key === "cost" ? money : sig3);

function Chart({ out, view, money }) {
  const s = seriesOf(out, view);
  const y = s.map((r) => r.value);
  if (!y.some((v) => v > 0)) return null;
  const label = String(out.period_label).replace(/s$/, "");
  const key = viewKey(view);
  const per = `a ${label}`;
  const name = key === "hours" ? "Labour hours" : key === "cost" ? "Cost" : "Spares used";
  const what = key === "cost" ? costLabel(`${name} ${per}`, workspaceCurrency()) : `${name} ${per}`;
  const fmt = valueText(key, money);
  return (
    <>
      <CardHeader level={3} spaced title={`${name} by ${label}`} />
      <Plot
        download={`${name} by ${label}`}
        data={[{
          type: "bar", name, x: s.map((r) => r.period), y, marker: { color: ACCENT },
          // A period with none has no bar: its 0 is written, as in the table, or it reads as missing.
          text: s.map((r) => (r.value > 0 || r.high > 0 ? "" : "0")), textposition: "outside", cliponaxis: false,
          // Whiskers only where there's a range: certain work has none.
          ...(out.part ? { error_y: { type: "data", symmetric: false, color: INK, thickness: 1, width: 3,
            array: s.map((r) => Math.max(0, r.high - r.value)), arrayminus: s.map((r) => Math.max(0, r.value - r.low)) } } : {}),
          customdata: s.map((r) => fmt(r.value)),
          hovertemplate: "%{customdata}<extra></extra>",
        }]}
        layout={{ height: 220, bargap: 0.35,
          xaxis: { title: { text: label[0].toUpperCase() + label.slice(1) }, tick0: 1, dtick: Math.max(1, Math.ceil(y.length / 12)) },
          yaxis: { title: { text: what }, rangemode: "tozero" } }}
      />
      {out.part && <p className="text-muted sm mt-1 mb-0">Whiskers: each {label}’s likely range ({LEVEL_TEXT} two-sided).</p>}
    </>
  );
}

function ByPeriod({ out, view, money }) {
  const key = viewKey(view);
  const s = seriesOf(out, view);
  const fmt = valueText(key, money);
  const label = String(out.period_label).replace(/s$/, "");
  return (
    <ScrollCue className="maint-scroll ft-scroll">
      <table className="table">
        <caption className="sr-only">By {label}</caption>
        <thead><tr><th scope="col">{label[0].toUpperCase() + label.slice(1)}</th><th scope="col" className="num">Times done</th>
          {out.part && <th scope="col" className="num">Failures</th>}<th scope="col" className="num">{key === "hours" ? "Hours" : key === "cost" ? "Cost" : "Spares"}</th>
          {/* A column of ranges at one level: the level once, under the header (format.md, "A column of bounds"). */}
          {out.part && <th scope="col" className="num">Likely range<span className="th-unit">{LEVEL_TEXT} two-sided</span></th>}</tr></thead>
        <tbody>{s.map((r) => (
          <tr key={r.period}><th scope="row">{r.period}</th><td className="num">{sig3(r.work)}</td>
            {out.part && <td className="num">{countText(r.failures)}</td>}<td className="num">{fmt(r.value)}</td>
            {out.part && <td className="num">{formatRange(r.low, r.high, fmt)}</td>}</tr>
        ))}</tbody>
      </table>
    </ScrollCue>
  );
}

function csvOf(out, view) {
  const key = viewKey(view);
  const s = seriesOf(out, view);
  const n4 = (v) => (v == null || !Number.isFinite(Number(v)) ? "" : roundSig(Number(v), 4));
  return [[String(out.period_label).replace(/s$/, ""), "times_done", "failures", key, `${key}_p5`, `${key}_p95`],
    ...s.map((r) => [r.period, n4(r.work), n4(r.failures), n4(r.value), n4(r.low), n4(r.high)]),
    // What the file is, so it stands on its own.
    [],
    ...(key === "cost" ? [["cost_unit", workspaceCurrency()]] : []),
    ["units_forecast", out.units],
    ["window", windowWords(out)],
    ...(out.start && out.end ? [["first_day", out.start], ["last_day", out.end]] : []),
    ["interval_level", LEVEL],
    ["exported_at", new Date().toISOString()]];
}

function Answer({ out, view, money, held = false }) {
  const a = answerOf(out, view, money);
  // Beside the stock to hold: what to buy over the whole window, with it.
  const buy = held ? out.part.spares.year?.buy : null;
  if (buy != null) a.tiles.push({ label: "Buy over the window", value: formatCount(buy), hint: `high case ${formatCount(out.part.spares.year.buy_high_case)}` });
  const fail = out.lines.find((l) => l.owner_kind === "failure");
  const work = out.lines.find((l) => l.owner_kind === "task");
  const notes = [];
  if (a.note) notes.push(a.note);
  // The part's name on the line below, only when the user gave it (a saved model's name; typed: "The part").
  if (fail && fail.owner && fail.owner !== "The part") notes.push(`${fail.owner}.`);
  if (work?.number === "certain" && !fail) notes.push("From the schedule: no chance involved.");
  if (work?.number === "certain") notes.push("Assumes it was just done.");
  if (nextDueText(out)) notes.push(nextDueText(out));
  // The no-failure time is a tile where there's room (four at most), else a labelled figure in the note.
  const free = noFailureTile(out);
  const tiles = free && a.tiles.length < 4 ? [...a.tiles, free] : a.tiles;
  if (free && tiles === a.tiles) notes.push(`${free.label}: ${free.value} (${free.hint}).`);
  notes.push(`Running ${out.running.text}.`);
  if (out.window?.conversion) notes.push(`The window: ${out.window.conversion}`);
  return (
    <ResultSummary stats={tiles}>
      {notes.join(" ")}
    </ResultSummary>
  );
}

// Supporting work (forecast plan step 7): its worth, and the answer with it dropped or stretched beside the
// plan as recorded. A comparison: nothing is saved, and the worth is added to no total.
function WhatIf({ out, view, money }) {
  if (!out.worth && !out.whatif) return null;
  const key = viewKey(view);
  const alt = out.whatif;
  const change = alt && key !== "spares" ? changeText(out.totals[key], alt.totals?.[key], view, money) : null;
  const fails = (lines) => (lines || []).find((l) => l.owner_kind === "failure")?.times?.expected;
  return (
    <section className="ft-whatif" aria-label="What if">
      {out.worth && (
        <p className="ft-worth">
          Failures avoided if done: {countText(out.worth.avoids_failures)}
          {out.worth.avoids_cost != null ? <> · Their cost: {money(out.worth.avoids_cost)}</> : null}
          {out.worth.costs != null ? <> · The work&apos;s cost: {money(out.worth.costs)} a year</> : null}
        </p>
      )}
      {alt && (
        <p className="ft-whatif-line">
          <b>{alt.plan.drop ? "Not done" : `Every ${formatDecimals(alt.plan.interval)}`}:</b>{" "}
          {change ? <>{change.changed} (as planned {change.planned}, {change.diff}) · </> : null}
          {fails(alt.lines) != null && fails(out.lines) != null
            ? <>Failures: {countText(fails(alt.lines))} (as planned {countText(fails(out.lines))}) · </> : null}
          Failure rate: × {formatNumber(alt.ratio.mult)} on average
          {alt.ratio.overdue_share > 0 && alt.ratio.overdue_share < 1 ? ` (overdue ${Math.round(alt.ratio.overdue_share * 100)}% of the time)` : ""}
          {alt.approximate && <> <Chip tone="warning" title="The interval is more than a fifth of the part's mean life: the averaged ratio is a rough guide here">Approximate</Chip></>}
        </p>
      )}
    </section>
  );
}

function NotCounted({ out, view }) {
  const key = viewKey(view);
  const t = key === "spares" ? out.totals.spares : out.totals[key];
  const gaps = t?.leaves_out || [];
  if (!gaps.length) return null;
  return (
    <section className="ft-gaps" aria-label="Not counted">
      <CardHeader level={3} spaced title="Not counted" />
      <ul>{gaps.map((g) => <li key={g}>{g}</li>)}</ul>
      <p className="text-muted sm mt-1 mb-0">The total is what&apos;s known: it leaves these out rather than guess them.</p>
    </section>
  );
}

// When the spares are likely used, folded like "By month". More than about 10 in all: said per period
// ("about 8 a month") rather than numbering every spare.
function WhenNext({ fc }) {
  const w = whenNext(fc);
  if (!w.items.length) return null;
  const period = String(fc.period_label || "periods").replace(/s$/, "");
  const rate = fc.periods ? w.total / fc.periods : 0;
  const perPeriod = w.total > 10 ? Math.max(rate, 10.0001) : 0; // the per-period wording past 10 in all
  return (
    <ResultDetails summary="When next">
      {perPeriod > 10 ? (
        <p className="ft-next-rate">About {rate >= 2 ? formatCount(rate) : formatNumber(rate, { sig: 2 })} a {period}, the first in {period} {w.items[0].period}.</p>
      ) : (
        <ol className="ft-next-list">{w.items.map((x) => <li key={x.n}>{whenText(fc, x)}</li>)}</ol>
      )}
      <p className="text-muted sm mt-1 mb-0">From the expected counts{perPeriod > 10 ? "" : `: the ${period} by which each spare is likely used`}.{w.more && perPeriod <= 10 ? ` ${formatCount(w.more)} more after these.` : ""}</p>
    </ResultDetails>
  );
}

// The tool page (ToolPage.md) with the Spares · Hours · Costs switch under its header. The purpose
// line says it's a quick forecast, not saved: no chip repeating it. One opened from the Explorer (`records`) says
// it's from the records: there's nothing typed in it to lose.
function ToolFrame({ view, records = false, children }) {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <ToolPage className="ft" section="forecasts" title={view.title} purpose={records ? view.ofRecords : view.purpose} help={HELP}>
      <SegmentedControl label="Show" value={view.value}
                        onChange={(v) => navigate(`${VIEWS.find((x) => x.value === v).path}${location.search}`, { replace: true })}
                        options={VIEWS.map((v) => ({ value: v.value, label: v.label }))} />
      {children}
    </ToolPage>
  );
}

// Whole money from 100 up ($16,313, not $16,300); 3 significant figures below.
function useMoney() {
  const currency = workspaceCurrency();
  return (v) => (Math.abs(v) >= 100 ? formatCost(Math.round(v), currency, { sig: Math.max(3, String(Math.round(Math.abs(v))).length) })
    : formatCost(v, currency, { sig: 3 }));
}

// Opened from the Explorer (Open in ›): no form; the records are the inputs, shown as lines by owner.
function FromRecords({ view, from, root, tab }) {
  const money = useMoney();
  // The window: 12 months to start with; or so many days, weeks, months or operating hours (the hours go on
  // dates through the position's own duty or hours rate, said under the answer; refused with neither).
  // Kept for the tab, so going to Operations to set a duty and back asks the same window.
  const windowKey = `forecast:${from.kind}:${from.id}`;
  const [kept] = useState(() => lastTyped(windowKey));
  const [span, setSpan] = useState(kept.span || { value: "12", unit: "months" });
  // The window's first day: today (the workspace's day, as the server counts it, not the device's), or later
  // (a campaign on its own: what falls inside it of the forecast from today). Only a day that was picked is
  // held, so today stays today once the workspace's time zone is read (useWorkspace draws this again then).
  useWorkspace();
  const [picked, setPicked] = useState(kept.firstDay > today() ? kept.firstDay : "");
  const firstDay = picked || today();
  const setFirstDay = (day) => setPicked(day === today() ? "" : day);
  // Later: every item in place today taken to be working then instead, if ticked.
  const [workingThen, setWorkingThen] = useState(!!kept.workingThen);
  // The time to hold stock for (a part's lead time), when it isn't the page's window: its own forecast from the
  // same first day, so the months on the page stay as they are. null: the window's.
  const [lead, setLead] = useState(kept.lead || null);
  useEffect(() => keepTyped(windowKey, { span, firstDay: picked, workingThen, lead }), [windowKey, span, picked, workingThen, lead]);
  const [level, setLevel] = useState(0.95); // the service level of the stock to hold
  const [got, setGot] = useState({ key: "", out: null, error: null });
  // Supporting tasks changed for a what-if (step 7): {task_id: {mode: "" | "stretch" | "drop", every}}.
  const [changes, setChanges] = useState({});
  const whatif = whatifOf(changes);
  // An unsaved what-if operating plan ({plan, from, position_id}), asked for by Compare: its forecast
  // comes back beside the plans as they are (out.plan_whatif). Nothing is saved.
  const [planAsk, setPlanAsk] = useState(null);
  const starts = firstDay && firstDay > today() ? { start: firstDay, workingAtStart: workingThen } : {};
  const ask = { ...recordsWindow(span, firstDay), ...starts, ...(planAsk ? { planWhatif: planAsk } : {}) };
  const key = `${from.kind}:${from.id}:${root || ""}:${JSON.stringify(ask)}:${JSON.stringify(whatif)}`;
  useEffect(() => {
    if (ask.invalid) return undefined;
    let live = true;
    const asked = JSON.stringify([recordsWindow(span, firstDay), firstDay, firstDay > today() && workingThen]);
    const t = setTimeout(() => {
      getForecastLines({ kind: from.kind, id: from.id, root, ...ask, whatif })
        .then((out) => live && setGot({ key, out, error: null, window: asked }))
        // A refusal (an hours window with no rate to put it on dates) keeps the last answer's frame, so
        // the window can be changed back from where it was set.
        .catch((e) => live && setGot((g) => ({ ...g, key, error: e.message })));
    }, Object.keys(whatif).length || !ask.months ? 350 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const out = got.out;
  // A fleet's read is long: after a few seconds the wait says so.
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (out) return undefined;
    const t = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(t);
  }, [out]);
  // A window typed wrong is refused where it's typed; the last answer isn't left standing in for it.
  const busy = !ask.invalid && got.key !== key;
  // The answer on show is for another window: said at once beside it, and its figures put away if the new
  // ones take more than a moment, so the old ones are never read under the new dates.
  const windowKeyNow = JSON.stringify([recordsWindow(span, firstDay), firstDay, firstDay > today() && workingThen]);
  const moved = busy && !!got.out && got.window !== windowKeyNow;
  const [away, setAway] = useState(false);
  useEffect(() => {
    if (!moved) { setAway(false); return undefined; }
    const t = setTimeout(() => setAway(true), 400);
    return () => clearTimeout(t);
  }, [moved, windowKeyNow]);
  const refused = ask.invalid || (!busy && got.error && out ? got.error : null);
  const h = out ? headline(out, view.value, money) : null;
  const rows = out ? tableRows(out.lines) : [];
  const total = out?.lines?.totals;
  const assumed = assumes24hText(out?.assumes_24h);
  const alt = out?.whatif || null;
  const altKey = view.value === "hours" ? "hours" : view.value === "costs" ? "cost" : "times";
  const altFmt = altKey === "hours" ? hoursText : altKey === "cost" ? tidyMoney(money) : countText;
  const altOf = (id) => {
    const x = (alt?.lines?.lines || []).find((l) => l.id === id);
    const v = x?.[altKey]?.expected;
    if (x == null) return id.startsWith("task:") && whatif[id.slice(5)]?.drop ? "not done" : "—";
    return v == null ? "—" : altFmt(v);
  };
  // The window's length, beside its dates.
  const windowField = (label, unitLabel) => (
    <QuantityInput type="text" label={label} value={span.value} chars={5} invalid={!!ask.invalid && firstDay >= today()}
                   units={[...CALENDAR_WINDOW.filter((u) => u !== "years"), HOURS_WINDOW]} unit={span.unit} unitLabel={unitLabel}
                   onChange={(x) => setSpan((w) => ({ ...w, value: x }))}
                   onUnitChange={(u) => setSpan((w) => ({ ...w, unit: u }))} />
  );
  const holdFor = useHoldFor({ from, root, starts, lead: view.value === "spares" && out ? lead : null, firstDay, span });
  const none = emptyColumns(rows, out, view.value, money);
  const altTotal = alt ? (altKey === "times" ? null : alt.lines.totals[altKey]?.expected) : null;
  return (
    <ToolFrame view={view} records>
      {/* A refusal or failure shows once, in the error box: the note is only for where it came from. */}
      {!out && !got.error && <Loading inline as="p" label={slow ? "Reading the records… Several hundred lives can take up to a minute." : "Reading the records…"} />}
      {out && (!got.error || refused) && <p className="ft-from text-muted sm" role="note">
        From: <Link to={backLink(out.from, tab)} title="Back to the Explorer">{out.from.path || out.from.name}</Link>
        {out.from.kind === "task" ? ` · ${out.from.name}` : out.from.kind === "package" ? ` · ${out.from.name} (package)` : " and everything below it"}
      </p>}
      {got.error && !out && <LoadFailed what="Couldn't forecast it from the Explorer." error={got.error} />}
      {out && (
        <Card className={"ft-result" + (busy && !moved ? " is-busy" : "")} aria-busy={busy || undefined}>
          <CardHeader subtitle={metaLine(out)}
                      actions={(
                        <div className="cluster" role="group" aria-label="The forecast's window">
                          <span className="text-muted sm">From</span>
                          <DateInput aria-label="The window's first day" value={firstDay} min={today()} aria-invalid={firstDay < today() ? "true" : undefined}
                                     onChange={(e) => setFirstDay(e.target.value)} />
                          <span className="text-muted sm">for</span>
                          {windowField("Next", "Unit of the window")}
                          {/* The last day, shown and editable: a campaign (14 to 24 Dec) is asked by its dates; picking
                              one sets the window in days. Operating hours end where the server puts them. */}
                          <span className="text-muted sm">to</span>
                          <DateInput aria-label="The window's last day" min={firstDay}
                                     value={windowLastDay(firstDay, span) || (span.unit === HOURS_WINDOW && !busy ? out.of?.end : "") || ""}
                                     onChange={(e) => { const got = e.target.value && spanToDay(firstDay, e.target.value); if (got) setSpan(got); }} />
                        </div>
                      )} />
          {moved ? <Loading inline as="p" className="ft-window-note" label="Working out the new window…" />
            : <p className="ft-window-note text-muted xs" role="status">{windowNote(span, out, refused)}</p>}
          {firstDay > today() && (
            <Checkbox className="ft-working-then" checked={workingThen} onChange={(e) => setWorkingThen(e.target.checked)}
                      label="Take every item fitted today as working when the window starts" />
          )}
          {refused ? <LoadFailed what="Can't forecast this window." error={refused} /> : <div hidden={away}>
          {/* The stock to hold leads on Spares; the use it's read from follows. */}
          {view.value === "spares" && assumed && <Callout tone="warning" role="note">{assumed} <Link to={out.assumes_24h.link}>Set a duty in Operations</Link></Callout>}
          {view.value === "spares" && <RecordsHold out={out} level={level} setLevel={setLevel} span={span} lead={lead} setLead={setLead} firstDay={firstDay} hold={holdFor} />}
          <ResultSummary stats={h.tiles}>
            {h.gap ? `${h.gap} ` : ""}{RANGE_NOTE} Each task is counted by the dates it falls due in the window
            (a weekly one can fall 53 times in a year); failures from each life model, as the plan leaves them. Nothing here is written back.
            {out.of?.starts_text ? ` ${out.of.starts_text}` : ""}
          </ResultSummary>
          {h.more?.length > 0 && <ResultDetails summary="More figures" rows={h.more} />}
          {view.value !== "spares" && assumed && <Callout tone="warning" role="note">{assumed} <Link to={out.assumes_24h.link}>Set a duty in Operations</Link></Callout>}
          {view.value === "hours" && <HoursByPeriod out={out} />}
          {view.value === "spares" && <FailuresByPeriod out={out} />}
          {(out.lines.worth || []).length > 0 && (
            <SupportWhatIf worth={out.lines.worth} changes={changes} setChanges={setChanges} alt={alt} busy={busy} money={money} />
          )}
          <ScrollCue className="maint-scroll ft-scroll ft-lines">
            <table className="table">
              <caption className="sr-only">The forecast by task and failure</caption>
              <thead><tr><th scope="col">Task or failure</th><th scope="col" className="num">Times<span className="th-unit">in {holdSpan(out.of)}</span></th>{!none.hours && <th scope="col" className="num">Hours</th>}
                {!none.cost && <th scope="col" className="num">Cost</th>}{alt && <th scope="col" className="num">With your changes</th>}
                {!none.spares && <th scope="col">Spares</th>}<th scope="col">How it&apos;s counted</th></tr></thead>
              <tbody>{rows.map((r) => {
                const c = cells(r.line, money);
                const amount = (a) => (a.text != null ? a.text : <span className="ft-gap" title={a.gap || ""}>{a.gap ? "not known" : "—"}</span>);
                return (
                  <tr key={r.id} className={r.depth ? "ft-sub" : r.group ? "ft-group" : undefined}>
                    <th scope="row">
                      <span className="ft-owner">{r.link && !r.depth ? <Link to={r.link}>{r.owner}</Link> : r.owner}</span>
                      {r.meta && <span className="ft-owner-meta text-muted xs">{r.meta}</span>}
                      {r.marker?.assumed && <Chip tone="warning" className="ft-assumed" title={r.marker.title}>Assumed</Chip>}
                    </th>
                    <td className="num">{c.times}</td>{!none.hours && <td className="num">{amount(c.hours)}</td>}{!none.cost && <td className="num">{amount(c.cost)}</td>}
                    {alt && <td className="num ft-alt">{r.group ? "" : altOf(r.id)}</td>}
                    {!none.spares && <td className="ft-spares">{c.spares}</td>}<td><span className="ft-kind text-muted xs">{c.number}</span></td>
                  </tr>
                );
              })}</tbody>
              {!(none.hours && none.cost) && <tfoot><tr><th scope="row">{total.cost.known && total.hours.known ? "Total" : "Total (known)"}</th><td />
                {!none.hours && <td className="num">{total.hours.known === false && !(Number(total.hours.expected) > 0) ? "not known" : `${sig3(total.hours.expected || 0)} h`}</td>}
                {!none.cost && <td className="num">{total.cost.known === false && !(Number(total.cost.expected) > 0) ? "not known" : money(total.cost.expected || 0)}</td>}
                {alt && <td className="num ft-alt">{altTotal == null ? "" : altFmt(altTotal)}</td>}{!none.spares && <td />}<td /></tr></tfoot>}
            </table>
          </ScrollCue>
          {(out.lines.not_counted || []).length > 0 && (
            <section className="ft-gaps" aria-label="Not counted">
              <CardHeader level={3} spaced title="Not counted" />
              <ul>{notCountedLines(out.lines.not_counted).map((x, i) => (
                <li key={i}>{x.items ? (
                  <Fold title={x.text}>
                    <ul>{x.items.map((y, k) => <li key={k}>{y.name}{y.link && y.fix ? <> · <Link to={y.link}>{y.fix}</Link></> : null}</li>)}</ul>
                  </Fold>
                ) : <>{x.text}{x.link && x.fix ? <> · <Link to={x.link}>{x.fix}</Link></> : null}</>}</li>
              ))}</ul>
              <p className="text-muted sm mt-1 mb-0">A total with a gap is the known total: it leaves these out rather than guess them.</p>
            </section>
          )}
          </div>}
          {/* Kept on a refusal: an unsaved plan that was refused is changed or cleared here. */}
          <div hidden={away}>
            <PlanWhatIf out={out} root={root} money={money} asked={planAsk} onAsk={setPlanAsk} busy={busy} />
            {!refused && <ByPeriodRecords out={out} money={money} hoursView={view.value === "hours"} costsView={view.value === "costs"} />}
          </div>
        </Card>
      )}
    </ToolFrame>
  );
}

// The columns of the lines table with nothing in any row, left out so what is known fits (a register with lives
// and no tasks has no hours and no costs). The view's own column always stays: a gap there is worth seeing.
function emptyColumns(rows, out, view, money) {
  const all = rows.map((r) => cells(r.line, money));
  const none = (pick) => !all.some((c) => pick(c));
  return {
    hours: view !== "hours" && none((c) => c.hours.text) && !(Number(out?.lines?.totals?.hours?.expected) > 0),
    cost: view !== "costs" && none((c) => c.cost.text) && !(Number(out?.lines?.totals?.cost?.expected) > 0),
    spares: none((c) => c.spares && c.spares !== "\u2014"),
  };
}

// The forecast over a time to hold for that isn't the page's window (`lead` {value, unit}), read from the same
// records and the same first day: {busy, out, error}. Idle while there is none.
function useHoldFor({ from, root, starts, lead, firstDay, span }) {
  const [got, setGot] = useState({ key: "", out: null, error: null });
  const asked = lead ? recordsWindow(lead, firstDay) : null;
  const wanted = !!asked && !asked.invalid && JSON.stringify(asked) !== JSON.stringify(recordsWindow(span, firstDay));
  const key = wanted ? JSON.stringify([from.kind, from.id, root, asked, starts]) : "";
  useEffect(() => {
    if (!key) return undefined;
    let live = true;
    getForecastLines({ kind: from.kind, id: from.id, root, ...asked, ...starts })
      .then((out) => live && setGot({ key, out, error: null }), (e) => live && setGot({ key, out: null, error: e.message }));
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!key) return { busy: false, out: null, error: null };
  return got.key === key ? { ...got, busy: false } : { busy: true, out: null, error: null };
}

// Spares: how many to hold, on a forecast opened from the Explorer: the time to hold for (the forecast's window
// until you give another: a part's lead time goes there, its number and unit chosen before Calculate), a service
// level (the chance of not running out in it) and, per part, the stock that reaches it, read off each part's
// count distribution through each position's own plan. One part is said as figures, several as a table. Changing
// the level needs no new forecast: the distribution is already here.
function RecordsHold({ out: page, level, setLevel, span, lead, setLead, firstDay, hold }) {
  const [draft, setDraft] = useState(null); // {value, unit} typed and not calculated yet
  const shown = draft || lead || span;
  const wrong = draft ? recordsWindow(draft, firstDay).invalid : null;
  const calculate = () => {
    if (!draft || wrong) return;
    const same = JSON.stringify(recordsWindow(draft, firstDay)) === JSON.stringify(recordsWindow(span, firstDay));
    setLead(same ? null : draft);
    setDraft(null);
  };
  const out = hold.out || page;
  const sp = out.lines?.totals?.spares;
  const rows = holdRows(sp, level);
  const length = holdSpan(out.of);
  const put = (patch) => setDraft({ ...shown, ...patch });
  const one = rows.length === 1 ? rows[0] : null;
  const gap = holdGap(out);
  // The hours the answer rests on, whether a duty gives them or nothing does: beside it, with where to change them.
  const runs = runningWords(out.running);
  return (
    <Section title="Spares: how many to hold" className="ft-hold">
      <div className="ft-hold-level ft-fields">
        <Field label="Hold for" error={wrong} help="A part's lead time, such as 11 weeks. The rest of the page keeps its own window.">
          <QuantityInput type="text" label="Hold for" value={shown.value} chars={5} invalid={!!wrong}
                         units={[...CALENDAR_WINDOW.filter((u) => u !== "years"), HOURS_WINDOW]} unit={shown.unit} unitLabel="Unit of the time to hold for"
                         onChange={(value) => put({ value })} onUnitChange={(unit) => put({ unit })}
                         onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); calculate(); } }} />
        </Field>
        <Field label="Service level" help="The chance of not running out in that time.">
          <Select value={String(level)} ariaLabel="Service level" onChange={(v) => setLevel(Number(v))}
                  options={SERVICE_LEVELS.map((l) => ({ value: String(l), label: levelText(l) }))} />
        </Field>
        {runs.length > 0 && (
          <Field label="Running" help={<Link to={out.running.link}>{out.assumes_24h ? "Set a duty in Operations" : "Operations"}</Link>}>
            <span className="ft-fixed ft-runs">{runs.map((t) => <span key={t}>{t}</span>)}</span>
          </Field>
        )}
      </div>
      {(draft || lead) && (
        <div className="actions mb-2">
          {draft && <Button type="button" variant="secondary" onClick={calculate} disabled={!!wrong}>Calculate</Button>}
          {(lead || draft) && <button type="button" className="link sm" onClick={() => { setDraft(null); setLead(null); }}>Use the page&apos;s window</button>}
        </div>
      )}
      {hold.busy ? <Loading inline as="p" label={`Working out the stock for ${shown.value} ${shown.unit}\u2026`} />
        : hold.error ? <LoadFailed what="Couldn't work out the stock for that time." error={hold.error} />
          : !rows.length ? <EmptyState inline>{gap.text}{gap.link && <> <Link to={gap.link}>{gap.fix}</Link></>}</EmptyState> : (
            <>
              {draft && <p className="mt-0 mb-2" role="status">Inputs changed: Calculate again to update this answer.</p>}
              <div className={draft ? "is-stale" : undefined}>
              <p className="mt-0 mb-2">For <b>{length}</b>{one ? <>: {one.name}{one.where && one.where !== one.name ? <span className="text-muted"> · {one.where}</span> : null}</> : null}</p>
              {one ? (
                <>
                <ResultSummary stats={[
                  { label: "Hold", value: String(one.hold), hint: `${levelText(level)} service level` },
                  { label: "Chance of enough", value: enoughText(one.enough, level) },
                  { label: "With one fewer", value: one.hold > 0 ? enoughText(one.oneLess, level) : "\u2014" },
                  { label: "Failures expected", value: countText(one.expected) },
                ]} />
                <SparesRiskChart answer={{ hold: one.hold, service_level: level, risk_curve: one.cdf.map((c, n) => [n, Math.max(0, 1 - c)]) }} over={length} />
                </>
              ) : (
                <ScrollCue className="maint-scroll ft-scroll">
                  <table className="table">
                    <caption className="sr-only">How many to hold for {length} at {levelText(level)}</caption>
                    <thead><tr><th scope="col">Part</th><th scope="col" className="num">Hold</th><th scope="col" className="num">Chance of enough</th>
                      <th scope="col" className="num">With one fewer</th><th scope="col" className="num">Failures expected</th></tr></thead>
                    <tbody>{rows.map((r) => (
                      <tr key={r.key} className={r.total ? "ft-group" : undefined}>
                        <th scope="row"><span className="ft-owner">{r.name}</span>{r.where && <span className="ft-owner-meta text-muted xs">{r.where}</span>}</th>
                        <td className="num"><b>{r.hold}</b></td><td className="num">{enoughText(r.enough, level)}</td>
                        <td className="num">{r.hold > 0 ? enoughText(r.oneLess, level) : "\u2014"}</td><td className="num">{countText(r.expected)}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </ScrollCue>
              )}
              <Fold title="How it&apos;s worked out"><p className="text-muted sm mt-1 mb-0">{sp.hold_note}</p></Fold>
              </div>
            </>
          )}
    </Section>
  );
}

// An unsaved what-if operating plan (a second shift from 1 March; five more nights), set beside the
// forecast on the plans as recorded: the same "It runs" fields as Operations (PlanKind, SetRunsFirst),
// a From date, and Compare. The answer is a table, as planned against what if, with the change: hours,
// failures, the chance of none, costs and each task's dates; and By month for both. Nothing is saved:
// the records are read as if the plan were set, and the plan as recorded is unchanged.
function PlanWhatIf({ out, root, money, asked, onAsk, busy }) {
  const positions = (out.by_position || []).map((x) => x.position);
  const [who, setWho] = useState(out.position?.id || positions[0]?.id || "");
  const [form, setForm] = useState(null);
  const [picked, setFrom] = useState("");
  const from = picked || today();
  const [problem, setProblem] = useState(null);
  const [loadError, setLoadError] = useState(null);
  useEffect(() => {
    if (!who) return undefined;
    let live = true;
    setForm(null);
    // Start from the plan it runs to now (its own, or the one from above), to change what differs.
    getOperatingPlan("position", who, root)
      .then((d) => live && setForm(formFromPlan(d.plan, today())))
      .catch((e) => live && (setLoadError(e.message), setForm(formFromPlan(null, today()))));
    return () => { live = false; };
  }, [who, root]);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const side = out.plan_whatif || null;
  const compare = () => {
    const got = planFromForm(form);
    if (got.problem) { setProblem(got.problem); return; }
    setProblem(null);
    onAsk({ plan: got.plan, from, position_id: who });
  };
  const rows = side ? planCompareRows(side, money).filter((r) => r.key !== "hours" || hoursCount(out)) : [];
  const [km] = countedColumns(out);
  const [kmThen] = countedColumns(side);
  return (
    <ResultDetails summary="Operating plan: what if" open={!!asked}>
      <p className="text-muted sm mt-1 mb-0">Try a different way of running (a second shift from a date, more runs) and see its forecast beside the plan as recorded. Nothing is saved.</p>
      {positions.length > 1 && (
        <Field label="On">
          <Select value={who} ariaLabel="The position the what-if plan is on" options={positions.map((p) => ({ value: p.id, label: p.name }))}
                  onChange={(v) => { setWho(v); onAsk(null); }} />
        </Field>
      )}
      {loadError && <p className="text-muted sm mt-1 mb-0">Couldn&apos;t read its plan now ({loadError}): starting from a repeating week.</p>}
      {!form ? <Loading inline as="p" label="Reading its plan…" /> : (
        <div className="ft-plan-form op-inputs">
          <PlanKind form={form} set={set} />
          <OtherUse form={form} set={set} />
          <SetRunsFirst form={form} set={set} />
          <div className="cluster items-end justify-between gap-3">
            <Field label="What-if from" help="The what-if takes over that day; before it, the plan as recorded. Not the forecast window's From.">
              <DateInput value={from} min={today()} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <div className="actions flex-nowrap">
              {asked && <button type="button" className="secondary sm" onClick={() => onAsk(null)}>Clear</button>}
              <Button type="button" variant="secondary" onClick={compare}>Compare</Button>
            </div>
          </div>
          {problem && <p className="field-error" role="alert">{problem}</p>}
        </div>
      )}
      {asked && !side && <p className="text-muted sm mt-1 mb-0" role="status">{busy ? "Calculating…" : ""}</p>}
      {side && (
        <section className="ft-plan-compare" aria-label="As planned against the what-if plan">
          <p className="ft-lead-line"><b>{side.words}.</b> {side.ended.length ? `It takes over from ${side.ended.map((p) => p.text).join("; ")} that day. ` : ""}{side.left_out.length ? `A later plan of its own is left out: ${side.left_out.map((p) => p.text).join("; ")}. ` : ""}{side.note}</p>
          {side.unchanged && <p className="field-warning" role="status">{side.unchanged}</p>}
          <ScrollCue className="maint-scroll ft-scroll">
            <table className="table">
              <caption className="sr-only">As planned against what if</caption>
              <thead><tr><th scope="col" /><th scope="col" className="num">As planned</th><th scope="col" className="num">What if</th><th scope="col" className="num">Change</th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.key} className={r.task ? "ft-plan-task" : undefined}>
                  <th scope="row">{r.task ? <>{r.label}<span className="ft-owner-meta text-muted xs">Falls due</span></> : r.label}</th>
                  <td className={r.task ? "ft-plan-dates" : "num"}>{r.now}</td><td className={r.task ? "ft-plan-dates" : "num"}>{r.alt}</td>
                  <td className="num">{r.change}</td>
                </tr>
              ))}</tbody>
            </table>
          </ScrollCue>
          <ResultDetails summary={`By ${out.of?.period === "week" ? "week" : "month"}: as planned and what if`}>
            <ScrollCue className="maint-scroll ft-scroll">
              <table className="table">
                <thead><tr><th scope="col">From</th>{km && <><th scope="col" className="num">{km.label}</th><th scope="col" className="num">{km.label}, what if</th></>}
                  {hoursCount(out) && <><th scope="col" className="num">Hours</th><th scope="col" className="num">Hours, what if</th></>}
                  <th scope="col" className="num">Failures</th><th scope="col" className="num">Failures, what if</th>
                  <th scope="col" className="num">Failure cost</th><th scope="col" className="num">Failure cost, what if</th></tr></thead>
                <tbody>{(out.rows || []).map((r, k) => {
                  const w = side.rows[k] || {};
                  const hrs = (v) => (v == null ? "\u2014" : `${sig3(v)} h`);
                  return (
                    <tr key={r.start}><td>{formatDate(r.start)}</td>
                      {km && <><td className="num">{countedText(km.amounts[k], km.unit)}</td><td className="num">{countedText(kmThen?.amounts[k], km.unit)}</td></>}
                      {hoursCount(out) && <><td className="num">{hrs(r.hours)}</td><td className="num">{hrs(w.hours)}</td></>}
                      <td className="num">{r.failures == null ? "\u2014" : countText(r.failures)}</td><td className="num">{w.failures == null ? "\u2014" : countText(w.failures)}</td>
                      <td className="num">{r.unplanned_cost == null ? "\u2014" : money(r.unplanned_cost)}</td><td className="num">{w.unplanned_cost == null ? "\u2014" : money(w.unplanned_cost)}</td></tr>
                  );
                })}</tbody>
              </table>
            </ScrollCue>
          </ResultDetails>
        </section>
      )}
    </ResultDetails>
  );
}

// The failures (the changes to make) in each month, or week, of the window; and on the Hours forecast the
// hours it runs in each, from its own plan or counter.
function FailuresByPeriod({ out }) {
  return <PeriodBars out={out} values={(out.rows || []).map((r) => r.failures)} title="Failures expected each" axis="Failures a" fmt={countText} />;
}
function HoursByPeriod({ out }) {
  const cols = hoursCount(out) ? hourColumns(out) : [];
  if (cols.length !== 1) return null;
  return <PeriodBars out={out} values={cols[0].hours} title="Operating hours each" axis="Operating hours a" fmt={(v) => formatCount(v)} unit="h" />;
}

// One figure for each month, or week: what By month lists, as bars, with each bar's number on it while there's
// room (on its end on a phone, where a bar is narrower than its number). A month the window covers only part of
// says so when it's pointed at, as its row in the table does.
function PeriodBars({ out, values, title, axis, fmt, unit = "" }) {
  const phone = usePhone();
  const rows = out.rows || [];
  if (rows.length < 2 || !values.some((v) => v > 0)) return null;
  const word = out.of?.period === "week" ? "week" : "month";
  const years = new Set(rows.map((r) => r.start.slice(0, 4))).size;
  const x = rows.map((r) => (word === "week" ? formatDate(r.start, { year: false }) : years > 1 ? formatMonth(r.start) : formatMonth(r.start).split(" ")[0]));
  const y = values.map((v) => v || 0);
  const said = (v) => `${fmt(v)}${unit && ` ${unit}`}`;
  return (
    <Plot label={`${title} ${word}`} download={`${title} ${word}`}
          data={[{ type: "bar", x: rows.map((_, k) => k), y, marker: { color: ACCENT },
            ...(rows.length <= 14 ? { text: y.map(fmt), textposition: "outside", cliponaxis: false, constraintext: "none", textangle: phone ? -90 : 0 } : {}),
            customdata: rows.map((r, k) => `${periodLabel(r, word, k === 0, k === rows.length - 1)}: ${said(y[k])}`), hovertemplate: "%{customdata}<extra></extra>" }]}
          layout={{ height: 240, bargap: 0.35, showlegend: false, ...(phone ? {} : { uniformtext: { mode: "hide", minsize: 10 } }),
            xaxis: { ...barTicks(x), title: { text: word === "week" ? "Week starting" : years > 1 ? "Month" : `Month of ${rows[0].start.slice(0, 4)}` } },
            // Room over the tallest bar for its number, so none sits on the top gridline.
            yaxis: { title: { text: `${axis} ${word}` }, range: [0, Math.max(...y) * (phone ? 1.25 : 1.12)] } }} />
  );
}
// At most a dozen or so labels under the bars, evenly spaced.
function barTicks(labels) {
  const every = Math.ceil(labels.length / 14);
  const at = labels.map((_, k) => k).filter((k) => k % every === 0);
  return { tickmode: "array", tickvals: at, ticktext: at.map((k) => labels[k]) };
}

// By month (by week for a short window): each period's operating hours beside its work and failures, so
// the map from dates to hours can be checked month by month; the hours are the opened position's own
// (its plan, or its hours counter), else each position's below it that has its own (at most four shown,
// all in the CSV). A total row, and Export CSV. On the Hours forecast with no labour hours recorded,
// open: the operating hours are then the hours there are to read (`hoursView`). Open, too, for a year or less
// (13 rows when it starts part way through a month): it's what's copied into an order.
function ByPeriodRecords({ out, money, hoursView = false, costsView = false }) {
  const word = out.of?.period === "week" ? "week" : "month";
  // A life in km shows its km, and the hours only where something here goes by them.
  const all = hoursCount(out) ? hourColumns(out) : [];
  const use = countedColumns(out).slice(0, 4);
  const cols = all.slice(0, Math.max(0, 4 - use.length));
  const rows = out.rows || [];
  const sum = (key) => rows.reduce((a, r) => a + Number(r[key] || 0), 0);
  const failures = rows.some((r) => r.failures != null);
  const unplanned = rows.some((r) => r.unplanned_cost != null);
  // What has nothing in any month is left out of the table (the CSV has every column): tasks, labour hours and
  // costs on a register that has lives and no tasks yet. The view's own column stays.
  const some = (key) => rows.some((r) => Number(r[key]) > 0);
  const has = { tasks: some("tasks"), labour: some("labour_hours") || hoursView, planned: some("planned_cost") || costsView,
    unplanned: some("unplanned_cost") || costsView };
  // A month reads "Dec 2026", the first one "Dec 2026 (from 2 Dec)" when the window starts part way
  // through it, the last "Dec 2027 (to 1 Dec)" when it ends there; a week "Week of 7 Dec 2026".
  const label = (r, k) => periodLabel(r, word, k === 0, k === rows.length - 1);
  const failureCol = failures ? [{ key: "failures", label: "Failures", cell: (r) => (r.failures == null ? "—" : countText(r.failures)), total: countText(sum("failures")) }] : [];
  const runs = [
    ...use.map((u) => ({ key: u.key, label: u.label, cell: (r, k) => countedText(u.amounts[k], u.unit), total: countedText(u.total, u.unit) })),
    ...cols.map((c) => ({ key: c.key, label: c.label, cell: (r, k) => (c.hours[k] == null ? "—" : `${sig3(c.hours[k])} h`),
      total: c.total == null ? "—" : `${formatNumber(c.total, { sig: 5 })} h` })),
  ];
  // Each view's own question comes straight after the month: the hours it runs on the Hours forecast, else the failures.
  const columns = [
    ...(hoursView ? [...runs, ...failureCol] : [...failureCol, ...runs]),
    has.tasks && { key: "tasks", label: "Tasks", cell: (r) => sig3(r.tasks), total: sig3(sum("tasks")) },
    has.labour && { key: "labour", label: "Labour hours", cell: (r) => `${sig3(r.labour_hours || 0)} h`, total: `${sig3(sum("labour_hours"))} h` },
    has.planned && { key: "planned", label: "Planned", cell: (r) => money(r.planned_cost || 0), total: money(sum("planned_cost")) },
    has.unplanned && { key: "unplanned", label: "Unplanned", cell: (r) => (r.unplanned_cost == null ? "—" : money(r.unplanned_cost)),
      total: unplanned ? money(sum("unplanned_cost")) : "—" },
  ].filter(Boolean);
  const noLabour = rows.every((r) => !(Number(r.labour_hours) > 0));
  const hoursOnly = hoursView && noLabour && all.length > 0;
  return (
    <ResultDetails summary={hoursOnly ? `By ${word}: operating hours` : `By ${word}`} open={hoursOnly || rows.length <= 13}>
      <div className="ft-period-actions actions items-baseline justify-between">
        {!all.length && use.length > 0 && <span className="text-muted sm">{use[0].label.split(/[,:]/)[0]} from {(out.use_basis || []).map((t) => t.replace(/^\S+ from /, "")).slice(0, 2).join("; ")}.</span>}
        {all.length > 0 && <span className="text-muted sm">{all.length > cols.length ? `Hours for the first ${cols.length} of ${all.length} positions with hours of their own; all are in the CSV. ` : ""}Operating hours from {all[0].key === "own" ? "this position's" : "each position's"} operating plan or hours counter.</span>}
        <button type="button" className="secondary sm" onClick={() => downloadCsv(byPeriodCsv(out), csvFileName("Forecast", `by ${word}`))}>Export CSV</button>
      </div>
      <ScrollCue className="maint-scroll ft-scroll ft-periods">
        <table className="table table-pin">
          <caption className="sr-only">By {word}</caption>
          <thead><tr><th scope="col">{word === "month" ? "Month" : "Week"}</th>{columns.map((c) => <th key={c.key} scope="col" className="num">{c.label}</th>)}</tr></thead>
          <tbody>{rows.map((r, k) => (
            <tr key={r.start}><td>{label(r, k)}</td>{columns.map((c) => <td key={c.key} className="num">{c.cell(r, k)}</td>)}</tr>
          ))}</tbody>
          <tfoot><tr><th scope="row">Total</th>{columns.map((c) => <td key={c.key} className="num">{c.total}</td>)}</tr></tfoot>
        </table>
      </ScrollCue>
    </ResultDetails>
  );
}

// The Explorer forecast's window as the server takes it: {months} for 12, 24, 36 or 60 months, else
// {window, windowUnit}; {invalid: what's wrong} for one that can't be asked (nothing is asked).
function recordsWindow(span, firstDay) {
  const wrong = windowProblem(span, { firstDay, today: today() });
  if (wrong) return { invalid: wrong };
  const v = typedNumber(span.value);
  if (span.unit === "months" && [12, 24, 36, 60].includes(v)) return { months: v };
  return { window: v, windowUnit: span.unit === HOURS_WINDOW ? "hours" : span.unit };
}

// {task_id: {mode, every}} → the what-if the server takes ({task_id: {drop} | {interval}}), changed tasks only.
function whatifOf(changes) {
  const out = {};
  for (const [id, c] of Object.entries(changes)) {
    if (c.mode === "drop") out[id] = { drop: true };
    else if (c.mode === "stretch" && Number(c.every) > 0) out[id] = { interval: Number(c.every) };
  }
  return out;
}

// The supporting tasks here (forecast plan step 7): each one's worth (a comparison, on no line), and a
// what-if: stretch it or drop it to see the forecast beside the plan as recorded. Nothing is written.
function SupportWhatIf({ worth, changes, setChanges, alt, busy, money }) {
  const set = (id, patch) => setChanges((c) => ({ ...c, [id]: { mode: "", every: "", ...(c[id] || {}), ...patch } }));
  return (
    <section className="ft-whatif" aria-label="Supporting tasks: what if">
      <CardHeader level={3} spaced title="Supporting tasks: what if" />
      <ul className="ft-whatif-list">
        {worth.map((w) => {
          const c = changes[w.task_id] || { mode: "", every: "" };
          const ratio = (alt?.ratios || []).flatMap((r) => r.tasks).find((t) => t.id === w.task_id);
          return (
            <li key={w.task_id}>
              <span className="ft-owner">{w.name}</span>
              <span className="ft-owner-meta text-muted xs">Every {sig3(w.interval)} {w.unit} (its life assumes every {sig3(w.reference)} {w.unit}) · Failures avoided: {countText(w.avoids_failures)}{w.avoids_cost != null ? ` · Their cost: ${money(w.avoids_cost)}` : ""}{w.costs != null ? ` · Its cost: ${money(w.costs)}` : ""} · If it isn&apos;t done: failure rate × {sig3(w.k)}</span>
              <div className="ft-clause">
                <Select ariaLabel={`What if: ${w.name}`} value={c.mode} options={WHATIFS} onChange={(v) => set(w.task_id, { mode: v })} />
                {c.mode === "stretch" && (
                  <QuantityInput type="text" label={`${w.name}: stretched to every`} suffix={w.unit} value={c.every}
                                 onChange={(x) => set(w.task_id, { every: x })} />
                )}
                {ratio && <span className="text-muted">failure rate × {formatNumber(ratio.mult)} on average</span>}
                {ratio?.approximate && <Chip tone="warning" title="The interval is more than a fifth of the part's mean life: the averaged ratio is a rough guide">Approximate</Chip>}
              </div>
            </li>
          );
        })}
      </ul>
      {alt && <p className="text-muted sm mt-1 mb-0">{busy ? "Calculating… " : ""}The column &quot;With your changes&quot; is the forecast with these changes; the plan as recorded is unchanged and nothing is written.</p>}
    </section>
  );
}

export default function ForecastTool() {
  const location = useLocation();
  const [params] = useSearchParams();
  const view = viewOf(location.pathname);
  const from = fromParam(params);
  if (from) return <FromRecords key={`${from.kind}:${from.id}`} view={view} from={from} root={params.get("root")} tab={params.get("tab")} />;
  return <SentenceTool view={view} />;
}

// What the window's unit goes by, said under it: a window in use is put on the calendar at its rate.
function horizonHelp(windowUnit, partUnit, runPer) {
  if (windowUnit === HOURS_WINDOW) return runPer === "all" ? "Put on the calendar at 24 h a day (running all the time)." : "Put on the calendar at the running hours above.";
  if (windowUnit && partUnit && windowUnit === partUnit && !isHours(partUnit) && !isCalendar(partUnit)) {
    return `Put on the calendar at the ${unitInText(partUnit)} a unit adds a day.`;
  }
  return null;
}

// A kept life back in the picker: typed parameters as they were; a saved model by its id, read again.
const typedLife = (m) => (m?.source === "params" ? m : null);
const savedLife = (m) => (m?.source === "saved" ? m.modelId || "" : "");

function SentenceTool({ view }) {
  // What's typed is kept for the tab: Back, a reload or another page doesn't empty the form.
  const typedKey = `forecast-quick:${view.value}`;
  // Opened for a part (?part= and ?units=, from an item class's Spares tab): its name and how many, unless
  // it's the part the form was already on.
  const [params] = useSearchParams();
  const [kept] = useState(() => {
    const last = lastTyped(typedKey);
    const partName = params.get("part");
    if (!partName || last.form?.partName === partName) return last;
    return { form: { part: true, partName, units: params.get("units") || "1" }, typing: true };
  });
  const [form, setForm] = useState(() => (kept.form ? { ...BLANK, ...kept.form }
    : view.value === "spares" ? { ...BLANK, part: true } : { ...BLANK, work: { ...BLANK_WORK } }));
  const [model, setModel] = useState(() => typedLife(kept.model));
  // The life picker starts from a kept life, and starts again when a row below is opened or a new part begun.
  const [picker, setPicker] = useState({ n: 0, savedId: savedLife(kept.model), source: kept.typing ? "params" : null });
  useEffect(() => keepTyped(typedKey, { form, model }), [typedKey, form, model]);
  const [source, setSource] = useState("saved"); // the life picker's source: saved | params
  // Each part's stock answer, one row a part (sparesParts.js), for this tab.
  const [parts, setParts] = useState(() => lastTyped(PARTS_KEY).rows || []);
  useEffect(() => keepTyped(PARTS_KEY, { rows: parts }), [parts]);
  const [run, setRun] = useState({ busy: false, out: null, error: null, sent: null });
  // The problems shown after Calculate was pressed: each stays beside its field until it's fixed.
  const [asked, setAsked] = useState(new Set());
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setWork = (patch) => setForm((f) => ({ ...f, work: { ...(f.work || BLANK_WORK), ...patch } }));
  const currency = workspaceCurrency();
  const money = useMoney();

  // A saved model brings its unit; typed parameters take the unit picked (hours by default).
  const unit = form.part ? (model?.unit || (source === "params" ? form.partUnit : "")) : "";
  const probs = problems(form, form.part ? model : null, unit, view.value);
  useWorkspace(); // today is the workspace's, once its time zone is read
  const day = today();
  const body = useMemo(() => (probs.length ? null : requestOf(form, model, unit, day)), [probs.length, form, model, unit, day]); // eslint-disable-line react-hooks/exhaustive-deps
  const errorOf = (field) => (asked.has(field) ? probs.find((p) => p.field === field)?.text || null : null);
  const stale = !!run.out && !!run.sent && JSON.stringify(body) !== run.sent;

  const calculate = (e) => {
    e?.preventDefault();
    if (probs.length) {
      // Never silent: say what blocks it beside each field, and go to the first.
      setAsked(new Set(probs.map((p) => p.field)));
      const first = document.getElementById(`ft-${probs[0].field}`);
      const target = first?.matches("input, textarea, button") ? first : first?.querySelector("input, textarea, button");
      target?.focus();
      return;
    }
    setAsked(new Set());
    const sent = JSON.stringify(body);
    setRun((r) => ({ ...r, busy: true, error: null }));
    quickForecast(body)
      .then((out) => {
        setRun({ busy: false, out, error: null, sent, typed: { form, model } });
        if (view.value === "spares") setParts((rows) => keepPart(rows, partRow(out, { form, model })));
      })
      .catch((err) => setRun((r) => ({ ...r, busy: false, error: err.message, sent })));
  };

  // A row's inputs back in the form, or the form cleared for the next part (how it runs and the service level stay).
  const formRef = useRef(null);
  const restart = (nextForm, nextModel) => {
    setForm(nextForm);
    setModel(typedLife(nextModel));
    setPicker((p) => ({ n: p.n + 1, savedId: savedLife(nextModel), source: nextModel ? null : source,
      // The next part starts on the last one's distribution, its numbers blank.
      like: nextModel || !typedLife(model) ? null : { source: "params", distribution_id: model.distribution_id, params: [] } }));
    setAsked(new Set());
    setRun({ busy: false, out: null, error: null, sent: null });
    document.getElementById("ft-partName")?.focus({ preventScroll: true });
    // To the form, under the page's bar: the list above it can be long.
    const top = formRef.current?.getBoundingClientRect().top;
    if (top != null) window.scrollBy({ top: top - 76, behavior: "smooth" });
  };
  const nextPart = () => restart({ ...BLANK, part: true, runPer: form.runPer, runHours: form.runHours, horizon: form.horizon, horizonUnit: form.horizonUnit,
    partUnit: form.partUnit, spares: form.spares?.service_level ? { service_level: form.spares.service_level } : {} }, null);

  const out = run.out?.status === "ok" ? run.out : null;
  const spares = view.value === "spares";
  const held = spares && out?.part?.spares?.status === "ok";
  // One line that says the tiles' own number again: folded, under how it's counted.
  const lone = spares && out?.lines.length === 1;
  const repairable = !!form.spares?.repairable;
  const asks = { spares: form.spares || {}, onChange: (v) => set({ spares: v }), ownUnits: true };
  const answerRef = useAnswerInView(out);
  const ages = parseAges(form.ages);
  const anyAge = ageless(model);
  const otherUnit = form.part && unit && !isHours(unit) && !isCalendar(unit);
  const partNow = unit ? unitInText(unit) : "";
  const viewWord = view.value === "hours" ? "Hours" : view.value === "costs" ? `Cost (${currency})` : "Spares";

  // The Spares forecast asks about the part first, then what its stock has to cover; the other views lead with
  // the work. Keyed, so switching views moves a section with what's typed in it.
  const workSection = (
    <Section key="work" title="Work on a schedule" className="ft-sec"
             action={form.work ? { label: "Remove", quiet: true, onClick: () => set({ work: null }), ariaLabel: "Remove the work on a schedule" }
               : { label: "Add", plus: true, onClick: () => set({ work: { ...BLANK_WORK } }), ariaLabel: "Add work on a schedule" }}>
      {!form.work ? <p className="ft-quiet text-muted sm">Not included. Add work done on a schedule (greasing, a test, a planned replacement): no model needed.</p> : (
        <div className="ft-fields">
          <Field label="What's done" optional>
            <TextInput placeholder="e.g. Grease deck spindles" value={form.work.name} onChange={(e) => setWork({ name: e.target.value })} />
          </Field>
          <Field label="Every" id="ft-every" error={errorOf("every")}>
            <QuantityInput type="text" label="Every" value={form.work.every} onChange={(x) => setWork({ every: x })}
                           units={WORK_UNITS} unit={form.work.unit} unitLabel="Unit of the interval" onUnitChange={(v) => setWork({ unit: v })} />
          </Field>
          {view.value === "hours" && (
            <Field label="Hours each time" optional>
              <QuantityInput type="text" label="Hours each time" suffix="h" chars={5} value={form.work.hoursEach} onChange={(x) => setWork({ hoursEach: x })} />
            </Field>
          )}
          {view.value === "costs" && (
            <Field label={`Cost each time (${currency})`} optional>
              <TextInput inputMode="decimal" value={form.work.costEach} onChange={(e) => setWork({ costEach: e.target.value })} />
            </Field>
          )}
          {view.value === "spares" && !(form.part && form.work.effect === "replaces") && (
            <Field label="Spares each time" optional>
              <InputGroup label="How many of which spare">
                <TextInput inputMode="decimal" className="ft-n" aria-label="How many" value={form.work.sparesEach} onChange={(e) => setWork({ sparesEach: e.target.value })} />
                <Addon>×</Addon>
                <TextInput aria-label="Which spare" placeholder="e.g. grease" value={form.work.spareName} onChange={(e) => setWork({ spareName: e.target.value })} />
              </InputGroup>
            </Field>
          )}
          {form.part && (
            <Field label="What it does to the part" id="ft-effect" error={errorOf("effect")}>
              <Select value={form.work.effect} options={EFFECTS.map((x) => ({ ...x, label: x.label[0].toUpperCase() + x.label.slice(1) }))}
                      onChange={(v) => setWork({ effect: v })} />
            </Field>
          )}
          {form.part && form.work.effect === "supports" && (
            <Field label="If it isn't done: failure rate ×" id="ft-impact" optional error={errorOf("impact")}>
              <TextInput inputMode="decimal" placeholder="e.g. 2" value={form.work.impactK} onChange={(e) => setWork({ impactK: e.target.value })} />
            </Field>
          )}
          {form.part && form.work.effect === "supports" && (
            <Field label="What if it's">
              <Select value={form.work.whatif} options={WHATIFS.map((x) => ({ ...x, label: x.label[0].toUpperCase() + x.label.slice(1) }))}
                      onChange={(v) => setWork({ whatif: v })} />
            </Field>
          )}
          {form.part && form.work.effect === "supports" && form.work.whatif === "stretch" && (
            <Field label="Stretched to every" id="ft-whatifEvery" error={errorOf("whatifEvery")}>
              <QuantityInput type="text" label="Stretched to every" suffix={form.work.unit}
                             value={form.work.whatifEvery} onChange={(x) => setWork({ whatifEvery: x })} />
            </Field>
          )}
        </div>
      )}
    </Section>
  );
  const partSection = (
    <Section key="part" title="A part that fails" className="ft-sec"
             action={form.part ? { label: "Remove", quiet: true, onClick: () => set({ part: false }), ariaLabel: "Remove the part that fails" }
               : { label: "Add", plus: true, onClick: () => set({ part: true }), ariaLabel: "Add a part that fails" }}>
      {!form.part ? <p className="ft-quiet text-muted sm">Not included. Add a part with a life model to forecast its failures.</p> : (
        <>
          <div id="ft-life" className="ft-life">
            <ModelPicker key={picker.n} layout="grid" value={model || picker.like} onChange={setModel} preferSaved unit={unit}
                         initialSavedId={picker.savedId} initialSource={picker.source || null} onSource={setSource}>
              {source !== "params" ? (model?.unit && (
                <Field label="Unit">
                  <span className="ft-fixed" title="A saved model brings its own unit">{unitInText(model.unit)} (the model&apos;s)</span>
                </Field>
              )) : (
                <Field label="Unit" id="ft-unit" error={errorOf("unit")} help="Of its age and its life.">
                  <Select value={form.partUnit} options={PART_UNITS} onChange={(v) => set({ partUnit: v })} />
                </Field>
              )}
              <Field label="Age now" id="ft-age" error={errorOf("age")}
                     optional={anyAge}
                     help={ages.ages?.length > 1 ? `${ages.ages.length} ages under More options.` : anyAge ? "Makes no difference at a constant failure rate." : "How old it is today."}>
                <QuantityInput type="text" label="Age now" suffix={partNow} chars={8} value={ages.ages?.length > 1 ? "" : form.ages}
                               disabled={ages.ages?.length > 1} placeholder="e.g. 9,000" onChange={(x) => set({ ages: x })} />
              </Field>
            </ModelPicker>
            {errorOf("life") && <p className="field-error" role="alert">{errorOf("life")}</p>}
          </div>
          <div className="ft-fields">
            {view.value === "hours" && (
              <Field label="Hours if it fails" optional>
                <QuantityInput type="text" label="Hours if it fails" suffix="h" chars={5} value={form.hoursIfFails} onChange={(x) => set({ hoursIfFails: x })} />
              </Field>
            )}
            {view.value === "costs" && (
              <Field label={`Cost if it fails (${currency})`} optional>
                <TextInput inputMode="decimal" value={form.costIfFails} onChange={(e) => set({ costIfFails: e.target.value })} />
              </Field>
            )}
            {view.value === "costs" && (
              <Field label={`Budget for the window (${currency})`} optional help="Adds the chance the cost passes it.">
                <TextInput inputMode="decimal" value={form.budget || ""} onChange={(e) => set({ budget: e.target.value })} />
              </Field>
            )}
            {otherUnit && (
              <Field label={`${partNow[0].toUpperCase()}${partNow.slice(1)} a unit adds a day`} id="ft-usePerDay" error={errorOf("usePerDay")}>
                <TextInput inputMode="decimal" value={form.usePerDay} onChange={(e) => set({ usePerDay: e.target.value })} />
              </Field>
            )}
          </div>
        </>
      )}
    </Section>
  );
  const stockSection = form.part && (
    <Section key="stock" title="How many to hold" className="ft-sec">
      <div className="ft-fields">
        {repairable
          ? <SparesField name="turnaround" {...asks} id="ft-turnaround" error={errorOf("turnaround")} placeholder="e.g. 30" help="From failing to back on the shelf." />
          : <SparesField name="lead_time" {...asks} id="ft-leadTime" error={errorOf("leadTime")} placeholder="e.g. 8" help="From ordering one to having it." />}
        <SparesField name="stock" {...asks} optional placeholder="e.g. 2" />
        <SparesField name="service_level" {...asks} help="The chance of not running out." />
        <Field label={`Cost of a spare (${currency})`} optional>
          <TextInput inputMode="decimal" value={form.spareCost} onChange={(e) => set({ spareCost: e.target.value })} />
        </Field>
      </div>
      <div className="mt-3"><SparesField name="repairable" {...asks} /></div>
    </Section>
  );

  return (
    <ToolFrame view={view}>
      <ForecastFromPosition view={view.value} />
      {spares && <SparesParts rows={parts} current={held ? run.typed.form.partName.trim() : null} like={form} start={day}
                              onAdd={(rows) => setParts((list) => rows.reduce(keepPart, list))}
                              onNext={nextPart} onOpen={(r) => restart(r.typed.form, r.typed.model)}
                              onRemove={(r) => setParts((rows) => rows.filter((x) => x !== r))} />}
      <form ref={formRef} className="ft-form" onSubmit={calculate} noValidate aria-label="What to forecast">
        <Card className="ft-inputs">
          {spares && <CardHeader title="One part" />}
          <div className="ft-fields">
            {spares && (
              <Field label="Part" id="ft-partName" optional>
                <TextInput value={form.partName} placeholder="e.g. Fan belt B-75" onChange={(e) => set({ partName: e.target.value })} />
              </Field>
            )}
            <Field label="Units" id="ft-units" error={errorOf("units")} help={ages.ages?.length > 1 ? "Counted from the ages under More options." : null}>
              <TextInput inputMode="numeric" value={ages.ages?.length > 1 ? String(ages.ages.length) : form.units}
                         disabled={ages.ages?.length > 1} onChange={(e) => set({ units: e.target.value })} />
            </Field>
            <Field label="Running">
              <Select value={form.runPer} options={RUNNING.map((r) => ({ ...r, label: r.value === "all" ? "All the time" : r.value === "day" ? "Hours a day" : "Hours a week" }))}
                      onChange={(v) => set({ runPer: v })} />
            </Field>
            {form.runPer !== "all" && (
              <Field label={form.runPer === "day" ? "Hours a day" : "Hours a week"} id="ft-runHours" error={errorOf("runHours")}>
                <QuantityInput type="text" label={form.runPer === "day" ? "Hours a day" : "Hours a week"} suffix="h" chars={5} value={form.runHours} placeholder="12"
                               onChange={(x) => set({ runHours: x })} />
              </Field>
            )}
            <Field label="Next" id="ft-horizon" error={errorOf("horizon")}
                   help={horizonHelp(form.horizonUnit, unit, form.runPer)}>
              <QuantityInput type="text" label="Next" chars={5} value={form.horizon} placeholder="12"
                             units={windowUnits(form.part ? unit : "")} unit={form.horizonUnit || "months"} unitLabel="Unit of the window"
                             onChange={(x) => set({ horizon: x })} onUnitChange={(v) => set({ horizonUnit: v })} />
            </Field>
          </div>

          {spares ? [partSection, stockSection, workSection] : [workSection, partSection]}
          {errorOf("add") && <p className="field-error" role="alert">{errorOf("add")}</p>}

          <ResultDetails summary="More options">
            <div className="ft-fields">
              {form.part && (
                <Field label={`A different age for each unit${partNow ? ` (${partNow})` : ""}`} optional help="Spaces or new lines between; it counts the units for you.">
                  <TextArea value={ages.ages?.length > 1 ? form.ages : ""} placeholder="e.g. 120 900 1,450" onChange={(e) => set({ ages: e.target.value })} />
                </Field>
              )}
              {form.part && spares && <SparesField name="review" {...asks} optional placeholder="0" help="How often the stock is checked and reordered." />}
              {form.part && spares && <SparesField name="per_failure" {...asks} optional placeholder="1" help="How many of the part one failure uses." />}
              {form.part && !spares && (
                <Field label={`Cost of a spare (${currency})`} optional help="Added to each failure and each replacement.">
                  <TextInput inputMode="decimal" value={form.spareCost} onChange={(e) => set({ spareCost: e.target.value })} />
                </Field>
              )}
              {form.work && form.part && form.work.effect === "supports" && (
                <Field label="Grace (% of its interval)" optional help="How far overdue before the impact starts.">
                  <TextInput inputMode="decimal" value={form.work.grace} onChange={(e) => setWork({ grace: e.target.value })} />
                </Field>
              )}
              {form.work && form.part && form.work.effect === "replaces" && (
                <Field label="When the part is replaced">
                  <Select value={form.work.onReplace || "restart"} options={ON_REPLACE} onChange={(v) => setWork({ onReplace: v })} />
                </Field>
              )}
              {form.work && view.value !== "hours" && (
                <Field label="Hours each time" optional><TextInput inputMode="decimal" value={form.work.hoursEach} onChange={(e) => setWork({ hoursEach: e.target.value })} /></Field>
              )}
              {form.work && view.value !== "costs" && (
                <Field label={`Cost each time (${currency})`} optional><TextInput inputMode="decimal" value={form.work.costEach} onChange={(e) => setWork({ costEach: e.target.value })} /></Field>
              )}
              {form.part && view.value !== "hours" && (
                <Field label="Hours if it fails" optional><TextInput inputMode="decimal" value={form.hoursIfFails} onChange={(e) => set({ hoursIfFails: e.target.value })} /></Field>
              )}
              {form.part && view.value !== "costs" && (
                <Field label={`Cost if it fails (${currency})`} optional><TextInput inputMode="decimal" value={form.costIfFails} onChange={(e) => set({ costIfFails: e.target.value })} /></Field>
              )}
            </div>
          </ResultDetails>

          <RunButton type="submit" busy={run.busy} stale={stale} />
        </Card>
      </form>
      {run.error && <LoadFailed what="Couldn't work out the forecast." error={run.error} />}
      {run.out && run.out.status !== "ok" && <Callout tone="danger">{run.out.reason}</Callout>}
      {!run.out && !run.error && (
        <EmptyState className="ft-result" title={run.busy ? "Calculating…" : <>Set the inputs and press Calculate</>}>
          <p className="ft-quiet text-muted sm">{viewWord} for {Number(form.units) === 1 ? "1 unit" : `${form.units} units`} over {formWindowWords(form)}, by period, with the likely range ({LEVEL_TEXT} two-sided). Nothing is saved.</p>
        </EmptyState>
      )}
      {/* How many to hold leads, where a lead time (or a repair's) was given; the use over the window follows. */}
      {held && (
        <Card ref={answerRef} className={"ft-result" + (run.busy || stale ? " is-busy" : "")} aria-busy={run.busy || undefined} data-testid="fleet-spares">
          <CardHeader title={`${run.typed.form.partName.trim() || "Spares"}: ${out.part.spares.repairable ? "the pool to hold" : "how many to hold"}`}
                      subtitle={stale ? "Inputs changed: Calculate again to update this answer." : `${heldFor(run.typed.form.spares, out.units)} · added to Parts worked out here`}
                      actions={<Button size="sm" variant="secondary" onClick={nextPart}>+ Another part</Button>} />
          <SparesOut forecast={out.part} name={run.typed.form.partName.trim() || "Spares forecast"} overall={false} />
        </Card>
      )}
      {out && (
        <Card ref={held ? undefined : answerRef} className={"ft-result" + (run.busy || stale ? " is-busy" : "")} aria-busy={run.busy || undefined}>
          <CardHeader title={held ? `Spares used over ${windowWords(out)}` : view.title}
                      subtitle={stale ? "Inputs changed: Calculate again to update this answer."
                        : `${formatCount(out.units)} ${out.units === 1 ? "unit" : "units"} · ${held ? `to ${formatDate(out.end)}` : windowToWords(out)}`}
                      actions={<button type="button" className="secondary sm" onClick={() => downloadCsv(csvOf(out, view.value), csvFileName(view.title))}>Export CSV</button>} />
          <Answer out={out} view={view.value} money={money} held={held} />
          <WhatIf out={out} view={view.value} money={money} />
          {!lone && <Lines out={out} view={view.value} money={money} />}
          <NotCounted out={out} view={view.value} />
          {spares && out.part && !held && (
            <p className="ft-quiet text-muted sm">{out.part.spares ? out.part.spares.summary || out.part.spares.reason : "Enter a lead time above for how many to hold."}</p>
          )}
          {!held && <Chart out={out} view={view.value} money={money} />}
          <ResultDetails summary={`By ${String(out.period_label).replace(/s$/, "")}`}>
            {held && <Chart out={out} view={view.value} money={money} />}
            <ByPeriod out={out} view={view.value} money={money} />
          </ResultDetails>
          {lone && <ResultDetails summary="How it&apos;s counted"><Lines out={out} view={view.value} money={money} /></ResultDetails>}
          {view.value === "spares" && out.part && <WhenNext fc={out.part} />}
        </Card>
      )}
    </ToolFrame>
  );
}
