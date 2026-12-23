import { useState } from "react";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { createRecurrentFromParams } from "../api.js";
import { ErrorNotice } from "./StorageCap.jsx";
import Units from "./Units.jsx";
import { unitSettled } from "../lifeData.js";
import { whyCantCreate } from "../newModelWhy.js";
import { growthPlanMissing, growthPlanParams, mtbfAt } from "../growthPlan.js";
import { formatNumber, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import { InlineError } from "./ui/Callout.jsx";

import Card from "./ui/Card.jsx";
// Build a simple recurrent (repairable-system) model from known parameters —
// no data. For reliability-growth planning and repair-vs-replace decisions
// (e.g. the optimal number of repairs before replacement). Only the models that
// SurPyval can construct from parameters are offered.
const MODELS = [
  { value: "crow_amsaa", label: "Crow-AMSAA (NHPP)" },
  { value: "duane", label: "Duane" },
];
const MODEL_DESC = {
  crow_amsaa: "NHPP power law: MCF(t) = (t/α)^β. β below 1: failures come slower over time; above 1, faster.",
  duane: "Duane growth model — a cumulative-MTBF power law.",
};

export default function RecurrentParamsPanel({ onCreated, onBack }) {
  const [model, setModel] = useState("crow_amsaa");
  const [alpha, setAlpha] = useState("");
  const [beta, setBeta] = useState("");
  // A growth plan is written as an MTBF and a growth rate, not as α and β (growthPlan.js turns one into the other).
  const [known, setKnown] = useState("params");
  const [hours, setHours] = useState("");
  const [mtbf, setMtbf] = useState("");
  const [rate, setRate] = useState("");
  const [horizon, setHorizon] = useState("");
  const [unit, setUnit] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const plan = known === "plan" ? growthPlanParams({ hours, mtbf, rate }) : null;
  const na = plan ? plan.alpha : Number(alpha), nb = plan ? plan.beta : Number(beta), nh = Number(horizon);
  const ok = (s, v) => s !== "" && !Number.isNaN(v) && v > 0;
  // The time unit is one required choice: a unit, or "No unit" ticked.
  const settled = known === "plan" ? !!plan : ok(alpha, na) && ok(beta, nb);
  const valid = name.trim() && settled && ok(horizon, nh) && unitSettled(unit) && !busy;
  const missing = [
    ...(known === "plan" ? growthPlanMissing({ hours, mtbf, rate })
      : [!ok(alpha, na) && "α (alpha)", !ok(beta, nb) && "β (beta)"]),
    !ok(horizon, nh) && (known === "plan" ? "the planned test time" : "the horizon"),
  ].filter(Boolean);
  const why = busy ? null : whyCantCreate({ name, missing, unit });
  // Known parameters have no interval: β itself against 1 decides (as the server does).
  const growth = known === "params" && ok(beta, nb)
    ? (nb < 1 ? "failures come slower as time goes on" : nb > 1 ? "failures come faster as time goes on" : "a constant failure rate")
    : null;

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      onCreated(await createRecurrentFromParams(name.trim(), plan ? "crow_amsaa" : model, { alpha: na, beta: nb, horizon: nh, unit }));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  const number = (label, value, set, props = {}) => (
    <Field label={label}>
      <TextInput type="number" step="any" value={value} onChange={(e) => set(e.target.value)} {...props} />
    </Field>
  );
  const ut = unitInText(unit);

  return (
    <Card>
      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder="e.g. Fleet growth target"
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <div className="stack gap-3 mt-4">
        <SegmentedControl label="What you know" showLabel value={known} onChange={setKnown}
                          options={[{ value: "params", label: "α and β" }, { value: "plan", label: "MTBF and growth rate" }]} />
        <div className="strategy-costs">
          {known === "params" ? (
            <>
              <Field label="Model">
                <Select value={model} onChange={setModel} options={MODELS} />
              </Field>
              {number("α (alpha)", alpha, setAlpha, { placeholder: "scale" })}
              {number("β (beta)", beta, setBeta, { placeholder: "shape" })}
            </>
          ) : (
            <>
              {number("First phase, test time", hours, setHours, { placeholder: "e.g. 200" })}
              {number("Average MTBF in it", mtbf, setMtbf, { placeholder: "e.g. 120" })}
              {number("Growth rate", rate, setRate, { placeholder: "e.g. 0.35" })}
            </>
          )}
          {number(known === "plan" ? "Planned test time, in all" : "Horizon (max time)", horizon, setHorizon, { placeholder: "e.g. 5000" })}
        </div>
      </div>

      <div className="mt-3">
        <Units value={unit} onChange={setUnit} listId="recurrent-units" />
      </div>

      {known === "params" && MODEL_DESC[model] && <p className="text-muted mt-2 mb-0">{MODEL_DESC[model]}</p>}
      {growth && <p className="text-muted mt-1 mb-0">β = {nb} → <b>{growth}</b>.</p>}
      {plan && (
        <p className="text-muted mt-2 mb-0">
          Crow-AMSAA · α {formatNumber(plan.alpha, { sig: 4 })} · β {formatNumber(plan.beta, { sig: 4 })}
          {ok(horizon, nh) ? ` · MTBF at ${formatWithUnit(nh, ut)}: ${formatWithUnit(mtbfAt(plan, nh), ut, { sig: 4 })}` : ""}
        </p>
      )}
      <ErrorNotice error={error} />

      <div className="fit-flow-foot">
        {why ? <InlineError as="span" warning className="ds-next-why">{why}</InlineError> : <span />}
        <div className="row m-0">
          <button className="secondary" onClick={onBack} disabled={busy}>Back</button>
          <button onClick={onSave} disabled={!valid}>{busy ? "Saving…" : "Save model"}</button>
        </div>
      </div>
    </Card>
  );
}
