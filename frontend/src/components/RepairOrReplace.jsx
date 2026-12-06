import { useState } from "react";
import "./OverhaulReplace.css";
import { RunButton } from "./ToolPage.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Callout from "./ui/Callout.jsx";
import { CardHeader } from "./ui/Card.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { repairOrReplace } from "../api.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel, formatCostRate } from "../money.js";
import { formatNumber, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import {
  ordinal, repairOrReplaceBody, repairOrReplaceMissing, repairOrReplaceStats, vsLowestWords,
} from "../repairOrReplace.js";

// Repair again or replace, for a fleet (gap 4.6), on Strategy › Overhaul and replace: from a joint
// frailty model of repeat failures and write-offs, typed as parameters, the long-run cost rate of
// keeping on repairing a new unit, replacing it at the best age and replacing it at the best count
// of failures (RePyability's RepairOrReplace). Labelled numbers only.
export default function RepairOrReplace() {
  const currency = useCurrency();
  const [f, setF] = useState({});
  const [result, setResult] = useState(null);
  const [ran, setRan] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const missing = repairOrReplaceMissing(f);
  const now = missing ? null : JSON.stringify(repairOrReplaceBody(f));
  const stale = !!result && now !== ran;

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const body = repairOrReplaceBody(f);
      setResult(await repairOrReplace(body));
      setRan(JSON.stringify(body));
    } catch (e) {
      setError(e.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const num = (k, label, help, placeholder) => (
    <Field label={label} help={help}>
      <TextInput type="number" inputMode="decimal" min="0" step="any" value={f[k] ?? ""} onChange={set(k)} placeholder={placeholder} />
    </Field>
  );
  const money = (k, label, placeholder) => num(k, costLabel(label, currency), null, placeholder);

  return (
    <div className="strategy-tool overhaul-replace">
      <div className="strategy-form">
        <div className="strategy-costs items-start">
          {num("recurrent_scale", "Repeat failures: scale", "A typical unit expects (t / scale)^shape failures by age t")}
          {num("recurrent_shape", "Repeat failures: shape")}
          {num("write_off_scale", "Write-offs: scale", "Weibull")}
          {num("write_off_shape", "Write-offs: shape")}
        </div>
        <div className="strategy-costs items-start">
          {num("frailty_variance", "Frailty variance", "How much units differ: 0 if they're alike")}
          {num("frailty_power", "Frailty's power on write-offs", null, "1")}
          <Field label="Unit of the model's times">
            <TextInput placeholder="e.g. operating hours" value={f.unit ?? ""} onChange={set("unit")} />
          </Field>
        </div>
        <div className="strategy-costs items-start">
          {money("cost_repair", "Repair cost, per failure")}
          {money("cost_replace", "Replacement cost")}
          {money("cost_failure", "Other cost of a failure", "optional")}
          {money("cost_write_off", "Write-off cost", "replacement + failure")}
          {num("max_failures", "Most failures to search", null, "30")}
        </div>
        <RunButton onClick={run} busy={loading} stale={stale} reason={missing || null} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {result && stale && <p className="text-muted" role="status">The inputs changed: Calculate again to update the answer below.</p>}
      {result && <RepairOrReplaceResult result={result} currency={currency} />}
    </div>
  );
}

function RepairOrReplaceResult({ result, currency }) {
  const u = unitInText(result.unit || "");
  const rate = (v) => (v == null ? "—" : formatCostRate(v, currency, result.unit, { sig: 4 }));
  return (
    <>
      <ResultSummary stats={repairOrReplaceStats(result, currency)}>
        Numerical, from the model's parameters (RePyability). No bounds: {result.bounds?.replace(/^None: /, "") || "none"}
      </ResultSummary>
      {(result.warnings || []).map((w) => <p key={w} className="text-muted" role="note">! {w}</p>)}

      <CardHeader level={3} spaced title="Each rule" />
      <div className="maint-scroll or-scroll">
        <table className="table table-numbers">
          <thead><tr><th scope="col">Rule</th><th scope="col" className="num">Replace at</th><th scope="col" className="num">Cost rate</th><th scope="col" className="num">Against the lowest</th></tr></thead>
          <tbody>
            {result.rules.map((r) => (
              <tr key={r.id} className={r.lowest ? "or-best" : undefined}>
                <th scope="row">{r.label}</th>
                <td className="num">
                  {r.id === "replace_at_age" ? (r.age != null ? formatWithUnit(r.age, u) : "never pays")
                    : r.id === "replace_at_failure" ? `${ordinal(r.failure_count)} failure` : "write-off"}
                </td>
                <td className="num">{rate(r.cost_rate)}</td>
                <td className="num">{vsLowestWords(r.vs_lowest_pct)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ResultDetails summary="How it's worked out">
        <p className="text-muted sm mt-1 mb-0">
          Each rule's long-run cost per {u ? u.replace(/s$/, "") : "unit of time"}: the expected cost of a unit's life in
          the position (from new until the rule replaces it or it's written off) over its expected length, for a new
          unit whose frailty is drawn from the fleet's. Gamma frailty with variance {formatNumber(result.model?.frailty_variance)},
          searched up to the {ordinal(result.max_failures)} failure. Undiscounted.
        </p>
        <ul className="text-muted sm mt-1 mb-0">
          {(result.assumptions || []).map((a) => <li key={a}>{a}</li>)}
          {(result.notes || []).map((a) => <li key={a}>{a}</li>)}
        </ul>
      </ResultDetails>
    </>
  );
}
