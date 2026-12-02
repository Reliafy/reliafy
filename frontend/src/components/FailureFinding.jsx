import { useState } from "react";
import { useLocation } from "react-router-dom";
import ModelPicker from "./ModelPicker.jsx";
import FfiResult from "./FfiResult.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { ComputeReason } from "./StrategyTool.jsx";
import { failureFindingMissing, strategyUnit } from "../strategyTools.js";
import { failureFinding } from "../api.js";
import { analysisName, modelFromSearch } from "../modelNext.js";
import PercentField from "./PercentField.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import StrategyUnit from "./StrategyUnit.jsx";
import { readPercents } from "../percentForms.js";
import { percentApiMessage } from "../percent.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel } from "../money.js";
import { unitInText } from "./unitText.js";
import { savedInputs } from "../analysisInputs.js";
import Callout from "./ui/Callout.jsx";

// Failure-finding interval tool: how often to check a HIDDEN function (e.g. a
// protective device) so its availability stays above the target.
// In the Explorer's table pane: `modelId` the position's saved model, `target` its class's availability
// target (%) where known, `extraInputs` kept with a Save (the model's row on the position).
export default function FailureFinding({ modelId = null, target = null, extraInputs = null } = {}) {
  const [model, setModel] = useState(null);
  const search = useLocation().search;
  // A saved analysis' "Open in Failure finding" brings its target (?target=99.5).
  const [availability, setAvailability] = useState(() => (target ?? new URLSearchParams(search).get("target") ?? "99") + "");
  const [unit, setUnit] = useState("");
  const [result, setResult] = useState(null);
  const [inputs, setInputs] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [ranWith, setRanWith] = useState(null); // the model the result is for
  const [source, setSource] = useState("saved"); // what the model picker shows
  const [duration, setDuration] = useState("");
  const [testCost, setTestCost] = useState("");
  const [renewed, setRenewed] = useState(true);
  const currency = useCurrency();
  // Opened from a model's "Use this model" (#294): that model, chosen.
  const wanted = modelId || modelFromSearch(search);
  // A saved model brings its unit (shown, not copied: a unit carried over
  // from the saved model picked first must not label typed parameters).
  const pickModel = (m) => setModel(m);

  const isRegression = model?.kind === "regression";
  // Typed as a percentage (99), sent as a fraction (0.99); 0.99 is asked
  // about ("Did you mean 99%?"), never taken as 0.99%.
  const pcts = readPercents("failureFinding", { availability });
  const availCheck = pcts.checks.availability;
  // Why Compute is greyed out, said beside it (null when ready).
  const missing = failureFindingMissing({ model, availability, availCheck, unit, source });
  const canRun = !missing && !isRegression && pcts.ready;

  const num = (v) => (String(v ?? "").trim() === "" ? null : Number(v));
  const current = {
    distribution_id: model?.distribution_id,
    params: model?.params,
    target_availability: pcts.fractions.availability,
    unit: strategyUnit(model, unit),
    extras: model?.extras || null,
    test_duration: num(duration),
    test_cost: num(testCost),
    renewed_at_test: renewed,
  };
  // A result whose inputs have since changed is greyed until Compute.
  const stale = !!inputs && ["target_availability", "unit", "test_duration", "test_cost", "renewed_at_test"]
    .some((k) => inputs[k] !== current[k]) || (!!ranWith && ranWith !== model);
  const u = unitInText(strategyUnit(model, unit) || "");

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const body = { ...current, ...savedInputs(model) };
      const res = await failureFinding(
        body.distribution_id, body.params, body.target_availability, body.unit, body.extras,
        { test_duration: body.test_duration, test_cost: body.test_cost, renewed_at_test: body.renewed_at_test,
          position_id: extraInputs?.position_id },
      );
      setResult(res);
      setInputs(body);
      setRanWith(model);
    } catch (err) {
      setError(percentApiMessage(err.message));
      setResult(null);
      setInputs(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="strategy-tool">
      <div className="strategy-form">
        {/* "Mean" takes an MTBF; Parameters takes the rate λ, and asks when a rate reads like an MTBF. */}
        <ModelPicker label="Non-repairable model of the hidden function" value={model} onChange={pickModel} preferSaved wanted={wanted}
                     onSource={setSource} meanEntry="Mean life (MTBF)" unit={strategyUnit(model, unit) || ""} />
        {isRegression && (
          <p className="text-muted">Pick a plain distribution — proportional-hazards models aren't supported here.</p>
        )}
        <div className="strategy-costs">
          <PercentField label="Target availability" value={availability} onChange={setAvailability}
            check={availCheck} />
          <StrategyUnit model={model} unit={unit} onUnit={setUnit} />
          <Field label="Each test takes">
            <QuantityInput label="Each test takes" value={duration} min="0" placeholder="0 (on-line test)" chars={10}
                           unit={u || undefined} onChange={setDuration} />
          </Field>
          <Field label={costLabel("Cost per test", currency)}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={testCost} placeholder="optional"
                       onChange={(e) => setTestCost(e.target.value)} />
          </Field>
          {/* Asked, not a pre-ticked box: the answer can move by a factor of 3 (both are shown with the result). */}
          <Field label="Does a test overhaul or replace the device?"
                 help="Changes the interval; the result shows the answer both ways.">
            <ChoiceChips label="Does a test overhaul or replace the device?" value={renewed ? "yes" : "no"}
                         onChange={(v) => v && setRenewed(v === "yes")}
                         options={[
                           { value: "yes", label: "Yes, renewed at each test" },
                           { value: "no", label: "No, a working device is left as it was" },
                         ]} />
          </Field>
          <button onClick={run} disabled={!canRun || loading}
                  aria-describedby={missing ? "ffi-why" : undefined}>
            {loading ? "Computing…" : "Compute"}
          </button>
          <ComputeReason id="ffi-why" reason={missing} />
        </div>
      </div>

      {error && <Callout tone="danger">{error}</Callout>}

      {result?.calendar && (
        <p className="text-muted" data-testid="ffi-calendar">On the calendar: {result.calendar.note.replace(/\.$/, "")}.</p>
      )}
      {result && (
        <FfiResult
          result={result}
          stale={stale}
          actions={inputs && (
            <SaveAnalysisButton
              kind="failure_finding"
              inputs={extraInputs ? { ...inputs, ...extraInputs } : inputs}
              defaultName={analysisName("Failure finding", ranWith, result.distribution)}
            />
          )}
        />
      )}
    </div>
  );
}
