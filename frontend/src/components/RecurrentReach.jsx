import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { listRecurrentModels, recurrentMtbfTarget } from "../api.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Select from "./Select.jsx";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import MtbfPlot from "./MtbfPlot.jsx";
import { TARGET_ASKS as ASKS, besideTable, targetMtbf, targetStats, targetWords } from "../mtbfTarget.js";

// Plan ahead › MTBF and target: a saved model's MTBF against time, when it gets to a target and how much more test
// time that is, and another saved model's curve on the same chart (a growth plan beside what the test achieved).
// On success or failure trials it is the reliability of a trial. ``shown``: nothing is asked for until it's opened.
export default function RecurrentReach({ modelId, unit: rawUnit, name = null, shown = true }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : "";
  const w = targetWords(unit);
  const [params, setParams] = useSearchParams();
  const [typed, setTyped] = useState(() => params.get(ASKS.target) || "");
  const [beside, setBeside] = useState(() => params.get(ASKS.beside) || "");
  const [models, setModels] = useState([]);
  const [res, setRes] = useState(null);
  const [other, setOther] = useState(null);
  const [error, setError] = useState(null);
  const target = targetMtbf(unit, typed);

  // What another model can be set beside this one: minimal repair, on the same clock.
  useEffect(() => {
    if (!shown || models.length) return;
    listRecurrentModels().then((d) => setModels((d.models || []).filter((m) => m.id !== modelId && m.family === "nhpp"
      && String(m.unit || "").toLowerCase() === unit))).catch(() => {});
  }, [shown]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!shown) return undefined;
    let live = true;
    const timer = setTimeout(async () => {
      try {
        const mine = await recurrentMtbfTarget(modelId, { target });
        // Both curves to the same time, far enough to show each at the target.
        let theirs = beside ? await recurrentMtbfTarget(beside, { target, at: mine.end }) : null;
        let own = mine;
        const last = (r) => r.curve.t[r.curve.t.length - 1];
        if (theirs && last(theirs) !== last(mine)) {
          const until = Math.max(last(mine), Math.min(last(theirs), 3 * last(mine)));
          theirs = await recurrentMtbfTarget(beside, { target, until, at: mine.end });
          own = until === last(mine) ? mine : await recurrentMtbfTarget(modelId, { target, until });
        }
        if (!live) return;
        setRes(own);
        setOther(theirs);
        setError(null);
        setParams((p) => {
          const next = new URLSearchParams(p);
          for (const [key, v] of [[ASKS.target, target ? String(typed).trim() : ""], [ASKS.beside, beside]]) {
            if (v) next.set(key, v);
            else next.delete(key);
          }
          return next.toString() === p.toString() ? p : next;
        }, { replace: true, preventScrollReset: true });
      } catch (e) {
        if (live) setError(e.message);
      }
    }, res ? 300 : 0);
    return () => { live = false; clearTimeout(timer); };
  }, [shown, modelId, target, beside]); // eslint-disable-line react-hooks/exhaustive-deps

  const label = name || "This model";
  const otherName = models.find((m) => m.id === beside)?.name || "The other model";
  const table = besideTable(res, other, unit, [label, otherName]);
  return (
    <PlotPanel
      className="rec-plan-panel rec-reach"
      sideClassName="rec-plan-side"
      plot={
        <PlotCard title={w.trials ? "Reliability against trials" : "MTBF against time"}>
          {res ? <MtbfPlot res={res} unit={unit} name={label} other={other} otherName={otherName} /> : shown && !error && <Loading />}
        </PlotCard>
      }
      below={table && !error && (
        <div className="maint-scroll mf-flex-none">
          <table className="table table-compact table-numbers">
            <thead><tr><th><span className="sr-only">Figure</span></th>{table.heads.map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>
              {table.rows.map((row) => (
                <tr key={row.label}><th scope="row">{row.label}</th>{row.values.map((v, i) => <td key={table.heads[i]}>{v}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      side={
        <>
          <Panel mode="inline" compact className="mf-flex-none rec-plan-form" title={`Target ${w.short}`}>
            <div className="rec-oh-inputs mt-3">
              <Field size="compact" label={w.trials ? "Reliability to reach" : "MTBF to reach"}>
                <QuantityInput min={0} max={w.trials ? 100 : undefined} chars={8} suffix={w.trials ? "%" : w.unit || null}
                               placeholder={w.trials ? "e.g. 95" : "e.g. 100"} value={typed} onChange={setTyped} />
              </Field>
              {(models.length > 0 || beside) && (
                <Field size="compact" label="Beside another model" optional help="A growth plan beside what the test achieved, or one test beside another.">
                  <Select value={beside} onChange={setBeside} title="Beside another model"
                          options={[{ value: "", label: "None" }, ...models.map((m) => ({ value: m.id, label: m.name }))]} />
                </Field>
              )}
            </div>
          </Panel>
          {error && <Callout tone="danger">{error}</Callout>}
          {res && !error && <ResultSummary stats={targetStats(res, unit)}>{res.method}</ResultSummary>}
        </>
      }
    />
  );
}
