import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import RecurrentLibrary from "./RecurrentLibrary.jsx";
import { listRecurrentModels, deleteRecurrentModel } from "../api.js";
import { PlusIcon, itemName } from "../components/LibRows.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import { keptInIssues } from "../issuesHolding.js";
import { StorageCapNotice } from "../components/StorageCap.jsx";
import Callout from "../components/ui/Callout.jsx";

const HELP = { guide: "recurrent-events" };

// Models › Repairable: repairable-system models. The fit flow lives on its
// own page (/models/recurrent/new).
export default function RecurrentHome() {
  const navigate = useNavigate();
  const [models, setModels] = useState(null);
  const [error, setError] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = () => {
    setLoadError(null);
    listRecurrentModels().then((r) => setModels(r.models)).catch(setLoadError);
  };
  useEffect(() => { refresh(); }, []);

  const confirm = useConfirm();
  const onDelete = async (m) => {
    if (!(await confirm(deleteOrRemoveConfirm(m, "model", { name: itemName(m), also: keptInIssues("recurrent_models", m.id) })))) return;
    try {
      await deleteRecurrentModel(m.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const newModel = <button onClick={() => navigate("/models/recurrent/new")}><PlusIcon /> New model</button>;
  return (
    <div className="app">
      <SectionHeader
        section="models"
        title="Repairable models"
        purpose="Repairable systems: how is the failure rate changing over time?"
        help={HELP}
        primary={newModel}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <StorageCapNotice kind="models" one="saved model" many="saved models" refreshKey={models} />

      <RecurrentLibrary
        loadError={loadError}
        onRetry={refresh}
        models={models}
        hrefFor={(id) => `/models/recurrent/${id}`}
        onDelete={onDelete}
        help={HELP}
        empty={{
          title: "No repairable models yet",
          body: "Fit one from each system's repair or failure times and save it to see it here.",
          action: newModel,
        }}
      />
    </div>
  );
}
