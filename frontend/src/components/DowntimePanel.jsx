import { useCallback, useEffect, useRef, useState } from "react";
import { getDowntime } from "../api.js";
import { downtimeStats, hoursText } from "../assetStops.js";
import { formatCount } from "../format.js";
import { StopDialog, StopList } from "./AssetStops.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Button from "./ui/Button.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";

// An asset's downtime between two days (the Explorer's History tab, Downtime): the hours it was stopped, planned
// and not, each stop, and the same hours for what's inside it. The last year unless the days are changed.
export default function DowntimePanel({ row, today, version, viewOnly, onSelect }) {
  const [asked, setAsked] = useState({ start: "", end: "" });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(null);
  const seq = useRef(0);
  const load = useCallback(() => {
    const n = ++seq.current;
    setError(null);
    getDowntime(row.key, asked).then((d) => n === seq.current && setData(d), (e) => n === seq.current && setError(e.message));
  }, [row.key, asked]);
  useEffect(() => { setData(null); }, [row.key]);
  useEffect(() => { load(); }, [load, version]);
  if (error && !data) return <LoadFailed error={error} what="Couldn't load the downtime." onRetry={load} />;
  if (!data) return <Loading />;
  const editable = !viewOnly;
  const starts = { position_id: row.key, planned: false, above: [data.position] };
  const set = (k) => (e) => setAsked({ start: data.from, end: data.to, [k]: e.target.value });
  const more = data.stops_total - data.stops.length;
  return (
    <>
      <div className="cluster justify-between">
        <div className="fr-controls cluster gap-1-5">
          <label className="fr-date"><span>From</span><DateInput value={data.from} max={data.to} onChange={set("start")} /></label>
          <label className="fr-date"><span>To</span><DateInput value={data.to} min={data.from} max={today} onChange={set("end")} /></label>
        </div>
        {editable && <Button variant="secondary" size="sm" onClick={() => setForm({ stop: null })}>Add a stop</Button>}
      </div>
      {error && <LoadFailed error={error} what="Couldn't load the downtime." onRetry={load} />}
      <ResultSummary className="rs-three" stats={downtimeStats(data)}>
        {data.out_of_service_hours > 0 && `Out of service for ${hoursText(data.out_of_service_hours)} of it: a stop then isn't downtime.`}
      </ResultSummary>
      <StopList of={{}} stops={data.stops} usual={row.key} editable={editable} onEdit={(stop) => setForm({ stop })} onChanged={load}
                empty={`No stops recorded on ${data.position.name} between these days.`} />
      {more > 0 && <p className="text-muted sm m-0">And {formatCount(more)} earlier.</p>}
      {data.inside.length > 0 && (
        <div className="maint-scroll">
          <table className="table">
            <thead><tr><th>Stopped inside it</th><th className="num">Not planned</th><th className="num">Planned</th><th className="num">Total</th></tr></thead>
            <tbody>
              {data.inside.map((p) => (
                <tr key={p.id}>
                  <td>{onSelect ? <Button variant="link" onClick={() => onSelect(p.id)}>{p.name}</Button> : p.name}</td>
                  <td className="num">{hoursText(p.unplanned_hours)}</td><td className="num">{hoursText(p.planned_hours)}</td>
                  <td className="num">{hoursText(p.total_hours)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data.inside.length > 0 && <p className="text-muted sm m-0">A stop inside it isn&apos;t added to its own hours: record it on {data.position.name} too if that stopped.</p>}
      {form && <StopDialog of={{}} stop={form.stop} starts={starts} onClose={() => setForm(null)} onDone={() => { setForm(null); load(); }} />}
    </>
  );
}
