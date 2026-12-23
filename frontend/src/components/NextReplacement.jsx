import { useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { RunButton } from "./ToolPage.jsx";
import ModelPicker from "./ModelPicker.jsx";
import StrategyUnit from "./StrategyUnit.jsx";
import { unitInText } from "./unitText.js";
import { replacementOptions } from "../api.js";
import { modelFromSearch } from "../modelNext.js";
import { nextReplacementMissing, strategyUnit } from "../strategyTools.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel, formatCost, formatCostRate } from "../money.js";
import { formatNumber, formatPercent, formatWithUnit } from "../format.js";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";

// Optimal replacement › One planned replacement (gap 2.6, decision 005 Q8): one unit with a known age, on a
// plan that replaces it on fixed times. Its next planned replacement done as planned, now, a delay later, or
// skipped, each option's expected cost to the following planned replacement (RePyability, exact), and with a
// delay what the slip adds this time and if every replacement may slip that much. A scratch pad: nothing is
// saved. A link can preset it: ?model=&planned=&unplanned=&age=&every=&due= (Open in › Optimise fills these
// from the Explorer). ``start``: the model, costs and unit typed for Age replacement before this was opened.
export default function NextReplacement({ start = null }) {
  const [params] = useSearchParams();
  const wanted = modelFromSearch(useLocation().search);
  const [model, setModel] = useState(() => start?.model || null);
  const [source, setSource] = useState("saved");
  const [cp, setCp] = useState(() => start?.planned || params.get("planned") || "");
  const [cu, setCu] = useState(() => start?.unplanned || params.get("unplanned") || "");
  const [unit, setUnit] = useState(() => start?.unit || "");
  const [age, setAge] = useState(() => params.get("age") || "");
  const [every, setEvery] = useState(() => params.get("every") || "");
  const [dueIn, setDueIn] = useState(() => params.get("due") || "");
  const [delay, setDelay] = useState(() => params.get("delay") || "");
  const [result, setResult] = useState(null);
  const [ranKey, setRanKey] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const currency = useCurrency();
  const u = unitInText(strategyUnit(model, unit) || "");
  const missing = nextReplacementMissing({ model, planned: cp, unplanned: cu, unit, source, age, dueIn, every });
  const key = JSON.stringify([model?.modelId || model?.params, cp, cu, strategyUnit(model, unit), age, every, dueIn, delay]);
  const stale = !!result && ranKey !== key;

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const num = (v) => (String(v ?? "").trim() === "" ? null : Number(v));
      const res = await replacementOptions({
        distribution_id: model.distribution_id, params: model.params, extras: model.extras || null,
        unit: strategyUnit(model, unit), planned_cost: num(cp), unplanned_cost: num(cu),
        age: num(age), due_in: num(dueIn), every: num(every), delay: num(delay),
      });
      setResult(res);
      setRanKey(key);
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const time = (v) => (u ? formatWithUnit(v, u) : formatNumber(v));
  return (
    <div className="strategy-tool">
      <div className="strategy-form">
        <ModelPicker key={wanted || ""} label="Life model (non-repairable or degradation)" value={model} onChange={setModel}
                     preferSaved wanted={wanted} degradationModels onSource={setSource} />
        <div className="strategy-costs">
          <Field label={costLabel("Planned replacement cost", currency)}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={cp} onChange={(e) => setCp(e.target.value)} />
          </Field>
          <Field label={costLabel("Unplanned (failure) cost", currency)}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={cu} onChange={(e) => setCu(e.target.value)} />
          </Field>
          <StrategyUnit model={model} unit={unit} onUnit={setUnit} />
          <Field label="The unit's age now">
            <QuantityInput label="The unit's age now" value={age} min="0" chars={8} unit={u || undefined} onChange={setAge} />
          </Field>
          <Field label="The plan replaces it every" help="On fixed times, whatever happens between.">
            <QuantityInput label="The plan replaces it every" value={every} min="0" chars={8} unit={u || undefined} onChange={setEvery} />
          </Field>
          <Field label="Next planned replacement in">
            <QuantityInput label="Next planned replacement in" value={dueIn} min="0" chars={8} unit={u || undefined} onChange={setDueIn} />
          </Field>
          <Field label="Delay to compare" help="Optional: a slip or a missed visit.">
            <QuantityInput label="Delay to compare" value={delay} min="0" chars={8} placeholder="optional" unit={u || undefined} onChange={setDelay} />
          </Field>
        </div>
        <RunButton onClick={run} busy={loading} stale={stale} disabled={!!missing} reason={missing} />
      </div>
      {error && <Callout tone="danger">{error}</Callout>}
      {stale && <p className="text-muted" role="status">The inputs changed: Calculate again to update the answer below.</p>}
      {result && <NextReplacementResult result={result} time={time} currency={currency} />}
    </div>
  );
}

function NextReplacementResult({ result, time, currency }) {
  const money = (v) => formatCost(v, currency, { sig: 4 });
  const asPlanned = result.options.find((o) => o.kind === "replace");
  const de = result.delay_effect;
  const sl = result.slack_effect;
  const signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${money(Math.abs(v))}`;
  return (
    <>
      <ResultSummary
        stats={[
          { label: "Lowest expected cost", value: result.lowest },
          asPlanned && { label: "Expected cost, as planned", value: money(asPlanned.cost), hint: `to ${time(result.horizon)} from now` },
          de && { label: `Added chance of failing first, ${time(de.delay)} late`, value: formatPercent(de.added_failure_probability) },
          de && { label: `Added expected cost, ${time(de.delay)} late`, value: signed(de.added_cost) },
        ]}
      >
        {result.method} Each option&apos;s cost runs to the following planned replacement.
      </ResultSummary>
      <div className="maint-scroll">
        <table className="table">
          <caption className="sr-only">The next planned replacement: each option&apos;s expected cost</caption>
          <thead><tr><th scope="col">Option</th><th scope="col" className="num">Done in</th>
            <th scope="col" className="num">Expected cost</th><th scope="col" className="num">Against as planned</th></tr></thead>
          <tbody>{result.options.map((o) => (
            <tr key={o.kind}>
              <th scope="row">{o.label}</th>
              <td className="num">{o.time == null ? "Not done" : time(o.time)}</td>
              <td className="num">{money(o.cost)}</td>
              <td className="num">{o.kind === "replace" ? "—" : signed(-o.saving)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <ResultDetails
        rows={[
          de && { label: "Chance of failing first, as planned", value: formatPercent(de.failure_probability_planned) },
          de && { label: `Chance of failing first, ${time(de.delay)} late`, value: formatPercent(de.failure_probability_delayed) },
          sl && { label: `Every replacement ${time(sl.slack)} late: chance of failing first`, value: `${formatPercent(sl.risk_at_limit)} (on time ${formatPercent(sl.risk_on_time)})` },
          sl && { label: `Every replacement ${time(sl.slack)} late: long-run cost rate`, value: `${formatCostRate(sl.cost_rate_at_limit, currency, result.unit, { sig: 4 })} (on time ${formatCostRate(sl.cost_rate_on_time, currency, result.unit, { sig: 4 })})` },
        ]}
      >
        <ul className="text-muted sm mt-1 mb-0">{result.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
      </ResultDetails>
    </>
  );
}
