import { RunButton } from "./ToolPage.jsx";
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import ModelPicker from "./ModelPicker.jsx";
import ReplacementResult from "./ReplacementResult.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { replacementMissing, strategyUnit, wholeYear } from "../strategyTools.js";
import { optimalReplacement } from "../api.js";
import { analysisName, modelFromSearch } from "../modelNext.js";
import { usableFor } from "../datasetFit.js";
import { useModelData } from "../useModelData.js";
import SameItemsNote from "./SameItemsNote.jsx";
import StrategyUnit from "./StrategyUnit.jsx";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel } from "../money.js";
import { savedInputs } from "../analysisInputs.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";

// Optimal preventive-replacement tool: the age that minimises the long-run
// cost rate given planned vs. unplanned costs.
//
// A link can preset it: ?model=<saved model id>&planned=<cost>&unplanned=<cost>&now=<interval in use>
// (the guided walkthrough opens it on the bearing sample this way; "Use this
// model" passes ?model= alone).
// In the Explorer's table pane (a model's Strategy on a position): `modelId` the position's saved model,
// `planned` / `unplanned` its class's costs where known, `extraInputs` kept with a Save (the model's row).
// `onInputs` hears the model, the costs and the unit as they stand, for the page's other modes to start from.
export default function OptimalReplacement({ modelId = null, planned = null, unplanned = null, extraInputs = null, onInputs = null } = {}) {
  const [params] = useSearchParams();
  const [model, setModel] = useState(null);
  const [cp, setCp] = useState(() => (planned ?? params.get("planned") ?? "") + "");
  const [cu, setCu] = useState(() => (unplanned ?? params.get("unplanned") ?? "") + "");
  const [unit, setUnit] = useState("");
  // Optional: the interval in use now, priced beside the optimum.
  const [now, setNow] = useState(() => params.get("now") || "");
  // Optional: the use a unit runs a year, and how many units, for the saving a year.
  const [useYear, setUseYear] = useState(() => params.get("use") || "");
  const [units, setUnits] = useState(() => params.get("units") || "");
  const [result, setResult] = useState(null);
  const [inputs, setInputs] = useState(null); // what produced the result
  const [error, setError] = useState(null);
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [ranWith, setRanWith] = useState(null); // the model the result is for
  const [source, setSource] = useState("saved"); // what the model picker shows
  const currency = useCurrency();
  // Opened from a model's "Use this model" (#294): that model, chosen.
  const fromLink = modelFromSearch(useLocation().search);
  const wanted = modelId || fromLink;
  // A saved model brings its unit (shown, not copied: a unit carried over
  // from the saved model picked first must not label typed parameters).
  const pickModel = (m) => setModel(m);

  useEffect(() => { onInputs?.({ model, planned: cp, unplanned: cu, unit }); }, [onInputs, model, cp, cu, unit]);

  const isRegression = model?.kind === "regression";
  // The rows behind a saved model, when a repairable fit can take them (one compressor's gaps).
  const data = useModelData({ modelId: model?.source === "saved" && !String(model.modelId).includes(":") ? model.modelId : null });
  const repairData = data && usableFor("repairable", data) ? data : null;
  // Why Compute is greyed out, said beside it (null when ready).
  const missing = replacementMissing({ model, planned: cp, unplanned: cu, unit, source });
  const canRun = !missing;
  // A result whose inputs have since changed says so until Compute (as Failure finding does).
  const numOrNull = (v) => (String(v ?? "").trim() === "" ? null : Number(v));
  // A model in calendar time: a year's use is a year, unless less is typed.
  const year = wholeYear(strategyUnit(model, unit));
  const stale = !!inputs && (ranWith !== model || inputs.planned_cost !== Number(cp)
    || inputs.unplanned_cost !== Number(cu) || inputs.unit !== strategyUnit(model, unit)
    || inputs.current_interval !== numOrNull(now) || inputs.use_per_year !== (numOrNull(useYear) ?? year) || inputs.units !== numOrNull(units));

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const num = (v) => (String(v ?? "").trim() === "" ? null : Number(v));
      const body = {
        distribution_id: model.distribution_id,
        params: model.params,
        planned_cost: Number(cp),
        unplanned_cost: Number(cu),
        unit: strategyUnit(model, unit),
        extras: model.extras || null,
        current_interval: num(now),
        use_per_year: num(useYear) ?? year,
        units: num(units),
        ...savedInputs(model),
      };
      const res = await optimalReplacement(
        body.distribution_id, body.params, body.planned_cost, body.unplanned_cost, body.unit, body.extras,
        { use_per_year: body.use_per_year, units: body.units, current_interval: body.current_interval, position_id: extraInputs?.position_id, model_id: body.model_id },
      );
      setResult(res);
      setInputs(body);
      setRanWith(model);
    } catch (err) {
      setError(err.message);
      setResult(null);
      setInputs(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="strategy-tool">
      <div className="strategy-form">
        <ModelPicker key={wanted || ""} label="Life model (non-repairable or degradation)" value={model} onChange={pickModel} preferSaved wanted={wanted} degradationModels
                     onSource={setSource} wt="repl-model" />
        {isRegression && (
          <p className="text-muted">
            Pick a plain distribution — proportional-hazards models aren't
            supported here.
          </p>
        )}
        <div className="strategy-costs" data-wt="repl-costs">
          <Field label={costLabel("Planned replacement cost", currency)}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={cp}
              onChange={(e) => setCp(e.target.value)} />
          </Field>
          <Field label={costLabel("Unplanned (failure) cost", currency)}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={cu}
              onChange={(e) => setCu(e.target.value)} />
          </Field>
          <StrategyUnit model={model} unit={unit} onUnit={setUnit} />
          <Field label="Interval now">
            <QuantityInput label="Interval now" value={now} min="0" placeholder="optional" chars={8}
              unit={strategyUnit(model, unit) ? unitInText(strategyUnit(model, unit)) : undefined} onChange={setNow} />
          </Field>
          <Field label="Use a year, per unit" help={year ? "Blank: a whole year." : null}>
            <QuantityInput label="Use a year, per unit" value={useYear} min="0" placeholder="optional" chars={8}
              unit={strategyUnit(model, unit) ? unitInText(strategyUnit(model, unit)) : undefined} onChange={setUseYear} />
          </Field>
          <Field label="Units in the fleet">
            <TextInput type="number" inputMode="numeric" min="0" step="1" value={units} placeholder="optional"
              onChange={(e) => setUnits(e.target.value)} />
          </Field>
        </div>
        <RunButton data-wt="repl-run" onClick={run} busy={loading} stale={!!result && stale} disabled={!canRun} reason={missing} />
      </div>

      {!error && <SameItemsNote dataset={repairData} after />}
      {error && (
        <Callout tone="danger" actions={Number(cp) > 0 && Number(cp) >= Number(cu)
          ? (repairData
            ? <Button variant="secondary" size="sm" onClick={() => navigate(`/models/recurrent/new?dataset=${encodeURIComponent(repairData.id)}`)}>Fit a repairable model</Button>
            : <Button variant="secondary" size="sm" onClick={() => navigate("/models/recurrent")}>Repairable models</Button>) : null}>
          {error}
        </Callout>
      )}

      {result && stale && (
        <p className="text-muted" role="status">The inputs changed: Calculate again to update the answer below.</p>
      )}
      {result?.calendar && (
        <p className="text-muted" data-testid="repl-calendar">On the calendar: {result.calendar.note.replace(/\.$/, "")}.</p>
      )}
      {result && (
        <ReplacementResult
          result={result}
          wt="repl-result"
          inputs={inputs}
          actions={inputs && (
            <SaveAnalysisButton
              kind="optimal_replacement"
              inputs={extraInputs ? { ...inputs, ...extraInputs } : inputs}
              defaultName={analysisName("Replacement", ranWith, result.distribution)}
            />
          )}
        />
      )}
    </div>
  );
}
