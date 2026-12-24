import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { downloadPerformance, getMaintenanceOverview, getPerformance, listMaintenanceLocations } from "../api.js";
import LoadFailed from "../components/LoadFailed.jsx";
import { fmtDate, flatten, today as workspaceDay } from "../components/MaintenanceParts.jsx";
import { AssetTable, FigureCard, PartsUsed, Reasons } from "../components/PerformanceFigures.jsx";
import PerformanceList from "../components/PerformanceList.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import Select from "../components/Select.jsx";
import Breadcrumbs from "../components/ui/Breadcrumbs.jsx";
import Button from "../components/ui/Button.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import { DateInput } from "../components/ui/DateTimeInput.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import Toast from "../components/ui/Toast.jsx";
import { locationOptions } from "../maintenanceLocations.js";
import { PERFORMANCE_PATH } from "../maintenanceOrders.js";
import {
  PERIODS, asked as askedFor, bare, listTitle, placeOptions, query, tiles, withList, withPeriod, withPlace,
} from "../maintenancePerformance.js";
import { PERFORMANCE_LABEL } from "../navigation.js";
import "./MaintenancePerformance.css";

const HELP = { guide: "maintenance-performance" };
const PURPOSE = "How maintenance went over a period: for everything, or one asset or place. Every number opens the jobs behind it.";
// The order the figures are read in: what's late, then the work, then what it cost.
const CARDS = ["visits", "overdue", "work", "repair", "downtime", "cost", "put_off", "parts"];

// Maintenance › Performance: done on time, overdue, planned work, repair time, downtime, cost, put off and skipped,
// and parts used, over a period. The period, the place and the list open are all in the address.
export default function MaintenancePerformance() {
  const [params, setParams] = useSearchParams();
  const today = workspaceDay();
  const asked = askedFor(params, today);
  const wanted = JSON.stringify(query(asked));
  const [read, setRead] = useState(null); // { wanted, data }
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState("");
  const seq = useRef(0);
  const load = useCallback(() => {
    const n = ++seq.current;
    setError(null);
    getPerformance(JSON.parse(wanted)).then((data) => n === seq.current && setRead({ wanted, data }), (e) => n === seq.current && setError(e.message));
  }, [wanted]);
  useEffect(() => { load(); }, [load]);

  // The places and assets to choose from, once the figures are in: they take longer, and most reads want everything.
  const [choices, setChoices] = useState(null);
  const ready = !!read;
  useEffect(() => {
    if (!ready) return;
    Promise.all([listMaintenanceLocations(), getMaintenanceOverview()])
      .then(([l, o]) => setChoices({ locations: locationOptions(l.locations), positions: flatten(o.tree) }), () => setChoices({ locations: [], positions: [] }));
  }, [ready]);
  const data = read?.data;
  const fresh = read?.wanted === wanted;
  const atKind = asked.at?.kind;
  const atId = asked.at?.id;
  const atName = fresh ? data.scope.name : "";
  const options = useMemo(() => placeOptions(choices?.locations, choices?.positions, atId && { kind: atKind, id: atId, name: atName }),
    [choices, atKind, atId, atName]);

  const here = (q) => `${PERFORMANCE_PATH}${q.toString() ? `?${q}` : ""}`;
  const listTo = (figure, which) => here(withList(params, figure, which));
  const placeTo = (at) => here(withPlace(params, at));
  const span = data && `${fmtDate(data.start)} to ${fmtDate(data.end)}`;

  if (asked.list && data) {
    const { list } = asked;
    const bits = [span, data.scope.kind !== "all" && data.scope.name, data.months.find((m) => m.key === list.month)?.label,
      data.assets.find((x) => x.id === list.asset_id)?.name, wordsOf(data, list)];
    const back = here(bare(params));
    return (
      <div className="app">
        <SectionHeader section="maintenance" title={listTitle(list, data)}
                       purpose={[...new Set(bits.filter(Boolean))].join(" · ")}
                       actions={<Link className="btn secondary sm" to={back}>Back to {PERFORMANCE_LABEL}</Link>} />
        <PerformanceList query={query(asked)} list={list} figures={data.figures} />
        <p className="text-muted sm">{data.figures[list.figure].how} {data.figures[list.figure].more}</p>
      </div>
    );
  }

  const save = async () => {
    setSaving(true);
    setFailed("");
    try {
      await downloadPerformance(query(asked));
    } catch (e) {
      setFailed(e.message);
    } finally {
      setSaving(false);
    }
  };
  const setDay = (k) => (e) => setParams(withPeriod(params, "custom", { start: asked.start || data?.start, end: asked.end || data?.end, [k]: e.target.value }));
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={PERFORMANCE_LABEL} help={HELP} purpose={PURPOSE}
                     actions={<Button variant="secondary" onClick={save} disabled={saving || !data} aria-busy={saving || undefined}>{saving ? "Exporting…" : "Export to Excel"}</Button>} />
      {failed && <Toast message={failed} tone="danger" onClose={() => setFailed("")} />}
      <div className="perf-asked">
        <SegmentedControl label="Period" value={asked.period} options={PERIODS}
                          onChange={(p) => setParams(withPeriod(params, p, { start: asked.start, end: asked.end }))} />
        {asked.period === "custom" && (
          <div className="cluster gap-2">
            <label className="perf-day"><span className="text-muted">From</span><DateInput value={asked.start || data?.start || ""} max={asked.end || today} onChange={setDay("start")} /></label>
            <label className="perf-day"><span className="text-muted">To</span><DateInput value={asked.end || data?.end || ""} min={asked.start || undefined} max={today} onChange={setDay("end")} /></label>
          </div>
        )}
        <Select className="perf-place" ariaLabel="Asset or place" searchable options={options} value={asked.at ? `${asked.at.kind}:${asked.at.id}` : ""}
                onChange={(v) => { const [kind, id] = v.split(/:(.*)/s); setParams(withPlace(params, id ? { kind, id } : null)); }} />
      </div>
      {error && <LoadFailed error={error} what="Couldn't work out the figures." onRetry={load} />}
      {!data && !error && <Loading card label="Working out the figures…" />}
      {data && !error && (
        <div className={"stack gap-5" + (fresh ? "" : " perf-stale")} aria-busy={!fresh || undefined}>
          <div className="stack gap-2">
            {data.scope.kind !== "all" && (
              <Breadcrumbs items={[{ label: "Everything", to: placeTo(null) }, ...data.scope.above.map((x) => ({ label: x.name, to: placeTo(x) }))]} />
            )}
            <p className="text-muted m-0" role="status">{data.scope.name}, {span}{fresh ? "" : ". Working it out again…"}</p>
            {data.notes.map((n) => <p key={n} className="text-muted sm m-0">{n}</p>)}
          </div>
          {data.empty ? (
            <EmptyState level={2} title="Nothing in this period" guide={HELP.guide}
                        body={data.scope.kind === "all" ? "Work orders, stops and costs show here once there are some: raise a work order, or bring in past ones."
                          : `Nothing was due, done or stopped at ${data.scope.name}.`} />
          ) : (
            <>
              <ResultSummary stats={tiles(data)} />
              {data.assets.length > 1 && (
                <Card as="section" aria-labelledby="perf-assets" data-testid="perf-assets">
                  <CardHeader id="perf-assets" title="By asset" subtitle="The same figures for each. A name opens it on its own." />
                  <AssetTable assets={data.assets} total={data.assets_total} within={data.scope} listTo={listTo} placeTo={placeTo} />
                </Card>
              )}
              {CARDS.map((k) => {
                const x = data.figures[k];
                return (
                  <FigureCard key={k} x={x} months={data.months} listTo={listTo}>
                    {k === "put_off" ? <Reasons x={x} listTo={listTo} /> : k === "parts" ? <PartsUsed x={x} listTo={listTo} /> : null}
                  </FigureCard>
                );
              })}
            </>
          )}
        </div>
      )}
    </div>
  );
}

// The reason or the part a list is of, in words.
function wordsOf(data, list) {
  if (!list.key) return "";
  if (list.figure === "put_off") return data.figures.put_off.reasons.find((r) => r.key === list.key)?.reason || list.key;
  if (list.figure === "parts") return data.figures.parts.listed.find((p) => p.key === list.key)?.name || "";
  return list.key;
}
