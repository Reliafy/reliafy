import { useEffect, useState } from "react";
import { packageLayered } from "../api.js";
import { workspaceCurrency } from "../money.js";
import { layerTiles, ratioRows } from "../taskValue.js";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import Loading from "./ui/Loading.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Section from "./ui/Section.jsx";

// Layered visits in a package's pane (task_value.py layered; RePyability's optimal_layered_visits): a
// cheap task at every visit and a deep one every k-th, the long-run cost a year of the pattern now,
// the lowest-cost interval and k, and running both to failure. Labelled numbers only. Shown on a top
// package with a task done every visit and one every few visits; reads only.
export default function PackageLayers({ pkg }) {
  const [pick, setPick] = useState({ light: null, deep: null });
  const [state, setState] = useState({ key: null, data: null, error: null });
  const top = !pkg.parent && pkg.cadence?.unit !== "hours";
  const deepHere = pkg.tasks.some((t) => t.visit_rule === "nth") || (pkg.layers?.length || 0) > 0;
  const want = top && deepHere && pkg.tasks.length > 0;
  const key = want ? `${pkg.id}:${pick.light || ""}:${pick.deep || ""}` : null;
  useEffect(() => {
    if (!key) return undefined;
    let live = true;
    packageLayered(pkg.id, pick).then((data) => live && setState({ key, data, error: null }),
      (e) => live && setState({ key, data: null, error: e.message }));
    return () => { live = false; };
  }, [key]);
  if (!want) return null;
  const symbol = workspaceCurrency();
  const shown = state.key === key ? state : { data: null, error: null };
  const d = shown.data;
  const options = (list) => (list || []).map((c) => ({ value: c.task_id, label: c.name, hint: c.how }));
  return (
    <Section headingLevel={4} title="Layered visits" className="pk-layers">
      {shown.error && <p className="field-error" role="alert">{shown.error}</p>}
      {!d && !shown.error && <Loading shape="fields" rows={2} label="Working out the layered visits…" />}
      {d && (
        <div className="pk-layer-picks">
          <Field label="Every visit" size="compact">
            <Select value={d.light?.task_id || ""} options={options(d.light_choices)} ariaLabel="Task done every visit"
                    onChange={(v) => setPick((p) => ({ ...p, light: v }))} />
          </Field>
          <Field label="Every few visits" size="compact">
            <Select value={d.deep?.task_id || ""} options={options(d.deep_choices)} ariaLabel="Task done every few visits"
                    onChange={(v) => setPick((p) => ({ ...p, deep: v }))} />
          </Field>
        </div>
      )}
      {d?.none && <EmptyState inline>{d.none}</EmptyState>}
      {d?.best && (
        <>
          <ResultSummary stats={layerTiles(d, symbol)}>
            Exact, long-run expected costs a year at today&apos;s prices, not discounted.
            {d.best.at_max_ratio ? ` The lowest cost is at the deepest ratio tried (${d.best.ratio}).` : ""}
            {d.converted ? ` Converted to the package's unit: ${d.converted}.` : ""}
          </ResultSummary>
          <ResultDetails summary="Each depth, and what was assumed">
            <div className="maint-scroll">
              <table className="table table-numbers table-compact">
                <thead><tr><th>Deep task every</th><th className="num">Best visit interval</th><th className="num">Cost a year</th></tr></thead>
                <tbody>
                  {ratioRows(d, symbol).map((r) => (
                    <tr key={r.ratio} className={r.best ? "is-selected" : undefined} aria-current={r.best || undefined}>
                      <td>{r.ratio === 1 ? "visit" : `${r.ratio} visits`}</td><td className="num">{r.interval}</td><td className="num">{r.cost}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="pk-layer-notes text-muted sm">
              <li>{d.light_part.name}: {d.light_part.mode}, {d.light_part.model?.name}.</li>
              <li>{d.deep_part.name}: {d.deep_part.mode}, {d.deep_part.model?.name}.</li>
              {d.assumptions.map((a) => <li key={a}>{a}</li>)}
            </ul>
          </ResultDetails>
        </>
      )}
    </Section>
  );
}
