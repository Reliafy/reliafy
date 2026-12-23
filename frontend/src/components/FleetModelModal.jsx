// Change model…: the same forecast from another saved life, such as a refit with six more months of
// data. Its items and settings stay, and the page then says what the model was, what it is and the
// last figure. Only lives in the forecast's own unit are offered: the items' use is counted in it.
import { useEffect, useState } from "react";
import { changeFleetModel, listModels } from "../api.js";
import { otherLives } from "../fleetModels.js";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import EmptyState from "./ui/EmptyState.jsx";

export default function FleetModelModal({ fleet, unit, onClose, onDone }) {
  const [models, setModels] = useState(null);
  const [modelId, setModelId] = useState("");
  useEffect(() => {
    listModels().then((d) => setModels(d.models || [])).catch(() => setModels([]));
  }, []);
  const lives = models && otherLives(models, { id: fleet.model_id, unit });
  return (
    <FormModal title="Change the model" submitLabel="Change and forecast" pendingLabel="Calculating…" onClose={onClose}
               canSubmit={!!modelId} missing={lives?.length && !modelId ? "Choose the model to forecast with." : ""}
               onSubmit={async () => onDone(await changeFleetModel(fleet.id, modelId))}>
      <p className="text-muted m-0">The items, usage and spares settings stay as they are.</p>
      {!lives ? <Loading inline /> : lives.length === 0 ? (
        <EmptyState inline>{`No other saved life is in ${unit || "this forecast's unit"}. Fit one, or enter one from its parameters, then change to it here.`}</EmptyState>
      ) : (
        <Field label="Life model to forecast with">
          <Select value={modelId} onChange={setModelId} placeholder="Choose a saved model…"
                  options={lives.map((m) => ({ value: m.id, label: m.name, hint: m.distribution, savedAt: m.created_at }))} />
        </Field>
      )}
    </FormModal>
  );
}
