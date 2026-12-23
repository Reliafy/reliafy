import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AltLibrary from "./AltLibrary.jsx";
import { listAltModels, deleteAltModel } from "../api.js";
import { PlusIcon, itemName } from "../components/LibRows.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import { keptInIssues } from "../issuesHolding.js";
import { StorageCapNotice } from "../components/StorageCap.jsx";
import Callout from "../components/ui/Callout.jsx";

const HELP = { guide: "accelerated-life-testing" };

// Models › Accelerated life: ALT models. The fit flow lives on its own
// page (/models/alt/new).
export default function AltHome() {
  const navigate = useNavigate();
  const [models, setModels] = useState(null);
  const [error, setError] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = () => {
    setLoadError(null);
    listAltModels().then((r) => setModels(r.models)).catch(setLoadError);
  };
  useEffect(() => { refresh(); }, []);

  const confirm = useConfirm();
  const onDelete = async (m) => {
    if (!(await confirm(deleteOrRemoveConfirm(m, "model", { name: itemName(m), also: keptInIssues("alt_models", m.id) })))) return;
    try {
      await deleteAltModel(m.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const newModel = <button onClick={() => navigate("/models/alt/new")}><PlusIcon /> New model</button>;
  return (
    <div className="app">
      <SectionHeader
        section="models"
        title="Accelerated life"
        purpose={<>Failure times at elevated stress, extrapolated to your use level. Planning a test first?{" "}
          <Link to="/strategy/test-planning/accelerated">Plan an accelerated test</Link>.</>}
        help={HELP}
        actions={null}
        primary={newModel}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <StorageCapNotice kind="models" one="saved model" many="saved models" refreshKey={models} />

      <AltLibrary
        loadError={loadError}
        onRetry={refresh}
        models={models}
        hrefFor={(id) => `/models/alt/${id}`}
        onDelete={onDelete}
        help={HELP}
        empty={{
          title: "No accelerated-life models yet",
          body: "Fit one from failure times at two or more stress levels and save it to see it here.",
          action: newModel,
        }}
      />
    </div>
  );
}
