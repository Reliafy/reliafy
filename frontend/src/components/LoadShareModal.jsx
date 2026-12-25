import { useContext, useEffect, useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { listModels } from "../api.js";
import RbdMeanCheck from "./RbdMeanCheck.jsx";
import { RbdUnitContext } from "./RbdNodes.jsx";

// Configure a load-sharing node: pick the load-life model (a saved AFT model
// with the load as its single covariate), the total shared load, the number of
// identical units, and how many must survive (k).
export default function LoadShareModal({ initial, onClose, onSubmit }) {
  const [models, setModels] = useState([]);
  const [modelId, setModelId] = useState(initial?.model?.modelId || "");
  const [load, setLoad] = useState(initial?.load ?? "");
  const [units, setUnits] = useState(initial?.units ?? 2);
  const [k, setK] = useState(initial?.k ?? 1);
  const unit = useContext(RbdUnitContext) || "";

  useEffect(() => {
    // Load-sharing units must be covariate (regression) models — the AFT ones.
    listModels()
      .then((r) => setModels((r.models || []).filter((m) => m.kind === "regression")))
      .catch(() => setModels([]));
  }, []);

  const nUnits = Math.max(2, parseInt(units, 10) || 2);
  const kk = Math.max(1, parseInt(k, 10) || 1);
  const loadNum = Number(load);
  const valid = modelId && Number.isFinite(loadNum) && loadNum > 0 && kk <= nUnits;

  // With its name and unit, as every block keeps them: a model in days is converted on a diagram in hours.
  const picked = models.find((m) => m.id === modelId);
  const model = { source: "saved", modelId, name: picked?.name || initial?.model?.name || "",
    unit: picked ? picked.unit || "" : initial?.model?.unit || "" };

  let missing = null;
  if (!modelId) missing = "Pick the load-life model to set load-sharing.";
  else if (!(Number.isFinite(loadNum) && loadNum > 0)) missing = "Enter the total shared load, more than 0.";
  else if (kk > nUnits) missing = "Units required (k) can't exceed the number of units.";

  return (
    <FormModal title="Load-sharing node" submitLabel="Set load-sharing" canSubmit={!!valid} missing={missing}
               note="The units share the load; survivors carry more and fail faster."
               onClose={onClose}
               onSubmit={() => { onSubmit({ model, load: loadNum, units: nUnits, k: kk }); }}>
      <Field label="Load-life model" size="compact">
        <Select
          value={modelId}
          onChange={setModelId}
          options={models.map((m) => ({ value: m.id, label: `${m.name} · ${m.distribution}`, savedAt: m.created_at }))}
          placeholder={models.length ? "Pick a saved model…" : "No saved covariate models"}
        />
      </Field>
      <p className="text-muted mt-1-5">
        Must be an <strong>accelerated-failure-time</strong> model with the{" "}
        <strong>load as its single covariate</strong> (e.g. a Weibull AFT fitted
        against a load column). Fit one under Life data → New model if you don't
        have it yet.
      </p>
      <div className="ls-fields cluster flex-nowrap items-stretch gap-3">
        <Field label="Total shared load" size="compact">
          <TextInput type="number" inputMode="decimal" min="0" step="any" value={load}
                     onChange={(e) => setLoad(e.target.value)} placeholder="e.g. 3" />
        </Field>
        <Field label="Number of units" size="compact">
          <TextInput type="number" inputMode="numeric" min="2" step="1" value={units}
                     onChange={(e) => setUnits(e.target.value)} />
        </Field>
        <Field label="Units required (k)" size="compact">
          <TextInput type="number" inputMode="numeric" min="1" max={nUnits} step="1" value={k}
                     onChange={(e) => setK(e.target.value)} />
        </Field>
      </div>
      {kk > nUnits && <p className="text-muted">k can't exceed the number of units.</p>}
      <RbdMeanCheck unit={unit} node={valid ? {
        type: "loadshare",
        data: { label: initial?.label, model, load: loadNum, units: nUnits, k: kk },
      } : null} />
    </FormModal>
  );
}
