// "Outage history" tab of the RBD builder (issue #159): import a real outage
// log against the saved diagram, then show the system's observed history —
// merged through the diagram by RePyability's timelines on the server — with
// its KPIs, a timeline chart, every system outage and the block behind it,
// the blocks ranked by their share of the downtime, and life/repair models
// fitted from the same log, ready to put on the blocks.
import { useCallback, useEffect, useMemo, useState } from "react";
import Plot from "./Plot.jsx";
import { ACCENT, CATEGORY, DANGER, GRID, SURFACE } from "../plotTheme.js";
import Select from "./Select.jsx";
import RbdEmptyState from "./RbdEmptyState.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { diagramGap } from "../rbdReadiness.js";
import {
  deleteOutageLog,
  fitOutageModels,
  getOutageHistory,
  listOutageLogs,
  previewOutageLog,
  saveOutageLog,
  updateOutageLog,
} from "../api.js";
import "./OutageHistory.css";
import { unitInText } from "./unitText.js";
import Chip from "./ui/Chip.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import Loading from "./ui/Loading.jsx";
import { Checkbox, TextArea, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import { formatBound, formatNumber, formatPercentDecimals, roundSig } from "../format.js";
import Callout, { InlineError } from "./ui/Callout.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

import Card from "./ui/Card.jsx";
const FIELDS = [
  { key: "asset", label: "Asset", help: "The block (its label or id) each outage belongs to", req: true },
  { key: "start", label: "Down", help: "When the outage started (date-time or a number)", req: true },
  { key: "end", label: "Back up", help: "When it ended — a blank cell means still down" },
  { key: "duration", label: "Duration", help: "Instead of an end: how long it lasted" },
  { key: "reason", label: "Reason", help: "Optional reason or failure mode" },
  { key: "planned", label: "Planned", help: "Optional yes/no for planned maintenance outages" },
];

const UNIT_SECONDS = {
  second: 1, minute: 60, hour: 3600, day: 86400, week: 604800, month: 2629800, year: 31557600,
};
const UNIT_ALIASES = { s: "second", min: "minute", h: "hour", hr: "hour", d: "day", wk: "week", mo: "month", y: "year", yr: "year" };
function unitSeconds(unit) {
  let key = String(unit || "").trim().toLowerCase().replace(/\.$/, "");
  key = UNIT_ALIASES[key] || key.replace(/s$/, "");
  return UNIT_SECONDS[key] || null;
}

const FAIL = DANGER;
const PLANNED = CATEGORY.pink;

const pct = (v, d = 2) => (v == null ? "—" : formatPercentDecimals(v, { decimals: d }));
const when = (iso) => (iso ? iso.replace("T", " ") : "");

// ---------------------------------------------------------------------------
// Import: paste or pick a file, map the columns, check, save
// ---------------------------------------------------------------------------

function ImportPanel({ rbdId, unit, blocks: initialBlocks, onSaved, onCancel }) {
  const [csv, setCsv] = useState("");
  const [name, setName] = useState("");
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState(null);
  const [opts, setOpts] = useState({ unit: "", date_order: "auto", window_start: "", window_end: "" });
  const [assetMap, setAssetMap] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const run = useCallback(
    async (nextMapping, nextOpts, nextAssetMap) => {
      if (!csv.trim()) return;
      setBusy(true);
      setError(null);
      try {
        const body = {
          csv,
          mapping: nextMapping || undefined,
          unit: nextOpts.unit || undefined,
          date_order: nextOpts.date_order,
          window_start: nextOpts.window_start || undefined,
          window_end: nextOpts.window_end || undefined,
          asset_map: Object.keys(nextAssetMap).length ? nextAssetMap : undefined,
        };
        const p = await previewOutageLog(rbdId, body);
        setPreview(p);
        if (!nextMapping) setMapping(p.mapping || p.detected || {});
      } catch (err) {
        setPreview(null);
        setError(err.message);
      } finally {
        setBusy(false);
      }
    },
    [csv, rbdId]
  );

  const onFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCsv(await file.text());
    if (!name) setName(file.name.replace(/\.(csv|tsv|txt)$/i, ""));
    setPreview(null);
    setMapping(null);
  };

  const setField = (key, value) => {
    const next = { ...mapping, [key]: value };
    if (key === "end" && value) next.duration = "";
    if (key === "duration" && value) next.end = "";
    setMapping(next);
    run(next, opts, assetMap);
  };
  const setOpt = (key, value) => setOpts((o) => ({ ...o, [key]: value }));
  const mapAsset = (asset, nodeId) => {
    const next = { ...assetMap, [asset]: nodeId };
    setAssetMap(next);
    run(mapping, opts, next);
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const log = await saveOutageLog(rbdId, {
        csv,
        name,
        mapping,
        unit: opts.unit || undefined,
        date_order: opts.date_order,
        window_start: opts.window_start || undefined,
        window_end: opts.window_end || undefined,
        asset_map: Object.keys(assetMap).length ? assetMap : undefined,
      });
      onSaved(log);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const headers = preview?.headers || [];
  const blocks = preview?.blocks || initialBlocks || [];
  const columnOptions = [{ value: "", label: "— none —" }, ...headers.map((h) => ({ value: h, label: h }))];

  return (
    <Card className="outage-import">
      <div className="ds-section-h">Import an outage log</div>
      <p className="text-muted">
        One row per outage: the asset, when it went down and when it came back (blank = still down), with an
        optional reason and planned flag. Dates (ISO or day/month/year) are converted to the diagram's unit
        {unit ? ` (${unitInText(unit)})` : ""}; plain numbers are read as times in it.
      </p>
      <div className="cluster items-stretch gap-3">
        <Field label="Paste the outage log" labelHidden className="outage-paste-field">
          <TextArea
            className="outage-paste"
            rows={6}
            placeholder={"asset,down,back up,reason\nPump A,2024-03-14 08:00,2024-03-14 11:30,seal leak"}
            value={csv}
            onChange={(e) => { setCsv(e.target.value); setPreview(null); setMapping(null); }}
          />
        </Field>
        <div className="outage-import-side">
          <label className="secondary outage-file">
            Choose a CSV file…
            <input type="file" accept=".csv,.tsv,.txt,text/csv,text/plain" onChange={onFile} hidden />
          </label>
          <Field label="Log name" optional size="compact">
            <TextInput
              placeholder="Name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <button type="button" disabled={!csv.trim() || busy} onClick={() => run(null, opts, assetMap)}>
            {preview ? "Check again" : "Read columns"}
          </button>
          {onCancel && (
            <button type="button" className="link" onClick={onCancel}>Cancel</button>
          )}
        </div>
      </div>

      {error && <Callout tone="danger">{error}</Callout>}

      {preview && mapping && (
        <>
          <div className="mapper outage-mapper">
            <div className="map-group">
              <div className="map-group-title"><span>Columns</span></div>
              <div className="map-fields outage-map-fields">
                {FIELDS.map((f) => (
                  <label
                    key={f.key}
                    className={"map-field" + (mapping[f.key] ? " selected" : "")}
                    title={`${f.label}${f.req ? " (required)" : ""} — ${f.help}`}
                  >
                    <span className="map-badge">
                      {f.label}
                      {f.req && <i className="req">*</i>}
                    </span>
                    <Select
                      className="sel-embedded"
                      value={mapping[f.key] || ""}
                      onChange={(v) => setField(f.key, v)}
                      options={columnOptions}
                    />
                  </label>
                ))}
              </div>
            </div>
            <div className="outage-opts">
              <Field label="Window start" size="compact">
                <TextInput value={opts.window_start} placeholder="first outage"
                  onChange={(e) => setOpt("window_start", e.target.value)}
                  onBlur={() => run(mapping, opts, assetMap)} />
              </Field>
              <Field label="Window end" size="compact">
                <TextInput value={opts.window_end} placeholder="last record"
                  onChange={(e) => setOpt("window_end", e.target.value)}
                  onBlur={() => run(mapping, opts, assetMap)} />
              </Field>
              <Field label="Dates like 03/04" size="compact">
                <Select
                  value={opts.date_order}
                  onChange={(v) => { const o = { ...opts, date_order: v }; setOpts(o); run(mapping, o, assetMap); }}
                  options={[
                    { value: "auto", label: "Detect" },
                    { value: "dmy", label: "Day first" },
                    { value: "mdy", label: "Month first" },
                  ]}
                />
              </Field>
              <Field label="Numbers / durations in" size="compact">
                <TextInput value={opts.unit} placeholder={unit || "diagram unit"}
                  onChange={(e) => setOpt("unit", e.target.value)}
                  onBlur={() => run(mapping, opts, assetMap)} />
              </Field>
            </div>
          </div>

          {preview.ok ? (
            <div className="outage-check">
              <p>
                <b>{preview.n_outages}</b> outage{preview.n_outages === 1 ? "" : "s"} over a window of{" "}
                <b>{formatNumber(preview.window.end - preview.window.start, { sig: 4 })}</b> {preview.unit}
                {preview.origin ? ` from ${when(preview.origin)}` : ""}.
              </p>
              <div className="outage-assets">
                {preview.assets.map((a) => (
                  <div className={"outage-asset" + (a.node_id ? "" : " unmapped")} key={a.name}>
                    <span className="outage-asset-name" title={a.name}>{a.name}</span>
                    <span className="text-muted">{a.n_outages} outage{a.n_outages === 1 ? "" : "s"} →</span>
                    <Select
                      value={a.node_id || ""}
                      onChange={(v) => mapAsset(a.name, v)}
                      options={[{ value: "", label: "— not mapped —" }, ...blocks.map((b) => ({ value: b.id, label: b.label }))]}
                    />
                  </div>
                ))}
              </div>
              {preview.notes?.length > 0 && (
                <ul className="outage-notes text-muted sm">
                  {preview.notes.map((n, i) => <li key={i}>{n}</li>)}
                </ul>
              )}
              <div className="rbd-calc-actions">
                <button type="button" disabled={busy} onClick={save}>Save log and show history</button>
              </div>
            </div>
          ) : (
            <Callout tone="danger" className="outage-errors">
              {preview.errors?.length ? (
                <>
                  <b>{preview.errors.length} row{preview.errors.length === 1 ? "" : "s"} can't be read:</b>
                  <ul>{preview.errors.slice(0, 20).map((e, i) => <li key={i}>{e}</li>)}</ul>
                </>
              ) : (
                preview.error
              )}
            </Callout>
          )}
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------

function TimelineChart({ history, labels, name }) {
  const unit = history.unit || "";
  const sec = unitSeconds(unit);
  const origin = history.window_dates?.start ? new Date(history.window_dates.start + "Z") : null;
  // A dated log is drawn on a date axis; otherwise in the diagram's unit.
  const dated = !!(origin && sec);
  const w0 = history.window.start;
  const toX = (t) => (dated ? new Date(origin.getTime() + (t - w0) * sec * 1000).toISOString() : t);
  const span = (a, b) => (dated ? (b - a) * sec * 1000 : b - a);

  const order = useMemo(() => {
    const ids = [...new Set(history.bars.map((b) => b.node_id))];
    const rank = Object.fromEntries(history.components.map((c, i) => [c.node_id, i]));
    return ids.sort((a, b) => (rank[b] ?? 0) - (rank[a] ?? 0));
  }, [history]);

  // For the chart's table: the drawn lengths are milliseconds on a date axis (chartNumbers.js).
  const when = dated ? "" : ` (${unit || "diagram unit"})`;
  const columnsOf = (bars) => [
    { name: "Block", cells: bars.map((b) => labels[b.node_id] || b.node_id) },
    { name: `Start${when}`, cells: bars.map((b) => toX(b.start)) },
    { name: `End${when}`, cells: bars.map((b) => (b.ongoing ? "still down" : toX(b.end))) },
    { name: `Down${unit ? ` (${unitInText(unit)})` : ""}`, cells: bars.map((b) => roundSig(b.end - b.start, 6)) },
  ];

  const barTrace = (planned) => {
    const bars = history.bars.filter((b) => b.planned === planned);
    return {
      type: "bar",
      orientation: "h",
      name: planned ? "Planned outage" : "Unplanned outage",
      y: bars.map((b) => labels[b.node_id] || b.node_id),
      base: bars.map((b) => toX(b.start)),
      x: bars.map((b) => span(b.start, b.end)),
      meta: { columns: columnsOf(bars) },
      customdata: bars.map((b) => [formatNumber(b.end - b.start, { sig: 4 }), b.ongoing ? " (still down)" : ""]),
      hovertemplate: `%{y}: down %{customdata[0]} ${unit}%{customdata[1]}<extra></extra>`,
      // Planned ones are hatched as well as coloured, so the two differ in greyscale and in print.
      marker: planned
        ? { color: PLANNED, line: { color: PLANNED, width: 1 }, pattern: { shape: "/", size: 5, solidity: 0.4, bgcolor: SURFACE, fgcolor: PLANNED } }
        : { color: FAIL, line: { width: 0 } },
      xaxis: "x",
      yaxis: "y",
      width: 0.6,
    };
  };

  const data = [
    {
      type: "scatter",
      mode: "lines",
      name: "System",
      x: history.series.t.map(toX),
      y: history.series.up,
      line: { shape: "hv", color: ACCENT, width: 2 },
      meta: { columns: [{ name: `From${when}`, cells: history.series.t.map(toX) }, { name: "System", cells: history.series.up.map((v) => (v ? "up" : "down")) }] },
      hovertemplate: "%{y:.0f}<extra>System up (1) / down (0)</extra>",
      xaxis: "x",
      yaxis: "y2",
      showlegend: false,
    },
    barTrace(false),
    barTrace(true),
  ].filter((t) => t.type !== "bar" || t.y.length);

  const rows = Math.max(order.length, 1);
  const height = 150 + rows * 26;
  return (
    <div className="outage-chart">
      <Plot
        label="Outages by block over time, with the system up or down"
        download={`${name || "System"} — outages by block`}
        data={data}
        layout={{
          height,
          margin: { l: 20, r: 12, t: 28, b: 36 },
          barmode: "overlay",
          bargap: 0.3,
          showlegend: true,
          xaxis: {
            type: dated ? "date" : "linear",
            title: dated ? undefined : { text: `Time (${unit || "diagram unit"})` },
            range: [toX(w0), toX(history.window.end)],
            // A timeline: the time grid helps read when; the rows need none.
            showgrid: true,
            gridcolor: GRID,
          },
          yaxis: {
            domain: [0, rows > 0 ? 0.74 : 0],
            categoryorder: "array",
            categoryarray: order.map((id) => labels[id] || id),
            showgrid: false,
          },
          yaxis2: {
            domain: [0.8, 1],
            range: [-0.15, 1.15],
            tickvals: [0, 1],
            ticktext: ["Down", "Up"],
            showgrid: false,
            title: { text: "System" },
          },
        }}
      />
    </div>
  );
}

function OutageTable({ history }) {
  const [all, setAll] = useState(false);
  const unit = history.unit || "";
  const rows = all ? history.outages : history.outages.slice(0, 50);
  if (!history.outages.length) return <p className="text-muted">The system never went down in the window.</p>;
  return (
    <div className="rbd-avail-imp">
      <div className="ds-section-h">System outages</div>
      <ScrollCue className="rbd-avail-imp-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>#</th>
              <th>Down</th>
              <th>Duration ({unit || "unit"})</th>
              <th className="lbl">Kind</th>
              <th className="lbl">Caused by <ColumnTip about="Caused by">The block whose outage took the system down (RePyability's attribution)</ColumnTip></th>
              <th className="lbl">Also down <ColumnTip about="Also down">Other blocks already down when the system went down</ColumnTip></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((o) => (
              <tr key={o.n}>
                <td>{o.n}</td>
                <td>{o.start_at ? when(o.start_at) : formatNumber(o.start, { sig: 6 })}</td>
                <td>
                  {formatNumber(o.duration, { sig: 4 })}
                  {o.ongoing && <Chip tone="danger" style={{ marginLeft: 6 }}>Still down</Chip>}
                </td>
                <td className="lbl">{o.planned ? "Planned" : "Unplanned"}</td>
                <td className="lbl"><b>{o.cause_label}</b></td>
                <td className="lbl">{o.down_with_labels.join(", ") || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {history.outages.length > rows.length && (
        <button type="button" className="link" onClick={() => setAll(true)}>
          Show all {history.outages.length} outages
        </button>
      )}
    </div>
  );
}

function Ranking({ history }) {
  const unit = history.unit || "";
  const comps = history.components;
  return (
    <div className="rbd-avail-imp">
      <div className="ds-section-h">What drove the downtime</div>
      <div className="rbd-avail-nodes">
        {comps.filter((c) => c.system_downtime > 0).map((c) => (
          <div className="rbd-avail-bar" key={c.node_id}>
            <span className="rbd-avail-bar-label" title={c.label}>{c.label}</span>
            <span className="rbd-avail-bar-track">
              <span className="rbd-avail-bar-fill" style={{ width: `${Math.round((c.share || 0) * 100)}%` }} />
            </span>
            <span className="rbd-avail-bar-pct text-muted sm">{pct(c.share || 0, 1)}</span>
          </div>
        ))}
      </div>
      <ScrollCue className="rbd-avail-imp-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Block</th>
              <th>System outages <ColumnTip about="System outages">System outages this block caused</ColumnTip></th>
              <th>System downtime <ColumnTip about="System downtime">System downtime in the outages it caused</ColumnTip></th>
              <th>Share</th>
              <th>Own outages <ColumnTip about="Own outages">The block's own outages (failures + planned)</ColumnTip></th>
              <th>Own downtime</th>
              <th>Own availability</th>
            </tr>
          </thead>
          <tbody>
            {comps.map((c) => (
              <tr key={c.node_id}>
                <td>{c.label}</td>
                <td>{c.system_outages}</td>
                <td>{formatNumber(c.system_downtime, { sig: 4 })} {unit}</td>
                <td>{pct(c.share, 1)}</td>
                <td>{c.outages}{c.planned_outages ? ` (${c.planned_outages} planned)` : ""}</td>
                <td>{formatNumber(c.downtime, { sig: 4 })} {unit}</td>
                <td>{pct(c.availability, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </div>
  );
}

// A fitted model in a cell: its distribution, each parameter with its two-sided bounds, and the
// fit's warning (too few failures for a shape, so an exponential) where it has one.
function FittedModel({ info }) {
  if (!info?.model) return <span className="text-muted">{info?.error}</span>;
  const fmt = (n) => formatNumber(n, { sig: 4 });
  return (
    <>
      <div>{info.distribution || info.distribution_id}</div>
      {(info.params || []).map((p) => (
        <div key={p.name}>
          {p.name} {fmt(p.value)}
          {p.ci && (
            <span className="text-muted">
              {" "}({formatBound(p.value, { lower: p.ci[0], upper: p.ci[1] }, { level: info.ci_level, fmt })})
            </span>
          )}
        </div>
      ))}
      {info.warning && <InlineError as="div" warning role={null}>{info.warning}</InlineError>}
    </>
  );
}

function FitPanel({ rbdId, logId, readOnly, onApplyModels }) {
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState({});
  const [applied, setApplied] = useState(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    setApplied(null);
    try {
      const r = await fitOutageModels(rbdId, logId, { distribution: "weibull", repair_distribution: "lognormal" });
      setResult(r);
      setPicked(Object.fromEntries(r.components.filter((c) => c.life?.model).map((c) => [c.node_id, true])));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const apply = () => {
    const updates = {};
    for (const c of result.components) {
      if (!picked[c.node_id]) continue;
      const u = {};
      if (c.life?.model) u.model = c.life.model;
      if (c.repair?.model) u.repair = c.repair.model;
      if (Object.keys(u).length) updates[c.node_id] = u;
    }
    onApplyModels?.(updates);
    setApplied(Object.keys(updates).length);
  };

  return (
    <div className="rbd-avail-imp">
      <div className="ds-section-h">Life and repair models from this log</div>
      <p className="text-muted">
        Fits a Weibull to each block's times between failures (the last up period, and any cut short by a planned
        outage, right-censored) and a lognormal to its repair times; with fewer than 5 failures or repairs, an
        exponential.
      </p>
      {!result && (
        <div>
          <button type="button" className="secondary" disabled={busy} onClick={run}>
            {busy ? "Fitting…" : "Fit models from the log"}
          </button>
        </div>
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {result && (
        <>
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th />
                  <th className="lbl">Block</th>
                  <th className="lbl">Life model</th>
                  <th className="lbl">Repair model</th>
                </tr>
              </thead>
              <tbody>
                {result.components.map((c) => (
                  <tr key={c.node_id}>
                    <td>
                      <Checkbox
                        disabled={!c.life?.model && !c.repair?.model}
                        checked={!!picked[c.node_id]}
                        onChange={(e) => setPicked((p) => ({ ...p, [c.node_id]: e.target.checked }))}
                        aria-label={`Use the models for ${c.label}`}
                      />
                    </td>
                    <td className="lbl">{c.label}</td>
                    <td className="lbl">
                      <FittedModel info={c.life} />
                      <div className="text-muted">{c.life?.failures} failures, {c.life?.censored} censored</div>
                    </td>
                    <td className="lbl">
                      <FittedModel info={c.repair} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
          <p className="text-muted">{result.note}</p>
          {!readOnly && onApplyModels && (
            <div className="rbd-calc-actions">
              <button type="button" onClick={apply} disabled={!Object.values(picked).some(Boolean)}>
                Use on the ticked blocks
              </button>
              {applied != null && (
                <span className="rbd-saved-note text-muted sm">
                  Put on {applied} block{applied === 1 ? "" : "s"} in the builder — save the diagram to keep them.
                </span>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function HistoryView({ history, labels, name }) {
  const k = history.kpis;
  const unit = history.unit || "";
  const u = unit ? ` ${unitInText(unit)}` : "";
  return (
    <div className="rbd-avail stack gap-4">
      <div className="rbd-avail-hero">
        <div className="rbd-avail-big">{pct(k.availability, 3)}</div>
        <div className="text-muted sm">
          Observed availability over {formatNumber(k.window, { sig: 4 })}
          {u}
          {history.window_dates ? ` (${when(history.window_dates.start)} to ${when(history.window_dates.end)})` : ""}
        </div>
      </div>
      <div className="rbd-avail-metrics">
        <div className="alt-metric"><span className="k">System outages</span><span className="v">{k.outages}</span></div>
        <div className="alt-metric"><span className="k">Failures / planned</span><span className="v">{k.failures} / {k.planned_outages}</span></div>
        <div className="alt-metric"><span className="k">Total downtime</span><span className="v">{formatNumber(k.downtime, { sig: 4 })}{u}</span></div>
        <div className="alt-metric"><span className="k">Mean downtime</span><span className="v">{formatNumber(k.mean_downtime, { sig: 4 })}{k.mean_downtime != null ? u : ""}</span></div>
        <div className="alt-metric" title="Uptime per system failure"><span className="k">Observed MTBF</span><span className="v">{formatNumber(k.mtbf, { sig: 4 })}{k.mtbf != null ? u : ""}</span></div>
      </div>
      <TimelineChart history={history} labels={labels} name={name} />
      <OutageTable history={history} />
      <Ranking history={history} />
      {history.notes?.length > 0 && (
        <ul className="outage-notes text-muted sm">
          {history.notes.map((n, i) => <li key={i}>{n}</li>)}
        </ul>
      )}
    </div>
  );
}

// What the tab does, in one line (its empty states lead with it).
const OUTAGE_TITLE = "Outage history: the diagram's observed availability, from a log of real outages";

// ``onSave`` saves an unsaved diagram; ``onSaveCopy`` saves a copy of a
// sample (whose logs can't be kept on it).
export default function OutageHistory({ rbdId, graph, readOnly, onApplyModels, onBuild, onSave = null, onSaveCopy = null }) {
  const [logs, setLogs] = useState(null);
  const [sample, setSample] = useState(false); // a shared sample: no logs of its own
  const [activeId, setActiveId] = useState(null);
  const [history, setHistory] = useState(null);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState(null);

  const labels = useMemo(
    () => Object.fromEntries((graph?.nodes || []).map((n) => [n.id, n.data?.label || n.id])),
    [graph]
  );
  const blocks = useMemo(
    () => (graph?.nodes || [])
      .filter((n) => !["input", "output", "knode"].includes(n.type))
      .map((n) => ({ id: n.id, label: n.data?.label || n.id })),
    [graph]
  );

  const load = useCallback(async () => {
    if (!rbdId) return;
    setError(null);
    try {
      const r = await listOutageLogs(rbdId);
      setSample(false);
      setLogs(r.logs);
      setActiveId((cur) => (cur && r.logs.some((l) => l.id === cur) ? cur : r.logs[0]?.id || null));
    } catch (err) {
      if (err.code === "sample") setSample(true);
      else setError(err.message);
      setLogs([]);
    }
  }, [rbdId]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!rbdId || !activeId) { setHistory(null); return; }
    let live = true;
    setHistory(null);
    getOutageHistory(rbdId, activeId)
      .then((h) => live && setHistory(h))
      .catch((err) => live && setError(err.message));
    return () => { live = false; };
  }, [rbdId, activeId]);

  // Nothing to match outages to, or merge them through, yet (#271). A log
  // already kept with the diagram is still shown.
  const gap = diagramGap(graph);
  if (gap && !logs?.length) {
    return <RbdEmptyState gap={gap} goal="import an outage history" onBuild={onBuild} />;
  }
  if (!rbdId) {
    return (
      <EmptyState status className="rbd-gap" title={OUTAGE_TITLE} body="A log is kept with a saved diagram: save this one first."
          actions={onSave ? [{ id: "save", label: "Save…", onSelect: onSave }] : []} />
    );
  }
  // A shared sample keeps no logs: a neutral next step, not an error.
  if (sample) {
    return (
      <EmptyState status className="rbd-gap" title={OUTAGE_TITLE} body="This is a shared sample: logs go on your own diagrams, so save a copy of it to import one."
          actions={onSaveCopy ? [{ id: "save-copy", label: "Save a copy", onSelect: onSaveCopy }] : []} />
    );
  }
  if (error && !logs?.length) return <Callout tone="danger">{error}</Callout>;
  if (logs == null) return <Loading />;

  const active = logs.find((l) => l.id === activeId);
  const onSaved = (log) => {
    setImporting(false);
    setLogs((ls) => [log, ...(ls || [])]);
    setActiveId(log.id);
    if (log.history) setHistory(log.history);
  };
  const remove = async () => {
    if (!active) return;
    await deleteOutageLog(rbdId, active.id);
    setActiveId(null);
    load();
  };
  const moveWindow = async (key, value) => {
    if (!active || !value) return;
    try {
      await updateOutageLog(rbdId, active.id, { [key]: value });
      setHistory(await getOutageHistory(rbdId, active.id));
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="outage-history">
      <p className="text-muted">
        The diagram's <b>observed</b> availability: real outages of its blocks, put together as the
        diagram is (series, parallel, k-of-n), with every system outage traced to the block that took it down. It works for any diagram, repairable or not, and uses the diagram as last saved.
      </p>
      {!readOnly && (logs.length === 0 || importing) && (
        <ImportPanel
          rbdId={rbdId}
          unit={graph?.unit}
          blocks={blocks}
          onSaved={onSaved}
          onCancel={logs.length ? () => setImporting(false) : null}
        />
      )}
      {readOnly && logs.length === 0 && <EmptyState inline>No outage logs on this diagram.</EmptyState>}

      {logs.length > 0 && !importing && (
        <div className="outage-bar">
          <Select
            value={activeId || ""}
            onChange={setActiveId}
            options={logs.map((l) => ({ value: l.id, label: `${l.name}${l.n_outages != null ? ` (${l.n_outages})` : ""}` }))}
          />
          {!readOnly && (
            <>
              <button type="button" className="secondary" onClick={() => setImporting(true)}>Import another log</button>
              <button type="button" className="secondary danger" onClick={remove}>Delete log</button>
            </>
          )}
        </div>
      )}
      {error && logs.length > 0 && <Callout tone="danger">{error}</Callout>}

      {active && !importing && history && (
        <>
          {!readOnly && (
            <div className="outage-window">
              <span className="text-muted">Observation window:</span>
              <TextInput
                size="compact" className="outage-input"
                key={`s-${active.id}`}
                defaultValue={history.window_dates ? when(history.window_dates.start) : history.window.start}
                onBlur={(e) => e.target.value !== String(e.target.defaultValue) && moveWindow("window_start", e.target.value)}
                aria-label="Window start"
              />
              <span className="text-muted">to</span>
              <TextInput
                size="compact" className="outage-input"
                key={`e-${active.id}`}
                defaultValue={history.window_dates ? when(history.window_dates.end) : history.window.end}
                onBlur={(e) => e.target.value !== String(e.target.defaultValue) && moveWindow("window_end", e.target.value)}
                aria-label="Window end"
              />
            </div>
          )}
          <HistoryView history={history} labels={labels} name={logs?.find((l) => l.id === activeId)?.name} />
          <FitPanel rbdId={rbdId} logId={active.id} readOnly={readOnly} onApplyModels={onApplyModels} />
        </>
      )}
      {active && !importing && !history && !error && <p className="text-muted">Merging the outages…</p>}
    </div>
  );
}
