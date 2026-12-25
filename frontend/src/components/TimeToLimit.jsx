import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Plot from "./Plot.jsx";
import Modal from "./Modal.jsx";
import {
  createTrackedItem, getBandDegradationSeries, getTimeToLimit, listTrackedFleets, pasteDataset,
} from "../api.js";
import { ACCENT, DANGER, REFERENCE } from "../plotTheme.js";
import { PROCESSES, dateText, datasetName, daysText, measurementsOf, percent, usefulHorizons } from "../timeToLimit.js";
import "./TimeToLimit.css";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Fold from "./ui/Fold.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Loading from "./ui/Loading.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";

const GUIDE = "/guides/signal-channels#time-to-the-limit";

// "Time to the limit" for one watched band (Signals tab): the band's own history is fitted with a
// degradation process and the panel says when it is expected to reach the alarm limit, with the
// uncertainty, or says plainly why it can't yet. Two ways on: use the trend in a degradation model
// (a copy goes to Data), or watch it in Risk (a copy goes to a tracked fleet).
export default function TimeToLimit({ bands, channelName, selectedId }) {
  const navigate = useNavigate();
  const live = bands.filter((b) => !b.retired);
  const [pointId, setPointId] = useState(selectedId && live.some((b) => b.point_id === selectedId) ? selectedId : live[0]?.point_id);
  const [process, setProcess] = useState("wiener");
  const [since, setSince] = useState("");
  const [limit, setLimit] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const [watching, setWatching] = useState(false); // the "Watch in Risk" dialog
  const [fleets, setFleets] = useState(null); // null: still being looked up
  const lookup = useRef(0); // the latest lookup: an earlier one's answer is dropped

  useEffect(() => {
    if (selectedId && live.some((b) => b.point_id === selectedId)) setPointId(selectedId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const band = live.find((b) => b.point_id === pointId) || live[0];
  const latest = band?.latest?.t;
  useEffect(() => {
    if (!band) return undefined;
    let stale = false;
    setError(null);
    getTimeToLimit(band.point_id, { process, since: since || undefined, limit: limit === "" ? undefined : limit })
      .then((r) => { if (!stale) setResult(r); })
      .catch((e) => { if (!stale) { setResult(null); setError(e.message); } });
    return () => { stale = true; };
  }, [band?.point_id, process, since, limit, latest]);

  const traces = useMemo(() => {
    if (!band || !result) return [];
    const out = [{ type: "scatter", mode: "lines+markers", x: band.series.map((p) => p.t), y: band.series.map((p) => p.value),
      line: { color: REFERENCE, width: 1.5 }, marker: { size: 4, color: REFERENCE }, name: "Readings",
      hovertemplate: `%{x|%d %b %Y}<br>%{y:.3g} ${band.unit}<extra></extra>` }];
    const tr = result.trend;
    if (tr) {
      out.push({ type: "scatter", mode: "lines", x: tr.fitted.map((p) => p.t), y: tr.fitted.map((p) => p.value),
        line: { color: ACCENT, width: 2 }, name: "Fitted trend", hoverinfo: "skip" });
      out.push({ type: "scatter", mode: "lines", x: tr.projection.map((p) => p.t), y: tr.projection.map((p) => p.value),
        line: { color: ACCENT, width: 2, dash: "dash" }, name: "Expected path", hoverinfo: "skip" });
    }
    const ttl = result.time_to_limit;
    const wide = ttl?.range_allowing_for_the_fit;
    if (ttl && result.status === "ok" && result.limit) {
      const ends = [[wide?.early_at, "Earliest"], [ttl.median_at, "Most likely"], [wide?.late_at, "Latest"]].filter(([t]) => t);
      out.push({ type: "scatter", mode: "markers", x: ends.map(([t]) => t), y: ends.map(() => result.limit.value),
        marker: { size: 9, color: ACCENT, symbol: "diamond" }, text: ends.map(([, l]) => l), name: "When it reaches the limit",
        hovertemplate: "%{text}: %{x|%d %b %Y}<extra></extra>" });
    }
    return out;
  }, [band, result]);

  if (!band) return null;
  const shapes = result?.limit ? [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: result.limit.value, y1: result.limit.value,
    line: { color: DANGER, width: 1.5, dash: "dot" } }] : [];
  const ok = result?.status === "ok";
  const ttl = result?.time_to_limit;
  const rows = usefulHorizons(ttl?.chance_by);
  const wide = ttl?.range_allowing_for_the_fit;

  const useInModel = async () => {
    setBusy(true);
    setNote(null);
    try {
      const s = await getBandDegradationSeries(band.point_id, { since: since || undefined });
      if (!s.n_readings) throw new Error("This band has no readings yet.");
      const made = await pasteDataset(datasetName(band.name, channelName), s.csv, false);
      navigate(`/models/degradation/new?dataset=${made.id}`);
    } catch (e) {
      setNote({ error: true, text: e.message });
    } finally {
      setBusy(false);
    }
  };

  const closeWatch = () => {
    lookup.current += 1;
    setWatching(false);
  };
  // The dialog opens at once and the fleets follow. Closing it first drops their answer.
  const openWatch = async () => {
    lookup.current += 1;
    const mine = lookup.current;
    setNote(null);
    setFleets(null);
    setWatching(true);
    try {
      const d = await listTrackedFleets();
      if (mine === lookup.current) setFleets((d.fleets || []).filter((f) => !f.is_sample && !f.shared_by));
    } catch (e) {
      if (mine !== lookup.current) return;
      setWatching(false);
      setNote({ error: true, text: e.message });
    }
  };
  const watch = async (fleet) => {
    setBusy(true);
    try {
      const s = await getBandDegradationSeries(band.point_id, { since: since || undefined });
      if (!s.n_readings) throw new Error("This band has no readings yet.");
      const item = await createTrackedItem(fleet.model_id, {
        name: `${channelName} - ${band.name}`, fleetId: fleet.id, measurements: measurementsOf(s.rows),
        meta: { source: "signal band", unit: s.level_unit },
      });
      closeWatch();
      setNote({ text: `Added "${item.name}" to ${fleet.name}. It is a copy of the readings as of today.`, to: `/risk/${fleet.id}` });
    } catch (e) {
      setNote({ error: true, text: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card as="section" className="sg-card ttl" aria-label="Time to the limit">
      <CardHeader level={3} title="Time to the limit" actions={<>
        <Link className="sg-help" to={GUIDE}>How this works</Link>
      </>} />
      <div className="sg-bar cluster items-end gap-3">
        <Field label="Band" size="compact">
          <Select value={band.point_id} onChange={(e) => setPointId(e.target.value)}>
            {live.map((b) => <option key={b.point_id} value={b.point_id}>{b.name}</option>)}
          </Select>
        </Field>
        <Field label="Model" size="compact">
          <Select value={process} onChange={(e) => setProcess(e.target.value)} title={PROCESSES.find((p) => p.id === process).hint}>
            {PROCESSES.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
        <Field label={`Limit (${band.unit})`} size="compact">
          <TextInput type="number" step="any" value={limit} onChange={(e) => setLimit(e.target.value)}
                     placeholder={band.alarm_above ?? band.alarm_below ?? "needed"} />
        </Field>
        <Field label="Readings from" size="compact">
          <DateInput value={since} onChange={(e) => setSince(e.target.value)} />
        </Field>
      </div>

      {error && <InlineError className="sg-note">{error}</InlineError>}
      {!result && !error && <Loading inline as="p" className="sg-note" label="Calculating…" />}
      {result && (
        <>
          <p className={ok ? "ttl-answer" : "ttl-answer ttl-plain"} role="status" data-status={result.status}>{result.message}</p>
          {result.status === "too_few" && (
            <progress className="ttl-progress" max={result.minimum_readings} value={Math.min(result.n_readings, result.minimum_readings)}
                      aria-label={`${result.n_readings} of ${result.minimum_readings} readings`} />
          )}
          {(result.warnings || []).map((w) => <InlineError key={w} warning className="sg-note">{w}</InlineError>)}
          {result.trend && (
            <Plot data={traces}
                  layout={{ height: 270, showlegend: true, legend: { orientation: "h", y: -0.32 }, hovermode: "closest",
                            margin: { t: 8, b: 60 }, shapes, xaxis: { type: "date" },
                            yaxis: { title: { text: `${band.name} (${band.unit || "units"})` } } }}
                  download={`${channelName} ${band.name} time to limit`} />
          )}
          {ok && (
            <>
              <p className="sg-meta text-muted sm">
                Average drift {result.trend.drift_per_day > 0 ? "up" : "down"} {Math.abs(result.trend.drift_per_day)} {band.unit} a day
                {result.trend.wobble_per_sqrt_day ? `, wobble ${result.trend.wobble_per_sqrt_day} ${band.unit} per square-root day` : ""}
                , from {result.n_readings} readings over {Math.round(result.span_days)} days.
              </p>
              <div className="maint-scroll">
                <table className="table table-numbers">
                  <thead>
                    <tr><th>Chance of reaching the limit within</th><th>Chance</th><th>Allowing for the fit</th></tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.days}>
                        <td>{daysText(r.days)}</td><td>{percent(r.chance)}</td>
                        <td>{r.low === undefined ? "–" : `${percent(r.low)} to ${percent(r.high)}`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="sg-hint text-muted xs">
                Spread of the process alone (rate known exactly): {daysText(ttl.range.early_days)} to {daysText(ttl.range.late_days)}
                {wide.early_at && wide.late_at ? `. Allowing for the fit: ${dateText(wide.early_at)} to ${dateText(wide.late_at)}.` : "."}
              </p>
            </>
          )}
          <Fold className="ttl-assume" title="What this assumes">
            <p className="text-muted sm">{result.assumption}</p>
            <p className="text-muted sm">This is the time to the limit you chose, not to failure. If the part was renewed or the load changed, start the
              readings after that with "Readings from".</p>
          </Fold>
        </>
      )}

      <div className="sg-actions ttl-actions">
        <button type="button" className="secondary" onClick={useInModel} disabled={busy}>Use in a degradation model</button>
        <button type="button" className="secondary" onClick={openWatch} disabled={busy}>Watch in Risk</button>
      </div>
      {note && (
        <p className={note.error ? "sg-note field-error" : "sg-note text-muted sm"} role="status">
          {note.text} {note.to && <Link to={note.to}>Open it</Link>}
        </p>
      )}
      {watching && (
        <Modal title="Watch in Risk" className="modal-sm" onClose={closeWatch} locked={busy}
               footer={<button className="secondary" onClick={closeWatch}>Cancel</button>}>
          {fleets === null ? <Loading inline as="p" label="Looking for your tracked fleets…" /> : fleets.length === 0 ? (
            <p>There is no tracked fleet to add it to yet. A tracked fleet runs against a degradation model: use this band's
              trend in a degradation model first, then start a fleet in <Link to="/risk">Condition monitoring</Link>.</p>
          ) : (
            <>
              <p>Add this band's readings as an item in a tracked fleet. It is a copy as of today; it does not update by itself.</p>
              <ul className="ttl-fleets">
                {fleets.map((f) => (
                  <li key={f.id}><button type="button" className="secondary" disabled={busy} onClick={() => watch(f)}>{f.name}</button>
                    <span className="sg-meta text-muted sm"> {f.model_name}</span></li>
                ))}
              </ul>
            </>
          )}
        </Modal>
      )}
    </Card>
  );
}
