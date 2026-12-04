import { useState } from "react";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { createRecurrentFromParams } from "../api.js";
import { ErrorNotice } from "./StorageCap.jsx";
import Units from "./Units.jsx";
import { unitSettled } from "../lifeData.js";
import { whyCantCreate } from "../newModelWhy.js";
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
  const [horizon, setHorizon] = useState("");
  const [unit, setUnit] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const na = Number(alpha), nb = Number(beta), nh = Number(horizon);
  const ok = (s, v) => s !== "" && !Number.isNaN(v) && v > 0;
  // The time unit is one required choice: a unit, or "No unit" ticked.
  const valid = name.trim() && ok(alpha, na) && ok(beta, nb) && ok(horizon, nh) && unitSettled(unit) && !busy;
  const missing = [[alpha, na, "α (alpha)"], [beta, nb, "β (beta)"], [horizon, nh, "the horizon"]]
    .filter(([raw, v]) => !ok(raw, v)).map(([, , label]) => label);
  const why = busy ? null : whyCantCreate({ name, missing, unit });
  // Known parameters have no interval: β itself against 1 decides (as the server does).
  const growth = ok(beta, nb)
    ? (nb < 1 ? "failures come slower as time goes on" : nb > 1 ? "failures come faster as time goes on" : "a constant failure rate")
    : null;

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      onCreated(await createRecurrentFromParams(name.trim(), model, { alpha: na, beta: nb, horizon: nh, unit }));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <Card>
      <p className="text-muted mt-0">
        Build a simple repairable-system model from known parameters — no data. Use it for
        reliability-growth planning and repair-vs-replace decisions, like the optimal number of
        repairs before replacement.
      </p>

      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder="e.g. Fleet growth target"
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <div className="row" style={{ gap: "0.7rem", flexWrap: "wrap", marginTop: "0.8rem", alignItems: "flex-end" }}>
        <div style={{ width: 200 }}>
          <Field label="Model">
            <Select value={model} onChange={setModel} options={MODELS} />
          </Field>
        </div>
        <div style={{ width: 120 }}>
          <Field label="α (alpha)">
            <TextInput type="number" step="any" value={alpha} placeholder="scale" onChange={(e) => setAlpha(e.target.value)} />
          </Field>
        </div>
        <div style={{ width: 120 }}>
          <Field label="β (beta)">
            <TextInput type="number" step="any" value={beta} placeholder="shape" onChange={(e) => setBeta(e.target.value)} />
          </Field>
        </div>
        <div style={{ width: 150 }}>
          <Field label="Horizon (max time)">
            <TextInput type="number" step="any" value={horizon} placeholder="e.g. 5000" onChange={(e) => setHorizon(e.target.value)} />
          </Field>
        </div>
      </div>

      <div className="mt-3">
        <Units value={unit} onChange={setUnit} listId="recurrent-units" />
      </div>

      {MODEL_DESC[model] && <p className="text-muted" style={{ margin: "0.6rem 0 0" }}>{MODEL_DESC[model]}</p>}
      {growth && <p className="text-muted" style={{ margin: "0.3rem 0 0" }}>β = {nb} → <b>{growth}</b>.</p>}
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
