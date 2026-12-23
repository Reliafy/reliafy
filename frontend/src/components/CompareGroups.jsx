import { useEffect, useMemo, useRef, useState } from "react";
import { urlAsk } from "../urlAsks.js";
import { askedCompare, compareParams, keepCompare, lastCompare } from "../compareMemory.js";
import { droppedText, medianText, readingWindows, windowsAside } from "../compareInspections.js";
import { Link } from "react-router-dom";
import Select from "./Select.jsx";
import { LEVEL_TEXT } from "../levels.js";
import Plot from "./Plot.jsx";
import { COLORWAY, referenceShape } from "../plotTheme.js";
import { compareGroups, datasetsByGroup } from "../api.js";
import { downloadCsv } from "../csv.js";
import { unitInText, unitsNamed } from "./unitText.js";
import { guessCompareColumns, guessUnit } from "../datasetGuess.js";
import { statusFromReading, statusMeaning, statusValues, statusValuesWithBlank } from "../lifeData.js";
import StatusMeanings from "./StatusMeanings.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { ciPct } from "../levels.js";
import {
  UNADJUSTED_NOTE, chartFloor, comparisonRows, failedPct, fromNewText, halfFailedAt, pairwiseRows, pointsRange, pointsText, rangeMethod, rateScale, rateText,
  readAsText, statusCounts, swapText, tauNumber, weibullTraces, windowText,
} from "../compareWindow.js";
import "./Datasets.css";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { formatCount, formatDecimals, formatNumber, formatRange, formatWithUnit } from "../format.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Loading from "./ui/Loading.jsx";
import Swatch from "./ui/Swatch.jsx";
import Reason from "./ui/Reason.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";

import { itemName } from "./LibRows.jsx";
import Card from "./ui/Card.jsx";
// Compare groups within one dataset (#175): split by a column, overlay each
// group's Kaplan–Meier curve, test the difference (log-rank; Gray's test per
// failure mode) and say how much longer one group lasts on average (RMST).
// Laid out like a model page: the answer
// and its plot on the left, the inputs in a panel on the right.

// Groups take the theme's series colours in order.
const COLORS = COLORWAY;
const NARROW = "(max-width: 720px)";

const fmtP = (p) => (p == null ? "—" : p < 0.001 ? "< 0.001" : formatDecimals(p, { min: p < 0.01 ? 3 : 2, max: p < 0.01 ? 3 : 2 }));

// Where to fit a model to rows that are unit histories, not one row per unit.
const HISTORY_FIT = {
  recurrent: { to: "/models/recurrent/new", label: "fit a repairable model", what: "repair history" },
  degradation: { to: "/models/degradation", label: "fit a degradation model", what: "measurements" },
  time_varying: {
    to: "/models/new", label: "fit a covariate model to readings that change over time",
    what: "stretches of life at different covariate values",
  },
};

export default function CompareGroups({ dataset, splitBy, onCompared = null, onClose }) {
  const columns = dataset.columns || [];
  const distinct = dataset.profile?.distinct;
  const repeated = dataset.profile?.repeated_units;
  // The dataset's reading names its status column and failure mode: neither
  // is a group (a split by "Status" compares failed units with running ones).
  const reading = dataset.reading || {};
  const statusCol = dataset.profile?.status_column || reading.c || "";
  const modeCol = reading.e || "";
  const windows = readingWindows(reading);
  const first = useMemo(
    () => guessCompareColumns(columns, { distinct: distinct || {}, splitBy, x: windows?.from || dataset.reading?.x || dataset.last_mapping?.x || "",
                                         exclude: [statusCol, modeCol].filter(Boolean) }),
    [columns, distinct, splitBy, dataset.reading, dataset.last_mapping, windows?.from, statusCol, modeCol]
  );
  // Each column's few values (the dataset's profile), so a status column of
  // words ("Failed", "Removed, OK") is read as the fit reads it.
  const facts = useMemo(() => Object.fromEntries(columns.map((c) => [c.name, {
    dtype: c.dtype, values: dataset.profile?.values?.[c.name] || null, totals: dataset.profile?.value_totals?.[c.name] || null,
  }])), [columns, dataset.profile]);
  // The status column the data has is preselected: still-running units are
  // never counted as failures by default.
  const firstCensor = statusCol || first.censor;
  // Compared before in this tab: the same settings, worked out again as it opens (compareMemory.js).
  // A link to a comparison says them itself.
  const [kept] = useState(() => askedCompare(window.location.search, columns) || lastCompare(dataset.id, columns, splitBy));
  const [timeCol, setTimeCol] = useState(kept ? kept.timeCol : first.time);
  // Failures found at inspections: the age each unit was found failed, beside the one it was last seen working.
  const [endCol, setEndCol] = useState(kept?.endCol ?? (windows?.to || ""));
  const [groupCol, setGroupCol] = useState(kept ? kept.groupCol : first.group);
  const [censorCol, setCensorCol] = useState(kept ? kept.censorCol : firstCensor);
  // What each status value means: { c_invert, c_map } (lifeData.js). A
  // "failed"-style 0/1 column is 1 = failed, so it starts inverted.
  const [status, setStatus] = useState(() => kept?.status || statusFromReading(firstCensor, reading, facts, first.invert));
  const [causeCol, setCauseCol] = useState(kept ? kept.causeCol : modeCol);
  // The age each unit was first watched at, and how many units a row stands for: the reading's own columns,
  // so a unit that entered late isn't compared as one watched from new.
  const [entryCol, setEntryCol] = useState(kept?.entryCol ?? (reading.tl || (reading.i && reading.xl) || ""));
  const [countCol, setCountCol] = useState(kept?.countCol ?? (reading.n || ""));
  // The dataset's own unit ("hour" → "hours") when it names one.
  // Failing that, the unit the last model fitted to it used, or the time column's name ("Hours run").
  const [unit, setUnit] = useState(kept ? kept.unit : first.unit || unitsNamed(dataset.time_unit)
    || unitInText(dataset.last_mapping?.unit || "") || unitInText(guessUnit(first.time) || ""));
  const [tau, setTau] = useState(kept ? kept.tau : "");
  const [reference, setReference] = useState(kept ? kept.reference : null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [about, setAbout] = useState(false);
  const [ran, setRan] = useState(null);
  const card = useRef(null);

  const colOptions = columns.map((c) => ({ value: c.name, label: c.name, hint: c.dtype }));
  const optional = (label) => [{ value: "", label }, ...colOptions];

  // The settings as they are now, against the ones the answer was worked out with.
  const settingsAt = (upTo) => JSON.stringify([timeCol, endCol, groupCol, censorCol, causeCol, entryCol, countCol, status, unit, String(upTo)]);
  const settings = settingsAt(tau);
  // ``upTo``: the age to compare up to, when it's asked for beside the answer rather than typed.
  const run = async (ref = reference, upTo = tau) => {
    setLoading(true);
    setError(null);
    try {
      const t = upTo === "" ? null : Number(upTo);
      if (t != null && !(t > 0)) throw new Error("The age to compare up to must be more than 0.");
      const out = await compareGroups(dataset.id, {
        time_column: timeCol,
        // A dataset with exact ages on some rows and windows on the others is read as it is.
        time_right_column: endCol || (windowsAside(reading, timeCol) ? null : ""),
        group_column: groupCol,
        censor_column: censorCol || null,
        c_invert: !!censorCol && !!status.c_invert,
        c_map: censorCol && status.c_map ? status.c_map : null,
        // "none: all failed" said in so many words: otherwise the server reads
        // a status column the data has rather than count every row as failed.
        all_failed: !censorCol && !causeCol,
        cause_column: causeCol || null,
        entry_column: entryCol,
        count_column: countCol,
        unit: unit || null,
        tau: t,
        reference: ref,
      });
      setResult(out);
      setReference(out.reference);
      setTau(upTo);
      setRan(settingsAt(upTo));
      const asked = { timeCol, endCol, groupCol, censorCol, causeCol, entryCol, countCol, status, unit, tau: upTo, reference: out.reference };
      keepCompare(dataset.id, asked);
      onCompared?.(compareParams(asked));
      // On a phone the answer comes first, above the settings Compare was pressed under.
      if (window.matchMedia?.(NARROW).matches) card.current?.scrollIntoView({ block: "start" });
    } catch (e) {
      setError(e.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  // ?compare=<column>&run=1 (urlAsks.js): compared once as it opens, as if Compare were pressed.
  const autoRun = useRef(!!kept || (!!splitBy && urlAsk("run") === "1"));
  useEffect(() => {
    if (!autoRun.current || !timeCol || !groupCol || !dataset?.id) return;
    autoRun.current = false;
    run();
  }, [timeCol, groupCol, dataset?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // A new split starts from the default reference group.
  const split = useRef(`${groupCol} ${timeCol}`);
  useEffect(() => {
    if (split.current === `${groupCol} ${timeCol}`) return;
    split.current = `${groupCol} ${timeCol}`;
    setReference(null);
  }, [groupCol, timeCol]);

  // A new censor column: guess what its values mean again.
  const pickCensor = (v) => {
    setCensorCol(v);
    setStatus(statusFromReading(v, reading, facts, guessCompareColumns(columns.filter((c) => c.name === v)).invert));
  };
  const readAs = censorCol && facts[censorCol]?.values
    ? statusCounts(statusValues(statusValuesWithBlank(facts[censorCol].values, 0)), (label) => statusMeaning(label, status),
        countCol ? facts[censorCol].totals?.[countCol] : null, !!countCol)
    : null;
  const stale = !!result && !loading && ran !== settings;
  const unread = censorCol && facts[censorCol]?.values
    ? statusValues(facts[censorCol].values).filter((v) => statusMeaning(v.label, status) === null) : [];

  // Start and stop rows are each a stretch of a unit's life: compared from their starts, they're right.
  const fit = repeated && !(repeated.kind === "time_varying" && entryCol) && HISTORY_FIT[repeated.kind];

  return (
    <Card as="section" ref={card} className="cg-card" aria-labelledby="cg-title">
      <div className="cg-head cluster justify-between gap-4">
        <h2 id="cg-title">
          Compare groups
          <button
            type="button"
            className="ref-link"
            aria-expanded={about}
            aria-label="How the comparison works"
            title="How the comparison works"
            onClick={() => setAbout(!about)}
          >
            ?
          </button>
        </h2>
        <div className="actions">
          {result && (
            <Button variant="secondary" size="sm" onClick={() => downloadCsv(comparisonRows(result), `${itemName(dataset)} by ${result.group_column}.csv`)}>
              Download CSV
            </Button>
          )}
          {onClose && <button className="ghost sm" onClick={onClose}>Close</button>}
        </div>
      </div>
      {about && (
        <p className="text-muted cg-about">
          Group the data by a column (supplier, site, design revision) to see whether one group lasts
          longer. Each group gets its Kaplan–Meier curve; the log-rank test says how likely a difference this
          big is by luck, and the share failed and the average life up to one age (RMST) say by how
          much. None of these needs a fitted model; a Weibull for each group is beside them. Failures found at
          inspections, between the age last seen working and the age found failed, get the curve and the tests
          made for that (Turnbull, Sun's log-rank).
        </p>
      )}
      {fit && (
        <Callout tone="warning" className="cg-warn">
          Each <b>{repeated.column}</b> has several rows here (its {fit.what}), but Compare treats every
          row as a separate unit, so its answer would mislead. To model this data,{" "}
          <Link to={`${fit.to}${repeated.kind !== "degradation" ? `?dataset=${encodeURIComponent(dataset.id)}` : ""}`}>
            {fit.label}
          </Link>.
        </Callout>
      )}

      <div className={"cg-panel" + (result ? " has-result" : "")}>
        <div className="cg-main">
          {error && <Callout tone="danger">{error}</Callout>}
          {stale && (
            <p className="text-muted mt-0 mb-2" role="status">The settings changed: press Compare again to update the answer below.</p>
          )}
          {result ? (
            <CompareGroupsResult
              result={result}
              dataset={dataset}
              reference={reference}
              onReference={(v) => { setReference(v); run(v); }}
              onUpTo={(v) => run(reference, v)}
              busy={loading}
            />
          ) : (
            !error && (
              loading ? <Loading inline as="p" label="Comparing…" />
                : <EmptyState className="cg-before" body="Choose how to group the data, then Compare." />
            )
          )}
        </div>

        <Card as="aside" size="inner" className="cg-aside" aria-label="Comparison settings">
          <Field size="compact" label={endCol ? "Last seen working" : "Time column"}>
            <Select value={timeCol} onChange={setTimeCol} options={colOptions} />
          </Field>
          <Field size="compact" label="Found failed by" optional
                 help={endCol ? "The inspection each failure was found at; blank: still running" : "For failures found at inspections"}>
            <Select value={endCol} onChange={setEndCol} options={optional("— the exact time is known —")} />
          </Field>
          <Field size="compact" label="Group by">
            <Select value={groupCol} onChange={setGroupCol} options={colOptions} />
          </Field>
          <Field size="compact" label="Failed or still running?">
            <Select value={censorCol} onChange={pickCensor} options={optional(endCol ? "— none: not found failed = running —" : causeCol ? "— none: blank mode = running —" : "— none: every row failed —")} />
          </Field>
          {censorCol && facts[censorCol]?.values ? (
            <StatusMeanings column={censorCol} values={facts[censorCol].values} mapping={status}
                            onChange={(m) => setStatus({ c_invert: !!m.c_invert, c_map: m.c_map || null })} />
          ) : censorCol ? (
            <Checkbox className="map-invert cg-invert" checked={!!status.c_invert}
                      onChange={(e) => setStatus({ c_invert: e.target.checked, c_map: null })}
                      label="1 = failed here (invert it)" />
          ) : null}
          {readAs && (
            <p className="text-muted sm cg-read-as">
              Read as: <b>{formatCount(readAs.failed)} {readAs.units ? "" : "rows "}failed</b>, <b>{formatCount(readAs.running)} {readAs.units ? "" : "rows "}still running</b>
            </p>
          )}
          {!censorCol && !causeCol && !endCol && (
            <p className="text-muted sm cg-read-as">Every row is counted as a failure.</p>
          )}
          <Field size="compact" label="Failure mode" optional>
            <Select value={causeCol} onChange={setCauseCol} options={optional("— none —")} />
          </Field>
          <Field size="compact" label="Observed from" optional help="The age each unit was first watched at, if not from new">
            <Select value={entryCol} onChange={setEntryCol} options={optional("— all from new —")} />
          </Field>
          <Field size="compact" label="Units per row" optional>
            <Select value={countCol} onChange={setCountCol} options={optional("— one —")} />
          </Field>
          {modeCol && (
            <p className="text-muted sm cg-read-as">
              {groupCol === modeCol
                ? "Group by something the units share (a site, a supplier), not by the failure mode. "
                : "Compare puts the units into groups and compares each mode across them. "}
              To see the failure modes side by side for the whole data,{" "}
              <Link to={`/models/new?dataset=${encodeURIComponent(dataset.id)}`}>fit by failure mode</Link>.
            </p>
          )}
          <div className="cg-pair">
            <Field size="compact" label="Unit">
              <TextInput placeholder="e.g. hours" value={unit} onChange={(e) => setUnit(e.target.value)} />
            </Field>
            <Field size="compact" label="Compare up to" title="The age to compare the groups at. Auto: as far as every group has data.">
              <QuantityInput min="0" placeholder="auto" chars={5} value={tau} onChange={setTau} />
            </Field>
          </div>
          <button className="cg-run" onClick={() => run(null)} disabled={loading || !timeCol || !groupCol || unread.length > 0}>
            {loading ? "Comparing…" : stale ? "Compare again" : "Compare"}
          </button>
          {unread.length > 0 && <Reason under>Say what each status value means first</Reason>}
        </Card>
      </div>
    </Card>
  );
}

const Rate = ({ rate }) => <td>{rate ? <>{rate.value}<span className="text-muted sm cell-range">({rate.range})</span></> : "—"}</td>;

// Each group's failure rate and a Weibull of its own rows, side by side, and a dataset for each so one can be fitted further
// (another distribution, a prior) and saved.
function WeibullByGroup({ result, dataset, colorOf, u }) {
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState(null);
  const [error, setError] = useState(null);
  const fits = result.groups.filter((g) => g.weibull);
  if (!fits.length) return null;
  const save = async () => {
    setBusy(true);
    setError(null);
    try { setMade(await datasetsByGroup(dataset.id, result.group_column)); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const scale = rateScale(result);
  const range = (ci) => (ci?.length === 2 ? <span className="text-muted sm cell-range">({formatRange(ci[0], ci[1])})</span> : null);
  return (
    <section className="stack gap-2" aria-label="Failure rate and Weibull for each group" data-testid="cg-weibull">
      <div className="ds-section-h cg-h">Failure rate and Weibull for each group</div>
      <ScrollCue className="demo-table-wrap">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>{result.group_column || "Group"}</th>
              {scale && <th>{scale.label}<span className="th-unit">({ciPct(result)} CI)</span></th>}
              <th>Shape β<span className="th-unit">({ciPct(result)} CI)</span></th>
              <th>Scale η{u && ` (${result.unit})`}<span className="th-unit">({ciPct(result)} CI)</span></th>
              <th>B10 life{u && ` (${result.unit})`}<span className="th-unit">({LEVEL_TEXT} lower, one-sided)</span></th>
            </tr>
          </thead>
          <tbody>
            {fits.map((g) => (
              <tr key={g.group}>
                <td className={String(g.group).length <= 16 ? "cg-name" : undefined}><Swatch color={colorOf[g.group]}>{g.group}</Swatch></td>
                {scale && <Rate rate={rateText(g.rate, scale)} />}
                {g.weibull.reason ? <td colSpan={3} className="text-muted sm">{g.weibull.reason}</td> : (
                  <>
                    <td>{formatNumber(g.weibull.beta)}{range(g.weibull.beta_ci)}</td>
                    <td>{formatNumber(g.weibull.alpha)}{range(g.weibull.alpha_ci)}</td>
                    <td>{formatNumber(g.weibull.b10)}{g.weibull.b10_lower != null && <span className="text-muted sm cell-range">(≥ {formatNumber(g.weibull.b10_lower)})</span>}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {error && <Callout tone="danger">{error}</Callout>}
      {made ? (
        <p className="text-muted sm m-0" role="status">
          Saved {formatCount(made.datasets.length)} datasets. Fit and save a model of one:{" "}
          {made.datasets.map((d, i) => (
            <span key={d.id}>{i > 0 && " · "}<Link to={`/models/new?dataset=${encodeURIComponent(d.id)}`}>{d.name}</Link></span>
          ))}
        </p>
      ) : (
        <p className="text-muted sm m-0">
          {scale && "The rate is the failures over the time the units were watched, exact bounds. "}
          Each Weibull is fitted to its group's rows alone. To save one as a model or try other distributions,{" "}
          <Button variant="link" size="sm" onClick={save} disabled={busy}>{busy ? "Saving…" : "make a dataset for each group"}</Button>.
        </p>
      )}
    </section>
  );
}

function CompareGroupsResult({ result, dataset, reference, onReference, onUpTo, busy }) {
  const u = result.unit ? ` ${unitInText(result.unit)}` : "";
  const colorOf = Object.fromEntries(result.groups.map((g, i) => [g.group, COLORS[i % COLORS.length]]));
  const diffs = Object.fromEntries(result.rmst_differences.map((d) => [d.group, d]));
  // The fraction failed by the age compared up to (Kaplan–Meier) and each group's difference from the reference.
  const failedDiffs = Object.fromEntries((result.failed_by_tau_differences || []).map((d) => [d.group, d]));
  const f0 = (result.failed_by_tau_differences || [])[0];
  const hasFailed = result.groups.some((g) => g.failed_by_tau != null);
  // Failures found at inspections: no exact ages, so no average life up to an age.
  const found = !!result.windows;
  const tauText = `${tauNumber(result)}${u}`;

  const half = halfFailedAt(result);
  const fits = weibullTraces(result, colorOf);

  const traces = [...fits, ...result.groups.map((g) => ({
    x: g.curve.x, y: g.curve.R, type: "scatter", mode: "lines", name: g.group,
    line: { color: colorOf[g.group], width: 2, shape: "hv" },
    hovertemplate: `${g.group}<br>t = %{x:,.4~g}${u}<br>R = %{y:.3f}<extra></extra>`,
  }))];
  // A phone has room for about four ticks: 1.5k, not 1,500.
  const narrow = typeof window !== "undefined" && !!window.matchMedia?.(NARROW).matches;
  const xMax = Math.max(0, ...result.groups.flatMap((g) => g.curve.x));
  const layout = {
    height: 380,
    showlegend: true,
    xaxis: {
      title: { text: `Time${result.unit ? ` (${result.unit})` : ""}` },
      rangemode: "tozero",
      ...(narrow && xMax >= 1000 ? { tickformat: "~s" } : {}),
    },
    yaxis: { title: { text: "Reliability, R(t)" }, range: [chartFloor(result.groups), chartFloor(result.groups) ? 1.005 : 1.02] },
    shapes: [referenceShape({ x: result.tau, line: { dash: "dot" } })],
    annotations: [{
      x: result.tau, y: 1, yref: "paper", text: "compared up to here", showarrow: false,
      xanchor: "right", yanchor: "top", font: { size: 12 },
    }],
  };

  return (
    <div className="cg-result">
      <ResultSummary
        tone={result.comparable === false ? "caveat" : "neutral"}
        stats={[
          // Two groups: how many of each had failed by the age compared up to, the figure a comparison is
          // asked for (an average life here is only up to that age, and reads as a life); more are in the table.
          ...(result.groups.length === 2 && hasFailed
            ? result.groups.map((g) => ({ label: `Failed by ${tauText}, ${g.group}`, value: failedPct(g.failed_by_tau),
              hint: g.failed_by_tau_upper != null ? `≤ ${failedPct(g.failed_by_tau_upper)}, ${LEVEL_TEXT} one-sided` : undefined }))
            : []),
          result.groups.length === 2 && f0 && f0.difference != null && {
            label: `Difference, ${f0.group} − ${f0.reference}`,
            value: pointsText(f0.difference),
            hint: f0.lower == null ? undefined : `${ciPct(result)} CI ${pointsRange(f0.lower, f0.upper)}`,
          },
          result.logrank?.p_value != null && { label: "Log-rank p-value", value: fmtP(result.logrank.p_value),
            hint: "One test over the whole time: rates that swap with age cancel out" },
        ]}
      >
        {result.comparable === false
          ? found ? "No failure was found in any group." : "No common age: no failure happens while every group still has units under observation."
          : null}
      </ResultSummary>

      {droppedText(result) && <Callout tone="warning" role={null}>{droppedText(result)}</Callout>}
      {fromNewText(result.read_as) && <Callout tone="warning" role={null}>{fromNewText(result.read_as)}</Callout>}
      {result.read_as && (
        <p className="text-muted sm cg-read-as">{readAsText(result.read_as)}</p>
      )}
      <div className="cluster gap-3">
        <span className="text-muted sm">Compared up to {tauText}</span>
        {half != null && (
          <Button variant="secondary" size="sm" disabled={busy} onClick={() => onUpTo(String(half))}>
            Compare at {formatWithUnit(half, unitInText(result.unit || ""))}, where half had failed
          </Button>
        )}
        {result.tau_source !== "auto" && (
          <Button variant="link" size="sm" disabled={busy} onClick={() => onUpTo("")}>As far as every group has data</Button>
        )}
      </div>
      <Plot data={traces} layout={layout} />
      {fits.length > 0 && (
        <p className="text-muted sm m-0">
          Steps: each group’s own data, no distribution assumed{found ? " (Turnbull)" : " (Kaplan–Meier)"}. Dashes: a Weibull fitted to that group alone.
        </p>
      )}
      {result.swaps?.length > 0 && (
        <div className="text-muted cg-window" data-testid="cg-swaps">
          <p className="m-0">Failure rates swap with age, which a log-rank test over the whole time can miss:</p>
          <ul className="cg-notes">
            {result.swaps.slice(0, 3).map((x) => <li key={`${x.a}|${x.b}`}>{swapText(x, unitInText(result.unit || ""))}</li>)}
            {result.swaps.length > 3 && <li>{formatCount(result.swaps.length - 3)} more under Tests of the difference</li>}
          </ul>
        </div>
      )}

      <div className="ds-section-h cg-h">Groups</div>
      <p className="text-muted cg-window" data-testid="cg-window">{windowText(result, tauText)}</p>
      <ScrollCue className="demo-table-wrap cg-wide">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>{result.group_column || "Group"}</th>
              <th>Units</th>
              <th>Failed</th>
              {hasFailed && <th>Failed by {tauText}<span className="th-unit">({LEVEL_TEXT} upper, one-sided)</span></th>}
              {hasFailed && <th>Failed by {tauText}, vs {result.reference}<span className="th-unit">({ciPct(result)} CI)</span></th>}
              <th>Median{u && ` (${result.unit})`}</th>
              {!found && <th>Average life within {tauText}<span className="th-unit">({ciPct(result)} CI)</span></th>}
              {!found && <th>
                {result.groups.length > 2 ? (
                  <span className="cg-ref cluster inline-flex flex-nowrap gap-1">
                    vs
                    <Select
                      className="cg-ref-sel"
                      title="Measure differences from"
                      value={reference}
                      onChange={onReference}
                      options={result.groups.map((g) => g.group)}
                    />
                  </span>
                ) : (
                  <>Average life vs {result.reference}</>
                )}
                <span className="th-unit">({ciPct(result)} CI)</span>
              </th>}
            </tr>
          </thead>
          <tbody>
            {result.groups.map((g) => {
              const d = diffs[g.group];
              return (
                <tr key={g.group}>
                  <td className={String(g.group).length <= 16 ? "cg-name" : undefined}><Swatch color={colorOf[g.group]}>{g.group}</Swatch></td>
                  <td>{formatCount(g.units)}</td>
                  <td>{formatCount(g.failures)}</td>
                  {hasFailed && (
                    <td>
                      {failedPct(g.failed_by_tau)}
                      {g.failed_by_tau_upper != null && <span className="text-muted sm cell-range">(≤ {failedPct(g.failed_by_tau_upper)})</span>}
                    </td>
                  )}
                  {hasFailed && (
                    <td>
                      {failedDiffs[g.group] ? (
                        <>
                          {pointsText(failedDiffs[g.group].difference)}
                          {failedDiffs[g.group].lower != null && <span className="text-muted sm cell-range">({pointsRange(failedDiffs[g.group].lower, failedDiffs[g.group].upper, "")})</span>}
                        </>
                      ) : (
                        <span className="text-muted sm">reference</span>
                      )}
                    </td>
                  )}
                  <td>{medianText(g)}</td>
                  {!found && <td>{formatNumber(g.rmst, { sig: 4 })}<span className="text-muted sm cell-range">({formatRange(g.rmst_lower, g.rmst_upper, (v) => formatNumber(v, { sig: 4 }))})</span></td>}
                  {!found && <td>
                    {d ? (
                      <>
                        {d.difference > 0 ? "+" : ""}{formatNumber(d.difference)}
                        <span className="text-muted sm cell-range">({formatRange(d.lower, d.upper)})</span>
                      </>
                    ) : (
                      <span className="text-muted sm">reference</span>
                    )}
                  </td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>

      {result.groups.length > 2 && result.differences_adjusted === false && (
        <p className="text-muted sm mb-0" data-testid="cg-unadjusted">{UNADJUSTED_NOTE}</p>
      )}
      {hasFailed && (
        <p className="text-muted sm" data-testid="cg-failed-method">
          Failed by {tauText}: {found ? "Turnbull's curve, which drops at the inspection a failure was found at" : "Kaplan–Meier"}, 1 − R({tauNumber(result)}), with its {LEVEL_TEXT} one-sided upper bound;
          the difference from {result.reference} in percentage points, {ciPct(result)} two-sided {rangeMethod(result)}
        </p>
      )}

      <WeibullByGroup result={result} dataset={dataset} colorOf={colorOf} u={u} />

      <ResultDetails summary="Tests of the difference">
        <div className="ds-section-h cg-h">Tests</div>
        <ScrollCue className="demo-table-wrap">
          <table className="table table-numbers">
            <thead>
              <tr><th>Test</th><th>χ²</th><th>dof</th><th>p-value</th></tr>
            </thead>
            <tbody>
              {result.tests.map((t) => (
                <tr key={t.id}>
                  <td>{t.label}{t.id === "log-rank" ? " ★" : ""}</td>
                  <td>{formatNumber(t.statistic)}</td>
                  <td>{t.dof}</td>
                  <td className={t.p_value < result.alpha ? "strategy-best" : ""}>{fmtP(t.p_value)}</td>
                </tr>
              ))}
              {result.trend && (
                <tr key="trend">
                  <td>Log-rank for trend (scores: {result.trend.scores})</td>
                  <td>{formatNumber(result.trend.statistic)}</td>
                  <td>{result.trend.dof}</td>
                  <td className={result.trend.p_value < result.alpha ? "strategy-best" : ""}>{fmtP(result.trend.p_value)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </ScrollCue>
        <p className="text-muted sm mt-1 mb-0">
          ★ the one to quote, unless you chose another before seeing the data: it counts every failure alike, and it's
          the p-value given with the answer. {found ? "The Wilcoxon counts" : "The others count"} early failures more. Significance level α = {result.alpha}.
        </p>

        {result.pairwise && (
          <>
            <div className="ds-section-h cg-h">Each pair (log-rank)</div>
            <ScrollCue className="demo-table-wrap">
              <table className="table table-numbers">
                <thead>
                  <tr><th>Pair</th><th>χ²</th><th>p-value</th><th>p-value, {result.pairwise.method}-adjusted</th>{!found && <th className="lbl">Rates swap</th>}</tr>
                </thead>
                <tbody>
                  {pairwiseRows(result, fmtP, formatNumber).map((r) => (
                    <tr key={r.key}><td>{r.pair}</td><td>{r.chi2}</td><td>{r.p}</td><td>{r.adjusted}</td>{!found && <td className="lbl">{r.swap}</td>}</tr>
                  ))}
                </tbody>
              </table>
            </ScrollCue>
            <p className="text-muted sm mt-1 mb-0">
              Each pair's log-rank test (1 dof); the adjusted p-values use {result.pairwise.method}'s method over the {result.pairwise.count} pairs.
              {found ? "" : " Rates swap: the age where the group that fails faster changes, each side of it beyond chance."}
            </p>
          </>
        )}

        {result.competing_risks && (
          <>
            <div className="ds-section-h cg-h">By failure mode (Gray's test)</div>
            {result.competing_risks.available ? (
              <>
                <ScrollCue className="demo-table-wrap">
                  <table className="table table-numbers">
                    <thead>
                      <tr><th>Failure mode</th><th>Failures</th><th>χ²</th><th>p-value</th><th className="lbl">Test at α</th></tr>
                    </thead>
                    <tbody>
                      {result.competing_risks.results.map((r) => (
                        <tr key={r.mode}>
                          <td>{r.mode}</td>
                          <td>{formatCount(r.failures)}</td>
                          <td>{r.error ? "—" : formatNumber(r.statistic)}</td>
                          <td className={r.significant ? "strategy-best" : ""}>{r.error ? "—" : fmtP(r.p_value)}</td>
                          <td className="lbl">{r.error ? "could not test" : r.significant ? `p < ${result.alpha}` : `p ≥ ${result.alpha}`}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ScrollCue>
                <p className="text-muted sm mt-1 mb-0">
                  Gray's test per failure mode, with the other modes competing.{result.competing_risks.note ? ` ${result.competing_risks.note}` : ""}
                </p>
              </>
            ) : (
              <p className="text-muted sm mt-1 mb-0">{result.competing_risks.reason}</p>
            )}
          </>
        )}

        {result.notes?.length > 0 && (
          <ul className="cg-notes text-muted sm">
            {result.notes.map((n) => <li key={n}>{n}</li>)}
          </ul>
        )}
      </ResultDetails>
    </div>
  );
}
